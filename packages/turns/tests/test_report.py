"""A child session's report: the duty stamp, the check, the steps at the child's Stop, the
endpoint's `report` call, the start line, the log and `moxi turns report`/`reports`."""

from __future__ import annotations

import json
import sys
import time

import pytest

from moxi_turns import cli as turns_cli
from moxi_turns import report as rp
from moxi_turns.client import Session
from moxi_turns.endpoint import Endpoint
from moxi_turns.invocations import ENDED, IN_FLIGHT
from moxi_turns.listeners import Listener, Registry
from moxi_turns.results import StopFacts

from fake_harness import FakeHarness

_POSIX = pytest.mark.skipif(sys.platform == "win32",
                            reason="moxi.ipc's named pipe client comes later")


def duty(**kw) -> rp.Duty:
    base = {"child": "sub", "parent": "p-1", "invocation": "i1", "grant": "g1"}
    return rp.Duty(**{**base, **kw})


class Route:
    """A report route standing in for comms'."""

    def __init__(self, refuse=None):
        self.refuse = refuse
        self.claims = []
        self.posts = []
        self.findings = []

    def claim(self, grant):
        self.claims.append(grant)
        return f"cred-{grant}"

    def deliver(self, claim, invocation, text):
        self.posts.append((claim, invocation, text))
        return self.refuse

    def finding(self, claim, invocation, text):
        self.findings.append((claim, invocation, text))
        return self.refuse


class Parent:
    """The parent's endpoint as a client sees it."""

    def __init__(self, accepted=None):
        self.accepted_answer = accepted or {"state": IN_FLIGHT, "end": None}
        self.calls = []

    def report_accepted(self, invocation):
        self.calls.append(("accepted", invocation))
        return self.accepted_answer

    def report_ended(self, invocation, end, reason=None, *, by=None):
        self.calls.append(("ended", invocation, end, reason, by))
        return {"taken": True, "state": ENDED, "end": end}

    def close(self):
        pass


def reporter(tmp_path, d=None, *, parent=None, route=None):
    parent = parent if parent is not None else Parent()
    route = route if route is not None else Route()
    r = rp.Reporter(d or duty(), cwd=str(tmp_path), session=lambda: "c-1",
                    parent=lambda: parent, route_obj=route, known=rp.kinds(entries=[]))
    return r, parent, route


# -- the stamp --------------------------------------------------------------------------


def test_the_stamp_reads_back():
    d = duty(fields=("Found",), references=("path",), tries=2, nothing_found="nothing",
             stream_findings=True)
    assert rp.read_duty({rp.REPORT_ENV: d.stamp()}) == d
    assert rp.read_duty({}) is None


@pytest.mark.parametrize("raw", ["{", "[]", '{"target": "elsewhere", "child": "a", '
                                 '"parent": "p", "invocation": "i"}',
                                 '{"target": "parent", "child": "a", "invocation": "i"}',
                                 '{"target": "parent", "child": "a", "parent": "p", '
                                 '"invocation": "a b"}',
                                 '{"target": "parent", "child": "a", "parent": "p", '
                                 '"invocation": "i", "tries": 0}',
                                 '{"target": "parent", "child": "", "parent": "p", '
                                 '"invocation": "i"}'])
def test_a_stamp_turns_cannot_read_is_refused(raw):
    with pytest.raises(rp.DutyError):
        rp.read_duty({rp.REPORT_ENV: raw})


def test_a_caller_target_reads_with_or_without_a_parent():
    no_parent = rp.Duty(child="recall", parent=None, invocation="i9", target="caller")
    assert rp.read_duty({rp.REPORT_ENV: no_parent.stamp()}) == no_parent
    with_parent = duty(target="caller", grant=None)
    assert rp.read_duty({rp.REPORT_ENV: with_parent.stamp()}) == with_parent


def test_the_start_line_names_the_command_fields_kinds_and_nothing_found():
    line = rp.duty_line(duty(fields=("Found",), references=("path",),
                             nothing_found="nothing relevant"))
    assert "moxi turns report" in line and "`Found:`" in line and "path" in line
    assert "'nothing relevant'" in line
    assert 'run exactly `moxi turns report "<text>"`' in line
    assert "admitted even if another shell call was refused" in line
    assert "double-quoted argument" in line and "apostrophe needs no escape" in line


def test_the_start_line_and_the_held_answer_say_the_check_runs_at_the_stop():
    line = rp.duty_line(duty())
    assert "the check runs when you stop" in line
    assert "stop without sending it again" in line
    assert "refused until a report passes" not in line
    assert rp.HELD == "report held: the check runs when you stop. Stop now."


def test_the_start_line_is_the_one_duty_text_in_brackets():
    d = duty(fields=("Found",), references=("path",), nothing_found="none")
    assert rp.duty_line(d) == f"[turns: {rp.duty_text(d)}]"
    assert rp.duty_text(d).startswith("you are the child 'sub'. Before you stop")
    assert "[" not in rp.duty_text(d) and "]" not in rp.duty_text(d)


def test_the_start_line_says_streamed_findings_are_unchecked():
    text = rp.duty_text(duty(stream_findings=True))
    assert "--finding" in text and "sent at once" in text and "not checked" in text


# -- the check --------------------------------------------------------------------------


def test_the_check(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("")
    known = rp.kinds(entries=[])
    d = duty(fields=("Found",), references=("path",), nothing_found="nothing")
    assert rp.check(None, d, str(tmp_path), known) == rp.Verdict("refused", rp.NOT_SENT)
    assert rp.check("x", d, str(tmp_path), known).reason == "missing field: Found"
    assert rp.check("Found: `src/b.py`", d, str(tmp_path), known).reason == \
        "path reference not found: src/b.py"
    assert rp.check("Found: `src/a.py`", d, str(tmp_path), known).verdict == "passed"
    assert rp.check("  nothing \n", d, str(tmp_path), known).verdict == "nothing-found"
    assert rp.check("anything", duty(), str(tmp_path), known).verdict == "passed"
    unknown = rp.check("x", duty(references=("session",)), str(tmp_path), known)
    assert unknown.reason == "session reference kind is not installed"


class Entry:
    def __init__(self, name, obj):
        self.name, self._obj = name, obj

    def load(self):
        if isinstance(self._obj, Exception):
            raise self._obj
        return self._obj


class SessionKind:
    pattern = r"\bsess-(\w+)"

    @staticmethod
    def resolve(ref, cwd):
        return ref == "known"


def test_a_module_registers_a_reference_kind(tmp_path):
    known = rp.kinds(entries=[Entry("session", SessionKind),
                              Entry("broken", RuntimeError("no"))])
    assert set(known) == {"path", "session"}
    d = duty(references=("session",))
    assert rp.check("see sess-known", d, str(tmp_path), known).verdict == "passed"
    assert rp.check("see sess-gone", d, str(tmp_path), known).reason == \
        "session reference not found: gone"


def test_the_route_is_read_from_its_group():
    route = Route()
    assert rp.route("session", entries=[Entry("session", route)]) is route
    assert rp.route("session", entries=[]) is None
    assert rp.route("session", entries=[Entry("session", RuntimeError("x"))]) is None


# -- the steps at the child's stop ------------------------------------------------------


def test_a_launch_marked_for_a_one_word_close_holds_with_that_answer(tmp_path):
    r, _, _ = reporter(tmp_path)
    r.end_in_one_word()
    assert r.hold("Found: it") == rp.HELD_ONE_WORD
    assert rp.HELD_ONE_WORD == ("report held: the check runs when you stop. End with one "
                                "word.")


def test_a_passing_report_is_announced_then_posted_then_let_through(tmp_path):
    r, parent, route = reporter(tmp_path)
    assert r.hold("Found: it") == rp.HELD
    assert r.at_stop() is None
    assert parent.calls == [("accepted", "i1")]
    assert route.claims == ["g1"] and route.posts == [("cred-g1", "i1", "Found: it")]
    assert rp.outcomes("p-1")[-1]["outcome"] == "passed"
    with pytest.raises(rp.NoReportOwed):
        r.hold("again")
    assert r.at_stop() is None and len(parent.calls) == 1


def test_a_finding_is_refused_when_the_duty_does_not_stream_them(tmp_path):
    r, _, route = reporter(tmp_path)
    with pytest.raises(ValueError, match="this report duty does not stream findings"):
        r.finding("Found: one")
    assert route.findings == [] and route.posts == [] and r.owes


def test_a_finding_posts_without_a_candidate_try_or_invocation_end(tmp_path):
    r, parent, route = reporter(tmp_path, duty(stream_findings=True))
    assert r.finding("Found: one") == rp.FINDING_SENT
    assert route.findings == [("cred-g1", "i1", "Found: one")]
    assert route.posts == [] and parent.calls == [] and r.owes
    assert r.at_stop() == rp.NOT_SENT


def test_a_route_without_finding_support_refuses_one_clearly(tmp_path):
    class ReportsOnly:
        def claim(self, grant):
            return f"cred-{grant}"

        def deliver(self, claim, invocation, text):
            return None

    r, _, _ = reporter(tmp_path, duty(stream_findings=True), route=ReportsOnly())
    with pytest.raises(ValueError, match="route 'session' takes no findings"):
        r.finding("Found: one")
    assert r.owes


# -- findings by topic ------------------------------------------------------------------


def topical(tmp_path, route=None, **kw):
    return reporter(tmp_path, duty(stream_findings=True, group_by_topic=True, **kw),
                    route=route)


def test_group_by_topic_stamps_only_when_set_and_reads_only_with_streaming():
    d = duty(stream_findings=True, group_by_topic=True)
    assert rp.read_duty({rp.REPORT_ENV: d.stamp()}) == d and d.by_topic
    assert "group_by_topic" not in json.loads(duty(stream_findings=True).stamp())
    assert not duty(group_by_topic=True).by_topic
    raw = json.loads(d.stamp())
    raw["group_by_topic"] = "yes"
    with pytest.raises(rp.DutyError, match="group_by_topic is true or false"):
        rp.read_duty({rp.REPORT_ENV: json.dumps(raw)})


def test_the_start_line_tells_the_topic_steps_only_when_grouping():
    text = rp.duty_text(duty(stream_findings=True, group_by_topic=True))
    assert 'moxi turns report --topics "A, B, C"' in text
    assert '--finding "<text>" --topic "A"' in text
    assert 'moxi turns report --topic "A" --done' in text
    assert "act on a topic once it is done" in text
    assert "--topic" not in rp.duty_text(duty(stream_findings=True))
    assert "--topic" not in rp.duty_text(duty(group_by_topic=True))


def test_topics_are_named_once_two_or_three_and_posted(tmp_path):
    r, parent, route = topical(tmp_path)
    for names, why in (("A", "name two or three topics; you named 1"),
                       ("A, B, C, D", "name two or three topics; you named 4"),
                       ("A, , B", "a topic's name is non-empty text"),
                       ("A, a", "each topic is named once"),
                       ("A, " + "x" * 81, "one line of at most 80 characters")):
        with pytest.raises(ValueError, match=why):
            r.name_topics(names)
    assert route.findings == []
    assert r.name_topics(" Deploy history ,Config") == "topics named: Deploy history, Config"
    assert route.findings == [("cred-g1", "i1", "Topics: Deploy history, Config")]
    with pytest.raises(ValueError, match="the topics are named already: Deploy history, "
                                         "Config"):
        r.name_topics("A, B")
    assert r.owes and parent.calls == []


def test_a_finding_needs_the_topics_first_and_one_of_them(tmp_path):
    r, _, route = topical(tmp_path)
    with pytest.raises(ValueError, match="name your two or three topics first"):
        r.finding("Found: early", topic="A")
    r.name_topics("A, B, C")
    with pytest.raises(ValueError, match="a finding names its topic with --topic, one "
                                         "of: A, B, C"):
        r.finding("Found: no topic")
    with pytest.raises(ValueError, match="'D' is not one of your topics: A, B, C"):
        r.finding("Found: elsewhere", topic="D")
    assert r.finding("Found: one\nand more", topic="b") == rp.FINDING_SENT
    assert route.findings[1:] == [("cred-g1", "i1", "Topic B:\nFound: one\nand more")]


def test_a_topic_gets_one_done_line_and_no_finding_after_it(tmp_path):
    r, _, route = topical(tmp_path)
    with pytest.raises(ValueError, match="name your two or three topics first"):
        r.topic_done("A")
    r.name_topics("A, B")
    with pytest.raises(ValueError, match="'C' is not one of your topics"):
        r.topic_done("C")
    assert r.topic_done("a") == "topic done: A"
    assert route.findings[-1] == ("cred-g1", "i1", "Topic A is done")
    with pytest.raises(ValueError, match="topic A has its done line already"):
        r.topic_done("A")
    with pytest.raises(ValueError, match="topic A is done; a finding on it is refused"):
        r.finding("Found: late", topic="A")
    assert r.finding("Found: on b", topic="B") == rp.FINDING_SENT
    assert len(route.findings) == 3 and r.owes


def test_topic_lines_are_refused_without_grouping_or_streaming(tmp_path):
    r, _, route = reporter(tmp_path, duty(stream_findings=True))
    with pytest.raises(ValueError, match="does not group findings by topic; send the "
                                         "finding without --topic"):
        r.finding("Found: one", topic="A")
    for step in (lambda: r.name_topics("A, B"), lambda: r.topic_done("A")):
        with pytest.raises(ValueError, match="does not group findings by topic"):
            step()
    quiet, _, _ = reporter(tmp_path, duty(group_by_topic=True))
    for step in (lambda: quiet.name_topics("A, B"), lambda: quiet.topic_done("A"),
                 lambda: quiet.finding("x", topic="A")):
        with pytest.raises(ValueError, match="does not stream findings"):
            step()
    assert route.findings == []


def test_a_topic_line_the_route_refuses_is_not_kept(tmp_path):
    route = Route(refuse="the parent is gone")
    r, _, _ = topical(tmp_path, route=route)
    with pytest.raises(ValueError, match="the parent is gone"):
        r.name_topics("A, B")
    route.refuse = None
    r.name_topics("A, B")
    route.refuse = "the parent is gone"
    with pytest.raises(ValueError, match="the parent is gone"):
        r.topic_done("A")
    route.refuse = None
    assert r.topic_done("A") == "topic done: A"


def test_topic_lines_are_refused_once_the_invocation_ends_and_reset_when_it_moves(
        tmp_path):
    r, _, _ = topical(tmp_path)
    r.name_topics("A, B")
    r.topic_done("A")
    r.move("i2")
    with pytest.raises(ValueError, match="name your two or three topics first"):
        r.finding("Found: x", topic="A")
    r.name_topics("A, B")
    assert r.topic_done("A") == "topic done: A"
    r.gone(None)
    for step in (lambda: r.name_topics("C, D"), lambda: r.topic_done("B"),
                 lambda: r.finding("x", topic="B")):
        with pytest.raises(rp.NoReportOwed):
            step()


def test_a_failing_report_refuses_tries_stops_then_fails_loudly(tmp_path, caplog):
    r, parent, route = reporter(tmp_path, duty(fields=("Found",), tries=2))
    assert r.at_stop() == rp.NOT_SENT
    r.hold("no field here")
    assert r.at_stop() == "missing field: Found"
    with caplog.at_level("WARNING", logger="moxi.turns.report"):
        assert r.at_stop() is None
    assert parent.calls == [("ended", "i1", "failed", "missing field: Found", "child")]
    assert route.posts == []
    assert any("report.failed" in m.getMessage() for m in caplog.records)
    last = rp.outcomes("p-1")[-1]
    assert (last["outcome"], last["tries"]) == ("failed", 3)


def test_nothing_found_with_delivery_off_ends_it_and_posts_nothing(tmp_path):
    r, parent, route = reporter(tmp_path, duty(nothing_found="nothing"))
    r.hold("nothing")
    assert r.at_stop() is None
    assert parent.calls == [("ended", "i1", "nothing-found", None, "child")]
    assert route.posts == []


def test_nothing_found_with_delivery_on_travels_like_a_report(tmp_path):
    r, parent, route = reporter(tmp_path, duty(nothing_found="nothing",
                                               deliver_nothing_found=True))
    r.hold("nothing")
    r.at_stop()
    assert parent.calls == [("accepted", "i1")] and len(route.posts) == 1


def test_a_post_the_route_refuses_is_told_undeliverable(tmp_path):
    r, parent, route = reporter(tmp_path, route=Route(refuse="grant-refused: revoked"))
    r.hold("x")
    assert r.at_stop() is None
    assert parent.calls[-1] == ("ended", "i1", "undeliverable", "grant-refused: revoked",
                                "child")
    assert rp.outcomes("p-1")[-1]["outcome"] == "undeliverable"


def test_no_route_or_no_grant_is_undeliverable(tmp_path):
    r = rp.Reporter(duty(grant=None), cwd=str(tmp_path), session=lambda: "c-1",
                    parent=lambda: (parent := Parent()), route_obj=Route(), known={})
    r.hold("x")
    r.at_stop()
    assert rp.outcomes("p-1")[-1]["reason"] == "no granted sender was claimed"
    r2, parent2, _ = reporter(tmp_path)
    r2._route = None
    r2.hold("x")
    r2.at_stop()
    assert parent2.calls[-1][2] == "undeliverable"


def test_a_report_for_an_ended_invocation_is_late_and_goes_nowhere(tmp_path):
    r, parent, route = reporter(tmp_path, parent=Parent({"state": ENDED,
                                                         "end": "superseded"}))
    r.hold("x")
    assert r.at_stop() is None
    assert route.posts == [] and rp.outcomes("p-1")[-1]["outcome"] == "late"


def test_a_parent_with_no_endpoint_lets_the_stop_through(tmp_path):
    r = rp.Reporter(duty(), cwd=str(tmp_path), session=lambda: "c-1",
                    parent=lambda: None, route_obj=Route(), known={})
    r.hold("x")
    assert r.at_stop() is None
    assert rp.outcomes("p-1")[-1]["outcome"] == "parent-gone"


def test_the_childs_end_tells_child_gone_only_while_owed(tmp_path):
    r, parent, _ = reporter(tmp_path)
    r.gone("the session ended")
    assert parent.calls == [("ended", "i1", "child-gone", "the session ended", "child")]
    r2, parent2, _ = reporter(tmp_path)
    r2.hold("x")
    r2.at_stop()
    r2.gone("the session ended")
    assert parent2.calls == [("accepted", "i1")]


# -- a caller's invocation, kept by the child ---------------------------------------------


def caller_reporter(tmp_path, d=None):
    kept = []
    parent = Parent()
    r = rp.Reporter(d or rp.Duty(child="recall", parent=None, invocation="i9",
                                 target="caller"),
                    cwd=str(tmp_path), session=lambda: "c-9", parent=lambda: parent,
                    known=rp.kinds(entries=[]),
                    keep=lambda end, reason, text: kept.append((end, reason, text)))
    return r, kept, parent


def test_a_callers_passing_report_is_kept_before_the_stop_passes(tmp_path):
    r, kept, parent = caller_reporter(tmp_path)
    r.hold("Found: it")
    assert r.at_stop() is None
    assert kept == [("passed", None, "Found: it")]
    assert parent.calls == []                    # nothing travels
    last = rp.outcomes()[-1]
    assert (last["outcome"], last["target"], last["parent"]) == ("passed", "caller", None)
    r.gone("the session ended")
    assert len(kept) == 1


def test_a_callers_nothing_found_failed_and_child_gone_are_kept_with_no_text(tmp_path):
    base = {"child": "recall", "parent": None, "invocation": "i9", "target": "caller"}
    r, kept, _ = caller_reporter(tmp_path, rp.Duty(**base, nothing_found="NOTHING"))
    r.hold("NOTHING")
    r.at_stop()
    assert kept == [("nothing-found", None, None)]
    r, kept, _ = caller_reporter(tmp_path, rp.Duty(**base, tries=1))
    assert r.at_stop() == rp.NOT_SENT
    assert r.at_stop() is None
    assert kept == [("failed", rp.NOT_SENT, None)]
    r, kept, _ = caller_reporter(tmp_path)
    r.gone(None)
    assert kept == [("child-gone", "the child session ended", None)]
    r, kept, _ = caller_reporter(tmp_path, rp.Duty(**base, nothing_found="NOTHING",
                                                   deliver_nothing_found=True))
    r.hold("NOTHING")
    r.at_stop()
    assert kept == [("passed", None, "NOTHING")]


def test_a_keep_that_fails_is_logged_and_lets_the_stop_through(tmp_path, caplog):
    def broken(end, reason, text):
        raise OSError("disk full")

    r = rp.Reporter(rp.Duty(child="recall", parent=None, invocation="i9",
                            target="caller"),
                    cwd=str(tmp_path), session=lambda: "c-9", known={}, keep=broken)
    r.hold("x")
    with caplog.at_level("ERROR", logger="moxi.turns.report"):
        assert r.at_stop() is None
    assert any("was not kept: disk full" in m.getMessage() for m in caplog.records)


@_POSIX
def test_a_callers_end_is_kept_by_the_childs_endpoint_and_read_after_it_ends(
        make_endpoint):
    import os

    import moxi_turns as turns
    from conftest import end_endpoint

    stamp = rp.Duty(child="recall", parent=None, invocation="i9", target="caller").stamp()
    child, _ = make_endpoint(session_id="c-call", env={**os.environ, rp.REPORT_ENV: stamp})
    context = child.ready("startup", "c-call")
    assert context is not None and "moxi turns report" in context
    assert turns.kept_report("i9", session_id="c-call") is None
    session = Session(child.address, child.session(), endpoint_dir=child.dir)
    assert session.report("Found: it")["held"] is True
    session.close()
    assert child.on_stop(StopFacts()) is None
    kept = turns.kept_report("i9", session_id="c-call")
    assert (kept["end"], kept["text"], kept["child"]) == ("passed", "Found: it", "recall")
    end_endpoint(child)
    assert turns.kept_report("i9", session_id="c-call")["end"] == "passed"
    assert turns.ack("i9", session_id="c-call") is True
    assert turns.kept_report("i9", session_id="c-call") is None


@_POSIX
def test_a_callers_child_ending_owing_its_report_keeps_child_gone(make_endpoint):
    import os

    import moxi_turns as turns
    from conftest import end_endpoint

    stamp = rp.Duty(child="recall", parent=None, invocation="i8", target="caller").stamp()
    child, _ = make_endpoint(session_id="c-gone", env={**os.environ, rp.REPORT_ENV: stamp})
    end_endpoint(child)
    assert turns.kept_report("i8", session_id="c-gone")["end"] == "child-gone"


# -- through two real endpoints ---------------------------------------------------------


@pytest.fixture
def pair(make_endpoint, monkeypatch):
    """A parent endpoint holding invocation i1, and its child's endpoint stamped to
    report for it through a stand-in route."""
    route = Route()
    monkeypatch.setattr(rp, "route", lambda name="session", entries=None: route)
    parent, _ = make_endpoint(session_id="p-real")
    parent.invocations.register("i1", "sub", launch_s=30)
    import os
    env = {**os.environ, rp.REPORT_ENV: duty(parent="p-real").stamp()}
    child, harness = make_endpoint(session_id="c-real", env=env)
    yield parent, child, route


@_POSIX
def test_the_steps_through_real_endpoints_stay_inside_the_stop_bound(pair):
    parent, child, route = pair
    session = Session(child.address, child.session(), endpoint_dir=child.dir)
    text = "Found: the child's result"
    assert session.report(text) == {"held": True, "reason": rp.HELD,
                                    "invocation": "i1"}
    session.close()
    started = time.monotonic()
    assert child.on_stop(StopFacts()) is None
    took = time.monotonic() - started
    assert parent.invocations.state("i1") == {"state": IN_FLIGHT, "end": None}
    assert route.posts == [("cred-g1", "i1", text)]
    # The harness bounds a Stop by stop_handler.wait_ms plus 1 s on both harnesses.
    assert took < child.stop_wait_s + 1.0, took


@_POSIX
def test_a_refused_stop_and_the_report_call_with_nothing_owed(pair, make_endpoint):
    parent, child, route = pair
    assert child.on_stop(StopFacts()) == rp.NOT_SENT
    plain, _ = make_endpoint(session_id="plain")
    session = Session(plain.address, plain.session(), endpoint_dir=plain.dir)
    assert session.report("x")["held"] is False
    assert session.report("x")["reason"] == rp.NO_REPORT_OWED
    session.close()


@_POSIX
def test_the_report_check_precedes_stop_listeners_on_every_try(make_endpoint):
    calls = []

    def answer(event):
        calls.append(event.event)
        return "listener hold"

    registry = Registry((Listener(
        "sample", frozenset({"stop"}), "sample:answer", _fn=answer,
    ),))
    import os
    stamp = rp.Duty(child="worker", parent=None, invocation="i-stop",
                    target="caller").stamp()
    child, _ = make_endpoint(session_id="c-stop", registry=registry,
                             env={**os.environ, rp.REPORT_ENV: stamp})
    assert child.on_stop(StopFacts(turn_id="t-stop")) == rp.NOT_SENT
    assert calls == []
    # A second try is still the report's to hold, until its own tries run out.
    second = StopFacts(turn_id="t-stop", stop_hook_active=True)
    assert child.on_stop(second) == rp.NOT_SENT
    assert child.on_stop(second) == rp.NOT_SENT
    assert calls == []
    # The last try fails the report; the listener is told but cannot hold a second try.
    assert child.on_stop(second) is None
    assert calls == ["stop"]


@_POSIX
def test_the_start_line_goes_into_the_childs_start_context(pair):
    _, child, _ = pair
    context = child.ready("startup", "c-real")
    assert context is not None and "moxi turns report" in context


@_POSIX
def test_a_late_ready_keeps_the_duty_line_for_the_first_prompt(pair):
    _, child, _ = pair
    context = child.ready("startup", "c-real", late=True)
    assert context is None or "moxi turns report" not in context
    first = child.prompt("find it", "composer")
    assert first is not None and "moxi turns report" in first
    second = child.prompt("again", "composer")
    assert second is None or "moxi turns report" not in second


@_POSIX
def test_the_childs_end_ends_its_invocation_child_gone(pair):
    from conftest import end_endpoint
    parent, child, _ = pair
    end_endpoint(child)
    assert parent.invocations.state("i1") == {"state": ENDED, "end": "child-gone"}


# -- a child that lives with its parent: a later brief as a turn of its own ---------


def test_the_duty_moves_to_a_later_invocation_with_a_fresh_candidate_and_tries(tmp_path):
    r, parent, route = reporter(tmp_path, duty(tries=1))
    r.hold("Found: one")
    assert r.at_stop() is None
    r.move("i2")
    assert r.owes and r.duty.invocation == "i2"
    assert r.at_stop() == rp.NOT_SENT            # a fresh try count: one refusal left
    r.hold("Found: two")
    assert r.at_stop() is None
    assert parent.calls == [("accepted", "i1"), ("accepted", "i2")]
    # The grant is the launch's: claimed once, posted under for both invocations.
    assert route.claims == ["g1"]
    assert route.posts == [("cred-g1", "i1", "Found: one"), ("cred-g1", "i2", "Found: two")]
    r.move("i2")                                  # the second ask changes nothing
    assert not r.owes


def test_moving_past_an_invocation_still_open_ends_it_failed(tmp_path):
    r, parent, _ = reporter(tmp_path)
    r.move("i2")
    assert parent.calls[0][:3] == ("ended", "i1", "failed")
    assert r.owes and r.duty.invocation == "i2"


@_POSIX
def test_a_later_brief_carries_the_duty_line_and_moves_the_duty_at_its_turn(pair):
    parent, child, route = pair
    session = Session(child.address, child.session(), endpoint_dir=child.dir)
    try:
        session.report("Found: first")
        assert child.on_stop(StopFacts()) is None
        parent.invocations.register("i2", "sub", launch_s=30, lifetime="with-parent")
        harness = child.harness
        harness.auto = False
        handed = session.deliver("look again", invocation="i2", by="launcher")
        sent = harness.handed(1)[-1]
        assert sent.text.startswith("[turns: you are the child 'sub'")
        assert sent.text.endswith("\n\nlook again")
        # Before its turn starts the duty is still the first invocation's, ended.
        assert session.report("x")["held"] is False
        # The prompt the delivery raises moves the duty; its turn's start changes nothing.
        child.prompt(sent.text, None, delivery_id=sent.id)
        harness.enter(sent)
        assert session.report("Found: second") == {"held": True, "reason": rp.HELD,
                                                   "invocation": "i2"}
        assert child.on_stop(StopFacts()) is None
        assert parent.invocations.state("i2") == {"state": IN_FLIGHT, "end": None}
        assert route.posts[-1] == ("cred-g1", "i2", "Found: second")
        assert handed.id
    finally:
        session.close()


@_POSIX
def test_a_later_brief_to_a_session_that_owes_no_report_is_refused(make_endpoint):
    from moxi_turns.client import TurnsError

    plain, _ = make_endpoint(session_id="plain")
    session = Session(plain.address, plain.session(), endpoint_dir=plain.dir)
    try:
        with pytest.raises(TurnsError):
            session.deliver("look again", invocation="i2")
    finally:
        session.close()


def test_a_stamp_turns_cannot_read_owes_nothing(turns_env, caplog):
    import os
    env = {**os.environ, rp.REPORT_ENV: "{"}
    with caplog.at_level("ERROR", logger="moxi.turns.endpoint"):
        ep = Endpoint(FakeHarness(), registry=Registry(), env=env)
    assert ep.reporter is None
    assert any("report duty" in r.getMessage() for r in caplog.records)


# -- the commands -----------------------------------------------------------------------


class OwnSession:
    session_id = "p-cli"

    def __init__(self, answer):
        self.answer = answer
        self.sent = []

    def report(self, text, *, finding=False, topic=None, topics=None, done=False):
        if topic is None and topics is None and not done:
            self.sent.append((text, finding))
        else:
            self.sent.append((text, finding, topic, topics, done))
        return self.answer

    def close(self):
        pass


def test_report_hands_the_text_to_its_own_session(monkeypatch, capsys, tmp_path):
    own = OwnSession({"held": True, "reason": rp.HELD, "invocation": "i1"})
    monkeypatch.setattr(turns_cli, "_own_session", lambda: own)
    assert turns_cli.main(["report", "Found: it"]) == 0
    assert capsys.readouterr().out.strip() == rp.HELD
    note = tmp_path / "r.md"
    note.write_text("from a file")
    assert turns_cli.main(["report", "--file", str(note)]) == 0
    assert own.sent == [("Found: it", False), ("from a file", False)]
    assert turns_cli.main(["report", "--finding", "Found: now"]) == 0
    assert own.sent[-1] == ("Found: now", True)
    assert turns_cli.main(["report"]) == 2
    assert turns_cli.main(["report", "x", "--file", str(note)]) == 2


@_POSIX
def test_report_finding_exits_refused_when_the_duty_does_not_stream(pair, monkeypatch,
                                                                   capsys):
    _, child, route = pair
    session = Session(child.address, child.session(), endpoint_dir=child.dir)
    monkeypatch.setattr(turns_cli, "_own_session", lambda: session)
    assert turns_cli.main(["report", "--finding", "Found: one"]) == 3
    assert "this report duty does not stream findings" in capsys.readouterr().err
    assert route.findings == []


def test_report_hands_the_topic_lines_to_its_own_session(monkeypatch, capsys):
    own = OwnSession({"held": True, "reason": "topics named: A, B", "invocation": "i1"})
    monkeypatch.setattr(turns_cli, "_own_session", lambda: own)
    assert turns_cli.main(["report", "--topics", "A, B"]) == 0
    assert capsys.readouterr().out.strip() == "topics named: A, B"
    assert turns_cli.main(["report", "--finding", "Found: x", "--topic", "A"]) == 0
    assert turns_cli.main(["report", "--topic", "A", "--done"]) == 0
    assert own.sent == [(None, False, None, "A, B", False),
                        ("Found: x", True, "A", None, False),
                        (None, False, "A", None, True)]


@pytest.mark.parametrize("argv", [
    ["report", "--topics", "A, B", "x"],
    ["report", "--topics", "A, B", "--topic", "A"],
    ["report", "--topics", "A, B", "--done", "--topic", "A"],
    ["report", "--done"],
    ["report", "--done", "--topic", "A", "x"],
    ["report", "--done", "--topic", "A", "--finding"],
    ["report", "x", "--topic", "A"],
])
def test_report_refuses_topic_flags_given_wrongly_before_any_session(argv, monkeypatch,
                                                                     capsys):
    monkeypatch.setattr(turns_cli, "_own_session", lambda: pytest.fail("no session"))
    assert turns_cli.main(argv) == 2
    assert capsys.readouterr().err.startswith("moxi turns report: ")


@_POSIX
def test_topic_lines_through_the_childs_endpoint(make_endpoint, monkeypatch):
    route = Route()
    monkeypatch.setattr(rp, "route", lambda name="session", entries=None: route)
    import os
    env = {**os.environ, rp.REPORT_ENV: duty(parent="p-real", stream_findings=True,
                                             group_by_topic=True).stamp()}
    child, _ = make_endpoint(session_id="c-topics", env=env)
    session = Session(child.address, child.session(), endpoint_dir=child.dir)
    try:
        assert session.report("x", finding=True, topic="A") == {
            "held": False, "reason": "name your two or three topics first with `moxi "
            "turns report --topics \"A, B, C\"`", "invocation": "i1"}
        assert session.report(None, topics="A, B")["reason"] == "topics named: A, B"
        assert session.report("x", finding=True, topic="A")["held"] is True
        assert session.report(None, topic="A", done=True)["reason"] == "topic done: A"
        with pytest.raises(Exception, match="done takes a topic alone"):
            session.report(None, done=True)
        with pytest.raises(Exception, match="topic names a finding's topic"):
            session.report("x", topic="A")
    finally:
        session.close()
    assert [text for _, _, text in route.findings] == [
        "Topics: A, B", "Topic A:\nx", "Topic A is done"]


def test_report_refused_or_with_no_session(monkeypatch, capsys):
    own = OwnSession({"held": False, "reason": rp.NO_REPORT_OWED, "invocation": None})
    monkeypatch.setattr(turns_cli, "_own_session", lambda: own)
    assert turns_cli.main(["report", "x"]) == 3
    assert rp.NO_REPORT_OWED in capsys.readouterr().err
    monkeypatch.setattr(turns_cli, "_own_session", lambda: None)
    assert turns_cli.main(["report", "x"]) == 1


def test_reports_lists_a_sessions_children(monkeypatch, capsys):
    rp.record({"at": 1.0, "parent": "p-cli", "child": "sub", "session": "c",
               "invocation": "i9", "outcome": "passed", "tries": 1, "reason": None})
    rp.record({"at": 2.0, "parent": "other", "child": "x", "session": "c2",
               "invocation": "i8", "outcome": "failed", "tries": 4, "reason": "r"})
    rp.record({"at": 3.0, "parent": "p-cli", "child": "sub", "session": None,
               "invocation": "i7", "outcome": "no-word", "tries": None, "reason": "late",
               "by": "endpoint", "check_ms": None})
    monkeypatch.setattr(turns_cli, "_own_session", lambda: OwnSession(None))
    assert turns_cli.main(["reports"]) == 0
    out = capsys.readouterr().out
    assert "sub  passed  tries 1  i9" in out and "i8" not in out
    assert "sub  no-word  by endpoint  i7  late" in out
    assert turns_cli.main(["reports", "other", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert [r["invocation"] for r in rows] == ["i8"]
