"""The status line (`listen_status`): one line per child on the parent's tool results,
every word a label, a preset's word or a state word."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

import pytest

from moxi_launcher import children, firing, first, listen_children, listen_status, listeners
from moxi_launcher import store

turns = first.turns_api(quiet=True)
if turns is None:
    pytest.skip("turns is not installed", allow_module_level=True)

MAIN_SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
FIRST_SID = "9a8b7c6d-1111-4222-8333-444455556666"
TAGS = ["ruling", "design", "code", "sessions", "goal"]
OPEN, IN_FLIGHT = {"state": "open", "end": None}, {"state": "in-flight", "end": None}
PASSED = {"state": "ended", "end": "passed"}
FAILED = {"state": "ended", "end": "launch-failed"}


@dataclass
class Event:
    event: str
    harness: str
    session_id: str | None
    env: dict[str, str] = field(default_factory=dict)
    agent_id: str | None = None
    tool: str | None = "Bash"


class Turns:
    """turns as the status row reads it: each session's invocation answers."""

    REPORT_ENV = turns.REPORT_ENV

    def __init__(self, by_session):
        self.by_session = by_session
        self.asked: list[str] = []

    def find(self, *, session_id):
        answers = self.by_session.get(session_id)
        return None if answers is None else _Session(answers, self.asked)


@dataclass
class _Session:
    answers: dict
    asked: list

    def invocation(self, invocation):
        self.asked.append(invocation)
        return self.answers.get(invocation, {"state": "unknown", "end": None})


def part(n):
    return {"preset": f"part{n}", "name": f"part{n}", "trigger": "none",
            "lifetime": "until-report", "status_label": f"part {n}", "status_tags": TAGS}


def first_fork(**over):
    return {"preset": "split", "name": "split", "trigger": "prompt-submit",
            "lifetime": "with-parent", "status": "parent-tools",
            "status_label": "first fork", "children": [part(1), part(2), part(3)], **over}


@pytest.fixture
def conn():
    conn = store.connect()
    yield conn
    conn.close()


@pytest.fixture(autouse=True)
def claimed(monkeypatch):
    def claim(event, conn):
        rid = event.env.get(listeners.REQUEST_ENV)
        return store.get(conn, rid) if rid else None
    monkeypatch.setattr(listeners, "claim", claim)


@pytest.fixture
def env():
    return {**os.environ, listeners.REQUEST_ENV: "main"}


@pytest.fixture
def unstamped():
    return {k: v for k, v in os.environ.items() if k != listeners.REQUEST_ENV}


def main_launch(conn, kids):
    return store.insert(conn, request_id="main", by="someone", harness="claude",
                        target="slot", cwd="/work", values={"children": kids},
                        argv=["claude"], env={listeners.REQUEST_ENV: "main"},
                        posture="operator", session_id=MAIN_SID).row


def launch(conn, request_id, *, of, name, invocation, session_id, fire_text=None,
           kids=()):
    brief = "the brief" + (f"\n\n{children.FIRE_HEADING}\n{fire_text}" if fire_text
                           else "")
    duty = json.dumps({"invocation": invocation, "child": name})
    return store.insert(conn, request_id=request_id, by="someone", harness="claude",
                        target="slot", cwd="/work", values={"children": list(kids)},
                        argv=["claude"], env={listeners.REQUEST_ENV: request_id,
                                              turns.REPORT_ENV: duty},
                        posture="operator", session_id=session_id, child_of=of,
                        child=name, lifetime="until-report", brief=brief).row


@pytest.fixture
def status(monkeypatch):
    """The status row's answer for one tool call of the main session, turns as given."""
    def ask(env, turns_):
        monkeypatch.setattr(listen_status, "_turns_api", lambda: turns_)
        return listen_status.after_tool(Event("after-tool", "claude", MAIN_SID, env))
    return ask


def fire_first(conn, env, *, text="two configs", launched=True):
    firing.note_fired("main", "inv-a", "split", prompted=True, env=env)
    if launched:
        launch(conn, "fork-a", of=MAIN_SID, name="split", invocation="inv-a",
               session_id=FIRST_SID, fire_text=text,
               kids=[part(1), part(2), part(3)])


def fire_part(conn, env, n, invocation, text, *, launched=True, request_id=None):
    firing.note_fired("fork-a", invocation, f"part{n}", env=env)
    if launched:
        launch(conn, request_id or f"part-{invocation}", of=FIRST_SID, name=f"part{n}",
               invocation=invocation, session_id=f"sid-{invocation}", fire_text=text)


# -- the states ---------------------------------------------------------------------------


def test_a_first_fork_fired_with_no_launch_yet_reads_fired(conn, env, status):
    main_launch(conn, [first_fork()])
    fire_first(conn, env, launched=False)
    assert status(env, Turns({MAIN_SID: {"inv-a": OPEN}})) == "first fork: fired"


def test_each_state_of_the_parts_reads_as_its_word(conn, env, status):
    main_launch(conn, [first_fork()])
    fire_first(conn, env)
    fire_part(conn, env, 1, "inv-1", "part 1, ruling sessions: the S116 run")
    fire_part(conn, env, 2, "inv-2", "part 2, code: the push line", launched=False)
    fire_part(conn, env, 3, "inv-3", "part 3, goal: the operator's aim")
    said = status(env, Turns({MAIN_SID: {"inv-a": OPEN},
                              FIRST_SID: {"inv-1": PASSED, "inv-2": OPEN,
                                          "inv-3": FAILED}}))
    assert said.splitlines() == ["first fork: running",
                                 "part 1 ruling sessions: reported",
                                 "part 2: fired",
                                 "part 3 goal: ended"]


def test_a_part_running_reads_running_and_in_flight_reads_reported(conn, env, status):
    main_launch(conn, [first_fork()])
    fire_first(conn, env)
    fire_part(conn, env, 1, "inv-1", "part 1, design: x")
    fire_part(conn, env, 2, "inv-2", "part 2, code: y")
    said = status(env, Turns({MAIN_SID: {"inv-a": OPEN},
                              FIRST_SID: {"inv-1": OPEN, "inv-2": IN_FLIGHT}}))
    assert said.splitlines()[1:] == ["part 1 design: running", "part 2 code: reported"]


def test_a_part_fired_again_reads_fired_again_until_it_reports(conn, env, status):
    main_launch(conn, [first_fork()])
    fire_first(conn, env)
    fire_part(conn, env, 1, "inv-1", "part 1, ruling: x")
    fire_part(conn, env, 1, "inv-1b", "part 1, ruling: x, with the finding",
              request_id="part-again")
    answers = {MAIN_SID: {"inv-a": OPEN}, FIRST_SID: {"inv-1": PASSED, "inv-1b": OPEN}}
    assert status(env, Turns(answers)).splitlines()[1:] == ["part 1 ruling: fired again"]
    answers[FIRST_SID]["inv-1b"] = PASSED
    assert status(env, Turns(answers)).splitlines()[1:] == ["part 1 ruling: reported"]


def test_the_lines_stop_once_the_first_forks_report_is_delivered_or_it_ended(conn, env, status):
    main_launch(conn, [first_fork()])
    fire_first(conn, env)
    fire_part(conn, env, 1, "inv-1", "part 1, ruling: x")
    in_flight = status(env, Turns({MAIN_SID: {"inv-a": IN_FLIGHT}, FIRST_SID: {}}))
    assert in_flight.splitlines()[0] == "first fork: reported"
    assert status(env, Turns({MAIN_SID: {"inv-a": PASSED}})) is None
    assert status(env, Turns({MAIN_SID: {"inv-a": FAILED}})) is None
    assert status(env, Turns({})) is None


def test_parts_fired_before_this_firing_of_the_first_fork_are_not_shown(conn, env, status):
    main_launch(conn, [first_fork()])
    fire_first(conn, env)
    fire_part(conn, env, 1, "inv-1", "part 1, ruling: x")
    path = firing.fired_path("fork-a", env)
    notes = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    path.write_text("".join(json.dumps({**n, "at": 1.0}) + "\n" for n in notes),
                    encoding="utf-8")
    said = status(env, Turns({MAIN_SID: {"inv-a": OPEN}, FIRST_SID: {"inv-1": OPEN}}))
    assert said == "first fork: running"


def test_a_session_whose_children_set_no_status_gets_nothing_and_asks_no_one(conn, env, status):
    main_launch(conn, [first_fork(status=None)])
    fire_first(conn, env)
    turns_ = Turns({MAIN_SID: {"inv-a": OPEN}})
    assert status(env, turns_) is None and turns_.asked == []


def test_a_subagents_tool_call_gets_nothing(conn, env):
    main_launch(conn, [first_fork()])
    fire_first(conn, env)
    event = Event("after-tool", "claude", MAIN_SID, env, agent_id="agent-1")
    assert listen_status.after_tool(event) is None


def test_a_launch_the_endpoint_does_not_hold_gets_nothing():
    assert listen_status.after_tool(Event("after-tool", "claude", MAIN_SID, {})) is None


def test_a_label_left_unset_is_the_childs_name(conn, env, status):
    main_launch(conn, [first_fork(status_label="")])
    fire_first(conn, env)
    assert status(env, Turns({MAIN_SID: {"inv-a": OPEN}, FIRST_SID: {}})) == \
        "split: running"


# -- no content from a child's work -------------------------------------------------------


def test_tags_are_matched_only_in_the_head_before_the_first_colon():
    child = part(1)
    assert listen_status.tags(child, "part 1, sessions goal: a ruling on the code") == \
        ["sessions", "goal"]
    assert listen_status.tags(child, "part 1: design ruling code") == []
    assert listen_status.tags(child, "part 1, Goal RULING") == ["ruling", "goal"]
    assert listen_status.tags(child, "part 1, rulings codes") == []
    assert listen_status.tags({**child, "status_tags": []}, "part 1, ruling: x") == []


@pytest.mark.parametrize("text", [
    "part 1, ruling: S116 says the daily run is non-blocking",
    "part 2, code sessions: notes/home/moxi/designs/rulings.md line 40",
    "part 3, goal: design ruling code sessions goal, 99.997% from cache",
    "S123 ruling /home/you/notes: part 3",
])
def test_a_fire_texts_sentence_never_reaches_the_line(conn, env, text, status):
    main_launch(conn, [first_fork()])
    fire_first(conn, env, text="the operator's message: S116 and /home/you/x")
    fire_part(conn, env, 1, "inv-1", text)
    said = status(env, Turns({MAIN_SID: {"inv-a": OPEN}, FIRST_SID: {"inv-1": OPEN}}))
    allowed = {"first", "fork", "part", "1", *TAGS, *(w for s in listen_status.STATES
                                                     for w in s.split())}
    words = set(re.findall(r"[^\s:]+", said))
    assert words <= allowed, words - allowed
    assert "S116" not in said and "S123" not in said and "/" not in said


def test_the_fire_text_is_read_from_below_the_heading_only():
    assert listen_status.fire_text("brief") is None
    assert listen_status.fire_text(None) is None
    brief = f"brief\n\n{children.FIRE_HEADING}\npart 1, code: x"
    assert listen_status.fire_text(brief) == "part 1, code: x"


# -- the notes and the keys ---------------------------------------------------------------


def test_a_prompt_firing_is_noted_and_the_wait_leaves_it_out(env):
    firing.note_fired("main", "inv-a", "split", prompted=True, env=env)
    firing.note_fired("main", "inv-b", "other", env=env)
    assert [n["child"] for n in firing.firings("main", env)] == ["split", "other"]
    assert firing.fired_by("main", env) == {"other": "inv-b"}


@dataclass
class Prompt:
    env: dict
    session_id: str = MAIN_SID
    event: str = "prompt"
    harness: str = "claude"
    text: str = "the message"
    own: bool = True
    cwd: str = "/work"


@pytest.fixture
def prompting(monkeypatch):
    monkeypatch.setattr(firing, "start", lambda job, env=None: None)
    monkeypatch.setattr(listen_children, "trigger_problem", lambda child, row: None)


def headless(child):
    return {**child, "target": ["headless"], "report": {}}


def test_the_prompt_row_notes_each_firing(conn, env, prompting):
    main_launch(conn, [headless(first_fork())])
    fired = listen_children.prompt(Prompt(dict(env)))
    [note] = firing.firings("main", env)
    assert note["prompted"] and note["child"] == "split"
    assert note["invocation"] == fired[0].invocation


def test_a_prompt_firing_no_status_line_reads_is_not_noted(conn, env, prompting):
    main_launch(conn, [headless(first_fork(status=None))])
    fired = listen_children.prompt(Prompt(dict(env)))
    assert [f.child for f in fired] == ["split"]
    assert not firing.fired_path("main", env).exists()


@pytest.mark.parametrize("shown", [True, False])
def test_a_child_launch_notes_its_own_prompt_firings_only_when_its_parent_shows_it(
        conn, env, prompting, shown):
    recall = headless({"preset": "recall", "name": "recall", "trigger": "prompt-submit",
                       "lifetime": "until-report"})
    main_launch(conn, [first_fork(**({} if shown else {"status": None}))])
    launch(conn, "fork-a", of=MAIN_SID, name="split", invocation="inv-a",
           session_id=FIRST_SID, kids=[recall])
    child_env = {**env, listeners.REQUEST_ENV: "fork-a"}
    fired = listen_children.prompt(Prompt(child_env, session_id=FIRST_SID))
    assert [f.child for f in fired] == ["recall"]
    assert [n["child"] for n in firing.firings("fork-a", env)] == (["recall"] if shown
                                                                    else [])


# -- what a session with no status child pays ---------------------------------------------


def test_the_after_tool_row_is_registered_with_its_floor():
    [row] = [r for r in listeners.LISTENERS
             if r[1] == "moxi_launcher.listen_status:after_tool"]
    assert row[2] == {"floor": "moxi_launcher.listen_status:floor"}


def test_the_floor_reads_never_unless_the_launch_has_a_status_child(conn, env, unstamped,
                                                                    monkeypatch):
    def no_claim(event, conn):
        raise AssertionError("the floor claimed")
    monkeypatch.setattr(listeners, "claim", no_claim)
    ready = Event("ready", "claude", MAIN_SID, env)
    assert listen_status.floor(Event("ready", "claude", MAIN_SID, unstamped)) == \
        listen_status.NEVER
    assert listen_status.floor(ready) == listen_status.NEVER          # unknown launch
    main_launch(conn, [first_fork(status=None)])
    assert listen_status.floor(ready) == listen_status.NEVER
    store.insert(conn, request_id="shown", by="someone", harness="claude", target="slot",
                 cwd="/work", values={"children": [first_fork()]}, argv=["claude"],
                 env={listeners.REQUEST_ENV: "shown"}, posture="operator",
                 session_id=FIRST_SID)
    shown = Event("ready", "claude", FIRST_SID, {**env, listeners.REQUEST_ENV: "shown"})
    assert listen_status.floor(shown) == 0


def test_the_floor_reads_zero_on_a_fault(env, monkeypatch):
    def broken():
        raise OSError("disk")
    monkeypatch.setattr(listeners, "open_store", broken)
    assert listen_status.floor(Event("ready", "claude", MAIN_SID, env)) == 0


def test_a_launch_with_no_status_child_is_never_claimed(conn, env, monkeypatch):
    main_launch(conn, [first_fork(status=None)])
    fire_first(conn, env)
    claimed: list = []
    monkeypatch.setattr(listeners, "claim", lambda event, conn: claimed.append(event))
    turns_ = Turns({MAIN_SID: {"inv-a": OPEN}})
    monkeypatch.setattr(listen_status, "_turns_api", lambda: turns_)
    assert listen_status.after_tool(Event("after-tool", "claude", MAIN_SID, env)) is None
    assert claimed == [] and turns_.asked == []


def test_an_unstamped_session_opens_no_store(unstamped, monkeypatch):
    opened: list = []
    monkeypatch.setattr(listeners, "open_store", lambda: opened.append(1))
    event = Event("after-tool", "claude", MAIN_SID, unstamped)
    assert listen_status.after_tool(event) is None
    assert opened == []


@pytest.mark.parametrize("key, value", [
    ("status", "parent-tools"), ("status_label", "part 1"), ("status_label", "first fork"),
    ("status_tags", TAGS), ("status_tags", []),
])
def test_the_status_keys_are_kept(key, value):
    settings, problems, _ = children._check_keys_all("part", {key: value}, "claude")
    assert problems == [] and settings[key] == value


@pytest.mark.parametrize("key, value", [
    ("status", "slots"), ("status", True), ("status_label", "part: 1"),
    ("status_label", ""), ("status_label", "a\nb"), ("status_tags", "ruling"),
    ("status_tags", ["two words"]), ("status_tags", ["S116:x"]),
])
def test_a_bad_status_key_is_refused(key, value):
    _, problems, refused = children._check_keys_all("part", {key: value}, "claude")
    assert [p.code for p in problems] == ["child-key"] and refused == {key}
