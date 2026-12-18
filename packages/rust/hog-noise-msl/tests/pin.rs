//! S2.7: `NAGA_VERSION` is the version of `naga` in the workspace's `Cargo.lock`.

use std::path::Path;

/// The `version` of the `[[package]]` named `name` in a `Cargo.lock`'s text, read by hand (no TOML dependency).
fn locked_version<'a>(lock: &'a str, name: &str) -> Option<&'a str> {
    let wanted = format!("name = \"{name}\"");
    lock.split("[[package]]").find_map(|block| {
        let mut lines = block.lines().map(str::trim);
        lines.find(|line| *line == wanted)?;
        lines
            .find_map(|line| line.strip_prefix("version = \""))
            .and_then(|rest| rest.strip_suffix('"'))
    })
}

#[test]
fn the_naga_version_is_the_one_the_workspace_locks() {
    let lock_path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../Cargo.lock");
    let lock = std::fs::read_to_string(&lock_path).unwrap();
    assert_eq!(
        locked_version(&lock, "naga"),
        Some(hog_noise_msl::NAGA_VERSION),
        "{} locks another naga",
        lock_path.display()
    );
}

#[test]
fn locked_version_reads_the_line_after_the_name_and_nothing_else() {
    let lock = "[[package]]\nname = \"naga-x\"\nversion = \"1.0.0\"\n\n[[package]]\nname = \"naga\"\nversion = \"2.0.0\"\n";
    assert_eq!(locked_version(lock, "naga"), Some("2.0.0"));
    assert_eq!(locked_version(lock, "absent"), None);
}
