"""Who a queue notice needs, how each class is told, and the read of them."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from moxi import exit as codes

from moxi_launcher import api, notice_needs, queue, queue_store, quota, store, tick
from test_tick import HARNESS_A, Teller, add, find, write_rotation

LEAD, NOBODY, TENDER = (queue_store.NEEDS_LEAD, queue_store.NEEDS_NOTHING,
                        queue_store.NEEDS_TENDER)
SINCE = "2026-01-01T00:00:00Z"


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)


@pytest.fixture
def brief(tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    path = tmp_path / "job.md"
    path.write_text("Do the work.\n")
    return path


def job(*, step: str | None = None, named: bool = False, notify_on: str | None = None,
        command: bool = False) -> SimpleNamespace:
    settings: dict = {}
    if step is not None:
        settings["round_step"] = {"round": "p/r", "stage": "B2", "step": step}
    if named:
        settings[queue.NOTIFY_GIVEN] = True
    if notify_on is not None:
        settings[queue.NOTIFY_ON] = notify_on
    return SimpleNamespace(settings=settings, notify="agent", is_command=command)


class Line:
    """rounds' `next_line`: `said` for every stage, or `raises` raised."""

    def __init__(self, said: dict | None = None, raises: Exception | None = None):
        self.said, self.raises, self.asked = said or {}, raises, []

    def next_line(self, name, stage=None):
        self.asked.append((name, stage))
        if self.raises is not None:
            raise self.raises
        return dict(self.said)


# -- the classes ----------------------------------------------------------------------


@pytest.mark.parametrize(("one", "cause", "kw", "needs"), [
    (job(step="check"), quota.REASON, {}, LEAD),
    (job(step="check", command=True), "exit 75", {"status": codes.TEMPFAIL}, LEAD),
    (job(named=True), "lost", {}, LEAD),
    (job(named=True), "exit 3", {}, LEAD),
    (job(), "exit 3", {}, TENDER),
    (job(step="build"), "exit 3", {}, LEAD),
    (job(step="build"), "lost", {}, TENDER),
    (job(step="build"), quota.REASON, {}, TENDER),
    (job(step="build"), "turn-failed", {"rate_limited": True}, TENDER),
    (job(step="finish", command=True), "exit 75", {"status": codes.TEMPFAIL}, TENDER),
    (job(step="finish", command=True), "exit 1", {"status": 1}, LEAD),
    (job(command=True), "exit 75", {"status": codes.TEMPFAIL}, TENDER),
])
def test_a_failed_end_is_classed_by_its_step_its_submitter_and_its_cause(one, cause, kw,
                                                                         needs):
    assert notice_needs.failed(one, cause, **kw) == needs
    assert notice_needs.ended(one, "failed", cause, **kw).needs == needs


@pytest.mark.parametrize(("one", "needs"), [
    (job(step="check"), LEAD),
    (job(named=True), LEAD),
    (job(step="build"), TENDER),
    (job(), TENDER),
])
def test_a_launch_refused_before_it_ran_is_the_tender_s_but_for_a_check_or_a_named_one(
        one, needs):
    assert notice_needs.refused(one) == needs


@pytest.mark.parametrize("state", ["continuing", "waiting", "removed"])
def test_an_end_that_leaves_the_job_carried_or_was_by_hand_needs_nobody(state):
    for one in (job(step="check"), job(named=True), job(step="build")):
        assert notice_needs.ended(one, state, "cut-off", api=None).needs is NOBODY


@pytest.mark.parametrize(("one", "needs"), [
    (job(named=True), LEAD),
    (job(named=True, notify_on="failed"), TENDER),
    (job(notify_on="failed"), TENDER),
    (job(), NOBODY),
])
def test_a_done_end_outside_a_round_tells_a_submitter_that_named_itself(one, needs):
    assert notice_needs.ended(one, "done", "done", api=None).needs == needs


def test_a_submitter_named_itself_only_with_a_notify_name():
    one = job(named=True)
    one.notify = ""
    assert not notice_needs.named_itself(one)
    assert notice_needs.done(one) is NOBODY


# -- a round job's done end, by rounds' next line ------------------------------------


@pytest.mark.parametrize(("said", "needs"), [
    ({"needs": "none", "step": "verify-build", "line": "next: B2 verify-build ready"}, NOBODY),
    ({"needs": "lead", "step": "verify-build", "line": "next: B2 verify-build ready"}, LEAD),
    ({"needs": "operator", "step": None, "line": "next: B2 a question is open"}, LEAD),
])
def test_a_round_job_s_done_end_is_classed_by_next_line_and_carries_its_line(said, needs):
    line = Line(said)
    classed = notice_needs.ended(job(step="build"), "done", "done", api=line)
    assert line.asked == [("p/r", "B2")]
    assert (classed.needs, classed.line, classed.why) == (needs, said["line"], None)
    assert classed.text("queue: b: b ended done.") == (
        f"queue: b: b ended done.\n{said['line']}")
    assert classed.extra() == {}


def test_a_none_for_the_ending_job_s_own_step_is_a_lead_s():
    classed = notice_needs.round_done(job(step="build"), Line(
        {"needs": "none", "step": "build", "line": "next: B2 build ready: job b running"}))
    assert classed.needs == LEAD and classed.line.endswith("job b running")
    assert classed.extra() == {notice_needs.NEEDS_WHY: classed.why} and classed.why


def test_a_next_line_that_raises_is_a_lead_s_with_why_and_no_line():
    classed = notice_needs.round_done(job(step="build"), Line(raises=OSError("gone")))
    assert (classed.needs, classed.line) == (LEAD, None)
    assert classed.why == "rounds' next_line failed: gone"
    assert classed.text("ended done.") == "ended done."


def test_no_rounds_is_a_lead_s_with_why():
    classed = notice_needs.round_done(job(step="build"), None)
    assert (classed.needs, classed.why) == (LEAD, "rounds is not installed")


@pytest.mark.parametrize(("available", "found", "why"), [
    (False, None, "rounds is not installed"),
    (True, SimpleNamespace(ok=False, reason="offers 1-12", state="broken"),
     "rounds does not offer next_line (interface 13): offers 1-12"),
])
def test_rounds_absent_or_too_old_reads_none_with_why(monkeypatch, available, found, why):
    from moxi import modules

    monkeypatch.setattr(modules, "available", lambda name: available)
    monkeypatch.setattr(modules, "load", lambda name, interface=None: found)
    assert notice_needs.rounds_api() == (None, why)
    classed = notice_needs.round_done(job(step="build"))
    assert (classed.needs, classed.why) == (LEAD, why)


# -- how each class is told -----------------------------------------------------------


def write_notice(needs, *, key: str, extra: dict | None = None) -> int:
    conn = store.connect()
    try:
        one = queue_store.add(conn, job_id=f"j-{key}", by="queue", work="build",
                              harness="codex", chain="c", notify="lead", cwd="/work/j",
                              brief="Do it.", settings={})
        event = (queue_store.notice(["lead"], f"text {key}", key, needs=needs)
                 if needs != "old" else
                 queue_store.NewEvent("notice", {"to": ["lead"], "text": f"text {key}",
                                                 **(extra or {})}, once_key=key))
        queue_store.add_event(conn, one, event.kind, event.detail, once_key=event.once_key)
        return one.seq
    finally:
        conn.close()


def told(seq: int) -> dict:
    conn = store.connect()
    try:
        [event] = [e for e in queue_store.events(conn, seq) if e.kind == "notice"]
        return dict(event.told or {})
    finally:
        conn.close()


@pytest.mark.parametrize(("needs", "extra", "owner", "sent"), [
    (NOBODY, None, "owner", []),
    (NOBODY, None, "", []),
    (TENDER, None, "owner", [["owner"]]),
    (TENDER, None, "", [["lead"]]),
    (LEAD, None, "owner", [["owner"], ["lead"]]),
    (LEAD, None, "", [["lead"]]),
    ("old", {"owner_alone": True}, "owner", [["owner"]]),
    ("old", None, "owner", [["owner"], ["lead"]]),
])
def test_each_class_is_told_its_way(needs, extra, owner, sent):
    seq = write_notice(needs, key="k", extra=extra)
    teller = Teller()
    teller.owner = owner
    conn = store.connect()
    try:
        tick.tell_notices(conn, teller, retry=False)
    finally:
        conn.close()
    assert [to for _, to, _ in teller.sent] == sent
    if needs is NOBODY:
        assert told(seq) == {"state": "not-sent", "why": tick.NEEDS_NOTHING_WHY}
        assert teller.calls == []


def test_a_notice_that_needs_nothing_is_told_so_without_comms_and_counts_resolved():
    seq = write_notice(NOBODY, key="k")
    conn = store.connect()
    try:
        tick.tell_notices(conn, None, retry=False)
        [event] = [e for e in queue_store.events(conn, seq) if e.kind == "notice"]
    finally:
        conn.close()
    assert event.told == {"state": "not-sent", "why": tick.NEEDS_NOTHING_WHY}
    assert queue_store.notice_resolved(event)
    assert "needs nothing" in queue_store.event_line(event)


def test_a_notice_refuses_a_class_it_does_not_know():
    with pytest.raises(ValueError):
        queue_store.notice(["lead"], "text", "k", needs="someone")


def test_only_a_lead_notice_names_the_chains_held_behind(brief, tmp_path):
    first = add(brief, tmp_path, "--id", "a", "--notify", "a-lead")
    add(brief, tmp_path, "--id", "b", "--after", "a", "--notify", "b-lead")
    conn = store.connect()
    try:
        [lead] = tick.notices(conn, first, "t", "k1", needs=LEAD, behind=True)
        [tender] = tick.notices(conn, first, "t", "k2", needs=TENDER, behind=True)
    finally:
        conn.close()
    assert lead.detail["to"] == ["a-lead", "b-lead"]
    assert tender.detail["to"] == ["a-lead"]


# -- --notify: the submitter named itself ---------------------------------------------


def test_queue_add_marks_a_job_whose_notify_name_was_given(brief, tmp_path):
    given = add(brief, tmp_path, "--id", "a", "--notify", "agent")
    assert given.settings[queue.NOTIFY_GIVEN] is True
    plain = add(brief, tmp_path, "--id", "b")
    assert queue.NOTIFY_GIVEN not in plain.settings


@pytest.mark.parametrize("notify", [None, "agent", "other"])
def test_an_again_copy_keeps_the_mark_while_it_keeps_or_gives_a_name(brief, tmp_path,
                                                                     notify):
    add(brief, tmp_path, "--id", "a", "--notify", "agent")
    queue.remove("a")
    queue.add(queue.Asked(again="a", job_id="a-2", notify=notify,
                          caller_cwd=str(tmp_path)))
    assert find("a-2").settings.get(queue.NOTIFY_GIVEN) is True


def test_an_again_copy_of_a_job_with_no_given_name_has_no_mark(brief, tmp_path):
    add(brief, tmp_path, "--id", "a")
    queue.remove("a")
    queue.add(queue.Asked(again="a", job_id="a-2", caller_cwd=str(tmp_path)))
    assert queue.NOTIFY_GIVEN not in find("a-2").settings


def test_notify_given_drops_from_kept_settings_once_the_name_changes():
    settings = {queue.NOTIFY_GIVEN: True}
    queue._notify_given(settings, queue.Asked(), "default-name", "agent")
    assert queue.NOTIFY_GIVEN not in settings
    settings = {queue.NOTIFY_GIVEN: True}
    queue._notify_given(settings, queue.Asked(), "agent", "agent")
    assert settings[queue.NOTIFY_GIVEN] is True


# -- the read -------------------------------------------------------------------------


def test_queue_notices_reads_each_notice_with_its_class_step_and_told_state():
    conn = store.connect()
    try:
        one = queue_store.add(conn, job_id="b", by="queue", work="build", harness="codex",
                              chain="b", notify="lead", cwd="/work/b", brief="Do it.",
                              settings={"round_step": {"round": "p/r", "stage": "B2",
                                                       "step": "build"}})
        for needs, key in ((LEAD, "l"), (TENDER, "t"), (NOBODY, "n")):
            event = queue_store.notice(["lead"], f"text {key}", key, needs=needs)
            queue_store.add_event(conn, one, event.kind, event.detail,
                                  once_key=event.once_key)
        queue_store.add_event(conn, None, "notice", {"to": [], "text": "old"},
                              once_key="old")
        tick.tell_notices(conn, None, retry=False)
    finally:
        conn.close()
    found = api.queue_notices(SINCE)
    assert [(n["job_id"], n["needs"], n["text"]) for n in found] == [
        ("b", "lead", "text l"), ("b", "tender", "text t"), ("b", "nothing", "text n"),
        (None, "unclassed", "old")]
    assert (found[0]["round"], found[0]["stage"], found[0]["step"]) == ("p/r", "B2", "build")
    assert found[3]["round"] is None
    assert found[2]["told"] == {"state": "not-sent", "why": tick.NEEDS_NOTHING_WHY}
    assert [n["text"] for n in api.queue_notices(SINCE, needs="tender")] == ["text t"]
    assert [n["text"] for n in api.queue_notices(SINCE, needs="nothing")] == ["text n"]
    assert api.queue_notices("2999-01-01T00:00:00Z") == ()


@pytest.mark.parametrize(("since", "needs"), [("2026-01-01T00:00:00", None),
                                              (SINCE, "someone")])
def test_queue_notices_refuses_a_bad_time_or_class(since, needs):
    with pytest.raises(ValueError):
        api.queue_notices(since, needs=needs)


def test_queue_notices_with_no_launch_log_is_empty_and_makes_none():
    assert api.queue_notices(SINCE) == ()
    assert not store.path().exists()
