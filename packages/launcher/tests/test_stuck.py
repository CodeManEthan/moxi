"""Counting unanswered launcher inputs, marking one stuck stretch and telling it."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_launcher import api, outside, stuck, store

SID = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f"
TIMES = [f"2026-12-12T12:{minute:02d}:00.000000Z" for minute in range(10)]


class Cache:
    def __init__(self, newest_at=None, *, kind="read", reason=None):
        self.newest_at, self.kind, self.reason = newest_at, kind, reason

    def last_requests(self, harness, session_id, **options):
        return SimpleNamespace(kind=self.kind, newest_at=self.newest_at,
                               reason=self.reason)


class UnreadCache:
    def last_requests(self, harness, session_id, **options):
        pytest.fail("an unmarked session must not read request transcripts")


class Slots:
    def __init__(self, text="first\nsecret\nlast"):
        self.text = text

    def capture(self, slot):
        return SimpleNamespace(text=self.text, why="")


class Secrets:
    def chat_redact(self, text):
        return text.replace("secret", "[redacted]")


class Comms:
    GLOBAL = "global"

    def __init__(self):
        self.sent, self.operator = [], []

    def policy_directors(self):
        return ()

    def split_tag(self, tag):
        name, separator, scope = tag.partition("@")
        return name, scope if separator else None

    def qualify(self, name, scope):
        return name if scope == self.GLOBAL else f"{name}@{scope}"

    def send_as(self, module, name, to, text):
        self.sent.append((module, name, list(to), text))
        return SimpleNamespace(outcome="sent", message_id="m1", refusal=None)

    def tell_operator(self, module, name, key, text, ring_line, *, ring=True):
        self.operator.append((module, name, tuple(key), text, ring_line, ring))
        return SimpleNamespace(copy_state="sent", ring_state="rung" if ring else "off")


@pytest.fixture
def conn(tmp_path, monkeypatch):
    db = tmp_path / "launcher.db"
    monkeypatch.setattr(store, "path", lambda env=None: db)
    db_conn = store.connect(db)
    store.insert(db_conn, request_id="launch", by="ann", harness="claude", target="slot",
                 cwd="/work", values={"director": ["boss"]}, argv=["claude"], env={},
                 posture="operator", session_id=SID, slot="3", identity="worker")
    yield db_conn
    db_conn.close()


def input_run(conn, kind, position):
    at = TIMES[position]
    if kind == "clear":
        run = store.insert_run(conn, kind="clear", mode="expiry", request_id="launch",
                               session_id=SID, by="launcher", state="acting", at=at)
        store.add_run_event(conn, run.run_id, "clear", at=at)
        store.end_run(conn, run.run_id, "unconfirmed", word="timeout",
                      at=TIMES[position + 1])
    else:
        mode = "self" if kind == "note" else "director"
        run = store.insert_run(conn, kind="relaunch", mode=mode, request_id="launch",
                               session_id=SID, by="launcher", state="acting", at=at)
        if kind in ("exit", "unmatched"):
            store.add_run_event(conn, run.run_id, "exit", at=at)
            store.end_run(conn, run.run_id, "not-exited",
                          word="no-dialog" if kind == "exit" else "dialog-unmatched",
                          at=TIMES[position + 1])
        else:
            store.end_run(conn, run.run_id, "expired", at=TIMES[position + 1])
            store.add_run_event(conn, run.run_id, "note", {"verdict": "lost"}, at=at)
    return store.get_run(conn, run.run_id)


def row(conn):
    return store.get(conn, "launch")


@pytest.mark.parametrize("second", ["clear", "exit", "note"])
def test_each_unanswered_input_kind_counts_and_the_second_marks_stuck(conn, second):
    first = input_run(conn, "clear", 0)
    assert stuck.after(conn, row(conn), SID, first.run_id, cache=Cache(),
                       slots_api=Slots(), secrets_api=Secrets(), comms=None,
                       current={"relaunch.stuck": "off"}).count == 1
    latest = input_run(conn, second, 2)
    found = stuck.after(conn, row(conn), SID, latest.run_id, cache=Cache(),
                        slots_api=Slots(), secrets_api=Secrets(), comms=None,
                        current={"relaunch.stuck": "off"})
    assert found.stuck and [item.kind for item in found.inputs] == ["clear", second]
    [mark] = [event for event in store.run_events(conn, latest.run_id)
              if event.kind == "stuck"]
    assert mark.detail["pane"] == {
        "state": "kept", "rows": ["first", "[redacted]", "last"]}


@pytest.mark.parametrize("request_kind", ["main", "subagent"])
def test_a_newer_request_restarts_the_count(conn, request_kind):
    input_run(conn, "clear", 0)
    latest = input_run(conn, "exit", 2)
    newest = store.parse_time(TIMES[1]).timestamp()
    found = stuck.read(conn, row(conn), SID, cache=Cache(newest))
    assert request_kind in ("main", "subagent")
    assert found.count == 1 and found.inputs[0].kind == "exit"


def test_an_unknown_request_read_makes_no_count_or_mark(conn):
    latest = input_run(conn, "clear", 0)
    found = stuck.after(conn, row(conn), SID, latest.run_id,
                        cache=Cache(kind="unknown", reason="subagents unreadable"),
                        slots_api=Slots(), secrets_api=Secrets(), comms=None,
                        current={"relaunch.stuck": "off"})
    assert found.kind == "unknown" and found.reason == "subagents unreadable"
    assert not any(event.kind == "stuck" for event in store.run_events(conn, latest.run_id))


def test_one_stuck_mark_and_one_tell_are_kept_for_a_stretch(conn):
    input_run(conn, "clear", 0)
    second = input_run(conn, "exit", 2)
    comms = Comms()
    current = {"relaunch.stuck": "tell", "relaunch.fallback": ""}
    stuck.after(conn, row(conn), SID, second.run_id, cache=Cache(), slots_api=Slots(),
                secrets_api=Secrets(), comms=comms, current=current)
    third = input_run(conn, "note", 4)
    stuck.after(conn, row(conn), SID, third.run_id, cache=Cache(), slots_api=Slots(),
                secrets_api=Secrets(), comms=comms, current=current)
    marks = [event for run in store.runs(conn, request_id="launch")
             for event in store.run_events(conn, run.run_id) if event.kind == "stuck"]
    assert len(marks) == 1
    assert len(comms.sent) == len(comms.operator) == 1
    assert comms.operator[0][-1] is True


@pytest.mark.parametrize(("setting", "expected"), [
    ("off", 0),
    ("restart", 1),
    ("tell", 0),
])
def test_a_new_stuck_mark_triggers_one_outside_run_only_at_restart(
        conn, monkeypatch, setting, expected):
    input_run(conn, "clear", 0)
    second = input_run(conn, "exit", 2)
    started = []
    monkeypatch.setattr(outside, "restart",
                        lambda *args, **kwargs: started.append((args, kwargs)))
    current = {"relaunch.stuck": setting, "relaunch.fallback": ""}

    stuck.after(conn, row(conn), SID, second.run_id, cache=Cache(), slots_api=Slots(),
                secrets_api=Secrets(), comms=None, current=current)
    third = input_run(conn, "note", 4)
    stuck.after(conn, row(conn), SID, third.run_id, cache=Cache(), slots_api=Slots(),
                secrets_api=Secrets(), comms=None, current=current)

    assert len(started) == expected


def test_off_marks_and_keeps_no_unredacted_pane_but_tells_nobody(conn):
    input_run(conn, "clear", 0)
    latest = input_run(conn, "exit", 2)
    comms = Comms()
    stuck.after(conn, row(conn), SID, latest.run_id, cache=Cache(), slots_api=Slots(),
                secrets_api=None, comms=comms, current={"relaunch.stuck": "off"})
    [mark] = [event for event in store.run_events(conn, latest.run_id)
              if event.kind == "stuck"]
    assert mark.detail["pane"]["state"] == "not-kept"
    assert comms.sent == comms.operator == []


def test_an_ended_relaunch_run_names_each_unanswered_input_kind(conn):
    exit_run = input_run(conn, "exit", 0)
    assert stuck.run_has_input(exit_run, store.run_events(conn, exit_run.run_id))
    note_run = input_run(conn, "note", 2)
    assert stuck.run_has_input(note_run, store.run_events(conn, note_run.run_id))


def test_a_dialog_it_could_not_answer_counts_as_no_dialog_does_with_its_own_word(conn):
    first = input_run(conn, "exit", 0)
    latest = input_run(conn, "unmatched", 2)
    found = stuck.read(conn, row(conn), SID, cache=Cache())
    assert [(item.kind, item.word) for item in found.inputs] == [
        ("exit", "no-dialog"), ("exit", "dialog-unmatched")]
    assert found.stuck and first.word == "no-dialog"
    assert stuck.EXIT_UNANSWERED == {"dialog-unmatched", "no-dialog"}
    assert latest.word == stuck.DIALOG_UNMATCHED


def test_two_dialogs_it_could_not_answer_mark_the_session_stuck(conn):
    input_run(conn, "unmatched", 0)
    latest = input_run(conn, "unmatched", 2)
    found = stuck.after(conn, row(conn), SID, latest.run_id, cache=Cache(),
                        slots_api=Slots(), secrets_api=Secrets(), comms=None,
                        current={"relaunch.stuck": "off"})
    assert found.stuck and found.count == 2
    assert any(event.kind == "stuck" for event in store.run_events(conn, latest.run_id))


def test_a_relaunch_ended_at_a_dialog_it_could_not_answer_carries_an_input(conn):
    run = input_run(conn, "unmatched", 0)
    assert (run.outcome, run.word) == ("not-exited", "dialog-unmatched")
    assert stuck.run_has_input(run, store.run_events(conn, run.run_id))


def test_the_api_reads_only_a_current_stuck_mark(conn, monkeypatch):
    cache = Cache()
    monkeypatch.setattr(stuck, "_cache_api", lambda: cache)
    input_run(conn, "clear", 0)
    latest = input_run(conn, "exit", 2)

    assert api.stuck(SID) is False
    stuck.after(conn, row(conn), SID, latest.run_id, cache=cache, slots_api=Slots(),
                secrets_api=Secrets(), comms=None,
                current={"relaunch.stuck": "off"})
    conn.commit()
    assert api.stuck(SID) is True

    cache.newest_at = store.parse_time(TIMES[4]).timestamp()
    assert api.stuck(SID) is False


def test_the_api_does_not_read_requests_for_an_unmarked_session(conn, monkeypatch):
    monkeypatch.setattr(stuck, "_cache_api", lambda: UnreadCache())

    assert api.stuck(SID) is False


def test_the_api_reads_false_without_a_launch_or_readable_requests(conn, monkeypatch):
    input_run(conn, "clear", 0)
    latest = input_run(conn, "exit", 2)
    cache = Cache()
    stuck.after(conn, row(conn), SID, latest.run_id, cache=cache, slots_api=Slots(),
                secrets_api=Secrets(), comms=None,
                current={"relaunch.stuck": "off"})
    monkeypatch.setattr(stuck, "_cache_api",
                        lambda: Cache(kind="unknown", reason="subagents unreadable"))

    assert api.stuck("not-launched") is False
    assert api.stuck(SID) is False


class AskedCache:
    def __init__(self):
        self.asked = []

    def last_requests(self, harness, session_id, **options):
        self.asked.append((harness, session_id, options))
        return SimpleNamespace(kind="read", newest_at=None, reason=None)


def opencode_row(conn, request_id="oc"):
    store.insert(conn, request_id=request_id, by="ann", harness="opencode",
                 target="headless", cwd="/work", values={}, argv=["opencode"], env={},
                 posture="operator", session_id="ses_1")
    return store.get(conn, request_id)


def test_an_opencode_count_reads_requests_from_the_database_the_host_reports(
        conn, monkeypatch):
    from moxi_launcher import recycle

    monkeypatch.setattr(recycle, "host_report",
                        lambda session_id, **kw: {"cache_source": "/data/opencode.db",
                                                  "agent_model": None})
    cache = AskedCache()
    assert stuck.read(conn, opencode_row(conn), "ses_1", cache=cache).kind == "read"
    assert cache.asked == [("opencode", "ses_1", {"cache_source": "/data/opencode.db"})]


def test_an_opencode_count_with_no_live_host_passes_no_database(conn, monkeypatch):
    from moxi_launcher import recycle

    monkeypatch.setattr(recycle, "host_report", lambda session_id, **kw: {})
    cache = AskedCache()
    stuck.read(conn, opencode_row(conn), "ses_1", cache=cache)
    assert cache.asked == [("opencode", "ses_1", {})]


def test_a_claude_count_asks_the_host_for_nothing(conn, monkeypatch):
    from moxi_launcher import recycle

    monkeypatch.setattr(recycle, "host_report",
                        lambda session_id, **kw: pytest.fail("asked the host"))
    cache = AskedCache()
    stuck.read(conn, row(conn), SID, cache=cache)
    assert "cache_source" not in cache.asked[0][2]


def codex_row(conn, *, env=None, request_id="cx"):
    store.insert(conn, request_id=request_id, by="ann", harness="codex",
                 target="headless", cwd="/work", values={}, argv=["codex"],
                 env=env or {}, posture="operator", session_id="thread-1")
    return store.get(conn, request_id)


def test_a_codex_count_reads_requests_under_the_launch_s_sessions_dir(conn, monkeypatch):
    from moxi_launcher import recycle

    monkeypatch.setattr(recycle, "host_report",
                        lambda session_id, **kw: pytest.fail("asked the host"))
    cache = AskedCache()
    row = codex_row(conn, env={"CODEX_HOME": "/home/you/.cx"})
    assert stuck.read(conn, row, "thread-1", cache=cache, env={}).kind == "read"
    [(harness, session, options)] = cache.asked
    assert (harness, session) == ("codex", "thread-1")
    assert Path(options["cache_source"]) == Path("/home/you/.cx/sessions")


def test_a_codex_count_takes_the_codex_home_of_the_env_it_is_given(conn):
    cache = AskedCache()
    stuck.read(conn, codex_row(conn), "thread-1", cache=cache,
               env={"CODEX_HOME": "/home/you/.other"})
    assert Path(cache.asked[0][2]["cache_source"]) == Path("/home/you/.other/sessions")


def test_the_check_after_a_run_reads_codex_sessions_in_the_env_it_is_given(conn,
                                                                          monkeypatch):
    started = []
    monkeypatch.setattr(outside, "restart",
                        lambda *args, **kwargs: started.append(kwargs))
    cache = AskedCache()
    env = {"CODEX_HOME": "/home/you/.other"}
    stuck.after(conn, codex_row(conn), "thread-1", "run-1", cache=cache, slots_api=Slots(),
                secrets_api=Secrets(), comms=None, current={"relaunch.stuck": "restart"},
                env=env)
    assert Path(cache.asked[0][2]["cache_source"]) == Path("/home/you/.other/sessions")


def test_an_outside_restart_with_no_reading_counts_in_the_env_it_is_given(conn):
    cache = AskedCache()
    assert outside.restart(conn, codex_row(conn), "thread-1", cache=cache,
                           current={"relaunch.stuck": "restart"},
                           env={"CODEX_HOME": "/home/you/.other"}) is None
    assert Path(cache.asked[0][2]["cache_source"]) == Path("/home/you/.other/sessions")
