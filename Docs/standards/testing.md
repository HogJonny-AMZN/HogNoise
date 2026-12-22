# Testing standards

**Status:** Living. Managed by the template (the `python-uv` module): a repository's copy must match, so do not edit it
here; propose a change to the template.
**Read with:** [python.md](python.md) · [definition-of-done.md](definition-of-done.md) · [failure-modes.md](failure-modes.md)

**This project's additions** go in `testing-project.md` beside this file, when it has any: an extension adds rules and
never weakens these. To relax or contradict a rule here, override this file in `framework.toml` with a reason that names
the rule.

How tests are invoked, where they live, and the conventions that are load-bearing rather than stylistic.

## Invocation: the `pytest` console script, never `python -m pytest`

```bash
uv run pytest                          # the whole suite
uv run pytest tests/test_x.py -v       # one file
uv run pytest tests/test_x.py::test_y  # one test
uv run pytest -k "parse and not slow"
uv run pytest -n0 tests/test_x.py::test_y  # with -n auto in addopts (pytest-xdist): in this process, for -s or a debugger
uv run pytest -n0 -k core                  # a filtered run: each worker collects the whole suite first, so -n0 can be faster
```

**A test shares nothing with another:** no fixed file, folder or port, no environment variable set outside
`monkeypatch`, and an assertion that a run left nothing behind looks only at what the run could leave (its own
`tmp_path`, the names its own code provides), not the whole temp folder or `sys.modules`. Where `pyproject.toml`'s
`addopts` has `-n auto`, as the seed's does, the suite runs in parallel (pytest-xdist) and a test that shares fails
there. Shared state in a session hook goes quiet instead: a `pytest_terminal_summary` or `pytest_sessionfinish` that
reads what tests set runs in the controller, while the tests run in workers, so its output is missing with no
failure. A time bound measured on an idle machine fails in parallel too, once every core is busy: set it from a
loaded run, with room, or measure something other than the wall clock. Without pytest-xdist installed, pytest stops with `unrecognized arguments: -n`.

**A test of logging counts the handlers its own code attached, not every handler of a type.** While a test runs,
pytest keeps handlers of its own on the root logger, a `logging.FileHandler` subclass on the null device among
them; which runs show it depends on the pytest version and on whether the test is in a parallel worker. So
`isinstance(handler, logging.FileHandler)` counts pytest's too, and a count that was right in one run is one
too many in another. Leave pytest's out (`not type(handler).__module__.startswith("_pytest.")`), or compare
with the handlers that were there before the code ran ([#341](https://github.com/HogJonny-AMZN/ai-first-template/issues/341)).

**`python -m pytest` puts the working directory on `sys.path`. The console script does not, and the console script is what CI
runs.** So a root-relative import passes locally and fails on CI, and an import failure at collection takes down the whole
suite, not one file. Run the console script once before pushing anything that imports outside the installed packages.

### Importing a script from `tools/`

`tools/` holds scripts, not an installed package. A test puts `tools/` on `sys.path` from the test file itself, then imports
the script by its bare name:

```python
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check_docs  # noqa: E402
```

Never `import tools.check_docs`: it resolves only where the working directory makes `tools` an implicit namespace package. The
path insert lives in the test file, not in `conftest.py`, because a conftest runs only under pytest and a module's own
mini-test is run directly.

## Layout

`tests/` mirrors the source tree: `tests/test_<module>.py` for a module, a subdirectory for a package. `tests/` has no
`__init__.py`, and a helper shared by tests goes in a sibling module, not imported through a dotted path from `tests`.

## Conventions that are load-bearing

**Test first.** Write the test, watch it fail for the right reason, then write the code. A test never seen failing has not
shown it can.

**Prove the instrument before trusting a negative.** A probe, grep or mutation that returns "nothing" is not evidence until
the same instrument has produced the other answer: run the unmutated control, print a marker, reintroduce the bug and watch
the test fail. A mutation that kills nothing is usually a dead mutation, not a degenerate test.

**Assert the value, not the shape.** `assert isfinite(out)` passes on zeros. Where a guard has branches, each branch gets its
own value assertion, and swapping the branches must fail the suite.

**Count, do not only check a value.** A value assertion cannot see a duplicate emission, an echo write or a feedback loop.
Count the signals.

**Visit the singular point.** A function with a point where its arithmetic breaks (a division by a length, a normalisation,
the origin) gets that point in its test coordinates by name. Scattered or random coordinates never land there.

**Skip with a reason, never silently.** A test that needs hardware, a service or a large payload skips with a reason when it
is absent; a test that depends on an optional extra says so. A skip is never a way to get green.

**A fake matches only the part of a path it owns.** A test double that chooses its answer from a path it is given
reads the file's name, never the whole path: `Path(path).name`, not `"lit" in path`. Every folder above the name
belongs to the runner, and pytest's temporary folder has a random name, so a word in it by chance makes the test fail
rarely and never on demand. Its test uses a folder whose name holds the word and a file whose name does not.

**Do not pin a hash of computed floats.** Recompute the value by the formula in the test, with a tolerance across machines.

**The boundary test.** `tests/test_boundaries.py` holds the repository's own workspace members to the `[layers]` table of
`framework.toml` and to the rules between members (see *Layers* in [python.md](python.md) and [layout.md](layout.md)), and
proves the check can fail by breaking the rule in a copy of the members and requiring the finding. It runs with the rest of the tests. Run the tool alone, with the line of every
finding, by `uv run python tools/boundaries.py`.

**Tests across members.** One root run collects the framework's tests and every member's. No `tests/` folder has an
`__init__.py`, and each member's tests may have their own `conftest.py` ([layout.md](layout.md), *Tests across
members*); `tests/test_workspace_tests.py` proves the run and the collision an `__init__.py` causes.

## Error paths: three outcomes, never two

**An external call has three outcomes, an error, an absent answer and a present one, and code that merges any two of them has a
bug that only the error path shows.** Each item below is a case a test names; write the test before the code that handles it.

- **Every nonzero exit** of a subprocess is an error, whatever it printed; an exit zero with no answer is its own outcome.
- **A lookup that fails** (a timeout, a server error, access denied) is never "nothing was found"; only a confirmed absence is.
- **An unreadable thing is not a missing one**: a file it cannot open, a directory it cannot list, a path through a cycle.
- **A read that fails once and then works**: the failure is not kept as "there are none". A helper that answers with
  its empty value for both passes every test whose read always fails; fail the first read only, and require the
  caller to have done the work it would have skipped ([python.md](python.md), *Errors and logging*).
- **A malformed or partial result is an error**, not a smaller result: a truncated stream, a record that is not an object, an
  inventory that is not a list.
- **A timeout holds with child processes**: the limit applies to the process group, not the first process. The
  template's tools start such a command with `tools/process_tree.py`, which on Windows ends a job: a walk of the tree
  by parent misses a grandchild whose parent already exited, and one started as the walk runs (issue 520).
- **Symlinks**: cyclic, dangling, to identical content, and a path through a linked directory.
- **A path leaves the root** (`..`, a drive letter, a device name, an absolute path) and is refused before use.
- **A check, then a use**: a file created between them is not replaced; create without replace, or open exclusively.
- **A guard's negative control**: the test breaks the thing the guard guards, and requires the finding (framework ledger 12).
- **A test that code fails, where that code can also skip**, tells failed, skipped and ran apart, and is seen to fail
  once against a path that skips: `pytest.raises(pytest.fail.Exception)` lets `pytest.skip` through, the test is
  reported skipped, and the gate stays green (framework ledger 59).

The first version of a tool passes the cases its author thought of; this list is the cases that review has found after that, in
pull requests 17 to 46 of the template.

## Capturing logs under a tool-root logger

An App that takes *The tool-root pattern* ([python.md](python.md)) sets `propagate=False` on its tool-root logger, so a
record under it never reaches the root logger, where pytest's `caplog` listens. `caplog` then sees nothing, or sees a
record only when an earlier test happened to leave the logger propagating. Put this fixture in the App's
`tests/conftest.py` and use it in place of `caplog` for records under the tool-root logger:

```python
@pytest.fixture
def tool_root_caplog(caplog: pytest.LogCaptureFixture) -> Iterator[pytest.LogCaptureFixture]:
    """caplog's handler on the tool-root logger, for one test: the records under it are seen whatever ran first."""
    root = logging.getLogger("your_project_name")
    root.addHandler(caplog.handler)
    yield caplog
    root.removeHandler(caplog.handler)
```

A test never switches `propagate` on to see a record: the isolation is what is under test.

## A test the release proved

**A managed test whose every input is a managed file may say it is proven at the release, and is then not run
again where nothing it tests has changed.** The framework's own suite ran it, on the same bytes of the tool and of
the test, on both systems, before the release was tagged. `tests/pins.py` has the marker:

```python
pytestmark = proven("tests/test_x.py", "tests/helper.py")  # the test's own file, and each helper it imports
```

The tests it is on are skipped, each with the reason shown (`the release proved it: tools/ and ... match framework.lock at template 0.13.0`), when all of these
hold, and run when any does not:

1. The repository has a `framework.lock`, it can be read, and it names the version `framework.toml` does.
2. Every `.py` file the lock lists under `tools/`, the files named, and `tests/pins.py` are listed in the lock, are
   on disk, and match their hash.
3. None of them is overridden in `framework.toml`.
4. `FRAMEWORK_TESTS` is unset or empty.

- **Anything that cannot be told is a run.** No lock, a lock or a `framework.toml` that cannot be read, a file that
  cannot be read: the tests run. The comparison is the `sync` stage's own.
- **`FRAMEWORK_TESTS=all` runs everything** (any value that is not empty does): `FRAMEWORK_TESTS=all make check`
  in a POSIX shell; in another, set the variable and then run the gate.
  The seeded workflow sets it on the nightly run and a run by hand ([ci.md](ci.md), *When each system runs*).
- **What the lock cannot see is the machine:** `uv.lock`, the Python version, git, a `conftest.py` the project
  wrote. A change to one of those is not noticed by the skip; the run that asks for everything is what finds it.
  Nor does it see a file the project adds: one of its own under `tools/` or `tests/` with the name of a module
  the tests import would be imported in its place, and the lock lists only the framework's files.
- **A test may say so only when it reads nothing the repository wrote.** Most managed tests do read it (its
  documents, its workflow, its configuration), and their answer changes when the repository does. Before the marker
  goes on a file, record what the file opens (an audit hook, with a control that is reported) and show nothing is
  outside `tools/` and `tests/`.
- **Which files say so is a list, and a test holds the files to it:** `SAY_PROVEN` in `tests/test_pins.py`. A
  file is on it when its run under the audit hook opened nothing outside `tools/` and `tests/` and ran no git in the
  checkout, except a managed document it names among its files, which the lock then checks as well (the review
  rubric, the manifest, the hooks it checks are there). A file that reads the repository's records, its
  configuration or its workflows, or runs git in the checkout, stays off the list however long it takes.

## Gates

**The docs gate.** The docs check runs as a stage of the gate; what it catches, and why each check exists, is the table in
[definition-of-done.md](definition-of-done.md).

**CI runs the gate.** The workflow runs the stages of `tools/check.py` in the same order as `make check`, on every leg the
project needs; a test asserts the two agree.

What "done" means for a pull request is in [definition-of-done.md](definition-of-done.md).
