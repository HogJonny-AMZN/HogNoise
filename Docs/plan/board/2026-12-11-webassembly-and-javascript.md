# WebAssembly and JavaScript, from the Rust crate

**Section:** icebox
**Owner:** none
**State:** Iceboxed
**Cost:** 1 to 2 d (after the Rust port lands)
**Verdict:** Good and cheap: the web, procedural art and three.js; WGSL already runs in WebGPU
**Raised:** [the session journal, 2026-12-11](../../journal/2026-12/2026-12-11-HogJonny-AMZN-0519.md): the owner, *"board them all, pull forward C, C#, Metal and OSL, the rest icebox"*
**Waits on:** [the Rust port](2026-12-11-rust-port.md)

A crate `packages/rust/hog-noise-wasm/` built with `wasm-bindgen`, giving JavaScript and TypeScript the sampler's calls
over typed arrays, tested in Node against the hog set bit for bit.
