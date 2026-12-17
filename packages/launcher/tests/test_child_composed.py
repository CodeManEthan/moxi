"""A read-and-search helper child composed from the feed, reply, parent-refusal,
instructions and report keys together: its preset checks clean, and a launch that turns
it on tells the parent how to ask it, fires it at the person's prompt with a report duty
that streams findings by topic and takes the report as it stands at the limit, feeds it
later prompts, asks and replies instead of starting another, refuses the parent's recall
calls while the fork runs its own, and has the parent's turns endpoint keep each finding,
headed by its topic, and the report hidden for the parent's next tool result. The
README's example of the same helper checks clean and fires the same way."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_launcher import (catalog, children, feed, firing, first, listen_children,
                           listeners, presets, store, tool_limit)
from moxi_launcher.compose import Context, claude, common
from moxi_launcher.presets import Request

turns = first.turns_api(quiet=True)
if turns is None:
    pytest.skip("turns is not installed", allow_module_level=True)

README = Path(__file__).resolve().parents[1] / "README.md"
PARENT_SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
RECALL = ["command:moxi memory search", "command:moxi sessions read"]
ASK = 'moxi launcher child helper "<what>"'
REMIND = "Recall is the helper's: ask it."

#: The helper as a presets file holds it, turned on for one seat.
PRESETS = f"""
[child.helper]
start = "fork"
route = "session"
target = ["slot", "headless"]
trigger = "prompt-submit"
trigger_prompts = "own"
hold = "none"
delivery = "with-prompt"
late_report = "wake"
lifetime = "until-report"
refire = "feed"
parent_replies = "feed-and-wait"
parent_refuse = {json.dumps(RECALL)}
parent_instructions = "Answer at once. To recall anything, ask with {ASK.replace('"', '\\"')}."
parent_reminder = "{REMIND}"
parent_reminder_calls = 8
brief = "Recall and connect what the session needs; read and search only."
tool_limit = "listed"
tool_limit_list = ["read", "search", "command:moxi memory search",
                   "command:moxi sessions read"]
run_limit_s = 180
run_limit_calls = 0
report_grace_s = 60

[child.helper.report]
to = "parent"
references = ["path"]
nothing_found = "NOTHING"
deliver_nothing_found = false
stream_findings = true
group_by_topic = true
at_limit = "as-is"
checklist = ["assumptions", "claims"]

[seat.planner]
harness = "claude"
identity = "planner"

[seat.planner.child.helper]
"""


def every(_name: str) -> bool:
    return True


@dataclass
class Event:
    """A session event as turns hands one to a listener."""

    event: str
    env: dict[str, str]
    harness: str = "claude"
    session_id: str | None = PARENT_SID
    text: str | None = None
    own: bool | None = None
    reply_text: str | None = None
    delivery_by: str | None = None
    delivery_senders: tuple | None = None
    cwd: str | None = "/work"
    recent_turns: tuple = field(default_factory=tuple)


@pytest.fixture
def headless_here(monkeypatch):
    """No slots run here and no module ships a child, so the child runs headless."""
    monkeypatch.setattr(catalog, "slots_here", lambda: False)
    monkeypatch.setattr(catalog, "CONDITIONS",
                        {**catalog.CONDITIONS, "slots-here": lambda _harness: "no slots"})
    monkeypatch.setattr(children, "_module_entries",
                        lambda given: list(given) if given is not None else [])


def readme_helper() -> str:
    """The README's composed helper, as its TOML block shows it, with the seat given the
    comms name a reporting child needs."""
    text = README.read_text(encoding="utf-8")
    after = text[text.index("These keys compose."):]
    block = re.search(r"```toml\n(.*?)```", after, re.S).group(1)
    return block.replace("[seat.planner.child.helper]",
                         '[seat.planner]\nidentity = "planner"\n\n'
                         "[seat.planner.child.helper]")


def write_presets(text: str) -> None:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def resolved_helper() -> dict:
    got = presets.resolve(Request(seat="planner", cwd="/work"), presets=presets.read(),
                          available=every)
    (child,) = got.children
    return child.as_json()


@pytest.fixture
def helper(headless_here):
    """The helper as the planner seat's launch resolves it and its row records it."""
    write_presets(PRESETS)
    return resolved_helper()


@pytest.fixture
def launched(helper):
    """The planner's launch row, the helper on it."""
    conn = store.connect()
    try:
        store.insert(conn, request_id="p1", by="someone", harness="claude",
                     target="slot", cwd="/work",
                     values={"mode": "interactive", "name": "planner",
                             "children": [helper]},
                     argv=["claude"], env={listeners.REQUEST_ENV: "p1"},
                     posture="operator", session_id=PARENT_SID, identity="planner@acme")
    finally:
        conn.close()
    return helper


@pytest.fixture
def fired(monkeypatch):
    """The firings, feeders and listener claims, recorded in place of processes."""
    seen = {"jobs": [], "feeders": []}
    monkeypatch.setattr(firing, "start", lambda job, env=None: seen["jobs"].append(job))
    monkeypatch.setattr(feed, "proc", SimpleNamespace(
        spawn=lambda argv, **_kw: seen["feeders"].append(argv)))

    def claim(event, conn):
        rid = event.env.get(listeners.REQUEST_ENV)
        return store.get(conn, rid) if rid else None

    monkeypatch.setattr(listeners, "claim", claim)
    return seen


def session_env() -> dict[str, str]:
    return {**os.environ, listeners.REQUEST_ENV: "p1"}


def prompt(text: str) -> Event:
    return Event("prompt", session_env(), text=text, own=True)


def queued_kinds() -> list[str]:
    state = feed._read(PARENT_SID, "helper", session_env())  # noqa: SLF001 -- the queue file is the seam
    return [entry["kind"] for entry in state["queue"]]


def compose(**values):
    ctx = Context(request_id="p1", session_id=PARENT_SID, actor="ann",
                  runs_dir="/state/runs", moxi="moxi", modules=frozenset({"turns"}))
    return claude.compose({"harness": "claude", "cwd": "/work", **values}, ctx)


def judged(env, command):
    guards = pytest.importorskip("moxi_turns.guards")
    tool_list = pytest.importorskip("moxi_turns.tool_list")
    answer = tool_list.judge(guards.ToolCall(
        harness="claude", session_id="s1", agent_id=None, tool="Bash",
        input={"command": command}, cwd=None, env=env))
    return None if answer is None else answer.reason


def test_the_composed_preset_checks_clean(headless_here):
    write_presets(PRESETS)
    assert [(p.where, p.code, p.problem) for p in presets.check(available=every)] == []


def test_the_readme_example_checks_clean_and_fires_with_the_prompt(headless_here):
    write_presets(readme_helper())
    assert [(p.where, p.code, p.problem) for p in presets.check(available=every)] == []
    helper = resolved_helper()
    assert (helper["delivery"], helper["late_report"], helper["hold"],
            helper["report"]["stream_findings"], helper["report"]["group_by_topic"]) == (
        "with-prompt", "wake", "none", True, True)


def test_the_launch_records_every_composed_key(helper):
    assert (helper["refire"], helper["parent_replies"], helper["hold"],
            helper["delivery"], helper["late_report"], helper["report_grace_s"]) == (
        "feed", "feed-and-wait", "none", "with-prompt", "wake", 60)
    assert helper["parent_refuse"] == RECALL and ASK in helper["parent_instructions"]
    assert (helper["parent_reminder"], helper["parent_reminder_calls"]) == (REMIND, 8)
    assert helper["rows"]["run_limit_s"] == 180 and helper["rows"]["run_limit_calls"] == 0
    report = helper["report"]
    assert (report["stream_findings"], report["group_by_topic"], report["at_limit"],
            report["checklist"]) == (True, True, "as-is", ["assumptions", "claims"])


def test_the_parent_is_told_how_to_ask_at_its_start(launched, fired):
    [told] = listen_children.start(Event("start", session_env()))
    assert isinstance(told, turns.KeptText) and ASK in told.text


def test_a_prompt_fires_the_helper_unheld_with_its_life_bound(launched, fired):
    out = listen_children.prompt(prompt("Why did the deploy fail?"))
    assert len(out) == 2 and isinstance(out[0], turns.Fired) and out[1] == REMIND
    got = out[0]
    assert (got.child, got.hold, got.wait_s, got.delivery, got.late_report,
            got.life_s) == ("helper", "none", 0.0, "with-prompt", "wake", 240)
    [job] = fired["jobs"]
    assert (job.source, job.prompt) == (feed.PROMPT, "Why did the deploy fail?")
    assert fired["feeders"] == []


def launch_fork(job):
    """The fork's launch for `job`, its start recorded in place of a process: the
    parent it forks and the launch's keywords."""
    started = []

    def start(session_id, **kw):
        started.append((session_id, kw))
        return SimpleNamespace(exit_code=0, request_id=kw["request_id"],
                               session_id="child-sid"), session_id

    comms = SimpleNamespace(grant_sender=lambda *_args, **_kw: "g-1",
                            revoke_grant=lambda _grant: None)
    firing.launch_child(job, "the brief", turns=turns, comms=comms, start=start)
    [launch] = started
    return launch


def test_the_fork_gets_a_streaming_as_is_checklist_duty_that_waits_for_the_reply(
        launched, fired):
    listen_children.prompt(prompt("Why did the deploy fail?"))
    [job] = fired["jobs"]
    of, kw = launch_fork(job)
    assert of == PARENT_SID and kw["target"] == "headless"
    mark = kw["child"]
    duty = json.loads(mark.stamps[turns.REPORT_ENV])
    assert (duty["stream_findings"], duty["group_by_topic"], duty["at_limit"],
            duty["checklist"]) == (True, True, "as-is", ["assumptions", "claims"])
    assert duty["await_by"] == feed.BY[feed.REPLY]
    assert mark.rows[tool_limit.LIMIT] == "listed"
    assert mark.rows[tool_limit.LIST] == [
        "read", "search", *RECALL, "command:moxi turns report"]
    assert turns.REFUSE_ENV not in mark.stamps


def test_later_prompts_asks_and_replies_feed_the_running_helper(
        launched, fired, monkeypatch):
    listen_children.prompt(prompt("Why did the deploy fail?"))
    listen_children.after_tool(Event("after-tool", session_env(), own=True,
                                     reply_text="It looks like a timeout."))
    assert listen_children.prompt(prompt("And the one before?")) == [REMIND]
    session_obj = SimpleNamespace(session_id=PARENT_SID, close=lambda: None)
    monkeypatch.setattr(firing, "_turns", lambda _given: SimpleNamespace(
        find=lambda **_kw: session_obj, report_flight_s=lambda _env: 10))
    assert firing.fire_one("helper", prompt="the last deploy fix",
                           env=session_env()) is None
    assert len(fired["jobs"]) == 1
    assert queued_kinds() == [feed.REPLY, feed.PROMPT, feed.ASK]
    # The stand-in feeder holds no feeder lock, so each queued entry asks for one.
    assert [argv[1:] for argv in fired["feeders"]] == \
        [["launcher", "feed-child", PARENT_SID, "helper"]] * 3


def test_the_parent_is_reminded_on_every_eighth_tool_call_of_a_turn(launched, fired):
    listen_children._calls.clear()  # noqa: SLF001 -- listener process state
    call = Event("after-tool", session_env(), own=True)
    got = [listen_children.remind_after_tool(call) for _ in range(16)]
    assert [i + 1 for i, text in enumerate(got) if text == REMIND] == [8, 16]
    listen_children.turn(Event("turn", session_env(), own=True))
    assert listen_children.remind_after_tool(call) is None
    assert listen_children.remind_floor(Event("ready", session_env())) == 0


def test_the_parents_recall_is_refused_while_the_fork_runs_its_own(launched):
    parent = compose(children=[launched])
    stamp = parent.env[turns.REFUSE_ENV]
    assert judged({turns.REFUSE_ENV: stamp}, "moxi memory search deploy") is not None
    assert judged({turns.REFUSE_ENV: stamp}, "moxi sessions read s1") is not None
    assert judged({turns.REFUSE_ENV: stamp}, "grep -rn deploy .") is None
    parent_env = common.child_env({"PATH": "/usr/bin"}, parent, modules.session_env(),
                                  is_windows=False)
    fork_env = common.child_env(parent_env, compose(), modules.session_env(),
                                is_windows=False)
    assert turns.REFUSE_ENV not in fork_env
    assert judged(fork_env, "moxi memory search deploy") is None


def parent_harness():
    """The parent session's harness as its turns endpoint sees it: its steers and
    deliveries recorded, never handed on."""
    base = pytest.importorskip("moxi_turns.harness").Harness

    class Parent(base):
        name = "claude"
        can = frozenset({"deliver", "steer"})
        cwd = "/work"

        def __init__(self):
            self.submitted, self.appended = [], []

        def submit(self, delivery) -> None:
            self.submitted.append(delivery)

        def append(self, delivery) -> None:
            self.appended.append(delivery)

    return Parent()


@pytest.fixture
def endpoint(launched, fired):
    """The planner's turns endpoint, in this process, its prompt row the launcher's own
    child row: the person's prompt reaches it as it reaches a session's."""
    endpoint_mod = pytest.importorskip("moxi_turns.endpoint")
    turns_listeners = pytest.importorskip("moxi_turns.listeners")
    row = turns_listeners.Listener("launcher", frozenset({"prompt"}),
                                   "moxi_launcher.listen_children:prompt")
    harness = parent_harness()
    ep = endpoint_mod.Endpoint(harness, registry=turns_listeners.Registry(listeners=(row,)),
                               session_id=PARENT_SID, env=session_env())
    ep.prepare()
    yield ep, harness
    ep.stop("the test ended")


def test_the_forks_tool_list_admits_its_topic_lines_and_findings(launched, fired):
    tool_list = pytest.importorskip("moxi_turns.tool_list")
    listen_children.prompt(prompt("Why did the deploy fail?"))
    [job] = fired["jobs"]
    _, kw = launch_fork(job)
    entries = kw["child"].rows[tool_limit.LIST]
    for command in ('moxi turns report --topics "Deploy, Config"',
                    'moxi turns report --finding "the deploy timed out" --topic "Deploy"',
                    'moxi turns report --topic Deploy --done',
                    "moxi turns report 'the report'"):
        assert tool_list.shell_admits({"command": command}, entries), command
    assert not tool_list.shell_admits(
        {"command": 'moxi turns report --topic Deploy --done; rm x'}, entries)


def test_the_forks_topic_lines_reach_the_parent_headed_by_their_topic(endpoint, fired):
    """The fork's own duty, read from its stamp, drives turns' reporter; each line it
    posts is placed in the parent's endpoint as the report route places a finding."""
    ep, harness = endpoint
    report = pytest.importorskip("moxi_turns.report")
    ep.prompt("Why did the deploy fail?", "composer")
    [job] = fired["jobs"]
    _, kw = launch_fork(job)
    duty = report.read_duty(kw["child"].stamps)
    ep.turn_started("turn-1")

    class Route:
        def claim(self, grant):
            return f"cred-{grant}"

        def finding(self, _claim, invocation, text):
            ep.place_report(invocation, text, kind="steer", report_kind="finding")

    fork = report.Reporter(duty, cwd="/work", session=lambda: "child-sid",
                           route_obj=Route(), known={})
    with pytest.raises(ValueError, match="name your two or three topics first"):
        fork.finding("too early", topic="Deploy")
    fork.name_topics("Deploy, Config")
    assert ep.after_tool("Read") == "Finding from helper:\nTopics: Deploy, Config"
    fork.finding("the deploy timed out", topic="deploy")
    assert ep.after_tool("Read") == "Finding from helper:\nTopic Deploy:\nthe deploy timed out"
    fork.topic_done("Deploy")
    assert ep.after_tool("Read") == "Finding from helper:\nTopic Deploy is done"
    with pytest.raises(ValueError, match="topic Deploy is done"):
        fork.finding("more", topic="Deploy")
    assert ep.invocations.state(job.invocation)["state"] == "open"
    assert harness.appended == [] and harness.submitted == []


def test_the_helpers_findings_and_report_stay_hidden_for_the_parents_next_tool(
        endpoint, fired):
    ep, harness = endpoint
    ep.prompt("Why did the deploy fail?", "composer")
    [job] = fired["jobs"]
    ep.turn_started("turn-1")
    ep.place_report(job.invocation, "the deploy timed out", kind="steer",
                    report_kind="finding")
    assert ep.after_tool("Read") == "Finding from helper:\nthe deploy timed out"
    ep.invocations.accepted(job.invocation)
    ep.place_report(job.invocation, "the report", kind="steer")
    assert ep.after_tool("Read") == "Report from helper:\nthe report"
    assert ep.invocations.state(job.invocation)["end"] == "passed"
    assert harness.appended == [] and harness.submitted == []
