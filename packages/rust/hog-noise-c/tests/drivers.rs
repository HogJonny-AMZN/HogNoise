//! The hog set through the C interface from C and C++ (the C interface's spec, S7 and S8): the drivers under
//! `tests/drivers/` are compiled with the target's own compilers, linked to the crate's static library, and run over
//! every `hog` case, each output compared bit for bit with the case's vector file.

mod common;

use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

use common::{
    Field, Grid, HogCase, Kind, hex_f64, hog_cases, output_path, write_batch, write_points,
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
    let stderr = String::from_utf8_lossy(&out.stderr);
    if !out.status.success() {
        return Err(format!(
            "cargo rustc --crate-type staticlib failed ({}):\n{stderr}",
            out.status
        ));
    }
    let native = stderr
        .lines()
        .find_map(|l| l.split_once("native-static-libs:"))
        .map(|(_, libs)| libs.split_whitespace().map(str::to_owned).collect())
        .ok_or_else(|| format!("cargo rustc printed no native-static-libs line:\n{stderr}"))?;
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
    if !lib.is_file() {
        return Err(format!("{}: not built", lib.display()));
    }
    Ok((lib, native))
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

#[test]
fn the_hog_set_runs_bit_for_bit_through_each_driver() {
    let dir = drivers_dir();
    let (c, cpp) = compilers(&dir.join("cc")).unwrap_or_else(|e| panic!("{e}"));
    probe(&c, &dir.join("probe"), false).unwrap_or_else(|e| panic!("{e}"));
    probe(&cpp, &dir.join("probe"), true).unwrap_or_else(|e| panic!("{e}"));
    let (lib, native) = static_library(c.is_like_msvc()).unwrap_or_else(|e| panic!("{e}"));
    let cases = hog_cases().unwrap_or_else(|e| panic!("{e}"));
    let mut kinds = std::collections::BTreeMap::new();
    for case in &cases {
        *kinds.entry(case.kind.name()).or_insert(0usize) += 1;
    }
    println!("{} hog cases: {kinds:?}", cases.len());
    write_points(&dir, &cases).unwrap_or_else(|e| panic!("{e}"));
    let mut failures = Vec::new();
    for driver in DRIVERS {
        let tool = if driver.cpp { &cpp } else { &c };
        let exe = build_driver(driver, tool, &lib, &native).unwrap_or_else(|e| panic!("{e}"));
        let batch = write_batch(&dir, driver.name, &cases).unwrap_or_else(|e| panic!("{e}"));
        let run = Command::new(&exe)
            .arg(&batch)
            .output()
            .unwrap_or_else(|e| panic!("{}: cannot run ({e})", exe.display()));
        if !run.status.success() {
            let check = if run.status.code() == Some(3) {
                " (the span overload's size check, S4)"
            } else {
                ""
            };
            failures.push(format!(
                "{}: exited {}{check}:\n{}",
                driver.name,
                run.status,
                String::from_utf8_lossy(&run.stderr)
            ));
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
fn the_batch_reads_back_one_line_of_each_kind() {
    let dir = drivers_dir().join("batch-test");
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
    let text = common::batch_block(&dir, "b", 7, &points).unwrap()
        + &common::batch_block(&dir, "b", 8, &grid).unwrap();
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
