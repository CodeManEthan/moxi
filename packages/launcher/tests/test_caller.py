"""A child launched by a caller (`launch_child`) and its report read back through turns
(`wait_report`)."""

from __future__ import annotations

import contextlib
import json
import os
import types
from pathlib import Path

import pytest
from moxi import proc

from moxi_launcher import api, caller, children, firing, first, presets, store

turns = first.turns_api(quiet=True)
if turns is None:
    pytest.skip("turns is not installed", allow_module_level=True)

REPORT_ENV = turns.REPORT_ENV
PARENT_SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
CHILD_SID = "9a8b7c6d-1111-4222-8333-444455556666"

#: A chat recall as memory ships it: a fresh headless child with the caller's prompt as
#: its context, reporting to its caller.
RECALL = """
[child.recall]
start = "fresh"
context = "prompt"
target = ["headless"]
brief = "Find what the chat needs."
hold_cap_s = 90
lifetime = "until-report"

[child.recall.report]
to = "caller"
tries = 2
nothing_found = "NOTHING"
"""


def write(text: str) -> Path:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return file


def every(_name: str) -> bool:
    return True


class Launched:
    """`api.launch`, recorded: answers a started launch, or `exit_code` and `reason`."""

    def __init__(self, exit_code=0, reason=None, error=None):
        self.exit_code, self.reason, self.error = exit_code, reason, error
        self.requests: list = []

    def __call__(self, request, env=None):
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return api.LaunchResult(request_id=request.request_id, harness="claude",
                                target=request.typed["target"],
                                state="started" if not self.exit_code else "failed",
                                exit_code=self.exit_code, session_id=CHILD_SID,
                                reason=self.reason)


def launch(name="recall", **kw):
    launched = kw.pop("launch", None) or Launched()
    got = caller.launch_child(name, text=kw.pop("text", "what did we pick for the cache?"),
                              cwd="/work", launch=launched, available=every, **kw)
    return got, launched


def test_a_fresh_caller_child_launches_headless_with_its_duty_and_context():
    write(RECALL)
    got, launched = launch()
    [request] = launched.requests
    assert got.invocation and got.end is None and got.request_id == request.request_id
    assert request.typed["target"] == "headless" and request.cwd == "/work"
    assert request.typed["brief"] == ("Context from the session that started you:\n"
                                      "what did we pick for the cache?\n\n"
                                      "Find what the chat needs.")
    assert request.wall_clock_s == 90
    mark = request.child
    assert (mark.of, mark.name, mark.lifetime) == ("", "recall", "until-report")
    duty = json.loads(mark.stamps[REPORT_ENV])
    assert (duty["target"], duty["parent"], duty["invocation"]) == (
        "caller", None, got.invocation)
    assert (duty["tries"], duty["nothing_found"]) == (2, "NOTHING")


def test_a_callers_report_duty_takes_the_new_report_fields():
    write(RECALL.replace(
        'nothing_found = "NOTHING"',
        'nothing_found = "NOTHING"\nchecklist = ["claims"]\n'
        'stream_findings = true\ngroup_by_topic = true\nat_limit = "as-is"'))
    got, launched = launch()
    [request] = launched.requests
    duty = json.loads(request.child.stamps[REPORT_ENV])
    assert got.end is None
    assert duty["checklist"] == ["claims"]
    assert duty["stream_findings"] is True and duty["at_limit"] == "as-is"
    assert duty["group_by_topic"] is True


def test_defaults_change_a_callers_child_and_turn_it_on_for_no_launch():
    write(RECALL + '\n[defaults.child.recall]\nmodel = "haiku"\nhold_cap_s = 30\n')
    got, launched = launch()
    [request] = launched.requests
    assert request.typed["model"] == "haiku" and request.wall_clock_s == 30
    assert got.end is None
    plain = presets.resolve(presets.Request(cwd="/work"), presets=presets.read(),
                            available=every)
    assert plain.children == ()


def test_a_caller_childs_row_reads_kind_child_with_no_parent(tmp_path):
    with contextlib.closing(store.connect()) as conn:
        row = store.insert(conn, request_id="r1", by="memory", harness="claude",
                           target="headless", cwd="/work", values={}, argv=["claude"],
                           env={}, posture="operator", session_id=CHILD_SID,
                           child_of=None, child="recall",
                           lifetime="until-report").row
    assert row.kind == "child" and row.child_of is None


@pytest.mark.parametrize("start, to, lifetime", [
    ("fork", "caller", "until-report"), ("fresh", "parent", "until-report"),
    ("fresh", "caller", "with-parent")])
def test_a_child_that_needs_a_parent_is_refused_with_none(start, to, lifetime):
    write(f'[child.recall]\nstart = "{start}"\ntarget = ["headless"]\nbrief = "b"\n'
          f'lifetime = "{lifetime}"\n'
          f'[child.recall.report]\nto = "{to}"\n')
    code = "child-no-parent"
    launched = Launched()
    with pytest.raises(children.ChildRefused) as caught:
        launch(launch=launched)
    assert caught.value.code == code and launched.requests == [], caught.value.problem


FORK_RECALL = RECALL.replace('start = "fresh"\ncontext = "prompt"\n', 'start = "fork"\n')


@pytest.mark.parametrize("values, rows", [
    ({"tool_limit": "listed", "tool_limit_list": ["read", "command:git status"]},
     {"tool_limit": "listed",
      "tool_limit_list": ["read", "command:git status", "command:moxi turns report"]}),
    ({}, {})])
def test_a_fork_caller_child_takes_its_parent_s_limit_with_the_report_command(values,
                                                                               rows):
    write(FORK_RECALL)
    with contextlib.closing(store.connect()) as conn:
        store.insert(conn, request_id="p1", by="someone", harness="claude", target="slot",
                     cwd="/work", values=values, argv=["claude"], env={},
                     posture="operator", session_id=PARENT_SID, identity="lead")
    started = []

    def start(session_id, **kw):
        started.append(kw)
        return api.LaunchResult(request_id=kw["request_id"], harness="claude",
                                target=kw["target"], state="started", exit_code=0,
                                session_id=CHILD_SID), session_id

    got, _ = launch(parent=PARENT_SID, start=start)
    assert got.end is None
    mark = started[0]["child"]
    assert {k: mark.rows[k] for k in ("tool_limit", "tool_limit_list")
            if k in mark.rows} == rows


def test_a_child_reporting_to_its_parent_is_refused_with_a_parent_too():
    write(RECALL.replace('to = "caller"', 'to = "parent"'))
    with contextlib.closing(store.connect()) as conn:
        store.insert(conn, request_id="p1", by="someone", harness="claude", target="slot",
                     cwd="/work", values={}, argv=["claude"], env={}, posture="operator",
                     session_id=PARENT_SID, identity="lead")
    with pytest.raises(children.ChildRefused) as caught:
        launch(parent=PARENT_SID)
    assert caught.value.code == "child-key" and "caller or nowhere" in caught.value.problem


def test_an_unknown_child_is_refused():
    write(RECALL)
    with pytest.raises(children.ChildRefused) as caught:
        launch("nothing")
    assert caught.value.code == "unknown-child"


def test_a_declining_brief_ends_declined_with_nothing_launched(monkeypatch):
    write(RECALL)
    monkeypatch.setattr(children, "build_brief",
                        lambda child, facts: children.Brief(children.DECLINED))
    got, launched = launch()
    assert (got.end, got.exit_code, got.invocation is not None) == ("declined", 0, True)
    assert launched.requests == []


def test_the_brief_builder_is_given_the_callers_text(monkeypatch):
    write(RECALL)
    seen = []
    monkeypatch.setattr(children, "build_brief", lambda child, facts: seen.append(
        facts) or children.Brief(children.BUILT, "built"))
    launch(text="the chat's prompt")
    [facts] = seen
    assert (facts.prompt, facts.caller_text, facts.session) == (
        "the chat's prompt", "the chat's prompt", None)


@pytest.mark.parametrize("launched", [
    Launched(error=api.Refusal("target", "no room here", "wait")),
    Launched(exit_code=1, reason="the harness did not start"),
])
def test_a_refused_or_failed_launch_ends_launch_failed(launched):
    write(RECALL)
    got, _ = launch(launch=launched)
    assert got.end == "launch-failed" and got.exit_code == 1 and got.invocation


# -- a slot list ---------------------------------------------------------------------------

class SlotsApi:
    """slots' `show`, each slot number to what it shows (None: no such slot)."""

    def __init__(self, shown):
        self.shown, self.asked = shown, []

    def show(self, number):
        self.asked.append(number)
        return self.shown.get(number)


def slot_shown(*, launchable=False, state="running", hold=None):
    return types.SimpleNamespace(launchable=launchable, state=state, hold=hold,
                                 created="2026-12-01")


SLOT_RECALL = FORK_RECALL.replace('target = ["headless"]',
                                  'target = ["slot", "headless"]\nslot = [18, 19]')


def slot_launch(monkeypatch, place, slots_api):
    write(SLOT_RECALL)
    monkeypatch.setattr(firing, "place", lambda settings, harness: place)
    with contextlib.closing(store.connect()) as conn:
        store.insert(conn, request_id="p1", by="someone", harness="claude", target="slot",
                     cwd="/work", values={}, argv=["claude"], env={},
                     posture="operator", session_id=PARENT_SID, identity="lead")
    started = []

    def start(session_id, **kw):
        started.append(kw)
        return api.LaunchResult(request_id=kw["request_id"], harness="claude",
                                target=kw["target"], state="started", exit_code=0,
                                session_id=CHILD_SID), session_id

    got, _ = launch(parent=PARENT_SID, start=start, slots_api=slots_api)
    return got, started


def test_a_caller_childs_slot_list_takes_its_first_free_slot(monkeypatch):
    slots_api = SlotsApi({18: slot_shown(), 19: slot_shown(launchable=True)})
    got, started = slot_launch(monkeypatch, "slot", slots_api)
    assert got.end is None and started[0]["child"].rows["slot"] == "19"
    assert slots_api.asked == [18, 19]


def test_a_caller_childs_slot_list_with_none_free_ends_launch_failed_naming_them(
        monkeypatch):
    got, started = slot_launch(monkeypatch, "slot", SlotsApi({18: slot_shown()}))
    assert got.end == "launch-failed" and started == []
    assert "none of slots 18, 19 is free" in (got.reason or "")


def test_a_caller_childs_slot_list_is_dropped_headless(monkeypatch):
    got, started = slot_launch(monkeypatch, None, SlotsApi({}))
    assert got.end is None and started[0]["target"] == "headless"
    assert "slot" not in started[0]["child"].rows


# -- wait_report ----------------------------------------------------------------------------


class FakeTurns:
    """turns' kept ends of a caller's child, by invocation."""

    REPORT_ENV = REPORT_ENV
    Duty = turns.Duty

    def __init__(self, kept=None):
        self.kept = dict(kept or {})
        self.acks: list = []

    def kept_report(self, invocation, *, session_id):
        return self.kept.get((invocation, session_id))

    def ack(self, invocation, *, session_id):
        self.acks.append((invocation, session_id))
        return self.kept.pop((invocation, session_id), None) is not None


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def child_row(*, request_id="c1", invocation="inv-1", target="caller", pid=None):
    duty = json.dumps({"invocation": invocation, "child": "recall", "target": target,
                       "parent": None})
    with contextlib.closing(store.connect()) as conn:
        row = store.insert(conn, request_id=request_id, by="memory", harness="claude",
                           target="headless", cwd="/work", values={}, argv=["claude"],
                           env={REPORT_ENV: duty}, posture="operator",
                           session_id=CHILD_SID, child="recall",
                           lifetime="until-report").row
        if pid is not None:
            ident = proc.identity(pid)
            store.set_state(conn, request_id, "started", pid=pid,
                            pid_started=ident.started)
    return row


def wait(fake, request_id="c1", timeout_s=5.0):
    clock = Clock()
    return caller.wait_report(request_id, timeout_s=timeout_s, turns=fake, clock=clock,
                              sleep=clock.sleep)


@pytest.mark.parametrize("end, text", [("passed", "found it"), ("nothing-found", None),
                                       ("failed", None), ("child-gone", None)])
def test_a_kept_end_is_read_and_acked(end, text):
    child_row(pid=os.getpid())
    fake = FakeTurns({("inv-1", CHILD_SID): {"end": end, "reason": None, "text": text,
                                             "child": "recall", "settled_at": "t"}})
    got = wait(fake)
    assert (got.outcome, got.text, got.invocation, got.request_id) == (
        end, text, "inv-1", "c1")
    assert fake.acks == [("inv-1", CHILD_SID)]
    assert wait(fake).outcome == "pending"


def test_an_unchecked_kept_end_is_read_with_its_text_under_the_unchecked_line():
    child_row(pid=os.getpid())
    text = ("[turns: unchecked: recall's report was placed without its check settled: "
            "its check had not finished]\nfound it")
    fake = FakeTurns({("inv-1", CHILD_SID): {"end": "unchecked",
                                             "reason": "its check had not finished",
                                             "text": text, "child": "recall",
                                             "settled_at": "t"}})
    got = wait(fake)
    assert (got.outcome, got.text, got.reason) == (
        "unchecked", text, "its check had not finished")
    assert caller.UNCHECKED in caller.OUTCOMES
    assert fake.acks == [("inv-1", CHILD_SID)]


def test_a_child_still_running_at_the_timeout_is_pending():
    child_row(pid=os.getpid())
    got = wait(FakeTurns(), timeout_s=1.0)
    assert got.outcome == "pending" and got.invocation == "inv-1"


def test_a_launch_ended_with_no_kept_end_is_child_gone():
    child_row()
    with contextlib.closing(store.connect()) as conn:
        store.set_state(conn, "c1", "failed", reason="spawn-failed")
    assert wait(FakeTurns()).outcome == "child-gone"


@pytest.mark.parametrize("target", ["parent", None])
def test_a_launch_no_callers_child_is_refused(target):
    child_row(target=target or "")
    with pytest.raises(caller.NotACallerChild):
        wait(FakeTurns())


def test_an_unknown_launch_is_refused():
    with pytest.raises(caller.NotACallerChild):
        wait(FakeTurns(), request_id="nothing")
