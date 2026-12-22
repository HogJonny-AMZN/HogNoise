"""
Framework: tests for tools/framework_config.py (the schemas and loader for framework.toml, project.json, answers.json).
Package: tests/test_framework_config
"""

from __future__ import annotations

import copy
import dataclasses
import errno
import json
import os
import stat
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import framework_config as fc  # noqa: E402
import pins  # noqa: E402


# --------------------------------------------------------------------------- fixtures
def _framework_data() -> dict:
    return {
        "framework": {"template_version": "0.1.0"},
        "modules": {
            "core": "on",
            "journal": "on",
            "ux": "planned",
            "python-uv": "on",
            "tasking": "on",
            "hygiene": "on",
            "graph": "on",
            "harness-adapters": "on",
            "specimens": "planned",
            "lanes": "off",
            "branch-ownership": "off",
            "devblog": "off",
        },
        "harnesses": {"enabled": ["claude"]},
        "checks": {"handoff_max_lines": 150},
        "overrides": [],
    }


def _project_data() -> dict:
    return {
        "name": "Example Project",
        "slug": "example-project",
        "owner": {"name": "Ada Example", "email": "ada@example.org"},
        "default_branch": "main",
        "signoff": True,
        "hygiene": ["acme-internal"],
    }


def _toml_text(data: dict) -> str:
    """The emitter's own output for ``data``, built by loading through the model and dumping it back."""
    return fc.dump_framework(fc.parse_framework(data))


@pytest.fixture
def framework_data() -> dict:
    return _framework_data()


@pytest.fixture
def project_data() -> dict:
    return _project_data()


def _refused(parse, data: dict, field: str) -> fc.ConfigError:
    with pytest.raises(fc.ConfigError) as caught:
        parse(data)
    assert caught.value.field == field, str(caught.value)
    assert field in str(caught.value)
    return caught.value


# --------------------------------------------------------------------------- the valid files
def test_a_valid_framework_file_round_trips(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    assert config.template_version == "0.1.0"
    assert config.modules["core"] == "on" and config.modules["ux"] == "planned" and config.modules["devblog"] == "off"
    assert config.harnesses == ("claude",)
    assert config.handoff_max_lines == 150
    text = fc.dump_framework(config)
    assert fc.parse_framework_text(text) == config
    assert fc.dump_framework(fc.parse_framework_text(text)) == text  # the emitter is deterministic


def test_a_valid_project_file_round_trips(project_data: dict) -> None:
    config = fc.parse_project(project_data)
    assert config.slug == "example-project" and config.owner.email == "ada@example.org" and config.signoff is True
    assert config.hygiene == ("acme-internal",)
    assert fc.parse_project_text(fc.dump_project(config)) == config


def test_the_answers_file_uses_the_project_schema(tmp_path: Path, project_data: dict) -> None:
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps(project_data), encoding="utf-8")
    assert fc.load_answers(answers) == fc.parse_project(project_data)
    # and a refusal names the file as well as the field
    project_data["slug"] = "Not A Slug"
    answers.write_text(json.dumps(project_data), encoding="utf-8")
    with pytest.raises(fc.ConfigError) as caught:
        fc.load_answers(answers)
    assert "answers.json" in str(caught.value) and caught.value.field == "slug"


def test_files_load_from_disk(tmp_path: Path, framework_data: dict, project_data: dict) -> None:
    (tmp_path / "framework.toml").write_text(_toml_text(framework_data), encoding="utf-8")
    (tmp_path / "project.json").write_text(json.dumps(project_data), encoding="utf-8")
    assert fc.load_framework(tmp_path / "framework.toml") == fc.parse_framework(framework_data)
    assert fc.load_project(tmp_path / "project.json") == fc.parse_project(project_data)


def test_a_missing_or_unreadable_file_is_a_config_error(tmp_path: Path) -> None:
    for loader, name in ((fc.load_framework, "framework.toml"), (fc.load_project, "project.json")):
        with pytest.raises(fc.ConfigError) as caught:
            loader(tmp_path / name)
        assert name in str(caught.value)
    bad = tmp_path / "project.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(fc.ConfigError):
        fc.load_project(bad)
    toml = tmp_path / "framework.toml"
    toml.write_text("not = [valid", encoding="utf-8")
    with pytest.raises(fc.ConfigError):
        fc.load_framework(toml)
    toml.write_bytes(bytes([0xFF, 0xFE]) + b"x")
    with pytest.raises(fc.ConfigError):
        fc.load_framework(toml)


# --------------------------------------------------------------------------- framework.toml refusals
def test_a_missing_top_level_table_is_refused(framework_data: dict) -> None:
    for table in ("framework", "modules", "harnesses", "checks"):
        data = copy.deepcopy(framework_data)
        del data[table]
        _refused(fc.parse_framework, data, table)


def test_the_version_must_be_semver(framework_data: dict) -> None:
    for bad in ("1", "v1.0.0", "1.0", "1.0.0.0", "", 1.0, None):
        data = copy.deepcopy(framework_data)
        data["framework"]["template_version"] = bad
        _refused(fc.parse_framework, data, "framework.template_version")


def test_an_unknown_module_or_state_is_refused(framework_data: dict) -> None:
    framework_data["modules"]["sparkles"] = "on"
    _refused(fc.parse_framework, framework_data, "modules.sparkles")
    framework_data = _framework_data()
    framework_data["modules"]["ux"] = "maybe"
    _refused(fc.parse_framework, framework_data, "modules.ux")
    framework_data = _framework_data()
    framework_data["modules"]["ux"] = True
    _refused(fc.parse_framework, framework_data, "modules.ux")


def test_a_missing_module_is_refused(framework_data: dict) -> None:
    del framework_data["modules"]["graph"]
    _refused(fc.parse_framework, framework_data, "modules.graph")


def test_a_module_newer_than_0_4_0_reads_off_when_absent(framework_data: dict) -> None:
    """An older repository's framework.toml does not name a module added after 0.4.0, and must stay valid."""
    assert "process-map" not in framework_data["modules"]
    assert fc.parse_framework(framework_data).modules["process-map"] == "off"
    for state in fc.MODULE_STATES:
        data = copy.deepcopy(framework_data)
        data["modules"]["process-map"] = state
        assert fc.parse_framework(data).modules["process-map"] == state


def test_a_newer_module_present_with_a_bad_state_is_still_refused(framework_data: dict) -> None:
    for bad in ("maybe", True, ""):
        data = copy.deepcopy(framework_data)
        data["modules"]["process-map"] = bad
        _refused(fc.parse_framework, data, "modules.process-map")


def test_only_the_modules_newer_than_0_4_0_and_the_template_s_own_are_optional() -> None:
    assert fc.OPTIONAL_MODULES == ("process-map", "payload-suite")
    assert set(fc.OPTIONAL_MODULES) <= set(fc.MODULES)
    for name in fc.MODULES:
        if name not in fc.OPTIONAL_MODULES:
            data = _framework_data()
            data["modules"].setdefault(name, "off")
            del data["modules"][name]
            _refused(fc.parse_framework, data, f"modules.{name}")


def test_the_retired_modules_are_no_longer_modules() -> None:
    # Issue 484: lanes and branch-ownership never had files; a repository may still name them.
    assert fc.RETIRED_MODULES == ("lanes", "branch-ownership")
    assert not set(fc.RETIRED_MODULES) & set(fc.MODULES)


@pytest.mark.parametrize("state", ["off", "planned", "on"])
def test_a_retired_module_still_named_is_read_and_left_out(framework_data: dict, state: str) -> None:
    data = copy.deepcopy(framework_data)
    data["modules"] |= {name: state for name in fc.RETIRED_MODULES}
    config = fc.parse_framework(data)
    assert not set(fc.RETIRED_MODULES) & set(config.modules)
    written = fc.dump_framework(config)
    assert "lanes" not in written and "branch-ownership" not in written


def test_a_retired_module_with_a_bad_state_is_still_refused(framework_data: dict) -> None:
    for name in fc.RETIRED_MODULES:
        data = copy.deepcopy(framework_data)
        data["modules"][name] = "maybe"
        _refused(fc.parse_framework, data, f"modules.{name}")


def test_an_unknown_module_key_is_not_told_the_retired_names_are_allowed(framework_data: dict) -> None:
    data = copy.deepcopy(framework_data)
    data["modules"]["lane"] = "off"  # a near miss
    with pytest.raises(fc.ConfigError) as refused:
        fc.parse_framework(data)
    assert "modules.lane" in str(refused.value)
    assert not any(name in str(refused.value) for name in fc.RETIRED_MODULES)


def test_a_module_in_use_is_named_before_a_retired_line(framework_data: dict) -> None:
    data = copy.deepcopy(framework_data)
    data["modules"] |= {"devblog": "maybe", "lanes": "maybe"}
    _refused(fc.parse_framework, data, "modules.devblog")


def test_a_repository_s_framework_toml_from_before_the_retirement_parses() -> None:
    text = (
        '[framework]\ntemplate_version = "0.15.4"\n\n[modules]\n'
        + "".join(f'{name} = "{"on" if name == "core" else "off"}"\n' for name in (*fc.MODULES, *fc.RETIRED_MODULES))
        + "\n[harnesses]\nenabled = []\n\n[checks]\nhandoff_max_lines = 150\n"
    )
    assert fc.parse_framework_text(text).modules["core"] == "on"


def test_the_core_cannot_be_off_or_planned(framework_data: dict) -> None:
    for state in ("off", "planned"):
        data = copy.deepcopy(framework_data)
        data["modules"]["core"] = state
        _refused(fc.parse_framework, data, "modules.core")


def test_harnesses_must_be_known_distinct_and_backed_by_the_adapter_module(framework_data: dict) -> None:
    framework_data["harnesses"]["enabled"] = ["claude", "claude"]
    _refused(fc.parse_framework, framework_data, "harnesses.enabled")
    framework_data = _framework_data()
    framework_data["harnesses"]["enabled"] = ["claude", "skynet"]
    _refused(fc.parse_framework, framework_data, "harnesses.enabled")
    framework_data = _framework_data()
    framework_data["harnesses"]["enabled"] = "claude"
    _refused(fc.parse_framework, framework_data, "harnesses.enabled")
    framework_data = _framework_data()
    framework_data["modules"]["harness-adapters"] = "off"
    _refused(fc.parse_framework, framework_data, "harnesses.enabled")  # enabled harnesses need the module on
    framework_data["harnesses"]["enabled"] = []
    fc.parse_framework(framework_data)  # nothing enabled and the module off is consistent


def test_the_handoff_limit_is_a_bounded_integer(framework_data: dict) -> None:
    for bad in (0, 19, 1001, -5, 150.5, "150", True, None):
        data = copy.deepcopy(framework_data)
        data["checks"]["handoff_max_lines"] = bad
        _refused(fc.parse_framework, data, "checks.handoff_max_lines")


def test_changing_the_handoff_limit_needs_an_override_with_a_reason(framework_data: dict) -> None:
    framework_data["checks"]["handoff_max_lines"] = 200
    _refused(fc.parse_framework, framework_data, "checks.handoff_max_lines")
    framework_data["overrides"] = [{"target": "handoff_max_lines", "reason": "a long-running programme"}]
    assert fc.parse_framework(framework_data).handoff_max_lines == 200


def _repo_with_overrides(tmp_path: Path, framework_data: dict, *targets: str) -> Path:
    framework_data["overrides"] = [{"target": target, "reason": "the project's own text"} for target in targets]
    (tmp_path / "framework.toml").write_text(_toml_text(framework_data), encoding="utf-8")
    return tmp_path


def test_overridden_names_the_overrides_among_the_paths_asked_about_in_the_order_asked(
    tmp_path: Path, framework_data: dict
) -> None:
    root = _repo_with_overrides(tmp_path, framework_data, "Docs/a.md", "Docs/b.md")
    assert fc.overridden(root, "Docs/b.md", "Docs/c.md", "Docs/a.md") == ["Docs/b.md", "Docs/a.md"]
    assert fc.overridden(root, "Docs/c.md") == []
    assert fc.overridden(root) == []


def test_overridden_excuses_nothing_when_the_configuration_cannot_be_read(tmp_path: Path) -> None:
    assert fc.overridden(tmp_path, "Docs/a.md") == []  # no framework.toml
    (tmp_path / "framework.toml").write_text("not = = toml", encoding="utf-8")
    assert fc.overridden(tmp_path, "Docs/a.md") == []


def test_pins_skips_with_the_reason_shown_only_for_a_document_the_repository_overrides(
    tmp_path: Path, framework_data: dict
) -> None:
    root = _repo_with_overrides(tmp_path, framework_data, "Docs/standards/workflow.md")
    skipped = pins.pins("Docs/standards/workflow.md", "Docs/standards/python.md", root=root).mark
    assert skipped.args == (True,)
    assert "Docs/standards/workflow.md overridden in framework.toml" in skipped.kwargs["reason"]
    assert "python.md" not in skipped.kwargs["reason"]
    assert pins.pins("Docs/standards/python.md", root=root).mark.args == (False,)
    assert pins.pins("Docs/standards/workflow.md", root=tmp_path / "elsewhere").mark.args == (False,)


def test_overrides_are_validated(framework_data: dict) -> None:
    cases = [
        ([{"target": "tools/check_docs.py"}], "overrides[0].reason"),
        ([{"target": "tools/check_docs.py", "reason": "  "}], "overrides[0].reason"),
        ([{"reason": "no target"}], "overrides[0].target"),
        ([{"target": "../outside.py", "reason": "x"}], "overrides[0].target"),
        ([{"target": "/etc/passwd", "reason": "x"}], "overrides[0].target"),
        ([{"target": "C:/Windows/x", "reason": "x"}], "overrides[0].target"),
        ([{"target": "a\\b.py", "reason": "x"}], "overrides[0].target"),
        (["tools/check_docs.py"], "overrides[0]"),
        ({"target": "x"}, "overrides"),
        (
            [{"target": "a.py", "reason": "x"}, {"target": "a.py", "reason": "y"}],
            "overrides[1].target",
        ),
    ]
    for value, field in cases:
        data = copy.deepcopy(framework_data)
        data["overrides"] = value
        _refused(fc.parse_framework, data, field)
    framework_data["overrides"] = [{"target": "tools/check_docs.py", "reason": "pinned to a fork"}]
    assert fc.parse_framework(framework_data).overrides[0].target == "tools/check_docs.py"


def test_unknown_keys_are_refused_so_a_typo_is_not_silently_ignored(framework_data: dict) -> None:
    framework_data["checks"]["handoff_max_line"] = 100
    _refused(fc.parse_framework, framework_data, "checks.handoff_max_line")
    framework_data = _framework_data()
    framework_data["surprise"] = {}
    _refused(fc.parse_framework, framework_data, "surprise")


def test_a_non_table_where_a_table_belongs_is_refused(framework_data: dict) -> None:
    for table in ("framework", "modules", "harnesses", "checks"):
        data = copy.deepcopy(framework_data)
        data[table] = "text"
        _refused(fc.parse_framework, data, table)


# --------------------------------------------------------------------------- project.json refusals
def test_every_project_field_is_required(project_data: dict) -> None:
    for field in ("name", "slug", "owner", "default_branch", "signoff", "hygiene"):
        data = copy.deepcopy(project_data)
        del data[field]
        _refused(fc.parse_project, data, field)
    for field in ("name", "email"):
        data = copy.deepcopy(project_data)
        del data["owner"][field]
        _refused(fc.parse_project, data, f"owner.{field}")


def test_name_and_owner_text_fields(project_data: dict) -> None:
    for bad in ("", "   ", 3, None, "x" * 81):
        data = copy.deepcopy(project_data)
        data["name"] = bad
        _refused(fc.parse_project, data, "name")
    for bad in ("", " ", 7):
        data = copy.deepcopy(project_data)
        data["owner"]["name"] = bad
        _refused(fc.parse_project, data, "owner.name")


def test_slug_is_lower_case_kebab(project_data: dict) -> None:
    for bad in ("Example", "has space", "-lead", "trail-", "double--dash", "9start", "under_score", "", 5):
        data = copy.deepcopy(project_data)
        data["slug"] = bad
        _refused(fc.parse_project, data, "slug")
    for good in ("a", "acme", "a1-b2-c3"):  # not "abc": it is a standard-library module
        data = copy.deepcopy(project_data)
        data["slug"] = good
        assert fc.parse_project(data).slug == good


def test_email_needs_one_at_and_a_dotted_domain(project_data: dict) -> None:
    for bad in ("", "no-at-sign", "a@b", "a@@b.c", "a b@c.d", "@c.d", "a@.d", 4):
        data = copy.deepcopy(project_data)
        data["owner"]["email"] = bad
        _refused(fc.parse_project, data, "owner.email")


def test_owner_login_is_optional_and_absent_by_default(project_data: dict) -> None:
    config = fc.parse_project(project_data)
    assert config.owner.login is None
    assert '"login"' not in fc.dump_project(config)  # a project.json without one dumps as it did before the field


def test_owner_login_round_trips_when_given(project_data: dict) -> None:
    for good in ("a", "ada", "Ada-Lovelace", "a1-b2", "x" * 39):
        data = copy.deepcopy(project_data)
        data["owner"]["login"] = good
        config = fc.parse_project(data)
        assert config.owner.login == good
        assert fc.parse_project_text(fc.dump_project(config)) == config


def test_owner_login_is_a_github_login(project_data: dict) -> None:
    for bad in ("", " ", "-ada", "ada-", "a--b", "a_b", "a b", "x" * 40, 7, None):
        data = copy.deepcopy(project_data)
        data["owner"]["login"] = bad
        _refused(fc.parse_project, data, "owner.login")
    data = copy.deepcopy(project_data)
    data["owner"]["login"] = ""
    with pytest.raises(fc.ConfigError, match="must not be empty: omit the key for no roster"):
        fc.parse_project(data)


def test_dump_person_is_the_roster_table_dump_framework_writes(framework_data: dict) -> None:
    person = fc.Person("ada", 'Ada "A" Example', "owner", ("ada@example.org",))
    text = fc.dump_person(person)
    assert (
        text
        == '[[people]]\nlogin = "ada"\nname = "Ada \\"A\\" Example"\nrole = "owner"\nemails = ["ada@example.org"]\n'
    )
    assert fc.dump_person(fc.Person("bob", "Bob", "contributor", ())) == (
        '[[people]]\nlogin = "bob"\nname = "Bob"\nrole = "contributor"\n'
    )
    config = fc.parse_framework(framework_data)
    with_people = fc.dump_framework(dataclasses.replace(config, people=(person,)))
    assert with_people.endswith("\n" + text)


@pytest.mark.parametrize("separator", ["\u2028", "\u2029"])
def test_a_name_with_a_unicode_line_separator_round_trips_through_dump_framework(
    framework_data: dict, separator: str
) -> None:
    """Not a control character, so a name may hold one; a dump must not split the row on it (Copilot, #123)."""
    person = fc.Person("ada", f"Ada{separator}Example", "owner", ("ada@example.org",))
    config = dataclasses.replace(fc.parse_framework(framework_data), people=(person,))
    text = fc.dump_framework(config)
    assert fc.parse_framework_text(text).people == (person,)
    assert text.endswith("\n" + fc.dump_person(person))


def test_default_branch_is_a_plain_ref_name(project_data: dict) -> None:
    for bad in (
        "",
        "has space",
        "-x",
        "a..b",
        "a~b",
        "a^b",
        "a:b",
        "a?b",
        "a*b",
        "a[b",
        "a\\b",
        "x.lock",
        "/x",
        "x/",
        "@",
        1,
    ):
        data = copy.deepcopy(project_data)
        data["default_branch"] = bad
        _refused(fc.parse_project, data, "default_branch")
    for good in ("main", "master", "release/1.x", "trunk"):
        data = copy.deepcopy(project_data)
        data["default_branch"] = good
        assert fc.parse_project(data).default_branch == good


def test_signoff_is_a_real_boolean(project_data: dict) -> None:
    for bad in ("true", 1, 0, None, "yes"):
        data = copy.deepcopy(project_data)
        data["signoff"] = bad
        _refused(fc.parse_project, data, "signoff")
    project_data["signoff"] = False
    assert fc.parse_project(project_data).signoff is False


def test_hygiene_identifiers(project_data: dict) -> None:
    project_data["hygiene"] = []
    assert fc.parse_project(project_data).hygiene == ()  # empty by default is valid
    for bad, field in (
        ("acme", "hygiene"),
        ([""], "hygiene[0]"),
        (["ok", " "], "hygiene[1]"),
        ([3], "hygiene[0]"),
        (["dup", "DUP"], "hygiene[1]"),
    ):
        data = copy.deepcopy(project_data)
        data["hygiene"] = bad
        _refused(fc.parse_project, data, field)


def test_unknown_project_keys_are_refused(project_data: dict) -> None:
    project_data["licence"] = "mit"
    _refused(fc.parse_project, project_data, "licence")
    project_data = _project_data()
    project_data["owner"]["phone"] = "1"
    _refused(fc.parse_project, project_data, "owner.phone")


def test_a_non_object_project_is_refused() -> None:
    for bad in ([], "x", 3, None):
        with pytest.raises(fc.ConfigError) as caught:
            fc.parse_project(bad)
        assert caught.value.field == "<root>"


def test_the_error_message_names_the_field_and_says_what_is_wrong(project_data: dict) -> None:
    project_data["slug"] = "Bad Slug"
    err = _refused(fc.parse_project, project_data, "slug")
    assert "slug" in str(err) and "lower-case" in str(err)


# --------------------------------------------------------------------------- review hardening
_AWKWARD = 'quo"te back\\slash tab\t newline\n bell\x07 del\x7f é中😀 end'


def test_the_emitter_round_trips_awkward_text_in_overrides(framework_data: dict) -> None:
    """Emoji, quotes and backslashes must survive dump then parse (the emitter once wrote invalid TOML for emoji)."""
    reason = 'quo"te back\\slash é中😀 end'
    framework_data["overrides"] = [{"target": "tools/check_docs.py", "reason": reason}]
    config = fc.parse_framework(framework_data)
    assert fc.parse_framework_text(fc.dump_framework(config)) == config


def test_the_toml_string_escaper_handles_every_control_character() -> None:
    import tomllib

    for code in range(0x80):
        text = f"a{chr(code)}b"
        assert tomllib.loads("v = " + fc.toml_string(text))["v"] == text, hex(code)
    assert tomllib.loads("v = " + fc.toml_string(_AWKWARD))["v"] == _AWKWARD


def test_control_characters_are_refused_in_single_line_text(framework_data: dict, project_data: dict) -> None:
    for bad in ("a\nb", "a\tb", "a\x00b", "a\x07b", "a\x7fb"):
        data = copy.deepcopy(framework_data)
        data["overrides"] = [{"target": "tools/x.py", "reason": bad}]
        _refused(fc.parse_framework, data, "overrides[0].reason")
        data = copy.deepcopy(framework_data)
        data["overrides"] = [{"target": bad, "reason": "r"}]
        _refused(fc.parse_framework, data, "overrides[0].target")
        data = copy.deepcopy(project_data)
        data["name"] = bad
        _refused(fc.parse_project, data, "name")
        data = copy.deepcopy(project_data)
        data["owner"]["name"] = bad
        _refused(fc.parse_project, data, "owner.name")
        data = copy.deepcopy(project_data)
        data["hygiene"] = [bad]
        _refused(fc.parse_project, data, "hygiene[0]")


def test_a_lone_surrogate_is_refused_not_carried_to_a_write(project_data: dict) -> None:
    project_data["name"] = "bad \ud800 name"
    _refused(fc.parse_project, project_data, "name")


def test_the_trailer_breaking_characters_are_refused_in_names_and_emails(project_data: dict) -> None:
    for bad in ("A <b>", "A > B", "<x>"):
        data = copy.deepcopy(project_data)
        data["owner"]["name"] = bad
        _refused(fc.parse_project, data, "owner.name")
        data = copy.deepcopy(project_data)
        data["name"] = bad
        _refused(fc.parse_project, data, "name")
    for bad in ("a<b@c.d", "a>b@c.d", "a,b@c.d", "a;b@c.d", 'a"b@c.d', "a'b@c.d", "a@c.d>", "a@c_d.e", "a@c.d\n"):
        data = copy.deepcopy(project_data)
        data["owner"]["email"] = bad
        _refused(fc.parse_project, data, "owner.email")
    project_data["owner"]["email"] = "ada.l+tag@sub-domain.example.org"
    assert fc.parse_project(project_data).owner.email == "ada.l+tag@sub-domain.example.org"


def test_the_default_branch_is_safe_to_write_into_a_workflow_and_a_hook(project_data: dict) -> None:
    for bad in (
        'main"; curl x|sh #',
        "a,b]",
        "$(x)",
        "a`b`",
        "a'b",
        "a;b",
        "a|b",
        "a&b",
        "a<b",
        "a>b",
        "a#b",
        "a{b",
        "a}b",
        "HEAD",
        "a/.b",
        "a.lock/x",
        "a/./b",
        "a//b",
        "a@{b",
        "a.",
        ".a",
        "a\nb",
        "ünï",
    ):
        data = copy.deepcopy(project_data)
        data["default_branch"] = bad
        _refused(fc.parse_project, data, "default_branch")
    for good in ("main", "release/1.x", "feature/a_b-c.d", "v1.2"):
        data = copy.deepcopy(project_data)
        data["default_branch"] = good
        assert fc.parse_project(data).default_branch == good


def test_the_version_digits_are_ascii(framework_data: dict) -> None:
    framework_data["framework"]["template_version"] = "١.٢.٣"
    _refused(fc.parse_framework, framework_data, "framework.template_version")


def test_hostile_nesting_and_paths_are_config_errors(tmp_path: Path) -> None:
    with pytest.raises(fc.ConfigError):
        fc.parse_project_text("[" * 200000)
    with pytest.raises(fc.ConfigError):
        fc.parse_framework_text("a=" + "[" * 200000)
    with pytest.raises(fc.ConfigError):
        fc.load_project(Path("a\0b"))
    with pytest.raises(fc.ConfigError):
        fc.load_project(tmp_path)  # a directory


def test_duplicate_json_keys_and_json_constants_are_refused(project_data: dict) -> None:
    text = fc.dump_project(fc.parse_project(project_data))
    duplicated = text.replace('"slug": "example-project",', '"slug": "example-project", "slug": "other",')
    assert duplicated != text
    with pytest.raises(fc.ConfigError) as caught:
        fc.parse_project_text(duplicated)
    assert "slug" in str(caught.value)
    for constant in (
        "NaN",
        "Infinity",
        "-Infinity",
    ):  # non-standard JSON constants land in a typed field and fail there
        with pytest.raises(fc.ConfigError):
            fc.parse_project_text(text.replace("true", constant))


def test_a_nested_duplicate_key_is_reported_with_its_full_path(project_data: dict) -> None:
    text = fc.dump_project(fc.parse_project(project_data))
    nested = text.replace('"name": "Ada Example",', '"name": "Ada Example", "name": "Other",')
    assert nested != text
    with pytest.raises(fc.ConfigError) as caught:
        fc.parse_project_text(nested)
    assert caught.value.field == "owner.name"
    in_list = text.replace('"hygiene": [', '"hygiene": [{"a": 1, "a": 2}, ')
    with pytest.raises(fc.ConfigError) as caught:
        fc.parse_project_text(in_list)
    assert caught.value.field == "hygiene[0].a"


def test_email_structure_not_just_its_alphabet(project_data: dict) -> None:
    for bad in (
        ".@-host.example",
        "a..b@host-.example",
        ".a@b.c",
        "a.@b.c",
        "a@-b.c",
        "a@b-.c",
        "a@b..c",
        "a@.b.c",
        "a@b.c.",
        "a@b.-c.d",
    ):
        data = copy.deepcopy(project_data)
        data["owner"]["email"] = bad
        _refused(fc.parse_project, data, "owner.email")
    for good in ("ada@example.org", "a.b.c@d.e", "a+b@x-y.z-w.org", "a_b%c@1.2", "x@a.b.c.d"):
        data = copy.deepcopy(project_data)
        data["owner"]["email"] = good
        assert fc.parse_project(data).owner.email == good


def test_a_large_hygiene_list_validates_in_linear_time(project_data: dict) -> None:
    import time

    project_data["hygiene"] = [f"identifier-{n}" for n in range(20000)]
    started = time.perf_counter()
    assert len(fc.parse_project(project_data).hygiene) == 20000
    assert time.perf_counter() - started < 20.0  # a quadratic version took minutes at this size
    project_data["hygiene"].append("IDENTIFIER-7")
    _refused(fc.parse_project, project_data, "hygiene[20000]")


def test_config_errors_copy_and_pickle(project_data: dict) -> None:
    import pickle

    project_data["slug"] = "Bad"
    err = _refused(fc.parse_project, project_data, "slug").with_source("answers.json")
    for clone in (copy.copy(err), copy.deepcopy(err), pickle.loads(pickle.dumps(err))):
        assert isinstance(clone, fc.ConfigError)
        assert (clone.field, clone.message, clone.source) == (err.field, err.message, err.source)
        assert str(clone) == str(err)
    assert not isinstance(err, ValueError)  # a caller's `except ValueError` must not swallow it


def test_the_loader_chains_the_real_cause_not_itself(tmp_path: Path) -> None:
    with pytest.raises(fc.ConfigError) as caught:
        fc.load_project(tmp_path / "missing.json")
    assert caught.value.__cause__ is not caught.value
    assert isinstance(caught.value.__cause__, OSError)


def test_the_handoff_limit_boundaries_and_the_lower_direction(framework_data: dict) -> None:
    for edge in (20, 1000):
        data = copy.deepcopy(framework_data)
        data["checks"]["handoff_max_lines"] = edge
        data["overrides"] = [{"target": "handoff_max_lines", "reason": "an edge"}]
        assert fc.parse_framework(data).handoff_max_lines == edge
    framework_data["checks"]["handoff_max_lines"] = 100  # lowering needs the reason too
    _refused(fc.parse_framework, framework_data, "checks.handoff_max_lines")
    framework_data["checks"]["handoff_max_lines"] = 150
    framework_data["overrides"] = [{"target": "handoff_max_lines", "reason": "kept for later"}]
    assert fc.parse_framework(framework_data).handoff_max_lines == 150  # an override at the default is harmless


def test_overrides_are_normalised_so_one_file_cannot_be_overridden_twice(framework_data: dict) -> None:
    for bad in ("./a.py", "a//b.py", "a/./b.py", "."):
        data = copy.deepcopy(framework_data)
        data["overrides"] = [{"target": bad, "reason": "r"}]
        _refused(fc.parse_framework, data, "overrides[0].target")


def test_every_known_harness_is_accepted(framework_data: dict) -> None:
    framework_data["harnesses"]["enabled"] = ["claude", "gemini", "copilot", "codex", "cursor"]
    assert fc.parse_framework(framework_data).harnesses == ("claude", "gemini", "copilot", "codex", "cursor")
    for bad in ([["claude"]], [{"a": 1}], [3]):
        data = copy.deepcopy(framework_data)
        data["harnesses"]["enabled"] = bad
        _refused(fc.parse_framework, data, "harnesses.enabled")


def test_hand_written_toml_with_comments_and_no_overrides_parses() -> None:
    text = (
        "# written by a person\n"
        '[framework]\ntemplate_version = "1.2.3"  # trailing comment\n\n'
        "[modules]\n"
        + "".join(f'{name} = "{"on" if name == "core" else "off"}"\n' for name in fc.MODULES)
        + "\n[harnesses]\nenabled = []\n\n[checks]\nhandoff_max_lines = 150\n"
    )
    config = fc.parse_framework_text(text)
    assert config.overrides == () and config.harnesses == () and config.template_version == "1.2.3"


def test_the_dumpers_refuse_an_invalid_config_instead_of_writing_it(framework_data: dict, project_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    broken = fc.FrameworkConfig(config.template_version, {"core": "on"}, (), 150, ())
    with pytest.raises(fc.ConfigError):
        fc.dump_framework(broken)
    project = fc.parse_project(project_data)
    with pytest.raises(fc.ConfigError):
        fc.dump_project(fc.ProjectConfig("", project.slug, project.owner, project.default_branch, True, ()))


def test_the_modules_view_is_read_only(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    with pytest.raises(TypeError):
        config.modules["core"] = "off"  # type: ignore[index]


def test_main_reports_a_bad_file_with_an_exit_code(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = tmp_path / "project.json"
    good.write_text(json.dumps(_project_data()), encoding="utf-8")
    assert fc.main([str(good)]) == 0
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    assert fc.main([str(bad)]) == 1
    assert "bad.json" in capsys.readouterr().err


# --------------------------------------------------------------------------- the [docs] table
def test_an_absent_docs_table_is_the_frameworks_own_layout(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    assert config.docs == fc.DocsConfig()
    assert config.docs.handoff == "Docs/handoffs/CURRENT.md" and config.docs.exclude_parts[0] == ".claude"
    assert "[docs]" not in fc.dump_framework(config)  # defaults are not written out


def test_a_docs_table_round_trips_and_only_its_differences_are_written(framework_data: dict) -> None:
    framework_data["docs"] = {
        "exclude_parts": [".git", "vendor"],
        "handoff": "Docs/handoffs/NOW.md",
        "board_sections": ["## Gates", "## Icebox"],
        "status_exempt": ["Docs/design/old.md"],
    }
    config = fc.parse_framework(framework_data)
    assert config.docs.exclude_parts == (".git", "vendor") and config.docs.handoff == "Docs/handoffs/NOW.md"
    assert config.docs.board_sections == ("## Gates", "## Icebox")
    assert config.docs.board == "Docs/plan/BOARD.md"  # untouched keys keep their default
    text = fc.dump_framework(config)
    assert text.count("[docs]") == 1 and "glossary" not in text and "board =" not in text
    assert fc.parse_framework_text(text) == config
    assert fc.dump_framework(fc.parse_framework_text(text)) == text


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("handoff", "/etc/handoff.md"),
        ("handoff", "Docs/../x.md"),
        ("handoff", "C:/x.md"),
        ("handoff", "Docs\\x.md"),
        ("handoff", "Docs//x.md"),
        ("handoff", ""),
        ("handoff", 3),
        ("board", "Docs/plan/"),
        ("governed_dirs", ["Docs", "Docs"]),
        ("governed_dirs", "Docs"),
        ("governed_dirs", ["../up"]),
        ("exclude_parts", ["a/b"]),
        ("exclude_parts", [".."]),
        ("exclude_parts", [3]),
        ("board_sections", ["Gates"]),
        ("board_sections", ["##"]),
        ("status_exempt", [None]),
        ("governed_dirs", []),
        ("board_sections", []),
    ],
)
def test_a_bad_docs_value_is_refused_naming_its_field(framework_data: dict, key: str, value: object) -> None:
    framework_data["docs"] = {key: value}
    with pytest.raises(fc.ConfigError) as caught:
        fc.parse_framework(framework_data)
    assert caught.value.field.startswith(f"docs.{key}"), str(caught.value)


def test_an_unknown_docs_key_is_refused_not_ignored(framework_data: dict) -> None:
    framework_data["docs"] = {"handof": "Docs/x.md"}
    error = _refused(fc.parse_framework, framework_data, "docs.handof")
    assert "unknown key" in str(error)


def test_a_docs_table_must_be_a_table(framework_data: dict) -> None:
    framework_data["docs"] = ["Docs"]
    _refused(fc.parse_framework, framework_data, "docs")


def test_the_dumper_refuses_a_docs_config_the_parser_would_refuse(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    broken = fc.FrameworkConfig(
        config.template_version, config.modules, config.harnesses, 150, (), fc.DocsConfig(handoff="/abs.md")
    )
    with pytest.raises(fc.ConfigError):
        fc.dump_framework(broken)


@pytest.mark.skipif(
    (ROOT / "project.json").exists(),
    reason="reads the framework file as the payload ships it; a made repository owns it",
)
def test_the_docs_default_matches_what_the_payloads_own_framework_file_says() -> None:
    # The shipped framework.toml carries no [docs] table: a made repository starts on the defaults.
    config = fc.load_framework(ROOT / "framework.toml")
    assert config.docs == fc.DocsConfig()


def test_the_part_two_docs_keys_round_trip(framework_data: dict) -> None:
    framework_data["docs"] = {
        "terms_dirs": ["Docs/design"],
        "terms_grandfathered": ["Docs/design/old.md"],
        "orphan_allow": ["Docs/README.md", "Docs/entry.md"],
        "retired_exempt_dirs": ["Docs/journal"],
        "instructions_allow": ["Docs/sub/AGENTS.md"],
    }
    config = fc.parse_framework(framework_data)
    assert config.docs.terms_dirs == ("Docs/design",) and config.docs.instructions_allow == ("Docs/sub/AGENTS.md",)
    text = fc.dump_framework(config)
    assert fc.parse_framework_text(text) == config and fc.dump_framework(fc.parse_framework_text(text)) == text


@pytest.mark.parametrize(
    "key", ["terms_dirs", "terms_grandfathered", "orphan_allow", "retired_exempt_dirs", "instructions_allow"]
)
def test_the_part_two_docs_keys_refuse_a_bad_path_and_a_duplicate(framework_data: dict, key: str) -> None:
    for bad in (["/abs.md"], ["a/../b.md"], ["a.md", "a.md"], "a.md"):
        framework_data["docs"] = {key: bad}
        with pytest.raises(fc.ConfigError) as caught:
            fc.parse_framework(framework_data)
        assert caught.value.field.startswith(f"docs.{key}")


def test_records_dirs_defaults_to_the_journal_the_plan_and_the_handoffs(framework_data: dict) -> None:
    # #295: the folders whose .md files are records, so a pull request that changes only those skips the tests step
    config = fc.parse_framework(framework_data)
    assert config.docs.records_dirs == ("Docs/journal", "Docs/plan", "Docs/handoffs")
    assert "records_dirs" not in fc.dump_framework(config)  # the default is not written out


def test_records_dirs_keeps_a_list_in_order_and_an_empty_one_and_round_trips(framework_data: dict) -> None:
    framework_data["docs"] = {"records_dirs": ["notes", "Docs/journal"]}
    config = fc.parse_framework(framework_data)
    assert config.docs.records_dirs == ("notes", "Docs/journal")
    text = fc.dump_framework(config)
    assert 'records_dirs = ["notes", "Docs/journal"]' in text and fc.parse_framework_text(text) == config
    framework_data["docs"] = {"records_dirs": []}  # allowed: it turns the skip off, and switches no check off
    config = fc.parse_framework(framework_data)
    assert config.docs.records_dirs == ()
    text = fc.dump_framework(config)
    assert "records_dirs = []" in text and fc.parse_framework_text(text) == config


@pytest.mark.parametrize(
    "value", ["Docs/journal", [3], [None], ["."], ["../x"], ["/abs"], ["a/"], ["Docs\\journal"], ["a", "a"], {"a": 1}]
)
def test_a_bad_records_dirs_is_refused_naming_its_field(framework_data: dict, value: object) -> None:
    framework_data["docs"] = {"records_dirs": value}
    with pytest.raises(fc.ConfigError) as caught:
        fc.parse_framework(framework_data)
    assert caught.value.field.startswith("docs.records_dirs"), str(caught.value)


# --------------------------------------------------------------------------- [[hygiene_allow]]
def test_an_absent_hygiene_allow_is_an_empty_list_and_is_not_written(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    assert config.hygiene_allow == () and "hygiene_allow" not in fc.dump_framework(config)


def test_hygiene_allow_round_trips_in_order_with_its_reasons(framework_data: dict) -> None:
    framework_data["hygiene_allow"] = [
        {"path": "vendor", "reason": "a vendored tree"},
        {"path": "docs/old.md", "reason": r'quotes " and \ survive'},
    ]
    config = fc.parse_framework(framework_data)
    assert config.hygiene_allow == (
        fc.HygieneAllow("vendor", "a vendored tree"),
        fc.HygieneAllow("docs/old.md", r'quotes " and \ survive'),
    )
    text = fc.dump_framework(config)
    assert text.count("[[hygiene_allow]]") == 2
    assert fc.parse_framework_text(text) == config and fc.dump_framework(fc.parse_framework_text(text)) == text


@pytest.mark.parametrize(
    ("entry", "field"),
    [
        ({"path": "vendor"}, "hygiene_allow[0].reason"),
        ({"reason": "why"}, "hygiene_allow[0].path"),
        ({"path": "vendor", "reason": ""}, "hygiene_allow[0].reason"),
        ({"path": "vendor", "reason": "  "}, "hygiene_allow[0].reason"),
        ({"path": "/abs", "reason": "x"}, "hygiene_allow[0].path"),
        ({"path": "a/../b", "reason": "x"}, "hygiene_allow[0].path"),
        ({"path": "vendor/", "reason": "x"}, "hygiene_allow[0].path"),
        ({"path": "vendor", "reason": "x", "extra": 1}, "hygiene_allow[0].extra"),
        ("vendor", "hygiene_allow[0]"),
    ],
)
def test_a_bad_hygiene_allow_entry_is_refused_naming_its_field(framework_data: dict, entry: object, field: str) -> None:
    framework_data["hygiene_allow"] = [entry]
    _refused(fc.parse_framework, framework_data, field)


def test_hygiene_allow_must_be_a_list_and_a_path_may_not_repeat(framework_data: dict) -> None:
    framework_data["hygiene_allow"] = {"path": "vendor", "reason": "x"}
    _refused(fc.parse_framework, framework_data, "hygiene_allow")
    framework_data["hygiene_allow"] = [{"path": "vendor", "reason": "x"}, {"path": "vendor", "reason": "y"}]
    _refused(fc.parse_framework, framework_data, "hygiene_allow[1].path")


# --------------------------------------------------------------------------- the [layers] table
def test_no_layers_table_means_no_layers_and_none_is_written(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    assert config.layers is None
    assert "[layers]" not in fc.dump_framework(config)


def test_a_layers_table_round_trips_with_only_what_it_says(framework_data: dict) -> None:
    framework_data["layers"] = {"order": ["core", "app", "ui"], "pure": ["core"], "unlayered": ["scripts_lib"]}
    config = fc.parse_framework(framework_data)
    assert config.layers == fc.LayersConfig(("core", "app", "ui"), ("core",), ("scripts_lib",))
    text = fc.dump_framework(config)
    assert text.count("[layers]") == 1 and 'order = ["core", "app", "ui"]' in text and 'pure = ["core"]' in text
    assert fc.parse_framework_text(text) == config
    assert fc.dump_framework(fc.parse_framework_text(text)) == text


def test_pure_and_unlayered_default_to_empty_and_are_not_written(framework_data: dict) -> None:
    framework_data["layers"] = {"order": ["core"]}
    config = fc.parse_framework(framework_data)
    assert config.layers == fc.LayersConfig(("core",), (), ())
    text = fc.dump_framework(config)
    assert "pure" not in text and "unlayered" not in text
    assert fc.parse_framework_text(text) == config


@pytest.mark.parametrize(
    ("layers", "field"),
    [
        ({}, "layers.order"),  # order is required
        ({"order": []}, "layers.order"),
        ({"order": "core"}, "layers.order"),
        ({"order": ["core", "core"]}, "layers.order"),
        ({"order": ["Core"]}, "layers.order[0]"),
        ({"order": ["9lives"]}, "layers.order[0]"),
        ({"order": ["with-hyphen"]}, "layers.order[0]"),
        ({"order": ["class"]}, "layers.order[0]"),
        ({"order": ["a.b"]}, "layers.order[0]"),
        ({"order": [3]}, "layers.order[0]"),
        ({"order": ["core"], "pure": ["app"]}, "layers.pure"),
        ({"order": ["core"], "pure": ["core", "core"]}, "layers.pure"),
        ({"order": ["core"], "unlayered": ["core"]}, "layers.unlayered"),
        ({"order": ["core"], "unlayered": "x"}, "layers.unlayered"),
        ({"order": ["core"], "mystery": []}, "layers.mystery"),
    ],
)
def test_each_bad_layers_table_is_refused_naming_the_field(framework_data: dict, layers: dict, field: str) -> None:
    framework_data["layers"] = layers
    _refused(fc.parse_framework, framework_data, field)


def test_a_layers_table_that_is_not_a_table_is_refused(framework_data: dict) -> None:
    framework_data["layers"] = ["core"]
    _refused(fc.parse_framework, framework_data, "layers")


def test_the_dumper_refuses_a_layers_config_the_parser_would_refuse() -> None:
    config = fc.parse_framework(_framework_data())
    bad = fc.FrameworkConfig(
        config.template_version,
        config.modules,
        config.harnesses,
        config.handoff_max_lines,
        config.overrides,
        layers=fc.LayersConfig(("core",), ("app",)),
    )
    with pytest.raises(fc.ConfigError, match="layers.pure"):
        fc.dump_framework(bad)


# --------------------------------------------------------------------------- the upstream and the age window
def test_upstream_and_max_age_days_default_to_none_and_fourteen_and_are_not_written(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    assert config.upstream is None
    assert config.max_age_days == fc.DEFAULT_MAX_AGE_DAYS == 14
    text = fc.dump_framework(config)
    assert "upstream" not in text and "max_age_days" not in text


def test_upstream_and_max_age_days_round_trip(framework_data: dict) -> None:
    framework_data["framework"]["upstream"] = "HogJonny-AMZN/ai-first-template"
    framework_data["framework"]["max_age_days"] = 30
    config = fc.parse_framework(framework_data)
    assert (config.upstream, config.max_age_days) == ("HogJonny-AMZN/ai-first-template", 30)
    again = fc.parse_framework_text(fc.dump_framework(config))
    assert again == config
    text = fc.dump_framework(config)
    assert 'upstream = "HogJonny-AMZN/ai-first-template"' in text
    assert "max_age_days = 30" in text


#: Each accepted upstream, with what ``split_upstream`` gives for it: the host as written.
ACCEPTED_UPSTREAMS = [
    ("owner/name", ("github.com", "owner/name")),
    ("github.com/owner/name", ("github.com", "owner/name")),
    ("github.sie.example.com/team/template", ("github.sie.example.com", "team/template")),
    ("GitHub.Example.COM/team/template", ("GitHub.Example.COM", "team/template")),
    ("a.b/c", ("github.com", "a.b/c")),
    ("x-1.example.com/o/r", ("x-1.example.com", "o/r")),
    ("a" * 63 + ".example.com/o/r", ("a" * 63 + ".example.com", "o/r")),
]

#: Values that are not a repository: two parts that fail the name rule, or a host that is not a hostname.
REFUSED_UPSTREAMS = [
    pytest.param("https://github.example.com/team/template", id="a-scheme"),
    pytest.param("github.example.com:8443/team/template", id="a-port"),
    pytest.param("localhost/team/template", id="a-host-of-one-label"),
    pytest.param("a/b/c", id="a-host-of-one-label-a"),
    pytest.param("a/../c", id="a-host-of-one-label-and-dots"),
    pytest.param("github.example.com/team/template/tree/main", id="four-parts"),
    pytest.param("-bad.example.com/team/template", id="a-label-starting-with-a-hyphen"),
    pytest.param("bad-.example.com/team/template", id="a-label-ending-with-a-hyphen"),
    pytest.param("a" * 64 + ".example.com/o/r", id="a-label-of-64"),
    pytest.param("github..example.com/team/template", id="an-empty-label"),
    pytest.param("github.example.com/../c", id="an-owner-of-only-dots"),
    pytest.param("github.example.com/owner/..", id="a-name-of-only-dots"),
    pytest.param("github.com/o/r\n", id="a-trailing-newline"),
    pytest.param("", id="empty"),
    pytest.param("template", id="one-part"),
    pytest.param("owner/", id="no-name"),
    pytest.param("/repo", id="no-owner"),
    pytest.param("own er/repo", id="a-space-in-the-owner"),
    pytest.param("../x", id="dots-for-an-owner"),
    pytest.param("owner/repo name", id="a-space-in-the-name"),
    pytest.param(5, id="a-number"),
    pytest.param(None, id="none"),
    pytest.param(["a/b"], id="a-list"),
]

UPSTREAM_WORDS = "must be a repository like owner/name, or host/owner/name for another GitHub host"


@pytest.mark.parametrize(("value", "split"), ACCEPTED_UPSTREAMS)
def test_an_upstream_is_owner_slash_name_or_names_its_host(framework_data: dict, value: str, split: tuple) -> None:
    framework_data["framework"]["upstream"] = value
    assert fc.parse_framework(framework_data).upstream == value


@pytest.mark.parametrize("value", REFUSED_UPSTREAMS)
def test_an_upstream_that_is_not_a_repository_is_refused_in_the_new_words(framework_data: dict, value: object) -> None:
    framework_data["framework"]["upstream"] = value
    caught = _refused(fc.parse_framework, framework_data, "framework.upstream")
    assert UPSTREAM_WORDS in str(caught)


@pytest.mark.parametrize(("value", "split"), ACCEPTED_UPSTREAMS)
def test_split_upstream_gives_the_host_as_written_and_owner_slash_name(value: str, split: tuple) -> None:
    assert fc.split_upstream(value) == split


@pytest.mark.parametrize("value", REFUSED_UPSTREAMS)
def test_split_upstream_raises_on_a_value_the_parser_refuses(value: object) -> None:
    with pytest.raises(ValueError, match="not a repository"):
        fc.split_upstream(value)  # type: ignore[arg-type]


def test_a_host_qualified_upstream_round_trips_as_written(framework_data: dict) -> None:
    framework_data["framework"]["upstream"] = "GitHub.SIE.Example.com/team/template"
    config = fc.parse_framework(framework_data)
    text = fc.dump_framework(config)
    assert 'upstream = "GitHub.SIE.Example.com/team/template"' in text
    assert fc.parse_framework_text(text) == config


@pytest.mark.parametrize("value", [0, -1, 366, True, 1.5, "14", None])
def test_max_age_days_must_be_a_whole_number_of_days_from_one_to_a_year(framework_data: dict, value: object) -> None:
    framework_data["framework"]["max_age_days"] = value
    _refused(fc.parse_framework, framework_data, "framework.max_age_days")


@pytest.mark.parametrize("value", [1, 14, 365])
def test_the_ends_of_the_age_window_are_allowed(framework_data: dict, value: int) -> None:
    framework_data["framework"]["max_age_days"] = value
    assert fc.parse_framework(framework_data).max_age_days == value


def test_the_dumper_refuses_an_upstream_the_parser_would(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    bad = fc.FrameworkConfig(
        config.template_version, config.modules, config.harnesses, 150, (), upstream="not a repository"
    )
    with pytest.raises(fc.ConfigError, match="framework.upstream"):
        fc.dump_framework(bad)


#: A clone URL's ``.git`` on the name (#238): ``release_url`` adds its own, so the name must not carry one.
GIT_SUFFIXED_UPSTREAMS = [
    pytest.param("acme/template.git", id="owner-name"),
    pytest.param("github.sie.example.com/acme/template.git", id="host-owner-name"),
    pytest.param("acme/template.GIT", id="any-case"),
]

GIT_SUFFIX_WORDS = "must name the repository without .git, like owner/name or host/owner/name"


@pytest.mark.parametrize("value", GIT_SUFFIXED_UPSTREAMS)
def test_an_upstream_ending_in_git_is_refused_with_words_to_drop_it(framework_data: dict, value: str) -> None:
    framework_data["framework"]["upstream"] = value
    caught = _refused(fc.parse_framework, framework_data, "framework.upstream")
    assert GIT_SUFFIX_WORDS in str(caught)


@pytest.mark.parametrize("value", GIT_SUFFIXED_UPSTREAMS)
def test_split_upstream_raises_on_a_name_ending_in_git(value: str) -> None:
    with pytest.raises(ValueError, match="not a repository"):
        fc.split_upstream(value)


def test_the_dumper_refuses_a_name_ending_in_git(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    bad = fc.FrameworkConfig(
        config.template_version, config.modules, config.harnesses, 150, (), upstream="acme/template.git"
    )
    with pytest.raises(fc.ConfigError, match="without .git"):
        fc.dump_framework(bad)


@pytest.mark.parametrize("value", ["acme/template.github", "acme/my.git.tools", "acme/git"])
def test_git_inside_a_name_is_not_the_suffix(framework_data: dict, value: str) -> None:
    framework_data["framework"]["upstream"] = value
    assert fc.parse_framework(framework_data).upstream == value


def test_the_dumper_refuses_a_host_the_parser_would(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    bad = fc.FrameworkConfig(
        config.template_version, config.modules, config.harnesses, 150, (), upstream="localhost/team/template"
    )
    with pytest.raises(fc.ConfigError, match="framework.upstream"):
        fc.dump_framework(bad)


@pytest.mark.parametrize("text", ["a.md", "Docs/standards/python.md", ".github/workflows/ci.yml", "a b/c d.md"])
def test_a_normalised_relative_path_is_accepted(text: str) -> None:
    assert fc.is_relative_path(text)


@pytest.mark.parametrize(
    "text", ["", ".", "..", "../x", "/x", "a//b", "a/./b", "a/../b", "a\b", "C:/x", "a/", "a\nb", "a\x00b", "a\x7fb"]
)
def test_anything_else_is_not_a_relative_path(text: str) -> None:
    assert not fc.is_relative_path(text)


# --------------------------------------------------------------------------- [[people]], the roster
def _person(**changes: object) -> dict:
    person: dict = {
        "login": "HogJonny-AMZN",
        "name": "Jonny",
        "role": "owner",
        "emails": ["jonny@example.org"],
    }
    person.update(changes)
    return person


def test_an_absent_roster_is_an_empty_tuple_and_is_not_written(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    assert config.people == () and "[[people]]" not in fc.dump_framework(config)


def test_a_roster_round_trips_in_the_files_order_with_every_field(framework_data: dict) -> None:
    framework_data["people"] = [
        _person(),
        {"login": "ada-l", "name": "Ada", "role": "contributor"},
        _person(login="b2", name="Bo", role="contributor", emails=["bo@example.org", "bo@work.example.org"]),
    ]
    config = fc.parse_framework(framework_data)
    assert config.people == (
        fc.Person("HogJonny-AMZN", "Jonny", "owner", ("jonny@example.org",)),
        fc.Person("ada-l", "Ada", "contributor", ()),
        fc.Person("b2", "Bo", "contributor", ("bo@example.org", "bo@work.example.org")),
    )
    text = fc.dump_framework(config)
    assert text.count("[[people]]") == 3 and fc.parse_framework_text(text) == config
    assert fc.dump_framework(fc.parse_framework_text(text)) == text


def test_a_person_without_emails_writes_no_emails_line(framework_data: dict) -> None:
    framework_data["people"] = [{"login": "ada", "name": "Ada", "role": "owner"}]
    assert "emails" not in fc.dump_framework(fc.parse_framework(framework_data))


@pytest.mark.parametrize(
    ("entry", "field"),
    [
        (_person(extra=1), "people[0].extra"),
        ({"name": "x", "role": "owner"}, "people[0].login"),
        ({"login": "x", "role": "owner"}, "people[0].name"),
        ({"login": "x", "name": "x"}, "people[0].role"),
        (_person(login=""), "people[0].login"),
        (_person(login="-ab"), "people[0].login"),
        (_person(login="ab-"), "people[0].login"),
        (_person(login="a--b"), "people[0].login"),
        (_person(login="a_b"), "people[0].login"),
        (_person(login="a b"), "people[0].login"),
        (_person(login="a" * 40), "people[0].login"),
        (_person(login=7), "people[0].login"),
        (_person(name=""), "people[0].name"),
        (_person(name="  "), "people[0].name"),
        (_person(role="admin"), "people[0].role"),
        (_person(role="Owner"), "people[0].role"),
        (_person(emails="a@b.org"), "people[0].emails"),
        (_person(emails=[""]), "people[0].emails[0]"),
        (_person(emails=["not an email"]), "people[0].emails[0]"),
        (_person(emails=[5]), "people[0].emails[0]"),
        ("HogJonny-AMZN", "people[0]"),
    ],
)
def test_a_bad_person_is_refused_naming_its_field(framework_data: dict, entry: object, field: str) -> None:
    framework_data["people"] = [entry]
    _refused(fc.parse_framework, framework_data, field)


def test_a_login_of_thirty_nine_characters_is_allowed(framework_data: dict) -> None:
    framework_data["people"] = [_person(login="a" * 39)]
    assert fc.parse_framework(framework_data).people[0].login == "a" * 39


def test_two_logins_equal_ignoring_case_are_refused_at_the_second(framework_data: dict) -> None:
    framework_data["people"] = [_person(), _person(login="hogjonny-amzn", role="contributor")]
    _refused(fc.parse_framework, framework_data, "people[1].login")


def test_a_roster_needs_an_owner_and_must_be_a_list(framework_data: dict) -> None:
    framework_data["people"] = [_person(role="contributor")]
    _refused(fc.parse_framework, framework_data, "people")
    framework_data["people"] = {"login": "x"}
    _refused(fc.parse_framework, framework_data, "people")
    framework_data["people"] = []
    _refused(fc.parse_framework, framework_data, "people")


def test_the_dumper_refuses_a_roster_the_parser_would(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    bad = fc.FrameworkConfig(
        config.template_version, config.modules, config.harnesses, 150, (), people=(fc.Person("x y", "X", "owner", ()),)
    )
    with pytest.raises(fc.ConfigError, match="people"):
        fc.dump_framework(bad)


@pytest.mark.parametrize("where", ["framework.toml", "../framework.toml"])
def test_the_frameworks_own_configuration_files_still_load(where: str) -> None:
    path = (ROOT / where).resolve()
    if not path.exists() or (where.startswith("..") and not (ROOT.parent / "payload").exists()):
        pytest.skip(f"{where} is not here")
    assert fc.load_framework(path).people is not None


def test_an_email_may_not_be_on_the_roster_twice_ignoring_case(framework_data: dict) -> None:
    framework_data["people"] = [_person(emails=["a@b.org", "A@B.org"])]
    _refused(fc.parse_framework, framework_data, "people[0].emails[1]")
    framework_data["people"] = [_person(), _person(login="bo", role="contributor")]
    _refused(fc.parse_framework, framework_data, "people[1].emails[0]")


# --------------------------------------------------------------------------- lanes on the roster
_NOT_A_LANE = "is not a lane's name: 1 to {max} lower-case letters, digits or single hyphens, neither first nor last"


def test_a_row_with_lanes_loads_and_says_each_lanes_status(framework_data: dict) -> None:
    framework_data["people"] = [_person(lanes=["builder"], retired_lanes=["old"])]
    person = fc.parse_framework(framework_data).people[0]
    assert person.lanes == ("builder",) and person.retired_lanes == ("old",)
    assert person.lane_status("builder") == "live"
    assert person.lane_status("Builder") == "live"  # compared casefolded
    assert person.lane_status("old") == "retired"
    assert person.lane_status("main") is None


def test_a_row_without_lanes_has_none() -> None:
    person = fc.Person("ada", "Ada", "owner")
    assert person.lanes == () and person.retired_lanes == () and person.lane_status("builder") is None


@pytest.mark.parametrize(
    "name",
    [
        "main",
        "a",
        "a" * 24,
        "a" * 25,
        "node-graph",
        "a-",
        "-a",
        "a--b",
        "Main",
        "é",
        "a_b",
        "",
        "con",
        "nul",
        "com1",
        "none",
        " main",
        "main ",
        1,
        None,
        ["a"],
    ],
)
def test_is_lane_agrees_with_what_a_roster_row_accepts(framework_data: dict, name: object) -> None:
    """The roster's refusals restate ``is_lane``'s rules to give each its own message: the two must not drift."""
    framework_data["people"] = [_person(lanes=[name], retired_lanes=[])]
    try:
        fc.parse_framework(framework_data)
        accepted = True
    except fc.ConfigError:
        accepted = False
    assert accepted == fc.is_lane(name)


def test_lane_names_at_the_limit_and_with_hyphens_pass(framework_data: dict) -> None:
    longest = "a" * fc.LANE_MAX
    framework_data["people"] = [_person(lanes=["main", "node-graph-builder", longest], retired_lanes=[])]
    assert fc.parse_framework(framework_data).people[0].lanes == ("main", "node-graph-builder", longest)


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"lanes": "builder"}, "people[0].lanes", 'must be a list of lane names, such as ["main", "builder"]'),
        (
            {"retired_lanes": "old"},
            "people[0].retired_lanes",
            'must be a list of lane names, such as ["main", "builder"]',
        ),
        ({"lanes": [1]}, "people[0].lanes[0]", "@HogJonny-AMZN: 1 " + _NOT_A_LANE),
        ({"lanes": ["-x"]}, "people[0].lanes[0]", "@HogJonny-AMZN: '-x' " + _NOT_A_LANE),
        ({"lanes": ["x-"]}, "people[0].lanes[0]", "@HogJonny-AMZN: 'x-' " + _NOT_A_LANE),
        ({"lanes": ["a--b"]}, "people[0].lanes[0]", "@HogJonny-AMZN: 'a--b' " + _NOT_A_LANE),
        ({"lanes": ["Builder"]}, "people[0].lanes[0]", "@HogJonny-AMZN: 'Builder' " + _NOT_A_LANE),
        ({"lanes": [""]}, "people[0].lanes[0]", "@HogJonny-AMZN: '' " + _NOT_A_LANE),
        ({"lanes": ["main", "COM1"]}, "people[0].lanes[1]", "@HogJonny-AMZN: 'COM1' " + _NOT_A_LANE),
        (
            {"lanes": ["con"]},
            "people[0].lanes[0]",
            "@HogJonny-AMZN: 'con' is a name Windows reserves for a device: a lane is also a file name, so it is kept "
            "off the roster",
        ),
        (
            {"retired_lanes": ["none"]},
            "people[0].retired_lanes[0]",
            "@HogJonny-AMZN: 'none' means the bare login, so it cannot name a lane",
        ),
        (
            {"lanes": ["a", "a"]},
            "people[0].lanes[1]",
            "@HogJonny-AMZN: 'a' is on this row twice (lanes and retired_lanes together hold each name once)",
        ),
        (
            {"lanes": ["a"], "retired_lanes": ["a"]},
            "people[0].retired_lanes[0]",
            "@HogJonny-AMZN: 'a' is on this row twice (lanes and retired_lanes together hold each name once)",
        ),
    ],
)
def test_a_bad_lane_is_refused_naming_its_field_and_row(
    framework_data: dict, changes: dict, field: str, message: str
) -> None:
    framework_data["people"] = [_person(**changes)]
    refused = _refused(fc.parse_framework, framework_data, field)
    assert refused.message == message.format(max=fc.LANE_MAX)


def test_a_lane_one_past_the_limit_is_refused(framework_data: dict) -> None:
    name = "a" * (fc.LANE_MAX + 1)
    framework_data["people"] = [_person(lanes=[name])]
    refused = _refused(fc.parse_framework, framework_data, "people[0].lanes[0]")
    assert refused.message == f"@HogJonny-AMZN: {name!r} " + _NOT_A_LANE.format(max=fc.LANE_MAX)


def test_two_people_may_each_have_the_same_lane(framework_data: dict) -> None:
    framework_data["people"] = [
        _person(lanes=["builder"]),
        _person(login="bo", role="contributor", emails=[], lanes=["builder"]),
    ]
    assert [p.lanes for p in fc.parse_framework(framework_data).people] == [("builder",), ("builder",)]


def test_is_lane_takes_only_a_lane_name() -> None:
    assert fc.is_lane("builder") and fc.is_lane("a" * fc.LANE_MAX)
    for value in ("", "Builder", "a" * (fc.LANE_MAX + 1), "con", "lpt9", "none", "-x", 3, None):
        assert not fc.is_lane(value), value


def test_a_row_with_lanes_round_trips_and_one_without_is_written_as_before(framework_data: dict) -> None:
    framework_data["people"] = [
        _person(lanes=["main", "builder"], retired_lanes=["old"]),
        _person(login="bo", role="contributor", emails=[]),
    ]
    config = fc.parse_framework(framework_data)
    text = fc.dump_framework(config)
    assert 'emails = ["jonny@example.org"]\nlanes = ["main", "builder"]\nretired_lanes = ["old"]\n' in text
    assert fc.parse_framework_text(text) == config
    assert fc.dump_framework(fc.parse_framework_text(text)) == text
    assert fc.dump_person(config.people[1]) == '[[people]]\nlogin = "bo"\nname = "Jonny"\nrole = "contributor"\n'


def test_empty_lane_lists_load_and_are_not_written(framework_data: dict) -> None:
    framework_data["people"] = [_person(lanes=[], retired_lanes=[])]
    config = fc.parse_framework(framework_data)
    assert config.people[0].lanes == () and "lanes" not in fc.dump_framework(config)


def test_the_handoff_people_dir_key_round_trips_and_refuses_a_bad_path(framework_data: dict) -> None:
    framework_data["docs"] = {"handoff_people_dir": "Docs/people"}
    config = fc.parse_framework(framework_data)
    assert (
        config.docs.handoff_people_dir == "Docs/people" and fc.DocsConfig().handoff_people_dir == "Docs/handoffs/people"
    )
    text = fc.dump_framework(config)
    assert fc.parse_framework_text(text) == config and 'handoff_people_dir = "Docs/people"' in text
    for bad in ("/abs", "a/../b", 7):
        framework_data["docs"] = {"handoff_people_dir": bad}
        with pytest.raises(fc.ConfigError) as caught:
            fc.parse_framework(framework_data)
        assert caught.value.field == "docs.handoff_people_dir"


def test_the_board_dir_key_round_trips_and_refuses_a_bad_path(framework_data: dict) -> None:
    framework_data["docs"] = {"board_dir": "Docs/tickets"}
    config = fc.parse_framework(framework_data)
    assert config.docs.board_dir == "Docs/tickets" and fc.DocsConfig().board_dir == "Docs/plan/board"
    text = fc.dump_framework(config)
    assert fc.parse_framework_text(text) == config and 'board_dir = "Docs/tickets"' in text
    for bad in ("/abs", "a/../b", 7):
        framework_data["docs"] = {"board_dir": bad}
        with pytest.raises(fc.ConfigError) as caught:
            fc.parse_framework(framework_data)
        assert caught.value.field == "docs.board_dir"


# --------------------------------------------------------------------------- names and workspace members
@pytest.mark.parametrize(("slug", "name"), [("acme-tools", "acme_tools"), ("acme", "acme"), ("a1-b2-c3", "a1_b2_c3")])
def test_a_slug_gives_its_import_name(slug: str, name: str) -> None:
    assert fc.import_name(slug) == name


@pytest.mark.parametrize("slug", ["class", "Acme", "acme_tools", "-acme", "1acme", ""])
def test_a_slug_with_no_import_name_is_refused(slug: str) -> None:
    with pytest.raises(fc.ConfigError):
        fc.import_name(slug)


def _member(root: Path, rel: str, name: str, deps: tuple[str, ...] = (), packages: tuple[str, ...] = ()) -> None:
    folder = root / rel
    folder.mkdir(parents=True, exist_ok=True)
    listed = ", ".join(f'"{d}"' for d in deps)
    (folder / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "0.1.0"\ndependencies = [{listed}]\n', encoding="utf-8"
    )
    for package in packages:
        (folder / "src" / package).mkdir(parents=True, exist_ok=True)
        (folder / "src" / package / "__init__.py").write_text("", encoding="utf-8")


def _workspace(root: Path, members: str, extra: str = "") -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(f"[tool.uv.workspace]\nmembers = {members}\n{extra}", encoding="utf-8")


def test_workspace_members_resolve_the_globs_and_read_each_manifest(tmp_path: Path) -> None:
    _workspace(tmp_path, '["apps/*", "packages/python/*"]')
    _member(tmp_path, "apps/acme-tools", "acme-tools", ("acme-tools-core>=0.1",), ("acme_tools",))
    _member(tmp_path, "packages/python/acme-tools-core", "Acme_Tools.Core", (), ("acme_tools_core",))
    members = fc.workspace_members(tmp_path)
    assert [m.path for m in members] == ["apps/acme-tools", "packages/python/acme-tools-core"]
    app, core = members
    assert app.name == "acme-tools" and app.dependencies == ("acme-tools-core",) and app.packages == ("acme_tools",)
    assert core.name == "acme-tools-core"  # the distribution name, normalised as packaging compares it
    assert core.packages == ("acme_tools_core",)


def _manifest_with(root: Path, authors: str) -> None:
    _workspace(root, '["apps/*"]')
    folder = root / "apps/acme-tools"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pyproject.toml").write_text(
        f'[project]\nname = "acme-tools"\nversion = "0.1.0"\n{authors}', encoding="utf-8"
    )


@pytest.mark.parametrize(
    ("authors", "expected"),
    [
        ("", ()),  # absent: no authors, and no error (the boundary check names it)
        ('authors = "Ada"\n', ()),  # not a list
        ("authors = []\n", ()),
        (
            'authors = [{ name = "Ada", email = "ada@example.org" }, { name = "Bob" }, { email = "c@example.org" }]\n',
            (
                fc.Author("Ada", "ada@example.org"),
                fc.Author("Bob", None),
                fc.Author(None, "c@example.org"),
            ),
        ),
        (
            'authors = ["Ada", { name = "", email = 7 }]\n',
            (fc.Author(None, None, table=False), fc.Author(None, None)),
        ),
    ],
    ids=["absent", "not-a-list", "empty", "tables", "not-tables-and-blank"],
)
def test_a_members_authors_are_read_leniently(tmp_path: Path, authors: str, expected) -> None:
    _manifest_with(tmp_path, authors)
    assert fc.workspace_members(tmp_path)[0].authors == expected


def test_workspace_members_honour_exclude_skip_a_folder_with_no_manifest_and_ignore_files(tmp_path: Path) -> None:
    _workspace(tmp_path, '["apps/*"]', 'exclude = ["apps/old"]\n')
    _member(tmp_path, "apps/acme-tools", "acme-tools")
    _member(tmp_path, "apps/old", "old")
    (tmp_path / "apps" / "notes").mkdir()  # no manifest: uv would refuse it, and it is not a member here
    (tmp_path / "apps" / "README.md").write_text("x", encoding="utf-8")
    assert [m.path for m in fc.workspace_members(tmp_path)] == ["apps/acme-tools"]


def test_a_nested_part_is_a_member_when_the_list_names_it(tmp_path: Path) -> None:
    _workspace(tmp_path, '["apps/*", "apps/web/*"]')
    _member(tmp_path, "apps/acme-tools", "acme-tools")
    _member(tmp_path, "apps/web/backend", "web-backend", (), ("web_backend",))
    (tmp_path / "apps" / "web" / "frontend").mkdir(parents=True)  # a JS half: no pyproject.toml, not a Python member
    assert [m.path for m in fc.workspace_members(tmp_path)] == ["apps/acme-tools", "apps/web/backend"]


@pytest.mark.parametrize(
    ("dependency", "name"),
    [
        ("requests[socks]>=2 ; python_version > '3.10'", "requests"),
        ("Acme_Tools.Core==0.1.0", "acme-tools-core"),
        ("acme-tools-core @ file:///x", "acme-tools-core"),
        ("plain", "plain"),
    ],
)
def test_a_dependency_is_read_as_its_normalised_distribution_name(tmp_path: Path, dependency: str, name: str) -> None:
    _workspace(tmp_path, '["apps/*"]')
    _member(tmp_path, "apps/a", "a", (dependency,))
    assert fc.workspace_members(tmp_path)[0].dependencies == (name,)


def test_no_root_manifest_or_no_workspace_means_no_members(tmp_path: Path) -> None:
    assert fc.workspace_members(tmp_path) == ()
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\n', encoding="utf-8")
    assert fc.workspace_members(tmp_path) == ()


def _denied_as_on_3_14(monkeypatch: pytest.MonkeyPatch, target: Path, error: OSError | None = None) -> None:
    """``target`` there but refused, as an ACL that denies it would be read on Python 3.14: ``stat()`` raises (a
    permission error, or ``error``), and ``is_dir()`` and ``is_file()`` answer False instead of raising (as they did on
    3.11 to 3.13). Every other path reads as it is."""
    real_stat, real_is_dir, real_is_file = Path.stat, Path.is_dir, Path.is_file

    def stat(self: Path, *args: object, **kwargs: object) -> object:
        if self == target:
            raise error if error is not None else PermissionError(13, "Permission denied", str(self))
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", stat)
    monkeypatch.setattr(Path, "is_dir", lambda self, *a, **k: False if self == target else real_is_dir(self, *a, **k))
    monkeypatch.setattr(Path, "is_file", lambda self, *a, **k: False if self == target else real_is_file(self, *a, **k))


def test_an_entry_of_a_src_that_cannot_be_read_is_a_config_error_not_skipped(tmp_path: Path, monkeypatch) -> None:
    src = tmp_path / "src"
    (src / "acme_hidden").mkdir(parents=True)
    (src / "acme_hidden" / "x.py").write_text("", encoding="utf-8")
    (src / "acme_seen.py").write_text("", encoding="utf-8")
    _denied_as_on_3_14(monkeypatch, src / "acme_hidden")
    with pytest.raises(fc.ConfigError) as caught:
        fc.src_packages(src)
    assert caught.value.field == "acme_hidden" and "Permission denied" in str(caught.value)


@pytest.mark.parametrize("denied", ["apps/acme-tools", "apps/acme-tools/pyproject.toml", "pyproject.toml"])
def test_a_workspace_path_that_cannot_be_read_is_a_config_error_not_no_member(
    tmp_path: Path, monkeypatch, denied: str
) -> None:
    _workspace(tmp_path, '["apps/*"]')
    _member(tmp_path, "apps/acme-tools", "acme-tools", (), ("acme_tools",))
    _denied_as_on_3_14(monkeypatch, tmp_path / denied)
    with pytest.raises(fc.ConfigError) as caught:
        fc.workspace_members(tmp_path)
    assert "Permission denied" in str(caught.value)


@pytest.mark.parametrize("failing", ["apps/acme-tools", "apps/acme-tools/pyproject.toml", "pyproject.toml"])
def test_an_input_output_error_on_a_workspace_path_is_a_config_error_naming_it(
    tmp_path: Path, monkeypatch, failing: str
) -> None:
    # Only a loop is "neither a folder nor a file": a failing disk read as no manifest would drop every member
    _workspace(tmp_path, '["apps/*"]')
    _member(tmp_path, "apps/acme-tools", "acme-tools", (), ("acme_tools",))
    _denied_as_on_3_14(monkeypatch, tmp_path / failing, OSError(errno.EIO, "Input/output error", failing))
    with pytest.raises(fc.ConfigError) as caught:
        fc.workspace_members(tmp_path)
    assert caught.value.field == failing and "Input/output error" in str(caught.value)


def test_an_input_output_error_on_a_src_entry_is_a_config_error_naming_it(tmp_path: Path, monkeypatch) -> None:
    src = tmp_path / "src"
    (src / "acme_broken").mkdir(parents=True)
    _denied_as_on_3_14(monkeypatch, src / "acme_broken", OSError(errno.EIO, "Input/output error", "acme_broken"))
    with pytest.raises(fc.ConfigError) as caught:
        fc.src_packages(src)
    assert caught.value.field == "acme_broken"


def _scandir_fails_at(monkeypatch: pytest.MonkeyPatch, target: Path, error: OSError) -> None:
    """``os.scandir`` raises ``error`` for ``target`` and lists every other folder: a failing disk, or a folder the
    process may not list, met while walking a package (HogShade's review of 0.11.2)."""
    real = os.scandir

    def scandir(path: object = ".") -> object:
        if Path(os.fspath(path)) == target:
            raise error
        return real(path)

    monkeypatch.setattr(os, "scandir", scandir)


@pytest.mark.parametrize(
    ("failing", "code", "text"),
    [
        ("acme_pkg/deep", errno.EIO, "Input/output error"),
        ("acme_pkg/deep", errno.EACCES, "Permission denied"),
        ("acme_pkg", errno.EIO, "Input/output error"),
    ],
)
def test_a_folder_in_a_src_package_that_cannot_be_listed_is_a_config_error_naming_it(
    tmp_path: Path, monkeypatch, failing: str, code: int, text: str
) -> None:
    # The package's only Python is under the folder that fails, so a walk that passed over it would drop the package
    src = tmp_path / "src"
    (src / "acme_pkg" / "deep").mkdir(parents=True)
    (src / "acme_pkg" / "deep" / "x.py").write_text("", encoding="utf-8")
    (src / "acme_seen.py").write_text("", encoding="utf-8")
    _scandir_fails_at(monkeypatch, src / failing, OSError(code, text, str(src / failing)))
    with pytest.raises(fc.ConfigError) as caught:
        fc.src_packages(src)
    assert caught.value.field == failing and text in str(caught.value)


class _Listing:
    """What ``os.scandir`` returns, with ``target``'s entry answering ``is_dir()`` by raising ``error``."""

    def __init__(self, real: object, target: Path, error: OSError) -> None:
        self._real, self._target, self._error = real, target, error

    def __enter__(self) -> _Listing:
        return self

    def __exit__(self, *exc: object) -> None:
        self._real.close()

    def __iter__(self) -> _Listing:
        return self

    def __next__(self) -> _Entry:  # os.walk calls next() on the listing itself
        entry = next(self._real)
        return _Entry(entry, self._error if Path(entry.path) == self._target else None)


class _Entry:
    def __init__(self, real: os.DirEntry, error: OSError | None) -> None:
        self._real, self._error = real, error
        self.name, self.path = real.name, real.path

    def is_dir(self, *, follow_symlinks: bool = True) -> bool:
        if self._error is not None:
            raise self._error
        return self._real.is_dir(follow_symlinks=follow_symlinks)

    def is_file(self, *, follow_symlinks: bool = True) -> bool:
        if self._error is not None:
            raise self._error
        return self._real.is_file(follow_symlinks=follow_symlinks)

    def is_symlink(self) -> bool:
        return self._real.is_symlink()


def test_a_folder_in_a_src_package_whose_kind_cannot_be_read_is_a_config_error_naming_it(
    tmp_path: Path, monkeypatch
) -> None:
    # os.walk reads an entry whose is_dir() raises as a file, without calling onerror (Copilot's review of #269)
    src = tmp_path / "src"
    (src / "acme_pkg" / "deep").mkdir(parents=True)
    (src / "acme_pkg" / "deep" / "x.py").write_text("", encoding="utf-8")
    target = src / "acme_pkg" / "deep"
    error = OSError(errno.EIO, "Input/output error", str(target))
    real = os.scandir
    monkeypatch.setattr(os, "scandir", lambda path=".": _Listing(real(path), target, error))
    with pytest.raises(fc.ConfigError) as caught:
        fc.src_packages(src)
    assert caught.value.field == "acme_pkg/deep" and "Input/output error" in str(caught.value)


def test_a_package_whose_python_is_only_deep_down_is_still_a_package(tmp_path: Path) -> None:
    src = tmp_path / "src"
    (src / "acme_ns" / "a" / "b").mkdir(parents=True)
    (src / "acme_ns" / "a" / "b" / "m.py").write_text("", encoding="utf-8")
    (src / "acme_data" / "x").mkdir(parents=True)
    (src / "acme_data" / "x" / "notes.txt").write_text("", encoding="utf-8")
    assert fc.src_packages(src) == ["acme_ns"]


def test_a_workspace_member_that_loops_is_neither_a_member_nor_an_error(tmp_path: Path, monkeypatch) -> None:
    # A loop stays "other", as is_dir() read it on 3.11 to 3.13: the boundary check's own walk reports it
    _workspace(tmp_path, '["apps/*"]')
    _member(tmp_path, "apps/acme-tools", "acme-tools", (), ("acme_tools",))
    _member(tmp_path, "apps/acme-loop", "acme-loop", (), ("acme_loop",))
    loop = OSError(errno.ELOOP, "Too many levels of symbolic links", "apps/acme-loop")
    _denied_as_on_3_14(monkeypatch, tmp_path / "apps/acme-loop", loop)
    assert [m.name for m in fc.workspace_members(tmp_path)] == ["acme-tools"]


def test_an_unreadable_root_manifest_is_a_config_error_naming_it(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.uv.workspace\n", encoding="utf-8")
    with pytest.raises(fc.ConfigError) as caught:
        fc.workspace_members(tmp_path)
    assert "pyproject.toml" in caught.value.field


@pytest.mark.parametrize("slug", ["logging", "json", "tools", "tests", "email"])
def test_a_slug_whose_import_name_shadows_the_standard_library_or_the_framework_is_refused(slug: str) -> None:
    with pytest.raises(fc.ConfigError) as caught:
        fc.import_name(slug)
    assert "slug" in caught.value.field


def test_a_slug_whose_core_package_would_shadow_one_is_refused_too() -> None:
    # "asyncio-core" is fine as a name, but the mock core would be "asyncio_core"; "test" would make "test_core"
    assert fc.import_name("acme-tools") == "acme_tools"
    with pytest.raises(fc.ConfigError):
        fc.import_name("test")


def test_a_members_packages_are_every_folder_with_python_and_every_top_level_module(tmp_path: Path) -> None:
    _workspace(tmp_path, '["apps/*"]')
    _member(tmp_path, "apps/a", "a")
    (tmp_path / "apps/a/src/nsp").mkdir(parents=True)  # a namespace package: no __init__.py
    (tmp_path / "apps/a/src/nsp/x.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "apps/a/src/single.py").write_text("y = 1\n", encoding="utf-8")  # a top-level module
    (tmp_path / "apps/a/src/__pycache__").mkdir()
    (tmp_path / "apps/a/src/a.egg-info").mkdir()
    (tmp_path / "apps/a/src/empty").mkdir()  # no Python in it: not a package
    assert fc.workspace_members(tmp_path)[0].packages == ("nsp", "single")


@pytest.mark.parametrize(
    "manifest",
    [
        "[tool]\nuv = 1\n",
        '[tool.uv]\nworkspace = "apps/*"\n',
        '[tool.uv.workspace]\nmembers = "apps/*"\n',
        "[tool.uv.workspace]\nmembers = [1]\n",
        '[tool.uv.workspace]\nmembers = ["/abs"]\n',
        '[tool.uv.workspace]\nmembers = ["../out"]\n',
        '[tool.uv.workspace]\nmembers = ["apps/*"]\nexclude = "apps/x"\n',
    ],
)
def test_a_malformed_workspace_table_is_a_config_error_not_a_traceback(tmp_path: Path, manifest: str) -> None:
    (tmp_path / "pyproject.toml").write_text(manifest, encoding="utf-8")
    with pytest.raises(fc.ConfigError) as caught:
        fc.workspace_members(tmp_path)
    assert "pyproject.toml" in caught.value.field


@pytest.mark.parametrize("slug", ["pins", "init", "boundaries", "framework-config", "check-docs", "conftest"])
def test_a_slug_whose_import_name_is_a_framework_module_is_refused(slug: str) -> None:
    # tests/ and tools/ are on the import path when the tests run, so a package of that name would be shadowed
    with pytest.raises(fc.ConfigError):
        fc.import_name(slug)


@pytest.mark.parametrize("slug", ["con", "prn", "aux", "nul", "com1", "lpt9"])
def test_a_slug_windows_reserves_is_refused_on_every_host(slug: str) -> None:
    with pytest.raises(fc.ConfigError) as caught:
        fc.import_name(slug)
    assert "Windows" in str(caught.value)


@pytest.mark.skipif(sys.platform == "win32", reason="a symlink needs a privilege on Windows")
def test_a_member_that_resolves_outside_the_repository_is_a_config_error(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    _member(outside, "shared", "shared")
    repo = tmp_path / "repo"
    _workspace(repo, '["apps/*"]')
    (repo / "apps").mkdir()
    (repo / "apps" / "shared").symlink_to(outside / "shared", target_is_directory=True)
    with pytest.raises(fc.ConfigError) as caught:
        fc.workspace_members(repo)
    assert "outside" in str(caught.value)


# --------------------------------------------------------------------------- [[layers.accepted_rings]] (#332)
def _ring(*modules: object, reason: object = "the registry and its operations register each other") -> dict:
    return {"modules": list(modules), "reason": reason}


def test_accepted_rings_round_trip_as_written_each_with_its_reason(framework_data: dict) -> None:
    rings = [_ring("core.b", "core.a"), _ring("app", "app.x.y", "app.z", reason='says "why", in quotes')]
    framework_data["layers"] = {"order": ["core", "app"], "accepted_rings": rings}
    config = fc.parse_framework(framework_data)
    assert config.layers is not None
    assert config.layers.accepted_rings == (
        fc.AcceptedRing(("core.b", "core.a"), "the registry and its operations register each other"),
        fc.AcceptedRing(("app", "app.x.y", "app.z"), 'says "why", in quotes'),
    )
    text = fc.dump_framework(config)
    assert text.count("[[layers.accepted_rings]]") == 2
    assert '[[layers.accepted_rings]]\nmodules = ["core.b", "core.a"]\nreason = "the registry and its' in text
    assert text.index("[layers]") < text.index("[[layers.accepted_rings]]")
    loaded = tomllib.loads(text)
    assert loaded["layers"]["accepted_rings"] == rings and fc.parse_framework(loaded) == config


def test_accepted_rings_are_written_before_the_tables_that_follow_layers(framework_data: dict) -> None:
    """A ``[[layers.accepted_rings]]`` after another table's header would still parse; one inside it would not."""
    framework_data["layers"] = {"order": ["core"], "accepted_rings": [_ring("core.a", "core.b")]}
    framework_data["hygiene_allow"] = [{"path": "Docs/x.md", "reason": "names it on purpose"}]
    config = fc.parse_framework(framework_data)
    text = fc.dump_framework(config)
    assert text.index("[[layers.accepted_rings]]") < text.index("[[hygiene_allow]]")
    assert fc.parse_framework(tomllib.loads(text)) == config


def test_no_accepted_rings_is_the_default_and_none_is_written(framework_data: dict) -> None:
    for layers in ({"order": ["core"]}, {"order": ["core"], "accepted_rings": []}):
        framework_data["layers"] = layers
        config = fc.parse_framework(framework_data)
        assert config.layers is not None and config.layers.accepted_rings == ()
        assert "accepted_rings" not in fc.dump_framework(config)


M = "layers.accepted_rings[0].modules"


@pytest.mark.parametrize(
    ("rings", "field"),
    [
        ("core.a", "layers.accepted_rings"),
        ({"modules": ["core.a", "core.b"], "reason": "one table, not a list of them"}, "layers.accepted_rings"),
        ([["core.a", "core.b"]], "layers.accepted_rings[0]"),  # the modules alone: a ring is kept for a reason
        (["core.a"], "layers.accepted_rings[0]"),
        ([{"modules": ["core.a", "core.b"]}], "layers.accepted_rings[0].reason"),
        ([{"reason": "no modules"}], M),
        ([{"modules": ["core.a", "core.b"], "reason": "r", "why": "x"}], "layers.accepted_rings[0].why"),
        ([_ring("core.a", "core.b", reason="")], "layers.accepted_rings[0].reason"),
        ([_ring("core.a", "core.b", reason="two\nlines")], "layers.accepted_rings[0].reason"),
        ([_ring("core.a", "core.b", reason=3)], "layers.accepted_rings[0].reason"),
        ([{"modules": "core.a core.b", "reason": "r"}], M),
        ([_ring()], M),
        ([_ring("core.a")], M),  # one module is no ring
        ([_ring("core.a", "core.a")], M),
        ([_ring("core.a", "app.b")], M),  # a ring is looked for inside one package
        (
            [_ring("core.a", "core.b"), _ring("core.b", "core.a")],
            "layers.accepted_rings[1].modules",
        ),  # twice, reordered
        ([_ring("core.a", 3)], M + "[1]"),
        ([_ring("core.a", "")], M + "[1]"),
        ([_ring("core.a", "core.b-c")], M + "[1]"),
        ([_ring("core.a", "core..b")], M + "[1]"),
        ([_ring("core.a", "core.b.")], M + "[1]"),
        ([_ring("core.a", "core.class")], M + "[1]"),
        ([_ring("core.a", "core.9b")], M + "[1]"),
        ([_ring("core.a", "core/b")], M + "[1]"),
        ([_ring("core.a", "core. b")], M + "[1]"),
        ([_ring("Core.a", "Core.b")], M + "[0]"),  # the package's name, as layers.order takes it
        ([_ring("class.a", "class.b")], M + "[0]"),
    ],
)
def test_each_bad_accepted_ring_is_refused_naming_the_place(framework_data: dict, rings: object, field: str) -> None:
    framework_data["layers"] = {"order": ["core", "app"], "accepted_rings": rings}
    _refused(fc.parse_framework, framework_data, field)


def test_a_module_name_keeps_its_case_below_the_package(framework_data: dict) -> None:
    framework_data["layers"] = {"order": ["core"], "accepted_rings": [_ring("core.Widget", "core.ui.MainWindow")]}
    config = fc.parse_framework(framework_data)
    assert config.layers is not None
    assert [ring.modules for ring in config.layers.accepted_rings] == [("core.Widget", "core.ui.MainWindow")]


def test_the_dumper_refuses_an_accepted_ring_the_parser_would_refuse() -> None:
    config = fc.parse_framework(_framework_data())
    for ring in (fc.AcceptedRing(("core.a",), "one module"), fc.AcceptedRing(("core.a", "core.b"), "")):
        bad = dataclasses.replace(config, layers=fc.LayersConfig(("core",), (), (), (ring,)))
        with pytest.raises(fc.ConfigError, match="layers.accepted_rings"):
            fc.dump_framework(bad)


def test_the_list_form_a_person_would_write_from_the_issue_is_told_the_table_form(framework_data: dict) -> None:
    framework_data["layers"] = {"order": ["core"], "accepted_rings": [["core.a", "core.b"]]}
    error = _refused(fc.parse_framework, framework_data, "layers.accepted_rings[0]")
    assert "[[layers.accepted_rings]]" in str(error)


# --------------------------------------------------------------------------- the [[merge_policy]] tables
def _policy(**changes: object) -> dict:
    policy = {
        "who": "coordinator",
        "module": "ai-studio",
        "when": "its review passed and the gate's sign-off is on the pull request",
        "reason": "the ai-studio's coordinator merges after Testing's PASS",
    }
    policy.update(changes)
    return {key: value for key, value in policy.items() if value is not None}


def test_a_valid_merge_policy_loads_and_round_trips(framework_data: dict) -> None:
    framework_data["merge_policy"] = [_policy(), _policy(who="release-bot", module="journal", when="a tag", reason="r")]
    config = fc.parse_framework(framework_data)
    assert config.merge_policy == (
        fc.MergePolicy(
            "coordinator",
            "ai-studio",
            "its review passed and the gate's sign-off is on the pull request",
            "the ai-studio's coordinator merges after Testing's PASS",
        ),
        fc.MergePolicy("release-bot", "journal", "a tag", "r"),
    )
    text = fc.dump_framework(config)
    assert text.count("[[merge_policy]]") == 2
    assert fc.parse_framework_text(text) == config


def test_no_merge_policy_is_the_default_and_writes_nothing(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    assert config.merge_policy == ()
    assert fc.merge_policy_in_force(config) == ()
    assert "merge_policy" not in fc.dump_framework(config)


@pytest.mark.parametrize("key", ["who", "module", "when", "reason"])
def test_each_missing_merge_policy_key_is_refused_naming_it(framework_data: dict, key: str) -> None:
    framework_data["merge_policy"] = [_policy(**{key: None})]
    error = _refused(fc.parse_framework, framework_data, f"merge_policy[0].{key}")
    assert "is required" in str(error)


@pytest.mark.parametrize("key", ["who", "module", "when", "reason"])
@pytest.mark.parametrize("value", [7, "", "  ", "two\nlines", ["coordinator"]])
def test_each_merge_policy_key_that_is_not_one_line_of_text_is_refused_naming_it(
    framework_data: dict, key: str, value: object
) -> None:
    framework_data["merge_policy"] = [_policy(**{key: value})]
    _refused(fc.parse_framework, framework_data, f"merge_policy[0].{key}")


@pytest.mark.parametrize(
    ("key", "value"),
    [("who", "the coordinator"), ("who", "-coordinator"), ("module", "AI Studio"), ("module", "ai_studio")],
)
def test_a_merge_policy_name_that_is_not_a_name_is_refused(framework_data: dict, key: str, value: str) -> None:
    framework_data["merge_policy"] = [_policy(**{key: value})]
    _refused(fc.parse_framework, framework_data, f"merge_policy[0].{key}")


def test_a_merge_policy_with_an_unknown_key_is_refused_naming_it(framework_data: dict) -> None:
    framework_data["merge_policy"] = [_policy(whom="coordinator")]
    error = _refused(fc.parse_framework, framework_data, "merge_policy[0].whom")
    assert "who, module, when, reason" in str(error)


def test_one_agent_has_one_merge_policy(framework_data: dict) -> None:
    framework_data["merge_policy"] = [_policy(), _policy(who="Coordinator", module="journal")]
    error = _refused(fc.parse_framework, framework_data, "merge_policy[1].who")
    assert "twice" in str(error)


@pytest.mark.parametrize("module", fc.RETIRED_MODULES)
def test_a_merge_policy_naming_a_retired_module_is_refused(framework_data: dict, module: str) -> None:
    """A retired module is no template module, so its name would read as an installed layer's, in force while
    declared, and lift the merge deny. It is refused, naming the module, even with the module's line still there."""
    framework_data["modules"][module] = "off"
    framework_data["merge_policy"] = [_policy(module=module)]
    error = _refused(fc.parse_framework, framework_data, "merge_policy[0].module")
    assert f"the retired module '{module}'" in str(error)


@pytest.mark.parametrize(("value", "field"), [({"who": "x"}, "merge_policy"), (["coordinator"], "merge_policy[0]")])
def test_a_merge_policy_that_is_not_a_list_of_tables_is_refused(
    framework_data: dict, value: object, field: str
) -> None:
    framework_data["merge_policy"] = value
    error = _refused(fc.parse_framework, framework_data, field)
    assert "[[merge_policy]]" in str(error)


def test_a_template_module_s_policy_is_in_force_only_while_the_module_is_on(framework_data: dict) -> None:
    framework_data["merge_policy"] = [
        _policy(who="journal-bot", module="journal"),  # on
        _policy(who="devblog-bot", module="devblog"),  # off
        _policy(who="ux-bot", module="ux"),  # planned
        _policy(who="coordinator", module="ai-studio"),  # an installed layer: in force while declared
    ]
    config = fc.parse_framework(framework_data)
    assert [p.who for p in fc.merge_policy_in_force(config)] == ["journal-bot", "coordinator"]
    assert [p.who for p in fc.merge_policy_not_in_force(config)] == ["devblog-bot", "ux-bot"]
    assert fc.may_merge(config, "coordinator") == config.merge_policy[3]
    assert fc.may_merge(config, "Coordinator") == config.merge_policy[3]  # names compare as the roster's do
    assert fc.may_merge(config, "devblog-bot") is None and fc.may_merge(config, "someone") is None


def test_the_merge_policy_command_prints_who_may_merge_and_when(
    tmp_path: Path, framework_data: dict, capsys: pytest.CaptureFixture[str]
) -> None:
    framework_data["merge_policy"] = [_policy(), _policy(who="devblog-bot", module="devblog", when="never", reason="r")]
    path = tmp_path / "framework.toml"
    path.write_text(_toml_text(framework_data), encoding="utf-8")
    assert fc.main(["merge-policy", str(path)]) == 0
    out = capsys.readouterr().out
    assert "coordinator may merge (the installed layer 'ai-studio')" in out
    assert "when: its review passed and the gate's sign-off is on the pull request" in out
    assert "reason: the ai-studio's coordinator merges after Testing's PASS" in out
    assert "not in force: devblog-bot (the template module 'devblog' is off)" in out
    assert "a person on the roster may merge anything; no other agent merges" in out


def test_the_merge_policy_command_says_when_none_is_declared(
    tmp_path: Path, framework_data: dict, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "framework.toml"
    path.write_text(_toml_text(framework_data), encoding="utf-8")
    assert fc.main(["merge-policy", str(path)]) == 0
    assert "none declared, so no agent merges; a person on the roster may merge anything" in capsys.readouterr().out


def test_the_merge_policy_command_refuses_a_bad_file_and_a_bad_call(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "framework.toml"
    bad.write_text("[framework]\n", encoding="utf-8")
    assert fc.main(["merge-policy", str(bad)]) == 1
    assert "framework.toml" in capsys.readouterr().err
    assert fc.main(["merge-policy", str(bad), str(bad)]) == 2
    assert "usage" in capsys.readouterr().err


# --------------------------------------------------------------------------- checks.journal_rules_from
def test_the_journal_rules_day_is_optional_and_absent_by_default(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    assert config.journal_rules_from is None
    assert "journal_rules_from" not in fc.dump_framework(config)


@pytest.mark.parametrize("value", ["2026-12-10", "2024-02-29", "off"])
def test_the_journal_rules_day_is_a_day_or_off_and_round_trips(value: str, framework_data: dict) -> None:
    framework_data["checks"]["journal_rules_from"] = value
    config = fc.parse_framework(framework_data)
    assert config.journal_rules_from == value
    text = fc.dump_framework(config)
    assert f'handoff_max_lines = 150\njournal_rules_from = "{value}"\n' in text
    assert fc.parse_framework_text(text) == config


@pytest.mark.parametrize(
    "bad",
    [
        "2026-02-30",
        "2026-13-01",
        "2026-12-1",
        "20261210",
        " 2026-12-10",
        "2026-12-10 ",
        "OFF",
        "Off",
        "",
        "on",
        20261210,
        True,
        None,
        ["2026-12-10"],
    ],
)
def test_a_journal_rules_day_that_is_neither_is_refused(bad: object, framework_data: dict) -> None:
    framework_data["checks"]["journal_rules_from"] = bad
    error = _refused(fc.parse_framework, framework_data, "checks.journal_rules_from")
    assert '"YYYY-MM-DD"' in str(error) and '"off"' in str(error)


def test_an_unquoted_toml_date_is_refused_and_told_to_be_quoted(framework_data: dict) -> None:
    text = fc.dump_framework(fc.parse_framework(framework_data)).replace(
        "handoff_max_lines = 150\n", "handoff_max_lines = 150\njournal_rules_from = 2026-12-10\n"
    )
    assert type(tomllib.loads(text)["checks"]["journal_rules_from"]).__name__ == "date"  # TOML's own type
    with pytest.raises(fc.ConfigError) as caught:
        fc.parse_framework_text(text)
    assert caught.value.field == "checks.journal_rules_from" and "quoted" in str(caught.value)


def test_the_journal_rules_day_needs_no_override(framework_data: dict) -> None:
    framework_data["checks"]["journal_rules_from"] = "2026-12-10"
    assert fc.parse_framework(framework_data).overrides == ()


def _toml(framework_data: dict, newline: str = "\n") -> str:
    return fc.dump_framework(fc.parse_framework(framework_data)).replace("\n", newline)


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_with_journal_rules_from_adds_the_line_after_the_last_key_of_checks(newline: str, framework_data: dict) -> None:
    before = _toml(framework_data, newline)
    after = fc.with_journal_rules_from(before, "2026-12-10")
    assert after is not None
    assert after == before.replace(
        f"handoff_max_lines = 150{newline}",
        f'handoff_max_lines = 150{newline}journal_rules_from = "2026-12-10"{newline}',
    )
    assert after.count("journal_rules_from") == 1
    expected = dataclasses.replace(fc.parse_framework_text(before), journal_rules_from="2026-12-10")
    assert fc.parse_framework_text(after) == expected


def test_with_journal_rules_from_where_checks_is_the_last_table_and_the_file_ends_without_a_newline() -> None:
    before = '[framework]\ntemplate_version = "0.1.0"\n\n[checks]\n# the limit\nhandoff_max_lines = 150  # lines'
    after = fc.with_journal_rules_from(before, "2026-12-10")
    assert after == before + '\njournal_rules_from = "2026-12-10"\n'
    assert tomllib.loads(after)["checks"] == {"handoff_max_lines": 150, "journal_rules_from": "2026-12-10"}


def test_with_journal_rules_from_passes_over_blank_lines_and_comments_that_end_the_table() -> None:
    before = "[checks]\nhandoff_max_lines = 150\n\n# the docs\n\n[docs]\njournal_dir = 'J'\n"
    after = fc.with_journal_rules_from(before, "2026-12-10")
    added = 'handoff_max_lines = 150\njournal_rules_from = "2026-12-10"\n'
    assert after == before.replace("handoff_max_lines = 150\n", added)


def test_with_journal_rules_from_in_a_checks_table_with_no_key() -> None:
    assert fc.with_journal_rules_from("[checks]\n\n[docs]\n", "2026-12-10") == (
        '[checks]\njournal_rules_from = "2026-12-10"\n\n[docs]\n'
    )


@pytest.mark.parametrize(
    "text",
    [
        "",
        "[framework]\ntemplate_version = '0.1.0'\n",  # no [checks] at all
        "checks = { handoff_max_lines = 150 }\n",  # an inline table
        "checks.handoff_max_lines = 150\n",  # a dotted key
        "[checks]\nhandoff_max_lines = 150\n[checks]\n",  # two headers (not TOML, and not ours to mend)
        '[checks]\nhandoff_max_lines = 150\njournal_rules_from = "off"\n',  # there already
        '[checks]\nhandoff_max_lines = 150\n  journal_rules_from="2026-01-01"\n',
        "[checks] handoff_max_lines = 150\n",  # the header not on a line of its own
        "# [checks]\nhandoff_max_lines = 150\n",  # a commented header
    ],
)
def test_with_journal_rules_from_answers_none_where_plain_lines_cannot_do_it(text: str) -> None:
    assert fc.with_journal_rules_from(text, "2026-12-10") is None


@pytest.mark.parametrize("day", ["off", "2026-02-30", "", "2026-12-10\n[x]"])
def test_with_journal_rules_from_refuses_what_is_not_a_day(day: str) -> None:
    with pytest.raises(ValueError):
        fc.with_journal_rules_from("[checks]\nhandoff_max_lines = 150\n", day)


@pytest.mark.skipif(
    (ROOT / "project.json").exists(),
    reason="runs only against the template's payload: a repository's framework.toml is its own and may state a day",
)
def test_the_payloads_own_configuration_has_no_journal_rules_day() -> None:
    # init parses this file as the template's configuration before it renders anything: a day here would be the
    # template's, and a token would not parse
    assert fc.load_framework(ROOT / "framework.toml").journal_rules_from is None


def test_with_journal_rules_from_keeps_crlf_where_the_file_ends_without_a_newline() -> None:
    before = "[framework]\r\ntemplate_version = '0.1.0'\r\n\r\n[checks]\r\nhandoff_max_lines = 150"
    assert fc.with_journal_rules_from(before, "2026-12-10") == before + '\r\njournal_rules_from = "2026-12-10"\r\n'


# U+2028, U+2029 and U+0085: the three that TOML allows in a comment and str.splitlines breaks a line at
@pytest.mark.parametrize("line_break", [chr(0x2028), chr(0x2029), chr(0x85)])
def test_with_journal_rules_from_reads_lines_as_toml_does_and_not_as_splitlines_does(line_break: str) -> None:
    """A comment may hold one of these, and ``[checks]`` after it is the rest of the comment and no header."""
    text = f"checks.handoff_max_lines = 150\n# a comment{line_break}[checks]\n[framework]\ntemplate_version = '0.1.0'\n"
    assert tomllib.loads(text)["checks"] == {"handoff_max_lines": 150}
    assert fc.with_journal_rules_from(text, "2026-12-10") is None
    real = f"[checks]\nhandoff_max_lines = 150  # a limit{line_break}[docs]\n"
    assert fc.with_journal_rules_from(real, "2026-12-10") == real + 'journal_rules_from = "2026-12-10"\n'


@pytest.mark.parametrize(
    ("day", "after"),
    [
        ("2026-12-07", "2026-12-08"),
        ("2026-12-31", "2027-01-01"),
        ("2028-02-28", "2028-02-29"),
        ("2027-02-28", "2027-03-01"),
    ],
)
def test_the_day_after_a_day(day: str, after: str) -> None:
    assert fc.day_after(day) == after and fc.is_day(after)


@pytest.mark.parametrize("day", ["9999-12-31", "2026-02-30", "off", "", "2026-12-7", " 2026-12-07"])
def test_the_day_after_what_has_none_is_a_value_error(day: str) -> None:
    with pytest.raises(ValueError):
        fc.day_after(day)


# --------------------------------------------------------------------------- checks.stream_rules_from
STREAM_RULES_WORDS = 'must be a quoted day, "YYYY-MM-DD", or "off"'


def test_the_stream_rules_day_is_optional_and_absent_by_default(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    assert config.stream_rules_from is None
    assert "stream_rules_from" not in fc.dump_framework(config)


@pytest.mark.parametrize("value", ["2026-12-12", "2024-02-29", "off"])
def test_the_stream_rules_day_is_a_day_or_off_and_round_trips(value: str, framework_data: dict) -> None:
    assert fc.STREAM_RULES_OFF == "off"
    framework_data["checks"]["stream_rules_from"] = value
    config = fc.parse_framework(framework_data)
    assert config.stream_rules_from == value
    text = fc.dump_framework(config)
    assert f'handoff_max_lines = 150\nstream_rules_from = "{value}"\n' in text
    assert fc.parse_framework_text(text) == config


def test_the_stream_rules_day_is_written_after_the_journal_rules_day_and_both_round_trip(framework_data: dict) -> None:
    framework_data["checks"]["journal_rules_from"] = "2026-12-10"
    framework_data["checks"]["stream_rules_from"] = "2026-12-12"
    config = fc.parse_framework(framework_data)
    text = fc.dump_framework(config)
    assert 'journal_rules_from = "2026-12-10"\nstream_rules_from = "2026-12-12"\n' in text
    assert fc.parse_framework_text(text) == config


@pytest.mark.parametrize("bad", ["2026-02-30", "2026-13-01", "OFF", "", 20261212, True, None, ["2026-12-12"]])
def test_a_stream_rules_day_that_is_neither_is_refused(bad: object, framework_data: dict) -> None:
    framework_data["checks"]["stream_rules_from"] = bad
    error = _refused(fc.parse_framework, framework_data, "checks.stream_rules_from")
    assert error.args[1] == STREAM_RULES_WORDS


def test_the_stream_rules_day_needs_no_override(framework_data: dict) -> None:
    framework_data["checks"]["stream_rules_from"] = "2026-12-12"
    assert fc.parse_framework(framework_data).overrides == ()


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_with_checks_key_adds_the_stream_rules_day_after_the_journal_rules_day(
    newline: str, framework_data: dict
) -> None:
    framework_data["checks"]["journal_rules_from"] = "2026-12-10"
    before = _toml(framework_data, newline)
    after = fc.with_checks_key(before, "stream_rules_from", "2026-12-12")
    assert after == before.replace(
        f'journal_rules_from = "2026-12-10"{newline}',
        f'journal_rules_from = "2026-12-10"{newline}stream_rules_from = "2026-12-12"{newline}',
    )
    expected = dataclasses.replace(fc.parse_framework_text(before), stream_rules_from="2026-12-12")
    assert fc.parse_framework_text(after) == expected


def test_with_checks_key_reads_only_its_own_key_as_there_already() -> None:
    text = '[checks]\nhandoff_max_lines = 150\nstream_rules_from = "off"\n'
    assert fc.with_checks_key(text, "stream_rules_from", "2026-12-12") is None
    assert fc.with_checks_key(text, "journal_rules_from", "2026-12-12") == text + 'journal_rules_from = "2026-12-12"\n'
    assert fc.with_journal_rules_from(text, "2026-12-12") == text + 'journal_rules_from = "2026-12-12"\n'


@pytest.mark.parametrize("day", ["off", "2026-02-30", ""])
def test_with_checks_key_refuses_what_is_not_a_day(day: str) -> None:
    with pytest.raises(ValueError):
        fc.with_checks_key("[checks]\nhandoff_max_lines = 150\n", "stream_rules_from", day)


# --------------------------------------------------------------------------- checks.lane_rules_from
def test_the_lane_rules_day_is_optional_and_absent_by_default(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    assert config.lane_rules_from is None
    assert "lane_rules_from" not in fc.dump_framework(config)


@pytest.mark.parametrize("value", ["2026-12-16", "2024-02-29", "off"])
def test_the_lane_rules_day_is_a_day_or_off_and_round_trips(value: str, framework_data: dict) -> None:
    assert fc.LANE_RULES_OFF == "off"
    framework_data["checks"]["lane_rules_from"] = value
    config = fc.parse_framework(framework_data)
    assert config.lane_rules_from == value
    text = fc.dump_framework(config)
    assert f'handoff_max_lines = 150\nlane_rules_from = "{value}"\n' in text
    assert fc.parse_framework_text(text) == config


def test_the_lane_rules_day_is_written_after_the_stream_rules_day_and_all_three_round_trip(
    framework_data: dict,
) -> None:
    framework_data["checks"].update(
        journal_rules_from="2026-12-10", stream_rules_from="2026-12-12", lane_rules_from="2026-12-16"
    )
    config = fc.parse_framework(framework_data)
    text = fc.dump_framework(config)
    assert (
        'journal_rules_from = "2026-12-10"\nstream_rules_from = "2026-12-12"\nlane_rules_from = "2026-12-16"\n' in text
    )
    assert fc.parse_framework_text(text) == config


@pytest.mark.parametrize("bad", ["2026-02-30", "OFF", "", 2026, True, ["2026-12-16"]])
def test_a_lane_rules_day_that_is_neither_is_refused(bad: object, framework_data: dict) -> None:
    framework_data["checks"]["lane_rules_from"] = bad
    error = _refused(fc.parse_framework, framework_data, "checks.lane_rules_from")
    assert error.args[1] == STREAM_RULES_WORDS  # the same words as the other two keys


# --------------------------------------------------------------------------- [streams] stalled_days
STALLED_WORDS = "must be a whole number of days from 1 to 365"


def test_stalled_days_defaults_to_the_constant_and_writes_no_table(framework_data: dict) -> None:
    config = fc.parse_framework(framework_data)
    assert config.stalled_days == fc.DEFAULT_STALLED_DAYS == 2
    framework_data["streams"] = {"stalled_days": fc.DEFAULT_STALLED_DAYS}
    assert "[streams]" not in fc.dump_framework(fc.parse_framework(framework_data))


@pytest.mark.parametrize("pick", ["low", "high", "seven"])
def test_stalled_days_within_the_range_pass_and_round_trip(pick: str, framework_data: dict) -> None:
    low, high = fc.STALLED_DAYS_RANGE  # the limits from the code's constant (P-42)
    value = {"low": low, "high": high, "seven": 7}[pick]
    framework_data["streams"] = {"stalled_days": value}
    config = fc.parse_framework(framework_data)
    assert config.stalled_days == value
    text = fc.dump_framework(config)
    assert f"\n[streams]\nstalled_days = {value}\n" in text
    assert fc.parse_framework_text(text) == config


@pytest.mark.parametrize("bad", ["below", "above", True, "2", 2.0, None, -1])
def test_stalled_days_out_of_range_or_not_a_whole_number_is_refused(bad: object, framework_data: dict) -> None:
    low, high = fc.STALLED_DAYS_RANGE  # the limits from the code's constant (P-42)
    bad = {"below": low - 1, "above": high + 1}.get(bad, bad) if isinstance(bad, str) else bad
    framework_data["streams"] = {"stalled_days": bad}
    error = _refused(fc.parse_framework, framework_data, "streams.stalled_days")
    assert error.args[1] == STALLED_WORDS


def test_the_streams_table_takes_no_other_key(framework_data: dict) -> None:
    framework_data["streams"] = {"stalled_day": 3}
    _refused(fc.parse_framework, framework_data, "streams.stalled_day")


def test_the_streams_range_is_the_one_the_message_names() -> None:
    assert fc.STALLED_DAYS_RANGE == (1, 365)


# --------------------------------------------------------------------------- [ci] check_pr_attribution (#551)
def test_the_description_s_attribution_rule_is_on_by_default_and_writes_no_table(framework_data: dict) -> None:
    assert fc.parse_framework(framework_data).check_pr_attribution is True
    framework_data["ci"] = {"check_pr_attribution": True}
    config = fc.parse_framework(framework_data)
    assert config.check_pr_attribution is True
    assert "[ci]" not in fc.dump_framework(config)


def test_the_description_s_attribution_rule_switched_off_round_trips(framework_data: dict) -> None:
    framework_data["ci"] = {"check_pr_attribution": False}
    config = fc.parse_framework(framework_data)
    assert config.check_pr_attribution is False
    text = fc.dump_framework(config)
    assert "\n[ci]\ncheck_pr_attribution = false\n" in text
    assert fc.parse_framework_text(text) == config


@pytest.mark.parametrize("bad", ["false", "off", 0, 1, None, ["false"]])
def test_an_attribution_switch_that_is_not_true_or_false_is_refused(bad: object, framework_data: dict) -> None:
    framework_data["ci"] = {"check_pr_attribution": bad}
    error = _refused(fc.parse_framework, framework_data, "ci.check_pr_attribution")
    assert error.args[1] == "must be true or false"


@pytest.mark.parametrize("bad", [False, "off", ["x"]])
def test_a_ci_table_must_be_a_table(bad: object, framework_data: dict) -> None:
    # ``ci = false`` at the top level is not the switch: it is refused, never read as the default (#551's review 2)
    framework_data["ci"] = bad
    error = _refused(fc.parse_framework, framework_data, "ci")
    assert error.args[1] == "must be an object (a table in TOML)"


@pytest.mark.parametrize("key", ["check_pr_description", "check_attribution"])
def test_the_ci_table_takes_no_other_key(key: str, framework_data: dict) -> None:
    framework_data["ci"] = {key: False}  # the first build's name among them: it switched more than attribution off
    _refused(fc.parse_framework, framework_data, f"ci.{key}")


# --------------------------------------------------------------------------- is_branch_name
@pytest.mark.parametrize("name", ["feat/x", "main", "feat/work-streams", "a.b/c_d"])
def test_a_branch_name_git_takes_is_one(name: str) -> None:
    assert fc.is_branch_name(name) is True


@pytest.mark.parametrize(
    "name", ["-x", "HEAD", "a..b", "a/", "a/.b", "x.lock", "a b", "", "a.", "a//b", "a~b", None, 3]
)
def test_what_is_not_a_safe_branch_name_is_not_one(name: object) -> None:
    assert fc.is_branch_name(name) is False


# ---- is_link: a Windows junction on every supported Python (#543)
@pytest.mark.skipif(sys.platform != "win32", reason="a junction is a Windows folder link")
@pytest.mark.parametrize("has_is_junction", [True, False])
def test_a_junction_is_a_link_whether_or_not_python_has_is_junction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, has_is_junction: bool
) -> None:
    import _winapi  # noqa: PLC0415 - Windows only

    target, folder, link = tmp_path / "target", tmp_path / "folder", tmp_path / "link"
    target.mkdir()
    folder.mkdir()
    _winapi.CreateJunction(str(target), str(link))
    if not has_is_junction:  # Python 3.11, the floor, has no Path.is_junction
        for cls in type(link).__mro__:  # wherever this version defines it
            if "is_junction" in vars(cls):
                monkeypatch.delattr(cls, "is_junction")
    assert hasattr(link, "is_junction") is (has_is_junction and sys.version_info >= (3, 12))
    assert fc.is_link(link) is True
    assert fc.is_link(folder) is False  # the control: a plain folder is no link
    assert fc.is_link(tmp_path / "absent") is False


def test_where_the_platform_has_no_reparse_tag_constant_a_folder_and_a_file_are_no_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # #543's review: stat.IO_REPARSE_TAG_MOUNT_POINT is Windows-only, and reading it elsewhere raised AttributeError
    # on every path that is no symlink. Taken away here, so this runs as Linux and macOS do on every platform.
    monkeypatch.delattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", raising=False)
    (tmp_path / "folder").mkdir()
    (tmp_path / "file.txt").write_text("x\n", encoding="utf-8")
    assert fc.is_link(tmp_path / "folder") is False
    assert fc.is_link(tmp_path / "file.txt") is False
