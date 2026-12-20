"""Rounds' reader-facing times follow the core zone and clock settings.

Stored records and structured data keep their UTC ISO values; these checks cover the
shared display paths used by show, list, queue, connector prose and refusals.
"""

from __future__ import annotations

import inspect
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi_rounds import (brake, cli, connector, finish_actions, finish_lock, index,
                         listing, numbers, pagehandlers, queue_view, removal, showing,
                         sizing, sweeping, verdicts, waits)
from moxi_rounds import state as states

AT = "2026-11-08T19:12:30Z"
KOLKATA = {"12-hour": ("2026-11-09 12:42 AM", "2026-11-09 12:42:30 AM"),
           "24-hour": ("2026-11-09 00:42", "2026-11-09 00:42:30")}


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_reader_times_follow_the_time_settings(clock):
    time_settings("Asia/Kolkata", clock)
    minute, second = KOLKATA[clock]
    held = finish_lock.holder("builder", "proj-a/a-round", "B10", at=AT,
                              pid=4321, host="box-1")
    receipt = {"repeat": True, "state": "sent", "to": "lead",
               "message": {"at": AT}}

    lines = [
        showing._history_lines([
            {"n": 1, "at": AT, "actor": "planner", "type": "round.opened"},
        ])[1],
        listing.waiting_as_text(listing.Waiting(
            computed=AT, project=None, found=tuple((kind.key, ())
                                                   for kind in listing.WAITING),
        )).splitlines()[0],
        numbers._clock_lines({
            "longest_gap": {"since": AT, "until": AT, "due": []},
        })[0],
        queue_view._running({"running": [17], "at": AT}),
        waits.origin_line({"report": "report.md", "by": "critic", "at": AT},
                          format_times=True),
        held.shown,
        connector._source_time(AT),
        connector.Questions._recorded_line(
            connector.Questions.__new__(connector.Questions),
            "proj-a/a-round", "Q1", "answer", receipt),
    ]

    assert lines == [
        f"  1  {second}  planner  round.opened",
        f"waiting on the operator, computed {minute}",
        f"longest stretch with nothing logged: 0s, since {minute}, "
        "while no step was due",
        f"still running: run 17, since {minute}",
        f"from: report.md   by: critic   at: {minute}",
        f"builder pid=4321 host=box-1 {minute} proj-a/a-round B10",
        minute,
        f"proj-a/a-round Q1: already sent to lead by an earlier identical call at "
        f"{minute}; nothing sent again and nothing recorded",
    ]
    assert_no_raw_times("\n".join(lines), clock)
    assert AT in held.line


def test_show_sites_follow_kolkata_exactly():
    time_settings("Asia/Kolkata", "12-hour")
    shown = "2026-11-09 12:42 AM"
    question = {"id": "Q1", "text": "Which?", "from": "brief.md", "blocks": ["B1"],
                "state": "open", "by": "scout", "at": AT}
    ruling = {"id": "C1", "text": "Keep it", "record": "comms:1", "reason": None,
              "kind": "ruling", "rules": None, "stages": None, "chose": None,
              "by": "lead", "at": AT, "said": None, "answers": None,
              "supersedes": None, "revokes": None, "replaced_by": None,
              "revoked_by": None, "tags": []}
    verdict = {"version": 2, "verdict": "publishable", "pass": "full", "by": "critic",
               "model": "model", "flags": [], "report": "verify.md", "sha256": "abc",
               "at": AT, "recorded_by": "lead", "findings": [], "applied": [],
               "not_applied": []}
    worker = {"started_in": {"session": "s1", "known": True, "agent": None,
                              "harness": "codex", "at": AT},
              "workers": [{"role": "builder", "session": "s2", "known": True,
                           "agent": "a1", "harness": "codex", "at": AT,
                           "ended": {"why": "superseded", "at": AT}}]}
    version = {"version": 2, "digest": "abc", "restamped": None, "by": "planner",
               "at": AT, "records_only": False, "record": None, "outstanding": []}
    thread = {"thread": "holds", "decision": "close", "version": 2,
              "record": "comms:2", "by": "lead", "at": AT}

    assert showing._question_lines([question]) == [
        "questions: 1 open",
        "  Q1: Which?",
        f"    from: brief.md   blocks: B1   state: open   by: scout   at: {shown}",
    ]
    assert showing._ruling_lines([ruling]) == [
        "rulings: 1", "  C1: Keep it",
        f"    record: comms:1   kind: ruling   by: lead   at: {shown}",
    ]
    assert showing.verdict_lines([verdict]) == [
        "verdicts: 1", "  publishable for v2: full pass by critic, model model",
        f"    report: verify.md   sha256: abc   recorded: {shown} by lead",
    ]
    assert showing.worker_lines(worker) == [
        f"started in: codex s1, main loop, at {shown}",
        f"worker builder: codex s2, agent a1, claimed at {shown}; ended: superseded at {shown}",
    ]
    claim = {"step": "verify-design", "role": "checker", "session": "s3", "known": True,
             "agent": None, "harness": "claude", "at": AT, "launch": "req-1"}
    assert showing.step_claim_line(claim, format_times=True) == (
        f"verify-design (checker): claude s3, main loop, claimed at {shown}, launch req-1")
    assert showing.version_lines([version], threads=[thread], format_times=True) == [
        f"design: v2, frozen {shown} by planner, sha256 abc",
        f"thread holds: close at v2, {shown} by lead   record: comms:2",
    ]
    assert showing.ended_line({"how": states.CLOSED, "at": AT}, format_times=True) == f"closed at {shown}"


def test_list_and_other_reader_sites_follow_kolkata_exactly(monkeypatch):
    time_settings("Asia/Kolkata", "12-hour")
    shown = "2026-11-09 12:42 AM"
    rounds = listing.Rounds(
        computed=AT, project="proj-a", ended=True,
        rounds=(listing.Round("proj-a/a-round", "proj-a", "/round", status=states.CLOSED,
                              flow="full", ended={"at": AT}),),
    )
    question = SimpleNamespace(holder="proj-a/a-round", id="Q1", text="Which?",
                               origin="brief.md", blocks="all", state="open", by="scout",
                               builder=None, at=AT, options=(), prepared=None,
                               moved_from=None, held=None, until=None, answered=None,
                               replied=None, since=None)
    decision = SimpleNamespace(holder="proj-a/a-round", id="B1.M1", text="Keep it",
                               origin="verify.md", weight="minor", forecloses=False,
                               by="critic", at=AT, not_put=None)

    assert listing.rounds_as_text(rounds) == (
        f"proj-a/a-round   closed at {shown}   flow full   \n")
    assert listing._question_lines([question], AT)[1] == (
        f"    from: brief.md   blocks: all   state: open   by: scout   at: {shown}   "
        "age: under a minute   options: none   prepared: none")
    assert listing._decision_lines([decision], AT)[1] == (
        f"    from: verify.md   minor   by: critic   at: {shown}   age: under a minute")

    build = SimpleNamespace(stage="B1")
    monkeypatch.setattr(finish_actions, "records", lambda *_args, **_kw: {
        "deploy": {"state": finish_actions.STARTED, "at": AT},
    })
    monkeypatch.setattr(finish_actions, "skipped", lambda *_args, **_kw: {})
    [blocked] = finish_actions.blocked(
        object(), build, "tip", [{"id": "deploy", "do": "command"}],
        name="proj-a/a-round", worktree_gone=False,
    )
    assert blocked.reason.startswith(f"the finish action deploy of B1 started at {shown} ")

    summary = index.Summary("proj-a", "a-round", Path("/round"), changed_since=AT)
    assert summary.notice == f"log changed outside this machine since {shown}"

    marker = SimpleNamespace(at=AT)
    found = SimpleNamespace(place=Path("/work"), kind=removal.SCRATCH)
    monkeypatch.setattr(sweeping, "_now", lambda: 1_794_185_550.0)
    monkeypatch.setattr(sweeping.places, "read_marker", lambda _path: marker)
    kept = sweeping._busy(found, {"sweep.grace_hours": 99})
    assert kept is not None
    assert kept.why == f"its marker was written at {shown}, within the grace of 99 hours"

    prior = SimpleNamespace(sha256="abc", at=AT, actor="critic", report="verify.md")
    [again] = verdicts._again(SimpleNamespace(verdicts=[prior]),
                              SimpleNamespace(sha256="abc"), "shown")
    assert again.reason == (f"a report with these bytes was recorded already, at {shown} by "
                            "critic as verify.md: its verdict is in the record and is not recorded twice")
    assert pagehandlers._empty(AT)["today"] == "2026-11-09"


def test_cli_already_lines_follow_kolkata_exactly(monkeypatch):
    time_settings("Asia/Kolkata", "12-hour")
    shown = "2026-11-09 12:42 AM"
    args = SimpleNamespace(target="proj-a/a-round", id="B1.W1", record="comms:1",
                           actor="planner", prog="moxi rounds", verb="mark")
    out = StringIO()

    done_wait = SimpleNamespace(key="B1.W1", state="done", record="comms:1",
                                done_at=AT, done_by="planner")
    monkeypatch.setattr(waits, "done", lambda *_args, **_kw: SimpleNamespace(
        name="proj-a/a-round", wait=done_wait, found=True, failed=()))
    assert cli._mark_done(args, out) == 0
    assert out.getvalue() == (f"proj-a/a-round B1.W1: done   record: comms:1   "
                              f"(done already, {shown} by planner: nothing was written)\n")

    out = StringIO()
    misfiled = SimpleNamespace(key="B1.W1", state="open", misfiled="comms:2",
                              misfiled_at=AT, misfiled_by="planner")
    monkeypatch.setattr(waits, "misfile", lambda *_args, **_kw: SimpleNamespace(
        name="proj-a/a-round", wait=misfiled, found=True, failed=()))
    assert cli._mark_misfiled(args, out) == 0
    assert f"(misfiled already, {shown} by planner: nothing was written)" in out.getvalue()

    out = StringIO()
    args.id = "thread:holds"
    args.close = True
    decided = SimpleNamespace(thread="holds", decision="close", record="comms:3",
                              at=AT, actor="planner")
    monkeypatch.setattr(brake, "decide", lambda *_args, **_kw: SimpleNamespace(
        name="proj-a/a-round", decision=decided, found=True, standing="lead-decision@v2",
        failed=()))
    assert cli._mark_thread(args, out) == 0
    assert f"(recorded already, {shown} by planner: nothing was written)" in out.getvalue()

    out = StringIO()
    args.id = "B1"
    args.brief = "brief.md"
    args.record = None
    sized = SimpleNamespace(stage="B1", piece="one slice", brief="brief.md", sha256="abcdef",
                            at=AT, actor="planner")
    monkeypatch.setattr(sizing, "size", lambda *_args, **_kw: SimpleNamespace(
        name="proj-a/a-round", sized=sized, limit=None, minutes=5, found=True, failed=()))
    assert cli._mark_brief(args, out) == 0
    assert f"sized already, {shown} by planner: nothing was written" in out.getvalue()


def test_raw_record_helpers_share_one_opt_in_switch():
    helpers = (waits.origin_line, showing.wait_facts, showing.decision_facts,
               showing.thread_line, showing.version_lines, showing.ended_line,
               showing.step_claim_line)
    for helper in helpers:
        switch = inspect.signature(helper).parameters["format_times"]
        assert switch.default is False

    wait = {"report": "report.md", "by": "critic", "at": AT, "misfiled": None,
            "state": "open", "once_done": "mark it"}
    decision = {"from": "verify.md", "by": "critic", "at": AT, "ruling": None,
                "state": "open", "open_as": "rule it"}
    thread = {"thread": "holds", "decision": "close", "version": 2,
              "record": "comms:2", "by": "lead", "at": AT}
    version = {"version": 2, "digest": "abc", "restamped": None, "by": "planner",
               "at": AT, "records_only": False, "record": None, "outstanding": []}
    lines = [waits.origin_line(wait), *showing.wait_facts(wait),
             *showing.decision_facts(decision), showing.thread_line(thread),
             *showing.version_lines([version], threads=[thread]),
             showing.ended_line({"how": states.CLOSED, "at": AT}),
             showing.step_claim_line({"step": "retro", "role": "lead", "session": None,
                                      "at": AT})]
    assert all(AT in line for line in lines if "mark it" not in line and "rule it" not in line)


def test_a_missing_repeat_time_has_words_instead_of_none():
    receipt = {"repeat": True, "state": "sent", "to": "lead", "message": {}}
    line = connector.Questions._recorded_line(
        connector.Questions.__new__(connector.Questions),
        "proj-a/a-round", "Q1", "answer", receipt,
    )
    assert connector._source_time(None) == "time not known"
    assert line == ("proj-a/a-round Q1: already sent to lead by an earlier identical call "
                    "at time not known; nothing sent again and nothing recorded")
