# Testing: HogNoise's additions

**Status:** Living. Extends [testing.md](testing.md): these rules add to it and never weaken it.

## The vectors are the oracle

[`vectors/`](../../vectors/README.md) holds two reference sets as raw float32 and one manifest: `original/`, captured from
the original libraries (`fnl/` from `pyfastnoiselite`, `fns/` from `pyfastnoisesimd`, the domain warp from the C++ harness in
`apps/hog-noise-tools/noise_oracle`), and `hog/`, this package's numpy rendering, which every rendering must match bit for bit. The suite
reads them through `hog_noise.conformance`. An advisory difference past `tight` (or with correlation below 0.99) writes a
comparison sheet under `vectors/reports/` and waits for a human verdict in `accepted.json`; it never fails the build.
**Never loosen a bound or edit a vector to make a test pass.** A kernel change that moves a value fails the hog set until
`uv run hog-noise-vectors` (the hog set) is rerun, and that rerun is a decision the pull request records.
[NOTICE](../../NOTICE) says where each original set came from.

## Generated files are never edited by hand

- `Docs/noise/GALLERY.md` and its sheets come from `uv run hog-noise-gallery`; `apps/hog-noise-tools/tests/test_noise_gallery.py`
  fails when the page falls behind the enums.
- `vectors/manifest.json` and every `.f32` file come from `hog-noise-vectors` (`--set hog` anywhere numpy is;
  `--set original` where the bindings are), which recomputes every digest; `load` refuses a hand-edited file.
- `vectors/portability.md` is rewritten by a full-environment test run (numba and `pyfastnoiselite` both
  installed) in one process: `uv run pytest -n 0 packages/python/hog-noise/tests/test_kernels.py`. A partial run skips
  the writer on purpose, so a numpy-only run cannot replace the full table with a partial one; so does a run split across
  pytest-xdist workers, the default `-n auto`, whose writer sees only its own worker's rows (ledger P-15).
- `vectors/tolerance/wgpu.json`, `vectors/portability-gpu.md` and a GPU record's `record.md` come from
  `hog-noise-measure-gpu derive`, and each GPU adapter's measurement record under `vectors/reports/gpu/<commit>/` from
  `hog-noise-measure-gpu run`.
- Every file in `packages/python/hog-noise/src/hog_noise/shaders/` but `__init__.py` and `README.md` comes from
  `make shaders` (`hog-noise-emit-shaders`), below.

## The emitted shaders

`noise.wgsl` is the source; naga's HLSL, GLSL and SPIR-V of it, the MSL emitter's Metal, `tables.f32` and
`manifest.json` are generated. Three things hold them:

- **The drift tests** (`packages/python/hog-noise/tests/test_shaders.py`, every `tests.yml` leg): the manifest names the
  current WGSL's hash, every file matches its manifest entry, and `tables.f32` is `tables.binding_table()`. Each was seen
  to fail on a one-character change. They fail with "make shaders".
- **The regeneration job** (`shaders.yml`, `regenerate`): on every push it builds the pinned naga-cli and the MSL
  emitter, emits, and fails on any difference or new file. It catches what the drift tests cannot: a shader edited by
  hand together with its hash.
- **The compile jobs** (`shaders.yml`, `hlsl`, `glsl-spirv` and `metal`): `hog-noise-compile-shaders` runs FXC
  (`cs_5_0`) and DXC (`cs_6_0`) on every entry point on Windows, `glslangValidator` on each GLSL file and `spirv-val` on
  the SPIR-V on Ubuntu, and Apple's `metal` (`-std=macos-metal2.1 -Werror -Wno-unused-const-variable`) then
  `metallib` on `noise.metal` on macOS, downloading Xcode's Metal toolchain first when it is not installed; a failed
  `metal` skips `metallib`.

Regenerating locally needs the pinned naga-cli, the version in `apps/hog-noise-tools/naga-version.txt`; the emitter
refuses any other, with nothing written. **`HOG_NOISE_NAGA`** points at it when the `naga` on `PATH` is another version:
`cargo install naga-cli --version 29.0.2 --locked --root <folder>`, then `HOG_NOISE_NAGA=<folder>/bin/naga make shaders`.
It needs Rust's `cargo` too, for the MSL emitter, which `make shaders` builds and runs with
`cargo run --release -p hog-noise-msl` (about 35 s cold, then cached); **`HOG_NOISE_MSL`** names a built one instead.
A second run changes nothing. The emitter's own tests (`apps/hog-noise-tools/tests/test_emit_shaders.py`) drive it with
a fake naga and a fake MSL emitter, so they need neither.

## The environments that must pass

Four, because each catches what the others cannot: Python 3.13 with every extra; Python 3.11 with numpy 1.26 (the library
floor: Maya 2026, Houdini 21 and Unreal 5.8); Python 3.13 with numpy 2.3 (Blender 5.2); and numpy alone, with no extras,
which proves the package stands on its one runtime dependency. The two host legs are [the DCC hosts](compatibility-matrix-project.md)'
own Python and numpy, and `test_dcc_host_floors.py` keeps the declared floors on the oldest host's. A test that names the
best rung it expects computes it from what is installed (`HAVE_NUMBA`, `_have_fastnoiselite()`).

And three for the `wgpu` rung, each Python 3.13 with the `dev` and `gpu` extras on the hosted runner's own adapter, so
CI runs the GPU tests with no GPU of ours: Windows with Direct3D 12's WARP ("Microsoft Basic Render Driver"), Ubuntu
with Mesa's llvmpipe Vulkan driver (`mesa-vulkan-drivers`), and macOS with the "Apple Paravirtual device" on Metal, a
virtual GPU. Each pins its back end with `WGPU_BACKEND_TYPE` and fails in its Adapter step if the device is on another,
sets `HOG_NOISE_REQUIRE_GPU=1`, and after the tests measures the rung with `hog-noise-measure-gpu run` (even when a test
failed), kept as the run's artifact. The macOS leg runs `pytest packages apps`: the template's own tests fail there on
a case-insensitive file system bug ([ai-first-template issue #265](https://github.com/HogJonny-AMZN/ai-first-template/issues/265)).
The other legs install no `wgpu`, and their GPU tests skip with the reason.

## The GPU tests

`test_gpu.py` and the `wgpu` tests of `test_package_boundary.py` need `wgpu` and a GPU adapter; without them they skip,
naming why ("wgpu is not installed: install hog-noise[gpu]", "no adapter: ...").

- **`uv run --group gpu pytest`** installs `wgpu` (the root `gpu` group) and runs them. A plain `uv run pytest` does not
  remove a `wgpu` already installed, because `uv run` syncs inexactly; a run without it is
  `uv run --exact pytest`. A later `--group gpu` puts it back.
- **`HOG_NOISE_REQUIRE_GPU=1`** turns those skips into failures, so a leg that loses its adapter cannot go green. The three
  GPU legs set it; set it locally to prove a run really used the GPU.
- **`HOG_NOISE_WGPU_ADAPTER`** picks the adapter: the first whose name contains it, ignoring case, instead of wgpu's
  default. On Windows, `HOG_NOISE_WGPU_ADAPTER="Microsoft Basic Render Driver"` runs the suite on WARP beside a real GPU.
  A name that matches nothing is "no adapter", naming the ones found. One device is made per process, so set it before
  the run.
- **The judge is `vectors/tolerance/wgpu.json`**, through `conformance.check(..., tolerance=...)`. Its numbers come only
  from `hog-noise-measure-gpu derive` over the committed record, and `apps/hog-noise-tools/tests/test_measure_gpu.py` recomputes them: a number
  edited by hand fails it. A rule a GPU adapter fails is a measurement finding to record, never a number to loosen in
  the same change ([vectors/README.md](../../vectors/README.md), *Tolerance files*). Re-measuring is
  `uv run --group gpu hog-noise-measure-gpu run` on each local adapter, CI's three records (WARP, llvmpipe and Metal) downloaded into the same
  `vectors/reports/gpu/<commit>/`, then `uv run hog-noise-measure-gpu derive vectors/reports/gpu/<commit>`. A record holds
  fresh points too (65,536 a case), so `run` takes 30 s to 2 min an adapter here (the 5090, WARP) and about as long on
  CI's legs. Measure every adapter at one commit: `derive` stops on a folder mixing records with and without fresh
  points, but it does not compare their commits.

What the GPU tests do not show, found while building the rung
([the plan](../superpowers/plans/2026-11-14-gpu-port.md), Tasks 7, 10 and 12):

- **NoiseLookup through any noise but OpenSimplex2 is ported and compared by no hog case**: every `noiselookup` case
  looks up OpenSimplex2.
- **The grid features are judged as discrete.** A `genasgrid` point sits on the lattice, where classic Simplex and
  OpenSimplex2 choose a corner on a tie that float32 and float64 round opposite ways, so a few points jump. The rule
  counts them; it cannot tell a new jump of the same size from those.
- **An adapter's compiler can be wrong.** WARP computed the single domain warp wrongly, and differently from run to run,
  when the shader had the CPU's separate single-warp branch; the shader runs it as the progressive loop with a count of
  one, which is the same arithmetic. A shader change that looks equivalent is not proven until it passes on every adapter, WARP's CI leg among them.

## The Rust crate

`tests/test_rust_crate.py` runs the workspace's three crates, `packages/rust/hog-noise`, its C interface
`packages/rust/hog-noise-c` and the MSL emitter `packages/rust/hog-noise-msl` (`cargo fmt --check`, `clippy -D
warnings`, and `cargo test` in both profiles) from the tests stage, so `make check` runs them ([the Rust
spec](../superpowers/specs/2026-12-12-rust-port.md), R5; [the C interface's
spec](../superpowers/specs/2026-12-16-a-c-interface.md), S9).

- **`HOG_NOISE_REQUIRE_CARGO=1`** makes a missing `cargo` a failure. Only `ci.yml`'s `check` job sets it, after
  installing the toolchain `rust-toolchain.toml` pins.
- **`CI` set without it** (`tests.yml`'s legs) skips the test, naming the job that runs it.
- **Locally** it runs where `cargo` is on `PATH`, and skips with "cargo not on PATH" where it is not.
- **A C and a C++ compiler** must be where the Rust tests run: `hog-noise-c`'s drivers test fails, naming the one
  missing, rather than skipping ([the design's CI11](../design/2026-12-16-a-c-interface.md)). MSVC on Windows, which
  `rustc` already needs; gcc and g++ on Linux.
- **No whitespace in the clone's path.** The drivers read a case list of space-separated words, so the drivers test
  fails, naming the path, when the clone or its `target/` sits under a folder with a space in its name ([the C
  interface's spec](../superpowers/specs/2026-12-16-a-c-interface.md), S8.1). Clone to a path without one.
  [Quoting the paths](../plan/board/2026-12-17-c-drivers-under-a-path-with-spaces.md) is on the Icebox.
- **Reverting a mutation** in a Rust file: edit it back, or touch it. A copy that keeps the old time stamp leaves
  `cargo` reusing the mutated build.

## The host harnesses

The emitted shaders run in `hog_noise_tools.hosts` (`apps/hog-noise-tools/README.md`, *Hosts*), judged by
`vectors/tolerance/wgpu.json` like the rung, never by a file of their own.

- **`HOG_NOISE_REQUIRE_HOST`** names the hosts whose absence fails instead of skipping, comma-separated. The three GPU
  legs of `tests.yml` set it to `spirv-naga`; `hosts.yml`'s `glsl` job, on Ubuntu with Mesa's llvmpipe through EGL, sets
  it to `glsl,spirv-naga`, with wgpu pinned to OpenGL (`WGPU_BACKEND_TYPE`) and its Adapter step asserting it: lavapipe,
  Mesa's Vulkan driver, is also named llvmpipe. A name that is no host fails the run, so a misspelling cannot require nothing.
- **`HOG_NOISE_HOST_TARGET`** is part of the target line a host must run on: each GPU leg sets its pinned back end, the
  `glsl` job `llvmpipe`, the `hlsl` job `Microsoft Basic Render Driver` (WARP). A host on anything else fails before its
  first dispatch (the project ledger's P-22).
- **The `hlsl` job builds the HLSL harness** (`apps/hog-noise-tools/hosts/hlsl/build.bat`) and requires
  `hlsl-d3d11,hlsl-d3d12`. Nothing else builds it, so `tests.yml`'s Windows legs skip both hosts: those legs have MSVC
  but did not ask for them. It runs `-n 0`, so FXC compiles the five entry points once per host, not once per worker.
- **The `spirv-vulkan` job builds the Vulkan harness** (`apps/hog-noise-tools/hosts/vulkan/build.sh`, g++ against
  `libvulkan-dev`) on Ubuntu with `mesa-vulkan-drivers`, and requires `spirv-vulkan` on `llvmpipe`. The harness is
  Vulkan alone and opens only a CPU device, so the name llvmpipe there is lavapipe. Its `test_frames` cases hold it to
  the same refusals as the HLSL harness, since both include `hosts/frames.h`.
- **The `metal` job builds the Metal harness** (`apps/hog-noise-tools/hosts/metal/build.sh`, clang++ with `-Werror`
  against the Metal framework) on macOS, downloads Xcode's Metal toolchain if `metal` is missing, and requires `metal`
  on `Apple Paravirtual device`. The harness opens the default Metal device alone, which on the runner is Apple's
  paravirtual GPU. It runs `-n 0` and `-rA`. `metal` and `metallib` build `noise.metal` on every `open_host`, so
  about six times a job: once for `test_hosts.py`'s host, twice in `test_frames.py` (its `opened` and `fresh`
  fixtures), once in `test_metal.py`'s close test, and once for each of P3's and P5's altered sources. Each compile
  takes seconds.
- **The `glsl` job installs the `gpu` extra too.** It is the one job with moderngl and wgpu together, so
  `test_a_gl_host_builds_after_wgpu_has_enumerated_its_adapters` runs there, and fails rather than skips if wgpu goes
  missing. It reports every test by name (`-rA`).
- **Bit for bit.** `spirv-naga` must equal the rung exactly on Vulkan, D3D12 and OpenGL (it runs on OpenGL in the `glsl` job,
  where wgpu finds llvmpipe). Elsewhere that test is an expected
  failure, not strict: on Metal `sample_points_3d` differs by up to 3.58e-7, within the tolerance.
