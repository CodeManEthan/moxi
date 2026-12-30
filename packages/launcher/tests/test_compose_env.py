"""The child's environment, scrubbed then stamped, and the size limits a launch is refused
past."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from moxi import modules
from moxi.paths import Layout

from moxi_launcher import catalog, compose, presets, selfrecycle, store
from moxi_launcher.compose import Additions, Context, acp, claude, codex, common, opencode, pi

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"


def ctx(**fields) -> Context:
    base = {"request_id": "r1", "session_id": SID, "actor": "ann", "runs_dir": "/runs",
            "windows": False}
    base.update(fields)
    return Context(**base)


# -- scrub ----------------------------------------------------------------------------------

def test_tracker_access_resolves_from_seats_and_project_presets(tmp_path):
    file = tmp_path / "presets.toml"
    file.write_text('[seat.reader]\ntracker_access = true\n'
                    '[project.reader]\ntracker_access = true\n', encoding="utf-8")
    book = presets.read(file)
    assert presets.resolve(presets.Request(cwd=str(tmp_path))).values["tracker_access"] is False
    for choice in ({"seat": "reader"}, {"project_preset": "reader"}):
        resolved = presets.resolve(presets.Request(cwd=str(tmp_path), **choice), presets=book)
        assert resolved.values["tracker_access"] is True
    assert "tracker_access" not in catalog.forked("claude", {"tracker_access": True})


def test_tracker_stamp_is_owned_by_the_launch_and_absent_from_queue_jobs(tracker_announcement):
    tracker_announcement["MOXI_TRACKER_ACCESS"] = ""
    caller = {"MOXI_TRACKER_ACCESS": "on"}
    stamps = modules.session_env()
    for row, expected in (({}, "off"), ({"tracker_access": True}, "on")):
        values = {"harness": "claude", "cwd": "/work", **row}
        got = claude.compose(values, ctx())
        assert common.child_env(caller, got, stamps)["MOXI_TRACKER_ACCESS"] == expected
        queued = claude.compose(values, ctx(queue_job="job", extra_stamps=caller))
        child = common.child_env(caller, queued, stamps)
        assert child["MOXI_LAUNCHER_QUEUE_JOB"] == "job"
        assert "MOXI_TRACKER_ACCESS" not in child
        slot = claude.compose(values, ctx(queued=True, extra_stamps=caller))
        assert "MOXI_TRACKER_ACCESS" not in common.child_env(caller, slot, stamps)
    tracker_announcement.clear()
    got = claude.compose({"harness": "claude", "cwd": "/work", "tracker_access": True}, ctx())
    assert "MOXI_TRACKER_ACCESS" not in common.child_env(caller, got, stamps)


def test_windows_queued_launch_strips_tracker_stamps_with_different_case(tracker_announcement):
    tracker_announcement["MOXI_TRACKER_ACCESS"] = ""
    caller = {"moxi_tracker_access": "on"}
    values = {"harness": "claude", "cwd": "/work", "tracker_access": True}
    got = claude.compose(values, ctx(queued=True, windows=True, extra_stamps=caller))
    env = common.child_env(caller, got, modules.session_env(), is_windows=True)
    assert "MOXI_TRACKER_ACCESS" not in {name.upper() for name in env}



CALLER = {
    "PATH": "/usr/bin", "HOME": "/users/u", "LANG": "C.UTF-8",
    "CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "cli", "CLAUDE_PROJECT_DIR": "/p",
    "AI_AGENT": "claude",
    "MOXI_LAUNCHER_REQUEST": "parent-request", "MOXI_LAUNCHER_RELAUNCH": "1",
    "MOXI_LAUNCHER_STATE_HOME": "/state", "MOXI_LAUNCHER_CONFIG_HOME": "/config",
    "MOXI_COMMS_NAME": "parent", "MOXI_COMMS_SCOPE": "moxi", "MOXI_COMMSX": "kept",
    "MOXI_TURNS_COMMANDS": "clear", "MOXI_USAGE_ACCOUNT": "parent-account",
    "MOXI_HOME": "/moxi",
    "MOXI_RUN_UNIT": "demo/run 42 100.0", "INVOCATION_ID": "systemd-owned",
}


def test_the_scrub_takes_claude_names_the_agent_marker_and_each_session_stamp():
    session_env = frozenset({"MOXI_LAUNCHER_REQUEST", "MOXI_LAUNCHER_RELAUNCH",
                             "MOXI_COMMS_", "MOXI_TURNS_COMMANDS", "MOXI_USAGE_ACCOUNT"})
    assert common.scrub(CALLER, session_env, is_windows=False) == {
        "PATH": "/usr/bin", "HOME": "/users/u", "LANG": "C.UTF-8",
        "MOXI_LAUNCHER_STATE_HOME": "/state", "MOXI_LAUNCHER_CONFIG_HOME": "/config",
        "MOXI_COMMSX": "kept", "MOXI_HOME": "/moxi", "INVOCATION_ID": "systemd-owned"}


def test_the_launchers_own_stamps_are_named_exactly_so_its_configuration_stays():
    found = modules.load("launcher")
    assert set(found.session_env) == {"MOXI_LAUNCHER_REQUEST", "MOXI_LAUNCHER_RELAUNCH",
                                     "MOXI_LAUNCHER_QUEUE_JOB",
                                     "MOXI_LAUNCHER_KEEP_WARM",
                                     "MOXI_LAUNCHER_RECYCLE_ON_EXPIRY",
                                     "MOXI_LAUNCHER_SCRATCH",
                                     "MOXI_LAUNCHER_WRITING_SKILL",
                                     "MOXI_TRACKER_ACCESS",
                                     "MOXI_USAGE_ACCOUNT", "MOXI_USAGE_CLI",
                                     "MOXI_USAGE_CROSSING_AT", "MOXI_USAGE_WARN_AT",
                                     "MOXI_USAGE_SAFETY_AT",
                                     "MOXI_USAGE_STOP_AT", "MOXI_USAGE_STOP_AT_COMMIT",
                                     "MOXI_USAGE_STOP_HANDOFF",
                                     "MOXI_USAGE_STOP_HANDOFFS", "MOXI_USAGE_STOP_ROOT",
                                     "MOXI_USAGE_STOP_WAY_OUT"}
    assert not any(name.endswith("_") for name in found.session_env)
    caller = {**CALLER, "MOXI_LAUNCHER_WRITING_SKILL": "outer skill"}
    kept = common.scrub(caller, modules.session_env(), is_windows=False)
    assert "MOXI_LAUNCHER_REQUEST" not in kept and "MOXI_LAUNCHER_RELAUNCH" not in kept
    assert "MOXI_LAUNCHER_WRITING_SKILL" not in kept
    assert kept["MOXI_LAUNCHER_STATE_HOME"] == "/state"
    assert kept["MOXI_LAUNCHER_CONFIG_HOME"] == "/config"


def test_the_scrub_scrubs_the_whole_installed_set(monkeypatch):
    monkeypatch.setattr(modules, "session_env",
                        lambda: frozenset({"MOXI_LAUNCHER_REQUEST", "MOXI_COMMS_"}))
    got = common.scrub(CALLER, modules.session_env(), is_windows=False)
    assert "MOXI_COMMS_NAME" not in got and "MOXI_COMMS_SCOPE" not in got


def test_the_scrub_keeps_the_users_claude_configuration_and_sign_in():
    # Where the configuration lives, the sign-in and the provider: without them the
    # launched Claude reads another folder or can't sign in.
    caller = {**CALLER, "CLAUDE_CONFIG_DIR": "/home/u/.claude-work",
              "CLAUDE_CODE_USE_BEDROCK": "1", "CLAUDE_CODE_USE_VERTEX": "1",
              "CLAUDE_CODE_OAUTH_TOKEN": "t", "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB": "1",
              # A session's own stamps, and a name no list knows yet, still go.
              "CLAUDE_CODE_SESSION_ID": "s", "CLAUDE_CODE_CHILD_SESSION": "1",
              "CLAUDE_PID": "4242", "CLAUDE_CODE_SOMETHING_NEW": "x",
              # A posture with no row of its own is never carried in.
              "CLAUDE_CODE_EVEN_MORE_DANGEROUSLY_SKIP_PERMISSIONS": "1"}
    got = common.scrub(caller, frozenset(), is_windows=False)
    assert {name for name in got if name.startswith("CLAUDE")} == {
        "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
        "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"}
    assert got["CLAUDE_CONFIG_DIR"] == "/home/u/.claude-work"
    core_scrubbed = modules.scrub_claude(caller, is_windows=False)
    assert got == {key: value for key, value in core_scrubbed.items() if key != "MOXI_RUN_UNIT"}


def test_a_composed_claude_launch_runs_on_the_users_configuration_dir():
    caller = {**CALLER, "CLAUDE_CONFIG_DIR": "/home/u/.claude-work",
              "CLAUDE_CODE_OAUTH_TOKEN": "t"}
    composition = compose.compose({"harness": "claude", "cwd": "/work"}, ctx())
    env = common.child_env(caller, composition, modules.session_env(), is_windows=False)
    assert env["CLAUDE_CONFIG_DIR"] == "/home/u/.claude-work"
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "t"
    # The sign-in reaches the child only: the launch records its stamps alone.
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in composition.env


def test_compaction_off_replaces_a_parent_sessions_claude_switch():
    composition = claude.compose(
        {"harness": "claude", "cwd": "/work"},
        ctx(compaction_enabled=False))
    child = common.child_env(
        {"DISABLE_AUTO_COMPACT": "0", "CLAUDECODE": "1"},
        composition, modules.session_env(), is_windows=False)
    assert child[claude.DISABLE_AUTO_COMPACT_ENV] == "1"
    assert "CLAUDECODE" not in child


def test_on_windows_names_compare_without_case():
    got = common.scrub({"Claude_X": "1", "ai_agent": "x", "Path": "p",
                        "moxi_launcher_request": "r", "Claude_Config_Dir": "c",
                        "moxi_run_unit": "demo/run 42 100.0"},
                       frozenset({"MOXI_LAUNCHER_REQUEST"}), is_windows=True)
    assert got == {"Path": "p", "Claude_Config_Dir": "c"}


def test_the_scrub_leaves_the_callers_env_alone():
    caller = dict(CALLER)
    common.scrub(caller, frozenset({"MOXI_COMMS_"}))
    assert caller == CALLER


def test_the_launch_roots_set_only_the_selected_harness_and_usage_names():
    caller = {"CLAUDE_CONFIG_DIR": "/profiles/main", "CODEX_HOME": "/codex/main",
              "MOXI_USAGE_STATE_HOME": "/usage/main", "KEEP": "1"}
    values = {"harness": "codex", "profile_dir": "/profiles/second",
              "usage_state_home": "/usage/second"}
    got = common.launch_env(values, caller, is_windows=False)
    assert got == {"CLAUDE_CONFIG_DIR": "/profiles/main",
                   "CODEX_HOME": "/profiles/second",
                   "MOXI_USAGE_STATE_HOME": "/usage/second", "KEEP": "1"}
    assert caller["CODEX_HOME"] == "/codex/main"


def test_launch_root_replacement_is_case_insensitive_on_windows():
    got = common.launch_env(
        {"harness": "claude", "profile_dir": "C:\\Profiles\\Second",
         "usage_state_home": "D:\\Usage\\Second"},
        {"Claude_Config_Dir": "C:\\Profiles\\Main",
         "moxi_usage_state_home": "D:\\Usage\\Main", "Path": "C:\\bin"},
        is_windows=True)
    assert got == {"CLAUDE_CONFIG_DIR": "C:\\Profiles\\Second",
                   "MOXI_USAGE_STATE_HOME": "D:\\Usage\\Second", "Path": "C:\\bin"}


def test_an_unset_root_inherits_the_callers_profile_and_usage_state():
    caller = {"CLAUDE_CONFIG_DIR": "/profiles/outer",
              "MOXI_USAGE_STATE_HOME": "/usage/outer"}
    assert common.launch_env({"harness": "claude", "profile_dir": "",
                              "usage_state_home": ""}, caller) == caller


def test_the_resolved_account_is_applied_after_profile_dir_and_can_remove_it():
    caller = {"CLAUDE_CONFIG_DIR": "/profiles/inherited"}
    assert common.launch_env(
        {"harness": "claude", "profile_dir": "/profiles/preset",
         "account_env": {"CLAUDE_CONFIG_DIR": "/profiles/account"}}, caller
    )["CLAUDE_CONFIG_DIR"] == "/profiles/account"
    assert "CLAUDE_CONFIG_DIR" not in common.launch_env(
        {"harness": "claude", "profile_dir": "/profiles/preset",
         "account_env": {"CLAUDE_CONFIG_DIR": None}}, caller)


def test_usage_state_home_refuses_when_usage_lacks_interface_7(monkeypatch, tmp_path):
    from types import SimpleNamespace

    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=False, api=None) if name == "usage" and kw.get("interface") == 7
        else real(name, **kw)))
    main_usage = str(tmp_path / "usage" / "main")
    backup_usage = str(tmp_path / "usage" / "backup")
    caller = {"MOXI_USAGE_STATE_HOME": main_usage}
    with pytest.raises(common.NotYet) as caught:
        common.launch_env({"harness": "claude", "usage_state_home": backup_usage}, caller)
    assert caught.value.row == "usage_state_home" and "usage" in caught.value.problem
    composition = compose.compose(
        {"harness": "claude", "cwd": str(tmp_path), "usage_state_home": backup_usage}, ctx())
    with pytest.raises(common.NotYet) as caught_child:
        common.child_env(caller, composition, modules.session_env())
    assert caught_child.value.row == "usage_state_home"
    # An unset row still inherits the caller's usage root without interface 7.
    assert common.launch_env({"harness": "claude", "usage_state_home": ""}, caller) == caller


# -- stamp ----------------------------------------------------------------------------------


def test_every_launch_stamps_its_request():
    assert common.stamps("r1") == {"MOXI_LAUNCHER_REQUEST": "r1"}


def test_the_stamps_with_turns_the_additions_usage_and_notes():
    additions = Additions(env={"MOXI_TURNS_COMMANDS": "exit", "MOXI_X": "1",
                               "MOXI_LAUNCHER_REQUEST": "not-this"})
    assert common.stamps("r1", turns=True, additions=additions, warn_at="1.5x",
                         notes_dir="/notes") == {
        "MOXI_TURNS_COMMANDS": "exit", "MOXI_X": "1", "MOXI_USAGE_WARN_AT": "1.5x",
        "MOXI_NOTES_DIR": "/notes", "MOXI_LAUNCHER_REQUEST": "r1"}


def test_a_fork_stamp_uses_the_new_turns_interface_and_skips_an_old_turns(monkeypatch):
    asked = []
    real = modules.load

    def load(name, *, interface=None):
        asked.append((name, interface))
        if name == "turns" and interface == 3:
            return SimpleNamespace(ok=False, api=SimpleNamespace())
        return real(name, interface=interface)

    monkeypatch.setattr(modules, "load", load)
    assert common.stamps("r1", fork_of=SID) == {"MOXI_LAUNCHER_REQUEST": "r1"}
    assert asked == [("turns", 3)]


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_every_fork_harness_stamps_its_parent_session(harness):
    if harness == "claude":
        got = claude.compose({"harness": harness, "cwd": "/work"}, ctx(fork_of=SID))
    else:
        got = codex.compose(
            {"harness": harness, "cwd": "/work"},
            ctx(session_id=None, fork_of=SID, mode="host", host="/host",
                modules=frozenset({"turns"})),
        )
    assert got.env["MOXI_TURNS_FORK_OF"] == SID


def test_a_value_for_a_module_that_cannot_load_is_not_stamped_and_the_launch_goes_on(
        monkeypatch):
    # A replayed row can carry warn_at or notes_dir after usage or notes was removed.
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=False, api=None) if name in ("usage", "notes")
        else real(name, **kw)))
    assert common.stamps("r1", warn_at="1.5x", notes_dir="/notes") == {
        "MOXI_LAUNCHER_REQUEST": "r1"}
    assert common.option_stamps({"recycle_at_limit": "compact", "limit_at": "1x"}) == {}


@pytest.mark.parametrize("mode", ["automatic", "on-demand"])
def test_the_retired_subconscious_rows_stamp_nothing(mode):
    assert common.option_stamps({"subconscious": mode,
                                 "subconscious_route": "subagent"}) == {
        "MOXI_USAGE_CLI": "off"}


@pytest.mark.parametrize("harness, extra", [("claude", {}), ("codex", {})])
def test_a_launch_stamps_the_grant_only_with_turns(harness, extra):
    values = {"harness": harness, "cwd": "/work"}
    sid = SID if harness == "claude" else None
    warn = {"MOXI_USAGE_WARN_AT": "2x"}
    without = compose.compose(values, ctx(session_id=sid))
    assert without.env == {**warn, "MOXI_USAGE_CLI": "off", "MOXI_LAUNCHER_REQUEST": "r1"}
    with_turns = compose.compose(values, ctx(session_id=sid, modules=frozenset({"turns"}),
                                             host="/host"))
    assert with_turns.env == {"MOXI_TURNS_COMMANDS": "exit", **warn,
                              "MOXI_USAGE_CLI": "off", "MOXI_LAUNCHER_REQUEST": "r1"}


@pytest.mark.parametrize(("values", "warm"), [
    ({"keep_warm": "on"}, True),
    ({"keep_warm": "off"}, False),
    ({"target": "headless", "keep_warm": "off"}, False),
    ({"target": "headless", "keep_warm": "on"}, True),
    # The resolver left the row out: the install doesn't offer it, and it reads off.
    ({}, False),
])
def test_a_claude_launch_is_stamped_and_told_keep_warm_only_when_made_on(values, warm):
    got = claude.compose({"harness": "claude", "cwd": "/work", **values}, ctx(brief="b"))
    assert (got.env.get(common.KEEP_WARM_ENV) == "on") is warm
    assert ("keep warm:     " + common.KEEP_WARM_LINE in got.prompt_file.text) is warm
    assert got.values["keep_warm"] == values.get("keep_warm", "off")


def test_the_rows_that_stamp():
    values = {"harness": "codex", "cwd": "/work", "warn_at": "1x", "notes_dir": "/n"}
    got = codex.compose(values, ctx(session_id=None))
    assert got.env == {"MOXI_USAGE_WARN_AT": "1x", "MOXI_NOTES_DIR": "/n",
                       "MOXI_USAGE_CLI": "off", "MOXI_LAUNCHER_REQUEST": "r1"}


def test_the_additions_env_goes_in_only_for_claude_without_comms():
    additions = Additions(env={"MOXI_TURNS_COMMANDS": "exit", "MOXI_EXTRA": "1"})
    values = {"harness": "claude", "cwd": "/work"}
    plain = claude.compose(values, ctx(modules=frozenset({"turns"}), additions=additions))
    assert plain.env["MOXI_EXTRA"] == "1"
    wrapped = claude.compose({**values, "identity": "p"},
                             ctx(modules=frozenset({"turns", "comms"}), additions=additions))
    assert "MOXI_EXTRA" not in wrapped.env


@pytest.mark.parametrize("target", ["headless", "slot", "terminal"])
def test_the_childs_env_is_the_scrubbed_caller_with_the_stamps(target):
    composition = compose.compose({"harness": "claude", "cwd": "/work", "target": target},
                                  ctx(brief="Check the work."))
    env = common.child_env(CALLER, composition, frozenset({"MOXI_LAUNCHER_REQUEST"}),
                             is_windows=False)
    assert env["MOXI_LAUNCHER_REQUEST"] == "r1" and env["PATH"] == "/usr/bin"
    assert not any(name.startswith("CLAUDE") for name in env) and "AI_AGENT" not in env
    assert "MOXI_RUN_UNIT" not in env and env["INVOCATION_ID"] == "systemd-owned"
    # A launch records the stamps only, never the caller's environment.
    assert composition.env == {"MOXI_USAGE_WARN_AT": "2x", "MOXI_USAGE_CLI": "off",
                               "MOXI_LAUNCHER_REQUEST": "r1"}


def test_the_childs_env_applies_the_launch_roots_before_the_scrub():
    values = {"harness": "claude", "cwd": "/work", "profile_dir": "/profiles/second",
              "usage_state_home": "/usage/second"}
    composition = compose.compose(values, ctx())
    env = common.child_env({"CLAUDE_CONFIG_DIR": "/profiles/main",
                            "MOXI_USAGE_STATE_HOME": "/usage/main"}, composition,
                           modules.session_env(), is_windows=False)
    assert env["CLAUDE_CONFIG_DIR"] == "/profiles/second"
    assert env["MOXI_USAGE_STATE_HOME"] == "/usage/second"


# -- sizes ----------------------------------------------------------------------------------


def test_a_brief_past_the_cap_is_refused_and_one_at_the_cap_is_kept_whole():
    values = {"harness": "claude", "cwd": "/work"}
    links = frozenset({"turns"})            # the brief is the first turn, off the argv
    at_cap = "é" * (store.CAP // 2)
    got = claude.compose(values, ctx(modules=links, brief=at_cap))
    assert got.first.endswith(at_cap)
    with pytest.raises(store.TooLarge) as refused:
        claude.compose(values, ctx(modules=links, brief=at_cap + "x"))
    assert refused.value.field == "brief"


def test_values_and_argv_past_the_cap_are_refused():
    with pytest.raises(store.TooLarge) as refused:
        claude.compose({"harness": "claude", "cwd": "/work",
                        "instructions": "x" * store.CAP}, ctx())
    assert refused.value.field == "values_json"
    with pytest.raises(store.TooLarge) as refused:
        common.check_sizes(["claude", "y" * store.CAP], values={}, is_windows=False)
    assert refused.value.field == "argv_json" and refused.value.largest is None


def test_a_brief_under_its_cap_that_fills_values_json_is_named_in_the_refusal():
    # The inline brief is kept in values_json as well, so one under its own cap can
    # still fill it: the refusal names the brief as what to shorten.
    brief = "b" * (store.CAP - 100)
    with pytest.raises(store.TooLarge) as refused:
        common.check_sizes(["claude"], values={"harness": "claude", "brief": brief,
                                               "instructions": "i" * 200},
                           brief=brief, is_windows=False)
    assert refused.value.field == "values_json"
    assert refused.value.largest == ("brief", len(brief) + 2)
    assert f"the largest part brief ({len(brief) + 2} bytes)" in str(refused.value)


def test_one_word_past_the_system_limit_is_refused():
    common.check_sizes(["claude"], values={}, env={"X": "a" * (common.WORD - 3)},
                       is_windows=False)
    with pytest.raises(common.TooLong, match="variable X"):
        common.check_sizes(["claude"], values={}, env={"X": "a" * (common.WORD - 2)},
                           is_windows=False)


def test_on_windows_an_env_value_past_the_limit_is_refused():
    name = "OPENCODE_CONFIG_CONTENT"
    common.check_sizes(["claude"], values={},
                       env={name: "a" * (common.WINDOWS_LINE - 30)}, is_windows=True)
    with pytest.raises(common.TooLong, match=f"variable {name}"):
        common.check_sizes(["claude"], values={},
                           env={name: "a" * common.WINDOWS_LINE}, is_windows=True)


def test_on_windows_the_whole_line_is_limited():
    brief = "w" * (common.WINDOWS_LINE - 200)
    values = {"harness": "codex", "cwd": "/work"}
    codex.compose(values, ctx(session_id=None, brief=brief[:20_000], windows=True))
    with pytest.raises(common.TooLong, match="the command line"):
        codex.compose(values, ctx(session_id=None, brief=brief + "w" * 400, windows=True))


# -- the limit mark -------------------------------------------------------------------------


@pytest.mark.parametrize("values", [
    {"warn_at": "2x"}, {"warn_at": "1.5x", "limit_at": "1x"}, {"warn_at": "off"}, {}])
def test_a_row_recorded_with_the_retired_compact_stamps_no_crossing(values):
    stamped = {"MOXI_USAGE_CLI": "off"}
    assert common.option_stamps({"recycle_at_limit": "compact", **values}) == stamped
    assert common.option_stamps({"recycle_at_limit": "off", **values}) == stamped


#: A Claude slot launch in a folder, which can recycle itself once it relaunches at a mark.
SLOT_LAUNCH = {"harness": "claude", "target": "slot", "cwd": "/work",
               "recycle_at_limit": "relaunch"}
#: turns' variable for the old-code line, and what an armed launch stamps under it.
LINE_ENV = "MOXI_TURNS_OLD_CODE_LINE"
ASKED = {LINE_ENV: selfrecycle.OLD_CODE_LINE}


@pytest.fixture
def slot_here(monkeypatch):
    """slots runs here and notes is not installed, so the launcher keeps the handoffs."""
    from moxi_launcher import catalog

    monkeypatch.setattr(catalog, "slots_here", lambda: True)
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))


@pytest.mark.parametrize("warn_at", ["1x", "1.5x", "2x"])
def test_a_relaunch_launch_crosses_at_its_warn_at(slot_here, warn_at):
    # The relaunch line rides on usage's warning.
    values = {**SLOT_LAUNCH, "warn_at": warn_at}
    assert common.limit_mark(values) == warn_at
    assert common.relaunch_holds(values)
    assert common.option_stamps(values) == {"MOXI_USAGE_CROSSING_AT": warn_at,
                                            "MOXI_USAGE_CLI": "off", **ASKED}


@pytest.mark.parametrize("change", [
    {"target": "terminal"}, {"harness": "codex"}, {"scratch": True}, {"warn_at": "off"},
    {"warn_at": ""}, {"recycle_at_limit": "off"}])
def test_a_relaunch_launch_that_cannot_recycle_itself_is_not_stamped(slot_here, change):
    values = {**SLOT_LAUNCH, "warn_at": "2x", **change}
    assert not common.relaunch_holds(values)
    # A launch with no mark is never told, and still may relaunch itself after an update.
    assert common.option_stamps(values) == {"MOXI_USAGE_CLI": "off",
                                            **(ASKED if "warn_at" in change else {})}


def test_a_relaunch_launch_where_slots_do_not_run_is_not_stamped(slot_here, monkeypatch):
    from moxi_launcher import catalog

    monkeypatch.setattr(catalog, "slots_here", lambda: False)
    assert common.option_stamps({**SLOT_LAUNCH, "warn_at": "2x"}) == {"MOXI_USAGE_CLI": "off"}


def test_a_relaunch_launch_with_no_notes_dir_is_not_stamped(slot_here, monkeypatch):
    # notes installed and giving the folder no notes directory: no handoff folder.
    from moxi_launcher import handoffs

    def homeless(cwd, **kw):
        raise handoffs.NoNotesDir(cwd)

    monkeypatch.setattr(handoffs, "handoff_dir", homeless)
    assert common.option_stamps({**SLOT_LAUNCH, "warn_at": "2x"}) == {"MOXI_USAGE_CLI": "off"}


def test_a_config_naming_a_default_mark_moves_no_launch_mark():
    # usage keeps no default mark; a config still naming one is refused by usage and read
    # by no launch.
    path = Layout("usage").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[marks]\ndefault = "1.5x"\n', encoding="utf-8")
    assert common.limit_mark({"recycle_at_limit": "relaunch", "warn_at": ""}) == ""
    assert common.option_stamps({"recycle_at_limit": "relaunch", "warn_at": ""}) == {
        "MOXI_USAGE_CLI": "off"}


# -- asked to restart after an update -------------------------------------------------------


#: The launches the line is weighed for: each change to `SLOT_LAUNCH`, by name.
ASK_CASES = {
    "warn-1x": {"warn_at": "1x"},
    "warn-1.5x": {"warn_at": "1.5x"},
    "warn-2x": {"warn_at": "2x"},
    "warn-off": {"warn_at": "off"},
    "warn-unset": {},
    "terminal": {"target": "terminal"},
    "codex": {"harness": "codex"},
    "scratch": {"scratch": True},
    "relaunch-off": {"recycle_at_limit": "off"},
    "relaunch-compact": {"recycle_at_limit": "compact"},
    "relaunch-unset": {"recycle_at_limit": None},
}


def asked_case(case: str) -> dict:
    values = {**SLOT_LAUNCH, **ASK_CASES[case]}
    return {name: value for name, value in values.items() if value is not None}


@pytest.mark.parametrize("case", ["warn-1x", "warn-1.5x", "warn-2x", "warn-off",
                                  "warn-unset"])
def test_a_launch_that_may_relaunch_itself_is_asked_whatever_its_mark(slot_here, case):
    values = asked_case(case)
    assert common.relaunch_armed(values)
    assert common.option_stamps(values)[LINE_ENV] == selfrecycle.OLD_CODE_LINE


@pytest.mark.parametrize("case", ["terminal", "codex", "scratch", "relaunch-off",
                                  "relaunch-compact", "relaunch-unset"])
def test_a_launch_that_may_not_relaunch_itself_is_not_asked(slot_here, case):
    assert LINE_ENV not in common.option_stamps(asked_case(case))


def test_a_launch_where_slots_do_not_run_is_not_asked(slot_here, monkeypatch):
    from moxi_launcher import catalog

    monkeypatch.setattr(catalog, "slots_here", lambda: False)
    assert LINE_ENV not in common.option_stamps(SLOT_LAUNCH)


def test_a_launch_with_no_handoffs_dir_is_not_asked(slot_here, monkeypatch):
    from moxi_launcher import handoffs

    def homeless(cwd, **kw):
        raise handoffs.NoNotesDir(cwd)

    monkeypatch.setattr(handoffs, "handoff_dir", homeless)
    assert LINE_ENV not in common.option_stamps(SLOT_LAUNCH)


def test_relaunch_after_update_off_asks_no_launch(slot_here):
    assert common.option_stamps({**SLOT_LAUNCH, "warn_at": "2x"}, after_update=False) == {
        "MOXI_USAGE_CROSSING_AT": "2x", "MOXI_USAGE_CLI": "off"}
    assert common.option_stamps(SLOT_LAUNCH, after_update=False) == {"MOXI_USAGE_CLI": "off"}
    assert ctx(relaunch_after_update=False).options(SLOT_LAUNCH) == {"MOXI_USAGE_CLI": "off"}
    assert ctx().options(SLOT_LAUNCH) == {"MOXI_USAGE_CLI": "off", **ASKED}


@pytest.mark.parametrize("offered", [None, 9])
def test_a_launch_without_a_turns_that_gives_the_line_is_not_asked(slot_here, monkeypatch,
                                                                   offered):
    # No turns at all, or a turns whose newest interface is older than the line's.
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=offered is not None and kw.get("interface", 0) <= offered,
                        api=real(name, interface=offered).api if offered else None,
                        reason="not offered")
        if name == "turns" else real(name, **kw)))
    assert common.option_stamps(SLOT_LAUNCH) == {"MOXI_USAGE_CLI": "off"}


@pytest.mark.parametrize("case", sorted(ASK_CASES))
@pytest.mark.parametrize("where", ["here", "no-slots", "no-handoffs"])
def test_the_line_is_stamped_exactly_where_the_launch_may_relaunch_itself(
        slot_here, monkeypatch, case, where):
    # The one test decides both who is asked and whose relaunch the arm accepts.
    from moxi_launcher import catalog, handoffs

    if where == "no-slots":
        monkeypatch.setattr(catalog, "slots_here", lambda: False)
    if where == "no-handoffs":
        def homeless(cwd, **kw):
            raise handoffs.NoNotesDir(cwd)

        monkeypatch.setattr(handoffs, "handoff_dir", homeless)
    values = asked_case(case)
    armed = selfrecycle.missing(harness=values["harness"], target=values["target"],
                                in_slot=values["target"] == "slot", cwd=values["cwd"],
                                values=values, source=None) is None
    assert (LINE_ENV in common.option_stamps(values)) is armed
    row = SimpleNamespace(harness=values["harness"], target=values["target"], slot="3",
                          cwd=values["cwd"], values=values)
    assert (selfrecycle.missing_of_row(row) is None) is armed


def test_one_composed_launch_carries_the_line_into_its_childs_env(slot_here):
    composition = claude.compose(dict(SLOT_LAUNCH), ctx())
    assert composition.env[LINE_ENV] == selfrecycle.OLD_CODE_LINE
    child = common.child_env({"PATH": "/usr/bin"}, composition, modules.session_env(),
                             is_windows=False)
    assert child[LINE_ENV] == selfrecycle.OLD_CODE_LINE
    off = claude.compose(dict(SLOT_LAUNCH), ctx(relaunch_after_update=False))
    assert LINE_ENV not in off.env


def test_a_launch_from_inside_an_armed_session_has_no_line(slot_here):
    # The armed session's own line is scrubbed; a launch that isn't armed adds none.
    caller = {"PATH": "/usr/bin", LINE_ENV: selfrecycle.OLD_CODE_LINE}
    composition = claude.compose({"harness": "claude", "cwd": "/work"}, ctx())
    child = common.child_env(caller, composition, modules.session_env(), is_windows=False)
    assert LINE_ENV not in child and LINE_ENV not in composition.env


def test_the_launch_reads_relaunch_after_update_only_for_a_relaunch_launch(monkeypatch):
    from moxi_launcher import settings

    read = []
    monkeypatch.setattr(compose.settings, "current", lambda: read.append(1) or {
        "compaction.enabled": False, "relaunch.after_update": False})
    found = compose.context({"harness": "claude", "cwd": "/work"}, request_id="r1",
                            by="ann", modules=frozenset())
    assert found.relaunch_after_update is True and len(read) == 1
    found = compose.context({**SLOT_LAUNCH}, request_id="r1", by="ann",
                            modules=frozenset())
    assert found.relaunch_after_update is False
    assert settings.schema().keys["relaunch.after_update"].default is True


# -- a memory snapshot seat -----------------------------------------------------------------

#: A seat's stamps as memory's plan and the notes stamp give them.
SEAT_STAMPS = {
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "MOXI_MEMORY_CACHE_HOME": "/snap/runs/r1/cache",
    "MOXI_MEMORY_CONFIG_HOME": "/snap/config/memory",
    "MOXI_MEMORY_DATA_HOME": "/snap/data",
    "MOXI_MEMORY_RUNTIME_DIR": "/snap/runs/r1/runtime",
    "MOXI_MEMORY_SNAPSHOT": "/snap/runs/r1",
    "MOXI_MEMORY_STATE_HOME": "/snap/runs/r1/state",
    "MOXI_NOTES_CONFIG_HOME": "/snap/config/notes",
    "MOXI_NOTES_DIR": "/snap/notes/proj",
    "MOXI_SESSIONS_CONFIG_HOME": "/snap/config/sessions",
}
#: A caller holding its own value of each, and the live notes folder.
SEAT_CALLER = {**CALLER, **{name: f"/live/{name.lower()}" for name in SEAT_STAMPS}}


def _seat():
    from moxi_launcher import memory_seat

    return memory_seat.Seat(name="p5", snapshot="p5", work_dir="/work",
                            seat_dir="/snap/runs/r1/work/proj", run_dir="/snap/runs/r1",
                            stamps=dict(SEAT_STAMPS), notes_dir="/notes/proj")


@pytest.mark.parametrize("values", [
    {"harness": "claude"}, {"harness": "codex"}, {"harness": "pi"},
    {"harness": "opencode"}, {"harness": "codex", "target": "acp"},
    {"harness": "copilot", "target": "acp"},
], ids=lambda v: "-".join(v.values()))
def test_every_seat_variable_reaches_the_child_after_the_scrub(values):
    values = {**values, "cwd": "/work", "notes_dir": "/notes/proj"}
    composition = compose.compose(values, ctx(seat=_seat(), modules=frozenset({"notes"}),
                                              acp_host="/env/bin/moxi-turns-acp-host",
                                              moxi="moxi"))
    env = common.child_env(SEAT_CALLER, composition, modules.session_env(),
                           is_windows=False)
    for name, value in SEAT_STAMPS.items():
        assert env[name] == value, name
    # The notes folder the child is told is the frozen copy, never the live one.
    assert env["MOXI_NOTES_DIR"] == "/snap/notes/proj"


def test_a_launch_on_no_snapshot_outside_a_seat_has_todays_env():
    from moxi_launcher import memory_seat

    values = {"harness": "claude", "cwd": "/work"}
    assert memory_seat.plan(values, request_id="r1", env=CALLER,
                            links=frozenset({"memory", "notes"}), harness="claude") is None
    composition = compose.compose(values, ctx())
    seated = compose.compose(values, ctx(seat=None))
    assert composition.env == seated.env == {"MOXI_USAGE_WARN_AT": "2x",
                                             "MOXI_USAGE_CLI": "off",
                                             "MOXI_LAUNCHER_REQUEST": "r1"}
    assert composition.seat is None


# -- the stop -------------------------------------------------------------------------------


#: A relaunch launch warned at 2x that stops at 2.5x.
STOP_LAUNCH = {**SLOT_LAUNCH, "warn_at": "2x", "stop_at": "2.5x"}


def test_a_stop_stamps_its_mark_and_the_launchs_handoff_dir(slot_here):
    from moxi_launcher import handoffs

    handoff_dir = str(handoffs.own_handoffs_dir(create=False))
    assert common.stop_holds(STOP_LAUNCH)
    assert common.option_stamps(STOP_LAUNCH) == {
        "MOXI_USAGE_CROSSING_AT": "2x", "MOXI_USAGE_STOP_AT": "2.5x",
        "MOXI_USAGE_STOP_HANDOFFS": handoff_dir, "MOXI_USAGE_CLI": "off", **ASKED}
    # Naming the handoff folder doesn't make it.
    assert not handoffs.own_handoffs_dir(create=False).exists()


def test_the_stops_handoff_dir_is_the_one_notes_gives_the_launch(slot_here, monkeypatch):
    from pathlib import Path

    from moxi_launcher import handoffs

    asked = []

    def notes_handoff_dir(cwd, **kw):
        asked.append((cwd, kw.get("notes_dir"), kw.get("create")))
        return Path("/notes/work/handoffs")

    monkeypatch.setattr(handoffs, "handoff_dir", notes_handoff_dir)
    stamped = common.option_stamps({**STOP_LAUNCH, "notes_dir": "/notes/work"})
    assert stamped["MOXI_USAGE_STOP_HANDOFFS"] == str(Path("/notes/work/handoffs"))
    assert ("/work", "/notes/work", False) in asked


@pytest.mark.parametrize("change", [
    {"stop_at": ""}, {"target": "terminal"}, {"harness": "codex"}, {"scratch": True},
    {"recycle_at_limit": "off"}, {"recycle_at_limit": "compact"}, {"warn_at": "off"},
    {"warn_at": ""}, {"stop_at": "2x"}, {"stop_at": "1.5x"}, {"stop_at": "2.5"}])
def test_a_launch_whose_stop_cannot_act_stamps_no_stop(slot_here, change):
    # A launch is refused before it gets here; a replay whose relaunch no longer holds,
    # or a row that holds a stop_at no longer taken, stamps no stop.
    values = {**STOP_LAUNCH, **change}
    assert not common.stop_holds(values)
    stamped = common.option_stamps(values)
    assert "MOXI_USAGE_STOP_AT" not in stamped and "MOXI_USAGE_STOP_HANDOFFS" not in stamped


def test_a_stop_where_slots_do_not_run_is_not_stamped(slot_here, monkeypatch):
    from moxi_launcher import catalog

    monkeypatch.setattr(catalog, "slots_here", lambda: False)
    assert common.option_stamps(STOP_LAUNCH) == {"MOXI_USAGE_CLI": "off"}


def test_a_usage_without_the_stop_gets_no_stop_stamps(slot_here, monkeypatch):
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=False, api=None) if name == "usage" and kw.get("interface") == 3
        else real(name, **kw)))
    assert common.option_stamps(STOP_LAUNCH) == {"MOXI_USAGE_CROSSING_AT": "2x",
                                                 "MOXI_USAGE_CLI": "off", **ASKED}


def usage_offering(monkeypatch, *interfaces: int) -> None:
    """Fake a usage that offers `interfaces` alone, with the two stamps' names."""
    api = SimpleNamespace(STOP_ROOT_ENV="MOXI_USAGE_STOP_ROOT",
                          STOP_AT_COMMIT_ENV="MOXI_USAGE_STOP_AT_COMMIT")
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=kw.get("interface") in interfaces,
                        api=api if kw.get("interface") in interfaces else None)
        if name == "usage" else real(name, **kw)))


def test_the_hand_in_root_and_commit_switch_are_stamped_where_usage_offers_them(
        monkeypatch):
    values = {"hand_in_root": "/rounds/r", "stop_at_commit": True}
    usage_offering(monkeypatch, 11, 13)
    assert common.option_stamps(values) == {"MOXI_USAGE_STOP_ROOT": "/rounds/r",
                                            "MOXI_USAGE_STOP_AT_COMMIT": "1"}
    assert common.option_stamps({"hand_in_root": "", "stop_at_commit": False}) == {}


def test_a_usage_that_offers_neither_name_gets_neither_stamp(monkeypatch):
    values = {"hand_in_root": "/rounds/r", "stop_at_commit": True}
    usage_offering(monkeypatch, 11)
    assert common.option_stamps(values) == {"MOXI_USAGE_STOP_ROOT": "/rounds/r"}
    usage_offering(monkeypatch)
    assert common.option_stamps(values) == {}


def test_a_launch_from_a_stopped_session_scrubs_the_stop_stamps():
    caller = {"PATH": "/usr/bin", "MOXI_USAGE_STOP_AT": "2.5x",
              "MOXI_USAGE_STOP_AT_COMMIT": "1", "MOXI_USAGE_STOP_ROOT": "/rounds/r",
              "MOXI_USAGE_STOP_HANDOFFS": "/handoffs"}
    assert common.scrub(caller, modules.session_env(), is_windows=False) == {
        "PATH": "/usr/bin"}


# -- the modules of the launch's own mode ---------------------------------------------------

#: The modules installed for the module cuts below.
INSTALLED = frozenset({"comms", "projects", "slots", "turns"})


def _modules(harness: str, target: str) -> frozenset[str]:
    values = {"harness": harness, "target": target}
    return compose.context(values, request_id="r1", modules=INSTALLED, env={}).modules


def test_context_cuts_the_installed_modules_by_the_links_of_the_launchs_target(
        monkeypatch):
    from test_catalog_fields import install_acp, no_acp_reads

    install_acp(monkeypatch)
    no_acp_reads(monkeypatch)
    assert _modules("toy", "acp") == {"comms", "projects", "slots"}
    for target in ("terminal", "slot", "headless"):
        assert _modules("toy", target) == {"projects", "slots"}, target


def test_a_terminal_modes_links_reach_the_composer_and_the_headless_mode_keeps_the_files(
        monkeypatch):
    from moxi_launcher import catalog
    from moxi_launcher.compose import plain
    from test_catalog_fields import install_terminal_links

    install_terminal_links(monkeypatch)
    for target in ("terminal", "slot"):
        assert _modules("toy", target) == {"comms", "projects", "slots"}, target
        assert "director" in plain.launch_values("toy", {}, target), target
        assert "director" in catalog.offered("toy", lambda _m: True, target), target
    assert _modules("toy", "headless") == {"projects", "slots"}
    assert "director" not in plain.launch_values("toy", {}, "headless")
    # With no target, the file's links.
    assert "director" not in plain.launch_values("toy", {})
    assert catalog.linked("toy") == ("slots", "projects")


def _named(harness: str, target: str, cwd: str):
    from moxi_launcher.compose import plain

    values = {"harness": harness, "target": target, "identity": "x", "cwd": cwd}
    context = Context(request_id="r1", actor="ann", runs_dir="/runs")
    return plain.compose(values, context)


def test_the_harness_and_the_target_both_reach_the_answer_to_not_carried(
        monkeypatch, tmp_path):
    from moxi_launcher.compose import plain
    from test_catalog_fields import install_terminal_links

    install_terminal_links(monkeypatch)
    real = plain.not_carried

    def lifted(harness, name, target=None):
        if harness == "toy" and target in ("terminal", "slot"):
            return None
        return real(harness, name, target)

    monkeypatch.setattr(plain, "not_carried", lifted)
    for target in ("terminal", "slot"):
        assert _named("toy", target, str(tmp_path)).target == target
    with pytest.raises(plain.NotCarried) as caught:
        _named("toy", "headless", str(tmp_path))
    assert (caught.value.problem, caught.value.hint) == (
        "toy launches take no comms name: comms reaches Claude and Codex sessions only",
        "leave identity out of a toy launch")
    with pytest.raises(plain.NotCarried) as caught:
        _named("grok", "headless", str(tmp_path))
    assert caught.value.problem.startswith("grok launches take no comms name")
    for target in ("terminal", "slot"):
        # A named Grok launch here runs behind comms' terminal wrapper, which this
        # context doesn't offer.
        with pytest.raises(plain.common.NotYet) as caught:
            _named("grok", target, str(tmp_path))
        assert "terminal wrapper" in caught.value.problem, target


# -- the safety limit on context ------------------------------------------------------------


SAFETY_ENV = "MOXI_USAGE_SAFETY_AT"


def safety(monkeypatch, limit=60, *, offered=True):
    """usage as `modules.load` gives it: at the safety's interface a stand-in whose
    `safety_limit_percent` gives `limit` (or raises it, an exception), or with `offered`
    False a usage that lacks the interface; any other load as it is."""
    real = modules.load

    def read(*, env=None):
        if isinstance(limit, BaseException):
            raise limit
        return limit

    def load(name, **kw):
        if name == "usage" and kw.get("interface") == catalog.SAFETY_USAGE_INTERFACE:
            if not offered:
                return SimpleNamespace(ok=False, api=None)
            return SimpleNamespace(ok=True, api=SimpleNamespace(
                SAFETY_AT_ENV=SAFETY_ENV, safety_limit_percent=read))
        return real(name, **kw)

    monkeypatch.setattr(modules, "load", load)


def composed(harness: str, warn_at: str, tmp_path):
    values = {"harness": harness, "cwd": str(tmp_path), "warn_at": warn_at}
    if harness == "claude":
        return claude.compose(values, ctx())
    if harness == "codex":
        return codex.compose(values, ctx(session_id=None))
    if harness == "opencode":
        return opencode.compose({**values, "target": "terminal"},
                                ctx(session_id=None, skills_dir="/state/skills"))
    if harness == "pi":
        return pi.compose(values, ctx(modules=frozenset({"turns"})))
    if harness == "acp":
        return acp.compose({**values, "harness": "claude", "target": "acp"},
                           ctx(session_id=None, acp_host="/env/bin/moxi-turns-acp-host"))
    # A plain harness takes no warn_at at all, and is stamped all the same.
    found = presets.resolve(presets.Request(typed={"harness": harness, "target": "terminal"},
                                            cwd=str(tmp_path)),
                            presets=presets.read(presets.path()),
                            available=lambda _module: False)
    return compose.compose(found.values, ctx(session_id=None, mode=found.mode,
                                             chosen=frozenset(found.chosen)))


@pytest.mark.parametrize("warn_at", ["off", "30%", "2x"])
@pytest.mark.parametrize("harness", ["claude", "codex", "opencode", "pi", "acp", "grok"])
def test_every_launch_is_stamped_with_the_safety_limit_whatever_its_warn_at(
        monkeypatch, tmp_path, harness, warn_at):
    safety(monkeypatch, 60)
    got = composed(harness, warn_at, tmp_path)
    assert got.env[SAFETY_ENV] == "60%"


def test_the_option_stamps_carry_the_limit_and_nothing_at_0(monkeypatch):
    safety(monkeypatch, 45)
    assert common.option_stamps({"warn_at": "off"})[SAFETY_ENV] == "45%"
    safety(monkeypatch, 0)
    assert SAFETY_ENV not in common.option_stamps({"warn_at": "2x"})


def test_a_usage_without_the_safety_stamps_nothing(monkeypatch, tmp_path):
    safety(monkeypatch, 60, offered=False)
    assert common.safety_stamp() == {}
    assert SAFETY_ENV not in composed("claude", "2x", tmp_path).env


def test_a_read_that_raises_is_logged_and_the_launch_goes_on_unstamped(
        monkeypatch, tmp_path, caplog):
    from moxi.config import ConfigError

    safety(monkeypatch, ConfigError("config.toml", "marks.safety_limit_percent", "81 is not 0 to 80",
                                    "set it from 0 to 80"))
    with caplog.at_level("WARNING", logger="moxi.launcher.compose"):
        got = composed("claude", "off", tmp_path)
    assert SAFETY_ENV not in got.env and got.argv
    assert any("safety limit on context is not stamped" in r.getMessage()
               and "81" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("limit", [0, 70])
def test_an_inherited_safety_stamp_is_scrubbed(monkeypatch, limit):
    safety(monkeypatch, limit)
    composition = compose.compose({"harness": "claude", "cwd": "/work"}, ctx())
    child = common.child_env({**CALLER, SAFETY_ENV: "50%"}, composition,
                             modules.session_env(), is_windows=False)
    assert child.get(SAFETY_ENV) == ("70%" if limit else None)
