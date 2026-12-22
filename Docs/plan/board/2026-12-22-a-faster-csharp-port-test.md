# A faster C# port test

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed
**Cost:** ½ d: split the end-to-end test so Debug and Release run as two tests the parallel run can spread, measure, and keep each configuration's restore, format and `-warnaserror` build
**Verdict:** Fair: the tests stage went from 82.7 s to 342.4 s and this one test is 154.7 s of it, the floor no parallel run can go under; but the gate still finishes, and the C# suite's growth is the port working
**Raised:** [C# increment 2's close-out](../../journal/2026-12/2026-12-22-HogJonny-AMZN-0420.md#increment-2-in-build-and-what-its-close-out-taught), measured by the builder session on this machine, 2026-12-22
**Waits on:** [the C# port](2026-12-11-a-csharp-port.md), increment 2 merged

`tests/test_csharp_port.py`'s
`test_the_csharp_port_restores_formats_builds_and_passes_its_tests_in_both_configurations` runs restore
(`--locked-mode`), format, a build that fails on warnings and the full C# test run, in Debug then Release, one after
the other. Measured at `d9f25b5`: 154.7 s alone; the file's 62 tests 161.2 s; the tests stage 342.4 s, against
82.7 s at increment 1's `090fa10`. The C# suite grew from 250 tests to 735, and the eight-thread test is 368 cases
on 8 threads for 20 rounds. How much of the rest of the rise is this file, and how much the 559 more tests overall,
is not measured; this ticket starts by measuring it.
