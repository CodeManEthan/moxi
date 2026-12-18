"""The outcome rows of a child's invocations: every end of an invocation with a parent
target has one row, written by the side that knows it. The parent's endpoint writes the
ends its table takes (`child-gone`, `unchecked`, `capped`, `no-word`, the flight bound's
`undeliverable`, a held copy's `passed`), the child the ends it sent that were taken as
sent and its own `passed`, `late` and `parent-gone`; each row says `by` whom the end
came and, once a check finished, `check_ms`. `record` keeps one `passed` row per
invocation."""

from __future__ import annotations

import logging
import sys
import threading
import time

import pytest

from fake_harness import FakeHarness
from moxi_turns import report as rp
from moxi_turns.client import Session
from moxi_turns.invocations import ENDED

from test_report import Route, duty
from test_report_copy import write_copy
from test_report_kept import until

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="moxi.ipc's named pipe client comes later")


@pytest.fixture
def parent(make_endpoint):
    harness = FakeHarness(auto=False, auto_steer=False)
    ep, _ = make_endpoint(harness, session_id="p-copy")
    return ep


def rows_for(invocation):
    return [r for r in rp.outcomes() if r.get("invocation") == invocation]


#: How long `settled` waits for a first row: past the held folder's lock wait, which a
#: parent's row may sit behind.
ROW_WAIT_S = 15.0
#: How long `settled` waits after the first row, so a second row would show.
SETTLE_S = 0.1


def settled(invocation):
    """The rows of an ended invocation: once one has landed, and a short settle after
    it, so a second row written by mistake shows too."""
    until(lambda: rows_for(invocation), ROW_WAIT_S)
    time.sleep(SETTLE_S)
    return rows_for(invocation)


# -- record ----------------------------------------------------------------------------------


def test_record_writes_no_second_passed_row_for_an_invocation(caplog):
    base = {"parent": "p-1", "child": "sub", "invocation": "i1"}
    rp.record({**base, "outcome": "passed", "by": "endpoint", "reason": "the copy"})
    with caplog.at_level(logging.INFO, logger="moxi.turns.report"):
        rp.record({**base, "outcome": "passed", "by": "child", "reason": None})
    assert [(r["outcome"], r["by"]) for r in rows_for("i1")] == [("passed", "endpoint")]
    assert any("report.passed-twice" in m.getMessage() for m in caplog.records)
    rp.record({**base, "outcome": "late", "by": "child"})
    rp.record({**base, "invocation": "i2", "outcome": "passed", "by": "child"})
    assert [r["outcome"] for r in rows_for("i1")] == ["passed", "late"]
    assert [r["outcome"] for r in rows_for("i2")] == ["passed"]


def test_a_passed_row_whose_lock_is_not_free_in_time_is_written_as_it_is(monkeypatch,
                                                                         caplog):
    monkeypatch.setattr(rp, "PASSED_LOCK_WAIT_S", 0.05)
    base = {"parent": "p-1", "child": "sub", "invocation": "i3", "outcome": "passed"}
    rp.record({**base, "by": "endpoint"})
    with rp._passed_gate, caplog.at_level(logging.WARNING, logger="moxi.turns.report"):
        rp.record({**base, "by": "child"})
    assert [r["by"] for r in rows_for("i3")] == ["endpoint", "child"]
    assert any("report.passed-unlocked" in m.getMessage() for m in caplog.records)


# -- the parent's rows -------------------------------------------------------------------------


def test_a_gone_child_with_no_copy_has_one_row_the_parents(parent):
    parent.register_child("g1", "sub")
    parent.invocations.launched("g1", "launch-1")
    parent.invocations.ended("g1", "child-gone", "the child's endpoint went away",
                             by="endpoint")
    (row,) = settled("g1")
    assert (row["outcome"], row["by"], row["parent"], row["child"]) == (
        "child-gone", "endpoint", "p-copy", "sub")
    assert row["reason"] == "the child's endpoint went away"


def test_the_life_bound_s_capped_has_one_row_the_parents(parent):
    parent.register_child("c1", "sub", life_s=0.05)
    parent.invocations.launched("c1", "launch-1", session_id="c-sess")
    until(lambda: parent.invocations.state("c1")["state"] == ENDED)
    (row,) = settled("c1")
    assert (row["outcome"], row["by"], row["session"]) == ("capped", "endpoint", "c-sess")


def test_the_launch_bound_s_no_word_has_one_row_the_parents(parent):
    parent.register_child("n1", "sub", launch_s=0.05)
    until(lambda: parent.invocations.state("n1")["state"] == ENDED)
    (row,) = settled("n1")
    assert (row["outcome"], row["by"]) == ("no-word", "endpoint")


def test_the_flight_bound_s_undeliverable_has_one_row_the_parents(parent):
    parent.invocations.flight_s = 0.05
    parent.register_child("f1", "sub")
    parent.invocations.accepted("f1")
    until(lambda: parent.invocations.state("f1")["state"] == ENDED)
    (row,) = settled("f1")
    assert (row["outcome"], row["by"]) == ("undeliverable", "endpoint")


def test_a_parent_row_that_lands_late_is_still_waited_for(parent, monkeypatch):
    record = parent._record_end

    def slow(inv, copy):
        time.sleep(SETTLE_S * 5)
        record(inv, copy)

    monkeypatch.setattr(parent, "_record_end", slow)
    parent.register_child("c2", "sub", life_s=0.05)
    parent.invocations.launched("c2", "launch-1")
    until(lambda: parent.invocations.state("c2")["state"] == ENDED)
    (row,) = settled("c2")
    assert (row["outcome"], row["by"]) == ("capped", "endpoint")


def test_a_placed_copy_s_row_is_the_parents_with_its_check_ms(parent):
    parent.register_child("u1", "sub")
    write_copy("u1", verdict="refused", reason="no [path] resolves")
    parent.invocations.ended("u1", "child-gone", "gone", by="endpoint")
    (row,) = settled("u1")
    assert (row["outcome"], row["by"], row["check_ms"]) == ("unchecked", "endpoint", 5)


# -- the child's rows -------------------------------------------------------------------------


def child_reporter(tmp_path, ep, d, *, route=None):
    """A reporter whose parent is `ep`'s real endpoint."""
    return rp.Reporter(d, cwd=str(tmp_path), session=lambda: "c-1",
                       parent=lambda: Session(ep.address, ep.session(),
                                              endpoint_dir=ep.dir),
                       route_obj=route or Route(), known=rp.kinds(entries=[]))


def test_a_child_s_failed_taken_as_sent_has_the_child_s_row_only(parent, tmp_path):
    parent.register_child("x1", "sub")
    r = child_reporter(tmp_path, parent, duty(parent="p-copy", invocation="x1",
                                              fields=("Found",), tries=1))
    r.hold("no field here")
    assert r.at_stop() == "missing field: Found"
    assert r.at_stop() is None
    assert parent.invocations.get("x1").end == "failed"
    (row,) = settled("x1")
    assert (row["outcome"], row["by"], row["tries"]) == ("failed", "child", 2)
    assert row["check_ms"] is not None


def test_a_child_s_unchecked_has_the_parent_s_row_only(parent, tmp_path):
    parent.register_child("x2", "sub")
    r = child_reporter(tmp_path, parent, duty(parent="p-copy", invocation="x2",
                                              fields=("Found",)))
    r.hold("no field here")
    until(lambda: r.judge()[1].verdict == "refused")
    r.gone("the session ended")
    assert parent.invocations.get("x2").end == "unchecked"
    (row,) = settled("x2")
    assert (row["outcome"], row["by"]) == ("unchecked", "child")
    assert row["check_ms"] is not None


def test_a_child_s_end_not_taken_writes_no_row_of_its_own(parent, tmp_path):
    parent.register_child("x3", "sub")
    parent.invocations.ended("x3", "superseded", "a newer firing", by="endpoint")
    r = child_reporter(tmp_path, parent, duty(parent="p-copy", invocation="x3",
                                              fields=("Found",), tries=1))
    r.hold("no field here")
    r.at_stop()
    r.at_stop()
    assert [row["outcome"] for row in settled("x3")] == ["superseded"]


def test_a_post_accepted_after_the_flight_bound_placed_the_copy_leaves_one_passed_row(
        parent, tmp_path):
    """The child's post reaches the route after the flight bound placed the held copy
    and its row was written: the text goes nowhere, and the parent's `passed` row is the
    only one."""
    parent.invocations.flight_s = 0.1
    parent.register_child("v1", "sub")

    class LateRoute(Route):
        def deliver(self, claim, invocation, text):
            # The parent writes its row just after it takes the end, outside its locks.
            until(lambda: rows_for(invocation))
            return super().deliver(claim, invocation, text)

    route = LateRoute()
    r = child_reporter(tmp_path, parent, duty(parent="p-copy", invocation="v1"),
                       route=route)
    r.hold("Found: it")
    until(lambda: r.judge()[1].verdict == "passed")
    done = threading.Event()
    threading.Thread(target=lambda: (r.at_stop(), done.set()), daemon=True).start()
    assert done.wait(5)
    assert route.posts and parent.invocations.get("v1").end == "passed"
    (row,) = settled("v1")
    assert (row["outcome"], row["by"]) == ("passed", "endpoint")
    assert row["reason"].startswith("placed from the held copy")
