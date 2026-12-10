"""
Framework: tests for the two ledgers: the framework's (managed) and the project's (seeded, the project's to edit).
Package: tests/test_ledger

They read `Docs/standards/` of the repository they run in: the payload in the template, a made repository elsewhere.
Nothing here may fail because a project appended its own entries; that is what the project ledger is for.

A project ledger's entries are `P-1`, `P-2`, ... A fork of the repository numbers its own under a prefix of its own
(`ABC-1`, `ABC-2`, ...): each prefix is numbered from 1 by itself, so the entries the fork takes from the repository
it forked never move the fork's numbers.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from pins import pins

ROOT = Path(__file__).resolve().parent.parent
STANDARDS = ROOT / "Docs" / "standards"
FRAMEWORK = STANDARDS / "failure-modes.md"
PROJECT = STANDARDS / "failure-modes-project.md"
LABELS = ("**Trigger:**", "**Do:**", "**Because:**")
END = "## How to add an entry"
BANNED = re.compile(
    r"hogshade|largeworlds|spritejammer|maya|bats\b|claude|gemini|copilot|cursor|codex|anthropic|openai"
    r"|\bgpu\b|shader|wgpu|skinning|draw call|\.archive|python|pytest|pip install",
    re.IGNORECASE,
)


def _heading_re(prefix: str) -> re.Pattern[str]:
    return re.compile(rf"^### {prefix}(\d+) · (.+)$", re.MULTILINE)


def _entries(text: str, prefix: str = "") -> list[tuple[int, str, str]]:
    """Each entry as (number, title, body), in file order, ending where the 'How to add an entry' section begins."""
    body = text.split(END)[0]
    matches = list(_heading_re(prefix).finditer(body))
    return [
        (int(m.group(1)), m.group(2), body[m.end() : matches[i + 1].start() if i + 1 < len(matches) else len(body)])
        for i, m in enumerate(matches)
    ]


def _unfenced(text: str) -> str:
    return re.sub(r"```.*?```", "", text, flags=re.DOTALL)


def _every_entry_heading_parses(text: str, prefix: str) -> list[str]:
    """Headings that look like an entry's but do not match its shape (a wrong separator is not silently skipped)."""
    pattern = _heading_re(prefix)
    return [
        line
        for line in _unfenced(text.split(END)[0]).splitlines()
        if line.startswith("### ") and not pattern.match(line)
    ]


#: A project ledger entry's heading: a prefix of capitals and digits that starts with a capital, a hyphen, a number.
PROJECT_HEADING_RE = re.compile(r"^### ([A-Z][A-Z0-9]*)-(\d+) · (.+)$", re.MULTILINE)


def _project_entries(text: str) -> list[tuple[str, int, str, str]]:
    """Each entry of a project ledger as (prefix, number, title, body), in file order, ending where the 'How to add
    an entry' section begins. A fenced block is an example and is not read."""
    body = _unfenced(text).split(END)[0]
    matches = list(PROJECT_HEADING_RE.finditer(body))
    return [
        (
            m.group(1),
            int(m.group(2)),
            m.group(3),
            body[m.end() : matches[i + 1].start() if i + 1 < len(matches) else len(body)],
        )
        for i, m in enumerate(matches)
    ]


def _project_problems(text: str) -> list[str]:
    """What is wrong with a project ledger's entries: a heading that is not an entry's, an entry out of shape, or a
    prefix whose entries are not numbered from 1 in file order. Each prefix is numbered by itself, wherever its
    entries sit. Empty if the ledger is well formed."""
    found = [
        f"not an entry's heading: {line}"
        for line in _unfenced(text).split(END)[0].splitlines()
        if line.startswith("### ") and not PROJECT_HEADING_RE.match(line)
    ]
    numbers: dict[str, list[int]] = {}
    for prefix, number, title, body in _project_entries(text):
        numbers.setdefault(prefix, []).append(number)
        found += _problems(f"project entry {prefix}-{number} ({title})", body)
    for prefix, seen in numbers.items():
        if seen != list(range(1, len(seen) + 1)):
            found.append(f"the {prefix}- entries are numbered {seen}, not 1 to {len(seen)} in order")
    return found


@pins("Docs/standards/failure-modes.md")
def test_the_framework_ledger_entries_are_numbered_in_order_with_unique_titles() -> None:
    text = FRAMEWORK.read_text(encoding="utf-8")
    entries = _entries(text)
    assert [n for n, _, _ in entries] == list(range(1, len(entries) + 1))
    assert len(entries) >= 24
    titles = [title for _, title, _ in entries]
    assert len(set(titles)) == len(titles)
    assert _every_entry_heading_parses(text, "") == []


def _problems(where: str, body: str) -> list[str]:
    """What is wrong with one entry's body: a missing label, or the labels out of order. Empty if it is well formed."""
    missing = [label for label in LABELS if label not in body]
    if missing:
        return [f"{where} has no {', '.join(missing)}"]
    order = [body.index(label) for label in LABELS]
    return [] if order == sorted(order) else [f"{where} has its parts out of order"]


@pins("Docs/standards/failure-modes.md")
def test_every_framework_entry_has_a_trigger_a_do_and_a_because_in_that_order() -> None:
    for number, title, body in _entries(FRAMEWORK.read_text(encoding="utf-8")):
        assert _problems(f"entry {number} ({title})", body) == []


@pins("Docs/standards/failure-modes.md")
def test_github_commands_are_labelled_as_examples_not_prescribed() -> None:
    """The core is not tied to one forge: a `gh` command appears only in an entry that says it is a GitHub example."""
    for number, title, body in _entries(FRAMEWORK.read_text(encoding="utf-8")):
        if "`gh " in body:
            assert "on GitHub" in body, (
                f"entry {number} ({title}) prescribes a gh command without saying it is GitHub's"
            )


@pins("Docs/standards/failure-modes.md")
def test_the_trigger_index_points_only_at_entries_that_exist() -> None:
    text = FRAMEWORK.read_text(encoding="utf-8")
    count = len(_entries(text))
    index = text.split("## The ledger")[0].split("## If you notice...")[1]
    cited = {
        int(n) for row in index.splitlines() if row.startswith("| ") for n in re.findall(r"\b\d+\b", row.split("|")[2])
    }
    assert cited and max(cited) <= count and min(cited) >= 1
    assert cited == set(range(1, count + 1)), (
        f"entries missing from the index: {sorted(set(range(1, count + 1)) - cited)}"
    )


@pins("Docs/standards/failure-modes.md")
def test_the_framework_ledger_names_no_vendor_no_sibling_project_and_no_one_stack() -> None:
    found = BANNED.search(FRAMEWORK.read_text(encoding="utf-8"))
    assert not found, f"the framework ledger names {found.group(0)!r}"


@pins("Docs/standards/failure-modes.md")
def test_the_framework_ledger_says_it_is_managed_and_the_project_one_is_the_projects() -> None:
    framework = FRAMEWORK.read_text(encoding="utf-8")
    project = PROJECT.read_text(encoding="utf-8")
    assert "Managed by the template" in framework and "failure-modes-project.md" in framework
    assert "failure-modes.md" in project and "the project's to edit" in project


def test_the_project_ledger_shows_the_shape_and_whatever_entries_it_has_are_well_formed() -> None:
    """A project may append entries; this must stay green when it does. It checks the format, not the count."""
    project = PROJECT.read_text(encoding="utf-8")
    assert all(label in project for label in LABELS)  # the example in the fence shows the shape
    assert _project_problems(project) == []


_BODY = "\n\n**Trigger:** a\n**Do:** b\n**Because:** c\n\n"


def _ledger(*headings: str) -> str:
    """A project ledger whose entries have these headings (without the ``### ``), each well formed."""
    return "# x\n\n## Entries\n\n" + "".join(f"### {h}{_BODY}" for h in headings) + f"{END}\n\nText.\n"


@pytest.mark.parametrize(
    "headings",
    [
        (),
        ("P-1 · One", "P-2 · Two"),
        ("ABC-1 · Ours", "P-1 · One", "P-2 · Two"),  # a fork's entries above the ones it takes
        ("P-1 · One", "ABC-1 · Ours", "P-2 · Two", "ABC-2 · Ours too"),  # or among them
        ("P-1 · One", "A2B-1 · Ours", "XY-1 · A fork of the fork"),
        ("ABC-1 · Ours",),  # and a ledger need have no P- entry
    ],
)
def test_each_prefix_of_a_project_ledger_is_numbered_by_itself(headings: tuple[str, ...]) -> None:
    """A fork's entries keep their numbers when the entries it takes grow in number (#342)."""
    assert _project_problems(_ledger(*headings)) == []
    assert len(_project_entries(_ledger(*headings))) == len(headings)


@pytest.mark.parametrize(
    ("headings", "found"),
    [
        (("P-1 · One", "P-3 · Three"), "the P- entries are numbered [1, 3], not 1 to 2 in order"),
        (("P-2 · Two", "P-1 · One"), "the P- entries are numbered [2, 1], not 1 to 2 in order"),
        (("P-1 · One", "P-1 · Again"), "the P- entries are numbered [1, 1], not 1 to 2 in order"),
        (("ABC-2 · Ours", "P-1 · One"), "the ABC- entries are numbered [2], not 1 to 1 in order"),
        (
            ("P-1 · One", "ABC-1 · Ours", "P-2 · Two", "ABC-3 · Ours"),
            "the ABC- entries are numbered [1, 3], not 1 to 2 in order",
        ),
        (("ABC-1 · Ours", "P-2 · Two"), "the P- entries are numbered [2], not 1 to 1 in order"),
    ],
)
def test_a_prefix_out_of_order_is_found_beside_one_that_is_not(headings: tuple[str, ...], found: str) -> None:
    assert _project_problems(_ledger(*headings)) == [found]


@pytest.mark.parametrize(
    "heading",
    [
        "P-2 - wrong separator",
        "abc-1 · A prefix in small letters",
        "Abc-1 · A prefix in mixed case",
        "1A-1 · A prefix that starts with a digit",
        "ABC1 · No hyphen",
        "-1 · No prefix",
        "P- · No number",
        "A_B-1 · Another character in the prefix",
        "P-1 ·",
        "A note, not an entry",
    ],
)
def test_a_heading_that_is_not_an_entrys_is_found_and_is_no_entry(heading: str) -> None:
    text = _ledger("P-1 · One", heading)
    assert _project_problems(text) == [f"not an entry's heading: ### {heading}"]
    assert [(p, n) for p, n, _, _ in _project_entries(text)] == [("P", 1)]


def test_a_forks_entry_is_held_to_the_shape_of_an_entry() -> None:
    text = _ledger("P-1 · One").replace(END, f"### ABC-1 · Ours\n\n**Trigger:** a\n**Do:** b\n\n{END}")
    assert _project_problems(text) == ["project entry ABC-1 (Ours) has no **Because:**"]


def test_a_project_ledger_is_read_to_how_to_add_an_entry_and_not_inside_a_fence() -> None:
    fence = "```markdown\n### P-7 · An example\n### not an entry\n```\n\n"
    text = _ledger("P-1 · One").replace("## Entries\n\n", "## Entries\n\n" + fence) + "\n### P-9 · Below the end\n"
    assert _project_problems(text) == []
    assert [(p, n) for p, n, _, _ in _project_entries(text)] == [("P", 1)]


def test_the_end_heading_inside_a_fence_does_not_end_the_ledger() -> None:
    """A fence is an example, so 'How to add an entry' inside one ends nothing: what follows it is read, its
    headings and its numbers. Before a prefix was read, the headings stopped at the fence and the numbers did
    not, so a heading out of shape after it was missed; the release that reads prefixes says so in its notes."""
    fence = f"```markdown\n{END}\n```\n\n"
    text = _ledger("P-1 · One", "P-2 - wrong separator").replace("## Entries\n\n", "## Entries\n\n" + fence)
    assert _project_problems(text) == ["not an entry's heading: ### P-2 - wrong separator"]
    assert [(p, n) for p, n, _, _ in _project_entries(text)] == [("P", 1)]
    text = _ledger("P-1 · One", "ABC-2 · Ours").replace("## Entries\n\n", "## Entries\n\n" + fence)
    assert _project_problems(text) == ["the ABC- entries are numbered [2], not 1 to 1 in order"]


def test_the_entry_parser_sees_a_project_entry_and_a_malformed_heading() -> None:
    sample = (
        "# x\n\n### P-1 · Real\n\n**Trigger:** a\n**Do:** b\n**Because:** c\n\n### P-2 - wrong separator\n\n"
        "## How to add an entry\n\n### P-9 · Not an entry\n"
    )
    assert [n for n, _, _ in _entries(sample, "P-")] == [1]
    assert _every_entry_heading_parses(sample, "P-") == ["### P-2 - wrong separator"]


def test_the_entry_checker_catches_missing_and_misordered_labels() -> None:
    assert _problems("e", "**Trigger:** a\n**Do:** b\n**Because:** c\n") == []
    assert _problems("e", "**Trigger:** a\n**Do:** b\n") == ["e has no **Because:**"]
    assert _problems("e", "**Because:** c\n**Trigger:** a\n**Do:** b\n") == ["e has its parts out of order"]
