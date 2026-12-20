# The shader tools' time limits end a compiler's whole process tree

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed, until a gate or CI run hangs on it
**Cost:** 0.5 d: [`tools/process_tree.py`](../../../tools/process_tree.py) already ends a tree (a job object on Windows, a session on POSIX), but it is the template's, under `tools/`, and the apps cannot import it; the fix is a copy in `hog_noise_tools` with its tests, or asking the template to make it importable
**Verdict:** Icebox: a hung compiler under a time limit leaves orphans, seen so far only as `emit_shaders`' orphan under `cargo run` ([PR #127](https://github.com/HogJonny-AMZN/HogNoise/pull/127)'s *Not covered*)
**Raised:** [PR #129](https://github.com/HogJonny-AMZN/HogNoise/pull/129), its deliberate review's *Error paths* table; boarded by the coordinator session

The shader tools run Apple's, Microsoft's and naga's compilers with `subprocess.run(timeout=...)`, which ends only the
process it started. A compiler's children can outlive the limit and hold its pipes, so the caller waits past the limit
it declared. The calls:

- `hog_noise_tools.hosts.metal.compile_metallib`, which runs `metal` and `metallib` through `xcrun`
  ([PR #129](https://github.com/HogJonny-AMZN/HogNoise/pull/129)), the same pattern as the two below;
- `hog_noise_tools.hosts.hlsl`'s FXC and DXC calls;
- `hog_noise_tools.compile_shaders`, the compile gate.

The two on main predate PR #129.

## Activity log

- 2026-12-20 02:20 | @HogJonny-AMZN | Draft | Boarded from PR #129's deliberate review, at the coordinator's call: the board is the tracker, so this is the template's "a tracker issue before merge".
