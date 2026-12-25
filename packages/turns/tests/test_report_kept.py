"""A handed-in report is kept: its check runs at hand-in on the reporter's check thread
and a Stop takes the verdict (`CHECKING` while it runs, `unchecked` once the Stop can
refuse no longer); its held copy in turns' state folder, written in hold order and removed
by the parent; and the settling of a report its Stop never decided, at the turn's end and
when the child's endpoint ends."""

from __future__ import annotations

import logging
import os
import re
import sys
import threading
import time

import pytest

from conftest import write_config
from moxi_turns import held_copy
from moxi_turns import report as rp
from moxi_turns.invocations import ENDED, IN_FLIGHT
from moxi_turns.results import StopFacts
from moxi_turns.run_limit import RUN_LIMIT_ENV, run_limit_stamp

from test_report import Parent, Route, duty

_POSIX = pytest.mark.skipif(sys.platform == "win32",
                            reason="moxi.ipc's named pipe client comes later")

#: A short Stop: the stop handler's wait, so a Stop waits about 0.1 s for a verdict.
SHORT = "[stop_handler]\nwait_ms = 600\n"


class Slow:
    """A reference kind whose `resolve` blocks until released: `[ref NAME]` is real
    unless NAME starts with `bad`. `blocking` names the references that block; every
    reference blocks when it is None."""

    pattern = r"\[ref (\w+)\]"

    def __init__(self, blocking=None):
        self.blocking = blocking
        self.called = threading.Event()
        self.release = threading.Event()
        self.calls: list[str] = []

    def resolve(self, reference, cwd):
        self.calls.append(reference)
        self.called.set()
        if self.blocking is None or reference in self.blocking:
            self.release.wait(30)
        return not reference.startswith("bad")

    def kinds(self, entries=None):
        return {rp.PATH.name: rp.PATH, "slow": rp.Kind("slow", re.compile(self.pattern),
                                                        self.resolve)}


@pytest.fixture
def slow(monkeypatch):
    kind = Slow()
    monkeypatch.setattr(rp, "kinds", kind.kinds)
    yield kind
    kind.release.set()          # a check still blocked ends with the test


def until(test, timeout_s=5.0):
    deadline = time.monotonic() + timeout_s
    while not test():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def in_thread(act):
    """Run `act` on a thread; the result box and the thread."""
    box: list = []
    thread = threading.Thread(target=lambda: box.append(act()), daemon=True)
    thread.start()
    return box, thread


# -- through two real endpoints ---------------------------------------------------------


@pytest.fixture
def kept_pair(make_endpoint, turns_env, monkeypatch, slow):
    """A parent endpoint holding invocation i1, and a function making its child's
    endpoint, stamped to report for it with a `slow` reference, through a stand-in
    route. The child's first turn is open."""
    write_config(turns_env, SHORT)
    route = Route()
    monkeypatch.setattr(rp, "route", lambda name="session", entries=None: route)
    parent, _ = make_endpoint(session_id="p-kept")
    parent.invocations.register("i1", "sub", launch_s=30)

    def child(*, limit_s=0, **kw):
        stamp = duty(parent="p-kept", references=("slow",), **kw).stamp()
        env = {**os.environ, rp.REPORT_ENV: stamp}
        if limit_s:
            env[RUN_LIMIT_ENV] = run_limit_stamp(limit_s, 0)
        ep, harness = make_endpoint(session_id="c-kept", env=env)
        assert harness.start_turn() == "t1"
        return ep, harness

    return parent, child, route


@_POSIX
def test_the_check_runs_at_hand_in_and_a_stop_meanwhile_refuses_checking_uncounted(
        kept_pair, slow):
    parent, make_child, route = kept_pair
    child, _ = make_child(limit_s=180, tries=1)
    from moxi_turns.client import Session

    session = Session(child.address, child.session(), endpoint_dir=child.dir)
    started = time.monotonic()
    answer = session.report("Found: it [ref one]")
    session.close()
    assert answer["held"] is True
    assert time.monotonic() - started < 1.0
    assert slow.called.wait(2.0), "the check did not start at hand-in"
    for _ in range(3):                  # not counted: tries is 1
        started = time.monotonic()
        assert child.on_stop(StopFacts(turn_id="t1")) == rp.CHECKING
        assert time.monotonic() - started < child.stop_bound_s + 0.5
    assert child.reporter.owes
    slow.release.set()
    until(lambda: child.reporter.judge()[1].verdict == "passed")
    assert child.on_stop(StopFacts(turn_id="t1")) is None
    assert parent.invocations.state("i1") == {"state": IN_FLIGHT, "end": None}
    assert route.posts == [("cred-g1", "i1", "Found: it [ref one]")]


@_POSIX
def test_a_turn_that_ends_while_the_check_runs_settles_the_report_once_it_passes(
        kept_pair, slow):
    parent, make_child, route = kept_pair
    child, harness = make_child()
    child.reporter.hold("Found: it [ref one]")
    assert slow.called.wait(2.0)
    harness.end_turn()                  # the harness let the Stop pass unanswered
    time.sleep(0.2)
    assert child.reporter.owes and route.posts == []
    slow.release.set()
    until(lambda: route.posts)
    assert route.posts == [("cred-g1", "i1", "Found: it [ref one]")]
    assert parent.invocations.state("i1") == {"state": IN_FLIGHT, "end": None}
    assert not child.reporter.owes


@_POSIX
def test_a_turn_ending_with_a_refused_report_tells_it_unchecked(kept_pair, slow):
    parent, make_child, route = kept_pair
    child, harness = make_child()
    slow.release.set()
    child.reporter.hold("Found: it [ref bad]")
    harness.end_turn()
    until(lambda: parent.invocations.state("i1")["state"] == ENDED)
    inv = parent.invocations.get("i1")
    assert inv.end == "unchecked"
    assert "its check refused it: slow reference not found: bad" in inv.reason
    assert "its turn ended before its Stop answered" in inv.reason
    assert route.posts == []


@_POSIX
def test_a_stuck_check_past_a_checked_limit_ends_the_invocation_unchecked(kept_pair,
                                                                           slow):
    parent, make_child, _ = kept_pair
    child, _ = make_child(limit_s=180)
    child.reporter.hold("Found: it [ref one]")
    assert slow.called.wait(2.0)
    child.ledger.open.started_at = time.time() - 200
    started = time.monotonic()
    box, thread = in_thread(lambda: child.on_stop(StopFacts(turn_id="t1")))
    thread.join(child.stop_bound_s + 1.0)
    took_s = time.monotonic() - started
    slow.release.set()                  # at main the Stop is blocked in the check
    assert took_s < child.stop_bound_s + 1.0, "the Stop waited on the check"
    assert box == [None]
    inv = parent.invocations.get("i1")
    assert (inv.state, inv.end) == (ENDED, "unchecked")
    assert inv.reason == "its check had not finished by the time limit"
    (placed,) = parent.harness.handed(1)
    assert placed.text == (
        "Report from sub:\n[turns: unchecked: sub's report was placed without its check "
        "settled: its check had not finished by the time limit]\nFound: it [ref one]")


@_POSIX
def test_an_as_is_report_whose_post_is_refused_is_placed_with_its_cut_line(kept_pair,
                                                                            slow):
    parent, make_child, route = kept_pair
    route.refuse = "the grant was revoked"
    child, _ = make_child(limit_s=180, at_limit="as-is")
    child.reporter.hold("Found: it [ref one]")
    assert slow.called.wait(2.0)
    child.ledger.open.started_at = time.time() - 200
    box, thread = in_thread(lambda: child.on_stop(StopFacts(turn_id="t1")))
    thread.join(child.stop_bound_s + 1.0)
    slow.release.set()
    assert box == [None]
    cut = ("[turns: cut at the time limit and accepted as it is; its check had not "
           "finished]")
    assert route.posts == [("cred-g1", "i1", f"{cut}\nFound: it [ref one]")]
    inv = parent.invocations.get("i1")
    assert (inv.state, inv.end) == (ENDED, "passed")
    assert inv.reason == "placed from the held copy: the grant was revoked"
    (placed,) = parent.harness.handed(1)
    assert placed.text == f"Report from sub:\n{cut}\nFound: it [ref one]"


@_POSIX
def test_with_no_seconds_limit_spent_checking_tries_end_unchecked_not_failed(kept_pair,
                                                                              slow):
    parent, make_child, _ = kept_pair
    child, _ = make_child(tries=1)
    child.reporter.hold("Found: it [ref one]")
    assert slow.called.wait(2.0)
    answers = []
    for _ in range(2):
        box, thread = in_thread(lambda: child.on_stop(StopFacts(turn_id="t1")))
        thread.join(child.stop_bound_s + 1.0)
        answers.append(box[0] if box else "blocked")
    slow.release.set()
    assert "blocked" not in answers, answers
    assert answers == [rp.CHECKING, None]
    inv = parent.invocations.get("i1")
    assert (inv.state, inv.end) == (ENDED, "unchecked")
    assert inv.reason == "its check had not finished"


# -- the reporter: check thread, held copy, gone ----------------------------------------


def reporter(tmp_path, kind, d=None, *, limit_s=0, wake=None):
    parent, route = Parent(), Route()
    r = rp.Reporter(d or duty(references=("slow",)), cwd=str(tmp_path),
                    session=lambda: "c-1", parent=lambda: parent, route_obj=route,
                    known=kind.kinds(), limit_s=limit_s, wake=wake)
    return r, parent, route


def test_a_newer_candidate_drops_the_stale_verdict_and_the_copy_holds_the_newer(
        tmp_path, monkeypatch):
    kind = Slow(blocking={"badfirst"})
    writes = []
    real_write = held_copy.write

    def write(record, env=None, **kw):
        writes.append((record["count"], record["text"], record.get("verdict")))
        return real_write(record, env, **kw)

    monkeypatch.setattr(held_copy, "write", write)
    woken = threading.Event()
    r, parent, route = reporter(tmp_path, kind, wake=woken.set)
    try:
        r.hold("Found: A [ref badfirst]")
        assert kind.called.wait(2.0)
        woken.clear()
        r.hold("Found: B [ref second]")
        assert woken.is_set(), "a newer hold wakes the endpoint"
        assert r.judge() == ("Found: B [ref second]", rp.Verdict("checking"))
    finally:
        kind.release.set()
    until(lambda: r.judge()[1].verdict != "checking")
    assert r.judge() == ("Found: B [ref second]", rp.Verdict("passed"))
    assert kind.calls == ["badfirst", "second"]
    assert writes == [(1, "Found: A [ref badfirst]", None),
                      (2, "Found: B [ref second]", None),
                      (2, "Found: B [ref second]", "passed")]
    copy = held_copy.read("i1")
    assert copy["text"] == "Found: B [ref second]" and copy["count"] == 2
    assert copy["verdict"] == "passed" and isinstance(copy["check_ms"], int)
    assert (copy["invocation"], copy["child"], copy["parent"], copy["session"]) == \
        ("i1", "sub", "p-1", "c-1")
    assert r.at_stop() is None
    assert route.posts == [("cred-g1", "i1", "Found: B [ref second]")]


def test_a_copy_write_that_fails_is_logged_and_the_hold_still_answers_held(
        tmp_path, monkeypatch, caplog):
    def refuse(record, env=None, **kw):
        raise OSError("no space left on the device")

    monkeypatch.setattr(held_copy, "write", refuse)
    kind = Slow(blocking=set())
    r, _, _ = reporter(tmp_path, kind)
    with caplog.at_level(logging.ERROR, logger="moxi.turns.report"):
        assert r.hold("Found: it [ref one]") == rp.HELD
    assert any("report.copy-failed" in m.getMessage() for m in caplog.records)
    assert r.at_stop() is None


def test_a_report_sent_again_after_the_parent_removed_its_copy_writes_none(tmp_path):
    kind = Slow(blocking={"two"})
    r, _, _ = reporter(tmp_path, kind)
    r.hold("Found: A [ref one]")
    until(lambda: r.judge()[1].verdict == "passed")
    assert held_copy.read("i1")["verdict"] == "passed"
    assert held_copy.remove("i1")             # the parent ended the invocation
    r.hold("Found: B [ref two]")
    assert not held_copy.path("i1").exists(), "the re-sent hold wrote the copy again"
    kind.release.set()
    until(lambda: r.judge()[1].verdict != "checking")
    assert not held_copy.path("i1").exists(), "the verdict wrote the copy again"


def test_a_write_over_the_copy_and_its_removal_take_one_lock(tmp_path):
    copy = copy_of("i7")
    assert held_copy.write(copy, create=False) is None
    assert not held_copy.update("i7", {"cut_line": "[cut]"})
    assert not held_copy.path("i7").exists()
    held_copy.write(copy)
    done = threading.Event()
    with held_copy._locked(None):
        thread = threading.Thread(target=lambda: (held_copy.remove("i7"), done.set()),
                                  daemon=True)
        thread.start()
        assert not done.wait(0.2), "the removal did not wait for the lock"
        assert held_copy.read("i7") is not None
    assert done.wait(2.0)
    assert held_copy.write(copy, create=False) is None
    assert not held_copy.path("i7").exists()


def test_a_caller_target_keeps_no_held_copy(tmp_path):
    kind = Slow(blocking=set())
    d = rp.Duty(child="recall", parent=None, invocation="i9", target="caller",
                references=("slow",))
    kept = []
    r = rp.Reporter(d, cwd=str(tmp_path), session=lambda: "c-9", known=kind.kinds(),
                    keep=lambda end, reason, text: kept.append((end, text)))
    r.hold("Found: it [ref one]")
    assert r.at_stop() is None
    assert held_copy.read("i9") is None
    assert kept == [("passed", "Found: it [ref one]")]


def test_gone_accepts_a_candidate_whose_check_passed(tmp_path):
    kind = Slow(blocking=set())
    r, parent, route = reporter(tmp_path, kind)
    r.hold("Found: it [ref one]")
    until(lambda: r.judge()[1].verdict == "passed")
    r.gone("the session ended")
    assert parent.calls == [("accepted", "i1")]
    assert route.posts == [("cred-g1", "i1", "Found: it [ref one]")]


def test_gone_tells_a_candidate_still_checking_or_refused_unchecked(tmp_path):
    kind = Slow(blocking={"one"})
    r, parent, route = reporter(tmp_path, kind)
    r.hold("Found: it [ref one]")
    assert kind.called.wait(2.0)
    r.gone("the session ended")
    kind.release.set()
    (call,) = parent.calls
    assert call[:3] == ("ended", "i1", "unchecked")
    assert "its check had not finished" in call[3] and "its session ended" in call[3]
    assert route.posts == []

    r, parent, _ = reporter(tmp_path, Slow(blocking=set()))
    r.hold("Found: it [ref badone]")
    until(lambda: r.judge()[1].verdict == "refused")
    r.gone("the session ended")
    (call,) = parent.calls
    assert call[:3] == ("ended", "i1", "unchecked")
    assert "its check refused it: slow reference not found: badone" in call[3]


def test_gone_with_no_candidate_still_tells_child_gone(tmp_path):
    r, parent, _ = reporter(tmp_path, Slow())
    r.gone("the session ended")
    assert parent.calls == [("ended", "i1", "child-gone", "the session ended", "child")]


def test_wait_settled_waits_for_the_settling_another_thread_runs(tmp_path):
    kind = Slow(blocking=set())
    d = rp.Duty(child="recall", parent=None, invocation="i8", target="caller",
                references=("slow",))
    kept, release = [], threading.Event()

    def keep(end, reason, text):
        assert release.wait(5.0)
        kept.append((end, text))

    r = rp.Reporter(d, cwd=str(tmp_path), session=lambda: "c-8", known=kind.kinds(),
                    keep=keep)
    r.hold("Found: it [ref one]")
    until(lambda: r.judge()[1].verdict == "passed")
    _, first = in_thread(lambda: r.gone("the session ended"))
    until(lambda: not r.owes)
    r.gone("the session ended")                      # another thread settles: at once
    assert r.wait_settled(0.2) is False and kept == []
    release.set()
    assert r.wait_settled(5.0) is True
    assert kept == [("passed", "Found: it [ref one]")]
    first.join(5.0)


def test_wait_settled_after_gone_with_no_candidate_is_true(tmp_path):
    r, parent, _ = reporter(tmp_path, Slow())
    r.gone("the session ended")
    assert r.wait_settled(1.0) is True
    assert parent.calls == [("ended", "i1", "child-gone", "the session ended", "child")]


# -- the copy's cleanup -------------------------------------------------------------------


def copy_of(invocation, *, parent="p-clean"):
    return {"invocation": invocation, "child": "sub", "parent": parent, "session": "c-1",
            "count": 1, "text": "Found: it", "held_at": time.time(), "verdict": None,
            "reason": None, "check_ms": None}


def test_an_opening_endpoint_removes_copies_older_than_a_day(make_endpoint):
    held_copy.write(copy_of("old"))
    held_copy.write(copy_of("new"))
    old = held_copy.path("old")
    past = time.time() - held_copy.HELD_KEEP_S - 60
    os.utime(old, (past, past))
    make_endpoint(session_id="s-open")
    assert held_copy.read("old") is None
    assert held_copy.read("new") is not None


def test_the_parent_removes_a_copy_at_its_invocations_end_and_at_its_stop(make_endpoint):
    from conftest import end_endpoint

    parent, _ = make_endpoint(session_id="p-clean")
    for invocation in ("i1", "i2"):
        parent.invocations.register(invocation, f"sub-{invocation}", launch_s=30)
        held_copy.write(copy_of(invocation))
    held_copy.write(copy_of("other", parent="p-else"))
    parent.invocations.ended("i2", "failed", "it failed", by="child")
    assert held_copy.read("i2") is None
    assert held_copy.read("i1") is not None
    end_endpoint(parent)
    assert held_copy.read("i1") is None
    assert held_copy.read("other") is not None
