# main's Windows CI red: dotnet format's lost probe, and wall-clock tests

**Section:** now
**Owner:** @HogJonny-AMZN
**State:** In progress: both causes found and fixed test first on `fix/windows-ci`; the gate, then the push on the owner's go
**Cost:** ½ d
**Raised:** [PR #141's red Windows leg](https://github.com/HogJonny-AMZN/HogNoise/actions/runs/51169248865), 2026-12-22, briefed by the coordinator to the builder session

`ci.yml`'s `windows-latest` leg failed on `main`'s own push runs, and on pull requests after them; every other leg
passed. Two faults, both on Windows only:

- **`dotnet format` lost the CLI** (`818016d`, `d740636`, and increment 1's `a6100e8`): exit 4, "Unable to locate
  dotnet CLI. Ensure that it is on the PATH.", after `dotnet restore` had found `dotnet` in the same test. The SDK's
  own race in reading its `dotnet --version` probe on a loaded machine
  ([dotnet/sdk#44957](https://github.com/dotnet/sdk/issues/44957), open). Fixed: `tests/test_csharp_port.py` runs
  `dotnet format` once more on that sentence and only then.
- **Wall-clock tests ran out of time** (`1599cdb`, [PR #141](https://github.com/HogJonny-AMZN/HogNoise/pull/141),
  [PR #139](https://github.com/HogJonny-AMZN/HogNoise/pull/139)'s first run):
  `test_check_docs.py`'s linear-time tests (0.09 s alone here, 5 to 10 s there) and `test_emit_shaders.py`'s
  timeout. `test_check_docs.py` is the template's (`framework.lock`), so it is not edited here. The cause, measured
  with the suite pinned to 4 cores with `-n 4`: the C# end-to-end test beside the parallel workers stretched short
  tests 14 to 37 times, the worst 140 (a median of 1.46). Fixed: ci.yml's tests step deselects it, and a `C# port` step after it
  runs it alone; `test_csharp_port.py`'s `ci_findings` holds that shape.

The ledger's P-42 records why `main` stayed red unseen from 08:06 to 21:00 UTC.
