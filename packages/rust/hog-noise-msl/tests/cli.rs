//! S2.8 and the plan's P7: the binary's exit codes, its messages, and that it writes nothing it should not.

use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

/// A fresh folder under the system's temporary one, removed when dropped.
struct Folder(PathBuf);

impl Folder {
    #[expect(
        clippy::unwrap_used,
        reason = "a test helper: a panic here is the calling test's failure"
    )]
    fn new(name: &str) -> Self {
        let path =
            std::env::temp_dir().join(format!("hog-noise-msl-cli-{}-{name}", std::process::id()));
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

/// A module that translates: a uniform at 0, a runtime-sized array at 1.
const GOOD: &str = "
struct P { n: u32 }
@group(0) @binding(0) var<uniform> p: P;
@group(0) @binding(1) var<storage, read_write> out: array<f32>;
@compute @workgroup_size(64)
fn run(@builtin(global_invocation_id) id: vec3<u32>) {
    if (id.x < arrayLength(&out)) { out[id.x] = f32(p.n); }
}
";

/// The binary, run with `args`.
#[expect(
    clippy::unwrap_used,
    reason = "a test helper: a binary that cannot start is the calling test's failure"
)]
fn msl(args: &[&Path]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_hog-noise-msl"))
        .args(args)
        .output()
        .unwrap()
}

/// The exit code, the first line of stderr, and whether it named `path`.
fn failed(out: &Output, path: &Path) -> (Option<i32>, bool, bool) {
    let stderr = String::from_utf8_lossy(&out.stderr);
    (
        out.status.code(),
        stderr.starts_with("hog-noise-msl: "),
        stderr.contains(&path.display().to_string()),
    )
}

#[test]
fn version_ends_with_the_naga_pin() {
    let out = Command::new(env!("CARGO_BIN_EXE_hog-noise-msl"))
        .arg("--version")
        .output()
        .unwrap();
    assert_eq!(out.status.code(), Some(0));
    let stdout = String::from_utf8(out.stdout).unwrap();
    assert_eq!(
        stdout.split_whitespace().last(),
        Some(hog_noise_msl::NAGA_VERSION),
        "{stdout}"
    );
    assert!(stdout.starts_with("hog-noise-msl "), "{stdout}");
}

#[test]
fn no_arguments_exits_2_with_the_usage() {
    let out = msl(&[]);
    assert_eq!(out.status.code(), Some(2));
    let stderr = String::from_utf8(out.stderr).unwrap();
    assert!(
        stderr.contains("hog-noise-msl <input.wgsl> <output.metal>"),
        "{stderr}"
    );
}

#[test]
fn a_refusal_exits_1_naming_it_and_writes_nothing() {
    let dir = Folder::new("refusal");
    let input = dir.0.join("in.wgsl");
    let output = dir.0.join("out.metal");
    fs::write(
        &input,
        GOOD.replace("@group(0) @binding(1)", "@group(1) @binding(1)"),
    )
    .unwrap();
    let out = msl(&[&input, &output]);
    let stderr = String::from_utf8_lossy(&out.stderr);
    assert_eq!(out.status.code(), Some(1), "{stderr}");
    assert!(stderr.starts_with("hog-noise-msl: "), "{stderr}");
    assert!(stderr.contains("group 1"), "{stderr}");
    assert!(!output.exists(), "a refusal wrote {}", output.display());
}

#[test]
fn a_missing_input_exits_1_naming_it_and_writes_nothing() {
    let dir = Folder::new("missing");
    let input = dir.0.join("no-such.wgsl");
    let output = dir.0.join("out.metal");
    let out = msl(&[&input, &output]);
    assert_eq!(failed(&out, &input), (Some(1), true, true), "{out:?}");
    assert!(!output.exists());
}

#[test]
fn an_input_that_is_not_utf8_exits_1_naming_it_and_writes_nothing() {
    let dir = Folder::new("not-utf8");
    let input = dir.0.join("in.wgsl");
    let output = dir.0.join("out.metal");
    fs::write(&input, [0xff, 0xfe, 0x00, 0x80]).unwrap();
    let out = msl(&[&input, &output]);
    assert_eq!(failed(&out, &input), (Some(1), true, true), "{out:?}");
    assert!(!output.exists());
}

#[test]
fn an_output_in_a_missing_folder_exits_1_naming_it_and_creates_nothing() {
    let dir = Folder::new("no-folder");
    let input = dir.0.join("in.wgsl");
    let missing = dir.0.join("no-such-folder");
    let output = missing.join("out.metal");
    fs::write(&input, GOOD).unwrap();
    let out = msl(&[&input, &output]);
    assert_eq!(failed(&out, &output), (Some(1), true, true), "{out:?}");
    assert!(!missing.exists(), "{} was created", missing.display());
}

#[test]
fn a_good_input_exits_0_and_writes_what_translate_returns() {
    let dir = Folder::new("good");
    let input = dir.0.join("in.wgsl");
    let output = dir.0.join("out.metal");
    fs::write(&input, GOOD).unwrap();
    let out = msl(&[&input, &output]);
    assert_eq!(out.status.code(), Some(0), "{out:?}");
    let expected = hog_noise_msl::translate(GOOD).unwrap();
    assert_eq!(fs::read_to_string(&output).unwrap(), expected);
}
