//! `hog-noise-msl`: the MSL emitter's command line. `hog-noise-msl <input.wgsl> <output.metal>` writes the input as
//! Metal Shading Language; `hog-noise-msl --version` prints the version and the naga pin (the Metal spec's S1).
//!
//! It exits 0 when it wrote the output or printed the version, 1 on a refusal or a file it cannot read or write, and
//! 2 on wrong arguments.

#![forbid(unsafe_code)]

use std::path::Path;
use std::process::ExitCode;

use hog_noise_msl::{NAGA_VERSION, translate};

/// The usage, printed on wrong arguments.
const USAGE: &str =
    "usage: hog-noise-msl <input.wgsl> <output.metal>\n       hog-noise-msl --version";

/// What a run did.
#[derive(Debug, PartialEq, Eq)]
enum Outcome {
    /// `--version`: the line to print.
    Version(String),
    /// The output was written.
    Wrote,
}

/// Whether `args`, the arguments after the program's name, are one of the two usages.
fn usable(args: &[String]) -> bool {
    matches!(args, [flag] if flag == "--version")
        || matches!(args, [input, _] if input != "--version")
}

/// One run on `args`, which `main` has checked are usable: the logic, apart from printing and the exit. `Err` is the
/// message: a refusal, or a file it could not read or write. The output is written only after `translate` returns.
fn run(args: &[String]) -> Result<Outcome, String> {
    match args {
        [flag] if flag == "--version" => Ok(Outcome::Version(format!(
            "hog-noise-msl {} naga {NAGA_VERSION}",
            env!("CARGO_PKG_VERSION")
        ))),
        [input, output] => {
            let (input, output) = (Path::new(input), Path::new(output));
            let bytes = std::fs::read(input)
                .map_err(|e| format!("cannot read {}: {e}", input.display()))?;
            let wgsl = String::from_utf8(bytes)
                .map_err(|e| format!("{} is not UTF-8: {e}", input.display()))?;
            let msl = translate(&wgsl).map_err(|e| e.to_string())?;
            std::fs::write(output, msl)
                .map_err(|e| format!("cannot write {}: {e}", output.display()))?;
            Ok(Outcome::Wrote)
        }
        _ => Err(USAGE.to_owned()),
    }
}

/// The binary's output, to stdout.
#[expect(clippy::print_stdout, reason = "the binary's output: the version line")]
fn say(text: &str) {
    println!("{text}");
}

/// The binary's complaints, to stderr.
#[expect(
    clippy::print_stderr,
    reason = "the binary's output: the usage and its refusals"
)]
fn complain(text: &str) {
    eprintln!("{text}");
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if !usable(&args) {
        complain(USAGE);
        return ExitCode::from(2);
    }
    match run(&args) {
        Ok(Outcome::Version(line)) => {
            say(&line);
            ExitCode::SUCCESS
        }
        Ok(Outcome::Wrote) => ExitCode::SUCCESS,
        Err(message) => {
            complain(&format!("hog-noise-msl: {message}"));
            ExitCode::from(1)
        }
    }
}
