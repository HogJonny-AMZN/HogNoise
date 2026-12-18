# hog-noise-msl (Rust)

The *MSL emitter*: it writes HogNoise's [`noise.wgsl`](../../python/hog-noise/src/hog_noise/wgsl/noise.wgsl) as Metal
Shading Language through naga's library, with a binding map a host can use. naga's command line writes Metal with
placeholder bindings (`[[user(fake0)]]`) no host can bind; this crate gives binding `n` the buffer slot
`[[buffer(n)]]`, and the *sizes buffer* the slot after the last binding, the same in every kernel.

It is a tool, not a port: its one runtime dependency is naga, at the shaders' pin
(`apps/hog-noise-tools/naga-version.txt`), and it is not on crates.io (`publish = false`). The contract is the
[Metal spec](../../../Docs/superpowers/specs/2026-12-17-metal-shaders.md), S1 and S2.

## Usage

```text
hog-noise-msl <input.wgsl> <output.metal>
hog-noise-msl --version
```

`make shaders` runs it for you, through `cargo run --locked --release -q -p hog-noise-msl --`, or through the binary
`HOG_NOISE_MSL` names. `--version` prints `hog-noise-msl <version> naga <naga version>`; the emitter refuses one whose
last word is not the pin.

| Exit | When |
| --- | --- |
| 0 | It wrote the output, or printed the version |
| 1 | It refused the module (`hog-noise-msl: <why>` on stderr), or could not read the input or write the output; nothing is written |
| 2 | The arguments are not one of the two usages; the usage is on stderr |

## What it refuses

In this order, stopping at the first: a WGSL that does not parse or validate (with naga's report); a binding outside
group 0, used or not; a slot past Metal's last, 30, for a binding or for the sizes buffer; a runtime-sized global whose
index in the module is not its binding, so that the sizes buffer's `size<n>` always holds binding `n`'s length; and an
entry point naga left out.

## Tests

`cargo test -p hog-noise-msl`: `tests/translate.rs` (the bindings and each refusal), `tests/pin.rs` (`NAGA_VERSION` is
the `naga` that `Cargo.lock` locks) and `tests/cli.rs` (the binary's exit codes and messages). The gate runs them with
the workspace's other crates (`tests/test_rust_crate.py`).
