"""The flag catalogs: the shipped files load and hold the rows, each mode spells its rows,
the modes rule, the generated parser, pass-through refusals and the `--help` diff."""

from __future__ import annotations

import json
import os
import tomllib
import tracemalloc
from pathlib import Path

import pytest

from moxi.config import Key
from moxi.paths import Layout

from moxi_launcher import catalog, queue
from moxi_launcher.catalog import (BadValue, CatalogError, NeedsModule, NotTaken, Owned,
                                   Spelling)


def everything(module: str) -> bool:
    return True


def nothing(module: str) -> bool:
    return False


# -- the shipped catalogs --------------------------------------------------------------

CLAUDE_ROWS = {"model", "effort", "agent", "tools", "allowed_tools", "disallowed_tools",
               "permission_mode", "add_dir", "remote_control", "native_name",
               "mcp_config", "session_id", "append_system_prompt_file", "plugin_dir",
               "resume", "max_budget_usd", "settings", "strict_mcp_config"}
CODEX_ROWS = {"model", "sandbox", "approval", "access_mode", "profile", "search",
              "add_dir", "config", "cwd", "model_auto_compact_token_limit",
              "model_context_window", "update_check", "skip_git_check", "trust_cwd"}
PI_ROWS = {"model", "thinking", "tools", "exclude_tools", "context_files", "skill_discovery",
           "prompt_templates", "mcp", "session_dir", "session_id", "trust_cwd"}
LAUNCHER_ROWS = {"harness", "cwd", "project", "scratch", "inbox", "account", "profile_dir",
                 "usage_state_home", "memory_snapshot", "memory_snapshot_sandboxed",
                 "memory_snapshot_session",
                 "identity", "scope",
                 "director", "takes_policy_directors", "steered_by", "comms_tools",
                 "instructions", "instructions_file", "brief", "brief_file", "handoff",
                 "handoff_to",
                 "posture", "target", "slot", "extra_flags", "name", "notes_dir", "warn_at",
                 "keep_warm", "recycle_on_expiry", "handoff_before_expiry",
                 "recycle_at_limit", "limit_at",
                 "stop_at", "headless_exit", "subconscious", "subconscious_route",
                 "lead_fleet", "tool_limit", "tool_limit_list", "tracker_access", "usage_cli",
                 "run_limit_s", "run_limit_calls", "skills", "hand_in_root",
                 "start_text_off", "stop_at_commit", "writing_skill"}


def test_each_shipped_catalog_holds_exactly_its_rows():
    assert set(catalog.load("claude").rows) == CLAUDE_ROWS
    assert set(catalog.load("codex").rows) == CODEX_ROWS
    assert set(catalog.load("pi").rows) == PI_ROWS
    assert set(catalog.launcher().rows) == LAUNCHER_ROWS


def test_writing_skill_flag_takes_a_name_or_path():
    got = catalog.parse(["--writing-skill", "write-as-anna"], "claude", available=everything)
    assert got.values["writing_skill"] == "write-as-anna"


def test_grok_lists_add_dir_in_help_but_does_not_offer_the_row():
    assert catalog.row("grok", "add_dir") is None
    assert "--add-dir" in {flag for help_ in catalog.load("grok").helps
                           for flag in help_.others}
    assert queue.harness_can("grok", {"add_dir": ["/work"]}, "headless") == (
        "add_dir", "grok takes no add_dir")


#: What a fork does with each shipped row: the rows that shape the request are copied,
#: the rows about who the session is, its first turn and its life are dropped, and the
#: rows the launcher composes for each launch are its own.
FORK_DROPPED = {"identity", "scope", "director", "takes_policy_directors", "steered_by",
                "posture",
                "instructions", "instructions_file", "brief", "brief_file", "handoff",
                "handoff_to",
                "keep_warm", "recycle_on_expiry", "handoff_before_expiry",
                "recycle_at_limit", "limit_at", "warn_at",
                "headless_exit", "name", "native_name", "remote_control", "notes_dir",
                "subconscious", "stop_at", "subconscious_route", "lead_fleet", "title",
                "hand_in_root", "stop_at_commit", "memory_snapshot_session"}
FORK_OWN = {("launcher", "target"), ("launcher", "slot"), ("claude", "session_id"),
            ("launcher", "tracker_access"),
            ("claude", "resume"), ("claude", "plugin_dir"),
            ("claude", "append_system_prompt_file"), ("pi", "session_id")}


@pytest.mark.parametrize("harness", [catalog.LAUNCHER, *catalog.HARNESSES])
def test_every_shipped_row_has_its_fork_class(harness):
    rows = catalog.launcher() if harness == catalog.LAUNCHER else catalog.load(harness)
    for row in rows:
        want = ("own" if (harness, row.name) in FORK_OWN
                else "drop" if row.name in FORK_DROPPED else "copy")
        assert row.fork == want, (harness, row.name)


def test_an_unknown_harness_has_no_catalog():
    with pytest.raises(ValueError, match="kilo"):
        catalog.load("kilo")


def test_every_harness_row_composes_only_in_its_harness_modes():
    for harness, modes in catalog.MODES.items():
        for row in catalog.load(harness):
            assert row.harness == harness
            assert row.modes and set(row.modes) <= set(modes), row.name


def test_launcher_rows_have_no_flag_and_no_modes():
    for row in catalog.launcher():
        assert row.harness is None and row.flag is None and not row.modes


@pytest.mark.parametrize(("harness", "name", "default"), [
    ("claude", "permission_mode", "default"),
    ("claude", "allowed_tools", []),
    ("claude", "disallowed_tools", []),
    ("claude", "settings", ""),
    ("codex", "sandbox", "workspace-write"),
    ("codex", "approval", "on-request"),
    ("codex", "access_mode", "agent"),
    ("codex", "profile", ""),
    ("grok", "permission_mode", "default"),
    ("grok", "sandbox_profile", ""),
    ("muse", "approval_mode", "on-request"),
    ("muse", "permission_profile", ""),
    ("muse", "disable_approval", False),
    ("muse", "disable_sandbox", False),
    ("muse", "sandbox_network", "proxy-only"),
    ("antigravity", "mode", ""),
    ("antigravity", "settings", ""),
    ("antigravity", "terminal_sandbox", False),
    ("antigravity", "skip_permissions", False),
    ("opencode", "auto_approve", False),
    ("opencode", "permission", []),
])
def test_the_posture_rows_and_their_shipped_defaults(harness, name, default):
    row = catalog.load(harness)[name]
    assert row.posture and row.default == default


def test_only_the_posture_rows_are_posture():
    posture = {(r.harness, r.name) for h in catalog.HARNESSES for r in catalog.load(h)
               if r.posture}
    assert posture == {("claude", "permission_mode"), ("claude", "allowed_tools"),
                       ("claude", "disallowed_tools"), ("claude", "settings"),
                       ("codex", "sandbox"), ("codex", "profile"),
                       ("codex", "approval"), ("codex", "access_mode"),
                       ("copilot", "session_mode"),
                       ("grok", "permission_mode"),
                       ("grok", "sandbox_profile"), ("muse", "session_mode"),
                       ("muse", "approval_mode"), ("muse", "approval_judge"),
                       ("muse", "permission_profile"), ("muse", "disable_approval"),
                       ("muse", "disable_sandbox"), ("muse", "sandbox_network"),
                       ("antigravity", "mode"), ("antigravity", "settings"),
                       ("antigravity", "terminal_sandbox"),
                       ("antigravity", "skip_permissions"),
                       ("opencode", "auto_approve"), ("opencode", "permission")}


def test_the_owned_rows():
    owned = {(r.harness, r.name) for h in catalog.HARNESSES for r in catalog.load(h)
             if r.owned}
    assert owned == {("claude", "session_id"), ("claude", "append_system_prompt_file"),
                     ("claude", "plugin_dir"), ("claude", "resume"), ("codex", "cwd"),
                     ("codex", "model_auto_compact_token_limit"),
                     ("codex", "model_context_window"),
                     ("codex", "update_check"), ("codex", "skip_git_check"),
                     ("grok", "cwd"), ("opencode", "cwd"), ("pi", "session_id")}


def test_remote_control_is_interactive_only_and_every_other_claude_row_prints_too():
    only = {"remote_control": {"interactive"}, "max_budget_usd": {"print"}}
    for row in catalog.load("claude"):
        expected = only.get(row.name, {"interactive", "print"})
        assert set(row.modes) == expected, row.name


def test_the_appended_prompt_file_is_hidden():
    assert catalog.load("claude")["append_system_prompt_file"].hidden


@pytest.mark.parametrize(("name", "requires"), [("director", "comms"),
                                                ("takes_policy_directors", "comms"),
                                                ("steered_by", "comms"),
                                                ("comms_tools", "comms"),
                                                ("slot", "slots"),
                                                ("notes_dir", "notes"),
                                                ("warn_at", "usage"),
                                                ("usage_state_home", "usage"),
                                                ("memory_snapshot", "memory"),
                                                ("memory_snapshot_sandboxed", "memory"),

                                                ("memory_snapshot_session", "memory")])
def test_the_launcher_rows_that_need_a_module(name, requires):
    assert catalog.launcher()[name].requires == requires


def test_a_row_reads_as_a_config_key():
    key = catalog.load("claude")["permission_mode"].key
    assert isinstance(key, Key)
    assert key.type == "enum" and key.default == "default" and key.read == "use"
    assert "bypassPermissions" in key.values
    assert catalog.launcher()["slot"].key.needs == "slots"


def test_the_profile_row_is_offered_only_for_a_harness_that_publishes_its_variable():
    row = catalog.launcher()["profile_dir"]
    assert row.offered(everything)
    assert row.offered(everything, "claude")
    why = row.unoffered(everything, "muse")
    assert why is not None and "muse" in why[0] and "profile variable" in why[0]


def test_usage_state_home_is_not_offered_without_usage_interface_7(monkeypatch):
    from types import SimpleNamespace

    from moxi import modules

    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=False, api=None) if name == "usage" and kw.get("interface") == 7
        else real(name, **kw)))
    row = catalog.launcher()["usage_state_home"]
    assert not row.offered(everything)
    assert not row.offered(everything, "claude")
    why = row.unoffered(everything, "claude")
    assert why is not None and "usage" in why[0] and "state-home" in why[0]
    assert "usage_state_home" not in catalog.offered("claude", everything)


def test_the_account_and_two_root_flags_are_optional(tmp_path):
    usage_dir = tmp_path / "usage"
    parsed = catalog.parse(["--account", "work", "--profile-dir", "~/private",
                            "--usage-state-home", str(usage_dir)],
                           "claude", available=everything)
    assert parsed.values == {"account": "work",
                             "profile_dir": str(Path("~/private").expanduser()),
                             "usage_state_home": str(usage_dir)}
    assert catalog.launcher()["account"].default == ""
    for name in ("profile_dir", "usage_state_home"):
        row = catalog.launcher()[name]
        assert row.default == "" and row.fork == "copy"
        with pytest.raises(BadValue, match="relative path"):
            row.check("relative")


def _memory(monkeypatch, api):
    """memory as `modules.load` gives it at interface 5: `api`, or not loadable at it."""
    from types import SimpleNamespace

    from moxi import modules

    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=api is not None, api=api, state="present", reason="")
        if name == "memory" else real(name, **kw)))


def test_the_memory_snapshot_row_is_an_empty_string_copied_by_a_fork():
    row = catalog.launcher()["memory_snapshot"]
    assert (row.type, row.default, row.fork) == ("string", "", "copy")
    assert (row.group, row.sub, row.label) == ("config", "Roots", "Memory snapshot")
    assert row.condition == "memory-snapshot" and row.option == "--memory-snapshot"


def test_the_memory_snapshot_row_is_refused_without_memory():
    row = catalog.launcher()["memory_snapshot"]
    why = row.unoffered(lambda module: module != "memory", "claude")
    assert why is not None and why[0] == "memory_snapshot needs memory"
    with pytest.raises(NeedsModule, match="memory"):
        catalog.parse(["--memory-snapshot", "p5"], "claude",
                      available=lambda module: module != "memory")


def test_the_memory_snapshot_row_is_not_offered_by_a_memory_without_the_seat(
        monkeypatch):
    from types import SimpleNamespace

    _memory(monkeypatch, None)
    row = catalog.launcher()["memory_snapshot"]
    why = row.unoffered(everything, "claude")
    assert why is not None and "newer memory" in why[0] and "seat" in why[0]
    assert "memory_snapshot" not in catalog.offered("claude", everything)
    _memory(monkeypatch, SimpleNamespace(SNAPSHOT_ENV="MOXI_MEMORY_SNAPSHOT"))
    assert not row.offered(everything, "claude")


def test_the_memory_snapshot_row_is_offered_by_a_memory_with_the_seat(monkeypatch):
    from types import SimpleNamespace

    _memory(monkeypatch, SimpleNamespace(snapshot_plan=lambda *a, **k: None,
                                         SNAPSHOT_ENV="MOXI_MEMORY_SNAPSHOT"))
    row = catalog.launcher()["memory_snapshot"]
    assert row.offered(everything, "claude") and row.offered(everything, "codex")
    parsed = catalog.parse(["--memory-snapshot", "p5"], "claude", available=everything)
    assert parsed.values == {"memory_snapshot": "p5"}
    assert catalog.forked("claude", {"harness": "claude", "cwd": "/work",
                                     "memory_snapshot": "p5"})["memory_snapshot"] == "p5"
    assert not row.offered(everything, "grok")


def test_the_memory_snapshot_session_row_is_an_empty_string_dropped_by_a_fork():
    row = catalog.launcher()["memory_snapshot_session"]
    assert (row.type, row.default, row.fork) == ("string", "", "drop")
    assert (row.group, row.sub, row.label) == ("config", "Roots", "Memory snapshot session")
    assert (row.requires, row.condition, row.offered_with) == (
        "memory", "memory-snapshot", "memory_snapshot")
    assert row.option == "--memory-snapshot-session"
    assert catalog.forked("claude", {"harness": "claude", "cwd": "/work",
                                     "memory_snapshot": "p5",
                                     "memory_snapshot_session": "s1"}
                          )["memory_snapshot_session"] == ""


def test_the_memory_snapshot_session_row_needs_memory_snapshot(monkeypatch):
    from types import SimpleNamespace

    _memory(monkeypatch, SimpleNamespace(snapshot_plan=lambda *a, **k: None,
                                         SNAPSHOT_ENV="MOXI_MEMORY_SNAPSHOT"))
    with pytest.raises(NeedsModule) as caught:
        catalog.refuse_values("claude", {"memory_snapshot": "",
                                         "memory_snapshot_session": "s1"},
                              chosen=["memory_snapshot_session"], available=everything)
    assert caught.value.problem == "memory_snapshot_session needs memory_snapshot"
    assert "set memory_snapshot too" in caught.value.hint
    catalog.refuse_values("claude", {"memory_snapshot": "p5", "memory_snapshot_session": "s1"},
                          chosen=["memory_snapshot", "memory_snapshot_session"],
                          available=everything)


# -- spellings per mode ---------------------------------------------------------------

# Codex, as the design's table spells each row in each mode (the host's sandbox as
# turns' host grammar takes it). None: the mode does not take the row.
CODEX_SPELLINGS = {
    "model": ("-m", "-m", "--model"),
    "sandbox": ("-s", "-s", "--sandbox"),
    "approval": ("-a", None, None),
    "profile": ("-p", "-p", None),
    "search": ("--search", None, "--option"),
    "add_dir": ("--add-dir", "--add-dir", "--option"),
    "config": ("-c", "-c", "--option"),
    "model_auto_compact_token_limit": ("-c", "-c", "--option"),
    "model_context_window": ("-c", "-c", "--option"),
    "cwd": ("-C", "-C", "--cwd"),
    "update_check": ("-c", "-c", "--option"),
    "skip_git_check": (None, "--skip-git-repo-check", None),
    "trust_cwd": ("-c", "-c", "--option"),
}


@pytest.mark.parametrize("name", sorted(CODEX_SPELLINGS))
def test_each_codex_row_is_spelled_per_mode(name):
    row = catalog.load("codex")[name]
    for mode, flag in zip(("interactive", "exec", "host"), CODEX_SPELLINGS[name]):
        spelled = row.modes.get(mode)
        assert (spelled.flag if spelled else None) == flag, mode


TOKENS = [
    ("codex", "model", "interactive", "o3", ["-m", "o3"]),
    ("codex", "model", "host", "o3", ["--model", "o3"]),
    ("codex", "sandbox", "host", "read-only", ["--sandbox", "read-only"]),
    ("codex", "add_dir", "exec", ["/a", "/b"], ["--add-dir", "/a", "--add-dir", "/b"]),
    ("codex", "add_dir", "host", ["/a", "/b"],
     ["--option", 'sandbox_workspace_write.writable_roots=["/a", "/b"]']),
    ("codex", "config", "interactive", ["a=1", "b=2"], ["-c", "a=1", "-c", "b=2"]),
    ("codex", "config", "host", ["a=1"], ["--option", "a=1"]),
    ("codex", "model_context_window", "interactive", 872000,
     ["-c", "model_context_window=872000"]),
    ("codex", "model_auto_compact_token_limit", "host", 10000000,
     ["--option", "model_auto_compact_token_limit=10000000"]),
    ("codex", "update_check", "interactive", True,
     ["-c", "check_for_update_on_startup=false"]),
    ("codex", "update_check", "host", True,
     ["--option", "check_for_update_on_startup=false"]),
    ("codex", "skip_git_check", "exec", True, ["--skip-git-repo-check"]),
    ("codex", "skip_git_check", "exec", False, []),
    ("codex", "search", "interactive", True, ["--search"]),
    ("codex", "search", "host", True, ["--option", 'web_search="live"']),
    ("codex", "search", "host", False, []),
    ("claude", "tools", "print", ["Bash", "Edit"], ["--tools", "Bash,Edit"]),
    ("claude", "allowed_tools", "interactive", ["Bash(git *)", "Edit"],
     ["--allowedTools", "Bash(git *)", "--allowedTools", "Edit"]),
    ("claude", "add_dir", "interactive", ["/x"], ["--add-dir", "/x"]),
    ("claude", "remote_control", "interactive", True, ["--remote-control"]),
    ("claude", "remote_control", "interactive", "laptop", ["--remote-control=laptop"]),
    ("claude", "remote_control", "interactive", False, []),
    ("claude", "native_name", "print", "planner", ["-n", "planner"]),
    ("claude", "permission_mode", "interactive", "plan", ["--permission-mode", "plan"]),
    ("claude", "settings", "print", "/x/settings.json",
     ["--settings", "/x/settings.json"]),
    ("claude", "strict_mcp_config", "interactive", True, ["--strict-mcp-config"]),
    ("claude", "model", "interactive", "", []),
    ("grok", "disallowed_tools", "single", ["bash", "edit"],
     ["--disallowed-tools", "bash,edit"]),
    ("grok", "disallowed_tools", "interactive", [], []),
    ("grok", "minimal", "interactive", True, ["--minimal"]),
    ("grok", "memory", "single", False, ["--no-memory"]),
    ("grok", "memory", "single", True, []),
    ("muse", "config", "exec", ["a=1", "b=\"x\""], ["-c", "a=1", "-c", "b=\"x\""]),
    ("muse", "config", "interactive", ["a=1"], ["-c", "a=1"]),
    ("antigravity", "settings", "interactive", '{"a": 1}', ["--settings", '{"a": 1}']),
    ("antigravity", "settings", "interactive", "", []),
]


@pytest.mark.parametrize(("harness", "name", "mode", "value", "tokens"), TOKENS,
                         ids=[f"{h}-{n}-{m}-{v}" for h, n, m, v, _ in TOKENS])
def test_a_row_spells_its_value_in_a_mode(harness, name, mode, value, tokens):
    assert catalog.load(harness)[name].tokens(mode, value) == tokens


def test_the_trust_override_names_the_launch_dir_as_a_toml_key():
    # codex -c splits its key at every dot, so the directory goes as the key of an
    # inline table, the value of the one-part key `projects`.
    row = catalog.load("codex")["trust_cwd"]
    assert row.tokens("interactive", value=True, cwd="/users/me/my.repo") == [
        "-c", 'projects={"/users/me/my.repo"={trust_level="trusted"}}']
    assert row.tokens("host", value=True, cwd='/a"b') == [
        "--option", 'projects."/a\\"b".trust_level="trusted"']
    assert row.tokens("exec", value=True, cwd="/{value}") == [
        "-c", 'projects={"/{value}"={trust_level="trusted"}}']
    word = row.tokens("exec", value=True, cwd='/a"b.c d')[1]
    key, _, value = word.partition("=")
    assert key == "projects"
    assert tomllib.loads(f"v = {value}")["v"] == {'/a"b.c d': {"trust_level": "trusted"}}
    # TOML wants DEL escaped in a string, which a JSON string leaves bare.
    word = row.tokens("host", value=True, cwd="/a\x7fb.c")[1]
    assert tomllib.loads(word)["projects"] == {"/a\x7fb.c": {"trust_level": "trusted"}}
    with pytest.raises(ValueError, match="directory"):
        row.tokens("exec", value=True)


def test_a_mode_that_does_not_take_the_row_has_no_tokens():
    with pytest.raises(KeyError):
        catalog.load("codex")["approval"].tokens("exec", "never")


def test_an_optional_value_never_leaves_a_bare_token_after_its_flag():
    row = catalog.load("claude")["remote_control"]
    for value in (True, "laptop"):
        tokens = row.tokens("interactive", value)
        assert len(tokens) == 1 and tokens[0].startswith("--remote-control")


# -- values ---------------------------------------------------------------------------

def test_check_types_and_enum_values():
    claude = catalog.load("claude")
    assert claude["permission_mode"].check("plan") == "plan"
    with pytest.raises(BadValue, match="cannot be 'yolo'") as raised:
        claude["permission_mode"].check("yolo")
    assert "bypassPermissions" in raised.value.hint
    with pytest.raises(BadValue, match="not a list"):
        claude["tools"].check("Bash")
    with pytest.raises(BadValue, match="item 2"):
        claude["tools"].check(["Bash", 3])
    assert claude["remote_control"].check(value=True) is True
    assert claude["remote_control"].check("phone") == "phone"
    with pytest.raises(BadValue, match="or true"):
        claude["remote_control"].check(3)


def test_a_string_rows_values_are_suggestions():
    assert catalog.load("claude")["model"].check("claude-opus-9") == "claude-opus-9"


def test_a_path_expands_home_and_must_be_absolute(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # what `~` reads on Windows
    row = catalog.launcher()["brief_file"]
    assert row.check("~/brief.md") == str(tmp_path / "brief.md")
    assert row.check("") is None
    with pytest.raises(BadValue, match="relative path"):
        row.check("brief.md")
    assert catalog.load("codex")["add_dir"].check(["~/x"]) == [str(tmp_path / "x")]


def test_is_set():
    assert not any(map(catalog.is_set, (None, "", False, [], {})))
    assert all(map(catalog.is_set, ("x", True, 0, ["a"])))


# -- the modes rule ---------------------------------------------------------------------

def test_a_default_the_mode_cannot_carry_is_left_out_and_named():
    values = {"sandbox": "workspace-write", "approval": "on-request", "model": "o3"}
    fit = catalog.fit("codex", "exec", values)
    assert dict(fit.applied) == {"sandbox": "workspace-write", "model": "o3"}
    assert fit.not_applied == ("approval",)


def test_the_shipped_approval_default_never_reaches_exec_or_the_host():
    values = {"sandbox": "workspace-write", "approval": "on-request"}
    for mode in ("exec", "host"):
        fit = catalog.fit("codex", mode, values)
        assert "approval" not in fit.applied and fit.not_applied == ("approval",)
    assert catalog.fit("codex", "interactive", values).applied["approval"] == "on-request"


@pytest.mark.parametrize(("harness", "mode", "name", "value", "said"), [
    ("codex", "exec", "approval", "never", "approval is not taken by codex exec"),
    ("codex", "host", "approval", "never", "approval is not taken by turns' Codex host"),
    ("codex", "host", "profile", "work", "profile is not taken by turns' Codex host"),
    ("codex", "exec", "search", True, "search is not taken by codex exec"),
    ("claude", "print", "remote_control", True, "remote_control is not taken by claude -p"),
])
def test_a_chosen_value_the_mode_cannot_carry_is_refused(harness, mode, name, value, said):
    with pytest.raises(NotTaken) as raised:
        catalog.fit(harness, mode, {name: value}, chosen={name})
    assert str(raised.value.problem) == said
    assert raised.value.row == name and raised.value.mode == mode
    assert raised.value.code == "not-taken" and raised.value.exit_code == 3


def test_an_unset_row_is_neither_applied_nor_refused():
    fit = catalog.fit("codex", "exec", {"search": False, "profile": ""},
                      chosen={"search", "profile"})
    assert dict(fit.applied) == {} and fit.not_applied == ()


def test_launcher_rows_are_left_to_the_caller_but_codex_cwd_takes_the_launch_dir():
    fit = catalog.fit("codex", "host", {"cwd": "/work", "brief": "go", "target": "slot"},
                      chosen={"cwd", "brief", "target"})
    assert dict(fit.applied) == {"cwd": "/work"}


def test_fit_refuses_a_mode_the_harness_lacks():
    with pytest.raises(ValueError):
        catalog.fit("claude", "exec", {})


# -- the parser -------------------------------------------------------------------------

def test_the_parser_reads_typed_rows_and_leaves_the_rest_none():
    parsed = catalog.parse(["--model", "opus", "--permission-mode", "plan", "--scratch",
                            "--target", "headless"], "claude", available=everything)
    assert dict(parsed.values) == {"model": "opus", "permission_mode": "plan",
                                   "scratch": True, "target": "headless"}
    assert parsed.unknown == () and parsed.extra == () and parsed.warning is None


@pytest.mark.parametrize("harness", catalog.HARNESSES)
def test_a_percent_sign_in_a_rows_text_reaches_the_flags_help_as_written(harness):
    parser = catalog.build_parser(harness, available=everything)
    shown = " ".join(parser.format_help().split())
    offered = harness not in ("antigravity", "grok", "muse")
    assert ("--warn-at" in shown) is offered
    assert ("such as 30%, or off" in shown) is offered


def test_a_bool_row_can_be_turned_off_over_a_preset():
    parsed = catalog.parse(["--no-trust-cwd"], "codex", available=everything)
    assert dict(parsed.values) == {"trust_cwd": False}


def test_repeatable_and_variadic_rows_collect_their_items():
    parsed = catalog.parse(["--director", "a", "--director", "b", "--tools", "Bash",
                            "Edit", "--tools", "Read"], "claude", available=everything)
    assert parsed.values["director"] == ["a", "b"]
    assert parsed.values["tools"] == ["Bash", "Edit", "Read"]


def test_an_optional_value_row_takes_a_value_or_none():
    bare = catalog.parse(["--remote-control"], "claude", available=everything)
    named = catalog.parse(["--remote-control", "phone"], "claude", available=everything)
    assert bare.values["remote_control"] is True
    assert named.values["remote_control"] == "phone"


def test_a_typed_relative_path_is_read_against_this_dir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    parsed = catalog.parse(["--cwd", "sub", "--add-dir", "../x"], "codex",
                           available=everything)
    assert parsed.values["cwd"] == str(tmp_path / "sub")
    assert parsed.values["add_dir"] == [str(tmp_path.parent / "x")]


def test_an_unknown_flag_passes_with_one_warning_and_goes_last():
    parsed = catalog.parse(["--fallback-model", "sonnet", "--model", "opus", "--verbose",
                            "--", "--debug", "hooks"], "claude", available=everything)
    assert dict(parsed.values) == {"model": "opus"}
    assert parsed.unknown == ("--fallback-model", "sonnet", "--verbose")
    assert parsed.extra == ("--fallback-model", "sonnet", "--verbose", "--debug", "hooks")
    assert parsed.warning.count("\n") == 0
    assert parsed.warning.endswith("--fallback-model sonnet --verbose")


def test_nothing_is_abbreviated():
    parsed = catalog.parse(["--mod", "opus"], "claude", available=everything)
    assert parsed.values == {} and parsed.unknown == ("--mod", "opus")


def test_a_bad_typed_value_is_refused_not_exited():
    with pytest.raises(BadValue, match="invalid choice") as raised:
        catalog.parse(["--sandbox", "wide-open"], "codex", available=everything)
    assert raised.value.exit_code == 2


def test_another_harnesss_rows_are_not_offered():
    parsed = catalog.parse(["--sandbox", "read-only"], "claude", available=everything)
    assert parsed.values == {} and parsed.unknown == ("--sandbox", "read-only")


def test_owned_rows_are_never_offered():
    parser = catalog.build_parser("claude", available=everything)
    options = {opt for action in parser._actions for opt in action.option_strings}
    assert "--session-id" not in options and "--resume" not in options
    assert "--extra-flags" not in options
    assert {"--model", "--harness", "--brief-file", "--no-scratch"} <= options


def test_a_row_whose_module_is_absent_is_not_offered():
    with_slots = catalog.parse(["--slot", "3"], "claude", available=everything)
    assert with_slots.values["slot"] == "3"
    parser = catalog.build_parser("claude", available=nothing)
    options = {opt for action in parser._actions for opt in action.option_strings}
    assert not {"--slot", "--director", "--notes-dir", "--warn-at"} & options
    with pytest.raises(NeedsModule, match="slot needs slots") as raised:
        catalog.parse(["--slot", "3"], "claude", available=nothing)
    assert "moxi-slots" in raised.value.hint


def test_offered_is_the_launcher_rows_then_the_harnesss_settable_ones():
    rows = catalog.offered("codex", available=nothing)
    assert not {"model_auto_compact_token_limit", "model_context_window", "slot",
                "update_check"} & set(rows)
    assert "extra_flags" in rows
    assert rows["cwd"].harness is None
    assert {"sandbox", "approval", "harness", "brief"} <= set(rows)


def test_row_finds_the_launcher_row_first():
    assert catalog.row("codex", "cwd").harness is None
    assert catalog.row("codex", "sandbox").harness == "codex"
    assert catalog.row("claude", "sandbox") is None


def test_typed_harness_reads_only_before_the_tail():
    assert catalog.typed_harness(["--model", "o3", "--harness", "codex"]) == "codex"
    assert catalog.typed_harness(["--model", "o3"]) is None
    assert catalog.typed_harness(["--", "--harness", "codex"]) is None


# -- pass-through refusals ----------------------------------------------------------------

def test_each_pass_through_catalog_has_an_evidence_table():
    assert set(catalog.PASSTHROUGH_FLAG_CLASSES) == {
        harness for harness in catalog.HARNESSES if catalog.passes_on(harness)
    }
    assert catalog.PASSTHROUGH_FLAG_CLASSES["copilot"] == {}
    assert catalog.PASSTHROUGH_FLAG_CLASSES["pi"] == {}
    for table in catalog.PASSTHROUGH_FLAG_CLASSES.values():
        assert list(table) == sorted(table)
        assert set(table.values()) <= {"none", "one", "optional", "prompt", "several"}


@pytest.mark.parametrize(("harness", "tokens", "mode", "issues"), [
    ("claude", ["--verbose"], None, ()),
    ("claude", ["--verbose=yes"], None,
     (catalog.PassthroughIssue(0, 1, "unclear", "--verbose=yes", "--verbose"),)),
    ("claude", ["--model", "opus"], None, ()),
    ("claude", ["--model=opus"], None, ()),
    ("claude", ["--model", "--verbose"], None, ()),
    ("claude", ["--tools=Bash,Edit"], None, ()),
    ("claude", ["--tools", "Bash", "Edit"], None,
     (catalog.PassthroughIssue(0, 3, "unclear", "Bash", "--tools"),)),
    ("claude", ["--debug=hooks"], None, ()),
    ("claude", ["--debug", "hooks"], None,
     (catalog.PassthroughIssue(0, 2, "unclear", "hooks", "--debug"),)),
    ("grok", ["--single"], None,
     (catalog.PassthroughIssue(0, 1, "prompt", "--single", "--single"),)),
    ("grok", ["--single", "hello"], None,
     (catalog.PassthroughIssue(0, 2, "prompt", "--single", "--single"),)),
    ("grok", ["--single=hello"], None,
     (catalog.PassthroughIssue(0, 1, "prompt", "--single=hello", "--single"),)),
    ("muse", ["--prompt-file", "task.md"], None,
     (catalog.PassthroughIssue(0, 2, "prompt", "--prompt-file", "--prompt-file"),)),
    ("opencode", ["--prompt=hello"], "interactive",
     (catalog.PassthroughIssue(0, 1, "prompt", "--prompt=hello", "--prompt"),)),
])
def test_the_walk_uses_each_value_class(harness, tokens, mode, issues):
    assert catalog.passthrough_issues(harness, tokens, mode) == issues


@pytest.mark.parametrize(("tokens", "issues"), [
    (["--new"], ()),
    (["--new=x"],
     (catalog.PassthroughIssue(0, 1, "unclear", "--new=x", "--new"),)),
    (["--new", "x", "y", "--verbose"],
     (catalog.PassthroughIssue(0, 3, "unclear", "x", "--new"),)),
    (["--new", "-x"], ()),
    (["hello", "", " white", "@file", "/path"], (
        catalog.PassthroughIssue(0, 1, "prompt", "hello"),
        catalog.PassthroughIssue(1, 2, "prompt", ""),
        catalog.PassthroughIssue(2, 3, "prompt", " white"),
        catalog.PassthroughIssue(3, 4, "prompt", "@file"),
        catalog.PassthroughIssue(4, 5, "prompt", "/path"),
    )),
    (["--", "hello", "--verbose"],
     (catalog.PassthroughIssue(0, 3, "separator", "--"),)),
])
def test_the_walk_keeps_unknown_boundaries(tokens, issues):
    assert catalog.passthrough_issues("claude", tokens) == issues


@pytest.mark.parametrize(("tokens", "issues"), [
    (["-hv"], ()),
    (["-pm"], (catalog.PassthroughIssue(0, 1, "unclear", "-pm", "-pm"),)),
    (["-xz"], ()),
    (["--no-pure"], ()),
    (["--no-print-logs"], ()),
    (["-p", "secret"], ()),
])
def test_the_walk_reads_groups_aliases_and_negation(tokens, issues):
    assert catalog.passthrough_issues("opencode", tokens, "run") == issues


def test_the_window_keeps_its_first_command_slot():
    assert catalog.passthrough_issues("opencode", ["run"], "interactive") == ()
    assert catalog.passthrough_issues("opencode", ["serve"], "interactive") == ()
    assert catalog.passthrough_issues("opencode", ["/work"], "interactive") == ()
    assert catalog.passthrough_issues("opencode", ["hello"], "run") == (
        catalog.PassthroughIssue(0, 1, "prompt", "hello"),
    )


def test_the_refusal_names_a_clean_bounded_word_and_its_source():
    word = "start\n" + "x" * 100
    with pytest.raises(catalog.PassedPrompt) as caught:
        catalog.refuse_passthrough("claude", [word], source="the page")
    assert caught.value.code == "passed-prompt"
    assert caught.value.row == catalog.EXTRA
    assert caught.value.source == "the page"
    assert "\n" not in caught.value.problem
    assert "x" * 75 in caught.value.problem
    assert "x" * 76 not in caught.value.problem
    assert caught.value.hint == "move the text from Extra flags to Brief"


def test_an_unclear_word_names_the_flag_and_attached_form():
    with pytest.raises(catalog.PassedPrompt) as caught:
        catalog.refuse_passthrough("claude", ["--new", "value"],
                                   source="preset seat.worker")
    assert caught.value.issue.reason == "unclear"
    assert "--new" in caught.value.problem and "preset seat.worker" in caught.value.problem
    assert "--new=VALUE" in caught.value.hint

@pytest.mark.parametrize(("harness", "tail", "row"), [
    ("claude", ["--session-id", "x"], "session_id"),
    ("claude", ["--resume", "x"], "resume"),
    ("claude", ["-r"], "resume"),
    ("claude", ["--append-system-prompt-file=/f"], "append_system_prompt_file"),
    ("claude", ["--plugin-dir", "/p"], "plugin_dir"),
    ("claude", ["--permission-mode", "bypassPermissions"], "permission_mode"),
    ("claude", ["--allowed-tools", "Bash"], "allowed_tools"),
    ("codex", ["-C", "/x"], "cwd"),
    ("codex", ["--cd=/x"], "cwd"),
    ("codex", ["--cwd", "/x"], "cwd"),
    ("codex", ["-c", "check_for_update_on_startup=true"], "update_check"),
    ("codex", ["-ccheck_for_update_on_startup=true"], "update_check"),
    ("codex", ["-c", "model_auto_compact_token_limit=1"],
     "model_auto_compact_token_limit"),
    ("codex", ["--option=model_context_window=1"], "model_context_window"),
    ("codex", ["--skip-git-repo-check"], "skip_git_check"),
    ("codex", ["--sandbox", "danger-full-access"], "sandbox"),
    ("codex", ["-a", "never"], "approval"),
])
def test_a_pass_through_flag_spelling_an_owned_or_posture_row_is_refused(harness, tail,
                                                                         row):
    with pytest.raises(Owned) as raised:
        catalog.parse(["--", *tail], harness, available=everything)
    assert raised.value.row == row and raised.value.exit_code == 3


def test_an_owned_refusal_names_the_row_and_a_posture_one_names_its_option():
    with pytest.raises(Owned) as owned:
        catalog.refuse_passthrough("claude", ["--session-id", "x"])
    assert "session_id" in str(owned.value) and "launcher sets itself" in str(owned.value)
    with pytest.raises(Owned) as posture:
        catalog.refuse_passthrough("codex", ["-s", "read-only"])
    assert "--sandbox" in posture.value.hint


@pytest.mark.parametrize("argv", [["--resume", "thread-1"], ["--", "--resume=thread-1"],
                                  ["--no-window"], ["--", "--options-file", "/o.json"],
                                  ["--", "--instructions-file", "/i.md"]])
def test_a_host_flag_no_launch_passes_on_is_refused(argv):
    with pytest.raises(catalog.HeldFlag) as raised:
        catalog.parse(argv, "codex", available=everything)
    token = next(t for t in argv if t != "--").partition("=")[0]
    assert raised.value.token == token and raised.value.code == "owned"
    assert raised.value.exit_code == 3
    assert raised.value.hint == catalog.HELD_FLAGS["codex"][token]


def test_the_launchers_own_instructions_file_is_still_taken_before_the_dashes():
    got = catalog.parse(["--instructions-file", "/i.md"], "codex", available=everything)
    # A typed path is read against this process's directory: on Windows, its drive.
    assert got.values["instructions_file"] == os.path.abspath("/i.md")


def test_refusing_the_git_check_skip_says_how_to_run_outside_a_git_repository():
    with pytest.raises(Owned) as raised:
        catalog.refuse_passthrough("codex", ["--skip-git-repo-check"], "exec")
    assert raised.value.row == "skip_git_check"
    assert "--scratch" in raised.value.hint and "git repository" in raised.value.hint
    # Every row a hint is kept for is an owned row of its harness.
    assert all(catalog.row(h, name).owned for h, name in catalog.OWNED_HINTS)


@pytest.mark.parametrize("argv", [["--", "--permissions", "dev"], ["--permissions=dev"]])
def test_a_flag_without_a_row_that_sets_a_posture_rows_value_is_refused(argv):
    with pytest.raises(catalog.PostureFlag) as raised:
        catalog.parse(argv, "codex", available=everything)
    assert raised.value.row == "sandbox" and raised.value.exit_code == 3
    assert raised.value.token == "--permissions" and raised.value.code == "owned"
    assert "where sandbox is taken" in raised.value.hint
    assert "set it with --sandbox" in raised.value.hint
    # Every flag, key and setting it names stands in for a posture row of its harness.
    for harness, flags in catalog.POSTURE_FLAGS.items():
        assert all(catalog.row(harness, row).posture for row in flags.values())
    for harness, (_, keys) in catalog.POSTURE_KEYS.items():
        assert all(catalog.row(harness, row).posture for row in keys.values())
    for harness, entries in catalog.POSTURE_SETTINGS.items():
        assert all(catalog.row(harness, row).posture for row in entries.values())


@pytest.mark.parametrize("harness, argv, row", [
    ("claude", ["--", "--dangerously-skip-permissions"], "permission_mode"),
    ("claude", ["--allow-dangerously-skip-permissions"], "permission_mode"),
    ("codex", ["--", "--dangerously-bypass-approvals-and-sandbox"], "sandbox"),
    ("codex", ["--approve-for-me"], "approval"),
    # Hidden aliases: Codex's --help never shows them.
    ("codex", ["--yolo"], "sandbox"),
    ("codex", ["--", "--yolo"], "sandbox"),
    ("codex", ["--not-so-yolo"], "approval"),
])
def test_a_flag_that_skips_or_hands_off_the_permission_checks_is_refused(harness, argv,
                                                                         row):
    with pytest.raises(catalog.PostureFlag) as raised:
        catalog.parse(argv, harness, available=everything)
    assert raised.value.row == row and raised.value.exit_code == 3
    assert raised.value.token == argv[-1]
    assert f"with --{row.replace('_', '-')} instead" in raised.value.hint


def test_with_the_mode_not_known_the_hint_names_where_the_row_is_taken():
    # Only plain codex takes approval, so the hint says where its option applies.
    with pytest.raises(catalog.PostureKey) as raised:
        catalog.parse(["--", "-c", "approval_policy=never"], "codex", available=everything)
    assert raised.value.hint == ("leave approval_policy out; where approval is taken "
                                 "(codex), set it with --approval instead, so the posture "
                                 "check sees it")
    with pytest.raises(catalog.PostureKey) as raised:
        catalog.parse(["--", "-c", "sandbox_mode=read-only"], "codex", available=everything)
    assert raised.value.hint == ("leave sandbox_mode out; where sandbox is taken "
                                 "(codex or codex exec or turns' Codex host), set it with "
                                 "--sandbox instead, so the posture check sees it")


@pytest.mark.parametrize("argv, key, row", [
    (["--", "-c", "sandbox_mode=danger-full-access"], "sandbox_mode", "sandbox"),
    (["--", "--config=approval_policy=never"], "approval_policy", "approval"),
    (["--", "--option", "sandbox_mode=read-only"], "sandbox_mode", "sandbox"),
])
def test_a_codex_config_override_passed_on_that_sets_a_posture_row_is_refused(argv, key,
                                                                               row):
    with pytest.raises(catalog.PostureKey) as raised:
        catalog.parse(argv, "codex", available=everything)
    assert (raised.value.row, raised.value.token) == (row, key)
    assert raised.value.exit_code == 3 and f"--{row}" in raised.value.hint
    # Another key passes, and so does a value that only names one.
    catalog.parse(["--", "-c", "model_reasoning_effort=high", "-c",
                   "notify=sandbox_mode"], "codex", available=everything)


@pytest.mark.parametrize("settings, entry, row", [
    ('{"permissions": {"defaultMode": "bypassPermissions"}}', "defaultMode",
     "permission_mode"),
    ('{"permissions": {"allow": ["Bash"]}}', "allow", "allowed_tools"),
    ('{"permissions": {"deny": ["Bash"]}}', "deny", "disallowed_tools"),
])
def test_claude_settings_json_that_sets_a_posture_row_is_refused(settings, entry, row):
    with pytest.raises(catalog.PostureKey) as raised:
        catalog.parse([f"--settings={settings}"], "claude", available=everything)
    assert (raised.value.row, raised.value.token) == (row, f"permissions.{entry}")
    with pytest.raises(catalog.PostureKey) as raised:
        catalog.parse(["--", "--settings", settings], "claude", available=everything)
    assert (raised.value.row, raised.value.token) == (row, f"permissions.{entry}")


@pytest.mark.parametrize("settings", [
    '{"env": {"A": "1"}}', '{"permissions": {"additionalDirectories": ["/a"]}}',
    '{"permissions": "x"}'])
def test_claude_settings_without_a_posture_entry_pass(settings):
    parsed = catalog.parse([f"--settings={settings}"], "claude", available=everything)
    assert parsed.values["settings"] == settings
    passed = catalog.parse(["--", "--settings", settings], "claude",
                           available=everything)
    assert passed.extra == ("--settings", settings)


def test_the_parser_leaves_a_settings_file_to_the_launch(tmp_path):
    given = tmp_path / "given.json"
    given.write_text('{"hooks": {}}', encoding="utf-8")
    passed = catalog.parse(["--", "--settings", str(given)], "claude",
                           available=everything)
    assert passed.extra == ("--settings", str(given))
    found = catalog.read_settings("claude", {"extra_flags": passed.extra},
                                  cwd=str(tmp_path))
    with pytest.raises(catalog.UnjudgedFlag):
        catalog.refuse_passthrough("claude", passed.extra, settings=found)
    catalog.refuse_passthrough("claude", passed.extra, settings=found, off_posture=True)


PI_HELD = {"--agent-dir", "--approve", "--continue", "--export", "--fork", "--mode",
           "--no-approve", "--no-extensions", "--no-session", "--resume", "--session", "-a",
           "-c", "-na", "-ne", "-r"}


def test_pis_held_flags_are_the_ones_its_help_lists_and_none_passes_on():
    held = catalog.HELD_FLAGS["pi"]
    assert set(held) == PI_HELD
    others = {flag for help_ in catalog.load("pi").helps for flag in help_.others}
    assert PI_HELD <= others
    for flag in ("--continue", "--resume", "--session", "-c", "-r"):
        assert "moxi launcher resume" in held[flag]
    assert "moxi launcher fork" in held["--fork"]
    for flag in sorted(PI_HELD):
        with pytest.raises(catalog.HeldFlag) as caught:
            catalog.parse(["--", flag], "pi", available=nothing)
        assert caught.value.token == flag and caught.value.hint == held[flag]
        assert "a flag of Pi" in caught.value.problem


def test_an_unknown_flag_before_the_tail_is_held_to_the_same_refusal():
    with pytest.raises(Owned):
        catalog.parse(["--session-id", "x"], "claude", available=everything)


@pytest.mark.parametrize(("harness", "tail"), [
    ("codex", ["-c", "model_reasoning_effort=high"]),
    ("codex", ["-c", 'projects."/x".trust_level="trusted"']),
    ("codex", ["--option", "x=1"]),
    ("claude", ["--verbose", "--model", "opus"]),
    ("claude", ["-c"]),
])
def test_other_pass_through_flags_pass(harness, tail):
    parsed = catalog.parse(["--", *tail], harness, available=everything)
    assert parsed.extra == tuple(tail)


# -- the catalog format --------------------------------------------------------------------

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

GOOD = """
[model]
type = "string"
default = ""
doc = "The model."
fork = "copy"
flag = "-m"
modes = ["interactive", "exec"]
"""


def parse_codex(text: str):
    return catalog.parse_text(text + META, harness="codex", source="test.toml")


def test_a_well_formed_catalog_parses():
    parsed = parse_codex(GOOD)
    assert parsed.checked == "1.0.0"
    assert parsed["model"].modes["exec"] == Spelling("-m")
    assert [h.name for h in parsed.helps] == ["codex", "exec", "acp"]


BAD_ROWS = [
    ('[x]\ntype = "string"\ndoc = "d"\nflag = "-x"\nmodes = ["exec"]\n', "lacks default"),
    ('[x]\ntype = "str"\ndefault = ""\ndoc = "d"\nflag = "-x"\nmodes = ["exec"]\n',
     "has type 'str'"),
    ('[x]\ntype = "string"\ndefault = ""\ndoc = "d"\nflag = "-x"\nmodes = ["exec"]\n'
     'color = "red"\n', "unknown field"),
    ('[x]\ntype = "string"\ndefault = ""\ndoc = "d"\nflag = "-x"\nmodes = ["print"]\n',
     "names mode 'print'"),
    ('[x]\ntype = "string"\ndefault = ""\ndoc = "d"\nmodes = ["exec"]\n', "no flag"),
    ('[x]\ntype = "string"\ndefault = ""\ndoc = "d"\nflag = "-x"\n', "has no modes"),
    ('[x]\ntype = "string"\ndefault = ""\ndoc = "d"\nflag = "x"\nmodes = ["exec"]\n',
     "not a flag"),
    ('[x]\ntype = "enum"\ndefault = "a"\ndoc = "d"\nflag = "-x"\nmodes = ["exec"]\n',
     "enum without values"),
    ('[x]\ntype = "enum"\ndefault = "c"\nvalues = ["a"]\ndoc = "d"\nflag = "-x"\n'
     'modes = ["exec"]\n', "default that does not fit"),
    ('[x]\ntype = "int"\ndefault = "1"\ndoc = "d"\nflag = "-x"\nmodes = ["exec"]\n',
     "default that does not fit"),
    ('[x]\ntype = "bool"\ndefault = false\nvalues = ["a"]\ndoc = "d"\nflag = "-x"\n'
     'modes = ["exec"]\n', "has values"),
    ('[x]\ntype = "string"\ndefault = ""\nrepeatable = true\ndoc = "d"\nflag = "-x"\n'
     'modes = ["exec"]\n', "not a list"),
    ('[x]\ntype = "string"\ndefault = ""\noptional_value = true\ndoc = "d"\nflag = "-x"\n'
     'modes = ["exec"]\n', "optional value"),
    ('[x]\ntype = "string"\ndefault = ""\nowned = true\nposture = true\ndoc = "d"\n'
     'flag = "-x"\nmodes = ["exec"]\n', "both owned and a posture row"),
    ('[x]\ntype = "string"\ndefault = ""\nrequires = "No Such"\ndoc = "d"\nflag = "-x"\n'
     'modes = ["exec"]\n', "not a module name"),
    ('[x]\ntype = "string"\ndefault = ""\nenv = "CODEX_MODEL"\ndoc = "d"\nflag = "-x"\n'
     'modes = ["exec"]\n', "MOXI_LAUNCHER_"),
    ('[x]\ntype = "string"\ndefault = ""\ndoc = "d"\nflag = "-x"\n'
     'modes = { exec = { flag = "-x", how = "y" } }\n', "spells mode exec"),
    ('[x]\ntype = "string"\ndefault = ""\ndoc = "two\\nlines"\nflag = "-x"\n'
     'modes = ["exec"]\n', "one-line doc"),
    ('[x]\ntype = "string"\ndefault = ""\nsince = "new"\ndoc = "d"\nflag = "-x"\n'
     'modes = ["exec"]\n', "not a version"),
    ('[Bad]\ntype = "string"\ndefault = ""\ndoc = "d"\nflag = "-x"\nmodes = ["exec"]\n',
     "not a row name"),
    ('x = 1\n', "not a row's table"),
    ('[x]\ntype = "string"\ndefault = ""\ndoc = "d"\nflag = "-x"\nmodes = ["exec"]\n',
     "has no fork class; class it copy, drop, own"),
    ('[x]\ntype = "string"\ndefault = ""\ndoc = "d"\nflag = "-x"\nmodes = ["exec"]\n'
     'fork = "keep"\n', "has fork 'keep'"),
]


@pytest.mark.parametrize(("text", "said"), BAD_ROWS, ids=[s for _, s in BAD_ROWS])
def test_a_malformed_row_is_refused(text, said):
    with pytest.raises(CatalogError, match=said) as raised:
        parse_codex(text)
    assert raised.value.source == "test.toml"


@pytest.mark.parametrize(("meta", "said"), [
    ("", "lacks its \\[catalog\\] table"),
    ('[catalog]\nharness = "claude"\n', "names harness 'claude'"),
    ('[catalog]\nharness = "codex"\n', "do not cover every mode"),
    ('[catalog]\nharness = "codex"\n[catalog.help.x]\ncommand = ["codex"]\n'
     'modes = ["host"]\n', "host excluded"),
    ('[catalog]\nharness = "codex"\n[catalog.help.x]\ncommand = ["codex"]\n'
     'modes = ["interactive", "exec"]\nothers = ["verbose"]\n', "not a list of flags"),
])
def test_a_malformed_catalog_table_is_refused(meta, said):
    with pytest.raises(CatalogError, match=said):
        catalog.parse_text(GOOD + meta, harness="codex", source="test.toml")


def test_the_launcher_rows_take_no_flags_and_no_catalog_table():
    with pytest.raises(CatalogError, match="takes no flag"):
        catalog.parse_text('[x]\ntype = "string"\ndefault = ""\ndoc = "d"\nflag = "-x"\n',
                           harness=catalog.LAUNCHER)
    with pytest.raises(CatalogError, match="no \\[catalog\\] table"):
        catalog.parse_text('[catalog]\nharness = "launcher"\n', harness=catalog.LAUNCHER)


def test_a_retired_row_is_refused_when_typed_and_when_checked():
    old = parse_codex('[old]\nretired = "use --model"\n')["old"]
    assert not old.offered(everything) and not old.settable
    with pytest.raises(catalog.Retired, match="retired") as caught:
        old.check("x")
    assert caught.value.code == "retired" and caught.value.hint == "use --model"


def test_a_config_path_row_parses_and_a_setting_list_checks_its_items():
    parsed = parse_codex(
        '[small]\ntype = "string"\ndefault = ""\ndoc = "d"\nfork = "copy"\n'
        'config_path = "small_model"\nmodes = ["interactive", "exec"]\n'
        '[cfg]\ntype = "list"\ndefault = []\ndoc = "d"\nfork = "copy"\n'
        'items = "setting"\nmodes = { interactive = { flag = "" }, exec = { flag = "" } }\n')
    assert parsed["small"].config_path == "small_model"
    assert parsed["cfg"].check(["a.b=1", 'x."y.z"=true']) == ["a.b=1", 'x."y.z"=true']
    with pytest.raises(BadValue):
        parsed["cfg"].check(["no-equals"])


def test_a_config_path_on_a_plain_harness_and_setting_items_off_a_list_are_refused():
    plain_meta = ('\n[catalog]\nharness = "codex"\ncomposer = "plain"\ncommand = "x"\n'
                  '[catalog.modes.interactive]\nwords = "x"\ntargets = ["terminal"]\n')
    with pytest.raises(CatalogError, match="no composer of its own"):
        catalog.parse_text('[x]\ntype = "string"\ndefault = ""\ndoc = "d"\n'
                           'fork = "copy"\nconfig_path = "a.b"\nmodes = ["interactive"]\n'
                           + plain_meta, harness="codex", source="test.toml")
    with pytest.raises(CatalogError, match='only a list row takes'):
        parse_codex('[x]\ntype = "string"\ndefault = ""\ndoc = "d"\nfork = "copy"\n'
                    'items = "setting"\nflag = "-x"\nmodes = ["exec"]\n')
    with pytest.raises(CatalogError, match="dotted path"):
        parse_codex('[x]\ntype = "string"\ndefault = ""\ndoc = "d"\nfork = "copy"\n'
                    'config_path = "a..b"\nmodes = ["exec"]\n')


def test_a_retired_row_takes_no_other_field():
    with pytest.raises(CatalogError, match="is retired, so it takes no doc, type"):
        parse_codex('[old]\ntype = "string"\ndoc = "d"\nretired = "use --model"\n')


def test_limit_at_is_retired_and_typing_it_is_refused_with_its_fix():
    row = catalog.launcher()["limit_at"]
    assert row.retired and "warn_at" in row.retired and not row.settable
    with pytest.raises(catalog.Retired) as caught:
        catalog.parse(["--limit-at", "1x"], "claude", available=everything)
    assert caught.value.code == "retired" and caught.value.hint == row.retired


def test_recycle_at_limit_offers_off_and_relaunch_and_retires_compact():
    row = catalog.launcher()["recycle_at_limit"]
    assert row.values == ("off", "relaunch") and list(row.retired_values) == ["compact"]
    with pytest.raises(catalog.Retired) as caught:
        catalog.parse(["--recycle-at-limit", "compact"], "claude", available=everything)
    assert caught.value.code == "retired"
    assert caught.value.hint == row.retired_values["compact"]
    assert "recycle_on_expiry = clear" in caught.value.hint
    assert "needs compaction.enabled" in caught.value.hint
    with pytest.raises(catalog.Retired):
        row.check("compact")
    assert row.check("relaunch") == "relaunch"


@pytest.mark.parametrize("extra, words", [
    ('retired_values = { b = "use a" }\n', "retires b, which its values still take"),
    ('retired_values = { c = "" }\n', "not a table of value to what to do instead"),
])
def test_retired_values_name_values_the_row_no_longer_takes(extra, words):
    text = ('[r]\ntype = "enum"\ndefault = "a"\nvalues = ["a", "b"]\ndoc = "d"\n'
            'fork = "drop"\n' + extra)
    with pytest.raises(CatalogError, match=words):
        catalog.parse_text(text, harness="launcher", source="t")


LOOK_UP_ROW = '[r]\ntype = "string"\ndefault = ""\ndoc = "d"\nfork = "drop"\n'


@pytest.mark.parametrize("look_up", ["3", '["moxi", "slots", "list"]', '""', '"  "',
                                     '"moxi slots\\nlist"'],
                         ids=["a number", "a list", "blank", "spaces", "two lines"])
def test_a_look_up_that_is_not_one_line_of_a_command_is_refused(look_up):
    with pytest.raises(CatalogError, match="which is not one line of a command"):
        catalog.parse_text(LOOK_UP_ROW + f"look_up = {look_up}\n", harness="launcher",
                           source="t")


def test_a_look_up_of_one_line_is_taken_and_described():
    rows = catalog.parse_text(LOOK_UP_ROW + 'look_up = "moxi slots list"\n',
                              harness="launcher", source="t")
    (row,) = rows
    assert row.look_up == "moxi slots list"
    assert catalog.describe(row)["look_up"] == "moxi slots list"
    (bare,) = catalog.parse_text(LOOK_UP_ROW, harness="launcher", source="t")
    assert bare.look_up is None


def test_the_scratch_and_relaunch_hints_name_no_compact():
    assert "compact" not in catalog.SCRATCH_RECYCLE[1]
    assert "compact" not in catalog.launcher()["recycle_at_limit"].when["relaunch"].hint


def test_cache_expiry_compaction_needs_the_launcher_setting():
    values = {"recycle_on_expiry": "compact"}
    with pytest.raises(catalog.CompactionOff) as caught:
        catalog.refuse_values("claude", values, chosen=values, available=everything)
    assert caught.value.code == "compaction-off"
    assert "compaction.enabled" in caught.value.problem

    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[compaction]\nenabled = true\n", encoding="utf-8")
    catalog.refuse_values("claude", values, chosen=values, available=everything)


def test_a_templated_spelling_matches_only_its_own_key():
    spelling = Spelling("-c", 'projects.{cwd_toml}.trust_level="trusted"')
    pattern = spelling.key_pattern()
    assert pattern.fullmatch('projects."/x".trust_level')
    assert not pattern.fullmatch("model")
    assert Spelling("-m").key_pattern() is None


# -- the --help diff -------------------------------------------------------------------------

CLAUDE_STYLE = """\
Usage: claude [options] [command] [prompt]

Arguments:
  prompt                                Your prompt
  --before-options                      above the Options heading

Options:
  --add-dir <directories...>            Additional directories to allow tool
                                        access to
  --allowedTools, --allowed-tools <tools...>
      Comma or space-separated list of tool names to allow (e.g. "Bash(git *)
      Edit")
  -d, --debug [filter]                  Enable debug mode with optional category
                                        filtering (e.g., --debug=hooks,mcp)
  -h, --help                            Display help for command

Commands:
  agents [options]                      Manage background agents
"""

#: A help with a second heading of flags after `Options:`, as Muse's lists its approval
#: and sandbox flags.
SECOND_HEADING = """\
Usage: tool [OPTIONS]

Options:
  -m, --model <MODEL>
          The model

Safety (approval and the sandbox are ON by default):
      --yolo
          Disable approval and sandbox
      --approval-mode <MODE>
          When to ask

Commands:
  exec        Run without the interactive UI
"""

CODEX_STYLE = """\
Usage: codex [OPTIONS] [PROMPT]

Commands:
  exec              Run Codex non-interactively [aliases: e]

Options:
  -c, --config <key=value>
          Override a configuration value.

          Examples: - `-c model="o3"`

      --enable <FEATURE>
          Enable a feature (repeatable)

  -a, --ask-for-approval <APPROVAL_POLICY>
          Possible values:
          - on-request: The model decides when to ask the user for approval
          - never:      Never ask
  -i, --image <FILE>...
          Images
"""


def test_help_flags_reads_the_options_section_of_either_style():
    assert catalog.help_flags(CLAUDE_STYLE) == {"--add-dir", "--allowedTools",
                                                "--allowed-tools", "-d", "--debug", "-h",
                                                "--help"}
    assert catalog.help_flags(CODEX_STYLE) == {"-c", "--config", "--enable", "-a",
                                               "--ask-for-approval", "-i", "--image"}


def test_help_flags_reads_every_heading_after_options_to_the_end():
    assert catalog.help_flags(SECOND_HEADING) == {"-m", "--model", "--yolo",
                                                  "--approval-mode"}


def test_help_flags_without_an_options_header_reads_every_line():
    assert catalog.help_flags("  --x  thing\n  -y, --yes  ok\n") == {"--x", "-y", "--yes"}


def expected_flags(harness: str, help_name: str) -> set:
    """Every flag the shipped catalog expects or knows in one help: what a matching
    `--help` lists."""
    cat = catalog.load(harness)
    help_ = next(h for h in cat.helps if h.name == help_name)
    flags = set(help_.others)
    flags.update(cat.modes[mode].prompt_flag for mode in help_.modes
                 if cat.modes[mode].prompt_flag)
    for row in cat:
        for mode in help_.modes:
            spelled = row.modes.get(mode)
            if spelled and not row.hidden:
                flags.add(spelled.flag)
                if spelled.flag == row.flag:
                    flags.update(row.aliases)
    return flags


def help_text(flags, harness: str = "") -> str:
    def shown(flag: str) -> str:
        classes = ({catalog._passthrough_flag_class(harness, flag)} if harness else
                   {catalog._passthrough_flag_class(one, flag)
                    for one in catalog.PASSTHROUGH_FLAG_CLASSES})
        if classes & {"one", "prompt", "several"}:
            return f"  {flag} <value>  something\n"
        if classes & {"optional"}:
            return f"  {flag} [<value>]  something\n"
        return f"  {flag}  something\n"

    return "Options:\n" + "".join(shown(flag) for flag in sorted(flags))


class FakeHarness:
    """`read` for `diff`: a help text per command, and a version."""

    def __init__(self, helps: dict, version: str = "9.9.9", *, missing: bool = False,
                 fails: bool = False):
        self.helps, self.version, self.missing, self.fails = helps, version, missing, fails
        self.calls: list = []

    def __call__(self, argv):
        self.calls.append(list(argv))
        if self.missing:
            return None
        if self.fails:
            raise OSError("permission denied")
        if argv[-1] == "--version":
            return f"tool {self.version}\n"
        return self.helps[tuple(argv)]


def matching(harness: str) -> dict:
    return {tuple(h.command): help_text(expected_flags(harness, h.name), harness)
            for h in catalog.load(harness).helps}


def test_a_help_that_matches_diffs_clean():
    for harness in catalog.HARNESSES:
        fake = FakeHarness(matching(harness))
        result = catalog.diff(harness, read=fake)
        assert result.clean, result
        assert all(h.version == "9.9.9" for h in result.helps)


def test_the_version_is_read_once_per_command():
    fake = FakeHarness(matching("codex"))
    catalog.diff("codex", read=fake)
    assert fake.calls.count(["codex", "--version"]) == 1


def test_a_flag_a_row_spells_that_is_gone_is_removed():
    helps = matching("codex")
    exec_help = ("codex", "exec", "--help")
    helps[exec_help] = help_text(expected_flags("codex", "exec") - {"-s"})
    result = catalog.diff("codex", read=FakeHarness(helps))
    by_name = {h.help.name: h for h in result.helps}
    assert by_name["exec"].removed == ("-s",)
    assert by_name["codex"].removed == ()


def test_a_new_flag_is_added_and_a_known_other_that_left_is_gone():
    helps = matching("claude")
    flags = expected_flags("claude", "claude") - {"--bare"} | {"--brand-new"}
    helps[("claude", "--help")] = help_text(flags)
    (result,) = catalog.diff("claude", read=FakeHarness(helps)).helps
    assert result.added == ("--brand-new",)
    assert result.gone == ("--bare",)
    assert result.removed == ()


def test_hidden_rows_are_not_expected_and_the_host_is_not_diffed():
    (result,) = catalog.diff("claude", read=FakeHarness(matching("claude"))).helps
    assert "--append-system-prompt-file" not in result.removed
    commands = [h.command for h in catalog.load("codex").helps]
    assert commands == [("codex", "--help"), ("codex", "exec", "--help"),
                        ("moxi-turns-acp-host", "--help")]


def test_a_row_newer_than_the_installed_harness_is_not_expected(monkeypatch):
    cat = parse_codex(GOOD.replace('flag = "-m"', 'flag = "-m"\nsince = "2.0.0"'))
    monkeypatch.setattr(catalog, "load", lambda harness: cat)
    helps = {("codex", "--help"): help_text({"-h"}),
             ("codex", "exec", "--help"): help_text({"-h"}),
             ("moxi-turns-acp-host", "--help"): help_text({"-h"})}
    old_harness = catalog.diff("codex", read=FakeHarness(helps, version="1.5.0"))
    new_harness = catalog.diff("codex", read=FakeHarness(helps, version="2.1.0"))
    assert all(h.removed == () for h in old_harness.helps)
    assert [h.removed for h in new_harness.helps] == [("-m",), ("-m",), ()]


def test_a_harness_not_on_path_is_missing_and_one_that_fails_says_why():
    missing = catalog.diff("claude", read=FakeHarness({}, missing=True))
    assert missing.missing and not missing.clean
    failed = catalog.diff("claude", read=FakeHarness({}, fails=True))
    assert "permission denied" in failed.helps[0].error


def test_a_help_that_lists_no_flags_is_an_error():
    helps = {("claude", "--help"): "Usage: claude\n"}
    (result,) = catalog.diff("claude", read=FakeHarness(helps)).helps
    assert result.error == "claude --help lists no flags"


@pytest.mark.live
def test_the_installed_harnesses_match_the_catalog():
    """The real `claude --help`, `codex --help` and `codex exec --help` against the
    catalog: no row's flag removed, nothing new unrecorded. A harness that is not
    installed is skipped."""
    ran = False
    for harness in catalog.HARNESSES:
        result = catalog.diff(harness)
        if result.missing:
            continue
        ran = True
        for h in result.helps:
            assert h.error is None, h.error
            assert h.removed == (), f"{h.command} no longer lists {h.removed}"
            assert h.added == (), f"{h.command} lists new flags {h.added}"
            assert h.gone == (), f"{h.command} no longer lists {h.gone}"
    if not ran:
        pytest.skip("neither claude nor codex is on PATH")


# -- the stop mark --------------------------------------------------------------------------


def test_the_stop_mark_row_is_a_lifecycle_string_off_unless_set():
    row = catalog.launcher()["stop_at"]
    assert (row.type, row.default, row.group, row.sub, row.label, row.fork) == (
        "string", "", "lifecycle", "Context", "Stop mark", "drop")
    # The slot is the self-relaunch way out's need, which `selfrecycle.missing` tests; a
    # queued run's stop leaves by the queue and needs no slot.
    assert sorted(row.required) == ["turns", "usage"]
    assert row.unoffered(lambda module: module != "slots", "claude") is None
    assert row.unoffered(lambda module: module != "turns", "claude") is not None


@pytest.mark.parametrize("stop, warn", [
    ("2.5x", "2x"), ("2.01x", "2x"), ("3x", "2x"), ("10x", "2x"), ("1.5x", "1x"),
    ("2x", "1.5x"), ("1.75x", "1.5x"),
])
def test_a_stop_mark_past_warn_at_is_taken(stop, warn):
    values = {"warn_at": warn, "stop_at": stop}
    catalog.refuse_stop_mark(values)
    catalog.refuse_values("claude", values, chosen=values)


@pytest.mark.parametrize("values", [{}, {"stop_at": ""}, {"stop_at": "", "warn_at": "off"}])
def test_no_stop_mark_is_never_refused(values):
    catalog.refuse_stop_mark(values)


@pytest.mark.parametrize("stop", ["2.555x", "abc", "0.5x", "2,5x", "2.5", "x", "-3x",
                                  "２x", "2.5X", " 2.5x", "nanx", "infx"])
def test_a_stop_mark_off_the_multiple_form_is_refused(stop):
    with pytest.raises(catalog.StopMark) as caught:
        catalog.refuse_stop_mark({"warn_at": "2x", "stop_at": stop})
    assert caught.value.code == "stop-mark" and caught.value.exit_code == 3
    assert caught.value.row == "stop_at"
    assert caught.value.problem == f"stop_at cannot be {stop!r}"
    assert caught.value.hint == catalog.STOP_FORM_HINT


@pytest.mark.parametrize("warn, said", [("off", "off"), ("", "unset"), (None, "unset")])
def test_a_stop_mark_on_a_launch_with_no_warn_at_is_told_to_set_warn_at_first(warn, said):
    values = {"stop_at": "2.5x"} if warn is None else {"stop_at": "2.5x", "warn_at": warn}
    with pytest.raises(catalog.StopMark) as caught:
        catalog.refuse_values("claude", values, chosen=values)
    assert caught.value.problem == ("stop_at needs a warn_at mark before it, and this launch "
                                    f"warns at none (warn_at {said})")
    assert caught.value.hint == "set warn_at first (1x, 1.5x or 2x), then a stop_at past it"


@pytest.mark.parametrize("stop, warn, such_as", [
    ("2x", "2x", "2.5x"), ("1.5x", "2x", "2.5x"), ("1x", "2x", "2.5x"),
    ("1.5x", "1.5x", "2x"), ("1x", "1x", "1.5x"), ("2.00x", "2x", "2.5x"),
])
def test_a_stop_mark_at_or_below_warn_at_is_refused_naming_that_mark(stop, warn, such_as):
    with pytest.raises(catalog.StopMark) as caught:
        catalog.refuse_stop_mark({"warn_at": warn, "stop_at": stop})
    assert caught.value.problem == f"stop_at {stop} is not past warn_at {warn}"
    assert caught.value.hint == f"set stop_at past {warn}, such as {such_as}"


def test_a_usage_without_the_stop_refuses_any_stop_mark(monkeypatch):
    from types import SimpleNamespace

    from moxi import modules

    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=False, api=None) if name == "usage" and kw.get("interface") == 3
        else real(name, **kw)))
    with pytest.raises(catalog.StopMark) as caught:
        catalog.refuse_stop_mark({"warn_at": "2x", "stop_at": "2.5x"})
    assert caught.value.problem == "stop_at needs usage's stop, which the usage here lacks"
    assert caught.value.hint == "upgrade moxi-usage, or leave stop_at out"



# -- the warn-at mark ---------------------------------------------------------------------

#: Texts that name no warning mark.
BAD_MARKS = ("0%", "91%", "30", "3x", "95%")
#: The hint of a `warn_at` that names no mark.
WARN_MARK_HINT = ("set it to 1x, 1.5x or 2x, to a whole percent of the context window "
                  "from 1% to 90% such as 30%, or to off")


@pytest.mark.parametrize("values", [{}, {"warn_at": None}, {"warn_at": ""},
                                    {"warn_at": "off"}, {"warn_at": "1x"},
                                    {"warn_at": "1.5x"}, {"warn_at": "2x"},
                                    {"warn_at": "30%"}])
def test_a_warn_at_mark_off_or_unset_is_taken(values):
    catalog.refuse_warn_mark(values)
    catalog.refuse_values("claude", values, chosen=values)


@pytest.mark.parametrize("mark", BAD_MARKS)
def test_a_warn_at_that_names_no_mark_is_refused(mark):
    for refuse in (catalog.refuse_warn_mark,
                   lambda values: catalog.refuse_values("claude", values, chosen=values)):
        with pytest.raises(catalog.WarnMark) as caught:
            refuse({"warn_at": mark})
        assert caught.value.code == "warn-mark" and caught.value.exit_code == 3
        assert caught.value.row == "warn_at"
        assert caught.value.problem == f"warn_at cannot be {mark!r}"
        assert caught.value.hint == WARN_MARK_HINT


def test_a_usage_without_percent_marks_refuses_a_percent_with_its_own_hint(monkeypatch):
    from types import SimpleNamespace

    from moxi import modules

    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=False, api=None) if name == "usage" and kw.get("interface") == 20
        else real(name, **kw)))
    catalog.refuse_warn_mark({"warn_at": "2x"})
    with pytest.raises(catalog.WarnMark) as caught:
        catalog.refuse_warn_mark({"warn_at": "30%"})
    assert caught.value.problem == "warn_at cannot be '30%'"
    assert caught.value.hint == ("set it to 1x, 1.5x, 2x or off; a percent of the context "
                                 "window needs a newer usage: upgrade moxi-usage")


def test_a_stop_after_a_percent_warn_at_is_refused_in_its_own_words():
    values = {"warn_at": "30%", "stop_at": "2.5x"}
    for refuse in (catalog.refuse_stop_mark,
                   lambda values: catalog.refuse_values("claude", values, chosen=values)):
        with pytest.raises(catalog.StopMark) as caught:
            refuse(values)
        assert caught.value.code == "stop-mark" and caught.value.row == "stop_at"
        assert caught.value.problem == (
            "stop_at needs a warn_at multiple before it, and warn_at 30% is a percent of the "
            "context window: which comes first isn't known before the session runs")
        assert caught.value.hint == catalog.STOP_WARN_HINT


def test_a_stop_after_a_warn_at_that_names_no_mark_meets_the_warn_marks_refusal():
    values = {"warn_at": "95%", "stop_at": "2.5x"}
    for refuse in (catalog.refuse_stop_mark,
                   lambda values: catalog.refuse_values("claude", values, chosen=values)):
        with pytest.raises(catalog.WarnMark) as caught:
            refuse(values)
        assert caught.value.code == "warn-mark" and caught.value.row == "warn_at"
    # A stop of a wrong form is still named first.
    with pytest.raises(catalog.StopMark, match="stop_at cannot be 'soon'"):
        catalog.refuse_stop_mark({"warn_at": "95%", "stop_at": "soon"})


def test_the_warn_at_row_is_still_a_string_at_2x():
    found = catalog.launcher()["warn_at"]
    assert found.type == "string" and found.default == "2x"
    found.check("30%")


WRAPPER_HARNESSES = tuple(h for h in catalog.HARNESSES
                          if catalog.traits(h).identity == "wrapper")


@pytest.mark.parametrize("harness", WRAPPER_HARNESSES)
def test_wrapper_flags_are_refused_by_the_identity_trait(harness):
    with pytest.raises(catalog.WrapperFlags) as caught:
        catalog.refuse_wrapper_flags(harness, "ann", ["--mini"])
    assert caught.value.harness == harness
    assert f"moxi comms {harness}" in caught.value.hint


def test_wrapper_flags_pass_where_the_trait_binds_no_wrapper():
    catalog.refuse_wrapper_flags("claude", "ann", ["--verbose"])
    catalog.refuse_wrapper_flags("codex", None, ["--mini"])
    catalog.refuse_wrapper_flags("opencode", "ann", [])


@pytest.mark.parametrize(("harness", "tokens"), [
    ("claude", ["--system-prompt", "--model", "WORD"]),
    ("claude", ["--append-system-prompt", "--verbose", "WORD"]),
    ("codex", ["--color", "--json", "WORD"]),
    ("grok", ["--system-prompt", "--debug", "WORD"]),
    ("muse", ["--base-url", "--help", "WORD"]),
    ("opencode", ["--hostname", "--help", "WORD"]),
])
def test_the_walk_reads_a_dash_word_both_ways(harness, tokens):
    issues = catalog.passthrough_issues(harness, tokens)
    assert any(issue.reason == "prompt" and issue.word == "WORD" for issue in issues)


@pytest.mark.parametrize("harness", ["claude", "codex", "grok", "muse", "opencode"])
def test_a_lone_dash_is_a_prompt_word(harness):
    assert catalog.passthrough_issues(harness, ["-"]) == (
        catalog.PassthroughIssue(0, 1, "prompt", "-"),)


def test_a_second_separator_names_the_harness():
    with pytest.raises(catalog.PassedPrompt) as caught:
        catalog.refuse_passthrough("claude", ["--verbose", "--", "x"],
                                   source="the command line")
    assert "{harness}" not in caught.value.problem
    assert "claude" in caught.value.problem


def test_every_word_the_launcher_cannot_judge_needs_the_launchs_word():
    for harness, flags in catalog.UNJUDGED_FLAGS.items():
        for flag in sorted(flags):
            with pytest.raises(catalog.UnjudgedFlag):
                catalog.refuse_passthrough(harness, [flag])
            collected: list = []
            catalog.refuse_passthrough(harness, [flag], off_posture=True,
                                       unjudged=collected)
            assert collected == [(flag, "unknown to Moxi")]


@pytest.mark.parametrize("harness", ["claude", "copilot", "pi"])
def test_a_word_the_table_does_not_hold_needs_the_launchs_word(harness):
    with pytest.raises(catalog.UnjudgedFlag) as caught:
        catalog.refuse_passthrough(harness, ["--brand-new"])
    assert "does not know" in caught.value.problem
    collected: list = []
    catalog.refuse_passthrough(harness, ["--brand-new"], off_posture=True,
                               unjudged=collected)
    assert collected == [("--brand-new", "unknown to Moxi")]
    assert catalog.unjudged_passed_words(harness, ["--brand-new"]) == (
        ("--brand-new", "unknown to Moxi"),)


def test_a_harness_without_a_table_still_treats_a_new_word_as_unknown(monkeypatch):
    monkeypatch.delitem(catalog.PASSTHROUGH_FLAG_CLASSES, "pi")
    with pytest.raises(catalog.UnjudgedFlag):
        catalog.refuse_passthrough("pi", ["--brand-new"])


def test_the_walk_visits_each_start_once(monkeypatch):
    real = catalog._short_group_class
    calls = 0

    def counted(harness, flag):
        nonlocal calls
        calls += 1
        assert calls <= 100
        return real(harness, flag)

    monkeypatch.setattr(catalog, "_short_group_class", counted)
    tokens = ["--system-prompt"] * 40 + ["--model", "x"]
    assert catalog.passthrough_issues("claude", tokens)
    assert calls <= len(tokens) * 2


def test_the_walk_keeps_each_issue_once():
    # Every flag here has two readings, and the answers of both readings share their
    # issues. Kept with every repeat, they would grow by about 60% with every flag: about
    # 23 MiB for these 30 flags and over 2 GiB for 40. Each kept once, a few kilobytes.
    tokens = ["--system-prompt"] * 30 + ["--model", "x"]
    catalog.passthrough_issues("claude", tokens[-3:])  # read the catalog first
    tracing = tracemalloc.is_tracing()
    if not tracing:
        tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        held = tracemalloc.get_traced_memory()[0]
        issues = catalog.passthrough_issues("claude", tokens)
        peak = tracemalloc.get_traced_memory()[1] - held
    finally:
        if not tracing:
            tracemalloc.stop()
    assert issues == (catalog.PassthroughIssue(31, 32, "prompt", "x"),)
    assert peak < 1024 * 1024


@pytest.mark.parametrize("source", ["the command line", "the page"])
def test_an_unknown_word_names_the_place_that_supplied_it(source):
    with pytest.raises(catalog.UnjudgedFlag) as caught:
        catalog.parse(["--", "--brand-new"], "claude", available=everything,
                      source=source)
    assert source in caught.value.problem


def test_settings_are_judged_key_by_key_in_text_and_file(tmp_path):
    def judged(value):
        return catalog.read_settings("claude", {"settings": value}, cwd=str(tmp_path))

    given = tmp_path / "given.json"
    for text, posture, unjudged in (
            ('{"apiKeyHelper": "helper"}', (), ()),
            ('{"hooks": {}}', (), ("hooks",)),
            ('{"permissions": {"defaultMode": "plan", "new": 1}}',
             (("permissions.defaultMode", "permission_mode"),), ("permissions.new",))):
        given.write_text(text, encoding="utf-8")
        for value in (text, str(given), "given.json"):
            found = judged(value)
            assert (found.posture, found.unjudged) == (posture, unjudged)
            assert found.content == json.loads(text)
    missing = judged("missing.json")
    assert missing.pairs == (("--settings", catalog.COULDNT_BE_READ),)
    assert missing.content is None and "missing.json" in missing.problem


def test_the_window_does_not_pass_its_run_word_on():
    with pytest.raises(catalog.HeldPositional):
        catalog.refuse_passthrough("opencode", ["run"], "interactive")


def test_a_help_shape_that_differs_from_the_table_is_named():
    helps = matching("claude")
    helps[("claude", "--help")] = "Options:\n  --verbose <value>  something\n"
    (result,) = catalog.diff("claude", read=FakeHarness(helps)).helps
    assert "--verbose" in result.mismatched


def test_a_hand_in_root_must_exist(tmp_path):
    catalog.refuse_values("claude", {"hand_in_root": str(tmp_path)})
    catalog.refuse_values("claude", {"hand_in_root": ""})
    plain_file = tmp_path / "file"
    plain_file.write_text("x")
    for bad in (tmp_path / "gone", plain_file):
        with pytest.raises(catalog.HandInRoot) as refused:
            catalog.refuse_values("claude", {"hand_in_root": str(bad)})
        assert (refused.value.code, refused.value.row) == ("no-hand-in-root",
                                                           "hand_in_root")
    with pytest.raises(catalog.BadValue):
        catalog.launcher()["hand_in_root"].check("rounds/r")
    with pytest.raises(catalog.BadValue):
        catalog.launcher()["stop_at_commit"].check("yes")
