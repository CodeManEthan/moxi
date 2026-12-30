"""`moxi launcher previous`: the session the caller's session replaced. The id its launch
had just before the current one comes first, then the last session of the launch it was
relaunched from, as recorded in the launch log's takeover events. The answer
needs no run and no slot, writes nothing, and a caller the launcher can't find is refused
as `relaunch --self` refuses it."""

from __future__ import annotations

import json
import os

import pytest
from moxi import exit as codes
from moxi import proc

from moxi_launcher import cli, previous, relaunch, store, target

FIRST = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f"
CLEARED = "6a7b8c9d-0e1f-4a2b-9c3d-4e5f6a7b8c9d"
OLD = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
OLD_CLEARED = "1b2c3d4e-5f6a-4b7c-9d8e-0f1a2b3c4d5e"
UNKNOWN = "9e8d7c6b-5a4f-4e3d-8c2b-1a0f9e8d7c6b"


def stamp(minute: int) -> str:
    return f"2026-10-31T10:{minute:02d}:00.000000Z"


def me() -> str:
    """This process, as a claim names an endpoint."""
    ident = proc.identity(os.getpid())
    return f"{ident.pid}@{ident.started:.6f}"


class FakeSession:
    def __init__(self, session_id):
        self.session_id = session_id
        self.endpoint_pid = os.getpid()
        self.pid = os.getppid()
        self.closed = 0

    def close(self):
        self.closed += 1


class FakeTurns:
    def __init__(self, session=None):
        self.session = session

    def find(self, *, session_id=None, pid=None):
        return self.session


@pytest.fixture
def conn(tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    yield conn
    conn.close()


def launched(conn, request_id, session_id, *, minute=0, relaunch_of=None, resume_of=None,
             record_start=True, run_id=None):
    """A claimed slot launch of this process's endpoint."""
    store.insert(conn, request_id=request_id, by="someone", harness="claude",
                 target="slot", cwd="/work", values={"model": "opus"}, argv=["claude"],
                 env={"MOXI_LAUNCHER_RELAUNCH": run_id} if run_id else {},
                 posture="operator", session_id=session_id, slot="3",
                 relaunch_of=relaunch_of, resume_of=resume_of, at=stamp(minute))
    conn.execute("UPDATE launches SET endpoint = ? WHERE request_id = ?",
                 (me(), request_id))
    if record_start:
        takeover(conn, request_id, session_id, left=None, start=True)
    return store.get(conn, request_id)


def takeover(conn, request_id, session_id, *, left, start=False):
    store.add_event(conn, "session-took-over", {"left": left, "start": start},
                    request_id=request_id, session_id=session_id)


def cleared(conn, request_id, session_id, minute, *, left):
    assert store.learn_session(conn, request_id, session_id, "clear", at=stamp(minute))
    takeover(conn, request_id, session_id, left=left)


def relaunched(conn, *, old_ids=(OLD,)):
    """Launch `old`, known by `old_ids` in turn, and the launch `new` that replaced it."""
    launched(conn, "old", old_ids[0])
    for minute, (left, sid) in enumerate(zip(old_ids, old_ids[1:], strict=False), start=1):
        cleared(conn, "old", sid, minute, left=left)
    return launched(conn, "new", FIRST, minute=10, relaunch_of="old")


def asked(conn, session_id) -> relaunch.Result:
    session = FakeSession(session_id)
    before = conn.total_changes
    result = previous.of_caller(conn=conn, turns=FakeTurns(session))
    assert conn.total_changes == before, "the verb wrote to the launch log"
    assert session.closed == 1
    assert result.exit_code == codes.OK and len(result.lines) == 1
    assert result.data["current_session_id"] == session_id
    return result


def answer(conn, session_id) -> tuple:
    data = asked(conn, session_id).data
    return data["outcome"], data["session_id"], data["how"], data["request_id"]


# -- the answers -------------------------------------------------------------------------


def test_a_fresh_launch_replaced_none(conn):
    launched(conn, "r1", FIRST)
    result = asked(conn, FIRST)
    assert result.data == {"outcome": "none", "session_id": None, "how": None,
                           "request_id": None, "reason": None,
                           "current_session_id": FIRST}
    assert result.lines[0].startswith("no previous session: ")


def test_a_relaunched_launch_answers_the_last_session_of_the_launch_it_replaced(conn):
    relaunched(conn, old_ids=(OLD, OLD_CLEARED))
    result = asked(conn, FIRST)
    assert result.data == {"outcome": "found", "session_id": OLD_CLEARED,
                           "how": "relaunch", "request_id": "old", "reason": None,
                           "current_session_id": FIRST}
    assert result.lines == (f"previous session {OLD_CLEARED}: the last session of launch "
                            "old, which this session's launch replaced",)


def test_a_cleared_launch_answers_the_id_before_the_clear(conn):
    launched(conn, "r1", FIRST)
    cleared(conn, "r1", CLEARED, 5, left=FIRST)
    result = asked(conn, CLEARED)
    assert result.data == {"outcome": "found", "session_id": FIRST, "how": "earlier-id",
                           "request_id": "r1", "reason": None,
                           "current_session_id": CLEARED}
    assert result.lines[0].startswith(f"previous session {FIRST}: ")


def test_a_relaunched_launch_that_was_cleared_answers_what_was_cleared(conn):
    relaunched(conn)
    cleared(conn, "new", CLEARED, 15, left=FIRST)
    assert answer(conn, CLEARED) == ("found", FIRST, "earlier-id", "new")


def test_each_clear_answers_the_id_just_before_it(conn):
    launched(conn, "r1", OLD)
    cleared(conn, "r1", FIRST, 5, left=OLD)
    cleared(conn, "r1", CLEARED, 6, left=FIRST)
    assert answer(conn, CLEARED) == ("found", FIRST, "earlier-id", "r1")


# -- the run that made the launch is not needed -----------------------------------------------


def test_the_answer_holds_while_the_run_that_made_the_launch_is_open(conn):
    relaunched(conn)
    run = store.insert_run(conn, kind="relaunch", mode="self", request_id="old",
                           session_id=OLD, by="someone", state="acting",
                           job="proc:1@1.0", slot="3")
    assert store.get_run(conn, run.run_id).open
    assert store.made_by(conn, "new") is None
    assert answer(conn, FIRST) == ("found", OLD, "relaunch", "old")


def test_the_answer_holds_after_old_runs_are_pruned(conn):
    relaunched(conn)
    run = store.insert_run(conn, kind="relaunch", mode="self", request_id="old",
                           session_id=OLD, by="someone", state="acting",
                           job="proc:1@1.0", slot="3", at=stamp(9))
    store.end_run(conn, run.run_id, "relaunched", new_request_id="new", at=stamp(10))
    assert store.made_by(conn, "new").run_id == run.run_id
    assert store.prune(conn, 1.0)["runs"] == 1
    assert store.made_by(conn, "new") is None
    assert answer(conn, FIRST) == ("found", OLD, "relaunch", "old")


def test_a_replaced_launch_with_no_event_answers_order_unknown(conn):
    launched(conn, "old", OLD, record_start=False)
    launched(conn, "new", FIRST, minute=10, relaunch_of="old")
    assert asked(conn, FIRST).data["reason"] == "order-unknown"
    assert answer(conn, FIRST) == ("none", None, None, None)


def test_a_repair_after_a_clear_uses_the_old_launchs_last_event(conn):
    launched(conn, "old", OLD)
    run = store.insert_run(conn, kind="relaunch", mode="self", request_id="old",
                           session_id=OLD, by="someone", slot="3")
    cleared(conn, "old", OLD_CLEARED, 5, left=OLD)
    store.end_run(conn, run.run_id, "relaunch-failed", at=stamp(9))
    repair = store.insert_run(conn, kind="relaunch", mode="repair", request_id="old",
                              session_id=OLD, by="someone", slot="3", repair_of=run.run_id)
    launched(conn, "new", FIRST, minute=10, relaunch_of="old", run_id=repair.run_id)
    store.end_run(conn, repair.run_id, "relaunched", new_request_id="new", at=stamp(11))
    assert store.made_by(conn, "new").session_id == OLD
    assert answer(conn, FIRST) == ("found", OLD_CLEARED, "relaunch", "old")


# -- a resume ---------------------------------------------------------------------------------


def test_a_resume_to_an_older_id_then_clear_answers_the_sessions_in_event_order(conn):
    relaunched(conn)
    cleared(conn, "new", CLEARED, 15, left=FIRST)
    takeover(conn, "new", FIRST, left=CLEARED)
    assert answer(conn, FIRST) == ("found", CLEARED, "earlier-id", "new")
    cleared(conn, "new", UNKNOWN, 16, left=FIRST)
    assert answer(conn, UNKNOWN) == ("found", FIRST, "earlier-id", "new")


def test_relaunch_answers_the_old_launchs_resumed_id(conn):
    relaunched(conn, old_ids=(OLD, OLD_CLEARED))
    takeover(conn, "old", OLD, left=OLD_CLEARED)
    assert answer(conn, FIRST) == ("found", OLD, "relaunch", "old")


def test_an_id_the_launch_never_recorded_answers_order_unknown(conn):
    row = relaunched(conn)
    found = previous.replaced(conn, row, UNKNOWN)
    assert found == previous.Replaced(None, reason="order-unknown")


@pytest.mark.parametrize("first_ready", [None, FIRST], ids=["no-event", "no-start"])
def test_a_legacy_launch_answers_order_unknown_until_it_records_a_change(conn, first_ready):
    launched(conn, "r1", FIRST, record_start=False)
    if first_ready:
        takeover(conn, "r1", first_ready, left=None)
    result = asked(conn, FIRST)
    assert result.data == {"outcome": "none", "session_id": None, "how": None,
                           "request_id": None, "reason": "order-unknown",
                           "current_session_id": FIRST}
    assert "does not identify the session it replaced" in result.lines[0]
    if first_ready:
        cleared(conn, "r1", CLEARED, 5, left=FIRST)
        assert answer(conn, CLEARED) == ("found", FIRST, "earlier-id", "r1")


def test_a_start_flag_after_another_event_cannot_fall_back_to_relaunch(conn):
    relaunched(conn)
    assert store.learn_session(conn, "new", CLEARED, "clear", at=stamp(15))
    takeover(conn, "new", CLEARED, left=None, start=True)
    assert asked(conn, CLEARED).data["reason"] == "order-unknown"


def test_a_launch_made_by_a_resume_answers_none_until_it_is_cleared(conn):
    launched(conn, "old", OLD)
    conn.execute("UPDATE launches SET endpoint = NULL WHERE request_id = 'old'")
    launched(conn, "back", OLD, minute=10, resume_of="old")
    assert store.session_ids(conn, "back") == [(OLD, "resume")]
    assert asked(conn, OLD).data["reason"] is None
    assert answer(conn, OLD) == ("none", None, None, None)
    cleared(conn, "back", CLEARED, 15, left=OLD)
    assert answer(conn, CLEARED) == ("found", OLD, "earlier-id", "back")


# -- the caller -------------------------------------------------------------------------------


def test_slots_is_not_asked(conn, monkeypatch):
    launched(conn, "r1", FIRST)
    monkeypatch.setattr(target, "_slot", lambda *a, **k: pytest.fail("slots was asked"))
    assert answer(conn, FIRST) == ("none", None, None, None)


def test_a_caller_the_launcher_does_not_know_is_refused_as_a_self_relaunch_is(conn,
                                                                             tmp_path):
    handoff = tmp_path / "h.md"
    handoff.write_text("where the work stands")
    refusals = []
    for act in (lambda t: previous.of_caller(conn=conn, turns=t),
                lambda t: relaunch.arm_self(str(handoff), conn=conn, turns=t)):
        for session in (None, FakeSession(UNKNOWN)):
            with pytest.raises(target.NotLaunched) as caught:
                act(FakeTurns(session))
            refusals.append((caught.value.code, caught.value.problem, caught.value.hint))
    assert refusals[:2] == refusals[2:]
    assert {code for code, _, _ in refusals} == {"not-launched"}


# -- the command ------------------------------------------------------------------------------


@pytest.fixture
def stood_in(monkeypatch):
    """`previous.of_caller` answering what a test gives it, for the command's own part."""
    def stand(answer):
        def of_caller():
            if isinstance(answer, BaseException):
                raise answer
            return answer
        monkeypatch.setattr(previous, "of_caller", of_caller)
    return stand


def test_the_command_parses_with_and_without_json():
    assert vars(cli.parse(["previous"]))["json"] is False
    assert vars(cli.parse(["previous", "--json"]))["json"] is True
    for argv in (["previous", FIRST], ["previous", "--self"]):
        with pytest.raises(SystemExit) as caught:
            cli.parse(argv)
        assert caught.value.code == codes.USAGE


def test_the_command_prints_the_answer_as_a_line_or_as_json(conn, stood_in, capsys):
    relaunched(conn)
    result = asked(conn, FIRST)
    stood_in(result)
    assert cli.main(["previous"]) == codes.OK
    seen = capsys.readouterr()
    assert (seen.out, seen.err) == (result.lines[0] + "\n", "")
    assert cli.main(["previous", "--json"]) == codes.OK
    assert json.loads(capsys.readouterr().out) == {
        "outcome": "found", "session_id": OLD, "how": "relaunch", "request_id": "old",
        "reason": None, "current_session_id": FIRST}


@pytest.mark.parametrize("record_start, reason", [(True, None), (False, "order-unknown")])
def test_none_is_an_answer_exit_0_in_words_and_a_null_id_in_json(
        conn, stood_in, capsys, record_start, reason):
    launched(conn, "r1", FIRST, record_start=record_start)
    stood_in(asked(conn, FIRST))
    assert cli.main(["previous"]) == codes.OK
    seen = capsys.readouterr()
    assert seen.out.startswith("no previous session: ") and seen.err == ""
    assert cli.main(["previous", "--json"]) == codes.OK
    shown = json.loads(capsys.readouterr().out)
    assert shown["outcome"] == "none" and shown["session_id"] is None
    assert shown["reason"] == reason


def test_the_command_refuses_an_unknown_caller_in_the_self_relaunch_words(stood_in,
                                                                         monkeypatch,
                                                                         capsys):
    refusal = target.NotLaunched()
    stood_in(refusal)
    monkeypatch.setattr(relaunch, "arm_self", lambda *a, **k: (_ for _ in ()).throw(refusal))
    assert cli.main(["previous"]) == codes.REFUSED
    mine = capsys.readouterr()
    assert cli.main(["relaunch", "--self", "--handoff", "h.md"]) == codes.REFUSED
    theirs = capsys.readouterr()
    assert mine.out == theirs.out == ""
    assert mine.err == theirs.err.replace("moxi launcher relaunch:", "moxi launcher previous:")
    assert mine.err.splitlines()[0].endswith("[not-launched]")
