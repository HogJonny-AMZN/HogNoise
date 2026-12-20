# Metal, increment 2: the Metal host: the plan

**Status:** Accepted 2026-12-18 by the owner's merge of [PR #126](https://github.com/HogJonny-AMZN/HogNoise/pull/126) (`65c79b7`, 16:11 UTC), P1 to P7 as written; built by the builder session and landed in [PR #129](https://github.com/HogJonny-AMZN/HogNoise/pull/129) (`f5c92a7`). Proposed the same day. Written from [the spec](../specs/2026-12-17-metal-shaders.md), Accepted 2026-12-18 by
the owner's merge of [PR #124](https://github.com/HogJonny-AMZN/HogNoise/pull/124) (`4fe2522`), S1 to S11. Its
increment 2 is S8 to S11. The spec rests on [the design](../../design/2026-12-17-metal-shaders.md), MS8 and MS9.
[Increment 1's plan](2026-12-18-metal-increment-1.md) was accepted by
[PR #125](https://github.com/HogJonny-AMZN/HogNoise/pull/125). P1 to P7 below are recommendations, and a merge of this
plan's pull request accepts them as written. The build ticks each step as it lands.
**Board:** [`2026-12-11-metal-shaders`](../../plan/board/2026-12-11-metal-shaders.md)

**Goal:** an Objective-C++ harness that loads the offline `metallib` of `noise.metal`, binds it as the shaders' README
says, and dispatches it on the macOS runner's Apple Paravirtual device. Every check in `test_hosts.py` passes for the
`metal` host there, the hog set within `vectors/tolerance/wgpu.json` among them.

**Who builds it:** the builder session, in its own worktree, on `feat/metal-host` from `main`, **after increment 1 has
landed**. This plan uses increment 1's names: `noise.metal`, the manifest's `msl` block,
`compile_shaders.metal_tool()` and `metal_commands`, and `shaders.LANGUAGES` with `metal`. If increment 1's build
changed any of them, its spec section *What the build found* says so, and the build follows that. One pull request.

## Before you start

- Read [the spec](../specs/2026-12-17-metal-shaders.md) whole. S8 to S11 are the text the build is checked against,
  and its *What the build found*, from increment 1, comes first where they differ.
- Read the Vulkan host as the pattern: `hosts/vulkan.py`, `tests/hosts/test_vulkan.py`, `hosts/vulkan/build.sh` and
  `hosts/vulkan/vulkan_host.cpp`. Read `hosts/frames.h` whole, since the harness's loop, refusals and frames are its
  own and unchanged. Read `hosts/hlsl.py`'s `compile_entry_points` as the pattern for a compile in a temporary folder.
- Read the ledger's P-35 to P-40 in [failure-modes-project.md](../../standards/failure-modes-project.md), as increment
  1's plan lists them.
- **No Mac here.** The harness compiles and runs only on CI's `macos-latest`, so every change to `metal_host.mm` is a
  push and a CI run, and every push needs the owner's go in your session. Write the harness whole before the first
  push, read it against S8 and P2 line by line, and say in the pull request how many CI round trips it took.
- Test first in every task that has a test here, with stubs so that a test fails on its assertion, not on a missing
  name, as increment 1's plan says.

## Files

As the spec's *The files* says, increment 2's rows, with these names fixed here so every task uses the same one:

- **`apps/hog-noise-tools/src/hog_noise_tools/hosts/metal.py`**:
  - `NAME = "metal"`, `HARNESS_DIR`, `SOURCE` (`metal_host.mm`) and `EXE` (`metal_host`);
  - `harness() -> Path`, `compile_metallib(source: str) -> bytes` and `open_host() -> Harness`.
  - It imports the compile gate as a module, `from hog_noise_tools import compile_shaders`, and calls
    `compile_shaders.metal_tool()` and `compile_shaders.metal_commands(...)` through it, so the tests monkeypatch the
    module's attributes.
- **`apps/hog-noise-tools/hosts/metal/metal_host.mm`**: one `struct Metal : frames::Backend`, an
  `open_backend(const std::string& api)` and `int main(int argc, char** argv) { return frames::serve(argc, argv,
  open_backend); }`, as `vulkan_host.cpp` 340 to 347 has. Its messages, so the tests can match them (P2):
  - `unknown --api <api>: metal`;
  - `no Metal device` (status 2, `frames::Unavailable`);
  - `newLibraryWithData (<entry>) failed: <Metal's description>`;
  - `newFunctionWithName (<entry>): no such function in the library`;
  - `newComputePipelineState (<entry>) failed: <Metal's description>`;
  - `<entry> allows <n> threads per threadgroup, not 64` (P3);
  - `the command buffer failed: <Metal's description>`.
- **`apps/hog-noise-tools/hosts/metal/build.sh`**: S8's `clang++` line, with the header comment `vulkan/build.sh`
  has.
- **`apps/hog-noise-tools/tests/hosts/test_metal.py`**: a `built` fixture and a `_harness(exe, programs)` helper, as
  `test_vulkan.py` has.

## Decisions

| # | Decision | Recommendation | Why | The alternative |
| --- | --- | --- | --- | --- |
| P1 | The order | The module and its tests on every system; the harness and its macOS tests; the hosts job; the documents; close-out with the CI runs | The module's tests run here and in every leg; the harness's run only on the macOS job, so it comes after what can be proven locally | The harness first, which no machine here can compile |
| P2 | The harness's messages | The seven texts in *Files* | The tests match them, and each names the entry point it is about, as Vulkan's `vkCreateComputePipelines (sample_grid) failed` does | Metal's descriptions alone, which name no entry point |
| P3 | A pipeline that allows fewer than 64 threads per threadgroup | Refused at init, status 1, naming the entry point (`maxTotalThreadsPerThreadgroup`) | The README's dispatch is 64 threads per threadgroup. A pipeline that cannot take them would fail at dispatch or run fewer, far from the cause | No check: Metal reports it at dispatch, if at all |
| P4 | Five libraries | Each of the five programs is loaded with its own `newLibraryWithData`, though the five are the same bytes | The frames carry one program per entry point, as for every harness, and five loads at init cost nothing a test measures | One library, reused for the five names, which makes the harness depend on the five being identical |
| P5 | The library without a function, for S10's macOS test 2 | `compile_metallib` on `noise.metal` with `kernel void sample_grid(` replaced by `kernel void sample_gri_(`, given for all five programs | The harness then asks for `sample_grid` in a valid library that lacks it, as `test_vulkan.py` renames it in the SPIR-V | A hand-written Metal file, which tests a source nobody ships |
| P6 | Three places the spec missed | The tools' `README.md` host table gains a `metal` row; `testing-project.md` gains a bullet for the `metal` job beside the `spirv-vulkan` one (141); `hosts.yml`'s header comment names the Metal host among those only it builds | Each lists the hosts, and would otherwise say there are five | Leave them, and the docs say five hosts after there are six |
| P7 | `test_frames.py` | `metal` joins its `HARNESSES` and `OPENERS` | Its docstring holds every C++ harness built here to `frames.h`'s refusals, and the Metal harness includes the same header. The spec did not say | Leave it out, and the Metal harness's frame refusals go untested |

## Tasks

### Task 1: `hog_noise_tools.hosts.metal` and its tests on every system (S9, S10's first five)

**Built** in `ded3741`: the five failed on the module's absence, then passed; the unknown-host test failed once `metal` joined `HOSTS` and passed on `no-such-host`. `test_metal.py`'s four macOS tests landed in the same commit, skipping here.

- [x] `tests/hosts/test_metal.py` first, the five tests S10 lists for every system:
  1. With `metal.sys.platform` set to `"linux"`, `harness()` raises `HostUnavailable` matching `Metal needs macOS`.
  2. With the platform `"darwin"` and `EXE` in an empty `tmp_path`, it raises matching `not built: run .*build\.sh`.
  3. With the platform `"darwin"`, a harness older than `SOURCE` or `FRAMES` raises matching
     `older than <name>: run .*build\.sh`. This is parametrized as `test_vulkan.py`'s is, with `os.utime`.
  4. `compile_metallib("…")` with `compile_shaders.metal_tool` monkeypatched to return None raises
     `HostUnavailable("Xcode's Metal toolchain is not here: xcodebuild -downloadComponent MetalToolchain")`, matched
     on `MetalToolchain`.
  5. With `metal_tool` returning `"/bin/xcrun"` and `metal.subprocess.run` returning a `CompletedProcess` with exit 1
     and `error: expected ';'` on stderr, `compile_metallib` raises `RuntimeError` carrying that text, and not
     `HostUnavailable`.
  - Against a stub `metal.py` whose functions return without raising, all five must fail on their `pytest.raises`.
- [x] `metal.py` as S9 says:
  - `harness()` checks `sys.platform != "darwin"` first, then calls `built(EXE, (SOURCE, FRAMES), HARNESS_DIR /
    "build.sh")`.
  - `compile_metallib` writes `source` LF to `noise.metal` in a `tempfile.TemporaryDirectory(prefix="hog-noise-metal-")`,
    runs `metal_commands(xcrun, str(src), str(air), str(lib))`'s two calls in order with `timeout=compile_shaders.TIMEOUT`, and
    returns `lib`'s bytes. Its refusals are named as in `hlsl.py`: a timeout, a non-zero exit with the tool's output,
    and an exit 0 with no output file, each a `RuntimeError`.
  - `open_host()` calls `harness()` first, so a missing harness skips before the compile. Then it logs, compiles
    `verified("metal")` and returns the `Harness` S9 gives.
- [x] `HOSTS` gains `"metal": "hog_noise_tools.hosts.metal"`. `verified` needs no change: it returns text for
  every language but `spirv`.
- [x] `test_shared.py`'s `test_an_unknown_host_is_refused_naming_the_known_ones` (73) uses `"metal"` as its unknown
  host, so it breaks when `metal` joins `HOSTS`. It takes `"no-such-host"`, and its match becomes
  `glsl, hlsl-d3d11, hlsl-d3d12, metal, spirv-naga, spirv-vulkan`, the sorted list `open_host` names
  (`hosts/__init__.py` 155). Seen to fail once `HOSTS` has `metal`, then pass.
- [x] `test_frames.py`'s `HARNESSES` gains `"metal": (metal, "metal")` and `OPENERS` gains `"metal": metal.open_host`
  (P7). Here they skip with the harness unavailable.
- [x] `uv run pytest apps/hog-noise-tools/tests/hosts -q`: the five pass, and `test_hosts.py`'s and `test_frames.py`'s
  `metal` cases skip here with `metal: Metal needs macOS`, and do not fail.

### Task 2: the harness and its macOS tests (S8, S10's macOS four, P2 to P5)

**Built** in `ab7ae70` (the stub, `build.sh`, `.gitignore`) and `f869a08` (the real harness). The harness makes every buffer before the command buffer and its encoder, so a failed allocation never leaves an encoder open, and throws only after its autorelease pool has drained.

- [x] `test_metal.py` gains the four macOS tests S10 lists, each with the `built` fixture, which skips where the
  harness is unavailable:
  1. `[b"abc"] * 5` as the programs raises `RuntimeError` matching `newLibraryWithData \(sample_points_3d\) failed`.
  2. P5's library, five times, raises `RuntimeError` matching
     `newFunctionWithName \(sample_grid\): no such function`.
  3. `--api vulkan` raises `RuntimeError` matching `unknown --api vulkan: metal`.
  4. `open_host()`, then `close()`: the process's `returncode` is 0.
  - Here they skip, which proves nothing. Each is seen to fail on the macOS job, against the stub harness of the next
    step, before it passes (Task 4).
- [x] `metal_host.mm` as S8 says, under ARC, written from the README and `frames.h` alone. Each item is S8's:
  - `open_backend` refuses any API but `metal`.
  - The constructor takes `MTLCreateSystemDefaultDevice()`, throws `frames::Unavailable("no Metal device")` when it
    is nil, and sets `target` to `<device.name> (Metal)`.
  - Every buffer is `newBufferWithBytes:length:options:` (or `newBufferWithLength:options:` for `OUT`), not
    `setBytes`. The bodies of `load` and `run` are each in an `@autoreleasepool`: `frames::serve`'s loop is C++ with
    no pool, and the command buffer and encoder are autoreleased and hold their buffers, so without one the memory
    grows with every dispatch (about 64 MB a call in the dispatch test).
  - `load` makes the tables buffer once, then for each program and name: `dispatch_data_create` over the bytes,
    `newLibraryWithData:error:`, `newFunctionWithName:`, `newComputePipelineStateWithFunction:error:`, and P3's check.
  - `run` binds as S8 lists, `MTLResourceStorageModeShared` for every buffer:
    - the params at 0 and the tables at 1;
    - the request's axes at 2 to 4, as many as it has;
    - `OUT` at 5, `n * width * 4` bytes;
    - the Grid at 6 when the request has one;
    - at 7, four `uint32_t`: the byte lengths of the buffers at 2, 3, 4 and 5, with 0 for one not bound.
    It then dispatches `dispatchThreadgroups:MTLSizeMake(r.gx, r.gy, 1) threadsPerThreadgroup:MTLSizeMake(64, 1, 1)`,
    commits and waits, refuses any `status` but `MTLCommandBufferStatusCompleted` (written here as
    `status == MTLCommandBufferStatusError`; the build refuses every other ending too), and copies `OUT` into the
    reply's vector.
  - What the kernels read was read from the trial output for the plan: `sample_points_2d` and `warp_points_2d` bind
    2 and 3, `sample_grid` binds neither the axes nor anything at 2 to 4, and every kernel has `_buffer_sizes` at 7.
- [x] `build.sh` with S8's line, and `.gitignore` gains `apps/hog-noise-tools/hosts/metal/metal_host` beside
  `vulkan_host`.
- [x] **The stub, for the first CI run.** For the macOS tests to be seen to fail, the first push carries a
  `metal_host.mm` that opens the device and sets `target` as the real one does, and whose `load` checks nothing and
  whose `run` returns `n * width` zeros. Their parameters are left unnamed, since `-Wextra -Werror` refuses an unused
  one. Against it, on the `metal` job:
  - these must fail: `test_metal.py`'s tests 1 and 2 (no refusal), `test_hosts.py`'s hog cases, and its dispatch past
    65,535 workgroups (zeros are not the expected values);
  - these pass on zeros, and are not seen to fail by the stub: `test_metal.py`'s tests 3 and 4 (`frames::serve` and
    the API check, which the stub has), and `test_hosts.py`'s seed, 0.9 rule, target and power-of-two grid checks.
    The grid check compares the host's grid with its own points, so zeros equal zeros.

### Task 3: the hosts workflow's `metal` job (S10)

**Built** in `ab7ae70`, with `timeout-minutes: 20` on the job.

- [x] `hosts.yml` gains a `metal` job, `name: Metal on Apple's paravirtual GPU (macOS)`, `runs-on: macos-latest`,
  with S10's five steps:
  1. checkout, and `actions/setup-python@v7` with `python-version: "3.13"`;
  2. the same three-line `pip install` as `spirv-vulkan`'s *Install*;
  3. increment 1's toolchain step from `shaders.yml`'s `metal` job, unchanged;
  4. *Build the harness*, `sh apps/hog-noise-tools/hosts/metal/build.sh`;
  5. *Test*, with `HOG_NOISE_REQUIRE_HOST: metal` and `HOG_NOISE_HOST_TARGET: Apple Paravirtual device`, running
     `pytest apps/hog-noise-tools/tests/hosts -rA -n 0`.
- [x] The header comment names Metal among the hosts only this file builds (P6). `tests.yml` does not change: its
  macOS leg requires `spirv-naga` alone, and `metal` skips there, unbuilt.

### Task 4: the CI runs

**Ran** on [PR #129](https://github.com/HogJonny-AMZN/HogNoise/pull/129): the stub at `e4cfaf5` (hosts run 50560682539: 4 failed, 89 passed, 84 skipped, the plan's four, with `test_frames.py`'s 18 `metal` cases passing on zeros), the real harness at `f869a08` (run 50564847123: 93 passed, 84 skipped, on `Apple Paravirtual device (Metal)`), and the mutation at `1eb76a6` (run 50565979173: 1 failed, the dispatch past 65,535 workgroups, `AssertionError: np.float64(0.3584766685962677)` at `test_hosts.py:114`), reverted in `cce6ac9`. `newLibraryWithData` loaded the offline `metallib` at once, so the fallback step did not arise.

- [x] Read the GPU holds file. Run `make check`, unpiped: every stage passes, `test_metal.py`'s first five pass, and
  the macOS tests and `metal` host cases skip here with their reasons.
- [x] With the owner's go, push with the stub harness (Task 2). On the `metal` job the harness builds, exactly the
  tests Task 2's stub step lists fail, and the rest pass. Quote the failures in the pull request.
- [x] Push the real harness. The `metal` job passes, and `-rA` shows the six `test_hosts.py` checks for `metal`
  passed, none skipped: the hog set within `vectors/tolerance/wgpu.json`, the seed and 0.9 rules, the target, the
  power-of-two grid, and the dispatch past 65,535 workgroups. `test_spirv_naga_is_the_wgpu_rung_bit_for_bit[metal]`
  skips, as it does for every host but `spirv-naga`. `test_frames.py`'s `metal` cases and every `test_metal.py` case passes.
  Quote the job's target line and its pass count.
- [x] **If `newLibraryWithData` fails on the real `metallib`** (the spec's second open risk): read Metal's message
  first.
  - If it names the library's deployment target or OS version, the fix is a `-mmacosx-version-min` on increment 1's
    `metal_commands`, set to the runner's macOS. That changes S5, so tell the coordinator before making it.
  - Otherwise, `newLibraryWithSource` is the spec's fallback, and that is a change to the spec too. Tell the
    coordinator before making it.
- [x] **The mutation.** On the macOS job, once it passes: in `run`, dispatch `r.gy - 1` rows of threadgroups when
  `r.gy > 1`. `test_a_dispatch_past_65535_workgroups_reaches_its_last_points` must fail, since the 64 points it reads
  are the second row's, and so does any other request past 65,535 workgroups. (`r.gx - 1` would not do: in that
  test it leaves row 0's last 64 points unwritten, which the test does not read.) Quote the count, revert by editing the line back, and
  push again. Do not mutate the sizes buffer's entries for bindings 2 to 4: the kernels read only binding 5's through
  `arrayLength`, so the output cannot see it (P-39). This costs one CI round trip. Skip it only if the owner says so,
  and then say so in the pull request.

### Task 5: the documents (S11, P6)

**Built** in `4b496b6`; the docs stage passes.

- [x] The shaders' README, as S11 says: *What is proven* gains the `noise.metal` row, and its last paragraph says that
  the Metal harness opens the runner's paravirtual device alone.
- [x] The glossary's *Host harness* row lists `metal` among the built hosts, and drops "is designed".
- [x] The tools' `README.md` host table gains `metal`: `noise.metal`, compiled by Apple's `metal` and `metallib`, in
  `hosts/metal/metal_host` on the default Metal device. It needs macOS, Xcode's Metal toolchain, and the harness built:
  `sh apps/hog-noise-tools/hosts/metal/build.sh` (clang++).
- [x] `testing-project.md` gains the `metal` job's bullet beside `spirv-vulkan`'s (P6).
- [x] `uv run python tools/check.py --only docs` passes.

### Task 6: close-out

- [x] Tick this plan's steps with what each ran. Add to the spec's *What the build found*: the CI round trips, the
  runner's macOS and Xcode, and anything else the build changed.
- [x] The ticket lands with this increment: its `State` is Landed once the pull request merges. The ticket's *Where it
  stopped*, the handoff's *What is built next* and the journal are updated.
- [x] Open the pull request with [review-and-pr](../../../.agents/skills/review-and-pr/SKILL.md), its tier from
  `tools/review_policy.py tier`. Message the coordinator with its link and anything the spec got wrong. Never merge.
  After the merge, clean up: the worktree, the local and remote branch, and a prune.

## The trial

Read on 2026-12-18 against `1765c62`. Nothing was run: the harness needs a Mac, and the module needs increment 1's
names.

- **What each kernel reads**, from the design check's trial output (`specmap.metal`, naga 29.0.2 with the spec's map):

  | Kernel | Slots |
  | --- | --- |
  | `sample_points_3d`, `warp_points_3d` | 0, 1, 2, 3, 4, 5, 7 |
  | `sample_points_2d`, `warp_points_2d` | 0, 1, 2, 3, 5, 7 |
  | `sample_grid` | 0, 1, 5, 6, 7 |

  So `frames.h`'s `kShapes` axis counts are what each kernel reads, and S8's "as many as the entry point reads"
  binds every slot a kernel declares.
- **The harness's shape**, from the code:
  - `frames::serve` reads the init frame, checks the five names against `kShapes`, then calls `open(api)`. So the API
    refusal is `open_backend`'s, after the init frame, as in `vulkan_host.cpp` 340 to 347.
  - `validate` refuses a request whose workgroups are not the README's before `run` sees it.
  - `built` and `HostUnavailable` are `harness.py`'s, unchanged.
- **`test_hosts.py`** runs six checks on every host in `HOSTS`, so `metal` is held to the same ones as
  `spirv-vulkan`: the hog set, the seed off by one, the rule at 0.9 of its worst, the target, the power-of-two grid,
  and the dispatch past 65,535 workgroups. `test_spirv_naga_is_the_wgpu_rung_bit_for_bit` is `spirv-naga`'s alone,
  and `test_a_gl_host_builds_after_wgpu_has_enumerated_its_adapters` is the GL host's.
- **Not run:** all of it, as above. The deployment-target risk in Task 4 is a reading of how Apple's offline compiler
  works, and nobody here can check it before the first run.

## Not covered

- The spec's *Not in this*: argument buffers, iOS, a hardware Mac, and a Metal rung in Python.
- `tests.yml`'s macOS leg, which is unchanged.
- Speed: nothing measured but CI's job time.

## Terms introduced

None. **Host harness** is in the glossary already.
