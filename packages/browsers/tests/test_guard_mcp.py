"""The profile-open guard's MCP navigation, its admission (`guard.ready`), its judge's
answers and faults, and the doctor's `guard` row."""

from __future__ import annotations

import importlib
import logging
import types

import pytest

from moxi_browsers import doctor, guard, settings

SERVER = {"pw": "work"}


# --- MCP navigation ---------------------------------------------------------------------------

def test_a_navigation_for_an_associated_server_keeps_to_the_lists_and_the_sites(guarded):
    tool = "mcp__pw__browser_navigate"
    assert guarded(tool=tool, url="https://example.com/a", associations=SERVER) is None
    assert "deny list" in guarded(tool=tool, url="https://mail.google.com/",
                                  associations=SERVER)
    assert "outside profile work's sites" in guarded(tool=tool, url="https://other.test/",
                                                     associations=SERVER)


def test_a_new_tab_is_a_navigation_and_other_tab_actions_are_not(guarded):
    tool = "mcp__pw__browser_tabs"
    assert guarded(tool=tool, action="new", url="https://other.test/", associations=SERVER)
    assert guarded(tool=tool, action="select", url="https://other.test/",
                   associations=SERVER) is None
    assert guarded(tool=tool, action="list", associations=SERVER) is None


def test_a_server_no_association_names_passes_as_a_named_miss(guarded):
    assert guarded(tool="mcp__pw__browser_navigate", url="https://mail.google.com/") is None
    assert guarded(tool="mcp__other__browser_navigate", url="https://mail.google.com/",
                   associations=SERVER) is None


def test_each_harness_s_mcp_names_are_read(guarded):
    url = "https://other.test/"
    assert guarded(harness="codex", tool="pw__browser_navigate", url=url,
                   associations=SERVER)
    assert guarded(harness="opencode", tool="pw_browser_navigate", url=url,
                   associations=SERVER)
    assert guarded(harness="pi", tool="mcp__pw__browser_navigate", url=url,
                   associations=SERVER)
    assert guarded(harness="claude", tool="mcp__pw__browser_click", url=url,
                   associations=SERVER) is None


def test_a_navigation_without_a_url_passes(guarded):
    assert guarded(tool="mcp__pw__browser_navigate", associations=SERVER) is None
    assert guarded(tool="mcp__pw__browser_navigate", url="", associations=SERVER) is None


# --- the judge ---------------------------------------------------------------------------------

def _call(**kw):
    tool_call = importlib.import_module("moxi_turns.guards").ToolCall
    base = {"harness": "claude", "session_id": "s-1", "agent_id": None, "tool": "Bash",
            "input": {"command": "ls"}, "cwd": "/"}
    return tool_call(**{**base, **kw})


def test_the_judge_answers_turns_deny_or_none(monkeypatch):
    deny = importlib.import_module("moxi_turns.guards").Deny
    monkeypatch.setattr(guard, "decide", lambda call: "no")
    answer = guard.judge(_call())
    assert isinstance(answer, deny) and answer.reason == "no"
    monkeypatch.setattr(guard, "decide", lambda call: None)
    assert guard.judge(_call()) is None


def test_a_judge_that_can_t_check_raises_and_logs_once(monkeypatch, caplog):
    def broken(call):
        raise LookupError("no config")

    guard.reset()
    monkeypatch.setattr(guard, "decide", broken)
    with caplog.at_level(logging.WARNING, logger=guard.LOGGER):
        for _ in range(3):
            with pytest.raises(LookupError):
                guard.judge(_call())
    assert sum("could not check" in r.getMessage() for r in caplog.records) == 1
    guard.reset()


def test_the_guard_declares_that_turns_lets_an_unchecked_call_run():
    (one,) = importlib.import_module("moxi_browsers.guards").GUARDS
    assert one.on_error == "allow" and one.switch == guard.SWITCH


# --- admission ----------------------------------------------------------------------------------

def _on(by=("switch",)):
    return types.SimpleNamespace(by=by)


def _session(harness):
    return types.SimpleNamespace(session="s-1", harness=harness)


@pytest.fixture
def switched(account_places, monkeypatch):
    """Writes the account's config with the switch as given and fakes turns' loader."""
    def write(state=None, *, on: bool = True):
        account_places.config_file.parent.mkdir(parents=True, exist_ok=True)
        account_places.config_file.write_text(
            f"[guard]\nprofile_open = {'true' if on else 'false'}\n", encoding="utf-8")
        found = state if state is not None else ((_on(), None) if on else (None, None))
        monkeypatch.setattr(guard, "guard_state", lambda env=None: found)
        return account_places
    return write


@pytest.mark.parametrize("harness", ["copilot", ""])
def test_a_harness_the_guard_doesn_t_cover_is_refused(switched, harness):
    reason = guard.ready(switched(), _session(harness))
    assert "no guard for" in reason
    assert "only from antigravity, claude, codex, opencode, pi sessions" in reason


def test_an_off_guard_says_how_to_turn_it_on(switched):
    reason = guard.ready(switched(on=False), _session("pi"))
    assert "is off" in reason and "moxi config set browsers guard.profile_open true" in reason


def test_a_loader_problem_is_named(switched):
    places = switched(state=(None, "its guards do not load: ImportError: x"))
    assert "turns can't load" in guard.ready(places, _session("pi"))


def test_a_switch_turns_doesn_t_run_is_named(switched):
    places = switched(state=(None, None))
    assert "turns doesn't run it" in guard.ready(places, _session("opencode"))


def test_pi_and_opencode_are_ready_once_the_guard_runs(switched):
    places = switched()
    assert guard.ready(places, _session("pi")) == ""
    assert guard.ready(places, _session("opencode")) == ""


def test_codex_is_ready_only_where_the_launcher_stamped_it(switched, monkeypatch):
    places = switched()
    plain = importlib.import_module("moxi_turns.guards.plain_shell")
    monkeypatch.delenv(plain.LAUNCHER_REQUEST_ENV, raising=False)
    assert "wasn't started by Moxi's launcher" in guard.ready(places, _session("codex"))
    monkeypatch.setenv(plain.LAUNCHER_REQUEST_ENV, "req-1")
    assert guard.ready(places, _session("codex")) == ""


class _Found:
    def __init__(self, guards):
        self.guards = guards
        self.closed = False

    def close(self):
        self.closed = True


def _turns_finding(monkeypatch, found):
    seen = {}

    def turns(interface=None):
        seen["interface"] = interface
        return types.SimpleNamespace(find=lambda pid: found)

    monkeypatch.setattr(guard, "_turns", turns)
    return seen


def test_claude_is_ready_when_its_session_runs_the_guard(switched, monkeypatch):
    places = switched()
    found = _Found((guard.GUARD_ID, "turns.removal"))
    seen = _turns_finding(monkeypatch, found)
    assert guard.ready(places, _session("claude")) == ""
    assert seen["interface"] == guard.SESSION_GUARDS_INTERFACE and found.closed


@pytest.mark.parametrize(("guards", "words"), [
    (("turns.removal",), "started before the profile-open guard was on"),
    (None, "can't say which guards"),
])
def test_claude_that_doesn_t_run_the_guard_is_told_to_start_anew(switched, monkeypatch,
                                                                 guards, words):
    places = switched()
    _turns_finding(monkeypatch, _Found(guards))
    reason = guard.ready(places, _session("claude"))
    assert words in reason and "start a new session or clear this one" in reason


def test_claude_with_no_session_found_is_refused(switched, monkeypatch):
    places = switched()
    _turns_finding(monkeypatch, None)
    assert "finds no Claude session" in guard.ready(places, _session("claude"))


def test_the_loader_turns_the_guard_on_by_its_switch(tmp_path):
    from moxi.paths import Layout

    env = dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path),
               XDG_CONFIG_HOME=str(tmp_path / ".config"),
               APPDATA=str(tmp_path / "AppData" / "Roaming"),
               LOCALAPPDATA=str(tmp_path / "AppData" / "Local"),
               MOXI_HOME=str(tmp_path / ".moxi"))
    found, problem = guard.guard_state(env)
    assert found is None and problem is None
    config = Layout("browsers").config_file(env)
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("[guard]\nprofile_open = true\n", encoding="utf-8")
    found, problem = guard.guard_state(env)
    assert problem is None and found is not None and "switch" in found.by


# --- the doctor's row ----------------------------------------------------------------------------

def _row(places):
    return doctor.check_guard(places, settings.read_at(places))


def test_the_row_is_off_with_the_switch_off_and_names_the_command(switched):
    row = _row(switched(on=False))
    assert row.state == "off"
    assert "moxi config set browsers guard.profile_open true" in row.fix


def test_the_row_is_ok_naming_what_it_covers(switched):
    row = _row(switched())
    assert row.state == "ok"
    assert "antigravity, claude, codex, grok, muse, opencode, pi" in row.detail
    assert "launcher" in row.detail
    assert "on Antigravity whose session turns can't say runs the guard" in row.detail
    assert "on Grok, whose session's toolset and route can't be read yet" in row.detail
    assert "on Muse, whose running version isn't read yet" in row.detail


def test_the_row_fails_on_a_loader_problem_or_a_guard_turns_doesn_t_run(switched):
    from moxi.terminal import pasted_line

    row = _row(switched(state=(None, "broken")))
    assert (row.state, row.problem, row.fix_words, row.fix_command) == (
        "fail", "Turns can't load the profile-open guard, so agents' opens are refused",
        "Correct what turns' guard loader reports, which the detail names", None)
    row = _row(switched(state=(None, None)))
    assert "doesn't run it" in row.detail
    assert (row.state, row.problem, row.fix_words, row.fix_command) == (
        "fail", "The profile-open guard is on, but turns doesn't run it, so agents' opens are "
        "refused", "Write turns' hooks again, which makes it run the guard",
        pasted_line(["moxi", "install", "turns"]))


def test_the_row_fails_when_turns_is_not_installed(switched, monkeypatch):
    from moxi import modules

    places = switched()
    monkeypatch.setattr(modules, "available", lambda name: False)
    row = _row(places)
    assert row.state == "fail" and "turns is not installed" in row.detail
    from moxi.terminal import pasted_line

    assert (row.problem, row.fix_words, row.fix_command) == (
        "The profile-open guard is on, but without turns nothing runs it, so agents' opens "
        "are refused", "Install turns, which runs the guard",
        pasted_line(["moxi", "install", "turns"]))


def test_the_row_names_turns_list_when_it_turns_the_guard_on(switched):
    row = _row(switched(state=(_on(("list",)), None), on=False))
    assert row.state == "ok" and "guards.run" in row.detail
