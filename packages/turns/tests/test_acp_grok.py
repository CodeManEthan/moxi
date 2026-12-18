"""Grok Build's ACP profile: how the host knows it, the turns it begins by itself, what
the guards reach, and the settings files that change its permission mode."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_turns import doctor
from moxi_turns.acp import grok, profiles
from moxi_turns.acp.grok import PROFILE
from moxi_turns.acp.host import AcpHost, launch
from moxi_turns.endpoint import Endpoint
from moxi_turns.guards import Found, Guard, Loaded, On
from moxi_turns.guards.run import GuardRunner

FAKE = Path(__file__).with_name("fake_acp_agent.py")
MARK = "_x.ai/session_notification"


def found(calls, name="g", **more):
    given = {"name": name, "calls": calls, "deny": "no", **more}
    return On(Found(f"t.{name}", Guard(**given), "py", path="/g/t.py"), ("list",))


@pytest.fixture
def hosted(turns_env, tmp_path, monkeypatch):
    """A host on the fake agent under Grok's profile, with the guards given."""
    started = []

    def start(*, on=(), auth="xai.api_key,grok.com", env=None, **given):
        real = GuardRunner.__init__

        def init(self, harness, **kw):
            real(self, harness, **{**kw, "settings": lambda: ([], 3000),
                                   "load": lambda _on: Loaded(on=tuple(on))})

        monkeypatch.setattr(GuardRunner, "__init__", init)
        profile = replace(PROFILE, command=lambda _s, _e: (sys.executable, str(FAKE)))
        full = {**os.environ, "FAKE_ACP_AUTH_METHODS": auth, **(env or {})}
        host, endpoint = launch(profile, cwd=tmp_path, env=full, **given)
        started.append(endpoint)
        return host, endpoint

    yield start
    for endpoint in started:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def wait_for(read, timeout_s=5.0):
    deadline = time.monotonic() + timeout_s
    while not (got := read()):
        assert time.monotonic() < deadline, "it never came"
        time.sleep(0.01)
    return got


def emit(host, method, session_id, update):
    host._call("test/emit", {"method": method,  # noqa: SLF001 -- seam test
                             "params": {"sessionId": session_id, "update": update}})


# -- the launch ------------------------------------------------------------------------


def test_the_profile_is_registered_with_its_own_process():
    assert "grok" in profiles.names() and profiles.get("grok") is PROFILE
    assert PROFILE.command({}, {}) == ("grok", "agent", "--no-leader", "stdio")
    # Nothing private is sent: no client or session fields outside the standard.
    assert not PROFILE.client_meta and not PROFILE.session_meta({})


def test_a_session_updates_nothing_and_puts_its_instructions_on_the_first_prompt(
        hosted, tmp_path):
    log = tmp_path / "agent.jsonl"
    host, endpoint = hosted(instructions="the seat", env={"FAKE_ACP_LOG": str(log)})
    ended = endpoint.wait(endpoint.deliver("hello").id, "ended", 5)
    assert ended.outcome == "answer" and "the seat" in ended.answer
    frames = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    [new] = [f["params"] for f in frames if f.get("method") == "session/new"]
    assert set(new) == {"cwd", "mcpServers"}
    ended = endpoint.wait(
        endpoint.deliver("show-env GROK_DISABLE_AUTOUPDATER").id, "ended", 5)
    assert ended.answer == "answer:1"


@pytest.mark.parametrize("env", [{}, {"FAKE_ACP_AUTH_METHODS": "other"}])
def test_another_program_named_grok_is_refused_in_plain_words(hosted, env):
    with pytest.raises(Exception, match="did not answer as Grok Build does") as caught:
        hosted(auth="", env=env)
    assert "acp.commands" in str(caught.value)


def test_a_grok_that_exits_at_once_is_refused_the_same_way(turns_env, tmp_path):
    profile = replace(PROFILE, command=lambda _s, _e: (sys.executable, "-c", "pass"))
    with pytest.raises(Exception, match="did not answer as Grok Build does"):
        launch(profile, cwd=tmp_path)


def test_a_signed_out_grok_says_how_to_sign_in(hosted):
    with pytest.raises(ValueError, match="Grok Build is not signed in: run `grok`"):
        hosted(env={"FAKE_ACP_SIGNED_OUT": "1"})


def test_an_agent_that_never_answers_is_named_with_the_call(hosted, monkeypatch):
    real = AcpHost._call  # noqa: SLF001 -- seam test
    monkeypatch.setattr(AcpHost, "_call", lambda self, method, params=None, **_kw:
                        real(self, method, params, timeout_s=0.2))
    with pytest.raises(TimeoutError) as caught:
        hosted(env={"FAKE_ACP_SILENT": "initialize"})
    assert str(caught.value) == "Grok Build did not answer initialize within 0.2 s"


# -- the turns it begins by itself ---------------------------------------------------------


def test_the_idle_mark_ends_only_a_turn_grok_began_under_the_sessions_own_id(hosted):
    host, endpoint = hosted()
    chunk = {"sessionUpdate": "agent_message_chunk",
             "content": {"type": "text", "text": "the build ended"}}
    emit(host, "session/update", host.session_id, chunk)
    turn = wait_for(lambda: endpoint.ledger.open)
    emit(host, MARK, "child-1", {"sessionUpdate": "turn_completed"})
    emit(host, MARK, host.session_id, {"sessionUpdate": "subagent_started"})
    assert endpoint.ledger.open is turn
    emit(host, MARK, host.session_id,
         {"sessionUpdate": "turn_completed", "stop_reason": "end_turn"})
    wait_for(lambda: endpoint.ledger.open is None)
    last = endpoint._last_closed  # noqa: SLF001 -- seam test
    assert (last.outcome, last.answer) == ("answer", "the build ended")


def test_the_mark_before_a_prompts_answer_leaves_that_turn_to_the_answer(hosted):
    host, endpoint = hosted()
    delivery = endpoint.deliver("hold-me")
    wait_for(lambda: endpoint.ledger.open)
    emit(host, MARK, host.session_id, {"sessionUpdate": "turn_completed"})
    assert endpoint.ledger.open is not None
    host.cancel()
    assert endpoint.wait(delivery.id, "ended", 5).outcome == "aborted"


def test_a_subagents_updates_never_keep_the_session_busy(hosted):
    host, _ = hosted()
    emit(host, "session/update", "child-1", {"sessionUpdate": "tool_call", "toolCallId": "c"})
    assert wait_for(lambda: host.agents().busy()) == 1 and host.live().busy() is False


# -- permissions and guards ----------------------------------------------------------------


def test_a_request_no_guard_covers_waits_for_the_person(hosted):
    host, endpoint = hosted(on=[found({"claude": ("Bash",)})])
    delivery = endpoint.deliver("ask-permission")
    [record] = wait_for(endpoint.interactions)
    time.sleep(0.05)
    assert record["closed_at"] is None and endpoint.ledger.open is not None
    assert host.answer_interaction(record["interaction"], {"option": "no"})
    assert '"optionId": "no"' in endpoint.wait(delivery.id, "ended", 5).answer


def test_an_ask_step_guard_judges_a_request_by_its_acp_kind(hosted):
    _, endpoint = hosted(on=[found({"acp": ("execute",)}, step="ask")])
    ended = endpoint.wait(endpoint.deliver("ask-permission").id, "ended", 5)
    assert '"optionId": "no"' in ended.answer


@pytest.mark.parametrize("calls, more, why", [
    ({"acp": ("execute",)}, {}, "runs without asking"),
    ({"grok": ("run_terminal_command",)}, {}, "runs without asking"),
    ({"grok": ("run_terminal_command",)}, {"step": "ask"}, "Grok's tool names"),
    ({"acp": ("edit",)}, {"step": "ask", "who": "agents"}, "covers subagents"),
])
def test_a_guard_that_would_miss_calls_refuses_the_launch_by_name(hosted, calls, more, why):
    with pytest.raises(ValueError, match="t.g ") as caught:
        hosted(on=[found(calls, **more)])
    assert why in str(caught.value)


def test_a_guard_with_no_entry_for_grok_is_named_and_refuses_nothing(hosted, capfd):
    hosted(on=[found({"claude": ("Bash",)})])
    assert "judge nothing on Grok Build: t.g" in capfd.readouterr().err


# -- the settings files ----------------------------------------------------------------------


@pytest.fixture
def places(tmp_path, monkeypatch):
    """A home, and a repository with a folder two levels down to launch in."""
    monkeypatch.setattr(grok, "MANAGED", {sys.platform: str(tmp_path / "managed.json")})
    home, repo = tmp_path / "person", tmp_path / "outer" / "repo"
    cwd = repo / "a" / "b"
    cwd.mkdir(parents=True)
    (repo / ".git").mkdir()
    home.mkdir()
    env = {"HOME": str(home), "USERPROFILE": str(home)}

    def write(base_dir, data, name="settings.json"):
        path = base_dir / ".claude" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data),
                        encoding="utf-8")
        return path

    return SimpleNamespace(home=home, repo=repo, cwd=cwd, env=env, write=write,
                           check=lambda: grok.off_posture(str(cwd), env))


@pytest.mark.parametrize("where", ["home", "repo", "cwd"])
@pytest.mark.parametrize("name", grok.SETTINGS)
def test_each_file_grok_reads_is_checked_and_named(places, where, name):
    assert places.check() is None
    path = places.write(getattr(places, where),
                        {"permissions": {"defaultMode": "acceptEdits"}}, name)
    assert str(path) in places.check() and "'acceptEdits'" in places.check()


def test_the_managed_file_is_checked(places, tmp_path):
    (tmp_path / "managed.json").write_text('{"defaultMode": "bypassPermissions"}',
                                           encoding="utf-8")
    assert str(tmp_path / "managed.json") in places.check()


@pytest.mark.parametrize("mode", grok.OFF_MODES)
def test_every_mode_that_changes_what_asks_is_off_posture(places, mode):
    places.write(places.cwd, {"defaultMode": mode})
    assert repr(mode) in places.check()


@pytest.mark.parametrize("data", [
    {"permissions": {"defaultMode": "default"}},
    {"permissions": {"defaultMode": "default"}, "defaultMode": "bypassPermissions"},
    {"permissions": {"allow": ["Bash(ls)"]}}, {"defaultMode": 3}, [], "{broken", "",
])
def test_a_file_with_no_other_mode_is_on_posture(places, data):
    places.write(places.cwd, data)
    assert places.check() is None


def test_a_place_grok_does_not_read_is_left_out(places, tmp_path):
    places.write(places.repo.parent, {"defaultMode": "auto"})
    other = tmp_path / "claude"
    other.mkdir()
    places.write(other, {"defaultMode": "auto"})
    places.env["CLAUDE_CONFIG_DIR"] = str(other / ".claude")
    assert places.check() is None
    # Outside a repository only the launch's own folder is read.
    places.write(places.repo, {"defaultMode": "auto"})
    (places.repo / ".git").rmdir()
    assert places.check() is None


# -- the doctor ------------------------------------------------------------------------------


@pytest.fixture
def rows(monkeypatch):
    def read(on=(), run=None, command="/x/grok"):
        from moxi import proc

        from moxi_turns import guards

        seen = []

        def fake(argv, **kw):
            seen.append((tuple(argv), kw))
            return SimpleNamespace(returncode=0, stdout=b"grok 1.0.92\n", stderr=b"")

        monkeypatch.setattr(profiles, "_load", lambda: None)
        monkeypatch.setattr(profiles, "_PROFILES", {"grok": PROFILE})
        monkeypatch.setattr(doctor, "_found_command", lambda _word: command)
        monkeypatch.setattr(proc, "run", run or fake)
        monkeypatch.setattr(guards, "load", lambda **_kw: Loaded(on=tuple(on)))
        return {r.name: r for r in doctor._acp_rows({}, [])}, seen  # noqa: SLF001

    return read


def test_the_doctor_names_the_version_the_guards_and_the_terms(rows):
    got, seen = rows(on=[found({"claude": ("Bash",)})])
    assert got["ACP grok"].state == "ok" and "tested 1.0.92" in got["ACP grok"].detail
    [(argv, kw)] = seen
    assert argv == ("/x/grok", "--version") and kw["end_tree"] is True
    assert kw["env"]["GROK_DISABLE_AUTOUPDATER"] == "1"
    guard = got["ACP grok guards"]
    assert guard.state == "ok" and "judging nothing here: t.g" in guard.detail
    assert "terms" in got["ACP grok terms"].detail and "ACP grok sandbox" in got


def test_the_doctor_fails_a_guard_that_would_refuse_a_launch(rows):
    got, _ = rows(on=[found({"acp": ("execute",)})])
    assert got["ACP grok guards"].state == "fail"
    assert "t.g" in got["ACP grok guards"].detail


def test_the_doctor_says_plainly_that_the_version_command_hung(rows):
    def slow(argv, **_kw):
        raise subprocess.TimeoutExpired(argv, 5)

    got, _ = rows(run=slow)
    detail = got["ACP grok"].detail
    assert "did not end within 5 s" in detail and "TimeoutExpired" not in detail


def test_a_machine_without_grok_gets_one_off_row_of_its_own(rows):
    got, _ = rows(command=None)
    assert got["ACP grok"].state == "off"
    assert not {"ACP grok guards", "ACP grok terms", "ACP grok sandbox"} & set(got)
