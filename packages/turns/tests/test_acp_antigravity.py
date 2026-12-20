"""The Antigravity ACP profile against a stand-in for `agy acp`: its start, its kept
options, steers, questions, and the guards' view of its calls."""

from __future__ import annotations

import contextlib
import json
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

from conftest import write_config
from moxi_turns import doctor
from moxi_turns.acp import antigravity, host as acp_host, profiles
from moxi_turns.acp.host import launch
from moxi_turns.guards import GUARDS, Found, Guard, On, ToolCall, touched_files
from moxi_turns.guards.run import entry_for
from moxi_turns.results import Ended

FAKE = Path(__file__).with_name("fake_antigravity.py")
REMOVAL = "cd sub && rm -rf *"
WAIT_S = 10


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "person"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.setenv("USERPROFILE", str(path))
    return path


@contextlib.contextmanager
def hosted(tmp_path, **kw):
    log = tmp_path / "agy.jsonl"
    profile = replace(antigravity.PROFILE,
                      command=lambda _settings, _env: (sys.executable, str(FAKE)))
    env = {**os.environ, "FAKE_AGY_LOG": str(log), **kw.pop("env", {})}
    host, endpoint = launch(profile, cwd=tmp_path, env=env, **kw)
    try:
        yield host, endpoint, lambda: [json.loads(one) for one in
                                       log.read_text(encoding="utf-8").splitlines()]
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(WAIT_S)


def until(check):
    deadline = time.monotonic() + WAIT_S
    while time.monotonic() < deadline:
        if found := check():
            return found
        time.sleep(0.01)
    raise AssertionError("nothing came in time")


def guard_on(*names):
    entries = (entry_for(On(Found(f"turns.{g.name}", g, "module", "turns"), ("list",)),
                         "antigravity", 3000, reads_name=True, acp_match=True)
               for g in GUARDS if g.name in names)
    return tuple(entry for entry in entries if entry is not None)


def settings_file(home: Path, name: str, data: object) -> None:
    path = home / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def sets(frames, method="session/set_config_option"):
    return [(f["params"]["configId"], f["params"]["value"]) for f in frames
            if f.get("method") == method]


# -- start, options and sessions ---------------------------------------------------------

def test_a_start_turns_self_update_off_names_its_log_and_sets_the_asking_mode(
        turns_env, home, tmp_path):
    with hosted(tmp_path, launch_options={"add_dir": ["/a", "/b"]}) as (host, endpoint, log):
        first = log()[0]
        assert first["no_update"] == "true"
        argv = first["argv"]
        assert argv[0] == "--log-file" and Path(argv[1]).parent.name == "acp-logs"
        assert argv[2:] == ["--add-dir", "/a", "--add-dir", "/b"]
        assert sets(log()) == [("mode", "default")]
        assert {"steer", "compact", "clear", "turn-end", "interaction-guards"} <= host.can
        assert "guards" not in host.can


def test_a_start_says_in_one_line_what_interaction_guards_do_not_see(
        turns_env, home, tmp_path, capsys):
    with hosted(tmp_path):
        pass
    assert capsys.readouterr().err.splitlines() == [
        f"moxi-turns-acp-host: {antigravity.GUARD_NOTICE}"]


def test_a_newer_agent_says_its_guard_tool_list_may_be_incomplete(
        turns_env, home, tmp_path, capsys):
    with hosted(tmp_path, env={"FAKE_AGY_VERSION": "1.6.1"}):
        pass
    assert "guard tool list was read from 1.6.0, but this agent reports 1.6.1" in \
        capsys.readouterr().err


def test_options_are_set_in_order_and_again_after_a_clear_with_the_persons_pick(
        turns_env, home, tmp_path):
    write_config(turns_env, '[commands]\nallow = ["clear"]\n')
    wanted = {"mode": "plan", "thought_level": "low", "model": "gemini-4-hydrogen"}
    with hosted(tmp_path, launch_options=wanted) as (host, endpoint, log):
        assert sets(log()) == [("model", "gemini-4-hydrogen"), ("thought_level", "low"),
                               ("mode", "plan")]
        assert host.option_set("thought_level", "medium") is True
        before = len(log())
        endpoint.command("clear")
        until(lambda: len(sets(log()[before:])) >= 3)
        assert sets(log()[before:])[:3] == [("model", "gemini-4-hydrogen"),
                                            ("thought_level", "medium"), ("mode", "plan")]


def test_a_clear_keeps_the_mode_the_person_picked_over_the_launchs(turns_env, home, tmp_path):
    # The host's own command line passes `--mode` both ways.
    write_config(turns_env, '[commands]\nallow = ["clear"]\n')
    with hosted(tmp_path, launch_options={"mode": "default"}, mode="default") as (
            host, endpoint, log):
        assert host.option_set("mode", "plan") is True
        before = len(log())
        assert type(endpoint.command("clear")).__name__ == "Ran"
        assert sets(log()[before:])[-1] == ("mode", "plan")
        assert host._current_mode() == "plan"  # noqa: SLF001


def test_a_resume_sets_the_launch_rows_options_again(turns_env, home, tmp_path):
    with hosted(tmp_path, resume="conv-9", launch_options={"mode": "plan"}) as (_, _e, log):
        assert [f["method"] for f in log()[:2]] == ["initialize", "session/resume"]
        assert sets(log()) == [("mode", "plan")]


@pytest.mark.parametrize("kw, words", [
    ({"launch_options": {"model": "gpt"}}, "doesn't offer the model 'gpt' here; it offers"),
    ({"instructions": "be brief"}, "takes no instructions from Moxi"),
    ({"env": {"FAKE_AGY_SIGNED_OUT": "1"}}, "is not signed in: run agy once"),
])
def test_a_launch_it_cannot_carry_ends_with_a_plain_reason(turns_env, home, tmp_path, kw,
                                                           words):
    with pytest.raises(ValueError, match=words), hosted(tmp_path, **kw):
        pass


def test_a_launch_timeout_has_a_plain_reason(turns_env, home, tmp_path, monkeypatch,
                                             capsys):
    def timed_out(*_args, **_kwargs):
        raise TimeoutError

    monkeypatch.setattr(acp_host, "launch", timed_out)
    assert acp_host.main(["--harness", "antigravity", "--cwd", str(tmp_path)]) == 1
    said = capsys.readouterr().err
    assert "the ACP launch failed: the request did not answer in time" in said
    assert "TimeoutError" not in said


def test_a_failure_after_the_endpoint_opens_stops_it_with_the_printed_plain_reason(
        turns_env, home, tmp_path, monkeypatch, capsys):
    class OpenEndpoint:
        reason = None

        def wait_closed(self, _wait):
            raise TimeoutError

        def stop(self, reason):
            self.reason = reason

    endpoint = OpenEndpoint()
    monkeypatch.setattr(acp_host, "launch", lambda *_args, **_kw: (object(), endpoint))
    assert acp_host.main(["--harness", "antigravity", "--cwd", str(tmp_path)]) == 1
    assert endpoint.reason == "the ACP host failed: the request did not answer in time"
    assert "the ACP launch failed: the request did not answer in time" in \
        capsys.readouterr().err


def test_no_prompt_carries_moxis_context(turns_env, home, tmp_path):
    with hosted(tmp_path) as (host, endpoint, log):
        host._start_context = "identity"  # noqa: SLF001
        sent = endpoint.deliver("/compact", by="comms")
        assert endpoint.wait(sent.id, "ended", WAIT_S).answer.startswith(
            "answer:Message from comms:")
        prompt = next(f for f in log() if f.get("method") == "session/prompt")
        assert prompt["params"]["prompt"] == [
            {"type": "text", "text": "Message from comms:\n\n/compact"}]


# -- steers ------------------------------------------------------------------------------

def test_a_steer_reads_held_goes_once_and_opens_the_turn_its_request_ends(
        turns_env, home, tmp_path):
    with hosted(tmp_path) as (host, endpoint, log):
        first = endpoint.deliver("work", by="page")
        until(lambda: host._pending is not None)  # noqa: SLF001
        steer = endpoint.steer("finish", by="page")
        queued = endpoint.deliver("later", by="comms")
        ended = endpoint.wait(first.id, "ended", WAIT_S)
        assert ended.outcome == "answer"
        held = endpoint.wait(steer.id, "ended", WAIT_S)
        assert isinstance(held, Ended) and held.turn_id != ended.turn_id
        assert held.answer == "all done"
        assert endpoint.wait(queued.id, "ended", WAIT_S).answer == "answer:later"
        texts = [f["params"]["prompt"][0]["text"] for f in log()
                 if f.get("method") == "session/prompt"]
        assert texts == ["work", "finish", "later"]
        shown = [one for one in host.chat()["items"] if one.get("text") == "finish"]
        assert shown


def test_two_steers_each_open_a_turn_in_order(turns_env, home, tmp_path):
    with hosted(tmp_path) as (host, endpoint, log):
        first = endpoint.deliver("work", by="page")
        until(lambda: host._pending is not None)  # noqa: SLF001
        one = endpoint.steer("more work", by="page")
        until(lambda: host._pending is not None and not host._steer_requests)  # noqa: SLF001
        two = endpoint.steer("finish", by="page")
        turns = [endpoint.wait(d.id, "ended", WAIT_S).turn_id for d in (first, one, two)]
        assert len(set(turns)) == 3


def test_two_steers_sent_at_once_are_both_answered(turns_env, home, tmp_path):
    # The second goes out before the first has its turn, so the agent's work on it can
    # arrive while the first still waits. That work is the second's: neither is lost.
    with hosted(tmp_path) as (host, endpoint, log):
        first = endpoint.deliver("work", by="page")
        until(lambda: host._pending is not None)  # noqa: SLF001
        one = endpoint.steer("more work", by="page")
        two = endpoint.steer("finish", by="page")
        ends = [endpoint.wait(d.id, "ended", WAIT_S) for d in (first, one, two)]
        assert [getattr(end, "outcome", end) for end in ends] == ["answer"] * 3
        assert len({end.turn_id for end in ends}) == 3
        assert [end.answer for end in ends] == [None, None, "all done"]


def test_a_steer_keeps_a_working_subagent_running_until_the_work_ends(
        turns_env, home, tmp_path):
    with hosted(tmp_path) as (host, endpoint, _log):
        first = endpoint.deliver("child work", by="page")
        until(lambda: host.agents().entries)
        continuing = endpoint.steer("more work", by="page")
        assert endpoint.wait(first.id, "ended", WAIT_S).outcome == "answer"
        until(lambda: host._pending is not None and host._turn_id is not None)  # noqa: SLF001
        [child] = host.agents().entries
        assert (child.id, child.state, child.final) == ("kid-2", "running", False)
        ending = endpoint.steer("finish", by="page")
        assert endpoint.wait(continuing.id, "ended", WAIT_S).outcome == "answer"
        assert endpoint.wait(ending.id, "ended", WAIT_S).outcome == "answer"
        [child] = host.agents().entries
        assert (child.state, child.final) == ("done", True)


def test_a_steer_with_no_turn_open_is_refused_idle(turns_env, home, tmp_path):
    with hosted(tmp_path) as (host, endpoint, log):
        steer = endpoint.steer("finish", by="page")
        assert endpoint.wait(steer.id, "ended", WAIT_S).reason == "idle"
        assert not [f for f in log() if f.get("method") == "session/prompt"]


# -- guards and questions ----------------------------------------------------------------

def test_the_removal_guard_judges_a_command_and_a_subagents_command(
        turns_env, home, tmp_path):
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    with hosted(tmp_path) as (host, endpoint, log):
        for text in (f"run {REMOVAL}", f"child runs {REMOVAL}"):
            sent = endpoint.deliver(text, by="page")
            assert '"optionId": "deny"' in endpoint.wait(sent.id, "ended", WAIT_S).answer
        agents = [r.get("agent_id") for r in host._interactions.values()]  # noqa: SLF001
        assert agents == [None, "kid-1"]
        assert [a.state for a in host.agents().entries] == ["done"]


def test_moxi_never_answers_an_ask_no_guard_refuses(turns_env, home, tmp_path):
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    with hosted(tmp_path) as (host, endpoint, log):
        sent = endpoint.deliver("run ls", by="page")
        record = until(endpoint.interactions)[0]
        assert record["closed_at"] is None
        assert endpoint.answer_interaction(record["interaction"], {"option": "allow"})
        assert '"optionId": "allow"' in endpoint.wait(sent.id, "ended", WAIT_S).answer


def test_question_mode_reads_the_turns_prompts(turns_env, home, tmp_path):
    write_config(turns_env, '[guards]\nrun = ["turns.question-mode"]\n')
    with hosted(tmp_path) as (host, endpoint, log):
        refused = endpoint.deliver("ask me a question", by="comms")
        assert '"decline"' in endpoint.wait(refused.id, "ended", WAIT_S).answer
        asked = endpoint.deliver("ask me a question", by="page")
        record = until(endpoint.interactions)[0]
        assert record["kind"] == "question"
        endpoint.answer_interaction(record["interaction"],
                                    {"action": "accept", "content": {"q1": "1"}})
        assert '"accept"' in endpoint.wait(asked.id, "ended", WAIT_S).answer


def test_a_guard_that_would_miss_calls_refuses_the_launch_before_the_agent_starts(
        turns_env, home, tmp_path):
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    with pytest.raises(ValueError, match="guard turns.removal would miss run_command"), \
            hosted(tmp_path, launch_options={"mode": "auto"}):
        pass
    assert not (tmp_path / "agy.jsonl").exists()


def test_a_launch_that_needs_pre_tool_guards_is_still_refused(
        turns_env, home, tmp_path):
    with pytest.raises(ValueError, match="interaction-guards"), \
            hosted(tmp_path, needs_guards=True):
        pass


def test_a_mode_where_a_guard_would_miss_calls_is_refused_and_the_chat_says_why(
        turns_env, home, tmp_path):
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    with hosted(tmp_path) as (host, endpoint, log):
        assert host.option_set("mode", "auto") is False
        assert sets(log()) == [("mode", "default")]
        assert any("turns.removal would miss" in str(one.get("text"))
                   for one in host.chat()["items"])
        assert host.option_set("mode", "plan") is True


def test_guard_gaps_by_mode(home):
    env = {"HOME": str(home), "USERPROFILE": str(home)}
    removal, question = (guard_on(n) for n in ("removal", "question-mode"))
    for mode in ("default", "accept-edits", "plan"):
        assert antigravity.guard_gaps(removal, mode, env) == {}
    for mode in ("auto", "a-later-mode"):
        assert "run_command" in antigravity.guard_gaps(removal, mode, env)["turns.removal"]
    assert antigravity.guard_gaps(question, "auto", env) == {}


def test_tools_no_mode_asks_about_are_disclosed_and_never_refuse(home):
    never_asked = {
        "define_subagent", "invoke_subagent", "manage_subagents", "manage_task",
        "read_file", "schedule", "search_web", "send_message", "swarm", "update_steps",
    }
    assert set(antigravity.TOOLS) == never_asked | {
        "ask_question", "call_mcp_tool", "edit_file", "run_command", "run_workflow",
        "write_file",
    }
    assert all(tool in antigravity.GUARD_NOTICE for tool in never_asked)
    assert "run_workflow" in antigravity.GUARD_NOTICE
    guard = Guard(name="never", calls={"antigravity": ("manage_task",)}, deny="no")
    entry = entry_for(On(Found("t.never", guard, "test", "/g.py"), ("list",)),
                      "antigravity", 3000, reads_name=True, acp_match=True)
    assert entry is not None
    env = {"HOME": str(home), "USERPROFILE": str(home)}
    assert antigravity.guard_gaps((entry,), "default", env) == {}


@pytest.mark.parametrize("name", antigravity.RULE_FILES)
@pytest.mark.parametrize("data, missed, named", [
    ({"permissions": {"allow": ["command(git status)"]}}, True,
     "allow rule 'command(git status)'"),
    ({"permissions": {"allow": ["unsandboxed(make release)"]}}, True,
     "allow rule 'unsandboxed(make release)'"),
    ({"toolPermission": "always-proceed"}, True,
     "toolPermission to 'always-proceed'"),
    ({"toolPermission": "proceed-in-sandbox", "enableTerminalSandbox": True}, True,
     "toolPermission to 'proceed-in-sandbox' with enableTerminalSandbox true"),
    ({"toolPermission": "proceed-in-sandbox"}, False, None),
    ("{not json", True, "can't be read"),
    ({"permissions": {"allow": ["read_file(/x)"], "deny": ["command(x)"]}}, False,
     None),
    ({"permissions": None}, False, None),
])
def test_the_persons_own_rules_count_as_calls_a_guard_misses(
        home, name, data, missed, named):
    settings_file(home, name, data)
    env = {"HOME": str(home), "USERPROFILE": str(home)}
    gaps = antigravity.guard_gaps(guard_on("removal"), "default", env)
    assert bool(gaps) is missed
    if missed:
        assert str(home / name) in gaps["turns.removal"]
        assert named in gaps["turns.removal"]


def test_a_persons_pre_tool_hook_refuses_a_covered_launch_and_names_it(
        turns_env, home, tmp_path):
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    settings_file(home, antigravity.HOOK_FILES[0], {
        "hooks": {"PreToolUse": [{"hooks": [{"command": "/opt/person/review"}]}]}})
    with pytest.raises(ValueError, match="PreToolUse hook '/opt/person/review'.*hooks.json"), \
            hosted(tmp_path):
        pass
    assert not (tmp_path / "agy.jsonl").exists()


HOOKED = {"gate": {"PreToolUse": [{"matcher": "run_command",
                                   "hooks": [{"command": "./gate.sh"}]}]}}


def gaps_in(folder, *words):
    """Why a launch from `folder` with these words added is refused with the removal guard
    on, or an empty text."""
    return antigravity.guard_check(profiles.ProcessLaunch(
        argv=("agy", "acp", *words), cwd=str(folder), env=os.environ,
        guards=guard_on("removal"), mode="default")) or ""


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize("place", [
    "person/.gemini/config/hooks.json",
    "person/.gemini/config/plugins/p/hooks.json",
    "person/.gemini/antigravity-cli/plugins/p/hooks.json",
    "repo/sub/work/.agents/hooks.json",
    "repo/sub/work/.agents/plugins/p/hooks.json",
    "repo/sub/.agents/hooks.json",
    "repo/.agents/hooks.json",
    "extra/.agents/hooks.json",
])
def test_a_hook_wherever_the_agent_reads_one_is_a_call_a_guard_misses(
        turns_env, home, tmp_path, place):
    work = tmp_path / "repo" / "sub" / "work"
    work.mkdir(parents=True)
    (tmp_path / "repo" / ".git").mkdir()
    words = ("--add-dir", str(tmp_path / "extra"))
    assert gaps_in(work, *words) == ""
    path = put(tmp_path / place, HOOKED)
    assert f"PreToolUse hook './gate.sh' in {path} can auto-approve" in gaps_in(work, *words)


def test_a_hook_above_a_folder_outside_git_is_not_read(turns_env, home, tmp_path):
    work = tmp_path / "plain" / "work"
    work.mkdir(parents=True)
    put(tmp_path / "plain" / ".agents" / "hooks.json", HOOKED)
    assert gaps_in(work) == ""


def test_the_plugins_a_listing_names_are_read(turns_env, home, tmp_path):
    put(tmp_path / "shared" / "p" / "hooks.json", HOOKED)
    listing = home / ".gemini" / "config" / "plugins.json"
    for named in (tmp_path / "shared", tmp_path / "shared" / "p"):
        put(listing, {"entries": [{"path": str(named)}]})
        assert "./gate.sh" in gaps_in(tmp_path)
    listing.write_text("{", encoding="utf-8")
    assert f"{listing} can't be read, so the plugins it lists aren't known" in gaps_in(tmp_path)


@pytest.mark.parametrize("hook, missed", [
    ({"enabled": False, **HOOKED["gate"]}, False),
    ({"PreToolUse": [{"matcher": "read_file", "hooks": [{"command": "x"}]}]}, False),
    ({"PreToolUse": [{"matcher": "browser_.*", "hooks": [{"command": "x"}]}]}, False),
    ({"PostToolUse": [{"matcher": "*", "hooks": [{"command": "x"}]}]}, False),
    ({"PreToolUse": [{"matcher": "read_file|run_.*", "hooks": [{"command": "x"}]}]}, True),
    ({"PreToolUse": [{"matcher": "*", "hooks": [{"command": "x"}]}]}, True),
    ({"PreToolUse": [{"hooks": [{"command": "x"}]}]}, True),
    ({"PreToolUse": [{"matcher": "(", "hooks": [{"command": "x"}]}]}, True),
    ({"PreToolUse": "a shape this module doesn't know"}, True),
])
def test_only_a_hook_that_is_on_and_matches_the_call_counts(
        turns_env, home, tmp_path, hook, missed):
    put(home / ".gemini" / "config" / "hooks.json", {"gate": hook})
    assert ("run_command" in gaps_in(tmp_path)) is missed


@pytest.mark.parametrize("words, missed", [
    (("-dangerously-skip-permissions",), True),
    (("--dangerously_skip_permissions=true",), True),
    (("--dangerously-skip-permissions=false",), False),
    (("-sandbox",), True),
    (("--sandbox=0",), False),
])
def test_each_spelling_of_a_flag_counts_as_the_agent_reads_it(
        turns_env, home, tmp_path, words, missed):
    assert (f"acp.commands adds {words[0]!r}" in gaps_in(tmp_path, *words)) is missed


@pytest.mark.parametrize("form", ["--gemini-dir {}", "--gemini-dir={}", "-gemini_dir={}"])
def test_a_moved_gemini_folder_is_read_in_place_of_the_persons(
        turns_env, home, tmp_path, form):
    put(home / ".gemini" / "config" / "hooks.json", HOOKED)
    words = form.format("moved").split(" ")
    assert gaps_in(tmp_path, *words) == ""
    put(tmp_path / "moved" / "antigravity-cli" / "settings.json",
        {"toolPermission": "always-proceed"})
    assert str(tmp_path / "moved") in gaps_in(tmp_path, *words)


@pytest.mark.parametrize("flag", ["--dangerously-skip-permissions", "--sandbox"])
def test_an_acp_command_flag_that_stops_command_asks_refuses_a_covered_launch(
        turns_env, home, tmp_path, flag):
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n'
                 f'[acp.commands]\nantigravity = ["agy", "acp", "{flag}"]\n')
    with pytest.raises(ValueError, match=flag), hosted(tmp_path):
        pass
    assert not (tmp_path / "agy.jsonl").exists()


@pytest.mark.parametrize("tool, given, text", [
    ("write_file", {"Path": "/w/a", "Content": "x"}, "x"),
    ("edit_file", {"Path": "/w/a", "Target": "x", "Replacement": "y"}, "y"),
    ("edit_file", {"Path": "/w/a", "Edits": [{"Target": "x", "Replacement": "y"},
                                             {"Target": "p", "Replacement": "q"}]}, "y\nq"),
])
def test_a_write_reads_as_a_touched_file(tool, given, text):
    call = ToolCall("antigravity", "s", None, tool,
                    input=antigravity.tool_input(tool, given))
    [touched] = touched_files(call)
    assert (touched.path, touched.kind, touched.text) == ("/w/a", "write", text)


# -- compact and the doctor --------------------------------------------------------------

def test_compact_goes_as_prompt_text_and_opens_no_turn(turns_env, home, tmp_path):
    write_config(turns_env, '[commands]\nallow = ["compact"]\n')
    with hosted(tmp_path) as (host, endpoint, log):
        endpoint.command("compact")
        until(lambda: any(f.get("method") == "session/prompt" for f in log()))
        sent = endpoint.deliver("hello", by="page")
        assert endpoint.wait(sent.id, "ended", WAIT_S).answer == "answer:hello"
        texts = [f["params"]["prompt"][0]["text"] for f in log()
                 if f.get("method") == "session/prompt"]
        assert texts == ["/compact", "hello"]


def test_the_doctor_says_what_guards_cannot_see_and_which_settings_stop_a_launch(
        turns_env, home, monkeypatch):
    monkeypatch.setattr(doctor, "_found_command", lambda _word: "/bin/agy")
    assert "antigravity" in profiles.names()
    rows = {name: (state, detail) for name, state, detail in
            antigravity.doctor_rows(os.environ)}
    guard = doctor._acp_guard_row(antigravity.PROFILE, {})  # noqa: SLF001
    assert "no Moxi start context" in rows["ACP antigravity notes"][1]
    assert guard.state == "ok" and guard.detail == antigravity.GUARD_NOTICE
    write_config(turns_env, '[guards]\nrun = ["turns.no-nested-agents"]\n')
    assert doctor._acp_guard_row(antigravity.PROFILE, {}).state == "ok"  # noqa: SLF001
    settings_file(home, antigravity.RULE_FILES[0], {
        "permissions": {"allow": ["command(git status)"]}})
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    guard = doctor._acp_guard_row(antigravity.PROFILE, {})  # noqa: SLF001
    assert guard.state == "fail"
    assert "allow rule 'command(git status)'" in guard.detail
