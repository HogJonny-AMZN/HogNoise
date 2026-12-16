//! The hog set through the C interface from C and C++ (the C interface's spec, S7 and S8): the drivers under
//! `tests/drivers/` are compiled with the target's own compilers, linked to the crate's static library, and run over
//! every `hog` case, each output compared bit for bit with the case's vector file.

mod common;

use std::collections::BTreeMap;
use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::OnceLock;

use common::{
    Field, Grid, HogCase, Kind, hex_f64, hog_cases, output_path, sha256_hex, vectors_dir,
    write_case_list, write_points,
};

/// How to get a compiler, said whenever one is missing or cannot compile (the design's CI11).
const INSTALL: &str = "the Rust tests need a C and a C++ compiler: on Windows, Visual Studio's Build Tools with \
                       \"Desktop development with C++\" (run from any shell; cc finds it); on Linux, gcc and g++ \
                       (apt install build-essential)";

/// The crate's folder.
fn crate_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
}

/// `<target>/c-drivers`, where `<target>` holds `CARGO_TARGET_TMPDIR`.
fn drivers_dir() -> PathBuf {
    let tmp = Path::new(env!("CARGO_TARGET_TMPDIR"));
    tmp.parent().unwrap_or(tmp).join("c-drivers")
}

/// A `cc::Build` for this target, which compiles nothing itself: the test takes its compilers.
fn build(cpp: bool, out: &Path) -> cc::Build {
    let mut b = cc::Build::new();
    b.target(env!("HOG_NOISE_C_TARGET"))
        .host(env!("HOG_NOISE_C_HOST"))
        .opt_level(0)
        .debug(false)
        .out_dir(out)
        .cargo_metadata(false)
        .cargo_warnings(false)
        .cpp(cpp);
    b
}

/// The C compiler and the C++ compiler for this target (S7.1).
fn compilers(out: &Path) -> Result<(cc::Tool, cc::Tool), String> {
    let take = |cpp: bool| {
        build(cpp, out)
            .try_get_compiler()
            .map_err(|e| format!("no {} compiler for this target ({e}); {INSTALL}", lang(cpp)))
    };
    Ok((take(false)?, take(true)?))
}

fn lang(cpp: bool) -> &'static str {
    if cpp { "C++" } else { "C" }
}

/// Compile an empty translation unit with `tool` (S7.2), so a driver's compile error is never the compiler's absence.
fn probe(tool: &cc::Tool, dir: &Path, cpp: bool) -> Result<(), String> {
    fs::create_dir_all(dir).map_err(|e| format!("{}: {e}", dir.display()))?;
    let src = dir.join(if cpp { "probe.cpp" } else { "probe.c" });
    let obj = dir.join(if cpp { "probe-cpp.obj" } else { "probe-c.obj" });
    fs::write(&src, "int hog_noise_probe;\n").map_err(|e| format!("{}: {e}", src.display()))?;
    let mut cmd = tool.to_command();
    if tool.is_like_msvc() {
        cmd.arg("/c").arg(&src).arg(format!("/Fo{}", obj.display()));
    } else {
        cmd.arg("-c").arg(&src).arg("-o").arg(&obj);
    }
    let name = tool.path().display();
    match cmd.output() {
        Err(e) => Err(format!(
            "the {} compiler {name}: not found or cannot run ({e}); {INSTALL}",
            lang(cpp)
        )),
        Ok(o) if !o.status.success() => Err(format!(
            "the {} compiler {name}: cannot compile an empty translation unit ({}):\n{}{}\n{INSTALL}",
            lang(cpp),
            o.status,
            String::from_utf8_lossy(&o.stdout),
            String::from_utf8_lossy(&o.stderr)
        )),
        Ok(_) => Ok(()),
    }
}

/// The crate as a static library, built in its own target folder, and the native libraries it needs (S7.3).
fn static_library(msvc: bool) -> Result<(PathBuf, Vec<String>), String> {
    let dir = drivers_dir();
    let cargo = env::var_os("CARGO").unwrap_or_else(|| "cargo".into());
    let mut cmd = Command::new(cargo);
    cmd.current_dir(crate_dir()).args([
        "rustc",
        "-p",
        "hog-noise-c",
        "--lib",
        "--crate-type",
        "staticlib",
        "--locked",
        "--color",
        "never",
    ]);
    if !cfg!(debug_assertions) {
        cmd.arg("--release");
    }
    cmd.args(["--", "--print", "native-static-libs"])
        .env("CARGO_TARGET_DIR", &dir);
    let out = cmd
        .output()
        .map_err(|e| format!("cargo rustc cannot run ({e})"))?;
    let failed = (!out.status.success()).then(|| out.status.to_string());
    let profile = if cfg!(debug_assertions) {
        "debug"
    } else {
        "release"
    };
    let name = if msvc {
        "hog_noise_c.lib"
    } else {
        "libhog_noise_c.a"
    };
    let lib = dir.join(profile).join(name);
    library(
        failed.as_deref(),
        &String::from_utf8_lossy(&out.stderr),
        lib,
    )
}

/// What `cargo rustc` gave: refused when it failed (`failed` names its exit), printed no native libraries, or built no
/// library at `lib`.
fn library(
    failed: Option<&str>,
    stderr: &str,
    lib: PathBuf,
) -> Result<(PathBuf, Vec<String>), String> {
    if let Some(status) = failed {
        return Err(format!(
            "cargo rustc --crate-type staticlib failed ({status}):\n{stderr}"
        ));
    }
    let native = native_libs(stderr)?;
    if !lib.is_file() {
        return Err(format!("{}: not built", lib.display()));
    }
    Ok((lib, native))
}

/// The native libraries on `cargo rustc`'s `native-static-libs:` line, refused when there is no such line.
fn native_libs(stderr: &str) -> Result<Vec<String>, String> {
    stderr
        .lines()
        .find_map(|l| l.split_once("native-static-libs:"))
        .map(|(_, libs)| libs.split_whitespace().map(str::to_owned).collect())
        .ok_or_else(|| format!("cargo rustc printed no native-static-libs line:\n{stderr}"))
}

/// One driver build: its name, its source, whether it is C++, and its flags on each family (S7.4).
struct Driver {
    name: &'static str,
    source: &'static str,
    cpp: bool,
    gnu: &'static [&'static str],
    msvc: &'static [&'static str],
}

const DRIVERS: &[Driver] = &[
    Driver {
        name: "driver_c",
        source: "driver.c",
        cpp: false,
        gnu: &[
            "-std=c99",
            "-pedantic-errors",
            "-Wall",
            "-Wextra",
            "-Werror",
        ],
        msvc: &["/std:c11", "/W4", "/WX"],
    },
    Driver {
        name: "driver_cpp17",
        source: "driver.cpp",
        cpp: true,
        gnu: &[
            "-std=c++17",
            "-fno-exceptions",
            "-fno-rtti",
            "-Wall",
            "-Wextra",
            "-Werror",
        ],
        msvc: &[
            "/std:c++17",
            "/Zc:__cplusplus",
            "/EHs-c-",
            "/GR-",
            "/D_HAS_EXCEPTIONS=0",
            "/W4",
            "/WX",
        ],
    },
    Driver {
        name: "driver_cpp20",
        source: "driver.cpp",
        cpp: true,
        gnu: &[
            "-std=c++20",
            "-fno-exceptions",
            "-fno-rtti",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-DHOG_NOISE_DRIVER_SPANS",
        ],
        msvc: &[
            "/std:c++20",
            "/Zc:__cplusplus",
            "/EHs-c-",
            "/GR-",
            "/D_HAS_EXCEPTIONS=0",
            "/W4",
            "/WX",
            "/DHOG_NOISE_DRIVER_SPANS",
        ],
    },
];

/// Compile and link one driver into `<target>/c-drivers/bin/`.
fn build_driver(
    driver: &Driver,
    tool: &cc::Tool,
    lib: &Path,
    native: &[String],
) -> Result<PathBuf, String> {
    let dir = drivers_dir();
    let bin = dir.join("bin");
    let obj = dir.join("obj").join(driver.name);
    for d in [&bin, &obj] {
        fs::create_dir_all(d).map_err(|e| format!("{}: {e}", d.display()))?;
    }
    let exe = bin.join(format!("{}{}", driver.name, env::consts::EXE_SUFFIX));
    let src = crate_dir().join("tests/drivers").join(driver.source);
    let include = crate_dir().join("include");
    let mut cmd = tool.to_command();
    cmd.current_dir(&obj);
    if tool.is_like_msvc() {
        cmd.args(driver.msvc)
            .arg(format!("/I{}", include.display()))
            .arg(&src)
            .arg(format!("/Fe{}", exe.display()))
            .arg("/link")
            .arg(lib)
            .args(native);
    } else {
        cmd.args(driver.gnu)
            .arg("-I")
            .arg(&include)
            .arg(&src)
            .arg("-o")
            .arg(&exe)
            .arg(lib)
            .args(native);
    }
    let out = cmd
        .output()
        .map_err(|e| format!("{}: the compiler cannot run ({e})", driver.name))?;
    if !out.status.success() {
        return Err(format!(
            "{} does not build ({}):\n{}{}",
            driver.name,
            out.status,
            String::from_utf8_lossy(&out.stdout),
            String::from_utf8_lossy(&out.stderr)
        ));
    }
    Ok(exe)
}

/// The cases whose output differs from the vector file, or is missing, each by build and id.
fn compare(build: &str, cases: &[HogCase]) -> Vec<String> {
    let dir = drivers_dir();
    let mut failures = Vec::new();
    for (n, case) in cases.iter().enumerate() {
        let path = output_path(&dir, build, n);
        let got = match fs::read(&path) {
            Ok(bytes) => bytes,
            Err(e) => {
                failures.push(format!("{build}: {}: no output ({e})", case.id));
                continue;
            }
        };
        if got.len() != case.expected.len() * 4 {
            failures.push(format!(
                "{build}: {}: {} bytes, expected {}",
                case.id,
                got.len(),
                case.expected.len() * 4
            ));
            continue;
        }
        let got: Vec<f32> = got
            .as_chunks::<4>()
            .0
            .iter()
            .map(|c| f32::from_le_bytes(*c))
            .collect();
        let differ = got
            .iter()
            .zip(&case.expected)
            .filter(|(a, b)| a.to_bits() != b.to_bits())
            .count();
        if let Some(i) = got
            .iter()
            .zip(&case.expected)
            .position(|(a, b)| a.to_bits() != b.to_bits())
        {
            failures.push(format!(
                "{build}: {}: {differ} of {} values differ, first at {i}: {:?}, expected {:?}",
                case.id,
                got.len(),
                got[i],
                case.expected[i]
            ));
        }
    }
    failures
}

/// The three drivers, probed, linked and built once for every test that runs them, in `DRIVERS`' order.
fn built() -> &'static [PathBuf] {
    static BUILT: OnceLock<Result<Vec<PathBuf>, String>> = OnceLock::new();
    let built = BUILT.get_or_init(|| {
        let dir = drivers_dir();
        let (c, cpp) = compilers(&dir.join("cc"))?;
        probe(&c, &dir.join("probe"), false)?;
        probe(&cpp, &dir.join("probe"), true)?;
        let (lib, native) = static_library(c.is_like_msvc())?;
        DRIVERS
            .iter()
            .map(|d| build_driver(d, if d.cpp { &cpp } else { &c }, &lib, &native))
            .collect()
    });
    match built {
        Ok(exes) => exes,
        Err(e) => panic!("{e}"),
    }
}

/// Run one driver over a case list; a nonzero exit is refused, naming the driver, its exit and its stderr (S8.4).
fn run_driver(name: &str, exe: &Path, list: &Path) -> Result<(), String> {
    let run = Command::new(exe)
        .arg(list)
        .output()
        .map_err(|e| format!("{name}: cannot run {} ({e})", exe.display()))?;
    if run.status.success() {
        return Ok(());
    }
    let check = match run.status.code() {
        Some(2) => " (a status that was not OK)",
        Some(3) => " (the span overload's size check, S4)",
        Some(4) => " (a case list it cannot read)",
        _ => "",
    };
    Err(format!(
        "{name}: exited {}{check}:\n{}",
        run.status,
        String::from_utf8_lossy(&run.stderr)
    ))
}

/// The hog set's cases by kind, as this test was written against; a change to the vectors changes these on purpose.
const HOG_KINDS: &[(&str, usize)] = &[
    ("grad2", 30),
    ("grad3", 34),
    ("grid", 4),
    ("points2", 122),
    ("points3", 239),
    ("warp2", 9),
    ("warp3", 18),
];

#[test]
fn the_hog_set_runs_bit_for_bit_through_each_driver() {
    let dir = drivers_dir();
    let exes = built();
    let cases = hog_cases(&vectors_dir()).unwrap_or_else(|e| panic!("{e}"));
    let mut kinds = BTreeMap::new();
    for case in &cases {
        *kinds.entry(case.kind.name()).or_insert(0usize) += 1;
    }
    println!("{} hog cases: {kinds:?}", cases.len());
    let want: BTreeMap<&str, usize> = HOG_KINDS.iter().copied().collect();
    assert_eq!(
        kinds, want,
        "the hog set is not the 456 cases this test was written against"
    );
    write_points(&dir, &cases).unwrap_or_else(|e| panic!("{e}"));
    let mut failures = Vec::new();
    for (driver, exe) in DRIVERS.iter().zip(exes) {
        let list = write_case_list(&dir, driver.name, &cases).unwrap_or_else(|e| panic!("{e}"));
        if let Err(e) = run_driver(driver.name, exe, &list) {
            failures.push(e);
            continue;
        }
        let differ = compare(driver.name, &cases);
        println!(
            "{}: {} of {} cases bit for bit",
            driver.name,
            cases.len() - differ.len(),
            cases.len()
        );
        failures.extend(differ);
    }
    assert!(
        failures.is_empty(),
        "{} failures:\n{}",
        failures.len(),
        failures.join("\n")
    );
}

#[test]
fn the_probe_names_a_compiler_that_does_not_exist() {
    let dir = drivers_dir().join("probe-missing");
    let tool = build(false, &dir)
        .compiler("hog-noise-no-such-compiler")
        .try_get_compiler()
        .unwrap();
    let err = probe(&tool, &dir, false).unwrap_err();
    assert!(
        err.contains("hog-noise-no-such-compiler") && err.contains("install"),
        "the probe's message names neither the compiler nor how to install one: {err}"
    );
}

#[test]
fn the_case_list_reads_back_one_line_of_each_kind() {
    let dir = drivers_dir().join("case-list-test");
    let points = HogCase {
        id: "hog/a.b".into(),
        kind: Kind::Points3,
        fields: vec![
            ("seed".into(), Field::Int(-5)),
            ("frequency".into(), Field::Float(0.1)),
            ("noise_type".into(), Field::Str("OPEN_SIMPLEX2".into())),
        ],
        count: 2,
        axes: vec![vec![0.0; 2]; 3],
        grid: None,
        expected: vec![],
    };
    let grid = HogCase {
        kind: Kind::Grid,
        fields: vec![],
        grid: Some(Grid {
            start: [-3, i64::MAX, 0],
            shape: [1, 2, 3],
            scales: [0.25, -1.5e-300, f64::MIN_POSITIVE],
        }),
        count: 6,
        ..points.clone()
    };
    let text = common::case_block(&dir, "b", 7, &points).unwrap()
        + &common::case_block(&dir, "b", 8, &grid).unwrap();
    let lines: Vec<Vec<&str>> = text.lines().map(|l| l.split(' ').collect()).collect();
    let f64_of = |w: &str| {
        assert_eq!(w.len(), 16, "{w}");
        f64::from_bits(u64::from_str_radix(w, 16).unwrap())
    };
    let out7 = output_path(&dir, "b", 7);
    assert_eq!(
        lines[0],
        ["case", "hog/a.b", "points3", "2", out7.to_str().unwrap()]
    );
    assert_eq!(lines[1], ["field", "seed", "int", "-5"]);
    assert_eq!(lines[2][..3], ["field", "frequency", "float"]);
    assert_eq!(f64_of(lines[2][3]).to_bits(), 0.1f64.to_bits());
    assert_eq!(lines[3], ["field", "noise_type", "str", "OPEN_SIMPLEX2"]);
    let pts = common::points_path(&dir, 7);
    assert_eq!(lines[4], ["points", pts.to_str().unwrap()]);
    assert_eq!(lines[5], ["end"]);
    assert_eq!(lines[6][2], "grid");
    let g = &lines[7];
    assert_eq!(
        g[..7],
        ["grid", "-3", "9223372036854775807", "0", "1", "2", "3"]
    );
    for (w, want) in g[7..].iter().zip([0.25, -1.5e-300, f64::MIN_POSITIVE]) {
        assert_eq!(f64_of(w).to_bits(), f64::to_bits(want));
    }
    assert_eq!(hex_f64(1.0), "3ff0000000000000");
    assert_eq!(lines[8], ["end"]);
}

#[test]
fn the_case_list_refuses_a_field_it_cannot_write_as_one_word() {
    let dir = drivers_dir().join("case-list-test");
    let case = |value: &str| HogCase {
        id: "hog/a".into(),
        kind: Kind::Points2,
        fields: vec![("noise_type".into(), Field::Str(value.into()))],
        count: 1,
        axes: vec![vec![0.0]; 2],
        grid: None,
        expected: vec![],
    };
    for bad in ["OPEN SIMPLEX2", ""] {
        let err = common::case_block(&dir, "b", 0, &case(bad)).unwrap_err();
        assert!(err.contains("one word in the case list"), "{err}");
    }
    assert!(common::case_block(&dir, "b", 0, &case("VALUE")).is_ok());
}

/// A one-case manifest folder, `<target>/c-drivers/fixtures/<name>`: a 2D point set of one point and one noise case,
/// each file with its digest, then `edit` applied to the folder and the manifest before it is written.
#[expect(
    clippy::unwrap_used,
    reason = "a test helper: a panic here is the calling test's failure"
)]
fn fixture(name: &str, edit: impl FnOnce(&Path, &mut serde_json::Value)) -> PathBuf {
    let root = drivers_dir().join("fixtures").join(name);
    if root.exists() {
        fs::remove_dir_all(&root).unwrap();
    }
    fs::create_dir_all(&root).unwrap();
    let mut digests = serde_json::Map::new();
    for (file, value) in [("x.f32", 0.5f32), ("y.f32", 0.25), ("c.f32", 0.125)] {
        let bytes = value.to_le_bytes();
        fs::write(root.join(file), bytes).unwrap();
        digests.insert(file.into(), sha256_hex(&bytes).into());
    }
    let mut manifest = serde_json::json!({
        "format": 2,
        "files": digests,
        "point_sets": {"p": {"dims": 2, "count": 1, "axes": ["x.f32", "y.f32"], "from": null}},
        "cases": [{
            "id": "hog/a", "set": "hog", "point_set": "p", "output": "noise", "file": "c.f32",
            "params": {"seed": 1, "noise_type": "VALUE"}
        }]
    });
    edit(&root, &mut manifest);
    fs::write(root.join("manifest.json"), manifest.to_string()).unwrap();
    root
}

#[test]
fn the_manifest_reader_refuses_each_broken_folder_naming_why() {
    let good = hog_cases(&fixture("good", |_, _| {})).unwrap();
    assert_eq!(good.len(), 1);
    assert_eq!(good[0].kind, Kind::Points2);
    assert_eq!(good[0].expected, [0.125]);
    let other_set = fixture("other-set", |_, m| m["cases"][0]["set"] = "original".into());
    assert!(hog_cases(&other_set).unwrap().is_empty(), "only hog cases");

    let refused: Vec<(&str, PathBuf)> = vec![
        (
            "manifest format",
            fixture("format", |_, m| m["format"] = 3.into()),
        ),
        (
            "c.f32: its sha256 does not match the manifest",
            fixture("sha", |root, _| {
                fs::write(root.join("c.f32"), 1.0f32.to_le_bytes()).unwrap()
            }),
        ),
        (
            "y.f32: cannot be read",
            fixture("missing", |root, _| {
                fs::remove_file(root.join("y.f32")).unwrap()
            }),
        ),
        (
            "c.f32 is named in the manifest but has no digest",
            fixture("no-digest", |_, m| {
                m["files"].as_object_mut().unwrap().remove("c.f32");
            }),
        ),
        (
            "stays inside the folder",
            fixture("outside", |_, m| {
                m["point_sets"]["p"]["axes"][0] = "../x.f32".into();
                m["files"]["../x.f32"] = m["files"]["x.f32"].clone();
            }),
        ),
        (
            "c.f32: 8 bytes, expected 1 float32 values",
            fixture("length", |root, m| {
                let bytes = [0u8; 8];
                fs::write(root.join("c.f32"), bytes).unwrap();
                m["files"]["c.f32"] = sha256_hex(&bytes).into();
            }),
        ),
        (
            "not C order",
            fixture("f-order", |_, m| {
                m["point_sets"]["p"]["from"] = serde_json::json!(
                    {"start": [0, 0, 0], "shape": [1, 1, 1], "scales": [1.0, 1.0, 1.0], "order": "F"}
                );
            }),
        ),
        (
            "past INT64_MAX",
            fixture("u64", |_, m| {
                m["cases"][0]["params"]["seed"] = u64::MAX.into()
            }),
        ),
        (
            "which no setter takes",
            fixture("bool", |_, m| m["cases"][0]["params"]["seed"] = true.into()),
        ),
        (
            "'files' is not an object",
            fixture("files", |_, m| m["files"] = serde_json::json!([])),
        ),
        (
            "'cases' is not a list",
            fixture("cases", |_, m| m["cases"] = serde_json::json!({})),
        ),
        (
            "unknown point set \"q\"",
            fixture("point-set", |_, m| m["cases"][0]["point_set"] = "q".into()),
        ),
        (
            "dims is 4, not 2 or 3",
            fixture("dims", |_, m| m["point_sets"]["p"]["dims"] = 4.into()),
        ),
    ];
    // A path that is not relative with '/', each with a digest, so the path itself is what is refused
    let outside = ["C:/x.f32", "/x.f32", "a\\x.f32"].map(|path| {
        fixture(&format!("path-{}", path.len()), |_, m| {
            m["point_sets"]["p"]["axes"][0] = path.into();
            m["files"][path] = m["files"]["x.f32"].clone();
        })
    });
    let not_json = fixture("not-json", |_, _| {});
    fs::write(not_json.join("manifest.json"), "{").unwrap();
    let refused = refused
        .into_iter()
        .chain(outside.map(|root| ("stays inside the folder", root)))
        .chain([("not JSON", not_json)]);
    for (want, root) in refused {
        let err = hog_cases(&root).unwrap_err();
        assert!(
            err.contains(want),
            "{}: {err:?} does not say {want:?}",
            root.display()
        );
    }
}

#[test]
fn native_libs_reads_the_line_and_refuses_its_absence() {
    let stderr =
        "   Compiling hog-noise-c\nnote: native-static-libs: kernel32.lib /defaultlib:msvcrt\n";
    assert_eq!(
        native_libs(stderr).unwrap(),
        ["kernel32.lib", "/defaultlib:msvcrt"]
    );
    let err = native_libs("    Finished `dev` profile\n").unwrap_err();
    assert!(err.contains("no native-static-libs line"), "{err}");
}

#[test]
fn the_probe_names_a_compiler_that_runs_and_cannot_compile() {
    let dir = drivers_dir().join("probe-failing");
    let missing_header = if env!("HOG_NOISE_C_TARGET").contains("msvc") {
        "/FIhog-noise-no-such-header.h"
    } else {
        "-includehog-noise-no-such-header.h"
    };
    let tool = build(false, &dir)
        .flag(missing_header)
        .try_get_compiler()
        .unwrap();
    let err = probe(&tool, &dir, false).unwrap_err();
    assert!(
        err.contains("cannot compile an empty translation unit") && err.contains("install"),
        "{err}"
    );
}

#[test]
fn compare_names_a_missing_a_short_and_a_wrong_output() {
    let build = "compare-test";
    let out = output_path(&drivers_dir(), build, 0);
    fs::create_dir_all(out.parent().unwrap()).unwrap();
    if out.exists() {
        fs::remove_file(&out).unwrap();
    }
    let cases = [HogCase {
        id: "hog/a".into(),
        kind: Kind::Points2,
        fields: vec![],
        count: 2,
        axes: vec![],
        grid: None,
        expected: vec![1.0, 2.0],
    }];
    let bytes =
        |values: &[f32]| -> Vec<u8> { values.iter().flat_map(|v| v.to_le_bytes()).collect() };
    assert!(compare(build, &cases)[0].contains("hog/a: no output"));
    fs::write(&out, bytes(&[1.0])).unwrap();
    assert_eq!(
        compare(build, &cases),
        ["compare-test: hog/a: 4 bytes, expected 8"]
    );
    fs::write(&out, bytes(&[1.0, 2.5])).unwrap();
    assert_eq!(
        compare(build, &cases),
        ["compare-test: hog/a: 1 of 2 values differ, first at 1: 2.5, expected 2.0"]
    );
    fs::write(&out, bytes(&[1.0, 2.0])).unwrap();
    assert!(compare(build, &cases).is_empty());
}

#[test]
fn each_driver_refuses_a_broken_case_list_naming_it() {
    let exes = built();
    for (driver, exe) in DRIVERS.iter().zip(exes) {
        let dir = drivers_dir().join("broken").join(driver.name);
        fs::create_dir_all(&dir).unwrap();
        let out = dir.join("out.f32");
        let points = dir.join("points.f32");
        fs::write(&points, [0u8; 8]).unwrap();
        let short = dir.join("short.f32");
        fs::write(&short, [0u8; 4]).unwrap();
        let (out, points, short) = (out.display(), points.display(), short.display());
        let head = format!("case hog/broken points2 1 {out}\n");
        let lists = [
            ("unknown", format!("{head}hello\n"), "an unknown line", 4),
            ("outside", "end\n".to_owned(), "a line outside a case", 4),
            (
                "twice",
                format!("{head}{head}"),
                "a case before the last one's end",
                4,
            ),
            ("cut", head.clone(), "cut off inside a case", 4),
            (
                "range",
                format!("{head}field seed int 99999999999999999999\n"),
                "not an integer",
                4,
            ),
            (
                "short",
                format!("{head}points {short}\nend\n"),
                "cannot read",
                4,
            ),
            (
                "refused",
                format!("{head}field noise_type str NO_SUCH_NOISE\npoints {points}\nend\n"),
                "noise_type",
                2,
            ),
        ];
        for (name, text, want, code) in lists {
            let list = dir.join(format!("{name}.cases"));
            fs::write(&list, text).unwrap();
            let err = run_driver(driver.name, exe, &list).unwrap_err();
            let exit = if code == 2 {
                "(a status that was not OK)"
            } else {
                "(a case list it cannot read)"
            };
            assert!(
                err.contains(want) && err.contains(exit),
                "{} on {name}: {err}",
                driver.name
            );
            if code == 2 {
                assert!(err.contains("hog/broken"), "the case is named: {err}");
            }
        }
        let err = run_driver(driver.name, exe, &dir.join("no-such.cases")).unwrap_err();
        assert!(
            err.contains("cannot open") && err.contains("(a case list it cannot read)"),
            "{err}"
        );
    }
}

#[test]
fn library_refuses_a_failed_build_and_a_missing_library() {
    let dir = drivers_dir().join("library-test");
    fs::create_dir_all(&dir).unwrap();
    let lib = dir.join("lib.a");
    fs::write(&lib, b"!<arch>\n").unwrap();
    let line = "note: native-static-libs: m.lib\n";
    let err = library(Some("exit code: 101"), "error[E0425]", lib.clone()).unwrap_err();
    assert!(
        err.contains("failed (exit code: 101)") && err.contains("E0425"),
        "{err}"
    );
    let err = library(None, line, dir.join("no-such.a")).unwrap_err();
    assert!(err.contains("no-such.a: not built"), "{err}");
    assert_eq!(
        library(None, line, lib.clone()).unwrap(),
        (lib, vec!["m.lib".to_owned()])
    );
}

#[test]
fn build_driver_and_run_driver_name_a_driver_that_does_not_build_or_cannot_start() {
    let (c, _) = compilers(&drivers_dir().join("cc")).unwrap();
    let broken = Driver {
        name: "driver_broken",
        source: "no-such-driver.c",
        cpp: false,
        gnu: &[],
        msvc: &[],
    };
    let err = build_driver(&broken, &c, Path::new("no-such.lib"), &[]).unwrap_err();
    assert!(err.contains("driver_broken does not build"), "{err}");
    let missing = drivers_dir().join("bin").join("no-such-driver.exe");
    let err = run_driver("driver_missing", &missing, Path::new("x.cases")).unwrap_err();
    assert!(err.contains("driver_missing: cannot run"), "{err}");
}

#[test]
fn write_case_list_removes_an_earlier_runs_outputs() {
    let dir = drivers_dir();
    let stale = output_path(&dir, "stale-test", 0);
    fs::create_dir_all(stale.parent().unwrap()).unwrap();
    fs::write(&stale, [0u8; 4]).unwrap();
    let list = write_case_list(&dir, "stale-test", &[]).unwrap();
    assert!(!stale.exists(), "a stale output would pass for this run's");
    assert_eq!(fs::read_to_string(list).unwrap(), "");
}
