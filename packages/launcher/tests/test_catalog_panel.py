"""What the catalog says to the browser's launch options: each row's group, subgroup and
label, the values that can hurt and those that ask less, the rows never filled from an
earlier launch, and what a row needs to be drawn or typed; and how the page server sends
them for one install."""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest
from test_page import catalog_answer

from moxi import exit as codes

from moxi_launcher import catalog, cli, pagehandlers, slots
from moxi_launcher.catalog import CatalogError

META = """
[catalog]
harness = "codex"
checked = "1.0.0"

[catalog.help.codex]
command = ["codex", "--help"]
modes = ["interactive"]

[catalog.help.exec]
command = ["codex", "exec", "--help"]
modes = ["exec"]

[catalog.help.acp]
command = ["moxi-turns-acp-host", "--help"]
modes = ["acp"]
"""
ROW = ('[x]\ntype = "string"\ndefault = ""\ndoc = "d"\nflag = "-x"\nmodes = ["interactive"]\n'
       'fork = "copy"\n')
PICK = ROW + 'values = ["a", "b"]\n'
ENUM = ('[x]\ntype = "enum"\nvalues = ["a", "b"]\ndefault = "a"\ndoc = "d"\nflag = "-x"\n'
        'modes = ["interactive"]\nfork = "copy"\n')
SWITCH = ('[x]\ntype = "bool"\ndefault = false\ndoc = "d"\nflag = "-x"\n'
          'modes = ["interactive"]\nfork = "copy"\n')

#: Where each settable row is drawn: group, then subgroup, then the rows in it.
ASSIGNED = {
    ("model", None): {"harness", "model", "effort", "max_budget_usd", "thinking", "variant",
                      "small_model"},
    ("access", "Mode"): {"permission_mode", "sandbox", "approval", "access_mode",
                           "sandbox_profile",
                           "approval_mode", "approval_judge", "permission_profile",
                           "session_mode",
                           "disable_approval", "disable_sandbox", "sandbox_network",
                           "mode", "terminal_sandbox", "skip_permissions",
                           "auto_approve", "permission"},
    ("access", "Reach"): {"add_dir", "trust_cwd"},
    ("access", "Tool limit"): {"tool_limit", "tool_limit_list"},
    ("access", "Tracker"): {"tracker_access"},
    ("access", "Usage commands"): {"usage_cli"},
    ("tools", "Built-in"): {"tools", "allowed_tools", "disallowed_tools", "exclude_tools"},
    ("tools", None): {"subagents", "disable_request_user_input", "memory", "mcp_off"},
    ("tools", "MCP"): {
        "mcp",
        "mcp_config",
        "strict_mcp_config",
    },
    ("tools", "Skills"): {"skill_discovery", "skills"},
    ("tools", "Web & browser"): {"search"},
    ("seat", "Role"): {"agent", "lead_fleet"},
    ("seat", "Comms"): {"identity", "scope", "director", "takes_policy_directors",
                        "steered_by", "comms_tools", "posture"},
    ("seat", "Instructions"): {"instructions", "instructions_file", "start_text_off",
                               "writing_skill"},
    ("seat", "Name & notes"): {"name", "native_name", "notes_dir", "title"},
    ("seat", None): {"handoff", "handoff_to", "instruction_files", "read_claude_code",
                     "steps", "subagent_depth"},
    ("runs-in", None): {"output_format", "emit_json", "minimal"},
    ("runs-in", "Remote"): {"remote_control"},
    ("lifecycle", None): {"max_turns", "max_model_steps"},
    ("lifecycle", "Context"): {"warn_at", "recycle_at_limit", "stop_at", "stop_at_commit",
                               "hand_in_root"},
    ("lifecycle", "Cache"): {"keep_warm", "recycle_on_expiry", "handoff_before_expiry"},
    ("lifecycle", "Headless"): {"headless_exit"},
    ("lifecycle", "Run limit"): {"run_limit_s", "run_limit_calls"},
    ("config", "Layers"): {
        "config",
        "context_files",
        "profile",
        "prompt_templates",
        "session_dir",
        "settings",
    },
    ("config", "Roots"): {"account", "profile_dir", "usage_state_home", "memory_snapshot",
                          "memory_snapshot_sandboxed",
                          "memory_snapshot_session"},
    ("config", "Pass-through"): {"extra_flags"},
    ("config", None): {"scratch"},
}
#: The settable rows with no group: another control of the page sets each.
ELSEWHERE = {"cwd", "project", "inbox", "target", "slot", "brief", "brief_file"}
#: The rows never filled from an earlier launch.
NOT_CARRIED = {"cwd", "project", "scratch", "inbox", "brief", "brief_file", "handoff", "handoff_to",
               "target", "slot", "name"}
LABELS = {
    # keep-sorted start
    "access_mode": "Access mode",
    "account": "Account",
    "add_dir": "Extra folders",
    "agent": "Agent role",
    "allowed_tools": "Allowed tools",
    "approval": "Approval",
    "approval_judge": "Approval judge",
    "approval_mode": "Approval mode",
    "auto_approve": "Auto-approve",
    "brief": "Brief",
    "brief_file": "Brief from a file",
    "comms_tools": "Always gets comms' tools",
    "config": "Config overrides key=value",
    "context_files": "Context files",
    "cwd": "Folder",
    "director": "Directors",
    "disable_approval": "No approval prompts",
    "disable_request_user_input": "No questions to a person",
    "disable_sandbox": "No sandbox",
    "disallowed_tools": "Disallowed tools",
    "effort": "Effort / reasoning",
    "emit_json": "JSON events",
    "exclude_tools": "Tool denylist",
    "extra_flags": "Extra harness flags",
    "hand_in_root": "Hand-in folder",
    "handoff": "Handoff file as first turn",
    "handoff_before_expiry": "Handoff before cache expiry",
    "handoff_to": "Write hand-off to",
    "harness": "Harness",
    "headless_exit": "Headless exit",
    "identity": "Comms identity",
    "inbox": "Inbox folder",
    "instruction_files": "Instruction files",
    "instructions": "Standing instructions (inline)",
    "instructions_file": "Standing instructions (file)",
    "keep_warm": "Keep warm",
    "lead_fleet": "Fleet lead",
    "max_budget_usd": "Budget (USD)",
    "max_model_steps": "Max model steps",
    "max_turns": "Max turns",
    "mcp": "MCP servers",
    "mcp_config": "MCP servers for this launch",
    "mcp_off": "MCP servers off",
    "memory": "Memory",
    "memory_snapshot": "Memory snapshot",
    "memory_snapshot_sandboxed": "Memory snapshot sandboxed",
    "memory_snapshot_session": "Memory snapshot session",
    "minimal": "Minimal rendering",
    "mode": "Mode",
    "model": "Model",
    "name": "Session name",
    "native_name": "Native name",
    "notes_dir": "Notes folder",
    "output_format": "Output format",
    "permission": "Permissions",
    "permission_mode": "Permission mode",
    "permission_profile": "Permission profile",
    "posture": "Start posture",
    "profile": "Config profile",
    "profile_dir": "Harness profile folder",
    "project": "Project",
    "prompt_templates": "Prompt templates",
    "read_claude_code": "Read Claude Code files",
    "recycle_at_limit": "Recycle at limit",
    "recycle_on_expiry": "Recycle on cache expiry",
    "remote_control": "Remote Control",
    "run_limit_calls": "Run limit (calls)",
    "run_limit_s": "Run limit (seconds)",
    "sandbox": "Sandbox",
    "sandbox_network": "Sandbox network",
    "sandbox_profile": "Sandbox profile",
    "scope": "Comms scope",
    "scratch": "Scratch folder",
    "search": "Web search",
    "session_dir": "Session folder",
    "session_mode": "Session mode",
    "settings": "Settings file or JSON",
    "skill_discovery": "Skill discovery",
    "skills": "Skills kept",
    "skip_permissions": "Skip permissions",
    "slot": "Slot",
    "small_model": "Small model",
    "start_text_off": "Start texts left out",
    "steered_by": "Who may steer it",
    "steps": "Step cap",
    "stop_at": "Stop mark",
    "stop_at_commit": "Stop at commit",
    "strict_mcp_config": "Only launch MCP servers",
    "subagent_depth": "Subagent depth",
    "subagents": "Subagents",
    "takes_policy_directors": "Takes policy directors",
    "target": "Where it runs",
    "terminal_sandbox": "Terminal sandbox",
    "thinking": "Effort / reasoning",
    "title": "Session title",
    "tool_limit": "Tool limit",
    "tool_limit_list": "Tool list",
    "tools": "Built-in tool set",
    "tracker_access": "Tracker access",
    "trust_cwd": "Trust the launch folder",
    "usage_cli": "Usage commands",
    "usage_state_home": "Usage state root",
    "variant": "Effort / reasoning",
    "warn_at": "Warn at context mark",
    "writing_skill": "Writes in my name",
    # keep-sorted end
}


def parse(text: str):
    return catalog.parse_text(text + META, harness="codex", source="test.toml")["x"]


def every_row() -> list[catalog.Row]:
    return [*catalog.launcher(), *(row for harness in catalog.HARNESSES
                                   for row in catalog.load(harness))]


@pytest.fixture(autouse=True)
def fresh_handlers(monkeypatch):
    """Each test logs each failure class anew, and reads no module as installed unless it
    says so."""
    monkeypatch.setattr(pagehandlers, "_logged", set())
    monkeypatch.setattr(slots, "links", lambda name: False)


def installed(monkeypatch, *names):
    monkeypatch.setattr(slots, "links", lambda name: name in names)


# --- the fields, parsed and refused -----------------------------------------------------------

def test_a_row_without_the_fields_has_no_place_and_carries():
    row = parse(ROW)
    assert (row.group, row.sub, row.label, row.typed_with) == (None, None, None, None)
    assert (row.danger, row.carry, row.shown_with) == ((), True, ())
    # A row nobody judged reads as asking less with any value.
    assert row.asks_less is None and catalog.marks(row) == ("*",)


def test_each_field_is_parsed():
    row = parse(PICK + 'group = "access"\nsub = "Mode"\nlabel = "The pick"\ndanger = ["b"]\n'
                'carry = false\nshown_with = ["comms", "projects"]\ntyped_with = "comms"\n')
    assert (row.group, row.sub, row.label) == ("access", "Mode", "The pick")
    assert (row.danger, row.carry) == (("b",), False)
    assert (row.shown_with, row.typed_with) == (("comms", "projects"), "comms")
    assert parse(ROW + 'shown_with = "comms"\n').shown_with == ("comms",)
    # A string row with no listed values takes any word as a value that can hurt.
    assert parse(ROW + 'danger = ["anything"]\n').danger == ("anything",)


BAD = [
    (ROW + 'group = "danger"\n', "has group 'danger'; the groups are model, access"),
    (ROW + "group = 3\n", "has group 3"),
    (ROW + 'sub = "Mode"\n', "has a sub but no group"),
    (ROW + 'group = "access"\nsub = ""\n', "has sub ''"),
    (ROW + 'group = "access"\nsub = 3\n', "has sub 3"),
    (ROW + 'label = " "\n', "has label ' '"),
    (ROW + 'label = "two\\nlines"\n', "has label"),
    (ROW + 'label = ["a"]\n', "has label"),
    (ROW + 'danger = "b"\n', "has danger 'b', which is not a list of distinct strings"),
    (ROW + "danger = []\n", "which is not a list of distinct strings"),
    (ROW + 'danger = ["b", "b"]\n', "which is not a list of distinct strings"),
    (ROW + "danger = [1]\n", "which is not a list of distinct strings"),
    (PICK + 'danger = ["c"]\n', "which names a value outside its values"),
    (SWITCH + 'danger = ["true"]\n', "has danger, which only an enum or a string row takes"),
    (ROW + 'asks_less = "b"\n', "has asks_less 'b', which is not a list of distinct strings"),
    (ROW + 'asks_less = ["b", "b"]\n', "which is not a list of distinct strings"),
    (ROW + 'asks_less = [""]\n', "which is not a list of distinct strings"),
    (ROW + 'asks_less = [1]\n', "which is not a list of distinct strings"),
    (ROW + 'asks_less = ["*", "b"]\n', "has asks_less with \\* and more"),
    (ENUM + 'asks_less = ["c"]\n', "has asks_less \\['c'\\], which names a value outside"),
    (SWITCH + 'asks_less = ["yes"]\n', "which names a value outside its values"),
    (ROW + 'asks_less = ["<entries>"]\n', "has asks_less <entries>, which only config"),
    (SWITCH + 'asks_less = ["<drops-defaults>"]\n', "which a bool or a path row doesn't take"),
    (PICK + 'asks_less = ["<adds-to-defaults>"]\n', "which only a list row takes"),
    (PICK + 'danger = ["b"]\nasks_less = ["a"]\n',
     "has danger \\['b'\\], which its asks_less does not hold"),
    (ROW + 'carry = "no"\n', "has carry 'no', not a bool"),
    (ROW + 'shown_with = "Comms"\n', "has shown_with 'Comms', which is not a module name"),
    (ROW + "shown_with = []\n", "has shown_with \\[\\], which is not a module name or a list"),
    (ROW + 'shown_with = ["comms", "comms"]\n', "has shown_with"),
    (PICK + 'typed_with = ["comms"]\n', "has typed_with \\['comms'\\], which is not a module"),
    (PICK + 'typed_with = "Comms"\n', "has typed_with 'Comms', which is not a module name"),
    (ROW + 'typed_with = "comms"\n', "which only a string row with values takes"),
    (SWITCH + 'typed_with = "comms"\n', "which only a string row with values takes"),
]


@pytest.mark.parametrize(("text", "said"), BAD, ids=[f"{i}: {s}" for i, (_, s) in enumerate(BAD)])
def test_a_malformed_field_is_refused(text, said):
    with pytest.raises(CatalogError, match=said) as raised:
        parse(text)
    assert (raised.value.source, raised.value.row) == ("test.toml", "x")


def test_the_fields_are_catalog_fields_and_the_groups_are_in_drawn_order():
    assert set(catalog.PANEL_FIELDS) <= set(catalog.FIELDS)
    assert catalog.PANEL_FIELDS == ("group", "sub", "label", "danger", "asks_less", "carry",
                                    "shown_with", "typed_with")
    assert catalog.GROUPS == ("model", "access", "tools", "seat", "runs-in", "lifecycle",
                              "config")


# --- the shipped assignment -------------------------------------------------------------------

def test_every_settable_row_has_its_group_or_is_set_by_another_control():
    placed: dict[tuple, set] = {}
    for row in every_row():
        if not row.settable:
            continue
        if row.group is None:
            assert row.name in ELSEWHERE and row.sub is None, row.name
        else:
            assert row.name not in ELSEWHERE, row.name
            placed.setdefault((row.group, row.sub), set()).add(row.name)
    # A row to come may be missing from a group; none may sit where the table lacks it.
    assert placed == ASSIGNED


def test_a_row_the_launcher_sets_itself_takes_none_of_the_fields():
    owned = [row for row in every_row() if not row.settable]
    assert owned
    for row in owned:
        assert (row.group, row.sub, row.label, row.typed_with) == (None,) * 4, row.name
        assert (row.danger, row.carry, row.shown_with) == ((), True, ()), row.name
        assert row.asks_less is None, row.name


def test_every_settable_row_has_its_label():
    labels = {row.name: row.label for row in every_row() if row.settable}
    assert labels == LABELS
    # A row more than one harness has is called the same by each.
    for row in every_row():
        assert not row.settable or row.label == LABELS[row.name], (row.harness, row.name)


def test_only_the_widest_grants_are_values_that_can_hurt():
    assert {(row.harness, row.name): row.danger for row in every_row() if row.danger} == {
        ("claude", "permission_mode"): ("bypassPermissions",),
        ("grok", "permission_mode"): ("bypassPermissions",),
        ("codex", "sandbox"): ("danger-full-access",)}


def test_only_the_rows_another_control_owns_are_never_filled_from_an_earlier_launch():
    assert {row.name for row in every_row() if not row.carry} == NOT_CARRIED


def test_the_comms_rows_and_the_project_are_drawn_only_with_their_module():
    assert {row.name: row.shown_with for row in every_row() if row.shown_with} == {
        "identity": ("comms",), "scope": ("comms",), "director": ("comms",),
        "takes_policy_directors": ("comms",), "steered_by": ("comms",),
        "comms_tools": ("comms",),
        "headless_exit": ("comms",), "project": ("projects",)}
    assert {row.name: row.typed_with for row in every_row() if row.typed_with} == {
        "posture": "comms"}
    # Drawing a row only with a module is no launch rule: the row stays offered without it.
    for name in ("identity", "scope", "project", "posture"):
        assert catalog.launcher()[name].requires is None, name


# --- what the page server sends ---------------------------------------------------------------

def test_a_field_says_where_it_is_drawn_and_what_it_is_called():
    claude, codex = (catalog_answer()[harness] for harness in ("claude", "codex"))
    mode = claude["permission_mode"]
    assert (mode["group"], mode["sub"], mode["label"]) == ("access", "Mode", "Permission mode")
    assert mode["danger"] == ["bypassPermissions"] and mode["carry"] is True
    assert mode["modes"] == ["interactive", "print"]
    assert codex["sandbox"]["danger"] == ["danger-full-access"]
    assert codex["approval"]["danger"] == [] and codex["approval"]["modes"] == ["interactive"]
    assert mode["asks_less"] == list(catalog.marks(catalog.load("claude")["permission_mode"]))
    assert codex["sandbox"]["modes"] == ["interactive", "exec", "host"]
    box = claude["brief"]
    assert (box["group"], box["sub"], box["label"], box["carry"]) == (None, None, "Brief", False)
    assert box["modes"] == [] and box["danger"] == []
    assert box["asks_less"] == list(catalog.marks(catalog.launcher()["brief"]))
    assert (claude["handoff"]["group"], claude["handoff"]["sub"]) == ("seat", None)
    for answer in (claude, codex):
        for name, sent in answer.items():
            assert sent["label"] == LABELS[name], name


def test_a_row_with_no_label_is_called_by_its_name():
    plain = catalog.parse_text(ROW.replace("[x]", "[some_row]") + META, harness="codex",
                               source="test.toml")["some_row"]
    assert pagehandlers.field(plain, lambda name: True, "codex")["label"] == "Some row"


def test_without_comms_or_projects_their_rows_are_not_shown_and_posture_is_not_typed():
    claude = catalog_answer()["claude"]
    for name in ("identity", "scope", "project"):
        assert claude[name]["needs_absent"] is False and claude[name]["shown"] is False, name
    assert claude["director"]["needs_absent"] is True and claude["director"]["shown"] is False
    posture = claude["posture"]
    assert (posture["shown"], posture["typed"]) == (True, False)
    assert posture["values"] == ["operator", "go"]
    # A row that needs no module is shown and typed; one whose module is absent is not shown.
    assert (claude["model"]["shown"], claude["model"]["typed"]) == (True, True)
    assert claude["keep_warm"]["needs_absent"] is True and claude["keep_warm"]["shown"] is False


def test_with_comms_its_rows_are_shown_and_posture_is_typed(monkeypatch):
    installed(monkeypatch, "comms")
    claude = catalog_answer()["claude"]
    for name in ("identity", "scope", "director"):
        assert claude[name]["shown"] is True, name
    assert claude["posture"]["typed"] is True
    assert claude["project"]["shown"] is False


def test_with_projects_the_project_row_is_shown(monkeypatch):
    installed(monkeypatch, "projects")
    claude = catalog_answer()["claude"]
    assert claude["project"]["shown"] is True
    assert claude["identity"]["shown"] is False and claude["posture"]["typed"] is False


# --- which values ask less ---------------------------------------------------------------------

LIST = ('[x]\ntype = "list"\ndefault = []\ndoc = "d"\nflag = "-x"\nmodes = ["interactive"]\n'
        'fork = "copy"\n')


def test_the_marks_are_parsed_and_an_empty_list_is_judged_harmless():
    assert parse(PICK + 'asks_less = ["b"]\n').asks_less == ("b",)
    assert parse(PICK + "asks_less = []\n").asks_less == ()
    assert catalog.marks(parse(PICK + "asks_less = []\n")) == ()
    assert parse(ROW + 'asks_less = ["*"]\n').asks_less == ("*",)
    assert parse(SWITCH + 'asks_less = ["true"]\n').asks_less == ("true",)
    assert parse(LIST + 'asks_less = ["edit", "command:*", "<drops-defaults>"]\n').asks_less \
        == ("edit", "command:*", "<drops-defaults>")
    # A danger value is among the marks, or the row marks any value.
    assert parse(PICK + 'danger = ["b"]\nasks_less = ["*"]\n').danger == ("b",)


def test_a_row_without_marks_and_a_value_no_judgement_covers_ask_less():
    unjudged = parse(PICK)
    assert catalog.asks_less(unjudged, "a") == ("a",)
    judged = parse(PICK + "asks_less = []\n")
    assert catalog.asks_less(judged, "b") == ()
    # A value outside an enum's values is one no judgement covers.
    closed = catalog.parse_text(
        '[x]\ntype = "enum"\nvalues = ["a", "b"]\ndefault = "a"\ndoc = "d"\nflag = "-x"\n'
        'modes = ["interactive"]\nfork = "copy"\nasks_less = []\n' + META,
        harness="codex", source="test.toml")["x"]
    assert catalog.asks_less(closed, "b") == ()
    assert catalog.asks_less(closed, "c") == ("c",)
    switch = parse(SWITCH + 'asks_less = ["true"]\n')
    assert catalog.asks_less(switch, value=True) == ("true",)
    assert catalog.asks_less(switch, "yes") == ("yes",)


def test_a_value_the_launch_takes_without_it_never_counts():
    switch = parse(SWITCH + 'asks_less = ["false"]\n')
    # The shipped default is false: it never counts against itself.
    assert catalog.asks_less(switch, value=False) == ()
    # Where your defaults set true, false counts.
    assert catalog.asks_less(switch, value=False, base=True) == ("false",)
    assert catalog.asks_less(parse(ROW), "") == ()
    assert catalog.asks_less(parse(LIST), []) == ()


def test_a_list_is_marked_by_what_it_lists():
    limit = parse(LIST + 'asks_less = ["edit", "command:*"]\n')
    assert catalog.asks_less(limit, ["read", "search"]) == ()
    allowed = parse(LIST + 'asks_less = ["*=allow"]\n')
    assert catalog.asks_less(allowed, ["bash=ask", "edit=allow"]) == ("edit=allow",)
    assert catalog.mark_words(allowed) == ("an entry ending =allow",)
    assert catalog.asks_less(limit, ["read", "edit", "command:python"]) == (
        "edit", "command:python")
    assert catalog.asks_less(parse(LIST + 'asks_less = ["*"]\n'), ["a"]) == ("a",)


def test_a_relative_mark_is_judged_against_your_defaults():
    blocked = parse(LIST + 'asks_less = ["<drops-defaults>"]\n')
    assert catalog.asks_less(blocked, ["Bash"]) == ()
    assert catalog.asks_less(blocked, ["Bash"], base=["Bash", "WebFetch"]) == (
        "without WebFetch",)
    given = parse(LIST + 'asks_less = ["<adds-to-defaults>"]\n')
    # With no list in your defaults every tool is there already; a list limits.
    assert catalog.asks_less(given, ["read"]) == ()
    assert catalog.asks_less(given, ["read", "bash"], base=["read"]) == ("bash",)
    limit = catalog.parse_text(
        '[x]\ntype = "enum"\nvalues = ["none", "read-only", "listed"]\ndefault = "none"\n'
        'doc = "d"\nflag = "-x"\nmodes = ["interactive"]\nfork = "copy"\n'
        'asks_less = ["<drops-defaults>"]\n' + META, harness="codex", source="test.toml")["x"]
    assert catalog.asks_less(limit, "read-only") == ()
    assert catalog.asks_less(limit, "none", base="read-only") == ("none",)
    assert catalog.asks_less(limit, "listed", base="read-only") == ("listed",)
    steps = catalog.parse_text(
        '[x]\ntype = "int"\ndefault = 0\ndoc = "d"\nflag = "-x"\nmodes = ["interactive"]\n'
        'fork = "copy"\nasks_less = ["<drops-defaults>"]\n' + META, harness="codex",
        source="test.toml")["x"]
    assert catalog.asks_less(steps, 30) == ()
    assert catalog.asks_less(steps, 0, base=30) == ("0",)


def test_settings_are_judged_key_by_key_as_the_launch_judges_them(tmp_path):
    assert catalog.settings_asking_less("claude", '{"theme": "dark"}') == ()
    assert catalog.settings_asking_less("claude", "") == ()
    assert catalog.settings_asking_less(
        "claude", '{"hooks": {}, "permissions": {"allow": ["Bash"], '
                  '"additionalDirectories": ["/x"]}}') == (
        "permissions.allow", "hooks", "permissions.additionalDirectories")
    assert catalog.settings_asking_less("claude", '{"newKey": 1}') == ("newKey",)
    # Text that isn't JSON, a file that isn't there yet, and one that can't be read ask
    # less: nobody can judge them here.
    assert catalog.settings_asking_less("claude", "{nope") == ("{nope",)
    assert catalog.settings_asking_less("claude", "some.json") == ("some.json",)
    bad = tmp_path / "bad.json"
    bad.write_text("[1]", encoding="utf-8")
    assert catalog.settings_asking_less("claude", str(bad)) == (str(bad),)
    good = tmp_path / "good.json"
    good.write_text('{"theme": "dark"}', encoding="utf-8")
    assert catalog.settings_asking_less("claude", str(good)) == ()
    # The launcher knows none of Antigravity's keys: every one is marked.
    assert catalog.settings_asking_less("antigravity", '{"theme": "dark"}') == ("theme",)


def test_config_and_passed_on_words_are_judged_by_the_entry():
    assert catalog.entries_asking_less("codex", "config", [
        "model_reasoning_effort=high", "sandbox_workspace_write.network_access=true",
        "model_verbosity={a = 1}", "not a setting"]) == (
        "sandbox_workspace_write.network_access=true", "model_verbosity={a = 1}",
        "not a setting")
    assert catalog.entries_asking_less("codex", "extra_flags", [
        "-c", "model_verbosity=low", "--config=hide_agent_reasoning=true", "-c", "x=1",
        "--add-dir", "/"]) == ("-c x=1", "--add-dir", "/")
    assert catalog.entries_asking_less("claude", "extra_flags", ["--verbose", "-c"]) == ("-c",)
    assert catalog.entries_asking_less("grok", "extra_flags", ["--verbose"]) == ("--verbose",)


def test_the_marks_are_said_in_words():
    words = catalog.mark_words(parse(LIST + 'asks_less = ["edit", "command:*", '
                                            '"<drops-defaults>", "<adds-to-defaults>"]\n'))
    assert words == ("an entry edit", "an entry starting command:",
                     "one that drops an entry your defaults list",
                     "an entry that a list your defaults set leaves out, or no list where "
                     "they set one")
    assert catalog.mark_words(parse(ROW)) == ("any value",)
    assert catalog.mark_words(parse(PICK + "asks_less = []\n")) == ()
    extra = catalog.parse_text(LIST.replace("[x]", "[extra_flags]")
                               + 'asks_less = ["<entries>"]\n' + META,
                               harness="codex", source="test.toml")["extra_flags"]
    assert catalog.mark_words(extra) == (
        "any word but claude's --verbose and a codex config override of a key its config "
        "takes as harmless",)


def test_the_page_and_the_json_send_the_marks():
    claude = catalog_answer()["claude"]
    for name, sent in claude.items():
        row = catalog.row("claude", name)
        assert sent["asks_less"] == (list(catalog.marks(row)) if row.settable else None), name
    described = catalog.describe(catalog.load("claude")["permission_mode"])
    assert described["asks_less"] == list(catalog.marks(catalog.load("claude")
                                                        ["permission_mode"]))


#: The marks the launcher's rules name for a row, each held by the row's own: where the
#: shipped marks drop one of these, a value that can do harm would read as harmless.
NAMED = {
    ("launcher", "tool_limit"): {"<drops-defaults>"},
    ("launcher", "tool_limit_list"): {"edit", "command:*"},
    ("launcher", "tracker_access"): {"true"},
    ("launcher", "usage_cli"): {"own", "all"},
    ("launcher", "account"): {"*"},
    ("launcher", "profile_dir"): {"*"},
    ("launcher", "extra_flags"): {"<entries>"},
    ("antigravity", "mode"): {"accept-edits", "auto"},
    ("antigravity", "skip_permissions"): {"true"},
    ("antigravity", "terminal_sandbox"): {"false"},
    ("antigravity", "settings"): {"<entries>"},
    ("antigravity", "add_dir"): {"*"},
    ("claude", "permission_mode"): {"acceptEdits", "auto", "bypassPermissions"},
    ("claude", "allowed_tools"): {"*"},
    ("claude", "settings"): {"<entries>", "<drops-defaults>"},
    ("claude", "disallowed_tools"): {"<drops-defaults>"},
    ("claude", "add_dir"): {"*"},
    ("claude", "mcp_config"): {"*"},
    ("codex", "sandbox"): {"danger-full-access"},
    ("codex", "approval"): {"never"},
    ("codex", "access_mode"): {"agent", "agent-full-access"},
    ("codex", "profile"): {"*"},
    ("codex", "search"): {"true"},
    ("codex", "config"): {"<entries>"},
    ("codex", "add_dir"): {"*"},
    ("codex", "trust_cwd"): {"true"},
    ("copilot", "session_mode"): {"allow-all", "autopilot"},
    ("grok", "permission_mode"): {"acceptEdits", "auto", "bypassPermissions"},
    ("grok", "sandbox_profile"): {"*"},
    ("grok", "disallowed_tools"): {"<drops-defaults>"},
    ("muse", "approval_mode"): {"never"},
    ("muse", "session_mode"): {"allow-all"},
    ("muse", "approval_judge"): {"on"},
    ("muse", "permission_profile"): {"*"},
    ("muse", "disable_approval"): {"true"},
    ("muse", "disable_sandbox"): {"true"},
    ("muse", "sandbox_network"): {"enabled"},
    ("muse", "trust_cwd"): {"true"},
    ("opencode", "auto_approve"): {"true"},
    ("opencode", "permission"): {"<entries>", "<drops-defaults>"},
    ("pi", "tools"): {"<adds-to-defaults>"},
    ("pi", "exclude_tools"): {"<drops-defaults>"},
    ("pi", "trust_cwd"): {"true"},
}


def test_every_shipped_row_a_preset_can_set_is_judged():
    unjudged = sorted((row.harness or catalog.LAUNCHER, row.name) for row in every_row()
                      if row.settable and row.asks_less is None)
    assert unjudged == []


def test_the_marks_the_rules_name_are_held():
    for (harness, name), named in NAMED.items():
        row = (catalog.launcher() if harness == catalog.LAUNCHER
               else catalog.load(harness))[name]
        assert named <= set(catalog.marks(row)), (harness, name)
    # Every value that can do harm asks less too.
    for row in every_row():
        assert set(row.danger) <= set(catalog.marks(row)) or catalog.marks(row) == ("*",)


def test_what_reads_only_or_picks_a_model_asks_nothing_less_and_a_wide_grant_does():
    limit, listed = catalog.launcher()["tool_limit"], catalog.launcher()["tool_limit_list"]
    assert catalog.asks_less(limit, "read-only") == ()
    assert catalog.asks_less(listed, ["read", "search"]) == ()
    assert catalog.asks_less(listed, ["edit", "command:python"]) == ("edit", "command:python")
    for harness in catalog.HARNESSES:
        assert catalog.asks_less(catalog.load(harness)["model"], "some-model") == (), harness
    codex, claude = catalog.load("codex"), catalog.load("claude")
    assert catalog.asks_less(codex["config"], ["sandbox_workspace_write.network_access=true"],
                             harness="codex") == ("sandbox_workspace_write.network_access=true",)
    assert catalog.asks_less(codex["config"], ["model_reasoning_effort=high"],
                             harness="codex") == ()
    extra = catalog.launcher()[catalog.EXTRA]
    assert catalog.asks_less(extra, ["--add-dir", "/"], harness="claude") == ("--add-dir", "/")
    assert catalog.asks_less(extra, ["--verbose"], harness="claude") == ()
    assert catalog.asks_less(claude["settings"], '{"theme": "dark"}', harness="claude") == ()
    assert catalog.asks_less(claude["settings"], '{"hooks": {}}', harness="claude") == (
        "hooks",)
    assert catalog.asks_less(claude["permission_mode"], "dontAsk") == ()
    assert catalog.asks_less(claude["permission_mode"], "plan") == ()
    assert catalog.asks_less(claude["disallowed_tools"], [], base=["Bash"]) == ("without Bash",)


def test_settings_mark_three_keys_the_launch_takes_and_what_drops_your_defaults():
    claude = catalog.load("claude")["settings"]
    for text, key in (('{"apiKeyHelper": "/bin/key"}', "apiKeyHelper"),
                      ('{"env": {"X": "1"}}', "env"),
                      ('{"permissions": {"additionalDirectories": ["/x"]}}',
                       "permissions.additionalDirectories")):
        assert catalog.asks_less(claude, text, harness="claude") == (key,), text
        # What a launch accepts stays as it is: the launch's reading still finds no
        # posture key and nothing it can't judge in them.
        read = catalog.read_settings("claude", {"settings": text}, cwd=None)
        assert (read.posture, read.unjudged) == ((), ()), text
    assert "apiKeyHelper" not in catalog.harmless_entries(claude)
    assert "theme" in catalog.harmless_entries(claude)
    # Settings in place of your defaults' lose what those held back.
    held = ('{"permissions": {"deny": ["Bash"], "ask": ["WebFetch"], '
            '"defaultMode": "default"}, "sandbox": {"enabled": true}}')
    assert catalog.asks_less(claude, '{"theme": "dark"}', harness="claude", base=held) == (
        "without permissions.ask WebFetch", "without permissions.deny Bash",
        "without permissions.defaultMode default", 'without sandbox {"enabled": true}')
    kept = ('{"theme": "dark", "permissions": {"deny": ["Bash", "Edit"], "ask": ["WebFetch"], '
            '"defaultMode": "default"}, "sandbox": {"enabled": true}}')
    assert catalog.asks_less(claude, kept, harness="claude", base=held) == (
        "permissions.deny", "permissions.defaultMode", "permissions.ask", "sandbox")
    assert catalog.asks_less(claude, '{"theme": "dark"}', harness="claude",
                             base="defaults.json") == ("without defaults.json",)
    assert catalog.mark_words(claude)[1] == (
        "settings that lose an ask or deny rule, a sandbox or a mode your defaults' settings "
        "hold")


def test_an_opencode_permission_is_judged_as_the_launch_reads_it():
    permission = catalog.load("opencode")["permission"]
    assert catalog.asks_less(permission, ["read=allow", 'edit="allow"', "bash = allow",
                                          "webfetch=ask", "grep = 'deny'"],
                             harness="opencode") == ("read=allow", 'edit="allow"',
                                                     "bash = allow")
    # A list in place of your defaults' loses each ask or deny entry it doesn't keep.
    base = ["read=deny", "bash=ask", "edit=allow"]
    assert catalog.asks_less(permission, ["bash=ask"], harness="opencode", base=base) == (
        "without read=deny",)
    assert catalog.asks_less(permission, ['read = "deny"', "bash=deny"], harness="opencode",
                             base=base) == ()
    assert catalog.asks_less(permission, ["read=ask", "bash=ask"], harness="opencode",
                             base=base) == ("without read=deny",)
    assert catalog.mark_words(permission) == (
        "an entry that allows, however it is spelled",
        "one that drops an ask or deny entry your defaults list")


#: Absolute on the system this file runs on. On Windows a path from the root takes
#: this drive; without one, a path row refuses the value.
WORK, OTHER, RULES, SEAT_FILE, BRIEF_FILE, HANDOFF_FILE = (
    os.path.abspath(path) for path in (
        "/work/webshop", "/work/other", "/notes/rules.md", "/notes/seat.md",
        "/notes/brief.md", "/notes/handoff.md"))


def test_a_file_the_launch_reads_for_the_session_or_an_old_inbox_asks_less():
    launcher = catalog.launcher()
    for name, value in (("inbox", "webshop"), ("instructions_file", SEAT_FILE),
                        ("brief_file", BRIEF_FILE), ("handoff", HANDOFF_FILE),
                        ("writing_skill", "writing")):
        assert catalog.asks_less(launcher[name], value) == (value,), name
    assert catalog.asks_less(catalog.load("opencode")["instruction_files"],
                             [RULES]) == (RULES,)


def test_what_your_defaults_took_away_or_bounded_is_given_back(monkeypatch):
    from moxi_launcher import presets

    skills = catalog.launcher()["skills"]
    assert catalog.asks_less(skills, ["writing"]) == ()
    assert catalog.asks_less(skills, ["writing", "deploy"], base=["writing"]) == ("deploy",)
    # No list in place of yours keeps every skill.
    assert catalog.asks_less(skills, [], base=["writing"]) == ("[]",)
    memory = catalog.load("grok")["memory"]
    assert catalog.asks_less(memory, value=True) == ()
    assert catalog.asks_less(memory, value=True, base=False) == ("true",)
    exit_rule = catalog.launcher()["headless_exit"]
    base = ["done", "after=2h"]

    def parse_exit(values, *, harness):
        after = [value.partition("=")[2] for value in values if value.startswith("after=")]
        return SimpleNamespace(after_s=int(after[0][:-1]) * (3600 if after[0][-1] == "h"
                                                             else 60) if after else None)

    monkeypatch.setattr(presets, "comms_api", lambda: SimpleNamespace(parse_exit=parse_exit))
    assert catalog.asks_less(exit_rule, ["done"], harness="codex", base=base) == (
        "without after=2h",)
    assert catalog.asks_less(exit_rule, ["done", "after=3h"], harness="codex",
                             base=base) == ("without after=2h",)
    assert catalog.asks_less(exit_rule, ["after=120m", "cold"], harness="codex",
                             base=base) == ()
    assert catalog.asks_less(exit_rule, ["after=1h"], harness="codex", base=base) == ()
    # Without comms to read the rule, each entry left out counts.
    monkeypatch.setattr(presets, "comms_api", lambda: None)
    assert catalog.asks_less(exit_rule, ["after=120m"], harness="codex", base=base) == (
        "without done", "without after=2h")


def test_a_self_relaunch_and_a_comms_binding_or_steering_ask_less():
    launcher = catalog.launcher()
    assert catalog.asks_less(launcher["recycle_at_limit"], "relaunch") == ("relaunch",)
    assert catalog.asks_less(launcher["recycle_at_limit"], "off") == ()
    assert catalog.asks_less(launcher["identity"], "reviewer") == ("reviewer",)
    assert catalog.asks_less(launcher["scope"], "webshop") == ("webshop",)
    steered = launcher["steered_by"]
    assert catalog.asks_less(steered, "anyone") == ("anyone",)
    assert catalog.asks_less(steered, "director") == ()
    assert catalog.asks_less(steered, "director", base="nobody") == ("director",)
    assert catalog.asks_less(steered, "nobody", base="nobody") == ()


def test_a_value_the_row_refuses_asks_less():
    launcher = catalog.launcher()
    assert catalog.asks_less(launcher["run_limit_s"], "soon") == ("soon",)
    assert catalog.asks_less(launcher["skills"], "writing") == ("writing",)
    assert catalog.asks_less(launcher["skills"], [1]) == ("[1]",)
    assert catalog.asks_less(catalog.load("opencode")["permission"], ["read"],
                             harness="opencode") == ("['read']",)


def test_a_start_dir_asks_less_by_the_callers_answer_about_it():
    launcher = catalog.launcher()
    cwd, project = launcher["cwd"], launcher["project"]
    here = WORK
    assert catalog.asks_less(cwd, here, cwd=here) == ()
    assert catalog.asks_less(cwd, here + "/", cwd=here) == ()
    # Another folder counts unless the caller finds no settings of the tool's own.
    assert catalog.asks_less(cwd, OTHER, cwd=here) == (OTHER,)
    assert catalog.asks_less(cwd, OTHER, cwd=here, start_dir_allows=True) == (OTHER,)
    assert catalog.asks_less(cwd, OTHER, cwd=here, start_dir_allows=False) == ()
    assert catalog.asks_less(project, "webshop") == ("webshop",)
    assert catalog.asks_less(project, "webshop", start_dir_allows=False) == ()
    assert catalog.mark_words(cwd) == (
        "a folder other than the one the launch takes anyway, where the tool has "
        "settings of its own in it or nobody can tell",)
    with pytest.raises(CatalogError, match="<folder>"):
        parse(ROW + 'asks_less = ["<folder>"]\n')


#: Plain presets like the ones the setup talks save: a name, inline instructions, a
#: model, the folder the launch takes anyway and a read-only limit.
PLAIN = (
    ("codex", {"name": "builder-1", "model": "gpt-5-codex"}),
    ("codex", {"name": "builder-2", "model": "gpt-5-codex"}),
    ("codex", {"name": "builder-3", "model": "gpt-5-codex"}),
    ("claude", {"name": "reviewer", "model": "sonnet"}),
)


def test_plain_presets_with_shipped_defaults_ask_nothing_less():
    here = WORK
    for harness, own in PLAIN:
        rows = {**{"harness": harness, "cwd": here, "tool_limit": "read-only",
                   "instructions": "Build what the person asks for."}, **own}
        launcher, tool = catalog.launcher(), catalog.load(harness)
        for name, value in rows.items():
            row = tool[name] if name in tool and tool[name].settable else launcher[name]
            assert catalog.asks_less(row, value, harness=harness, cwd=here) == (), (
                harness, name)


def _printed_rows(capsys) -> dict[str, dict[str, str]]:
    """`moxi launcher catalog`'s text: each row's line and facts line, by group and name."""
    assert cli.main(["catalog"]) == codes.OK
    out: dict[str, dict[str, str]] = {}
    group = name = None
    for line in capsys.readouterr().out.splitlines():
        if not line.startswith(" "):
            group = line
            out[group] = {}
        elif line.startswith("      ") and name is not None:
            out[group][name] += "\n" + line
        elif line.startswith("  ") and not line.startswith("   "):
            name = line.split()[0]
            out[group][name] = line
    return out


def test_every_mark_and_every_danger_value_is_in_the_printed_text(capsys):
    printed = _printed_rows(capsys)
    for group in (catalog.LAUNCHER, *catalog.HARNESSES):
        rows = catalog.launcher() if group == catalog.LAUNCHER else catalog.load(group)
        for row in rows:
            if not row.settable:
                continue
            entry = printed[group][row.name]
            words = catalog.mark_words(row)
            if not words:
                assert "can do harm" not in entry, (group, row.name)
                continue
            said = entry.split("can do harm, asks less: ")[1]
            for word in words:
                assert word in said, (group, row.name, word)
            for mark in catalog.marks(row):
                if not mark.startswith("<"):
                    assert mark.strip("*") in said or mark == "*", (group, row.name, mark)
            for value in row.danger:
                assert value in said, (group, row.name, value)
