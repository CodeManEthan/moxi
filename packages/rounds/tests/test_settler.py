"""The act's settler: which agent of a session ran a claim or a commission, read from
each harness's records as sessions' test builders write them."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from moxi import modules
from moxi_rounds import acts, settler

sessions_found = modules.load("sessions", interface=acts.SESSIONS_INTERFACE)
assert sessions_found.ok, sessions_found.reason
sessions = sessions_found.api
ClaudeTranscript = sessions.testing.ClaudeTranscript
CodexRollout = sessions.testing.CodexRollout
OpenCodeDb = sessions.testing.OpenCodeDb

turns_found = modules.load("turns", interface=acts.TURNS_INTERFACE)
assert turns_found.ok, turns_found.reason
turns = turns_found.api

ACT = "fedcba9876543210"
LINE = f"claimed B1 of proj-a/a-round as builder; act {ACT}"
CLAIM = {"command": "moxi rounds claim"}
SUBAGENT = "a0190b0000000007"


class Clock:
    """A clock that moves a second at each sleep, running `then` first when given."""

    def __init__(self, then=None):
        self.now, self.then, self.sleeps = 0.0, then, 0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps += 1
        if self.then is not None:
            self.then(self.sleeps)
        self.now += seconds


def look(own, *, sole=True, api=sessions, deadline_s=3.0, clock=None):
    clock = clock or Clock()
    return settler.look(api, own, act=ACT, verb="claim", sole=sole, deadline_s=deadline_s,
                        clock=clock, sleep=clock.sleep)


def claude_own(root, transcript):
    transcript.write()
    return sessions.find("claude", transcript.session_id, root=root).hits[0].source


def ran_claim(record, output=LINE, tool_input=CLAIM):
    """A Claude call that ran a command, and its result."""
    call = record.request().tool_use("Bash", tool_input)
    record.tool_result(call, output)
    return call


# -- Claude Code -------------------------------------------------------------------------

def test_a_claude_subagent_s_act_is_that_subagent_by_its_own_file_s_id(tmp_path):
    main = ClaudeTranscript(tmp_path)
    main.user("go")
    spawn = main.request().tool_use("Agent", {"prompt": "build it"})
    sub = main.subagent(SUBAGENT)
    sub.user("build it")
    ran_claim(sub)
    # The parent's record holds the subagent's last words later, as its spawn's
    # result, whose call names no verb.
    main.tool_result(spawn, f"done\n{LINE}")

    found = look(claude_own(tmp_path, main), sole=False)

    assert found == settler.Settled(SUBAGENT)
    assert (tmp_path / "-work-project" / main.session_id / "subagents"
            / f"agent-{found.agent}.jsonl").is_file()


def test_a_claude_main_loop_s_act_is_the_main_loop_only_when_it_was_sole(tmp_path):
    main = ClaudeTranscript(tmp_path)
    main.user("go")
    ran_claim(main)
    own = claude_own(tmp_path, main)

    assert look(own, sole=True) == settler.Settled(None)
    assert look(own, sole=False) is None


def test_a_result_written_after_the_first_read_is_seen_at_a_later_one(tmp_path):
    main = ClaudeTranscript(tmp_path)
    main.user("go")
    sub = main.subagent(SUBAGENT)
    sub.user("build it")
    own = claude_own(tmp_path, main)

    def then(sleeps):
        if sleeps == 2:
            ran_claim(sub)
            sub.write()

    clock = Clock(then)
    assert look(own, sole=False, deadline_s=10.0, clock=clock) == settler.Settled(SUBAGENT)
    assert clock.sleeps == 2


def test_no_sighting_by_the_deadline_leaves_the_agent_not_known(tmp_path):
    main = ClaudeTranscript(tmp_path)
    main.user("go")
    ran_claim(main, output="claimed B1; act 0000000000000000")
    clock = Clock()

    assert look(claude_own(tmp_path, main), deadline_s=3.0, clock=clock) is None
    assert clock.now == 3.0


def test_a_result_whose_call_names_no_verb_is_not_the_act(tmp_path):
    main = ClaudeTranscript(tmp_path)
    main.user("go")
    ran_claim(main, tool_input={"command": f"echo '{LINE}'"})

    assert look(claude_own(tmp_path, main)) is None


def test_a_result_whose_act_line_is_not_last_is_not_the_act(tmp_path):
    main = ClaudeTranscript(tmp_path)
    main.user("go")
    ran_claim(main, output=f"{LINE}\nwarning: something after")

    assert look(claude_own(tmp_path, main)) is None


def test_an_act_seen_in_two_records_at_once_is_not_known(tmp_path):
    main = ClaudeTranscript(tmp_path)
    main.user("go")
    ran_claim(main)
    sub = main.subagent(SUBAGENT)
    sub.user("build it")
    ran_claim(sub)

    assert look(claude_own(tmp_path, main), sole=True) is None


class Unlisted:
    """sessions' API with a subagents listing that could not be read."""

    def __getattr__(self, name):
        return getattr(sessions, name)

    @staticmethod
    def subagents(source):
        return SimpleNamespace(state="unreadable", entries=(), unreadable_parts=())


def test_the_main_loop_needs_every_subagent_record_read_whole(tmp_path):
    main = ClaudeTranscript(tmp_path)
    main.user("go")
    ran_claim(main)

    assert look(claude_own(tmp_path, main), sole=True, api=Unlisted()) is None


@pytest.mark.parametrize(("tool_input", "names"), [
    ({"command": "moxi rounds claim"}, True),
    ({"command": "cd /w && moxi rounds  claim proj-a/x B1 --role checker"}, True),
    (["moxi", "rounds", "claim"], True),
    ('{"cmd": ["moxi", "rounds", "commission", "r", "B1"]}', False),
    ({"command": "moxi rounds claimed"}, False),
    ({"command": "moxi roundsclaim"}, False),
])
def test_a_call_names_the_verb_as_written_or_inside_json(tool_input, names):
    assert settler.names_verb(tool_input, "claim") is names


# -- Codex -------------------------------------------------------------------------------

THREAD = "019a0000-0000-7000-8000-0000000000aa"
CHILD = "019a0000-0000-7000-8000-0000000000bb"


def codex_own(root, rollout, *children):
    rollout.write()
    for child in children:
        child.write()
    return sessions.find("codex", rollout.thread_id, root=root).hits[0].source


def codex_ran(rollout, output=LINE):
    call = rollout.tool_call("exec_command", {"cmd": "moxi rounds claim"},
                             kind="function_call")
    rollout.tool_output(call, f"Process exited with code 0\nOutput:\n{output}\n",
                        kind="function_call_output")


def test_a_codex_subagent_thread_s_act_is_that_thread_by_its_rollout_s_id(tmp_path):
    host = CodexRollout(tmp_path, thread_id=THREAD)
    host.user("go")
    child = host.spawn(CHILD, "build")
    child.user("build it")
    codex_ran(child)

    found = look(codex_own(tmp_path, host, child), sole=False)
    harness = turns.codex.CodexHarness(tmp_path, window=False)
    harness.session_id = THREAD
    harness.ws = SimpleNamespace(call=lambda *_args, **_kwargs: {"data": []})
    harness._track_collab({
        "threadId": THREAD,
        "item": {
            "type": turns.codex.proto.COLLAB_ITEM,
            "id": "call-1",
            "tool": "spawnAgent",
            "status": "completed",
            "senderThreadId": THREAD,
            "receiverThreadIds": [CHILD],
            "agentsStates": {CHILD: {"status": "running", "message": None}},
        },
    })
    listed = harness.agents()

    assert found == settler.Settled(CHILD)
    assert listed.complete
    assert {entry.id for entry in listed.entries if entry.kind == "subagent"} == {
        found.agent,
    }


def test_a_codex_host_thread_s_act_is_the_main_loop_when_sole(tmp_path):
    host = CodexRollout(tmp_path, thread_id=THREAD)
    host.user("go")
    codex_ran(host)

    assert look(codex_own(tmp_path, host), sole=True) == settler.Settled(None)


# -- OpenCode ----------------------------------------------------------------------------

def opencode_ran(session_obj, output=LINE):
    message = session_obj.assistant()
    message.tool("bash", {"command": "moxi rounds claim"}, output=output)


def opencode_own(db, session_obj):
    path = db.write()
    return sessions.find("opencode", session_obj.id, root=path).hits[0].source


def test_an_opencode_child_session_s_act_is_that_child_by_its_session_id(tmp_path):
    db = OpenCodeDb(tmp_path)
    parent = db.session()
    parent.user("go")
    child = parent.child()
    child.user("build it")
    opencode_ran(child)

    found = look(opencode_own(db, parent), sole=False)
    calls = []

    def json(method, path, *, timeout):
        calls.append((method, path, timeout))
        if path == f"/session/{parent.id}/children":
            return 200, [{"id": child.id}]
        if path == "/session/status":
            return 200, {child.id: {"type": "busy"}}
        raise AssertionError(f"unexpected OpenCode request: {method} {path}")

    harness = turns.opencode.OpenCodeHarness(tmp_path)
    harness.session_id = parent.id
    harness.http = SimpleNamespace(json=json)
    listed = harness.agents()

    assert found == settler.Settled(child.id)
    assert listed.complete
    assert {entry.id for entry in listed.entries if entry.kind == "subagent"} == {
        found.agent,
    }
    assert calls == [
        ("GET", f"/session/{parent.id}/children", 2.0),
        ("GET", "/session/status", 2.0),
    ]


def test_an_opencode_session_s_own_act_is_the_main_loop_when_sole(tmp_path):
    db = OpenCodeDb(tmp_path)
    parent = db.session()
    parent.user("go")
    opencode_ran(parent)

    assert look(opencode_own(db, parent), sole=True) == settler.Settled(None)


# -- the whole act -----------------------------------------------------------------------

def test_settle_finds_the_session_s_record_and_records_its_agent(tmp_path, monkeypatch):
    main = ClaudeTranscript(tmp_path)
    main.user("go")
    sub = main.subagent(SUBAGENT)
    sub.user("build it")
    ran_claim(sub)
    main.write()
    recorded = []
    monkeypatch.setattr(settler, "record_agent",
                        lambda name, act, agent: recorded.append((name, act, agent)))

    class Rooted:
        def __getattr__(self, name):
            return getattr(sessions, name)

        @staticmethod
        def find(harness, session):
            return sessions.find(harness, session, root=tmp_path)

    given = {"name": "proj-a/a-round", "stage": "B1", "build": "0" * 16, "act": ACT,
             "verb": "claim", "harness": "claude", "session": main.session_id,
             "sole": False, "deadline_s": 2.0}
    clock = Clock()

    assert settler.settle(given, api=Rooted(), clock=clock, sleep=clock.sleep) == (
        settler.Settled(SUBAGENT))
    assert recorded == [("proj-a/a-round", ACT, SUBAGENT)]


def test_a_session_no_root_holds_is_given_up_at_the_deadline(tmp_path):
    clock = Clock()
    given = {"name": "proj-a/a-round", "act": ACT, "verb": "claim", "harness": "claude",
             "session": "00000000-0000-4000-8000-000000000000", "sole": True,
             "deadline_s": 2.0}

    class Rooted:
        @staticmethod
        def find(harness, session):
            return sessions.find(harness, session, root=tmp_path)

    assert settler.settle(given, api=Rooted(), clock=clock, sleep=clock.sleep) is None
    assert clock.now == 2.0


def test_the_settler_starts_only_for_an_act_with_a_session(monkeypatch):
    started = []

    def spawn(argv, **how):
        started.append((argv, how))

    monkeypatch.setattr(acts, "sessions_api", lambda: sessions)

    assert not acts.start_settler(name="p/r", stage="B1", build="0" * 16, act=ACT,
                                  verb="claim", caller_=acts.NO_SESSION, spawn=spawn)
    assert acts.start_settler(name="p/r", stage="B1", build="0" * 16, act=ACT,
                              verb="claim", caller_=acts.Caller("codex", "t", sole=True),
                              at_s=100.0, spawn=spawn)
    [(argv, how)] = started
    assert argv[1:4] == ["-P", "-m", "moxi_rounds.settler"]
    assert how["detached"] is True
    import json

    assert json.loads(argv[4])["deadline_s"] == 100.0 + acts.SETTLE_S
