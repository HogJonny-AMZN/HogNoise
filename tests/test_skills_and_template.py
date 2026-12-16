"""
Framework: tests for the pull request template and the skills the template ships.
Package: tests/test_skills_and_template

They read the repository they run in (the payload in the template, a made repository elsewhere): the skills are managed
files, so every repository must carry them intact.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

import pytest

from pins import pins, shipped

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / ".github" / "pull_request_template.md"
SKILLS = ROOT / ".agents" / "skills"
DEFINITION_OF_DONE = ROOT / "Docs" / "standards" / "definition-of-done.md"
SECTIONS = ("What changed", "Verified", "Decisions", "Wrong along the way", "Review", "Not covered")
FRONTMATTER_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
# Words that tie a skill to one tool, one forge's vocabulary without saying so, or one of the repositories it came from.
BANNED = re.compile(
    r"claude|gemini|copilot|cursor|codex|anthropic|openai|hogshade|largeworlds|spritejammer"
    r"|\bIDE\b|editor's focus|(?<!\.\.)/deliberate-review|agent tool|subagent tool|synchronously",
    re.IGNORECASE,
)


def _flat(path: Path) -> str:
    """The file's text with emphasis marks removed and whitespace joined, so a pin survives formatting changes."""
    return " ".join(path.read_text(encoding="utf-8").replace("**", "").replace("*", "").split())


def _frontmatter(text: str) -> dict[str, str]:
    """The leading `---` block as a flat mapping, rejecting what a real YAML loader (a harness) would reject or misread.

    Each line must be `key: value` with a plain single-line value: no colon-space or ` #` inside it (YAML reads them as
    mapping or a comment), and no block scalar (`>` or `|`), quote or continuation line.
    """
    match = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, "no frontmatter"
    result: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, separator, value = line.partition(": ")
        assert separator and re.fullmatch(r"[a-z][a-z-]*", key), f"not a `key: value` line: {line!r}"
        assert key not in result, f"{key} twice"
        assert value and value[0] not in ">|\"'[{&*!%@`", f"{key}: a value YAML would not read as plain text"
        assert ": " not in value and " #" not in value, f"{key}: a colon-space or ' #' in a plain value"
        result[key] = value
    return result


def test_the_frontmatter_parser_rejects_what_a_real_yaml_loader_would() -> None:
    good = "---\nname: x-y\ndescription: Use it when asked.\n---\nbody\n"
    assert _frontmatter(good) == {"name": "x-y", "description": "Use it when asked."}
    for bad in (
        "---\nname: x\ndescription: Use this: when asked\n---\n",
        "---\nname: x\ndescription: >\n  folded\n---\n",
        "---\nname: x\ndescription: a # comment\n---\n",
        '---\nname: x\ndescription: "quoted"\n---\n',
        "---\nname: x\n  continued: line\n---\n",
        "---\nname: x\nname: y\n---\n",
        "no frontmatter\n",
    ):
        try:
            _frontmatter(bad)
        except AssertionError:
            continue
        raise AssertionError(f"accepted {bad!r}")


# The skills every repository has, whatever its modules: each is asked for by name below.
ALWAYS_SHIPPED = (
    "batch",
    "build-test-first",
    "find-the-cause",
    "deliberate-review",
    "pick-up-where-it-stopped",
    "review-and-pr",
    "set-up-this-machine",
    "think-it-through",
    "write-a-plan",
)


def _skill_names(skills: Path = SKILLS) -> list[str]:
    """Every skill to ask for: the ones always shipped, and each folder there is, a project's own included."""
    return sorted({*ALWAYS_SHIPPED, *(p.name for p in skills.iterdir() if p.is_dir())})


def test_the_skills_asked_for_are_the_shipped_ones_and_every_folder(tmp_path: Path) -> None:
    (tmp_path / "our-own").mkdir()
    (tmp_path / "a-file.md").write_text("not a skill\n", encoding="utf-8")
    assert _skill_names(tmp_path) == sorted([*ALWAYS_SHIPPED, "our-own"])


@pytest.mark.parametrize(
    "name", [pytest.param(name, marks=pins(f".agents/skills/{name}/SKILL.md"), id=name) for name in _skill_names()]
)  # one case per skill: an override accepts a deletion (the sync check, ``missing``), and excuses that one only
def test_every_skill_is_a_folder_with_a_skill_md(name: str) -> None:
    assert (SKILLS / name / "SKILL.md").is_file(), name


def test_every_skill_md_has_the_frontmatter_a_harness_reads_and_its_folders_name() -> None:
    folders = sorted(p for p in SKILLS.iterdir() if (p / "SKILL.md").is_file())  # presence is the test above
    for folder in folders:
        meta = _frontmatter((folder / "SKILL.md").read_text(encoding="utf-8"))
        assert set(meta) <= FRONTMATTER_KEYS and {"name", "description"} <= set(meta), folder.name
        assert meta["name"] == folder.name, folder.name
        assert re.fullmatch(r"[a-z][a-z0-9]*(-[a-z0-9]+)*", meta["name"]) and len(meta["name"]) <= 64
        assert 60 <= len(meta["description"]) <= 1024, f"{folder.name}: description length {len(meta['description'])}"


def _links_that_do_not_resolve(path: Path, root: Path = ROOT) -> list[str]:
    broken = []
    for target in re.findall(r"\]\(([^)\s]+)\)", path.read_text(encoding="utf-8")):
        if re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", target) or target.startswith("#"):
            continue
        resolved = Path(os.path.normpath(path.parent / target.split("#")[0]))
        current = root
        for part in resolved.relative_to(root).parts:  # case-exact, as a case-sensitive runner will see it
            if part not in {child.name for child in current.iterdir()}:
                broken.append(target)
                break
            current = current / part
    return broken


def test_links_in_the_skills_and_the_template_resolve_with_the_right_case() -> None:
    for path in [*SKILLS.rglob("*.md"), TEMPLATE]:
        assert _links_that_do_not_resolve(path) == [], path.relative_to(ROOT)


def test_the_link_check_sees_a_fragment_and_a_case_mistake(tmp_path: Path) -> None:
    # In a folder of the test's own: a probe written into the repository's skills is read by the link test on another
    # worker (project ledger P-29).
    skill = tmp_path / ".agents" / "skills" / "deliberate-review"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("# Skill\n", encoding="utf-8")
    probe = skill / "_probe.md"
    probe.write_text("[ok](SKILL.md#x) [bad](skill.md#x) [bad2](references/missing.md)\n", encoding="utf-8")
    assert _links_that_do_not_resolve(probe, tmp_path) == ["skill.md#x", "references/missing.md"]


NEUTRAL_DOCUMENTS = shipped(ROOT, sorted(p.relative_to(ROOT).as_posix() for p in [*SKILLS.rglob("*.md"), TEMPLATE]))


@pytest.mark.parametrize(
    "rel", [pytest.param(rel, marks=pins(rel), id=rel) for rel in NEUTRAL_DOCUMENTS]
)  # one case per document: overriding one excuses that one
def test_each_skill_and_the_template_is_neutral_about_tools_and_the_projects_it_came_from(rel: str) -> None:
    found = BANNED.search((ROOT / rel).read_text(encoding="utf-8"))
    assert not found, f"{rel} names {found.group(0)!r}"


def test_only_the_documents_the_lock_lists_are_held_to_the_frameworks_neutrality(tmp_path: Path) -> None:
    documents = [".agents/skills/deliberate-review/SKILL.md", ".agents/skills/maya-check/SKILL.md"]
    assert shipped(tmp_path, documents) == documents  # no lock: the payload itself
    (tmp_path / "framework.lock").write_text(json.dumps({"files": {documents[0]: "x"}}), encoding="utf-8")
    assert shipped(tmp_path, documents) == documents[:1]  # a skill the project added is its own
    (tmp_path / "framework.lock").write_text("not json", encoding="utf-8")
    assert shipped(tmp_path, documents) == documents  # unreadable: nothing is excused
    (tmp_path / "framework.lock").write_text("[" * 200000, encoding="utf-8")
    assert (
        shipped(tmp_path, documents) == documents
    )  # nested deeply enough to overflow the parser: still nothing excused


def test_the_neutrality_guard_can_fail_and_there_are_documents_to_read() -> None:
    assert len(NEUTRAL_DOCUMENTS) >= 4
    for control in (
        "a Claude subagent",
        "the IDE focus",
        "run /deliberate-review",
        "the Agent tool",
        "run synchronously",
    ):
        assert BANNED.search(control), control  # the guard can fail
    # one skill's link to another is not one harness's command for it; the command inside a link's text still is
    assert not BANNED.search("as in [deliberate-review](../deliberate-review/SKILL.md)")
    assert BANNED.search("[run /deliberate-review](../deliberate-review/SKILL.md)")


@pins(".agents/skills/deliberate-review/SKILL.md")
def test_the_reviewer_is_a_role_that_has_not_seen_the_authors_reasoning() -> None:
    review = _flat(SKILLS / "deliberate-review" / "SKILL.md")
    assert "has not seen the author's reasoning" in review and "That is a role, not a tool" in review
    assert "Leave out your own summary of the change" in review


@pins(".agents/skills/deliberate-review/references/rubric.md")
def test_the_rubric_has_ten_metrics_a_seven_baseline_hard_findings_and_the_output_template() -> None:
    rubric = (SKILLS / "deliberate-review" / "references" / "rubric.md").read_text(encoding="utf-8")
    table = rubric.split("## Metrics")[1].split("## Baseline")[0]
    metrics = [m for m in re.findall(r"^\| ([A-Z][A-Za-z ]+) \| ", table, re.MULTILINE) if m != "Metric"]
    assert metrics == [
        "Design",
        "Architecture",
        "Readability",
        "Maintainability",
        "Performance",
        "Security",
        "Error handling",
        "Logging",
        "Coding standards",
        "Layering",
    ]
    flat = " ".join(rubric.split())
    assert (
        "7/10 per metric is the bar" in flat and "### Below baseline (< 7)" in rubric and "### Hard findings" in rubric
    )
    assert "Any hard finding makes the verdict `needs work`" in flat and "do not claim a pass" in flat


@pins(".agents/skills/review-and-pr/SKILL.md")
def test_review_and_pr_keeps_the_rules_the_ledger_and_the_definition_of_done_state() -> None:
    skill = _flat(SKILLS / "review-and-pr" / "SKILL.md")
    for phrase in (
        "run unpiped",
        "Stage named paths",
        "a person's identity, never an agent's",
        "an agent never merges",
        "an agent never merges unless the repository's merge policy names it, under its condition",
        "and may merge anything",
        "`signoff` true",
        "no attribution line for an AI",
        "read it; do not assume it",
        "--body-file",
        "decide valid or not from the code, not from the comment's confidence",
        "open a tracker issue before the pull request merges",
        "Look for the review without being asked.",
        "resolve each one whose finding is fixed or mitigated, without waiting to be told",
        "the fix pushed and verified on the branch",
        "the reply does not wait",
        "one that declines or defers stays open",
        "A refuted finding's thread stays open",  # issue 471
        "The checklist at its end stays in the description",  # issue 504
        "stays unticked, with the reason on its line",
        "names the commit only after the commit exists",
        "suppressed comments",
        "--paginate",
        "issues/<n>/comments",
        "resolveReviewThread",
        "retarget the stack",
        "say so in the pull request and do not claim a pass",
        "never merge",
    ):
        assert phrase in skill, phrase


@pins(".github/pull_request_template.md")
def test_the_pull_request_template_has_every_section_and_the_checks_the_definition_of_done_names() -> None:
    text = TEMPLATE.read_text(encoding="utf-8")
    for section in (*SECTIONS, "Measured"):
        assert re.search(rf"^## {section}\s*$", text, re.MULTILINE), section
    assert "| Decision | Alternative | Why | Reverse cost |" in text
    assert "**Board:**" in text and "MORE THAN 8" in text
    assert len(re.findall(r"^- \[ \] (.+)$", text, re.MULTILINE)) == 7
    flat = " ".join(text.split())
    for phrase in (
        "`make check` passes locally, **run unpiped**",
        "Error paths:",
        "New terms:",
        "Docs match reality, as the definition of done lists them",
        "there are no more than 8",
        "before the session ends",
        "back to back",
        # Issue 504: what to do with the boxes.
        "This checklist stays in the description and is never deleted",
        "Tick a box only after checking it against the head commit",
        "stays unticked, with the reason on its line",
        "Read the boxes again after every push",
    ):
        assert phrase in flat, phrase
    checklist = text.split("\n---\n")[-1]
    assert checklist.lstrip().startswith("<!--"), "the checklist's comment comes before its boxes"


def test_the_template_title_example_names_nothing_of_the_template_repository() -> None:
    title = TEMPLATE.read_text(encoding="utf-8").split("-->")[0]
    assert not re.search(r"\binit\b|framework|lock\b|payload|plan task 4", title, re.IGNORECASE)


REVIEW_TRIGGER = "Which review runs"
#: The heading before 0.15.4; no managed document cites it any more.
OLD_REVIEW_TRIGGER = "When the deliberate review runs"
REVIEW_TOOL = "review_policy.py"


@pins("Docs/standards/definition-of-done.md")
def test_items_9_and_10_of_the_definition_of_done_name_the_review_tool() -> None:
    rows = {
        row.split("|")[1].strip(): row
        for row in DEFINITION_OF_DONE.read_text(encoding="utf-8").splitlines()
        if row.startswith("| 9 |") or row.startswith("| 10 |")
    }
    assert REVIEW_TOOL in rows["9"] and "remedied" in rows["9"]
    assert REVIEW_TOOL in rows["10"] and "tier" in rows["10"]


@pins(".github/pull_request_template.md")
def test_the_template_s_review_comment_names_the_tool_and_is_never_deleted() -> None:
    text = TEMPLATE.read_text(encoding="utf-8")
    review = text.split("## Review", 1)[1].split("## ", 1)[0]
    assert REVIEW_TOOL in review and "Tier:" in review and "Never delete this section" in review
    assert f"{REVIEW_TOOL} remedied" in text.split("- [ ] Review:", 1)[1].split("- [ ]", 1)[0]


@pins(".agents/skills/review-and-pr/SKILL.md")
def test_review_and_pr_names_tier_request_and_remedied() -> None:
    text = _flat(SKILLS / "review-and-pr" / "SKILL.md")
    for command in ("tier", "request", "remedied"):
        assert f"{REVIEW_TOOL} {command}" in text, command


@pins(
    "Docs/standards/definition-of-done.md",
    ".github/pull_request_template.md",
    ".agents/skills/deliberate-review/SKILL.md",
    ".agents/skills/review-and-pr/SKILL.md",
)
def test_the_documents_that_cited_the_old_review_heading_cite_the_new_one() -> None:
    for path in (
        DEFINITION_OF_DONE,
        TEMPLATE,
        SKILLS / "deliberate-review" / "SKILL.md",
        SKILLS / "review-and-pr" / "SKILL.md",
    ):
        assert OLD_REVIEW_TRIGGER not in _flat(path), path.name


@pins("Docs/standards/definition-of-done.md")
def test_the_review_trigger_has_its_name_in_the_definition_of_done() -> None:
    assert f"## {REVIEW_TRIGGER}" in DEFINITION_OF_DONE.read_text(encoding="utf-8")


@pins(".github/pull_request_template.md")
def test_the_review_trigger_has_its_name_in_the_template() -> None:
    assert REVIEW_TRIGGER in TEMPLATE.read_text(encoding="utf-8")


@pins(".agents/skills/deliberate-review/SKILL.md")
def test_the_review_trigger_has_its_name_in_the_skill() -> None:
    assert REVIEW_TRIGGER in _flat(SKILLS / "deliberate-review" / "SKILL.md")


def _relative_links(text: str) -> list[str]:
    """The link targets that have no scheme and are not a fragment. A forge does not rewrite one of these in a pull
    request's description, so it opens nothing there. A target may hold a space (a placeholder, ``<ticket id>``)."""
    return [
        target
        for target in re.findall(r"\]\(([^)]+)\)", text)
        if not re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", target) and not target.startswith("#")
    ]


def test_the_relative_link_finder_sees_a_placeholder_path_and_passes_an_address_and_a_fragment() -> None:
    text = (
        "[a](Docs/plan/board/<ticket id>.md) [b](https://h/o/r/blob/main/a.md) [c](#x) [d](../a.md) [e](mailto:a@b.c)"
    )
    assert _relative_links(text) == ["Docs/plan/board/<ticket id>.md", "../a.md"]
    assert _relative_links("no link here, and `[x]` is not one") == []


@pins(".github/pull_request_template.md")
def test_the_pull_request_template_carries_no_relative_link() -> None:
    """Its Board line was one, and every pull request opened from the template had a Board link that opened nothing."""
    text = TEMPLATE.read_text(encoding="utf-8")
    assert _relative_links(text) == []
    assert "/blob/<branch>/Docs/plan/board/<ticket id>.md" in text


@pins(".agents/skills/review-and-pr/SKILL.md")
def test_review_and_pr_asks_for_links_that_open_in_the_description_and_in_a_reply() -> None:
    skill = _flat(SKILLS / "review-and-pr" / "SKILL.md")
    for phrase in (
        "Every pull request, issue and file the description mentions is a link that opens",
        "/blob/<branch>/<path>",
        "`Closes #N` stays bare",
        "A reply links what it mentions the same way",
    ):
        assert phrase in skill, phrase


@pins("Docs/standards/workflow.md")
def test_the_workflow_has_the_three_rules_for_a_reference() -> None:
    workflow = _flat(ROOT / "Docs" / "standards" / "workflow.md")
    for phrase in (
        "Every reference is a link that opens.",
        "every pull request and every issue mentioned is a link to it",
        "is a link to the file itself on its branch",
        "a link to another of its files stays relative",
    ):
        assert phrase in workflow, phrase


@pins(".agents/skills/batch/SKILL.md")
def test_the_batch_skill_keeps_what_may_join_what_goes_alone_and_the_one_proof() -> None:
    skill = _flat(SKILLS / "batch" / "SKILL.md")
    for phrase in (
        "It is decided.",
        "It is independent of the others.",
        "a one-way door; a rename or a rewrite across many files; and a change to the gate, a check or the CI workflow",
        "six tickets or eight decisions, whichever comes first",
        "Tests for every ticket first.",
        "Tickets that change managed files share the lock",
        "Run the full gate once, alone and unpiped",
        "do not rerun it per ticket",
        "What changed has one block per ticket",
        "each issue has its own `Closes #N` line",
    ):
        assert phrase in skill, phrase


@pins("Docs/standards/workflow.md")
def test_the_workflow_has_the_batch_rule_and_names_the_skill() -> None:
    workflow = _flat(ROOT / "Docs" / "standards" / "workflow.md")
    for phrase in (
        "Independent, decided tickets are built as one batch.",
        "one gate run, one CI run and one read by a person",
        "never go in a batch",
        "the `batch` skill",
    ):
        assert phrase in workflow, phrase


@pins(".github/pull_request_template.md")
def test_the_pull_request_template_takes_a_batch() -> None:
    text = " ".join(TEMPLATE.read_text(encoding="utf-8").split())
    assert "a batch lists each of its tickets" in text and "one block per ticket" in text


# ---- the pull request and its review (the design *Tickets take the pipeline's best*, section 2)
@pins(".github/pull_request_template.md")
def test_the_pull_request_template_asks_open_questions_of_a_login_and_records_the_round_and_person_time() -> None:
    text = TEMPLATE.read_text(encoding="utf-8")
    assert re.search(r"^## Open questions\s*$", text, re.MULTILINE)
    assert re.search(r"^\*\*Review round:\*\* ", text, re.MULTILINE)
    assert re.search(r"^\*\*Person time \(minutes\):\*\* ", text, re.MULTILINE)
    flat = " ".join(text.split())
    for phrase in (
        "`Q1 (@login): ...`",
        "`A1 (@login): ...`",
        "Nothing merges with a question open",
        "its State or its progress",
        "review and decisions included",
        "After the third that fails",
    ):
        assert phrase in flat, phrase


@pins(".github/pull_request_template.md")
def test_the_template_as_it_stands_names_no_ticket_and_asks_no_question() -> None:
    """Its own examples sit in comments, which the description check does not read, so they name no ticket and ask
    nothing. Its Board line left as it stands is an omission, which the template says is not an answer."""
    import check_commit_msg as ccm

    text = TEMPLATE.read_text(encoding="utf-8")
    assert ccm.board_tickets(text) == [] and ccm.question_reasons(text, frozenset({"ada"})) == []
    assert ccm.check_description(text) == []
    (empty,) = ccm.board_line_reasons(text)
    assert "names no ticket" in empty


@pins(".agents/skills/review-and-pr/SKILL.md")
def test_review_and_pr_escalates_after_the_third_failed_round_and_reads_the_description_first() -> None:
    skill = _flat(SKILLS / "review-and-pr" / "SKILL.md")
    for phrase in (
        "Review rounds.",
        "`Review round:`",
        "After the third round that fails, the work goes to a person on the roster",
        "a summary of what was tried",
        "never a fourth round by the same author",
        "issues/376",
        "`Q1 (@login): ...`",
        "--pr-body",
        "its State or its progress",
        "Person time (minutes)",
    ):
        assert phrase in skill, phrase


@pins(".agents/skills/deliberate-review/SKILL.md", ".agents/skills/deliberate-review/references/rubric.md")
def test_the_review_report_ends_with_one_machine_readable_result_line() -> None:
    skill = _flat(SKILLS / "deliberate-review" / "SKILL.md")
    rubric = (SKILLS / "deliberate-review" / "references" / "rubric.md").read_text(encoding="utf-8")
    assert "`Review result: PASS` or `Review result: FAIL`" in skill
    template = rubric.split("## Output template", 1)[1]
    report = template.split("```", 2)[1]
    assert report.rstrip().splitlines()[-1] == "Review result: <PASS | FAIL>", report
    flat = " ".join(rubric.split())
    assert "`PASS` when the verdict is `pass`, `FAIL` when it is `needs work`" in flat
    assert "nothing after it" in flat


# The skills adapted from another pack: each skill here, and the pack's skills it was adapted from.
PORTED_FROM = {
    "think-it-through": ("brainstorming",),
    "write-a-plan": ("writing-plans",),
    "build-test-first": ("executing-plans", "test-driven-development"),
    "find-the-cause": ("systematic-debugging",),
}
PORTED = tuple(PORTED_FROM)
NOTICE = SKILLS / "NOTICE.md"
PACK = "obra/superpowers"
#: The commit of the pack the skills were read at, and its copyright line.
PACK_COMMIT = "22f0b463e7a5"
PACK_COPYRIGHT = "Copyright (c) 2025 Jesse Vincent"
#: SHA-256 of the pack's permission text at that commit, whitespace joined, from its first word to its last:
#: ``hashlib.sha256(_permission_text(<the pack's LICENSE>).encode()).hexdigest()``.
LICENCE_SHA256 = "fe2a9817987f862eaced948f0468c7f51d2fedfc48c5c505b246a49a3870e9a5"
LICENCE_FIRST, LICENCE_LAST = "Permission is hereby granted", "SOFTWARE."
# The pack's own machinery, which an adapted skill does not carry: its way of calling a skill, its words for a person
# and for starting a reviewer, its tags (a capital after the bracket: a placeholder such as <name> is not one), and
# its address anywhere but the attribution paragraph.
PACK_MACHINERY = re.compile(
    r"(?i:superpowers:|human partner|sub-skill|\bdispatch(?:es|ed|ing)?\b|obra/superpowers)|</?[A-Z][A-Za-z-]*>"
)
PORTED_WORD_MAX = 1200
# What each links, as the end of a link's target: the standard that holds the rule, and the skill it hands on to.
MUST_LINK = {
    "think-it-through": ("standards/workflow.md", "deliberate-review/SKILL.md"),
    "write-a-plan": (
        "standards/workflow.md",
        "standards/testing.md",
        "standards/updating.md",
        "review-and-pr/SKILL.md",
    ),
    "build-test-first": (
        "standards/definition-of-done.md",
        "standards/testing.md",
        "standards/tooling.md",
        "find-the-cause/SKILL.md",
    ),
    "find-the-cause": (
        "standards/failure-modes.md",
        "standards/python.md",
        "standards/testing.md",
        "build-test-first/SKILL.md",
    ),
}
# The questions each settles where its original said otherwise, or said nothing: one phrase each.
PINNED = {
    "think-it-through": (
        "The report ends in the recommendation",
        "That is not leave to build",
        "never as agreed",
        "say the check is owed",
        "Approval covers what was shown",
    ),
    "write-a-plan": (
        "seen neither the code nor the spec",
        "copied, not paraphrased",
        "A plan longer than its code has written the code",
        "Run each task's commands in order",
        "(not done: reason)",
    ),
    "build-test-first": (
        "fail, not error",
        "A test that passes at once is wrong",
        "record the difference in the plan",
        "the fast stages after a task",
        "the full gate once, on the finished tree",
        "Take the change out, see the test fail, put it back",
        "logged, not done",
        "A one-way door stops for the person",
        "trust the record",
    ),
    "find-the-cause": (
        "No fix before the cause is known",
        "say first what result would change your mind",
        "never a second fix on top of the first",
        "After three fixes that failed, stop",
        "say it is not explained, and open an issue",
        "taken out again",
    ),
}
PORTED_CASES = [pytest.param(name, marks=pins(f".agents/skills/{name}/SKILL.md"), id=name) for name in PORTED]


def _permission_text(text: str) -> str:
    """The permission text in ``text``, whitespace joined: from its first words to the last ``SOFTWARE.``."""
    flat = " ".join(text.split())
    assert LICENCE_FIRST in flat and LICENCE_LAST in flat, "no permission text: its first or last words are missing"
    return flat[flat.index(LICENCE_FIRST) : flat.rindex(LICENCE_LAST) + len(LICENCE_LAST)]


def _digest(text: str) -> str:
    return hashlib.sha256(_permission_text(text).encode("utf-8")).hexdigest()


def test_the_permission_text_is_cut_at_its_first_and_last_words_and_one_word_changes_its_digest() -> None:
    licence = f"{LICENCE_FIRST}, free of charge.\nTHE SOFTWARE IS PROVIDED.\nDEALINGS IN THE {LICENCE_LAST}"
    assert _permission_text(f"# Notice\n\n```text\n{licence}\n```\n") == " ".join(licence.split())
    assert _digest(f"before\n{licence}\nafter") == _digest(licence.replace("\n", "  \n"))  # whitespace is not text
    assert _digest(licence.replace("free", "fee")) != _digest(licence)


@pins(".agents/skills/NOTICE.md")
def test_the_notice_holds_the_packs_copyright_line_and_its_permission_text_unchanged() -> None:
    text = NOTICE.read_text(encoding="utf-8")
    flat = " ".join(text.split())
    assert PACK_COPYRIGHT in flat and PACK in flat and PACK_COMMIT in flat
    for name in PORTED:
        assert f"`{name}`" in flat, name
    assert _digest(text) == LICENCE_SHA256


def _paragraphs(text: str) -> list[str]:
    return [" ".join(block.split()) for block in text.split("\n\n")]


@pytest.mark.parametrize("name", PORTED_CASES)
def test_each_adapted_skill_ships_one_file(name: str) -> None:
    found = sorted(p.relative_to(ROOT).as_posix() for p in (SKILLS / name).rglob("*") if p.is_file())
    assert shipped(ROOT, found) == [f".agents/skills/{name}/SKILL.md"]  # a project's own project.md is not the lock's


@pytest.mark.parametrize("name", PORTED_CASES)
def test_each_adapted_skill_has_one_title_and_says_where_it_came_from_after_the_extension_paragraph(name: str) -> None:
    text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
    assert re.findall(r"^# (.+)$", text, re.MULTILINE) == [name]
    paragraphs = _paragraphs(text)
    extension = [i for i, p in enumerate(paragraphs) if p.startswith("**This project's additions**")]
    assert len(extension) == 1
    attribution = paragraphs[extension[0] + 1]
    assert attribution.startswith("Adapted from "), attribution
    for original in PORTED_FROM[name]:
        assert f"`{original}`" in attribution, original
    for part in (
        f"[{PACK}](https://github.com/{PACK})",
        f"`{PACK_COMMIT}`",
        PACK_COPYRIGHT,
        "[NOTICE.md](../NOTICE.md)",
    ):
        assert part in attribution, part


@pytest.mark.parametrize("name", PORTED_CASES)
def test_each_adapted_skill_carries_none_of_the_packs_machinery(name: str) -> None:
    text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
    blocks = text.split("\n\n")
    after = [i + 1 for i, block in enumerate(blocks) if block.lstrip().startswith("**This project's additions**")]
    assert len(after) == 1  # the one paragraph the attribution test reads, and no other, may name the pack
    rest = "\n\n".join(block for i, block in enumerate(blocks) if i != after[0])
    found = PACK_MACHINERY.search(rest)
    assert not found, f"{name} has {found.group(0)!r}"


def test_the_machinery_guard_can_fail_and_passes_what_a_skill_must_be_able_to_say() -> None:
    for control in (
        "use superpowers:brainstorming",
        "your human partner",
        "a required sub-skill",
        "Dispatch a reviewer",
        "dispatched",
        "<HARD-GATE>",
        "</Good>",
        "see obra/superpowers",
    ):
        assert PACK_MACHINERY.search(control), control
    for allowed in (
        "Docs/superpowers/specs/",
        "Docs/design/<date>-<topic>.md",
        "type/<slug>",
        "a < b > c",
        "a one-line dispatcher",
    ):
        assert not PACK_MACHINERY.search(allowed), allowed


@pytest.mark.parametrize("name", PORTED_CASES)
def test_each_adapted_skill_links_the_standards_it_defers_to_and_the_skill_it_hands_on_to(name: str) -> None:
    text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
    targets = [target.split("#")[0] for target in re.findall(r"\]\(([^)\s]+)\)", text)]
    for wanted in MUST_LINK[name]:
        assert any(target.endswith(wanted) for target in targets), wanted


@pytest.mark.parametrize("name", PORTED_CASES)
def test_each_adapted_skill_is_short_enough_to_be_read_whole(name: str) -> None:
    words = len((SKILLS / name / "SKILL.md").read_text(encoding="utf-8").split())
    assert words <= PORTED_WORD_MAX, f"{name}: {words} words"


@pytest.mark.parametrize("name", PORTED_CASES)
def test_each_adapted_skill_keeps_what_it_settled(name: str) -> None:
    skill = _flat(SKILLS / name / "SKILL.md")
    for phrase in PINNED[name]:
        assert phrase in skill, phrase


@pins("AGENTS.md")
def test_agents_md_links_every_skill_every_repository_has_and_carries_no_count_of_them() -> None:
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for name in ALWAYS_SHIPPED:
        assert f"](.agents/skills/{name}/SKILL.md)" in text, name
    skills = text.split("## Skills and tools")[1]
    assert not re.search(r"\b(two|three|four|five|six|seven|eight|nine|ten|\d+)\b", skills, re.IGNORECASE), "a count"


@pins(".agents/skills/pick-up-where-it-stopped/SKILL.md")
def test_pick_up_where_it_stopped_names_the_brief_the_previous_holder_and_the_section() -> None:
    skill = _flat(SKILLS / "pick-up-where-it-stopped" / "SKILL.md")
    for phrase in (
        "render_streams.py --brief",
        "Was owned by",
        "## Where it stopped",
        "- <UTC day> <HH:MM> | @<new> | <status> | Picked up from @<old>.",
    ):
        assert phrase in skill, phrase


@pins(".agents/skills/set-up-this-machine/SKILL.md")
def test_set_up_this_machine_follows_the_page_and_holds_no_install_line() -> None:
    path = SKILLS / "set-up-this-machine" / "SKILL.md"
    assert path.is_file(), "the skill an agent follows to set up a machine is missing"
    text = path.read_text(encoding="utf-8")
    assert _frontmatter(text)["name"] == "set-up-this-machine"
    body = " ".join(text.split("\n---\n", 1)[1].split())  # after the front matter, its lines joined
    for phrase in ("tooling.md#set-up-this-machine", "Install only on the person's yes.", "Step 6 is the person's."):
        assert phrase in body, phrase
    for install_line in ("install.ps1", "install.sh"):  # the page's lines are the ones run; the skill copies none
        assert install_line not in body, install_line


@pins(".agents/skills/set-up-this-machine/SKILL.md")
def test_set_up_this_machine_looks_in_the_installers_folder_before_installing() -> None:
    """A ``uv`` installed before the shell started is not on its path: the trial's agent found one there (the build)."""
    text = (SKILLS / "set-up-this-machine" / "SKILL.md").read_text(encoding="utf-8")
    body = " ".join(text.split("\n---\n", 1)[1].split())
    look = "look in the installer's folder"
    assert look in body, "step 1 does not look for a uv the shell's path does not reach"
    for phrase in ("`UV_INSTALL_DIR`", r"`%USERPROFILE%\.local\bin`", "`~/.local/bin`", "with no install"):
        assert phrase in body, phrase
    assert body.index(look) < body.index("Install only on the person's yes.")


@pins(".agents/skills/set-up-this-machine/SKILL.md")
def test_set_up_this_machine_gives_git_bash_the_folder_in_posix_form() -> None:
    """Git Bash splits a ``C:\\...`` path entry at its colon: the deliberate review's probe (machine setup)."""
    text = (SKILLS / "set-up-this-machine" / "SKILL.md").read_text(encoding="utf-8")
    body = " ".join(text.split("\n---\n", 1)[1].split())
    assert "Git Bash" in body, "the skill gives no path form for Git Bash on Windows"
    for phrase in ('`cygpath -u "<folder>"`', "`$HOME/.local/bin`"):
        assert phrase in body, phrase
    step_1 = body.index("look in the installer's folder")
    git_bash_folder = "in Git Bash, `$HOME/.local/bin`"  # step 1 is read first: it says so there too
    assert git_bash_folder in body[step_1:], "step 1 does not give Git Bash its folder"
    assert body.index(git_bash_folder, step_1) < body.index("Install only on the person's yes.")


@pins("AGENTS.md")
def test_agents_md_read_first_opens_with_the_machine_setup_paragraph() -> None:
    lines = (ROOT / "AGENTS.md").read_text(encoding="utf-8").splitlines()  # as written: the lead's ** is the point
    read_first = lines.index("## Read first")
    first_item = next(i for i in range(read_first, len(lines)) if lines[i].startswith("1. "))
    leads = [i for i, line in enumerate(lines) if line.startswith("**A machine not set up for this repository.**")]
    assert leads and read_first < leads[0] < first_item, "Read first does not open with the machine-setup paragraph"


@pins("AGENTS.md")
def test_agents_md_read_first_follows_pick_up_where_it_stopped() -> None:
    read_first = _flat(ROOT / "AGENTS.md").split("## Read first")[1].split("## Non-negotiable rules")[0]
    assert (
        "Then follow the [pick-up-where-it-stopped](.agents/skills/pick-up-where-it-stopped/SKILL.md) skill: it says"
        " whether a work stream changed or stalled since your last session, and says nothing when none did."
    ) in read_first


@pins("Docs/standards/workflow.md")
def test_the_workflow_has_the_builder_check_and_names_the_skill_at_each_stage_that_has_one() -> None:
    workflow = _flat(ROOT / "Docs" / "standards" / "workflow.md")
    for phrase in (
        "A design and a spec get a builder check before a person reads them.",
        "reads the document as the one who must build it",
        "says the check is owed",
        "the `think-it-through` skill",
        "the `write-a-plan` skill",
        "the `build-test-first` skill",
    ):
        assert phrase in workflow, phrase


# -------------------------------------------------------------------------
# the journal rollup's skill: read, not run, so its text is what a test can hold
ROLLUP = SKILLS / "journal-rollup" / "SKILL.md"
ROLLUP_DESCRIPTION = (
    "Draft a report of a week of the journal, or of a range of days, with a summary, what is new, the work by outcome"
    " and the common goal, written from facts a tool gathers and left as a draft for a person to edit. Use when asked"
    " for a status update, a weekly report, a rollup of the journal, or what the work came to over a period."
)
ROLLUP_HEADINGS = ("Summary", "What is new", "The work, by outcome", "The common goal", "What this draft could not say")
ROLLUP_WORDS_MAX = 1000


def _rollup_skill_faults(text: str) -> list[str]:
    """What the rollup's skill must be and is not, of ``text``."""
    flat = " ".join(text.replace("**", "").split())
    faults = [f"no heading named {name}" for name in ROLLUP_HEADINGS if f"`## {name}`" not in text]
    if len(text.split()) >= ROLLUP_WORDS_MAX:
        faults.append(f"{len(text.split())} words")
    if BANNED.search(text):
        faults.append("names a harness")
    if _frontmatter(text).get("description") != ROLLUP_DESCRIPTION:
        faults.append("another description")
    if "Never write over a draft" not in flat or "Where it has one, write `report-2.md`" not in flat:
        faults.append("no rule against writing over a draft")
    if "A statement that is not in the facts is not in the draft" not in flat:
        faults.append("no rule that the facts are the only source")
    return faults


@pins(".agents/skills/journal-rollup/SKILL.md")
def test_the_rollup_skill_is_short_neutral_and_keeps_its_headings_description_and_rules() -> None:
    assert _rollup_skill_faults(ROLLUP.read_text(encoding="utf-8")) == []


def test_the_rollup_skill_s_guard_can_fail() -> None:
    good = f"---\nname: journal-rollup\ndescription: {ROLLUP_DESCRIPTION}\n---\n" + "".join(
        f"`## {name}`\n" for name in ROLLUP_HEADINGS
    )
    good += "## 6. Never write over a draft\nWhere it has one, write `report-2.md`.\n"
    good += "**A statement that is not in the facts is not in the draft**\n"
    assert _rollup_skill_faults(good) == []
    assert _rollup_skill_faults(good.replace("`## Summary`", "")) == ["no heading named Summary"]
    assert _rollup_skill_faults(good + "word " * ROLLUP_WORDS_MAX) != []
    assert _rollup_skill_faults(good + "Ask Cursor.\n") == ["names a harness"]
    assert _rollup_skill_faults(good.replace("a weekly report", "a report")) == ["another description"]
    assert _rollup_skill_faults(good.replace("report-2.md", "report.md")) == ["no rule against writing over a draft"]
    assert _rollup_skill_faults(good.replace("is not in the draft", "may be in the draft")) == [
        "no rule that the facts are the only source"
    ]
