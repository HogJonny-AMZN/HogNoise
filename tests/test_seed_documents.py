"""
Framework: tests for the seeded documents: a repository made from the payload starts with a consistent set of them.
Package: tests/test_seed_documents

These are a stand-in for the docs check until it is ported into the payload (plan task 6): every governed document has
a status line, every relative link resolves with the right case, the journal and ADR indexes list their files, and the
handoff's date has a journal file.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check  # noqa: E402
import check_docs as cd  # noqa: E402
import framework_config as fc  # noqa: E402
import init as ini  # noqa: E402
import sync_adapters  # noqa: E402

pytestmark = pytest.mark.skipif(
    (ROOT / "project.json").exists(),
    reason="runs only against the template's payload, not in a repository made from it",
)

TODAY = "2026-10-10"
ANSWERS = {
    "name": "Example Project",
    "slug": "example-project",
    "owner": {"name": "Ada Example", "email": "ada@example.org"},
    "default_branch": "main",
    "signoff": True,
    "hygiene": [],
}
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
STATUS_WORDS = ("Proposed", "Accepted", "Living", "Superseded", "Abandoned")


def _no_harness(argv: list[str], cwd: Path) -> None:
    """init's harness probe answered by no command, as on a machine with none: the payload's list is kept. A test
    never runs the machine's own harness commands."""
    return None


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("made")
    answers = base / "answers.json"
    answers.write_text(json.dumps(ANSWERS), encoding="utf-8")
    target = base / "proj"
    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync", "--no-checks"]
    assert ini.main(argv, source=ROOT, today=TODAY, probe=_no_harness) == 0
    return target


def _markdown(target: Path) -> list[Path]:
    return sorted(p for p in target.rglob("*.md") if ".venv" not in p.parts and "logs" not in p.parts)


def _exists_exact(path: Path, root: Path) -> bool:
    """Case-exact existence: a link that resolves on a case-insensitive disk must resolve on Linux too."""
    current = root
    for part in path.relative_to(root).parts:
        if part not in {child.name for child in current.iterdir()}:
            return False
        current = current / part
    return True


def test_a_made_repository_has_the_ruleset_file_and_its_tool(made: Path) -> None:
    seeded = made / ".github" / "rulesets" / "default-branch.json"
    assert json.loads(seeded.read_text(encoding="utf-8"))["name"] == "default branch: required checks"
    assert (made / "tools" / "required_checks.py").is_file()


def test_the_seeded_documents_exist_with_today_in_their_paths(made: Path) -> None:
    expected = [
        "AGENTS.md",
        "Docs/README.md",
        "Docs/glossary.md",
        "Docs/plan/board/README.md",
        f"Docs/plan/board/{TODAY}-first-gate.md",
        f"Docs/plan/board/{TODAY}-first-idea.md",
        "Docs/handoffs/CURRENT.md",
        "Docs/journal/README.md",
        f"Docs/journal/{TODAY}-session-01.md",
        "Docs/decisions/README.md",
        "Docs/decisions/ADR-001-adopt-the-framework.md",
        "Docs/standards/failure-modes.md",
        "Docs/standards/failure-modes-project.md",
        "Docs/standards/definition-of-done.md",
        "Docs/standards/workflow.md",
        "Docs/standards/python.md",
        "Docs/standards/testing.md",
        ".github/pull_request_template.md",
        ".agents/skills/deliberate-review/SKILL.md",
        ".agents/skills/deliberate-review/references/rubric.md",
        ".agents/skills/review-and-pr/SKILL.md",
    ]
    for rel in expected:
        assert (made / rel).is_file(), rel


def test_no_token_is_left_unreplaced(made: Path) -> None:
    # a token is {{word}}; Mermaid's hexagon, {{"label"}}, in the generated framework graph is not one
    token = re.compile(r"\{\{\w+\}\}")
    for path in _markdown(made):
        assert not token.search(path.read_text(encoding="utf-8")), path.relative_to(made)
        assert "{{" not in path.name


def test_every_governed_document_has_a_status_in_its_first_twelve_lines(made: Path) -> None:
    for path in _markdown(made):
        rel = path.relative_to(made).as_posix()
        if (
            not rel.startswith("Docs/")
            or re.fullmatch(r"Docs/journal/\d{4}-\d{2}-\d{2}-session-\d{2}\.md", rel)
            or re.fullmatch(r"Docs/plan/board/\d{4}-\d{2}-\d{2}-[a-z0-9-]+\.md", rel)
        ):
            continue  # only Docs/ is governed; a session file and a ticket file are governed by their own rules
        head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:12])
        match = re.search(r"\*\*Status:\*\*\s*(\w+)", head)
        assert match, f"{rel}: no **Status:** line in the first 12 lines"
        assert match.group(1) in STATUS_WORDS, f"{rel}: status {match.group(1)!r} is not one of {STATUS_WORDS}"


def test_every_relative_link_resolves_with_the_right_case(made: Path) -> None:
    for path in _markdown(made):
        for target in LINK_RE.findall(path.read_text(encoding="utf-8")):
            if re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", target) or target.startswith("#"):
                continue
            # normpath, not resolve(): resolve() corrects the case on Windows and would hide a case-only mistake
            normalised = Path(os.path.normpath(path.parent / target.split("#")[0]))
            if normalised == made / "Docs/plan/BOARD.md":
                continue  # the board page is rendered from the ticket files and absent on a fresh clone
            assert _exists_exact(normalised, made), f"{path.relative_to(made)}: broken link {target}"


def test_the_indexes_list_what_they_index(made: Path) -> None:
    journal = (made / "Docs/journal/README.md").read_text(encoding="utf-8")
    for session in (made / "Docs/journal").glob("*-session-*.md"):
        assert session.name in journal, session.name
    decisions = (made / "Docs/decisions/README.md").read_text(encoding="utf-8")
    for adr in (made / "Docs/decisions").glob("ADR-*.md"):
        assert adr.name in decisions, adr.name


def test_the_handoff_is_dated_and_the_journal_has_that_day(made: Path) -> None:
    handoff = (made / "Docs/handoffs/CURRENT.md").read_text(encoding="utf-8")
    match = re.search(r"\*\*Last updated:\*\*\s*(\d{4}-\d{2}-\d{2})", handoff)
    assert match and match.group(1) == TODAY
    assert (made / f"Docs/journal/{TODAY}-session-01.md").is_file()


def test_the_board_has_its_five_sections_and_the_first_gate(made: Path, tmp_path: Path) -> None:
    """The seeded board is a directory of ticket files: the page is rendered, and has the sections and the first
    gate."""
    copy = tmp_path / "render"
    shutil.copytree(made, copy, ignore=shutil.ignore_patterns(".venv", "logs"))
    assert not (copy / "Docs/plan/BOARD.md").exists()
    tool = str(copy / "tools/render_board.py")
    ran = subprocess.run([sys.executable, tool], cwd=copy, capture_output=True, text=True)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    board = (copy / "Docs/plan/BOARD.md").read_text(encoding="utf-8")
    for section in ("Gates", "Now", "Next", "Blocked", "Icebox"):
        assert re.search(rf"^## {section}\s*$", board, re.MULTILINE), section
    assert "[G1: name the first increment]" in board
    assert [str(f) for f in cd.run(cd.load_context(copy))] == []  # the rendered page is skipped, not read


def test_the_entry_file_states_no_status_and_names_the_owner_identity_rule(made: Path) -> None:
    text = (made / "AGENTS.md").read_text(encoding="utf-8")
    assert "Ada Example <ada@example.org>" in text and "`main`" in text
    assert "**Status:**" not in text  # a pointer, not a summary: no status, counts or phase


def test_the_seeds_stay_neutral_about_vendors_and_the_projects_the_template_came_from(made: Path) -> None:
    banned = re.compile(
        r"hogshade|largeworlds|spritejammer|maya|bats\b|claude|gemini|copilot|cursor|codex|anthropic|openai",
        re.IGNORECASE,
    )
    described = set(sync_adapters.NEUTRAL_EXEMPT)  # where harnesses are described
    for path in _markdown(made):
        if path.relative_to(made).as_posix() in described:
            continue
        found = banned.search(path.read_text(encoding="utf-8"))
        assert not found, f"{path.relative_to(made)} names {found.group(0)!r}"


def test_the_seeds_agree_on_the_journal_cadence_and_the_icebox_columns(made: Path) -> None:
    for path in _markdown(made):
        assert "One file per calendar day" not in path.read_text(encoding="utf-8"), path.relative_to(made)
    tickets = (made / "Docs/plan/board/README.md").read_text(encoding="utf-8")
    assert "**Cost:**" in tickets and "**Verdict:**" in tickets and "**Raised:**" in tickets
    agents = " ".join((made / "AGENTS.md").read_text(encoding="utf-8").split())  # the wrapping is not the rule
    assert "cost, a reason and a verdict" in agents and "a link to where it was said" in agents
    idea = (made / f"Docs/plan/board/{TODAY}-first-idea.md").read_text(encoding="utf-8")
    assert "a link to where it was said" in " ".join(idea.split())


def test_a_made_repository_s_tickets_open_with_a_ticket_status(made: Path) -> None:
    """#584: the seed ticket's State was free text, so every new repository began with a ticket-status warning."""
    ctx = cd.load_context(made)
    assert cd.free_text_states(ctx) == []
    assert [str(f) for f in cd.run(ctx) if "ticket-status" in str(f)] == []


def test_the_entry_file_points_at_both_ledgers_and_only_the_frameworks_is_locked(made: Path) -> None:
    agents = (made / "AGENTS.md").read_text(encoding="utf-8")
    assert "Docs/standards/failure-modes.md" in agents and "Docs/standards/failure-modes-project.md" in agents
    assert "failure-modes-project.md" in (made / "Docs/README.md").read_text(encoding="utf-8")
    lock = json.loads((made / "framework.lock").read_text(encoding="utf-8"))
    assert "Docs/standards/failure-modes.md" in lock["files"]  # the framework's ledger is managed: locked
    assert "Docs/standards/failure-modes-project.md" not in lock["files"]  # the project's is not


def test_the_adr_names_the_template_version_and_claims_only_what_exists(made: Path) -> None:
    adr = (made / "Docs/decisions/ADR-001-adopt-the-framework.md").read_text(encoding="utf-8")
    version = fc.load_framework(ROOT / "framework.toml").template_version  # what the payload ships, not a literal
    assert f"version {version}" in adr
    assert "later increment" in adr  # the sync check is not promised as if it existed


def test_the_day_zero_checklist_starts_with_the_first_commit_and_says_what_a_design_is(made: Path) -> None:
    handoff = (made / "Docs/handoffs/CURRENT.md").read_text(encoding="utf-8")
    assert "git init -b main" in handoff and "git commit -s" in handoff and "uv sync" in handoff
    assert "## Terms introduced" in handoff


@pytest.mark.parametrize("module", ["journal", "python-uv", "graph"])
def test_a_repository_made_with_a_linked_module_off_is_refused(tmp_path: Path, module: str) -> None:
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps(ANSWERS), encoding="utf-8")
    target = tmp_path / "proj"
    target.mkdir()
    text = (ROOT / "framework.toml").read_text(encoding="utf-8").replace(f'{module} = "on"', f'{module} = "off"')
    (target / "framework.toml").write_text(text, encoding="utf-8")
    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync", "--no-checks"]
    assert (
        ini.main(argv, source=ROOT, today=TODAY, probe=_no_harness) == 1
    )  # the seeds link to its files; no broken links are made
    assert not (target / "AGENTS.md").exists()


def test_making_the_repository_again_on_another_day_changes_nothing(tmp_path: Path) -> None:
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps(ANSWERS), encoding="utf-8")
    target = tmp_path / "proj"
    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync", "--no-checks"]
    assert ini.main(argv, source=ROOT, today=TODAY, probe=_no_harness) == 0
    first = {
        p.relative_to(target).as_posix(): p.read_bytes()
        for p in target.rglob("*")
        if p.is_file() and "logs" not in p.parts
    }
    assert ini.main(argv, source=ROOT, today="2027-01-01", probe=_no_harness) == 0
    again = {
        p.relative_to(target).as_posix(): p.read_bytes()
        for p in target.rglob("*")
        if p.is_file() and "logs" not in p.parts
    }
    assert again == first


def test_a_made_repository_starts_with_an_empty_project_ledger(made: Path) -> None:
    project = (made / "Docs/standards/failure-modes-project.md").read_text(encoding="utf-8")
    unfenced = re.sub(r"```.*?```", "", project, flags=re.DOTALL)
    assert re.findall(r"^### ", unfenced, re.MULTILINE) == []
    assert "Failure modes: Example Project" in project and "{{" not in project


def test_the_template_the_skills_and_the_standards_are_managed_and_therefore_locked(made: Path) -> None:
    lock = json.loads((made / "framework.lock").read_text(encoding="utf-8"))["files"]
    for rel in (
        ".github/pull_request_template.md",
        ".agents/skills/deliberate-review/SKILL.md",
        ".agents/skills/deliberate-review/references/rubric.md",
        ".agents/skills/review-and-pr/SKILL.md",
        "Docs/standards/definition-of-done.md",
        "Docs/standards/workflow.md",
        "Docs/standards/python.md",
        "Docs/standards/testing.md",
    ):
        assert rel in lock, rel


def test_a_made_repository_ignores_the_caches_its_tools_and_an_editor_write(made: Path) -> None:
    """An editor running mypy in the background writes ``.mypy_cache/`` beside the source; a seed that does not
    ignore it lets one ``git add -A`` commit thousands of files (#458)."""
    ignored = (made / ".gitignore").read_text(encoding="utf-8").splitlines()
    for cache in ("__pycache__/", ".pytest_cache/", ".ruff_cache/", ".mypy_cache/"):
        assert cache in ignored, cache


def test_a_made_repository_s_make_test_runs_the_gate_s_tests_stage(made: Path) -> None:
    """``uv run pytest -q`` shares pytest's one temp folder per user with every other suite on the machine; the
    gate's stage has a folder of its own, and cleans up what failed runs kept."""
    makefile = (made / "Makefile").read_text(encoding="utf-8")
    assert "\ntest:\n\tuv run python tools/check.py --only tests\n" in makefile


def test_a_made_repository_ignores_the_rendered_journal_index_and_can_render_it(made: Path, tmp_path: Path) -> None:
    ignored = (made / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "Docs/journal/INDEX.md" in ignored
    makefile = (made / "Makefile").read_text(encoding="utf-8")
    assert "\njournal:\n\tuv run python tools/render_journal_index.py\n" in makefile
    readme = (made / "Docs/journal/README.md").read_text(encoding="utf-8")
    assert "standards/journal.md" in readme and "](INDEX.md)" not in readme  # the page is absent on a fresh clone
    assert (made / "Docs/standards/journal.md").is_file()

    copy = tmp_path / "copy"
    shutil.copytree(made, copy, ignore=shutil.ignore_patterns(".venv", "logs"))
    before = [str(f) for f in cd.run(cd.load_context(copy))]
    ran = subprocess.run(
        [sys.executable, str(copy / "tools/render_journal_index.py")], cwd=copy, capture_output=True, text=True
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert (copy / "Docs/journal/INDEX.md").is_file()
    assert [str(f) for f in cd.run(cd.load_context(copy))] == before == []


def test_the_standard_is_reached_from_the_map_through_a_managed_file_alone(made: Path, tmp_path: Path) -> None:
    """A repository that keeps its old project-owned README, map and journal README still reaches the standard: the
    managed definition of done links it, and it is linked from the map the definition of done is linked from."""
    copy = tmp_path / "old-seeds"
    shutil.copytree(made, copy, ignore=shutil.ignore_patterns(".venv", "logs"))
    (copy / "Docs/journal/README.md").write_text(
        "# Journal\n\n**Status:** Living.\n\n| Date | Session |\n| --- | --- |\n"
        f"| {TODAY} | [Session 01]({TODAY}-session-01.md) |\n",
        encoding="utf-8",
    )
    readme = (copy / "Docs/README.md").read_text(encoding="utf-8")
    (copy / "Docs/README.md").write_text(
        "\n".join(line for line in readme.splitlines() if "standards/journal.md" not in line) + "\n", encoding="utf-8"
    )
    assert [str(f) for f in cd.run(cd.load_context(copy)) if "orphan" in str(f)] == []


def test_a_made_repository_has_the_rollup_s_tool_its_test_and_its_skill_in_each_enabled_harness(made: Path) -> None:
    enabled = fc.load_framework(made / "framework.toml").harnesses
    mirrors = [h.mirror for h in sync_adapters.HARNESS_TABLE if h.key in enabled and h.mirror is not None]
    assert mirrors, "no enabled harness has a mirror, so the made repository shows nothing about one"
    wanted = ["tools/journal_rollup.py", "tests/test_journal_rollup.py", ".agents/skills/journal-rollup/SKILL.md"]
    wanted += [f"{mirror}/journal-rollup/SKILL.md" for mirror in mirrors]
    lock = json.loads((made / "framework.lock").read_text(encoding="utf-8"))["files"]
    assert [rel for rel in wanted if not (made / rel).is_file() or rel not in lock] == []
    for mirror in mirrors:
        assert (made / mirror / "journal-rollup/SKILL.md").read_bytes() == (
            made / ".agents/skills/journal-rollup/SKILL.md"
        ).read_bytes()


# ---- the process-map module: off by default and leaving nothing behind; on, everything, and its checks pass
PROCESS_MAP_FILES = (
    "tools/render_process_map.py",
    "tests/test_render_process_map.py",
    "Docs/knowledge/production.md",
    "Docs/knowledge/process-map.json",
    "Docs/knowledge/process-map.html",
    ".agents/skills/process-map/SKILL.md",
    ".claude/skills/process-map/SKILL.md",
)


@pytest.fixture(scope="module")
def made_with_process_map(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("made-pm")
    answers = base / "answers.json"
    answers.write_text(json.dumps(ANSWERS), encoding="utf-8")
    target = base / "proj"
    target.mkdir()
    text = (ROOT / "framework.toml").read_text(encoding="utf-8")
    assert text.count('process-map = "off"') == 1
    (target / "framework.toml").write_text(text.replace('process-map = "off"', 'process-map = "on"'), encoding="utf-8")
    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync", "--no-checks"]
    assert ini.main(argv, source=ROOT, today=TODAY, probe=_no_harness) == 0
    return target


def test_the_process_map_module_is_off_by_default_and_seeds_none_of_its_files(made: Path) -> None:
    assert fc.load_framework(made / "framework.toml").modules["process-map"] == "off"
    assert [rel for rel in PROCESS_MAP_FILES if (made / rel).exists()] == []
    assert not (made / ".agents/skills/process-map").exists() and not (made / ".claude/skills/process-map").exists()
    lock = (made / "framework.lock").read_text(encoding="utf-8")
    assert "process-map" not in lock and "render_process_map" not in lock


def test_the_process_map_module_on_seeds_all_its_files_and_locks_the_managed_ones(made_with_process_map: Path) -> None:
    target = made_with_process_map
    assert [rel for rel in PROCESS_MAP_FILES if not (target / rel).is_file()] == []
    lock = (target / "framework.lock").read_text(encoding="utf-8")
    for rel in (
        "tools/render_process_map.py",
        "tests/test_render_process_map.py",
        ".agents/skills/process-map/SKILL.md",
    ):
        assert rel in lock, rel
    for rel in ("Docs/knowledge/production.md", "Docs/knowledge/process-map.json", "Docs/knowledge/process-map.html"):
        assert rel not in lock, f"{rel} is the project's, so the lock must not hold it"
    assert (target / "Docs/knowledge/production.md").read_text(encoding="utf-8").startswith("# Example Project: ")


def test_with_the_module_on_the_stage_runs_and_the_page_is_current(made_with_process_map: Path, capsys) -> None:
    import render_process_map as rpm  # only here: the module may be off where this file runs

    target = made_with_process_map
    assert "process-map" in [s.name for s in check.stages(target)]
    assert rpm.main(["--check", "--root", str(target)]) == 0
    capsys.readouterr()


def test_with_the_module_on_the_made_repositorys_parity_test_names_the_step_until_it_is_added(
    made_with_process_map: Path, tmp_path: Path
) -> None:
    """The update guide's *Turning a module on*, step 6: the made repository's own parity test names the step the
    module's stage needs, and passes once the step is added in the check runner's order."""
    import importlib.util

    target = tmp_path / "proj"
    shutil.copytree(made_with_process_map, target, ignore=shutil.ignore_patterns(".venv", "logs"))
    spec = importlib.util.spec_from_file_location("made_test_tooling", target / "tests" / "test_tooling.py")
    assert spec is not None and spec.loader is not None
    saved = list(sys.path)
    try:
        tooling = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tooling)  # its ROOT is the made repository, so it reads that repository's workflow
        assert tooling.ROOT == target
        with pytest.raises(AssertionError) as missing:
            tooling.test_the_workflow_runs_every_stage_of_the_check_runner_in_its_order()
        assert "uv run python tools/render_process_map.py --check" in str(missing.value)
        workflow = target / ".github/workflows/ci.yml"
        graph = "        run: uv run python tools/render_framework_graph.py --check\n"
        text = workflow.read_text(encoding="utf-8")
        assert text.count(graph) == 1
        step = "\n      - name: Process map\n        run: uv run python tools/render_process_map.py --check\n"
        workflow.write_text(text.replace(graph, graph + step), encoding="utf-8")
        tooling.test_the_workflow_runs_every_stage_of_the_check_runner_in_its_order()
        tooling.test_the_workflow_runs_no_gate_command_the_check_runner_does_not()
    finally:
        sys.path[:] = saved


def test_with_the_module_on_the_docs_check_is_clean_and_reaches_the_production_document_through_the_skill(
    made_with_process_map: Path,
) -> None:
    assert [str(f) for f in cd.run(cd.load_context(made_with_process_map))] == []
    skill = (made_with_process_map / ".agents/skills/process-map/SKILL.md").read_text(encoding="utf-8")
    assert "(../../../Docs/knowledge/production.md)" in skill
    readme = (made_with_process_map / "Docs/README.md").read_text(encoding="utf-8")
    assert "production.md" not in readme, "the map is seeded for every repository, the module only for some"


# --------------------------------------------------------------------------- the journal's intent rules, as seeded
INTENT_LINES = ("Building", "For and why", "Done means", "This session", "Outcome")


def test_a_made_repository_starts_the_journal_rules_the_day_after_it_was_made(made: Path) -> None:
    assert fc.load_framework(made / "framework.toml").journal_rules_from == "2026-10-11"
    assert fc.load_framework(ROOT / "framework.toml").journal_rules_from is None  # the payload's own has no day


def test_the_day_zero_file_shows_the_five_lines_and_is_not_itself_a_new_session_file(made: Path) -> None:
    text = (made / f"Docs/journal/{TODAY}-session-01.md").read_text(encoding="utf-8")
    intent = cd.session_intent(text)
    assert tuple(name for name, _ in intent.lines) == cd.INTENT_NAMES == INTENT_LINES
    assert all(value and len(value) <= cd.HEADER_LINE_MAX for _, value in intent.lines)
    assert intent.all("Building")[0].startswith("Example Project.")
    assert intent.slices == (("Make the repository from the template.", "Landed: the repository exists."),)
    assert cd.session_summary(text) == "Day 0: the repository was made from the template."
    assert "YYYY-MM-DD-<login>-HHMM.md" in text and "copy `Building`, `For and why` and `Done means`" in text
    context = cd.load_context(made)
    assert context.journal_rules_day == "2026-10-11" > TODAY  # the day-0 file is dated before the rules start
    assert [str(f) for f in cd.run(context) if f.check.startswith("journal-i")] == []


def test_the_first_session_after_day_zero_is_held_to_the_lines_and_the_old_form_is_refused(
    made: Path, tmp_path: Path
) -> None:
    copy = tmp_path / "later"
    shutil.copytree(made, copy, ignore=shutil.ignore_patterns(".venv", "logs"))
    day_zero = (copy / f"Docs/journal/{TODAY}-session-01.md").read_text(encoding="utf-8")
    header = day_zero[day_zero.index("**Building:**") : day_zero.index("### ")]
    sound = f"# S\n\n**Status:** Living.\n**Summary:** S.\n{header}### E\n**By:** @ada · **Agent:** none\n\nP.\n"
    month = copy / "Docs/journal/2026-10"
    month.mkdir()
    (month / "2026-10-11-ada-0900.md").write_text(sound, encoding="utf-8")  # the day-0 lines, copied: sound
    (month / "2026-10-11-ada-1000.md").write_text("# S\n\n**Summary:** S.\n\n### E\n", encoding="utf-8")
    (copy / "Docs/journal/2026-10-11-session-02.md").write_text("# S\n", encoding="utf-8")
    found = [str(f) for f in cd.run(cd.load_context(copy)) if f.check in ("journal-intent", "journal-index")]
    assert [f for f in found if "ada-0900" in f] == []
    assert len([f for f in found if "ada-1000" in f]) == len(INTENT_LINES)
    assert any("session-02.md: a session file dated 2026-10-11 or later is named" in f for f in found)


def test_the_journals_readme_names_the_five_lines_and_says_when_the_older_form_ends(made: Path) -> None:
    readme = (made / "Docs/journal/README.md").read_text(encoding="utf-8")
    for name in INTENT_LINES:
        assert f"**{name}:**" in readme, name
    assert "journal_rules_from" in readme and "on or after" in readme


def test_a_made_repositorys_readme_links_set_up_this_machine(made: Path) -> None:
    readme = (made / "README.md").read_text(encoding="utf-8")
    assert "](Docs/standards/tooling.md#set-up-this-machine)" in readme, "the README's quick start links no setup page"
    tooling = (made / "Docs/standards/tooling.md").read_text(encoding="utf-8").splitlines()
    assert "## Set up this machine" in tooling


def test_a_made_handoff_points_at_what_each_section_holds_and_the_standard_says_it(made: Path) -> None:
    """Nothing told an agent to shrink a landed entry, so a handoff logged until its limit stopped it (#580)."""
    handoff = " ".join((made / "Docs/handoffs/CURRENT.md").read_text(encoding="utf-8").split())
    assert "[workflow.md](../standards/workflow.md), *What the handoff holds*" in handoff
    workflow = " ".join((made / "Docs/standards/workflow.md").read_text(encoding="utf-8").split())
    for part in (
        "**What the handoff holds.**",
        "**Where it is**",
        "**Open, and waiting on a person**: only what waits on a person now",
        "**An entry shrinks when its ticket lands**",
        "**A sweep before each edit.**",
        "two thirds of `checks.handoff_max_lines`",
    ):
        assert part in workflow, part


# A bare #nnn resolves against the tracker of whichever repository reads it, and a seed is the adopting repository's
# once it is ported; a link to a tracker item, or an owner/repo#nnn, names another repository's history, and a seed
# names none, whichever forge it is on (#578). Fenced blocks and code spans are examples of the form, so they are left
# out of a Markdown file.
BARE_ISSUE_RE = re.compile(r"(?<![\w&#/:])#\d{1,5}(?![\w-])")
TRACKER_LINK_RE = re.compile(r"https?://[^\s)>\]]+/(?:issues|pull)/\d+")
CROSS_REPO_RE = re.compile(r"(?<![\w./-])[\w-]+/[\w.-]+#\d+\b")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,}).*?^ {0,3}\1[ \t]*$", re.MULTILINE | re.DOTALL)
CODE_SPAN_RE = re.compile(r"(`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)\1(?!`)", re.DOTALL)  # never across a blank line


def _issue_references(text: str, markdown: bool) -> list[str]:
    """The bare issue numbers and tracker links in ``text``; in Markdown, outside fenced blocks and code spans."""
    if markdown:
        text = CODE_SPAN_RE.sub("", FENCE_RE.sub("", text))
    return BARE_ISSUE_RE.findall(text) + TRACKER_LINK_RE.findall(text) + CROSS_REPO_RE.findall(text)


@pytest.mark.parametrize(
    ("text", "markdown", "found"),
    [
        ("fixed in (#542)", False, ["#542"]),
        ("[#401](https://forge.example/o/r/issues/401)", True, ["#401", "https://forge.example/o/r/issues/401"]),
        ("see https://forge.example/o/r/pull/12.", False, ["https://forge.example/o/r/pull/12"]),
        ("`#123` and ``a ` #7``", True, []),
        ("```markdown\n- **Line:** pushed; #123\n```\n", True, []),
        ("~~~\n#9\n~~~\nafter #10", True, ["#10"]),
        ("--panel:#182027; --ink:#e3eaee; &#123; a#1 x/#2 ##3", False, []),
        ("color:#333; background:#123", False, []),
        ("owner/repo#578 and an-owner/a.repo#9", False, ["owner/repo#578", "an-owner/a.repo#9"]),
        ("it's a ` tick\n\nsee #12 here and `x`", True, ["#12"]),
        ("[the part](file.md#4) and #12-ish", True, []),
        ("`#5` outside a span in a .py file is still read", False, ["#5"]),
    ],
)
def test_the_issue_reference_reader_finds_bare_numbers_and_tracker_links_and_skips_code(
    text: str, markdown: bool, found: list[str]
) -> None:
    assert _issue_references(text, markdown) == found


def test_no_seed_names_an_issue_or_pull_request_of_the_template_s_own_tracker() -> None:
    rules = ini.load_manifest(ROOT / ini.MANIFEST_NAME)
    seeds = [rel for rel in ini.discover(ROOT) if (rule := ini.classify(rules, rel)) and rule.kind == "project-owned"]
    assert ".github/workflows/ci.yml" in seeds and "Docs/glossary.md" in seeds  # the reader reaches the seeds it is for
    found = []
    for rel in seeds:
        text = (ROOT / rel).read_text(encoding="utf-8")  # a seed that cannot be read as text fails here, unskipped
        found += [f"{rel}: {ref}" for ref in _issue_references(text, rel.endswith(".md"))]
    assert not found, "seeds that name a tracker item, read by an adopting repository as its own:\n" + "\n".join(found)
