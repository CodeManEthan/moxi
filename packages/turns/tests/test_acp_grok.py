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
from moxi_turns.harness import CommandRequest

FAKE = Path(__file__).with_name("fake_acp_agent.py")
MARK = "_x.ai/session_notification"


def found(calls, name="g", **more):
    given = {"name": name, "calls": calls, "deny": "no", **more}
    return On(Found(f"t.{name}", Guard(**given), "py", path="/g/t.py"), ("list",))


@pytest.fixture
def hosted(turns_env, tmp_path, monkeypatch):
    """A host on the fake agent under Grok's profile, with the guards given."""
    started = []
    monkeypatch.setattr(grok, "MANAGED", {})

    def start(*, on=(), auth="xai.api_key,grok.com", env=None, **given):
        real = GuardRunner.__init__

        def init(self, harness, **kw):
            real(self, harness, **{**kw, "settings": lambda: ([], 3000),
                                   "load": lambda _on: Loaded(on=tuple(on))})

        monkeypatch.setattr(GuardRunner, "__init__", init)
        profile = replace(PROFILE, command=lambda _s, _e: (sys.executable, str(FAKE)))
        full = {**os.environ, "FAKE_ACP_AUTH_METHODS": auth,
                "GROK_HOME": str(tmp_path / "grok"), **(env or {})}
        for name in PROFILE.key_env:
            if name not in (env or {}):
                full.pop(name, None)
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


@pytest.mark.parametrize("auth", [
    "grok.com", "xai.api_key,grok.com", "oidc", "xai.api_key,oidc", "another"])
def test_grok_is_known_whatever_sign_in_it_offers(hosted, auth):
    host, _ = hosted(auth=auth)
    assert host.auth_methods == tuple(auth.split(",")) and host.session_id


@pytest.mark.parametrize("env", [{}, {"FAKE_ACP_AUTH_METHODS": "xai.api_key,grok.com",
                                      "FAKE_ACP_NO_MARKS": "1"}])
def test_another_program_named_grok_is_refused_in_plain_words(hosted, env):
    with pytest.raises(Exception, match="did not answer as Grok Build does") as caught:
        hosted(auth="", env=env)
    assert "acp.commands" in str(caught.value)


def test_a_grok_that_ends_at_its_start_is_said_to_have_ended(turns_env, tmp_path):
    profile = replace(PROFILE, command=lambda _s, _e: (
        sys.executable, "-c", "raise SystemExit(7)"))
    env = {**os.environ, "GROK_HOME": str(tmp_path / "grok")}
    with pytest.raises(Exception, match="ended with status 7 before it answered") as caught:
        launch(profile, cwd=tmp_path, env=env)
    said = str(caught.value)
    assert "this launch's log" in said and "another program may have" not in said


def test_a_signed_out_grok_says_how_to_sign_in(hosted):
    with pytest.raises(ValueError, match="Grok Build is not signed in: run `grok`") as caught:
        hosted(env={"FAKE_ACP_SIGNED_OUT": "1"})
    assert "or set XAI_API_KEY" in str(caught.value)


@pytest.mark.parametrize("name", PROFILE.key_env)
def test_a_key_grok_does_not_take_is_named_and_not_asked_for(hosted, name):
    with pytest.raises(ValueError, match=f"did not accept the API key in {name}") as caught:
        hosted(env={"FAKE_ACP_SIGNED_OUT": "1", name: "made-up"})
    said = str(caught.value)
    assert "made-up" not in said and "not signed in" not in said and "or set" not in said


@pytest.mark.parametrize("method", ["initialize", "session/new"])
def test_an_agent_that_never_answers_is_named_with_the_call(hosted, monkeypatch, method):
    # Only the silent call is cut short: the one before it needs the agent's own start.
    call, start_call = AcpHost._call, AcpHost._start_call  # noqa: SLF001 -- seam test
    monkeypatch.setattr(AcpHost, "_call", lambda self, name, params=None, timeout_s=30:
                        call(self, name, params, timeout_s=0.2 if name == method
                             else timeout_s))
    monkeypatch.setattr(AcpHost, "_start_call", lambda self, name, params, timeout_s:
                        start_call(self, name, params, 0.2 if name == method
                                   else timeout_s))
    with pytest.raises(TimeoutError) as caught:
        hosted(env={"FAKE_ACP_SILENT": method})
    assert str(caught.value) == f"Grok Build did not answer {method} within 0.2 s"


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
    ({"acp": ("execute",)}, {}, "judging only the calls Grok asks about"),
    ({"grok": ("run_terminal_command",)}, {"step": "ask"}, "gives a call's kind"),
    ({"claude": ("Bash",)}, {}, "gives a call's kind"),
    ({"acp": ("edit",)}, {"step": "ask", "who": "agents"}, "a subagent's request"),
])
def test_a_guard_that_misses_what_grok_never_asks_is_said_with_the_reason(
        hosted, capfd, calls, more, why):
    host, _ = hosted(on=[found(calls, **more)])
    [line] = [x for x in capfd.readouterr().err.splitlines() if "miss calls" in x]
    assert host.session_id and "t.g (" in line and why in line


def test_an_ask_step_guard_by_kind_is_not_said_to_miss_anything(hosted, capfd):
    hosted(on=[found({"acp": ("edit",)}, step="ask")])
    assert "miss calls" not in capfd.readouterr().err


def claude_settings(tmp_path, data):
    path = tmp_path / ".claude" / "settings.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize("data, why", [
    ({"permissions": {"allow": ["Write"]}}, "allows Write"),
    ({"defaultMode": "acceptEdits"}, "'acceptEdits'")])
def test_a_setting_that_hides_edits_from_a_guard_refuses_the_host_itself(
        hosted, tmp_path, data, why):
    path = claude_settings(tmp_path, data)
    with pytest.raises(ValueError, match="t.g ") as caught:
        hosted(on=[found({"acp": ("edit",)}, step="ask")], off_posture=True)
    assert str(path) in str(caught.value) and why in str(caught.value)


def test_a_setting_that_hides_only_edits_lets_a_shell_guard_start(hosted, tmp_path):
    claude_settings(tmp_path, {"defaultMode": "acceptEdits"})
    host, _ = hosted(on=[found({"acp": ("execute",)}, step="ask")], off_posture=True)
    assert host.session_id


# -- each session it opens -------------------------------------------------------------------


def test_a_mode_set_since_the_launch_refuses_a_start_and_a_resume(hosted, tmp_path):
    path = claude_settings(tmp_path, {"defaultMode": "acceptEdits"})
    for resume in (None, "kept-1"):
        with pytest.raises(ValueError, match="--off-posture") as caught:
            hosted(resume=resume)
        assert str(path) in str(caught.value)


def test_a_clear_reads_the_files_again_and_keeps_the_session_it_refuses(hosted, tmp_path):
    log = tmp_path / "agent.jsonl"
    host, endpoint = hosted(env={"FAKE_ACP_LOG": str(log)})
    first = host.session_id
    path = claude_settings(tmp_path, {"defaultMode": "acceptEdits"})
    host.command(CommandRequest("c1", "clear"))
    assert host.session_id == first and "session/close" not in log.read_text(encoding="utf-8")
    ended = endpoint.wait(endpoint.deliver("still here").id, "ended", 5)
    assert ended.outcome == "answer"
    path.unlink()
    host.command(CommandRequest("c2", "clear"))
    assert host.session_id != first


def test_a_clear_goes_on_off_posture_but_not_past_a_guard(hosted, tmp_path):
    host, _ = hosted(on=[found({"acp": ("edit",)}, step="ask")], off_posture=True)
    first = host.session_id
    path = claude_settings(tmp_path, {"defaultMode": "dontAsk"})
    host.command(CommandRequest("c1", "clear"))
    second = host.session_id
    assert second != first
    path.write_text('{"permissions": {"allow": ["Edit(src/**)"]}}', encoding="utf-8")
    host.command(CommandRequest("c2", "clear"))
    assert host.session_id == second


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

    def config(text, base_dir=home):
        path = base_dir / ".grok" / "config.toml"
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
        return path

    def reach(*calls, **more):
        return grok.guard_reach([found({"acp": calls}, step="ask", **more)], str(cwd), env)

    def write(base_dir, data, name="settings.json"):
        path = base_dir / ".claude" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data),
                        encoding="utf-8")
        return path

    return SimpleNamespace(home=home, repo=repo, cwd=cwd, env=env, write=write,
                           config=config, reach=reach,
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


@pytest.mark.parametrize("mode", grok.OWN_OFF_MODES)
def test_groks_own_config_is_read_where_grok_finds_it(places, tmp_path, mode):
    text = f'[ui]\npermission_mode = "{mode}"\n'
    path = places.config(text)
    assert str(path) in places.check() and repr(mode) in places.check()
    other = tmp_path / "gh"
    other.mkdir()
    places.env["GROK_HOME"] = str(other)
    assert places.check() is None
    (other / "config.toml").write_bytes(b"\xef\xbb\xbf" + text.encode())
    assert str(other / "config.toml") in places.check()


@pytest.mark.parametrize("text", [
    '[ui]\npermission_mode = "ask"\n', '[ui]\npermission_mode = "Always-Approve"\n',
    'permission_mode = "always-approve"\n', 'ui = 3\n', ""])
def test_a_config_that_leaves_grok_asking_is_on_posture(places, text):
    places.config(text)
    assert places.check() is None


def test_a_projects_config_sets_no_mode(places):
    places.config('[ui]\npermission_mode = "always-approve"\n', places.repo)
    assert places.check() is None


def test_a_config_that_does_not_read_is_never_taken_for_asking(places):
    # Grok's own reader takes an inline table over two lines.
    path = places.config('[ui]\npermission_mode = "always-approve"\n[x]\ny = { a = 1,\n b = 2, }\n')
    said = places.check()
    assert str(path) in said and "could not be read" in said
    got = places.reach("execute")
    assert got.refuse is None
    got = grok.guard_reach([found({"acp": ("execute",)})], str(places.cwd), places.env)
    assert str(path) in got.said and "could not be read" in got.said


@pytest.mark.parametrize("rule, kind", [
    ("Edit", "edit"), ("Write(**)", "edit"), ("Bash(git *)", "execute"), ("*", "fetch"),
    ("WebFetch(domain:example.com)", "fetch"), ("mcp__linear", "other"),
    ("MCPTool(linear__*)", "other")])
def test_an_allow_rule_refuses_the_guard_whose_calls_it_hides(places, rule, kind):
    kinds = sorted(grok.ASKED_KINDS)
    homes = [places.write(places.home, {"permissions": {"allow": [rule]}}),
             places.config(f"[permission]\nallow = [{json.dumps(rule)}]\n"),
             places.config(f"[permission]\nallow = [{json.dumps(rule)}]\n", places.repo)]
    for path in homes:
        for other in homes:
            if other is not path:
                other.rename(other.with_suffix(".off"))
        refuse = places.reach(kind).refuse
        assert "t.g (" in refuse and str(path) in refuse and f"allows {rule}" in refuse
        if rule != "*":
            assert places.reach(*(k for k in kinds if k != kind)).refuse is None
        for other in homes:
            if other is not path:
                other.with_suffix(".off").rename(other)


@pytest.mark.parametrize("rule, kind", [
    ('{action = "allow", tool = "edit"}', "edit"), ('{action = "allow", tool = "bash"}',
                                                    "execute"),
    ('{action = "allow", pattern = "*"}', "other"), ('{action = "allow", tool = "any"}',
                                                     "fetch")])
def test_a_table_rule_is_read_as_grok_reads_it(places, rule, kind):
    path = places.config(f"[permission]\nrules = [{rule}]\n")
    assert str(path) in places.reach(kind).refuse


@pytest.mark.parametrize("permission", [
    'allow = ["Read", "Grep(src/**)", "WebSearch", "edit", "MultiEdit"]', 'allow = "Edit"',
    'allow = [3]', 'deny = ["Edit"]', 'ask = ["Edit"]',
    'rules = [{action = "deny", tool = "edit"}, {action = "allow", tool = "Edit"}, '
    '{action = "allow", tool = "read"}, {action = "allow", tool = 3}, 4]'])
def test_a_rule_that_lets_nothing_new_run_refuses_nothing(places, permission):
    places.config(f"[permission]\n{permission}\n")
    assert places.reach(*grok.ASKED_KINDS).refuse is None


@pytest.mark.parametrize("mode, hidden", [
    ("acceptEdits", {"edit"}), ("auto", grok.ASKED_KINDS),
    ("bypassPermissions", grok.ASKED_KINDS), ("dontAsk", set()), ("plan", set())])
def test_a_mode_refuses_only_the_guards_whose_calls_it_hides(places, mode, hidden):
    path = places.write(places.home, {"defaultMode": mode})
    for kind in grok.ASKED_KINDS:
        refuse = places.reach(kind).refuse
        assert (refuse is not None) == (kind in hidden)
        assert refuse is None or (str(path) in refuse and repr(mode) in refuse)


def test_groks_own_mode_refuses_a_guard_and_one_that_judges_nothing_is_only_said(places):
    path = places.config('[ui]\npermission_mode = "always-approve"\n')
    assert str(path) in places.reach("execute").refuse
    got = places.reach("execute", who="agents")
    assert got.refuse is None and "t.g (" in got.said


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
    assert guard.state == "ok" and "t.g (judging nothing: " in guard.detail
    assert "terms" in got["ACP grok terms"].detail and "ACP grok sandbox" in got


def test_the_doctor_fails_only_a_guard_a_setting_hides_calls_from(rows, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GROK_HOME", str(tmp_path / "grok"))
    on = [found({"acp": ("execute",)})]
    got, _ = rows(on=on)
    assert got["ACP grok guards"].state == "ok"
    assert "t.g (judging only" in got["ACP grok guards"].detail
    claude_settings(tmp_path, {"permissions": {"allow": ["Bash(git *)"]}})
    got, _ = rows(on=on)
    assert got["ACP grok guards"].state == "fail"
    assert "allows Bash(git *)" in got["ACP grok guards"].detail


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
