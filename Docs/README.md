# Docs

**Status:** Living

| Read this | For |
| --- | --- |
| [design/2026-11-01-north-star-roadmap.md](design/2026-11-01-north-star-roadmap.md) | the north star and the roadmap to it (Accepted 2026-11-23, gate G2 closed) |
| [design/2026-11-02-conformance-harness.md](design/2026-11-02-conformance-harness.md) | the conformance harness and the portable vectors (Accepted 2026-11-11) |
| [design/2026-11-20-gpu-fast-track-account.md](design/2026-11-20-gpu-fast-track-account.md) | the GPU fast track accounted for: each claim with its evidence, each gap with a proposed verdict and cost (Proposed) |
| [design/2026-11-22-noise-in-materialx.md](design/2026-11-22-noise-in-materialx.md) | noise in MaterialX: what it defines, how far its generators and hosts agree, and where HogNoise fits, with options (Accepted: option C, MaterialX as a third original library first) |
| [superpowers/specs/2026-11-11-conformance-harness.md](superpowers/specs/2026-11-11-conformance-harness.md) | the conformance harness spec: the folder, the manifest, the cases, the module, the acceptance checks (Accepted 2026-11-12; built) |
| [superpowers/plans/2026-11-14-gpu-port.md](superpowers/plans/2026-11-14-gpu-port.md) | the GPU port plan: eighteen tasks, test first, from the CI adapter probe to the measured tolerance (Accepted 2026-11-14) |
| [superpowers/plans/2026-11-12-conformance-harness.md](superpowers/plans/2026-11-12-conformance-harness.md) | the conformance harness plan: fifteen tasks, test first, from `NoiseParams.to_dict` to the pull request (Accepted 2026-11-12; built) |
| [superpowers/specs/2026-11-15-emitted-languages.md](superpowers/specs/2026-11-15-emitted-languages.md) | stage 3's spec: HLSL, GLSL and SPIR-V from the WGSL by naga, shipped in the package, checked in CI (Accepted 2026-11-15) |
| [superpowers/plans/2026-11-17-emitted-languages.md](superpowers/plans/2026-11-17-emitted-languages.md) | stage 3's plan: the tools into an app, then the emitter, the shaders module and the CI jobs, in two pull requests (Accepted 2026-11-17; built) |
| [superpowers/plans/2026-11-23-emitted-shaders-ci-proof.md](superpowers/plans/2026-11-23-emitted-shaders-ci-proof.md) | the CI proof's first pull request: the host harness, `noise.spv` through wgpu and the GLSL in moderngl, held to the vectors; nine tasks (Accepted 2026-11-23; built) |
| [superpowers/plans/2026-11-23-the-emitted-hlsl-on-warp.md](superpowers/plans/2026-11-23-the-emitted-hlsl-on-warp.md) | the CI proof's second pull request: `noise.hlsl` through FXC on D3D11 and DXC on D3D12, on WARP, in a C++ harness; eight tasks, trial-run before it was proposed (Accepted 2026-11-23) |
| [superpowers/specs/2026-11-14-gpu-port.md](superpowers/specs/2026-11-14-gpu-port.md) | the GPU port spec: the `wgpu` rung, the WGSL shader, the tolerance file, CI on software adapters, the acceptance checks (Accepted 2026-11-14) |
| [../vectors/README.md](../vectors/README.md) | the reference vectors' format, for a reader with no Python: files, manifest, case ids, comparisons, bounds |
| [../spec/PORTING.md](../spec/PORTING.md) | writing a port: what it reads in `spec/` and `vectors/`, the contracts, what its tests must cover, where it lives |
| [../packages/rust/hog-noise/README.md](../packages/rust/hog-noise/README.md) | the Rust port: the crate, what it covers, its calls, how its tests run |
| [superpowers/specs/2026-12-12-rust-port.md](superpowers/specs/2026-12-12-rust-port.md) | the Rust port's spec: the crate, its interface, the arithmetic, the proof, the three increments (Accepted 2026-12-12) |
| [superpowers/plans/2026-12-12-rust-port-increment-1.md](superpowers/plans/2026-12-12-rust-port-increment-1.md) | the Rust port's first increment: the crate, its proof and the smooth noises, nine tasks (Accepted 2026-12-12; built) |
| [../packages/csharp/HogNoise/README.md](../packages/csharp/HogNoise/README.md) | the C# port, for Unity and Godot: the library, what it covers, its calls, its contract, how its tests run |
| [superpowers/specs/2026-12-20-a-csharp-port.md](superpowers/specs/2026-12-20-a-csharp-port.md) | the C# port's spec: the library, its interface, the arithmetic, the proof, the gate, the three increments (Accepted) |
| [superpowers/plans/2026-12-21-csharp-port-increment-1.md](superpowers/plans/2026-12-21-csharp-port-increment-1.md) | the C# port's first increment: the library, its proof and the smooth noises, ten tasks (Accepted 2026-12-21) |
| [findability.md](findability.md) | who searches for HogNoise and why, and the surfaces (README, topics, metadata, llms.txt) that must say so |
| [noise/GALLERY.md](noise/GALLERY.md) | every noise type rendered, generated from the enums |
| [decisions/ADR-007-noise-kernels-port.md](decisions/ADR-007-noise-kernels-port.md) | why a port rather than a binding, with the measurements |
| [decisions/ADR-008-numba-optional-and-benchmarked.md](decisions/ADR-008-numba-optional-and-benchmarked.md) | numba is optional, and only where a benchmark says so |
| [decisions/ADR-009-backend-ladder.md](decisions/ADR-009-backend-ladder.md) | the ladder: one capability, ordered rungs, an override that never falls through |
| [standards/failure-modes.md](standards/failure-modes.md) | the framework's ledger, from the template: how the work has gone wrong, as triggers |
| [PYTHON_UPGRADE_AND_FASTNOISE.md](PYTHON_UPGRADE_AND_FASTNOISE.md) | the original planning document; section 4 specifies the kernel |
| [DETAILED_FASTNOISE_PERF.md](DETAILED_FASTNOISE_PERF.md) | the performance measurements |
| [standards/failure-modes-project.md](standards/failure-modes-project.md) | this project's ledger: how the process went wrong here (P-1 onwards) |
| [standards/python-project.md](standards/python-project.md), [testing-project.md](standards/testing-project.md), [definition-of-done-project.md](standards/definition-of-done-project.md) | HogNoise's additions to the template's standards: the package boundary, the vectors as the oracle, claims that follow the vectors |
| [plan/board/README.md](plan/board/README.md) | how a ticket is written |
| [standards/rust.md](standards/rust.md) | writing Rust (the crate at `packages/rust/hog-noise/`): `python.md` translated, its lints, and HogNoise's port rules |
| [standards/csharp.md](standards/csharp.md) | writing C# (the port at `packages/csharp/HogNoise/`): `python.md` translated, its analyzers, and HogNoise's port rules |
| [standards/wgsl.md](standards/wgsl.md) | writing WGSL (`noise.wgsl`, the one shader written by hand): its comments, names, arithmetic and layout, the host's checks, the checks that hold it, and what a change to the shader must also do |
| [standards/layout.md](standards/layout.md) | adding an app or a library, or asking where code lives: the workspace members (the library is `packages/python/hog-noise/`) |
| [standards/workflow.md](standards/workflow.md), *How to ask* | asking for something you have not thought through yet: say it is just the gist, and the answer is the options, their pros and cons and a recommendation, not a build |
| [../.agents/skills/NOTICE.md](../.agents/skills/NOTICE.md) | asking where a skill's text came from, or under what licence: the skills adapted from another pack, its copyright line and its permission text |
| the `journal-rollup` skill, [../.agents/skills/journal-rollup/SKILL.md](../.agents/skills/journal-rollup/SKILL.md) | writing up what a week's work came to: a draft report of a week of the journal, or of a range of days, for a person to edit |
| [standards/compatibility-matrix.md](standards/compatibility-matrix.md) | which coding harnesses the framework supports, and how well |
| [standards/compatibility-matrix-project.md](standards/compatibility-matrix-project.md) | the DCC hosts HogNoise imports into, on their own Python and numpy: the floors, the CI points, what is supported |
| [standards/harness-probes.md](standards/harness-probes.md) | the conformance probe each enabled harness must pass |
| [knowledge/ai-first-framework-graph.md](knowledge/ai-first-framework-graph.md) | the framework's documents and checks, as a graph |

## These came from another project

The three ADRs, the planning document and the performance note were written in the private project this code was cut
from (LargeWorlds), before HogNoise existed. They are kept as the record of the decisions, so they still say
`large_worlds`, `FastNoiseSignal` and the old module paths. Read `large_worlds.signals.noise_kernels` as `hog_noise`,
`large_worlds.backends` as `hog_noise.backends`, and the override variable as `HOG_NOISE_BACKEND_<CAPABILITY>`. The
`legacy_numpy` rung they describe was not carried over. [../PROVENANCE.md](../PROVENANCE.md) lists what changed.
