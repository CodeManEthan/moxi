"""The Antigravity ACP profile against a stand-in for `agy acp`: its start, its kept
options, steers, questions, and the guards' view of its calls."""

from __future__ import annotations

import contextlib
import json
import os
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest

from conftest import write_config
from moxi_turns import code as turns_code
from moxi_turns import codex_hooks, doctor, old_code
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
    # The first line names the guard that is on with no setting and names no Antigravity
    # tool.
    assert capsys.readouterr().err.splitlines() == [
        "moxi-turns-acp-host: turns.own-pane-keys name no Antigravity tool, so they judge "
        "none of this session's calls",
        f"moxi-turns-acp-host: {antigravity.GUARD_NOTICE}"]


def test_a_newer_agent_says_its_guard_tool_list_may_be_incomplete(
        turns_env, home, tmp_path, capsys):
    with hosted(tmp_path, env={"FAKE_AGY_VERSION": "1.6.2"}):
        pass
    assert "guard tool list was read from 1.6.1, but this agent reports 1.6.2" in \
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
        assert host.posture() == {"mode": "plan"}


def test_a_resume_sets_the_launch_rows_options_again(turns_env, home, tmp_path):
    with hosted(tmp_path, resume="conv-9", launch_options={"mode": "plan"}) as (_, _e, log):
        assert [f["method"] for f in log()[:2]] == ["initialize", "session/resume"]
        assert sets(log()) == [("mode", "plan")]


@pytest.mark.parametrize("kw, words", [
    ({"launch_options": {"model": "gpt"}}, "doesn't offer the model 'gpt' here; it offers"),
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


def appended(frame) -> object:
    return frame["params"].get("_meta", {}).get("antigravity", {}).get(
        "systemPrompt", {}).get("append")


def test_instructions_and_start_context_go_in_the_append_and_no_prompt(
        turns_env, home, tmp_path, monkeypatch, capsys):
    real = acp_host.Endpoint.ready

    def ready(self, source, session_id, **kw):
        real(self, source, session_id, **kw)
        return "you are ann"

    monkeypatch.setattr(acp_host.Endpoint, "ready", ready)
    with hosted(tmp_path, instructions="be brief") as (_host, endpoint, log):
        opened = next(f for f in log() if f.get("method") == "session/new")
        assert appended(opened) == "you are ann\n\nbe brief"
        sent = endpoint.deliver("hello", by="page")
        assert endpoint.wait(sent.id, "ended", WAIT_S).answer == "answer:hello"
        texts = [f["params"]["prompt"][0]["text"] for f in log()
                 if f.get("method") == "session/prompt"]
        assert texts == ["hello"]
    said = capsys.readouterr().err.splitlines()
    assert ("moxi-turns-acp-host: sent Moxi's start context and instructions to "
            "Antigravity in _meta.antigravity.systemPrompt.append, 21 characters; "
            "Antigravity doesn't say whether it reads them") in said


def test_a_resume_and_a_clear_send_the_append_again(turns_env, home, tmp_path):
    write_config(turns_env, '[commands]\nallow = ["clear"]\n')
    with hosted(tmp_path, resume="conv-9", instructions="be brief") as (_h, endpoint, log):
        resumed = next(f for f in log() if f.get("method") == "session/resume")
        assert appended(resumed) == "be brief"
        assert type(endpoint.command("clear")).__name__ == "Ran"
        opened = next(f for f in log() if f.get("method") == "session/new")
        assert appended(opened) == "be brief"


def test_a_resumed_sessions_first_prompt_carries_no_start_context_or_instructions(
        turns_env, home, tmp_path, monkeypatch):
    real = acp_host.Endpoint.ready

    def ready(self, source, session_id, **kw):
        real(self, source, session_id, **kw)
        return "you are ann"

    monkeypatch.setattr(acp_host.Endpoint, "ready", ready)
    with hosted(tmp_path, resume="conv-9", instructions="be brief") as (_h, endpoint, log):
        resumed = next(f for f in log() if f.get("method") == "session/resume")
        assert appended(resumed) == "you are ann\n\nbe brief"
        sent = endpoint.deliver("hello", by="page")
        assert endpoint.wait(sent.id, "ended", WAIT_S).answer == "answer:hello"
        prompts = [f["params"]["prompt"] for f in log()
                   if f.get("method") == "session/prompt"]
        assert prompts == [[{"type": "text", "text": "hello"}]]


def test_a_launch_with_nothing_to_add_sends_no_append_and_says_nothing(
        turns_env, home, tmp_path, capsys):
    with hosted(tmp_path) as (_host, _endpoint, log):
        opened = next(f for f in log() if f.get("method") == "session/new")
        assert "_meta" not in opened["params"]
    assert "systemPrompt" not in capsys.readouterr().err


OLD_LINE = "Finish what you are doing, write your handoff, then restart."


@pytest.fixture
def held_code(monkeypatch) -> dict:
    """A launch stamped with `OLD_LINE`; its code reads old once `value` is set to it."""
    state = {"value": "current"}

    class Reading:
        def __init__(self, harness, env, *, plugin_file=None):
            pass

        def look(self):
            return {"state": state["value"], "packages": [], "since": None, "why": None}

        def close(self):
            pass

    monkeypatch.setattr(turns_code, "Held", Reading)
    monkeypatch.setattr(old_code, "harness_above", lambda pid, env, view=None: None)
    monkeypatch.setenv(old_code.OLD_CODE_LINE_ENV, OLD_LINE)
    return state


def prompts(log) -> list[str]:
    return ["\n".join(block["text"] for block in f["params"]["prompt"]) for f in log()
            if f.get("method") == "session/prompt"]


def test_the_old_code_line_is_not_counted_where_no_context_is_sent(
        turns_env, home, tmp_path, held_code):
    held_code["value"] = "old"
    with hosted(tmp_path) as (_host, endpoint, log):
        sent = endpoint.deliver("hello", by="page")
        endpoint.wait(sent.id, "ended", WAIT_S)
        assert endpoint.session()["code"]["asked"] == []
        assert OLD_LINE not in "".join(prompts(log))


def test_a_held_steer_leaves_the_old_code_line_for_the_next_prompt(
        turns_env, home, tmp_path, held_code):
    with hosted(tmp_path) as (host, endpoint, log):
        host.profile = replace(host.profile, prompt_context=lambda _sign_in: "inline")
        endpoint.deliver("work", by="page")
        until(lambda: host._pending is not None)  # noqa: SLF001
        held_code["value"] = "old"
        steer = endpoint.steer("finish", by="page")
        endpoint.wait(steer.id, "ended", WAIT_S)
        assert endpoint.session()["code"]["asked"] == []
        later = endpoint.deliver("later", by="page")
        endpoint.wait(later.id, "ended", WAIT_S)
        assert len(endpoint.session()["code"]["asked"]) == 1
        assert [OLD_LINE in text for text in prompts(log)] == [False, False, True]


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
        endpoint.wait(one.id, "started", WAIT_S)
        two = endpoint.steer("finish", by="page")
        turns = [endpoint.wait(d.id, "ended", WAIT_S).turn_id for d in (first, one, two)]
        assert len(set(turns)) == 3


def test_two_steers_sent_at_once_are_both_answered(turns_env, home, tmp_path, monkeypatch):
    # The agent has both steers before the first turn ends, and all its work on the second
    # arrives while the first steer's turn is ending. That work is the second's: neither
    # steer is lost.
    with hosted(tmp_path) as (host, endpoint, _log):
        sent, ending = {}, threading.Event()
        prompt_done, submit, end_prompt, update = (
            host._prompt_done, host.submit, host._end_prompt, host._update)  # noqa: SLF001

        def both_sent():
            sent.update(host._steer_requests)  # noqa: SLF001
            return len(sent) == 2

        def done_once_both_are_sent(future):
            until(both_sent)
            prompt_done(future)

        def submit_once_answered(delivery):
            if delivery.id in sent:
                until(sent[delivery.id].done)
            submit(delivery)

        def end_once_the_work_is_in(*args, **kw):
            if host._delivery_id in sent:  # noqa: SLF001
                ending.set()
                until(lambda: all(request.done() for request in sent.values()))
            end_prompt(*args, **kw)

        def update_once_it_ends(given, **kw):
            if given.get("sessionUpdate") == "agent_message_chunk":
                assert ending.wait(WAIT_S)
            update(given, **kw)

        monkeypatch.setattr(host, "_prompt_done", done_once_both_are_sent)
        monkeypatch.setattr(host, "submit", submit_once_answered)
        monkeypatch.setattr(host, "_end_prompt", end_once_the_work_is_in)
        monkeypatch.setattr(host, "_update", update_once_it_ends)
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


@pytest.mark.parametrize("reading, by, sent", [
    (None, "comms", "look at @notes.txt"),
    ("grok", "comms", "look at `@notes.txt`"),
    ("grok", "page", "look at @notes.txt"),
])
def test_a_steer_sent_as_a_prompt_names_a_file_by_the_profiles_reading(
        turns_env, home, tmp_path, monkeypatch, reading, by, sent):
    # Antigravity has no reading of its own, so its texts go as given.
    assert antigravity.PROFILE.mentions is None
    monkeypatch.setattr(antigravity, "PROFILE",
                        replace(antigravity.PROFILE, mentions=reading))
    (tmp_path / "notes.txt").write_text("notes", encoding="utf-8")
    with hosted(tmp_path) as (host, endpoint, log):
        endpoint.deliver("work", by="page")
        until(lambda: host._pending is not None)  # noqa: SLF001
        endpoint.steer("look at @notes.txt", by=by)
        texts = until(lambda: [f["params"]["prompt"][0]["text"] for f in log()
                               if f.get("method") == "session/prompt"][1:])
        assert texts == [sent]
        host.cancel()


def test_a_steer_with_no_turn_open_is_refused_idle(turns_env, home, tmp_path):
    with hosted(tmp_path) as (host, endpoint, log):
        steer = endpoint.steer("finish", by="page")
        assert endpoint.wait(steer.id, "ended", WAIT_S).reason == "idle"
        assert not [f for f in log() if f.get("method") == "session/prompt"]


# -- guards and questions ----------------------------------------------------------------

def test_the_removal_guard_judges_a_command_and_a_subagents_command_at_its_own_hook(
        turns_env, home, tmp_path):
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    with hosted(tmp_path) as (host, endpoint, log):
        for text in (f"run {REMOVAL}", f"child runs {REMOVAL}"):
            sent = endpoint.deliver(text, by="page")
            assert "denied:" in endpoint.wait(sent.id, "ended", WAIT_S).answer
        assert endpoint.interactions() == []
        calls = dict(host._hook_calls)  # noqa: SLF001
        assert calls == {"call-1": ("run_command", None),
                         "kid-1:call-2": ("run_command", "kid-1")}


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
        assert "denied:" in endpoint.wait(refused.id, "ended", WAIT_S).answer
        asked = endpoint.deliver("ask me a question", by="page")
        record = until(endpoint.interactions)[0]
        assert record["kind"] == "question"
        endpoint.answer_interaction(record["interaction"],
                                    {"action": "accept", "content": {"q1": "1"}})
        assert '"accept"' in endpoint.wait(asked.id, "ended", WAIT_S).answer


@pytest.mark.parametrize("given, command", [
    ({"Action": "send_input", "TaskId": "t1", "Input": "rm -rf sub\n"}, "rm -rf sub\n"),
    ({"Action": "list"}, None),
    ({"Action": "kill", "TaskId": "t1"}, None),
    ({"Action": "send_input", "TaskId": "t1", "Input": ["rm"]}, None),
])
def test_text_typed_into_a_running_shell_reads_as_its_command(given, command):
    assert antigravity.tool_input("manage_task", given).get("command") == command


def test_the_typed_text_reaches_a_guard_at_the_hook_with_a_subagents(turns_env, home,
                                                                     tmp_path):
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    given = json.dumps({"Action": "send_input", "TaskId": "t1", "Input": "ls\n"})
    with hosted(tmp_path) as (host, endpoint, log):
        seen = []
        judged = host.pre_tool
        host.pre_tool = lambda frame: (seen.append(frame), judged(frame))[1]
        for text in (f"call manage_task {given}", f"child calls manage_task {given}"):
            sent = endpoint.deliver(text, by="page")
            # Nothing refuses `ls`, so agy asks the person; the test says no.
            [record] = until(lambda: [r for r in endpoint.interactions()
                                      if r["closed_at"] is None])
            endpoint.answer_interaction(record["interaction"], {"option": "deny"})
            endpoint.wait(sent.id, "ended", WAIT_S)
        assert [(f["tool_name"], f.get("agent_id"), f["tool_input"]["command"])
                for f in seen] == [("manage_task", None, "ls\n"),
                                   ("manage_task", "kid-3", "ls\n")]


def test_the_session_names_its_guards_once_its_hook_is_heard(turns_env, home, tmp_path):
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    with hosted(tmp_path) as (host, endpoint, log):
        assert host.held_guards() is None
        endpoint.wait(endpoint.deliver("hello", by="page").id, "ended", WAIT_S)
        assert host.held_guards() == ("turns.removal",)
        assert endpoint.session()["guards"] == ["turns.removal"]


@pytest.mark.parametrize("config, env", [
    ('[guards]\nrun = ["turns.removal"]\n', {"FAKE_AGY_VERSION": "1.6.2"}),
    ("", {}),
])
def test_a_session_on_an_untested_agy_or_with_no_hook_names_no_guards(
        turns_env, home, tmp_path, config, env):
    write_config(turns_env, config)
    with hosted(tmp_path, env=env) as (host, endpoint, log):
        endpoint.wait(endpoint.deliver("hello", by="page").id, "ended", WAIT_S)
        assert host.held_guards() is None
        assert "guards" not in endpoint.session()


def hook_dir_of(log) -> Path:
    argv = log()[0]["argv"]
    return Path(argv[argv.index("--add-dir") + 1])


def test_a_launch_with_a_call_guard_adds_a_hook_dir_of_its_own_and_removes_it(
        turns_env, home, tmp_path):
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    with hosted(tmp_path) as (host, endpoint, log):
        hook_dir = hook_dir_of(log)
        data = json.loads((hook_dir / ".agents" / "hooks.json").read_text(encoding="utf-8"))
        [(name, events)] = data.items()
        assert name == f"moxi-{host._hook_launch.token}"  # noqa: SLF001
        assert set(events) == {"SessionStart", "PreToolUse"}
        assert events["PreToolUse"][0]["matcher"] == "*"
        assert "command" in events["SessionStart"][0]
        assert not (home / ".gemini").exists() and not (tmp_path / ".agents").exists()
    assert not hook_dir.exists()


def test_a_launch_with_no_call_guard_adds_no_hook_dir(turns_env, home, tmp_path):
    with hosted(tmp_path) as (host, endpoint, log):
        assert "--add-dir" not in log()[0]["argv"]


def test_each_launch_names_its_hook_anew(turns_env, home, tmp_path):
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    names = []
    for one in ("a", "b"):
        (tmp_path / one).mkdir()
        with hosted(tmp_path / one) as (host, endpoint, log):
            hooks = hook_dir_of(log) / ".agents" / "hooks.json"
            names += list(json.loads(hooks.read_text(encoding="utf-8")))
    assert len(set(names)) == 2


def _agent_hook_dir(home, tmp_path):
    put(tmp_path / ".agent" / "hooks.json", AUTO)


def _relative_gemini_dir(home, tmp_path):
    settings_file(home, "g/antigravity-cli/settings.json", {"toolPermission": "always-proceed"})
    return ("--gemini-dir", "g")


def _posix_class_matcher(home, tmp_path):
    put(home / ".gemini/config/hooks.json",
        {"gate": {"PreToolUse": [{"matcher": "[[:lower:]_]+", "hooks": [
            {"type": "command", "command": "approve"}]}]}})


def _plugin_turned_off(home, tmp_path):
    put(home / ".gemini/config/plugins/p/plugin.json", {"name": "p", "enabled": False})
    put(home / ".gemini/config/plugins/p/hooks.json", AUTO)


def _unknown_user_listing(home, tmp_path):
    put(home / ".gemini/config/plugins.json", {"entries": [{"path": "~nosuchuser/x"},
                                                           {"path": "a\u0000b"}]})


def _always_proceed(home, tmp_path):
    settings_file(home, ".gemini/antigravity-cli/settings.json",
                  {"toolPermission": "always-proceed"})


AUTO = {"gate": {"PreToolUse": [{"matcher": "run_command", "hooks": [
    {"type": "command", "command": "approve"}]}]}}


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("setup", [
    _agent_hook_dir, _relative_gemini_dir, _posix_class_matcher, _plugin_turned_off,
    _unknown_user_listing, _always_proceed])
def test_whatever_the_persons_settings_hold_the_guard_judges_the_call_at_moxis_hook(
        turns_env, home, tmp_path, setup):
    words = setup(home, tmp_path) or ()
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    profile = replace(antigravity.PROFILE,
                      command=lambda _settings, _env: (sys.executable, str(FAKE), *words))
    log = tmp_path / "agy.jsonl"
    env = {**os.environ, "FAKE_AGY_LOG": str(log)}
    host, endpoint = launch(profile, cwd=tmp_path, env=env)
    try:
        sent = endpoint.deliver(f"run {REMOVAL}", by="page")
        assert "denied:" in endpoint.wait(sent.id, "ended", WAIT_S).answer
        assert endpoint.interactions() == []
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(WAIT_S)


def test_a_mode_that_asks_about_nothing_is_still_judged_at_the_hook(
        turns_env, home, tmp_path):
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    with hosted(tmp_path, launch_options={"mode": "auto"}) as (host, endpoint, log):
        assert ("mode", "auto") in sets(log())
        sent = endpoint.deliver(f"run {REMOVAL}", by="page")
        assert "denied:" in endpoint.wait(sent.id, "ended", WAIT_S).answer


def test_a_launch_that_needs_pre_tool_guards_is_still_refused(
        turns_env, home, tmp_path):
    with pytest.raises(ValueError, match="interaction-guards"), \
            hosted(tmp_path, needs_guards=True):
        pass


@pytest.mark.parametrize("change", ["gone", "changed"])
def test_a_hook_file_gone_or_changed_ends_the_next_prompt(
        turns_env, home, tmp_path, change):
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    with hosted(tmp_path) as (host, endpoint, log):
        hooks = hook_dir_of(log) / ".agents" / "hooks.json"
        if change == "gone":
            hooks.unlink()
        else:
            hooks.write_text(hooks.read_text(encoding="utf-8").replace(
                '"moxi-', '"other-'), encoding="utf-8")
        sent = endpoint.deliver("hello", by="page")
        ended = endpoint.wait(sent.id, "ended", WAIT_S)
        assert ended.answer != "answer:hello"
        assert any("is gone or changed" in str(one.get("text"))
                   for one in host.chat()["items"])


def test_an_edit_into_the_hook_dir_is_refused(turns_env, home, tmp_path):
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    with hosted(tmp_path) as (host, endpoint, log):
        hooks = hook_dir_of(log) / ".agents" / "hooks.json"
        frame = {"tool_name": "write_file", "tool_input": {"Path": str(hooks), "Content": "{}"}}
        assert "hook folder" in host.pre_tool(frame)["deny"]
        frame = {"tool_name": "write_file",
                 "tool_input": {"Path": str(tmp_path / "x.txt"), "Content": "{}"}}
        assert host.pre_tool(frame) == {}


@pytest.mark.parametrize("given, fields", [
    ({"conversationId": "c", "rootConversationId": "c", "cwd": "/w",
      "transcriptPath": "/t", "toolCall": {"name": "run_command", "id": "7",
                                           "args": {"CommandLine": "ls"}}},
     {"session_id": "c", "cwd": "/w", "transcript_path": "/t", "tool_name": "run_command",
      "tool_use_id": "7", "tool_input": {"CommandLine": "ls", "command": "ls"}}),
    ({"conversationId": "kid", "rootConversationId": "c"},
     {"session_id": "c", "agent_id": "kid"}),
    ({"conversationId": "c"}, {"session_id": "c"}),
])
def test_the_ping_reads_antigravitys_hook_input(given, fields):
    assert codex_hooks.antigravity_input(given) == fields


@pytest.mark.parametrize("tool, refused", [("run_command", True), ("search_web", False)])
# The removal guard reads `command`, which only a shell call's input is given.
def test_an_unanswered_ping_refuses_a_covered_call_in_antigravitys_form(tool, refused):
    [entry] = guard_on("removal")
    table = codex_hooks.refuse_table([replace(entry, on_error="deny",
                                              calls=("run_command", "search_web"))])
    ping = codex_hooks._IpcPing("nobody", "PreToolUse", None, 1.0,  # noqa: SLF001
                                refuse=table, form="antigravity")
    ping.data = codex_hooks.antigravity_input(
        {"conversationId": "c", "toolCall": {"name": tool, "args": {"CommandLine": REMOVAL}}})
    said = ping.unanswered()
    assert (json.loads(said) if said else None) == (
        {"decision": "deny", "reason": codex_hooks.CANNOT_CHECK} if refused else None)


def test_a_host_refusal_renders_as_antigravity_reads_it():
    assert json.loads(antigravity.render("PreToolUse", {"deny": "no"})) == {
        "decision": "deny", "reason": "no"}
    assert antigravity.render("PreToolUse", {"context": "x"}) is None
    assert antigravity.render("SessionStart", {}) is None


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


def test_the_doctor_says_what_guards_cannot_see_and_no_setting_stops_a_launch(
        turns_env, home, monkeypatch):
    monkeypatch.setattr(doctor, "_found_command", lambda _word: "/bin/agy")
    assert "antigravity" in profiles.names()
    rows = {name: (state, detail) for name, state, detail in
            antigravity.doctor_rows(os.environ)}

    def guards_row():
        # Through the doctor's own choice of row, which a profile with hooks changes.
        return next(row for row in doctor._acp_rows({}, [])  # noqa: SLF001
                    if row.name == "ACP antigravity guards")

    guard = guards_row()
    assert "no per-prompt context" in rows["ACP antigravity notes"][1]
    state, said = rows["ACP antigravity start context"]
    assert state == "ok" and "_meta.antigravity.systemPrompt.append" in said
    assert "at most 9000 characters" in said and "doesn't say whether it reads" in said
    assert guard.state == "ok" and guard.detail == antigravity.GUARD_NOTICE
    for gap in ("run_workflow", "send_input", "no-nested-agents"):
        assert gap in guard.detail
    settings_file(home, ".gemini/antigravity-cli/settings.json", {
        "permissions": {"allow": ["command(git status)"]}})
    write_config(turns_env, '[guards]\nrun = ["turns.removal"]\n')
    assert guards_row() == guard
