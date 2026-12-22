"""exit-session against fakes of turns and slots: each refusal (logged once the launch is
found, with no run), the run that holds the launch, the quiet read's hold, every result of
the exit and the dialog mapped to a verdict, the dialog outside a slot, one exit-log row
per exit, and the exit log."""

from __future__ import annotations

import json
import os
import sys
import time
from types import SimpleNamespace

import pytest
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S, time_settings, wait_for

from moxi_launcher import exits, first, fork, job, relaunch, store, target

SID = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f"
OTHER = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
SETTINGS = {"relaunch.person_s": 120, "relaunch.dialog_s": 60, "records.keep_days": 90}


def me() -> str:
    ident = proc.identity(os.getpid())
    return f"{ident.pid}@{ident.started:.6f}"


class Result:
    def __init__(self, kind, reason=None):
        self.KIND, self.reason = kind, reason


def facts(*, turn_open=False, number=4, draft=False, stale=False):
    return SimpleNamespace(turn_open=turn_open, turn=None, turn_number=number, draft=draft,
                           stale=stale)


class FakeSession:
    def __init__(self, *, exits=(Result("ran"),), facts_seq=None, capabilities=("exit",),
                 agents=()):
        self.session_id, self.endpoint_pid, self.pid = SID, os.getpid(), os.getppid()
        self.capabilities = frozenset(capabilities)
        self.exits = list(exits)
        self.facts_seq = list(facts_seq or [facts()])
        self.entries = list(agents)
        self.commands, self.closed = [], 0
        self.complete, self.judged = True, True

    def facts(self):
        value = self.facts_seq[0] if len(self.facts_seq) == 1 else self.facts_seq.pop(0)
        if isinstance(value, Exception):
            raise value
        return value

    def agents(self):
        return SimpleNamespace(complete=self.complete, entries=self.entries,
                               judged=self.judged)

    def command(self, name, *, if_turn_number=None):
        self.commands.append((name, if_turn_number))
        result = self.exits[0] if len(self.exits) == 1 else self.exits.pop(0)
        if isinstance(result, BaseException):
            raise result
        return result

    def close(self):
        self.closed += 1


class FakeTurns:
    def __init__(self, session):
        self.session = session

    def find(self, *, session_id=None, pid=None):
        return self.session


class FakeSlots:
    class SlotsError(Exception):
        pass

    class TryAgain(SlotsError):
        pass

    CLAUDE_EXIT_DIALOG = SimpleNamespace(name="CLAUDE_EXIT_DIALOG")

    def __init__(self, *, ok=True, ended=False, screens=("dialog",), answer="ended", why="",
                 pane=None):
        self.ok, self.ended, self.screens = ok, ended, list(screens)
        self.answer, self.why = answer, why
        self.pane = pane or SimpleNamespace(pane_id="%9", pane_in_mode=False,
                                            client_activity=None, pane_activity=None)
        self.calls = []

    def supported(self):
        return SimpleNamespace(ok=self.ok, why="")

    def show(self, slot):
        return SimpleNamespace(state="occupied", hold=None, created=1.0)

    def wait_ended(self, slot, *, pane_id, timeout_s):
        self.calls.append("wait_ended")
        return SimpleNamespace(ended=self.ended, gone=False, dead_status=None)

    def read_screen(self, slot, screens):
        name = self.screens[0] if len(self.screens) == 1 else self.screens.pop(0)
        screen = self.CLAUDE_EXIT_DIALOG if name == "dialog" else None
        if screen is not None:
            self.draw()
        return SimpleNamespace(screen=screen, full=screen is not None, dead=False,
                               why="" if screen is not None else "no dialog")

    def draw(self):
        """The dialog drawing itself; real slots see it as the pane's output."""

    def pane_use(self, slot):
        return self.pane

    def answer_screen(self, slot, screen, wait_s=5):
        self.calls.append(("answer", wait_s))
        return SimpleNamespace(outcome=self.answer, why=self.why, capture=None)

    def job(self, name):
        return None


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        self.now += 1.0
        return self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.fixture
def conn(tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    launched(conn)
    yield conn
    conn.close()


def launched(conn, *, request_id="r1", target_name="slot", session_id=SID, claimed=True,
             harness="claude"):
    store.insert(conn, request_id=request_id, by="ann", harness=harness,
                 target=target_name, cwd="/work", values={"model": "opus"}, argv=["claude"],
                 env={}, posture="operator", session_id=session_id,
                 slot="3" if target_name == "slot" else None)
    store.set_facts(conn, request_id, pane_id="%9")
    if claimed:
        conn.execute("UPDATE launches SET endpoint = ? WHERE request_id = ?",
                     (me(), request_id))


def go(conn, which=SID, *, session=None, slots_api=None, turns=None, **kw):
    clock = Clock()
    kw.setdefault("read_shells", lambda pid: [])
    kw.setdefault("cache", None)
    return exits.exit_session(
        which, conn=conn, turns=turns or FakeTurns(session or FakeSession()),
        slots_api=slots_api if slots_api is not None else FakeSlots(ended=True),
        settings=SETTINGS, caller_env={**os.environ, first.comms_name_env(): "ann"}, clock=clock,
        wall=lambda: 1e9, sleep=clock.sleep, **kw)


def logged(conn):
    return store.exits_log(conn)


# -- exited -------------------------------------------------------------------------------


def test_a_slot_session_exits_through_turns_and_its_pane_ending(conn):
    session, slots_api = FakeSession(), FakeSlots(ended=True)
    result = go(conn, session=session, slots_api=slots_api)
    assert result.exit_code == 0 and result.data["outcome"] == "exited"
    assert session.commands == [("exit", 4)]
    run = result.run
    assert (run.kind, run.mode, run.state, run.outcome) == ("exit", "verb", "ended", "exited")
    assert run.turn_number == 4 and run.actor == "ann" and run.slot == "3"
    assert run.job == f"proc:{me()}"
    [row] = logged(conn)
    assert (row.run_id, row.verdict, row.slot, row.pane_id) == (run.run_id, "exited", "3",
                                                                "%9")
    kinds = [e.kind for e in store.run_events(conn, run.run_id)]
    assert kinds[:3] == ["exit", "exit-result", "pane-ended"] and kinds[-1] == "ended"


def test_a_child_sessions_exit_revokes_its_granted_sender(conn, monkeypatch):
    from moxi_launcher import firing

    launched(conn)
    conn.execute("UPDATE launches SET child_of = 'parent-sid', child = 'sub' "
                 "WHERE request_id = 'r1'")
    conn.commit()
    revoked = []
    monkeypatch.setattr(firing, "revoke_grant",
                        lambda row, turns=None: revoked.append(row.request_id))
    result = go(conn)
    assert result.data["outcome"] == "exited" and revoked == ["r1"]


def test_a_child_exit_ends_a_session_while_its_turn_runs(conn):
    conn.execute("UPDATE launches SET child_of = 'parent-sid', child = 'sub' "
                 "WHERE request_id = 'r1'")
    conn.commit()
    session = FakeSession(facts_seq=[facts(turn_open=True)])
    result = go(conn, session=session, mode="child")
    assert result.data["outcome"] == "exited"
    assert session.commands == [("exit", None)]
    assert session.facts_seq == [facts(turn_open=True)]


def test_a_plain_sessions_exit_revokes_nothing(conn, monkeypatch):
    from moxi_launcher import firing

    launched(conn)
    revoked = []
    monkeypatch.setattr(firing, "revoke_grant",
                        lambda row, turns=None: revoked.append(row.request_id))
    assert go(conn).data["outcome"] == "exited" and revoked == []


def test_a_launch_is_exited_by_its_request_id(conn):
    session, slots_api = FakeSession(), FakeSlots(ended=True)
    result = go(conn, "r1", session=session, slots_api=slots_api)
    assert result.exit_code == 0 and result.data["outcome"] == "exited"
    [row] = logged(conn)
    assert row.session_id == SID


def test_the_exit_dialog_is_answered_after_two_full_reads(conn):
    slots_api = FakeSlots(ended=False, answer="ended")
    result = go(conn, session=FakeSession(exits=(Result("failed", "not-exited"),)),
                slots_api=slots_api)
    assert result.data["outcome"] == "exited"
    assert ("answer", 0) in slots_api.calls


class DrawingSlots(FakeSlots):
    """Slots whose pane's activity moves to the job's wall time (1e9) each time the exit
    dialog draws; `then` changes the pane the first time it draws."""

    def __init__(self, then=None, **kw):
        super().__init__(**kw)
        self.then = then

    def draw(self):
        if self.then is not None:
            self.pane, self.then = self.then, None
        self.pane.pane_activity = 1e9


def test_the_dialog_drawing_itself_is_not_a_person(conn):
    slots_api = DrawingSlots()
    result = go(conn, session=FakeSession(exits=(Result("failed", "not-exited"),)),
                slots_api=slots_api)
    assert result.data["outcome"] == "exited" and ("answer", 0) in slots_api.calls


@pytest.mark.parametrize("then", [
    SimpleNamespace(pane_id="%9", pane_in_mode=True, client_activity=None,
                    pane_activity=None),
    SimpleNamespace(pane_id="%9", pane_in_mode=False, client_activity=1e9 - 5,
                    pane_activity=None),
], ids=["copy-mode", "client"])
def test_copy_mode_or_a_client_at_the_dialog_still_holds(conn, then):
    slots_api = DrawingSlots(then=then)
    result = go(conn, slots_api=slots_api)
    assert result.data["outcome"] == "at-dialog" and result.run.word == "person"
    assert ("answer", 0) not in slots_api.calls


def test_output_before_the_exit_is_not_a_person_at_the_dialog(conn):
    # The job's wall reads 1e9 throughout: the status line drew 5 s before the exit.
    pane = SimpleNamespace(pane_id="%9", pane_in_mode=False, client_activity=None,
                           pane_activity=1e9 - 5)
    slots_api = FakeSlots(pane=pane)
    result = go(conn, slots_api=slots_api)
    assert result.data["outcome"] == "exited" and ("answer", 0) in slots_api.calls


@pytest.mark.parametrize("answer", ["ended-without-screen"])
def test_an_answer_that_ended_the_pane_is_an_exit(conn, answer):
    assert go(conn, slots_api=FakeSlots(answer=answer)).data["outcome"] == "exited"


# -- held -----------------------------------------------------------------------------------


@pytest.mark.parametrize("session, word", [
    (FakeSession(facts_seq=[facts(turn_open=True)]), "turn"),
    (FakeSession(facts_seq=[facts(draft=True)]), "draft"),
    (FakeSession(agents=[SimpleNamespace(kind="subagent", state="running", final=False)]),
     "subagents"),
    (FakeSession(facts_seq=[RuntimeError("no answer")]), "unreadable"),
])
def test_a_session_not_quiet_is_held_and_not_asked_to_exit(conn, session, word):
    result = go(conn, session=session)
    assert result.exit_code == 75 and result.data["outcome"] == "held"
    assert result.run.word == word and session.commands == []
    [row] = logged(conn)
    assert (row.verdict, row.word) == ("held", word)


OWNER = "send this, with its session or run id, to the launcher's owner"
NO_MESSAGE = "Don't message the session or end its shells: either wakes it"


@pytest.mark.parametrize("state, complete, judged, case, step", [
    ("running", True, True, None,
     "run the exit again once they finish, or after the stale time each one names. "
     + NO_MESSAGE),
    ("running", False, True, relaunch.quiet.INCOMPLETE,
     f"run the exit again in a moment; if it repeats, {OWNER}. {NO_MESSAGE}"),
    ("waiting", True, False, relaunch.quiet.UNJUDGED,
     f"turns could not judge these waiting subagents, so trying again won't help: "
     f"{OWNER}. Don't wake the session or ask anyone to"),
])
def test_an_exit_held_by_subagents_names_the_relaunchs_step_for_the_same_list(
        conn, state, complete, judged, case, step):
    session = FakeSession(agents=[SimpleNamespace(kind="subagent", state=state,
                                                  final=False, description="build")])
    session.complete, session.judged = complete, judged
    relaunch_step = relaunch.held_next(relaunch.quiet.Hold("subagents", "x", case))
    assert step == relaunch_step.replace("run the relaunch", "run the exit")
    for result in (go(conn, session=session, dry_run=True), go(conn, session=session)):
        [line] = result.lines
        assert result.exit_code == 75 and result.data["word"] == "subagents"
        assert line.endswith(f". Next: {step}") and result.data["next"] == step
        said = line.lower()
        assert said.count("don't message") + said.count("don't wake") == 1


def test_an_exit_held_by_a_turn_names_no_step(conn):
    result = go(conn, session=FakeSession(facts_seq=[facts(turn_open=True)]))
    assert "Next:" not in result.lines[0] and "next" not in result.data


def test_a_person_at_the_pane_holds(conn):
    pane = SimpleNamespace(pane_id="%9", pane_in_mode=True, client_activity=None,
                           pane_activity=None)
    result = go(conn, slots_api=FakeSlots(pane=pane))
    assert (result.data["outcome"], result.run.word) == ("held", "person")


def mark_callers_child(conn):
    conn.execute("UPDATE launches SET child = 'chat-recall' WHERE request_id = 'r1'")
    conn.commit()


def test_recent_client_activity_does_not_hold_a_callers_child(conn):
    mark_callers_child(conn)
    pane = SimpleNamespace(pane_id="%9", pane_in_mode=False,
                           client_activity=time.time() - 5, pane_activity=None)
    result = go(conn, slots_api=FakeSlots(ended=True, pane=pane))
    assert result.data["outcome"] == "exited"


def test_an_open_turn_still_holds_a_callers_child(conn):
    mark_callers_child(conn)
    session = FakeSession(facts_seq=[facts(turn_open=True)])
    result = go(conn, session=session)
    assert (result.data["outcome"], result.run.word) == ("held", "turn")
    assert session.commands == []


@pytest.mark.parametrize("reason", ["busy-turn", "draft", "busy-agents", "stale-turn",
                                    "rate", "in-flight", "loading"])
def test_a_refusal_of_the_exit_that_clears_by_itself_is_held(conn, reason):
    result = go(conn, session=FakeSession(exits=(Result("refused", reason),)))
    assert result.exit_code == 75 and (result.data["outcome"], result.run.word) == (
        "held", reason)
    assert logged(conn)[0].verdict == "held"


# -- not exited, at the dialog --------------------------------------------------------------


@pytest.mark.parametrize("reason", ["not-allowed", "unsupported"])
def test_a_terminal_refusal_of_the_exit_is_not_exited(conn, reason):
    result = go(conn, session=FakeSession(exits=(Result("refused", reason),)))
    assert result.exit_code == 1 and (result.data["outcome"], result.run.word) == (
        "not-exited", reason)


@pytest.mark.parametrize("answer, word", [("mismatch", "mismatch"),
                                          ("not-ended", "not-ended"),
                                          ("gone", "gone"), ("no-pane", "no-pane")])
def test_an_answer_that_did_not_end_the_pane_is_not_exited(conn, answer, word):
    result = go(conn, slots_api=FakeSlots(answer=answer, why="the screen changed"))
    assert result.exit_code == 1 and result.data["outcome"] == "not-exited"
    assert result.run.word == word
    assert logged(conn)[0].verdict == "not-exited"


def test_no_dialog_and_no_end_by_the_bound_is_not_exited(conn):
    result = go(conn, slots_api=FakeSlots(screens=("none",)))
    assert (result.data["outcome"], result.run.word) == ("not-exited", "no-dialog")


@pytest.mark.parametrize("seq, word", [
    ([facts(), facts(turn_open=True)], "turn"),
    ([facts(), facts(number=5)], "turn"),
])
def test_a_check_that_fails_at_the_dialog_leaves_it_for_a_person(conn, seq, word):
    slots_api = FakeSlots()
    result = go(conn, session=FakeSession(facts_seq=seq), slots_api=slots_api)
    assert result.exit_code == 1 and result.data["outcome"] == "at-dialog"
    assert result.run.word == word
    assert not [c for c in slots_api.calls if c != "wait_ended"]
    assert logged(conn)[0].verdict == "at-dialog"


@pytest.mark.parametrize("harness_result", [Result("failed", "not-exited"),
                                            Result("refused", "gone"),
                                            RuntimeError("endpoint gone")])
def test_outside_a_slot_an_exit_turns_did_not_see_through_is_at_the_dialog(
        tmp_path, harness_result):
    conn = store.connect(tmp_path / "launcher.db")
    launched(conn, target_name="terminal")
    try:
        slots_api = FakeSlots()
        result = go(conn, session=FakeSession(exits=(harness_result,)),
                    slots_api=slots_api)
        assert result.exit_code == 1 and result.data["outcome"] == "at-dialog"
        assert "a person answers it" in result.run.detail
        assert slots_api.calls == []
        assert logged(conn)[0].verdict == "at-dialog"
    finally:
        conn.close()


def test_outside_a_slot_an_exit_turns_saw_through_is_exited(tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    launched(conn, target_name="terminal")
    try:
        assert go(conn).data["outcome"] == "exited"
    finally:
        conn.close()


def test_a_slot_launch_where_slots_does_not_run_is_treated_as_outside_a_slot(conn):
    slots_api = FakeSlots(ok=False)
    result = go(conn, session=FakeSession(exits=(Result("failed", "not-exited"),)),
                slots_api=slots_api)
    assert result.data["outcome"] == "at-dialog" and slots_api.calls == []


def test_a_fault_ends_the_run_and_logs_it_not_exited(conn):
    class Broken(FakeSlots):
        def wait_ended(self, slot, *, pane_id, timeout_s):
            raise ZeroDivisionError("bug")

    result = go(conn, slots_api=Broken())
    assert result.exit_code == 1 and result.run.outcome == "error"
    assert result.data["outcome"] == "not-exited"
    [row] = logged(conn)
    assert (row.verdict, row.word) == ("not-exited", "ZeroDivisionError")


def test_a_ctrl_c_ends_the_run_logs_it_and_goes_on(conn):
    with pytest.raises(KeyboardInterrupt):
        go(conn, session=FakeSession(exits=(KeyboardInterrupt(),)))
    [run] = store.runs(conn)
    assert (run.state, run.outcome) == ("ended", "error")
    assert logged(conn)[0].verdict == "not-exited"


# -- refused --------------------------------------------------------------------------------


def test_a_session_no_launch_holds_is_not_launched_and_logged_nowhere(conn):
    with pytest.raises(target.NotLaunched):
        go(conn, OTHER)
    assert logged(conn) == [] and store.runs(conn) == []


def test_a_launch_with_no_session_id_is_refused_by_its_request_id(conn):
    launched(conn, request_id="r2", target_name="headless", session_id=None,
             claimed=False, harness="codex")
    with pytest.raises(exits.Refused) as caught:
        go(conn, "r2")
    assert caught.value.code == "no-session-id"
    [row] = [one for one in logged(conn) if one.request_id == "r2"]
    assert (row.verdict, row.word) == ("refused", "no-session-id")


def test_an_unclaimed_launch_is_refused_and_logged_without_a_run(tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    launched(conn, claimed=False)
    try:
        with pytest.raises(target.Unclaimed):
            go(conn)
        [row] = logged(conn)
        assert (row.verdict, row.word, row.run_id) == ("refused", "unclaimed", None)
        assert store.runs(conn) == []
    finally:
        conn.close()


def test_a_session_not_live_is_refused(conn):
    with pytest.raises(exits.Refused) as caught:
        go(conn, turns=SimpleNamespace(find=lambda **kw: None))
    assert caught.value.code == "not-live" and caught.value.exit_code == 3
    assert [(r.verdict, r.word) for r in logged(conn)] == [("refused", "not-live")]


def test_a_harness_that_offers_no_exit_is_refused(conn):
    session = FakeSession(capabilities=("compact",))
    with pytest.raises(exits.Refused) as caught:
        go(conn, session=session)
    assert caught.value.code == "no-exit" and session.commands == []
    assert logged(conn)[0].word == "no-exit"


def test_an_exit_line_of_a_launch_with_no_session_id_names_the_launch_alone():
    row = store.ExitRow(1, "2026-01-01T00:00:00Z", None, "r1", "", "exited",
                        "ended", "its process tree was ended", "3", None)
    line = exits.exit_line(row)
    assert " launch r1" in line and "session ," not in line


# -- Codex under the host ---------------------------------------------------------------


def _host(tmp_path, *, ignores_term=False):
    """A process standing in for turns' Codex host, a launch log whose Codex launch its
    turns claim names, and a session it serves."""
    import subprocess
    import sys

    code = ("import signal, sys, time\n"
            + ("signal.signal(signal.SIGTERM, signal.SIG_IGN)\n" if ignores_term else "")
            + "print('ready', flush=True)\ntime.sleep(60)\n")
    child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
    assert child.stdout.readline().rstrip() == b"ready"
    ident = proc.identity(child.pid)
    conn = store.connect(tmp_path / "launcher.db")
    store.insert(conn, request_id="r1", by="ann", harness="codex", target="slot",
                 cwd="/work", values={"model": "gpt", "mode": "host"}, argv=["host"],
                 env={}, posture="operator", session_id=None, slot="3")
    store.learn_session(conn, "r1", SID, "startup")
    conn.execute("UPDATE launches SET endpoint = ? WHERE request_id = 'r1'",
                 (f"{ident.pid}@{ident.started:.6f}",))
    session = FakeSession(capabilities=("compact",))
    session.endpoint_pid = session.pid = child.pid
    return child, conn, session


def test_a_quiet_codex_session_exits_by_its_host_stopping(tmp_path):
    child, conn, session = _host(tmp_path)
    slots_api = FakeSlots()
    try:
        result = exits.exit_session(
            SID, conn=conn, turns=FakeTurns(session), slots_api=slots_api,
            settings=SETTINGS, caller_env=dict(os.environ))
        assert result.exit_code == 0 and result.data["outcome"] == "exited"
        assert child.wait(PROC_WAIT_S) is not None and session.commands == []
        assert slots_api.calls == []                  # no dialog: the pane ends with it
        [row] = logged(conn)
        assert row.verdict == "exited" and "Codex host was stopped" in row.detail
    finally:
        child.kill()
        child.wait()
        conn.close()


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows: SIGTERM is TerminateProcess, which no host can ignore")
def test_a_codex_host_still_running_at_the_bound_is_not_exited(tmp_path):
    child, conn, session = _host(tmp_path, ignores_term=True)
    try:
        result = go(conn, session=session)
        assert result.data["outcome"] == "not-exited" and child.poll() is None
        assert logged(conn)[0].word == "still-running"
    finally:
        child.kill()
        child.wait()
        conn.close()


def test_a_codex_session_not_quiet_is_held_and_its_host_left(tmp_path):
    child, conn, session = _host(tmp_path)
    session.facts_seq = [facts(turn_open=True)]
    try:
        assert go(conn, session=session).data["outcome"] == "held"
        assert child.poll() is None
    finally:
        child.kill()
        child.wait()
        conn.close()


def test_a_dry_run_says_it_would_stop_the_codex_host(tmp_path):
    child, conn, session = _host(tmp_path)
    try:
        result = go(conn, session=session, dry_run=True)
        assert result.lines == (f"would exit session {SID} by stopping its Codex host",)
        assert child.poll() is None and logged(conn) == []
    finally:
        child.kill()
        child.wait()
        conn.close()


def test_a_codex_launch_without_the_host_offers_no_exit():
    row = store.LaunchRow(**{**dict.fromkeys(store.COLUMNS), "request_id": "r1",
                             "harness": "codex", "values_json": '{"mode": "interactive"}',
                             "endpoint": me()})
    assert exits.codex_host(row) is None


def test_an_exit_loses_at_insert_to_an_open_run_whose_job_lives(conn):
    other = store.insert_run(conn, kind="keep-warm", mode="ask", request_id="r1",
                             session_id=SID, by="cache", job=f"proc:{me()}")
    session = FakeSession()
    with pytest.raises(store.RunOpen):
        go(conn, session=session)
    assert session.commands == []
    assert [(r.verdict, r.word, r.run_id) for r in logged(conn)] == [
        ("refused", "run-open", None)]
    assert store.get_run(conn, other.run_id).open


def test_an_exit_loses_to_an_open_run_past_its_grace_whose_job_lives(conn):
    other = store.insert_run(conn, kind="keep-warm", mode="ask", request_id="r1",
                             session_id=SID, by="cache", job=f"proc:{me()}",
                             at="2026-01-01T00:00:00.000000Z")
    session = FakeSession()
    with pytest.raises(store.RunOpen):
        go(conn, session=session)
    assert session.commands == [] and store.get_run(conn, other.run_id).open


def test_a_run_ended_under_the_exit_before_it_acts_exits_nothing(conn, monkeypatch):
    advance = store.advance_run

    def then_ended_under(conn_, run_id, state, **kw):
        moved = advance(conn_, run_id, state, **kw)
        if "turn_number" in kw:
            store.end_run(conn_, run_id, "error", word="job-gone")
        return moved

    monkeypatch.setattr(store, "advance_run", then_ended_under)
    session = FakeSession()
    result = go(conn, session=session)
    assert session.commands == []
    assert result.data["outcome"] == "not-exited" and result.run.word == "job-gone"


def test_an_exits_run_makes_every_other_act_lose_at_insert(conn):
    """While an exit runs, a keep-warm ask, an expiry clear or a relaunch arm can't start."""
    seen = {}

    class Watching(FakeSession):
        def command(self, name, *, if_turn_number=None):
            for kind, mode in (("keep-warm", "ask"), ("clear", "expiry"),
                               ("relaunch", "self")):
                try:
                    store.insert_run(conn, kind=kind, mode=mode, request_id="r1",
                                     session_id=SID, by="x", job="proc:1@1.0",
                                     gone=lambda j: True)
                except store.RunOpen as exc:
                    seen[kind] = exc.run.kind
            return super().command(name, if_turn_number=if_turn_number)

    assert go(conn, session=Watching()).data["outcome"] == "exited"
    assert seen == {"keep-warm": "exit", "clear": "exit", "relaunch": "exit"}


def test_an_open_run_whose_job_is_gone_is_ended_and_the_exit_goes_on(conn):
    stale = store.insert_run(conn, kind="keep-warm", mode="ask", request_id="r1",
                             session_id=SID, by="cache", job="proc:999999@1.0",
                             at="2026-01-01T00:00:00.000000Z")
    assert go(conn).data["outcome"] == "exited"
    assert store.get_run(conn, stale.run_id).outcome == "error"


def test_a_dry_run_reads_and_writes_nothing(conn):
    session = FakeSession()
    result = go(conn, session=session, dry_run=True)
    assert result.exit_code == 0 and result.data["outcome"] == "dry-run"
    assert "exit dialog in slot 3" in result.lines[0]
    assert session.commands == [] and store.runs(conn) == [] and logged(conn) == []


def test_a_dry_run_says_what_holds_and_writes_nothing(conn):
    result = go(conn, session=FakeSession(facts_seq=[facts(turn_open=True)]), dry_run=True)
    assert result.exit_code == 75 and result.data["word"] == "turn"
    assert store.runs(conn) == [] and logged(conn) == []


def test_a_dry_run_refusal_is_logged_nowhere(conn):
    with pytest.raises(exits.Refused):
        go(conn, turns=SimpleNamespace(find=lambda **kw: None), dry_run=True)
    assert logged(conn) == []


def test_the_newest_id_after_a_clear_is_the_one_exited(conn):
    store.learn_session(conn, "r1", OTHER, "clear")
    seen = []

    class Turns(FakeTurns):
        def find(self, *, session_id=None, pid=None):
            seen.append(session_id)
            return self.session

    result = go(conn, SID, turns=Turns(FakeSession()))
    assert seen == [OTHER] and result.run.session_id == OTHER
    assert logged(conn)[0].session_id == OTHER


# -- background shells ------------------------------------------------------------------------
# Exit-session holds while a background shell or Monitor runs, unless the session has
# been idle an hour; only then does it answer the exit dialog with "Exit and stop tasks".


def idle(age_s):
    return SimpleNamespace(read=lambda harness, session_id, **kw: SimpleNamespace(
        kind="cold", age_s=age_s))


@pytest.mark.parametrize("cache", [idle(600), None], ids=["idle-10-minutes", "no-cache"])
def test_background_shells_hold_an_exit_until_the_session_is_idle_an_hour(conn, cache):
    session, slots_api = FakeSession(), FakeSlots(ended=True)
    result = go(conn, session=session, slots_api=slots_api, cache=cache,
                read_shells=lambda pid: [4101, 4102])
    assert result.exit_code == 75 and result.data["word"] == "shells"
    assert "2 background shells or Monitors run (pid 4101, 4102)" in result.data["detail"]
    assert session.commands == [] and slots_api.calls == []
    [row] = logged(conn)
    assert (row.verdict, row.word) == ("held", "shells")


def test_background_shells_of_a_session_idle_an_hour_stop_at_the_exit_dialog(conn):
    seen = []
    session, slots_api = FakeSession(exits=(Result("failed", "not-exited"),)), \
        FakeSlots(ended=False, answer="ended")
    result = go(conn, session=session, slots_api=slots_api, cache=idle(3600),
                read_shells=lambda pid: seen.append(pid) or [4101])
    assert result.data["outcome"] == "exited" and seen == [session.pid]
    assert session.commands == [("exit", 4)] and ("answer", 0) in slots_api.calls
    [shells] = [e for e in store.run_events(conn, result.run.run_id) if e.kind == "shells"]
    assert shells.detail == {"pids": [4101], "idle_s": 3600.0}


def test_shells_that_cant_be_read_hold_the_exit(conn):
    def broken(pid):
        raise OSError("no such process")
    session = FakeSession()
    result = go(conn, session=session, read_shells=broken)
    assert result.data["word"] == "unreadable" and session.commands == []
    assert "background shells can't be read: no such process" in result.data["detail"]


def test_a_dry_run_says_shells_hold_or_would_be_stopped(conn):
    held = go(conn, dry_run=True, cache=idle(60), read_shells=lambda pid: [4101])
    assert held.exit_code == 75 and held.data["word"] == "shells"
    cold = go(conn, dry_run=True, cache=idle(4000), read_shells=lambda pid: [4101])
    assert cold.exit_code == 0 and cold.data["shells"] == [4101]
    assert cold.lines[0].endswith("stopping its 1 background shell or Monitor (idle an hour "
                                  "or more)")
    assert store.runs(conn) == [] and logged(conn) == []


def test_a_tool_shell_is_one_that_sources_a_claude_shell_snapshot():
    snapshot = "source /home/u/.claude/shell-snapshots/snapshot-bash-1-x.sh 2>/dev/null"
    assert exits.is_tool_shell(["/bin/bash", "-c", snapshot + " && sleep 60"])
    assert exits.is_tool_shell(["/bin/zsh", "-c", snapshot])
    assert not exits.is_tool_shell(["/bin/bash", "-c", "sleep 60"])
    assert not exits.is_tool_shell(["python", "-m", "moxi_turns"])


def test_background_shells_reads_the_children_of_the_process(tmp_path):
    import subprocess
    import sys
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert exits.background_shells(os.getpid()) == []
    finally:
        child.kill()
        child.wait()
    with pytest.raises(OSError):
        exits.background_shells(2 ** 22 + 17)


@pytest.mark.skipif(sys.platform == "win32", reason="a POSIX shell stands in for the tool's")
def test_background_shells_finds_a_child_that_sources_a_shell_snapshot(tmp_path):
    import subprocess
    snapshot = tmp_path / "shell-snapshots" / "snapshot-sh-1-x.sh"
    snapshot.parent.mkdir()
    snapshot.write_text(":\n")
    # `read` is the shell's own: it waits on stdin with no child of its own.
    child = subprocess.Popen(["/bin/sh", "-c", f"source {snapshot}; read x"],
                             stdin=subprocess.PIPE)
    try:
        wait_for(lambda: exits.background_shells(os.getpid()) == [child.pid], PROC_WAIT_S,
                 what="the shell child to be read as a tool shell")
    finally:
        child.kill()
        child.wait(PROC_WAIT_S)
        child.stdin.close()
    assert exits.background_shells(os.getpid()) == []


def _stand_in_children(monkeypatch, children, argvs):
    me = proc.ProcId(4242, 1000.0)
    monkeypatch.setattr(proc, "identity", lambda pid: me if pid == me.pid else None)
    monkeypatch.setattr(proc, "children",
                        lambda found: children if found == me else pytest.fail(found))
    monkeypatch.setattr(proc, "cmdline", argvs.get)
    return me.pid


def test_background_shells_keeps_the_childrens_order_and_skips_an_unread_command_line(
        monkeypatch):
    shell = ["/bin/bash", "-c", "source /home/you/.claude/shell-snapshots/s.sh && sleep 9"]
    pid = _stand_in_children(
        monkeypatch, [proc.ProcId(9, 1001.0), proc.ProcId(7, 1002.0),
                      proc.ProcId(8, 1003.0), proc.ProcId(6, 1004.0)],
        {9: shell, 7: ["python", "-m", "moxi_turns"], 6: shell})
    assert exits.background_shells(pid) == [9, 6]


def test_background_shells_raises_when_the_children_give_no_answer(monkeypatch):
    pid = _stand_in_children(monkeypatch, None, {})
    with pytest.raises(OSError, match="can't be read"):
        exits.background_shells(pid)
    with pytest.raises(OSError, match="can't be read"):
        exits.background_shells(pid + 1)  # no such process: identity gives None


# -- the exit log ---------------------------------------------------------------------------


def test_the_exit_log_lists_every_verdict_newest_first(conn):
    time_settings("Asia/Kolkata", "12-hour")
    store.add_exit(conn, request_id="r1", session_id=SID, verdict="refused", word="changed",
                   detail="another endpoint", at="2026-10-01T00:00:00.000000Z")
    store.add_exit(conn, request_id="r1", session_id=SID, verdict="exited", slot="3",
                   at="2026-10-02T00:00:00.000000Z")
    result = exits.exits(conn=conn)
    assert result.exit_code == 0
    assert result.lines[0].startswith("2026-10-02 5:30:00 AM exited session")
    assert "refused (changed)" in result.lines[1] and "another endpoint" in result.lines[1]
    assert [e["verdict"] for e in result.data["exits"]] == ["exited", "refused"]
    assert len(exits.exits(conn=conn, limit=1).data["exits"]) == 1
    before = exits.exits(conn=conn, before="2026-10-02T00:00:00Z").data["exits"]
    assert [e["verdict"] for e in before] == ["refused"]


def test_an_empty_exit_log(conn):
    assert exits.exits(conn=conn).lines == ("no exits",)


def test_an_exit_row_takes_only_a_verdict(conn):
    with pytest.raises(ValueError):
        store.add_exit(conn, request_id="r1", session_id=SID, verdict="maybe")


def test_retention_ages_out_exits_with_their_runs_and_those_with_none(conn):
    old = "2026-01-01T00:00:00.000000Z"
    run = store.insert_run(conn, kind="exit", mode="verb", request_id="r1", session_id=SID,
                           by="ann", job="proc:1", at=old)
    store.end_run(conn, run.run_id, "exited", at=old)
    store.add_exit(conn, run_id=run.run_id, request_id="r1", session_id=SID,
                   verdict="exited", at=old)
    store.add_exit(conn, request_id="r1", session_id=SID, verdict="refused", at=old)
    store.add_exit(conn, request_id="r1", session_id=SID, verdict="refused")
    gone = store.prune(conn, 90, at="2026-10-31T00:00:00.000000Z")
    assert gone["exits"] == 2 and gone["runs"] == 1
    assert [r.verdict for r in logged(conn)] == ["refused"]


def test_the_exit_run_is_a_relaunch_job_whose_outcomes_are_verdicts():
    assert issubclass(exits.ExitRun, job.RelaunchJob)
    assert set(exits.EXIT_CODES) == set(store.VERDICTS)


def test_an_exit_to_a_gone_endpoint_keeps_the_target_its_caller_found(conn, monkeypatch):
    # `claude` runs and a new endpoint has claimed the session, but the verb's caller owns
    # and closes the target it found, so the exit goes on to the pane with it. The run's
    # own turns, were it to look the session up again, are the same fake.
    ident = proc.identity(os.getpid())
    store.set_facts(conn, "r1", pid=ident.pid, pid_started=ident.started)
    old, new = FakeSession(exits=(Result("refused", "gone"),)), FakeSession()
    new.endpoint_pid = os.getppid()
    finds = []

    def find(**kw):
        finds.append(kw)
        if len(finds) == 1:
            return old
        parent = proc.identity(os.getppid())
        conn.execute("UPDATE launches SET endpoint = ? WHERE request_id = 'r1'",
                     (f"{parent.pid}@{parent.started:.6f}",))
        return new

    turns = SimpleNamespace(find=find)
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: turns)
    result = go(conn, turns=turns)
    assert result.data["outcome"] == "exited" and len(finds) == 1
    assert old.commands == [("exit", 4)] and new.commands == [] and old.closed == 1
    kinds = [e.kind for e in store.run_events(conn, result.run.run_id)]
    assert "moved" not in kinds and "pane-ended" in kinds


# -- park's exit ------------------------------------------------------------------------------


def park_go(conn, **kw):
    """`go` as park's exit: mode `park`, waiting for quiet up to 30 s on the fake clock."""
    return go(conn, mode="park", deadline=30.0, **kw)


ACTIVE = dict(pane_id="%9", pane_in_mode=False, client_activity=1e9 - 5,
              pane_activity=1e9 - 5)


def test_parks_exit_waits_for_an_open_turn_to_end(conn):
    session = FakeSession(facts_seq=[facts(turn_open=True), facts(turn_open=True), facts()])
    result = park_go(conn, session=session)
    assert result.data["outcome"] == "exited" and session.commands == [("exit", 4)]
    assert result.run.mode == "park"
    waits = [e.detail["word"] for e in store.run_events(conn, result.run.run_id)
             if e.kind == "wait"]
    assert waits == ["turn"]


def test_parks_exit_ignores_a_clients_activity_that_holds_exit_session(conn):
    # The quiet read takes the time from the clock, not the job's wall.
    now = time.time()
    pane = SimpleNamespace(**{**ACTIVE, "client_activity": now - 5, "pane_activity": now - 5})
    held = go(conn, slots_api=FakeSlots(ended=True, pane=pane))
    assert (held.data["outcome"], held.run.word) == ("held", "person")
    parked = park_go(conn, slots_api=FakeSlots(ended=True, pane=pane))
    assert parked.data["outcome"] == "exited"


@pytest.mark.parametrize("cache", [idle(60), None], ids=["idle-a-minute", "no-cache"])
def test_parks_exit_does_not_wait_on_background_shells_that_hold_exit_session(conn, cache):
    held = go(conn, cache=cache, read_shells=lambda pid: [4101])
    assert (held.data["outcome"], held.run.word) == ("held", "shells")
    seen, session = [], FakeSession(exits=(Result("failed", "not-exited"),))
    slots_api = FakeSlots(ended=False, answer="ended")
    parked = park_go(conn, session=session, slots_api=slots_api, cache=cache,
                     read_shells=lambda pid: seen.append(pid) or [4101])
    assert parked.data["outcome"] == "exited" and seen == []
    assert session.commands == [("exit", 4)] and ("answer", 0) in slots_api.calls
    kinds = [e.kind for e in store.run_events(conn, parked.run.run_id)]
    assert "wait" not in kinds and "shells" not in kinds


def test_parks_dry_run_does_not_count_background_shells(conn):
    held = go(conn, dry_run=True, cache=idle(60), read_shells=lambda pid: [4101])
    assert held.exit_code == 75 and held.data["word"] == "shells"
    parked = park_go(conn, dry_run=True, cache=idle(60), read_shells=lambda pid: [4101])
    assert parked.exit_code == 0 and parked.data["shells"] == []
    assert parked.lines == (f"would exit session {SID} through its exit dialog in slot 3",)
    assert store.runs(conn) == [] and logged(conn) == []


def test_parks_exit_ignores_a_client_at_the_dialog(conn):
    client = SimpleNamespace(**{**ACTIVE, "pane_activity": None})
    slots_api = DrawingSlots(then=client)
    result = park_go(conn, slots_api=slots_api,
                     session=FakeSession(exits=(Result("failed", "not-exited"),)))
    assert result.data["outcome"] == "exited" and ("answer", 0) in slots_api.calls


def test_copy_mode_at_the_dialog_still_holds_parks_exit(conn):
    copy = SimpleNamespace(pane_id="%9", pane_in_mode=True, client_activity=None,
                           pane_activity=None)
    slots_api = DrawingSlots(then=copy)
    result = park_go(conn, slots_api=slots_api)
    assert result.data["outcome"] == "at-dialog" and result.run.word == "person"
    assert ("answer", 0) not in slots_api.calls


@pytest.mark.parametrize("session, pane, word", [
    (FakeSession(facts_seq=[facts(draft=True)]), None, "draft"),
    (FakeSession(), SimpleNamespace(pane_id="%9", pane_in_mode=True, client_activity=None,
                                    pane_activity=None), "person"),
], ids=["draft", "copy-mode"])
def test_parks_exit_still_held_when_its_wait_runs_out(conn, session, pane, word):
    result = park_go(conn, session=session, slots_api=FakeSlots(ended=True, pane=pane))
    assert (result.data["outcome"], result.run.word) == ("held", word)
    assert session.commands == []
    [row] = logged(conn)
    assert row.verdict == "held"


def test_parks_exit_goes_back_to_its_wait_on_a_refusal_that_clears(conn):
    session = FakeSession(exits=(Result("refused", "busy-turn"), Result("ran")))
    result = park_go(conn, session=session)
    assert result.data["outcome"] == "exited" and len(session.commands) == 2


def test_parks_exit_tries_again_a_launch_another_run_holds(conn):
    other = store.insert_run(conn, kind="relaunch", mode="self", request_id="r1",
                             session_id=SID, by="ann", state="waiting",
                             job=exits.own_job())
    clock = Clock()

    def sleep(seconds):
        clock.sleep(seconds)
        store.end_run(conn, other.run_id, "expired")

    result = exits.park_exit(
        SID, deadline=30.0, conn=conn, turns=FakeTurns(FakeSession()),
        slots_api=FakeSlots(ended=True), settings=SETTINGS, caller_env=dict(os.environ),
        clock=clock, wall=lambda: 1e9, sleep=sleep)
    assert result.data["outcome"] == "exited"
    assert [r.verdict for r in reversed(logged(conn))] == ["refused", "exited"]


def test_parks_exit_gives_up_on_a_launch_another_run_holds_past_its_wait(conn):
    store.insert_run(conn, kind="relaunch", mode="self", request_id="r1", session_id=SID,
                     by="ann", state="waiting", job=exits.own_job())
    clock = Clock()
    with pytest.raises(store.RunOpen):
        exits.park_exit(SID, deadline=10.0, conn=conn, turns=FakeTurns(FakeSession()),
                        slots_api=FakeSlots(ended=True), settings=SETTINGS,
                        caller_env=dict(os.environ), clock=clock, wall=lambda: 1e9,
                        sleep=clock.sleep)
    assert {r.verdict for r in logged(conn)} == {"refused"}
