//! The proof's own harness, proven before it judges the crate (the plan's Task 4): the vectors reader's refusals, the
//! capabilities a case needs, the comparisons, and the pending list's two failures.

mod common;

use std::fs;
use std::path::{Path, PathBuf};

use common::{Verdict, capabilities, fortran_order, judge, load, refused, summarise};
use hog_noise::NoiseParams;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

/// A fresh folder under the system's temporary one, removed when dropped.
struct Folder(PathBuf);

impl Folder {
    #[expect(
        clippy::unwrap_used,
        reason = "a test helper: a panic here is the calling test's failure"
    )]
    fn new(name: &str) -> Self {
        let path =
            std::env::temp_dir().join(format!("hog-noise-harness-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&path);
        fs::create_dir_all(&path).unwrap();
        Self(path)
    }
}

impl Drop for Folder {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn bytes(values: &[f32]) -> Vec<u8> {
    values.iter().flat_map(|v| v.to_le_bytes()).collect()
}

fn sha(data: &[u8]) -> String {
    Sha256::digest(data)
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect()
}

/// A vectors folder of one 2D point set of two points and one hog case on it; `edit` changes the manifest first.
#[expect(
    clippy::unwrap_used,
    reason = "a test helper: a panic here is the calling test's failure"
)]
fn fixture(name: &str, edit: impl FnOnce(&mut Value)) -> Folder {
    let folder = Folder::new(name);
    let files: [(&str, Vec<f32>); 3] = [
        ("points/x.f32", vec![1.0, 2.0]),
        ("points/y.f32", vec![3.0, 4.0]),
        ("hog/a.f32", vec![0.25, -0.5]),
    ];
    let mut digests = serde_json::Map::new();
    for (rel, values) in &files {
        let path = folder.0.join(rel);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(&path, bytes(values)).unwrap();
        digests.insert((*rel).to_owned(), json!(sha(&bytes(values))));
    }
    let mut manifest = json!({
        "format": 2,
        "point_sets": {"two": {"dims": 2, "count": 2, "axes": ["points/x.f32", "points/y.f32"]}},
        "cases": [{"id": "hog/x/a/two", "set": "hog", "params": {"noise_type": "VALUE"}, "point_set": "two",
                   "output": "noise", "file": "hog/a.f32", "compare": {"kind": "points", "bound": {"scale": 0.0}}}],
        "files": digests,
    });
    edit(&mut manifest);
    fs::write(
        folder.0.join("manifest.json"),
        serde_json::to_string(&manifest).unwrap(),
    )
    .unwrap();
    folder
}

fn refusal(folder: &Path) -> String {
    match load(folder) {
        Ok(_) => panic!("{}: loaded, expected a refusal", folder.display()),
        Err(e) => e,
    }
}

#[test]
fn the_fixture_loads_so_each_refusal_below_is_its_one_change() {
    let folder = fixture("good", |_| {});
    let vectors = load(&folder.0).unwrap();
    assert_eq!(vectors.cases.len(), 1);
    assert_eq!(vectors.cases[0].values, vec![0.25, -0.5]);
    assert_eq!(
        vectors.point_sets["two"].axes,
        vec![vec![1.0, 2.0], vec![3.0, 4.0]]
    );
}

#[test]
fn a_manifest_of_another_format_is_refused() {
    let folder = fixture("format", |m| m["format"] = json!(1));
    assert!(
        refusal(&folder.0).contains("manifest format 1, this reads 2"),
        "{}",
        refusal(&folder.0)
    );
}

#[test]
fn a_file_whose_sha256_differs_is_refused_by_name() {
    let folder = fixture("sha", |_| {});
    fs::write(folder.0.join("hog/a.f32"), bytes(&[0.25, -0.75])).unwrap();
    assert_eq!(
        refusal(&folder.0),
        "hog/x/a/two: hog/a.f32: its sha256 does not match the manifest"
    );
}

#[test]
fn a_missing_file_is_missing_not_a_mismatch() {
    let folder = fixture("missing", |_| {});
    fs::remove_file(folder.0.join("hog/a.f32")).unwrap();
    assert_eq!(refusal(&folder.0), "hog/x/a/two: hog/a.f32: missing");
}

#[test]
fn a_path_that_leaves_the_folder_is_refused_before_use() {
    for rel in [
        "../a.f32",
        "hog/../../a.f32",
        "/etc/a.f32",
        "C:/a.f32",
        "hog\\a.f32",
        "",
    ] {
        let folder = fixture("leaves", |m| {
            m["cases"][0]["file"] = json!(rel);
            let digest = m["files"]["hog/a.f32"].clone();
            m["files"][rel] = digest;
        });
        let e = refusal(&folder.0);
        assert!(e.contains("stays inside the folder"), "{rel:?}: {e}");
    }
}

#[test]
fn a_file_with_no_digest_is_refused() {
    let folder = fixture("nodigest", |m| {
        m["files"].as_object_mut().unwrap().remove("hog/a.f32");
    });
    assert_eq!(
        refusal(&folder.0),
        "hog/x/a/two: hog/a.f32 is named in the manifest but has no digest in files"
    );
}

#[expect(
    clippy::unwrap_used,
    reason = "a test helper: a panic here is the calling test's failure"
)]
fn case_with(params: &[(&str, &str)], output: &str) -> common::Case {
    let fields: Vec<(&str, hog_noise::ParamValue)> = params
        .iter()
        .map(|(k, v)| (*k, hog_noise::ParamValue::Str((*v).to_owned())))
        .collect();
    common::Case {
        id: "test".into(),
        set: "hog".into(),
        params: NoiseParams::from_fields(&fields).unwrap(),
        point_set: "scatter_3d".into(),
        output: output.into(),
        file: "x.f32".into(),
        compare: json!({"kind": "points", "bound": {"scale": 0.0}}),
        values: Vec::new(),
    }
}

#[test]
fn capabilities_name_the_noise_and_each_feature_a_case_needs() {
    assert_eq!(
        capabilities(&case_with(&[("noise_type", "VALUE")], "noise")),
        ["noise:VALUE"]
    );
    assert_eq!(
        capabilities(&case_with(
            &[("noise_type", "PERLIN"), ("fractal_type", "BILLOW")],
            "noise"
        )),
        ["noise:PERLIN", "fractal:BILLOW"]
    );
    assert_eq!(
        capabilities(&case_with(
            &[("domain_warp", "BASIC_GRID"), ("perturb", "GRADIENT")],
            "warp"
        )),
        ["noise:OPEN_SIMPLEX2", "warp", "perturb", "output:warp"]
    );
    assert_eq!(
        capabilities(&case_with(&[("noise_type", "CELLULAR")], "gradient")),
        ["noise:CELLULAR", "output:gradient"]
    );
}

fn on_two(compare: Value, values: Vec<f32>) -> (common::Case, common::PointSet) {
    let mut case = case_with(&[("noise_type", "VALUE")], "noise");
    case.compare = compare;
    case.values = values;
    let ps = common::PointSet {
        name: "two".into(),
        dims: 2,
        count: 2,
        axes: vec![vec![100.0, 2.0], vec![3.0, 4.0]],
        from: None,
    };
    (case, ps)
}

#[test]
fn a_hog_case_passes_bit_for_bit_and_fails_on_one_bit() {
    let (case, ps) = on_two(
        json!({"kind": "points", "bound": {"scale": 0.0}}),
        vec![0.25, -0.5],
    );
    assert_eq!(judge(&case, &ps, &[0.25, -0.5]), Verdict::Pass);
    let off = f32::from_bits(0.25f32.to_bits() + 1);
    assert!(matches!(judge(&case, &ps, &[off, -0.5]), Verdict::Fail(m) if m.contains("1 of 2")));
    assert!(
        matches!(judge(&case, &ps, &[0.25]), Verdict::Fail(m) if m.contains("1 values, expected 2"))
    );
}

#[test]
fn an_original_points_case_is_judged_by_its_bound_scaled_per_point_when_it_says() {
    let plain = json!({"kind": "points", "bound": {"scale": 0.1}});
    let (mut case, ps) = on_two(plain, vec![0.0, 0.0]);
    case.set = "original".into();
    // 0.1f32 widened is a hair above 0.1, as numpy holds it too: an exact value is within
    assert!(matches!(judge(&case, &ps, &[0.2, 0.0]), Verdict::Fail(_)));
    assert!(
        matches!(judge(&case, &ps, &[f32::NAN, 0.0]), Verdict::Fail(_)),
        "NaN is past any bound"
    );
    // frequency 0.01 at x = 100: the first point's allowance is 0.1 * max(1, 100 * 0.01) = 0.1; at 1000 it is 1.0
    case.compare = json!({"kind": "points", "bound": {"scale": 0.1, "coordinate_scaled": true}});
    let wide = common::PointSet {
        axes: vec![vec![1000.0, 2.0], vec![3.0, 4.0]],
        ..ps
    };
    assert_eq!(judge(&case, &wide, &[0.9, 0.0]), Verdict::Pass);
    assert!(matches!(judge(&case, &wide, &[0.0, 0.2]), Verdict::Fail(_)));
}

#[test]
fn within_and_min_correlation_each_fail_on_their_own() {
    let rule = json!({"kind": "points", "bound": {"scale": 1.0}, "within": {"scale": 0.01, "fraction": 0.5}});
    let (mut case, ps) = on_two(rule, vec![0.0, 1.0]);
    case.set = "original".into();
    assert_eq!(
        judge(&case, &ps, &[0.0, 1.5]),
        Verdict::Pass,
        "one of two within 0.01"
    );
    assert!(
        matches!(judge(&case, &ps, &[0.5, 1.5]), Verdict::Fail(m) if m.contains("tight bound"))
    );
    case.compare = json!({"kind": "points", "bound": {"scale": 1.0}, "min_correlation": 0.99});
    assert_eq!(judge(&case, &ps, &[0.1, 1.1]), Verdict::Pass);
    assert!(
        matches!(judge(&case, &ps, &[1.0, 0.0]), Verdict::Fail(m) if m.contains("correlation"))
    );
}

#[test]
fn a_shape_case_fails_on_each_of_its_checks() {
    let (mut case, ps) = on_two(
        json!({"kind": "shape", "range": [-1.0, 1.0]}),
        vec![0.0, 1.0],
    );
    case.set = "original".into();
    assert_eq!(judge(&case, &ps, &[0.5, -0.5]), Verdict::Pass);
    assert!(matches!(judge(&case, &ps, &[2.0, 0.0]), Verdict::Fail(m) if m.contains("range")));
    case.compare = json!({"kind": "shape", "finite": true});
    assert!(
        matches!(judge(&case, &ps, &[f32::INFINITY, 0.0]), Verdict::Fail(m) if m.contains("not finite"))
    );
    case.compare = json!({"kind": "shape", "mean_within": 0.1, "std_within": 10.0});
    assert!(matches!(judge(&case, &ps, &[5.0, 6.0]), Verdict::Fail(m) if m.contains("mean")));
    case.compare = json!({"kind": "shape", "std_within": 0.1});
    assert!(matches!(judge(&case, &ps, &[-5.0, 5.0]), Verdict::Fail(m) if m.contains("std")));
    case.compare = json!({"kind": "shape", "std_ratio": [0.9, 1.1]});
    assert!(matches!(judge(&case, &ps, &[0.0, 3.0]), Verdict::Fail(m) if m.contains("std ratio")));
}

#[test]
fn an_advisory_case_never_fails_but_a_wrong_length_does() {
    let (mut case, ps) = on_two(json!({"kind": "advisory"}), vec![0.0, 1.0]);
    case.set = "original".into();
    assert!(matches!(
        judge(&case, &ps, &[100.0, -100.0]),
        Verdict::Advisory(_)
    ));
    assert!(matches!(judge(&case, &ps, &[0.0]), Verdict::Fail(_)));
}

#[test]
fn a_stale_pending_entry_fails() {
    let results = vec![(
        "a".to_owned(),
        Verdict::Unsupported(vec!["noise:CELLULAR".into()]),
    )];
    let summary = summarise(&results, &["noise:CELLULAR", "perturb"]);
    assert_eq!(
        summary.failures,
        ["pending.rs lists perturb, and no case is refused for it: remove it"]
    );
    assert!(summarise(&results, &["noise:CELLULAR"]).failures.is_empty());
}

#[test]
fn an_unsupported_case_without_a_pending_capability_fails() {
    let results = vec![
        (
            "a".to_owned(),
            Verdict::Unsupported(vec!["noise:CELLULAR".into(), "warp".into()]),
        ),
        ("b".to_owned(), Verdict::Unsupported(Vec::new())),
    ];
    let summary = summarise(&results, &["noise:CELLULAR"]);
    assert_eq!(
        summary.failures,
        [
            "a: refused for warp, which pending.rs does not list",
            "b: refused as unsupported, naming no capability",
        ]
    );
}

#[test]
fn the_summary_counts_each_verdict_and_lists_each_failure() {
    let results = vec![
        ("a".to_owned(), Verdict::Pass),
        ("b".to_owned(), Verdict::Fail("2 of 4 points".into())),
        ("c".to_owned(), Verdict::Advisory("max abs 1e-3".into())),
        (
            "d".to_owned(),
            Verdict::Unsupported(vec!["noise:CELLULAR".into()]),
        ),
    ];
    let summary = summarise(&results, &["noise:CELLULAR"]);
    assert_eq!(summary.line(), "1 pass, 1 fail, 1 advisory, 1 unsupported");
    assert_eq!(summary.failures, ["b: 2 of 4 points"]);
}

#[test]
fn an_unreadable_file_is_not_reported_missing() {
    let folder = fixture("unreadable", |_| {});
    let path = folder.0.join("hog/a.f32");
    fs::remove_file(&path).unwrap();
    fs::create_dir(&path).unwrap(); // a directory where the file should be: unreadable on every system
    let e = refusal(&folder.0);
    assert!(
        e.starts_with("hog/x/a/two: hog/a.f32: cannot be read ("),
        "{e}"
    );
}

#[test]
fn a_file_of_the_wrong_length_is_refused_though_its_digest_matches() {
    let folder = fixture("length", |m| {
        m["files"]["hog/a.f32"] = json!(sha(&bytes(&[0.25])));
    });
    fs::write(folder.0.join("hog/a.f32"), bytes(&[0.25])).unwrap();
    assert_eq!(
        refusal(&folder.0),
        "hog/x/a/two: hog/a.f32: 1 float32 values, expected 2"
    );
}

#[test]
fn a_manifest_that_is_absent_or_not_json_is_refused() {
    let folder = fixture("notjson", |_| {});
    let manifest = folder.0.join("manifest.json");
    fs::write(&manifest, "{\"format\": 2,").unwrap();
    let e = refusal(&folder.0);
    assert!(e.contains("manifest.json: not JSON ("), "{e}");
    fs::remove_file(&manifest).unwrap();
    let e = refusal(&folder.0);
    assert!(e.contains("manifest.json: cannot be read ("), "{e}");
}

#[test]
fn a_malformed_grid_is_refused() {
    let from = |v: Value| move |m: &mut Value| m["point_sets"]["two"]["from"] = v;
    let good =
        json!({"start": [0, 0, 0], "shape": [2, 1, 1], "scales": [1.0, 1.0, 1.0], "order": "F"});
    let folder = fixture("grid-good", from(good));
    assert_eq!(
        load(&folder.0).unwrap().point_sets["two"]
            .from
            .as_ref()
            .unwrap()
            .order,
        'F'
    );
    for (name, bad, want) in [
        (
            "product",
            json!({"start": [0, 0, 0], "shape": [2, 2, 1], "scales": [1.0, 1.0, 1.0]}),
            "point set two: from.shape [2, 2, 1] is not 2 points",
        ),
        (
            "order",
            json!({"start": [0, 0, 0], "shape": [2, 1, 1], "scales": [1.0, 1.0, 1.0], "order": "A"}),
            "point set two: from.order is not 'C' or 'F'",
        ),
        (
            "two",
            json!({"start": [0, 0], "shape": [2, 1, 1], "scales": [1.0, 1.0, 1.0]}),
            "point set two: from.start is not three numbers",
        ),
    ] {
        let folder = fixture(&format!("grid-{name}"), from(bad));
        assert_eq!(refusal(&folder.0), want, "{name}");
    }
}

#[test]
fn fortran_order_ravels_x_fastest() {
    // A 2 x 3 x 1 grid in C order: [x][y] = 10x + y
    let c_order = [0.0, 1.0, 2.0, 10.0, 11.0, 12.0];
    assert_eq!(
        fortran_order(&c_order, [2, 3, 1]),
        [0.0, 10.0, 1.0, 11.0, 2.0, 12.0]
    );
}

#[test]
fn a_link_out_of_the_folder_is_refused() {
    let folder = fixture("link", |_| {});
    let outside = Folder::new("link-target");
    fs::write(outside.0.join("a.f32"), bytes(&[0.25, -0.5])).unwrap();
    let link = folder.0.join("hog/a.f32");
    fs::remove_file(&link).unwrap();
    #[cfg(windows)]
    let made = std::os::windows::fs::symlink_file(outside.0.join("a.f32"), &link);
    #[cfg(unix)]
    let made = std::os::unix::fs::symlink(outside.0.join("a.f32"), &link);
    if let Err(e) = made {
        // Windows makes a symbolic link only in developer mode or as an administrator
        eprintln!("skipped: this system cannot make a symbolic link here ({e})");
        return;
    }
    let e = refusal(&folder.0);
    assert!(e.contains("stays inside the folder"), "{e}");
}

#[test]
fn a_case_refused_for_a_capability_it_does_not_need_fails() {
    let case = case_with(
        &[("noise_type", "PERLIN"), ("fractal_type", "PING_PONG")],
        "noise",
    );
    assert!(matches!(
        refused(&case, vec!["perturb".into()]),
        Verdict::Fail(m) if m == "refused for perturb, which it does not need"
    ));
    assert_eq!(
        refused(&case, vec!["fractal:PING_PONG".into()]),
        Verdict::Unsupported(vec!["fractal:PING_PONG".into()])
    );
}

#[test]
fn a_case_the_crate_refuses_as_unsupported_fails_now_every_capability_is_ported() {
    // NoiseParams::new refuses the slope-damped fractal under a warp as unsupported; the record skips it here
    let mut case = case_with(&[("noise_type", "PERLIN")], "noise");
    case.params = NoiseParams {
        fractal_type: hog_noise::FractalType::SlopeDamped,
        domain_warp: hog_noise::DomainWarpType::BasicGrid,
        ..NoiseParams::default()
    };
    let ps = common::PointSet {
        name: "two".into(),
        dims: 2,
        count: 2,
        axes: vec![vec![1.0, 2.0], vec![3.0, 4.0]],
        from: None,
    };
    let verdict = common::run(&case, &ps);
    assert!(
        matches!(&verdict, Verdict::Fail(m) if m.starts_with("refused as unsupported: ")),
        "{verdict:?}"
    );
}

#[test]
fn a_malformed_rule_fails_naming_it_rather_than_panicking() {
    let (mut case, ps) = on_two(json!({"kind": "shape", "range": [-1.0]}), vec![0.0, 1.0]);
    case.set = "original".into();
    for (rule, want) in [
        (
            json!({"kind": "shape", "range": [-1.0]}),
            "malformed rule: range is not two numbers",
        ),
        (
            json!({"kind": "shape", "std_ratio": [0.9, "x"]}),
            "malformed rule: std_ratio is not two numbers",
        ),
        (
            json!({"kind": "points", "bound": {}}),
            "malformed rule: bound.scale is not a number",
        ),
        (
            json!({"kind": "points", "bound": {"scale": 1.0}, "within": {"scale": 0.1}}),
            "malformed rule: within.fraction is not a number",
        ),
    ] {
        case.compare = rule.clone();
        assert_eq!(
            judge(&case, &ps, &[0.0, 1.0]),
            Verdict::Fail(want.into()),
            "{rule}"
        );
    }
}

/// A warp case on a point set of `dims` axes and two points, the first at x = 1000 (an allowance of 1.0 under a
/// coordinate-scaled 0.1 at frequency 0.01) and the second at x = 2 (0.1): its values are `dims` per point, row-major.
fn warp_on_two(dims: usize, set: &str) -> (common::Case, common::PointSet) {
    let mut case = case_with(&[("domain_warp", "BASIC_GRID")], "warp");
    case.set = set.into();
    case.compare = json!({"kind": "points", "bound": {"scale": 0.1, "coordinate_scaled": true}});
    case.values = vec![0.0; 2 * dims];
    let axes = [vec![1000.0, 2.0], vec![3.0, 4.0], vec![5.0, 6.0]];
    let ps = common::PointSet {
        name: "two".into(),
        dims,
        count: 2,
        axes: axes[..dims].to_vec(),
        from: None,
    };
    (case, ps)
}

#[test]
fn a_warp_case_judges_every_component_against_its_points_own_bound() {
    for dims in [2, 3] {
        let (case, ps) = warp_on_two(dims, "original");
        let last = dims - 1;
        // The first point's last component off by 0.9: within its allowance of 1.0, from its own x of 1000
        let mut ours = vec![0.0f32; 2 * dims];
        ours[last] = 0.9;
        assert_eq!(judge(&case, &ps, &ours), Verdict::Pass, "{dims}D");
        // The second point's last component off by 0.2, past its 0.1, its first component exact
        let mut ours = vec![0.0f32; 2 * dims];
        ours[dims + last] = 0.2;
        let verdict = judge(&case, &ps, &ours);
        assert!(
            matches!(&verdict, Verdict::Fail(m) if m.contains("1 of 2 points past the bound") && m.contains("point 1")),
            "{dims}D: {verdict:?}"
        );
    }
}

#[test]
fn a_warp_shape_case_is_judged_over_every_component() {
    for dims in [2, 3] {
        let (mut case, ps) = warp_on_two(dims, "original");
        case.compare = json!({"kind": "shape", "finite": true, "range": [-1.0, 1.0]});
        let mut ours = vec![0.0f32; 2 * dims];
        assert_eq!(judge(&case, &ps, &ours), Verdict::Pass, "{dims}D");
        ours[2 * dims - 1] = 2.0;
        let verdict = judge(&case, &ps, &ours);
        assert!(
            matches!(&verdict, Verdict::Fail(m) if m.contains("range")),
            "{dims}D: {verdict:?}"
        );
        ours[2 * dims - 1] = f32::NAN;
        let verdict = judge(&case, &ps, &ours);
        assert!(
            matches!(&verdict, Verdict::Fail(m) if m.contains("not finite")),
            "{dims}D: {verdict:?}"
        );
    }
}

#[test]
fn a_warp_points_case_takes_its_correlation_over_every_component_and_within_per_point() {
    for dims in [2, 3] {
        let (mut case, ps) = warp_on_two(dims, "original");
        case.values = (0..2 * dims).map(|v| v as f32).collect();
        let last = 2 * dims - 1;
        // Only the correlation can fail: the bound and the tight bound are both wide
        case.compare = json!({"kind": "points", "bound": {"scale": 100.0}, "min_correlation": 0.9,
                              "within": {"scale": 100.0, "fraction": 1.0}});
        let mut ours = case.values.clone();
        ours[last] = -50.0;
        let verdict = judge(&case, &ps, &ours);
        assert!(
            matches!(&verdict, Verdict::Fail(m) if m.contains("correlation")),
            "{dims}D: {verdict:?}"
        );
        // Only the tight bound can fail: one point of two past it, by its last component
        case.compare = json!({"kind": "points", "bound": {"scale": 100.0},
                              "within": {"scale": 0.1, "fraction": 1.0}});
        let mut ours = case.values.clone();
        ours[last] += 0.5;
        let verdict = judge(&case, &ps, &ours);
        assert!(
            matches!(&verdict, Verdict::Fail(m) if m.contains("1 of 2 points past the tight bound")),
            "{dims}D: {verdict:?}"
        );
    }
}

#[test]
fn a_gradient_case_takes_the_gradient_call_and_a_bit_off_names_point_and_component() {
    for dims in [2, 3] {
        let mut case = case_with(&[("noise_type", "PERLIN")], "gradient");
        let axes = [vec![1000.0, 2.0], vec![3.0, -4.5], vec![5.0, 6.25]];
        let ps = common::PointSet {
            name: "two".into(),
            dims,
            count: 2,
            axes: axes[..dims].to_vec(),
            from: None,
        };
        let sampler = hog_noise::Sampler::new(&case.params).unwrap();
        let ours = common::sample(&case, &ps, &sampler).unwrap();
        // The gradient call's out_gradient, dims per point: not the noise's one value per point
        let mut gradient = vec![0.0f32; dims * 2];
        let mut out = [0.0f32; 2];
        if dims == 3 {
            sampler
                .sample_points_with_gradient(&axes[0], &axes[1], &axes[2], &mut out, &mut gradient)
                .unwrap();
        } else {
            sampler
                .sample_points_with_gradient_2d(&axes[0], &axes[1], &mut out, &mut gradient)
                .unwrap();
        }
        assert_eq!(
            ours.iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
            gradient.iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
            "{dims}D"
        );
        case.values = ours.clone();
        assert_eq!(judge(&case, &ps, &ours), Verdict::Pass, "{dims}D");
        let last = dims + dims - 1;
        case.values[last] = f32::from_bits(case.values[last].to_bits() ^ 1);
        let verdict = judge(&case, &ps, &ours);
        assert!(
            matches!(&verdict, Verdict::Fail(m) if m.contains("1 of") && m.contains(&format!("point 1, component {}", dims - 1))),
            "{dims}D: {verdict:?}"
        );
    }
}

#[test]
fn a_hog_warp_case_fails_on_one_bit_in_any_component_naming_the_point() {
    for dims in [2, 3] {
        let (case, ps) = warp_on_two(dims, "hog");
        let mut ours = vec![0.0f32; 2 * dims];
        ours[dims + dims - 1] = f32::from_bits(1);
        let verdict = judge(&case, &ps, &ours);
        assert!(
            matches!(&verdict, Verdict::Fail(m) if m.contains(&format!("point 1, component {}", dims - 1))),
            "{dims}D: {verdict:?}"
        );
    }
}
