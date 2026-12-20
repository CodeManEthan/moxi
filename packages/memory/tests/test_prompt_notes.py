"""The prompt-note switch, listener record, retention and status summary."""

from contextlib import contextmanager
import os
import sys
import time
from types import SimpleNamespace

import moxi_turns as turns
import pytest
from moxi.paths import Layout

from moxi_memory import cli, index, listener, listeners, state, status, table, weigh


def write_config(text):
    path = Layout("memory").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def event(*, sid="s1", text="the capybara queue", own=True, delivery_by=None, env=None):
    return turns.SessionEvent("prompt", "claude", sid, text=text, own=own,
                              delivery_by=delivery_by, env=dict(env or {}))


def refusing(*entries):
    """This process's environment, as a session's whose launch refuses `entries` for a
    child `helper`: memory reads its config through the session's environment."""
    return {**os.environ,
            turns.REFUSE_ENV: turns.refuse_stamp([("helper", list(entries))])}


def result(*, parts=1, partial=False):
    return SimpleNamespace(
        parts=[SimpleNamespace(text="capybara") for _ in range(parts)], new=[], common=0,
        uncounted=2 if partial else 0, closest=[], partial=partial)


@pytest.fixture(autouse=True)
def clear_process_state(monkeypatch):
    listener._PROMPT_IDENTITIES.clear()
    monkeypatch.setattr(listeners, "_kept_prompt_wait_ms", None)


def test_a_switch_turned_on_after_the_endpoint_started_records_unbound():
    assert listeners.prompt_wait_ms({}) is None
    write_config("[prompt_note]\nenabled = true\n")
    state.connect().close()

    assert listener.prompt(event()) == listener.REMINDER

    conn = state.connect()
    try:
        row = conn.execute("SELECT shown, why FROM prompt_notes").fetchone()
    finally:
        conn.close()
    assert row == ("reminder", "unbound")


def test_an_unreadable_config_keeps_the_reminder(monkeypatch):
    from moxi_memory import settings

    monkeypatch.setattr(settings, "read",
                        lambda env: (_ for _ in ()).throw(RuntimeError("broken")))

    assert listener.prompt(event()) == listener.REMINDER


def test_the_identity_read_uses_one_deadline_for_open_and_query(monkeypatch):
    moments = iter([10.0, 10.02, 10.07])
    monkeypatch.setattr(listener.time, "monotonic", lambda: next(moments))
    waits = []
    conn = SimpleNamespace(close=lambda: None)
    monkeypatch.setattr(state, "connect",
                        lambda *args, timeout, **kwargs: waits.append(timeout) or conn)

    @contextmanager
    def bounded(_conn, timeout_s):
        waits.append(timeout_s)
        yield

    monkeypatch.setattr(state, "bounded", bounded)
    monkeypatch.setattr(table, "row",
                        lambda *_args: SimpleNamespace(identity="seat"))

    assert listener._prompt_identity(event()) == "seat"
    assert waits == pytest.approx([0.08, 0.03])


def test_the_record_uses_one_deadline_for_open_and_write(monkeypatch):
    moments = iter([20.0, 20.01, 20.06])
    monkeypatch.setattr(listener.time, "monotonic", lambda: next(moments))
    waits = []
    conn = SimpleNamespace(close=lambda: None)
    monkeypatch.setattr(state, "connect",
                        lambda *args, timeout, **kwargs: waits.append(timeout) or conn)

    @contextmanager
    def bounded(_conn, timeout_s):
        waits.append(timeout_s)
        yield

    monkeypatch.setattr(state, "bounded", bounded)
    monkeypatch.setattr(state, "write_prompt_note", lambda *_args: None)

    listener._record_prompt(event(), at=1.0, identity=None, shown="reminder",
                            why="late", elapsed_ms=5)

    assert waits == pytest.approx([0.09, 0.04])


def test_an_identity_switch_weighs_and_records_what_the_listener_sent(monkeypatch):
    conn = state.connect()
    table.write_start(conn, "claude", "s1", "proj", now=1.0)
    table.write_identity(conn, "claude", "s1", "seat", now=2.0)
    conn.close()
    write_config("[prompt_note]\nidentities = ['seat']\n")
    assert listeners.prompt_wait_ms({}) == 1300
    monkeypatch.setattr(weigh, "weigh", lambda *args, **kwargs: result())
    monkeypatch.setattr(weigh, "note", lambda found: "the note")

    assert listener.prompt(event(delivery_by="comms")) == "the note"

    conn = state.connect()
    try:
        row = conn.execute(
            "SELECT identity, own, delivered, shown, why, parts_count, new_count, "
            "common, uncounted, closest FROM prompt_notes").fetchone()
    finally:
        conn.close()
    assert row == ("seat", 1, 1, "note", "weighed", 1, 0, 0, 0, "")


def test_the_identity_read_comes_out_of_the_weighing_budget(monkeypatch):
    write_config("[prompt_note]\nenabled = true\nwait_ms = 100\n")
    assert listeners.prompt_wait_ms({}) == 600
    monkeypatch.setattr(listener, "_prompt_identity", lambda event: None)
    monkeypatch.setattr(listener, "_record_prompt", lambda *args, **kwargs: None)
    moments = iter([10.0, 10.03, 10.04])
    monkeypatch.setattr(listener.time, "monotonic", lambda: next(moments))
    seen = {}

    def weighing(*args, **kwargs):
        seen.update(kwargs)
        return result()

    monkeypatch.setattr(weigh, "weigh", weighing)
    monkeypatch.setattr(weigh, "note", lambda found: "the note")

    assert listener.prompt(event()) == "the note"
    assert seen["timeout_s"] == pytest.approx(0.07)


@pytest.mark.parametrize(("exc", "why"), [
    (index.IndexMissing("gone"), "no-index"),
    (index.IndexUnreadable("broken"), "unreadable"),
    (OSError("unreadable glue"), "unreadable"),
    (RuntimeError("unexpected"), "error"),
])
def test_every_weighing_failure_falls_back_and_is_recorded(monkeypatch, exc, why):
    write_config("[prompt_note]\nenabled = true\n")
    assert listeners.prompt_wait_ms({}) == 1300
    monkeypatch.setattr(weigh, "weigh", lambda *args, **kwargs: (_ for _ in ()).throw(exc))
    recorded = {}
    monkeypatch.setattr(listener, "_record_prompt",
                        lambda *args, **kwargs: recorded.update(kwargs))

    assert listener.prompt(event()) == listener.REMINDER
    assert recorded["shown"] == "reminder" and recorded["why"] == why


def test_a_partial_result_without_history_falls_back(monkeypatch):
    write_config("[prompt_note]\nenabled = true\n")
    assert listeners.prompt_wait_ms({}) == 1300
    monkeypatch.setattr(weigh, "weigh", lambda *args, **kwargs: result(parts=0,
                                                                       partial=True))
    monkeypatch.setattr(weigh, "note", lambda found: "new parts only")
    recorded = {}
    monkeypatch.setattr(listener, "_record_prompt",
                        lambda *args, **kwargs: recorded.update(kwargs))

    assert listener.prompt(event()) == listener.REMINDER
    assert recorded["why"] == "late" and recorded["parts_count"] == 0


def test_a_fallback_sends_nothing_when_the_reminder_is_off(monkeypatch):
    write_config("[prompt_note]\nenabled = true\n[reminder]\nenabled = false\n")
    assert listeners.prompt_wait_ms({}) == 1300
    monkeypatch.setattr(weigh, "weigh",
                        lambda *args, **kwargs: (_ for _ in ()).throw(index.IndexMissing()))
    recorded = {}
    monkeypatch.setattr(listener, "_record_prompt",
                        lambda *args, **kwargs: recorded.update(kwargs))

    assert listener.prompt(event()) is None
    assert recorded["shown"] == "none" and recorded["why"] == "no-index"


def weighed_with_closest():
    return weigh.Weighing(
        parts=[weigh.Part(text="capybara", sessions=3, last_at=None)], new=[], common=0,
        common_at_least=50, uncounted=0, partial=False,
        closest=(weigh.Closest(session_id="past", harness="claude", around=None,
                               read_command="moxi sessions read past"),),
        weighed_tokens=2, elapsed_ms=5, notes=())


def test_the_note_drops_its_read_lines_when_sessions_read_is_refused(monkeypatch):
    write_config("[prompt_note]\nenabled = true\n")
    assert listeners.prompt_wait_ms({}) == 1300
    monkeypatch.setattr(weigh, "weigh", lambda *args, **kwargs: weighed_with_closest())
    recorded = []
    monkeypatch.setattr(listener, "_record_prompt",
                        lambda *args, **kwargs: recorded.append(kwargs))

    whole = listener.prompt(event())
    assert "moxi sessions read past" in whole
    assert recorded[-1]["closest"] == "past"

    cut = listener.prompt(event(env=refusing("command:moxi sessions read")))
    assert cut == "\n".join(line for line in whole.splitlines()
                            if "moxi sessions read" not in line)
    assert cut.startswith(listener.REMINDER)
    assert recorded[-1]["shown"] == "note" and recorded[-1]["closest"] == ""


def test_a_session_refused_memory_search_gets_no_note_and_weighs_nothing(monkeypatch):
    write_config("[prompt_note]\nenabled = true\n")
    assert listeners.prompt_wait_ms({}) == 1300

    def refuse(*args, **kwargs):
        raise AssertionError("a refused session was weighed or recorded")

    monkeypatch.setattr(weigh, "weigh", refuse)
    monkeypatch.setattr(listener, "_record_prompt", refuse)

    assert listener.prompt(event(env=refusing("command:moxi memory search"))) is None


def record(at, *, shown="note", why="weighed", elapsed_ms=10):
    return state.PromptNote(
        harness="claude", session_id=f"s-{at}", at=at, identity="seat", own=True,
        delivered=False, shown=shown, why=why, elapsed_ms=elapsed_ms, parts_count=1,
        new_count=0, common=0, uncounted=0, closest="past")


def test_a_write_removes_records_older_than_ninety_days_and_keeps_no_text():
    now = 1_800_000_000.0
    conn = state.connect()
    state.write_prompt_note(conn, record(now - state.PROMPT_NOTE_KEEP_S - 1), now=now)
    state.write_prompt_note(conn, record(now), now=now)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(prompt_notes)")}
    rows = conn.execute("SELECT at FROM prompt_notes").fetchall()
    conn.close()

    assert rows == [(now,)]
    assert "prompt" not in columns and "note" not in columns and "text" not in columns


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows: memory's index locks with fcntl there for now")
def test_status_reports_scope_and_the_last_seven_days():
    now = time.time()
    write_config("[prompt_note]\nidentities = ['one', 'two']\n")
    conn = state.connect()
    state.write_prompt_note(conn, record(now - 10, elapsed_ms=10), now=now)
    state.write_prompt_note(conn, record(now - 5, why="partial", elapsed_ms=20), now=now)
    state.write_prompt_note(conn, record(now - 2, shown="reminder", why="late",
                                         elapsed_ms=30), now=now)
    state.write_prompt_note(conn, record(now - 8 * 86400, elapsed_ms=100), now=now)
    conn.close()

    summary = status.status(with_backlog=False).prompt_note

    assert summary == {"scope": "identities", "identities": 2, "notes": 2,
                       "partial": 1, "reminders": {"late": 1},
                       "median_elapsed_ms": 20}
    assert cli._prompt_note_line(summary) == (
        "prompt note: on for 2 identities; last 7 days: 2 notes (1 partial), "
        "1 reminder (late 1), median 20 ms")
