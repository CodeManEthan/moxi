"""The watcher: the live list, the clock records it writes and removes, and when it reads."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from conftest import (add_lines, assistant_line, claude_config, transcript,
                      write_cache_config, write_transcript)
from moxi import paths as core_paths
from moxi.accounts import Account
from moxi.config import ConfigError

from moxi_cache import api, health, records, timer, watch
from moxi_cache.clock import FUTURE_STAMP, SKEW_LIMIT, Clock

A = "aaaaaaaa-1111-4111-8111-111111111111"
B = "bbbbbbbb-2222-4222-8222-222222222222"
C = "cccccccc-3333-4333-8333-333333333333"


def entry(pid, session, kind="interactive", status="idle", **extra):
    out = {"pid": pid, "cwd": "/work", "kind": kind, "startedAt": 1, "sessionId": session,
           "name": "n", "status": status}
    out.update(extra)
    return out


class Fake:
    """A settable `claude agents --json`, a clock and a counting reader."""

    def __init__(self, doc=None, now=1_800_000_000.0):
        self.doc = [] if doc is None else doc
        self.calls = 0
        self.t = now
        self.reads: list[str] = []

    def agents(self, account=None):
        self.calls += 1
        if isinstance(self.doc, Exception):
            raise self.doc
        return self.doc

    def now(self):
        return self.t

    def read(self, harness, session, *, now, projects_root=None):
        self.reads.append(session)
        return api.read(harness, session, now=now, projects_root=projects_root)


@pytest.fixture
def root() -> Path:
    """The projects root the watcher finds transcripts under (Claude's, by the
    environment the fence sets)."""
    path = claude_config() / "projects"
    path.mkdir(parents=True)
    return path


@pytest.fixture
def sessions() -> Path:
    path = claude_config() / "sessions"
    path.mkdir(parents=True)
    return path


def started(pid: int) -> float:
    """A listed process's start time, as `moxi.proc.identity` would read it."""
    return 1_700_000_000.0 + pid


#: A process whose folder can't be read and that runs on: no test reads a real process's
#: environment by a made-up pid.
STAND_INS = {"claude_dir": lambda pid: None, "alive": lambda pid, at: True}


def make(fake, sessions, **kw) -> watch.Watcher:
    kw.setdefault("started", started)
    return watch.Watcher(agents=fake.agents, read=fake.read, now=fake.now,
                         **{**STAND_INS, **kw})


def poke(sessions: Path) -> None:
    """Change the sessions folder, as Claude Code does at a status change, so the next tick
    asks for the list."""
    poke.n = getattr(poke, "n", 0) + 1
    path = sessions / "1.json"
    path.write_text(json.dumps({"n": poke.n}))
    os.utime(path, (poke.n, poke.n))   # whole seconds: Windows keeps 100 ns steps


def rec(session) -> dict | None:
    path = records.record_dir() / f"{session}.json"
    return json.loads(path.read_text()) if path.exists() else None


# --- the live list --------------------------------------------------------------------------

def test_parse_agents_keeps_interactive_sessions():
    doc = [entry(1, A), entry(2, B, kind="background"), entry(3, None), entry(4, ""),
           {"pid": 5, "sessionId": C}]
    assert watch.parse_agents(doc) == [watch.Live(1, A), watch.Live(5, C)]


@pytest.mark.parametrize("doc, words", [
    ({"sessions": []}, "a dict, not a list"),
    (["x"], "a list holding a str"),
    ([{"sessionId": A}], "no integer pid"),
    ([{"pid": True, "sessionId": A}], "no integer pid"),
    ([{"pid": 1, "sessionId": 7}], "sessionId is a int"),
    ([{"pid": 1, "sessionId": A, "kind": 3}], "kind is a int"),
])
def test_parse_agents_names_a_shape_it_does_not_know(doc, words):
    with pytest.raises(watch.ShapeError, match=words):
        watch.parse_agents(doc)


def test_sessions_dir_follows_claude_config_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(core_paths, "_WINDOWS", False)
    assert watch.sessions_dir({"CLAUDE_CONFIG_DIR": "/c"}) == Path("/c/sessions")
    assert watch.sessions_dir({"HOME": "/h"}) == Path("/h/.claude/sessions")


def test_claude_receives_only_its_fixed_words():
    assert watch.AGENTS_ARGS == ("agents", "--json")


def test_a_process_whose_start_can_t_be_read_gets_a_null_start_and_no_asks(sessions):
    fake = Fake([entry(11, A)])
    w = make(fake, sessions, started=lambda pid: None,
             asking=lambda session, pid: ("launcher.keep-warm",))
    w.tick()
    assert (rec(A)["process_started"], rec(A)["asks"]) == (None, [])


def test_a_start_time_is_read_once_per_pid(sessions):
    reads = []
    fake = Fake([entry(11, A)])
    w = make(fake, sessions, started=lambda pid: reads.append(pid) or 5.0)
    w.tick()
    poke(sessions)
    w.tick()
    assert reads == [11]
    fake.doc = [entry(12, A)]
    poke(sessions)
    w.tick()
    assert reads == [11, 12] and rec(A)["pid"] == 12


def test_a_real_process_start_is_read_by_moxi_proc():
    import os

    from moxi import proc

    assert watch.process_started(os.getpid()) == proc.identity(os.getpid()).started


def test_run_agents_with_no_claude(monkeypatch):
    monkeypatch.setattr(watch.harness_table, "binary", lambda name, env=None: None)
    with pytest.raises(watch.AgentsUnreadable, match="no claude"):
        watch.run_agents()


#: A stand-in Claude in the shape this system installs one as: a shell script, or on
#: Windows the `.cmd` npm writes. Each runs `body`, a dict of three scripts.
FAKE_CLAUDE = {
    "posix": ("claude", {
        "ok": '#!/bin/sh\n[ "$1 $2" = "agents --json" ] || exit 9\necho \'{doc}\'\n',
        "broken": "#!/bin/sh\necho broken >&2\nexit 3\n",
        "junk": "#!/bin/sh\necho not json\n"}),
    "nt": ("claude.cmd", {
        "ok": '@echo off\r\nif not "%~1 %~2"=="agents --json" exit /b 9\r\n'
              'if not "%~3"=="" exit /b 9\r\necho {doc}\r\n',
        "broken": "@echo off\r\necho broken 1>&2\r\nexit /b 3\r\n",
        "junk": "@echo off\r\necho not json\r\n"}),
}


def test_run_agents_runs_claude_agents_json(tmp_path, monkeypatch):
    name, scripts = FAKE_CLAUDE[os.name]
    exe = tmp_path / name
    exe.write_text(scripts["ok"].format(doc=json.dumps([entry(1, A)])), newline="")
    exe.chmod(0o755)
    monkeypatch.setattr(watch.harness_table, "binary", lambda name, env=None: str(exe))
    assert watch.run_agents() == [entry(1, A)]
    exe.write_text(scripts["broken"], newline="")
    with pytest.raises(watch.AgentsUnreadable, match="exited 3: broken"):
        watch.run_agents()
    exe.write_text(scripts["junk"], newline="")
    with pytest.raises(watch.AgentsUnreadable, match="printed no JSON"):
        watch.run_agents()


# --- records -------------------------------------------------------------------------------

def test_a_tick_writes_a_record_for_each_live_session(root, sessions):
    write_transcript(A, root=root, lines=[assistant_line(120, now=1_800_000_000.0, tier="1h")])
    fake = Fake([entry(11, A), entry(12, B)])
    live = make(fake, sessions).tick()
    assert live == [watch.Live(11, A), watch.Live(12, B)]
    a = rec(A)
    assert list(a) == list(records.FIELDS)
    assert a == {"v": 1, "session": A, "harness": "claude", "pid": 11, "kind": "warm",
                 "last_request": pytest.approx(1_800_000_000.0 - 120), "ttl": 3600,
                 "read_at": 1_800_000_000.0, "seen_at": 1_800_000_000.0, "code": None,
                 "warn_before": 900, "stale_after": 30, "asks": None,
                 "process_started": started(11), "account": "claude"}
    b = rec(B)
    assert (b["kind"], b["code"], b["last_request"], b["ttl"]) == ("unknown", "no-record",
                                                                   None, None)
    assert records.valid(a) and records.valid(b)


UNSAFE = ["../escape", "a/b", "..", "sub/../../up", "/abs"]


def test_a_session_id_the_reader_refuses_is_skipped_with_one_log_line(tmp_path, sessions,
                                                                      caplog):
    records_dir = tmp_path / "rt" / "cache" / "clock"
    fake = Fake([entry(11, A)] + [entry(20 + i, s) for i, s in enumerate(UNSAFE)])
    w = make(fake, sessions, records_dir=records_dir)
    before = {p for p in tmp_path.rglob("*")}
    with caplog.at_level(logging.WARNING, logger="moxi.cache"):
        live = w.tick()
        fake.t += 10
        w.tick()
    assert live == [watch.Live(11, A)]
    assert set(fake.reads) == {A}              # an unsafe id is never read either
    assert sorted(p.name for p in records_dir.iterdir()) == [f"{A}.json"]
    made = {p for p in tmp_path.rglob("*")} - before
    assert made <= {records_dir, records_dir.parent, records_dir.parent.parent,
                    records_dir / f"{A}.json", records_dir.parent / records.READING_NAME}
    lines = [r.getMessage() for r in caplog.records]
    assert len(lines) == 1
    assert all(repr(s) in lines[0] for s in UNSAFE)
    assert "no clock record" in lines[0]


@pytest.mark.parametrize("session", UNSAFE)
def test_write_record_refuses_an_id_that_cannot_name_a_file(tmp_path, session):
    records_dir = tmp_path / "clock"
    records_dir.mkdir()
    record = {"v": records.VERSION, "session": session}
    before = set(tmp_path.rglob("*"))
    with pytest.raises(ValueError):
        watch.write_record(records_dir, record)
    assert set(tmp_path.rglob("*")) == before


def test_seen_at_moves_every_tick_and_read_at_only_when_the_transcript_changes(root, sessions):
    t = add_lines(transcript(A, root=root),
                  [assistant_line(60, now=1_800_000_000.0, tier="1h")])
    t.write()
    fake = Fake([entry(11, A)])
    w = make(fake, sessions)
    w.tick()
    fake.t += 10
    w.tick()
    first = rec(A)
    assert first["seen_at"] == fake.t and first["read_at"] == fake.t - 10
    assert fake.reads == [A]
    add_lines(t, [assistant_line(0, now=fake.t, tier="1h")]).flush()
    fake.t += 10
    w.tick()
    second = rec(A)
    assert fake.reads == [A, A]
    assert second["read_at"] == fake.t and second["last_request"] == pytest.approx(fake.t - 10)


def test_an_unknown_read_is_read_again_at_the_next_tick(root, sessions):
    fake = Fake([entry(11, A)])
    w = make(fake, sessions)
    w.tick()
    assert rec(A)["kind"] == "unknown"
    write_transcript(A, root=root, lines=[assistant_line(5, now=fake.t, tier="1h")])
    fake.t += 10
    w.tick()
    assert rec(A)["kind"] == "warm" and fake.reads == [A, A]


class SlowList(Fake):
    """A live list that takes `takes` seconds to answer, as a slow `claude agents` does."""

    def __init__(self, doc, takes):
        super().__init__(doc)
        self.takes = takes

    def agents(self, account=None):
        self.t += self.takes
        return super().agents(account)


def test_a_slow_tick_reads_a_request_made_during_it_at_the_time_of_its_read(root, sessions):
    fake = SlowList([entry(11, A)], takes=SKEW_LIMIT + 25)
    tick_at = fake.t
    made = tick_at + SKEW_LIMIT + 20
    write_transcript(A, root=root, lines=[assistant_line(0, now=made, tier="1h")])
    w = make(fake, sessions)
    w.tick()
    record = rec(A)
    assert w.tick_at == tick_at and record["seen_at"] == tick_at
    assert record["read_at"] == fake.t == tick_at + SKEW_LIMIT + 25
    assert (record["kind"], record["code"]) == ("warm", None)
    assert record["last_request"] == pytest.approx(made)
    assert health.has_clock(record)


def test_a_stamp_past_its_read_by_the_skew_limit_is_still_a_future_stamp(root, sessions):
    fake = SlowList([entry(11, A)], takes=30.0)
    write_transcript(A, root=root,
                     lines=[assistant_line(0, now=fake.t + 30 + SKEW_LIMIT + 20, tier="1h")])
    make(fake, sessions).tick()
    record = rec(A)
    assert record["read_at"] == fake.t
    assert (record["kind"], record["code"], record["last_request"]) == ("unknown",
                                                                       FUTURE_STAMP, None)


def test_each_session_of_a_tick_is_read_at_its_own_time(tmp_path, sessions):
    lives = [opencode_live(tmp_path), watch.Live(78, CX, "codex", cache_source=None)]
    fake = Fake(watch.AgentsUnreadable("no claude"))
    times = []

    def read(harness, session, *, now, **report):
        times.append((harness, now))
        fake.t += 7
        return Clock("warm", age_s=0.0, ttl_s=1800.0)
    w = oc_watcher(fake, sessions, Hosted(lives), read)
    tick_at = fake.t
    w.tick()
    assert times == [("opencode", tick_at), ("codex", tick_at + 7)]
    assert (rec(OC)["read_at"], rec(CX)["read_at"]) == (tick_at, tick_at + 7)
    assert rec(OC)["seen_at"] == rec(CX)["seen_at"] == tick_at


def test_a_fresh_session_with_no_transcript_is_read_once_a_transcript_appears(root, sessions):
    fake = Fake([entry(11, A)])
    fake_read = []

    def read(harness, session, *, now, projects_root=None):
        fake_read.append(session)
        return Clock("fresh")
    w = watch.Watcher(agents=fake.agents, read=read, now=fake.now,
                      started=started)
    w.tick()
    w.tick()
    assert fake_read == [A]
    write_transcript(A, root=root, lines=[assistant_line(5, now=fake.t, tier="1h")])
    w.tick()
    assert fake_read == [A, A]


def test_a_session_that_leaves_the_list_loses_its_record(root, sessions):
    fake = Fake([entry(11, A), entry(12, B)])
    w = make(fake, sessions)
    w.tick()
    assert rec(A) and rec(B)
    fake.doc = [entry(12, B)]
    for _ in range(watch.AGENTS_EVERY):
        w.tick()
    assert rec(A) is None and rec(B) is not None


def test_a_clear_moves_the_record_to_the_new_id(root, sessions):
    """After `/clear` Claude Code lists the same pid with a new id and rewrites the pid's
    file in the sessions folder; the next tick asks for the list again."""
    pidfile = sessions / "11.json"
    pidfile.write_text(json.dumps({"pid": 11, "sessionId": A}))
    fake = Fake([entry(11, A)])
    w = make(fake, sessions)
    w.tick()
    fake.doc = [entry(11, C)]
    pidfile.write_text(json.dumps({"pid": 11, "sessionId": C, "status": "idle"}))
    os.utime(pidfile, ns=(1, 1))
    w.tick()
    assert fake.calls == 2
    assert rec(A) is None and rec(C)["pid"] == 11


def test_the_list_is_asked_every_third_tick_or_when_the_sessions_dir_changes(sessions):
    fake = Fake([entry(11, A)])
    w = make(fake, sessions)
    for _ in range(4):
        w.tick()
    assert fake.calls == 2                     # ticks 0 and 3
    (sessions / "99.json").write_text("{}")
    w.tick()
    assert fake.calls == 3
    (sessions / "99.json").unlink()
    w.tick()
    assert fake.calls == 4


def test_a_restart_removes_records_of_sessions_no_longer_live(sessions):
    records_dir = records.record_dir()
    records_dir.mkdir(parents=True)
    (records_dir / f"{B}.json").write_text("{}")
    (records_dir / f".{A}.123.tmp").write_text("partial")
    (records_dir / "notes.txt").write_text("left alone")
    make(Fake([entry(11, A)]), sessions).tick()
    assert sorted(p.name for p in records_dir.iterdir()) == [f"{A}.json", "notes.txt"]


def test_one_record_per_session_when_two_pids_list_it(sessions):
    make(Fake([entry(11, A), entry(12, A)]), sessions).tick()
    assert rec(A)["pid"] == 11
    assert [p.name for p in records.record_dir().iterdir()] == [f"{A}.json"]


def test_a_shape_it_does_not_know_stops_its_writes(sessions, caplog):
    fake = Fake([entry(11, A)])
    w = make(fake, sessions)
    w.tick()
    before = rec(A)
    fake.doc = {"agents": []}
    fake.t += 10
    poke(sessions)
    with caplog.at_level(logging.WARNING, logger="moxi.cache"):
        assert w.tick() == []
        fake.t += 10
        assert w.tick() == []                  # asked again, the same shape
    assert fake.calls == 3
    assert rec(A) == before                    # left standing, so it shows dim
    lines = [r.getMessage() for r in caplog.records]
    assert len(lines) == 1 and "a dict, not a list" in lines[0]
    fake.doc = [entry(11, A)]
    fake.t += 10
    w.tick()
    assert rec(A)["seen_at"] == fake.t


def test_a_list_it_cannot_read_writes_nothing_and_asks_again(sessions, caplog):
    fake = Fake([entry(11, A)])
    w = make(fake, sessions)
    w.tick()
    before = rec(A)
    fake.doc = watch.AgentsUnreadable("`claude agents --json` exited 1")
    poke(sessions)
    with caplog.at_level(logging.WARNING, logger="moxi.cache"):
        fake.t += 10
        assert w.tick() == []
        fake.t += 10
        assert w.tick() == []
    assert fake.calls == 3 and rec(A) == before
    assert len(caplog.records) == 1
    fake.doc = [entry(11, A)]
    fake.t += 10
    w.tick()
    assert fake.calls == 4 and rec(A)["seen_at"] == fake.t


def test_no_list_ever_read_writes_nothing(sessions):
    fake = Fake(watch.AgentsUnreadable("no claude on PATH"))
    assert make(fake, sessions).tick() == []
    assert not records.record_dir().exists()


# --- the reading ----------------------------------------------------------------------------

def reading_file() -> dict | None:
    path = records.reading_path()
    return json.loads(path.read_text()) if path.exists() else None


def test_a_tick_with_sessions_writes_the_reading_with_listed_at_at_the_tick(sessions):
    fake = Fake([entry(11, A)])
    w = make(fake, sessions)
    w.tick()
    doc = reading_file()
    assert list(doc) == [*records.READING_FIELDS, records.UNREAD, records.UNCOVERED]
    assert doc == {"v": 1, "pid": os.getpid(), "tick_at": fake.t, "listed_at": fake.t,
                   "stale_after": w.stale_after, "unread": [], "uncovered": []}
    assert records.reading() == doc
    fake.t += 10
    w.tick()                                   # the list is not asked again, but held
    assert fake.calls == 1
    assert (reading_file()["tick_at"], reading_file()["listed_at"]) == (fake.t, fake.t)


def test_a_tick_with_no_live_session_moves_listed_at_too(sessions):
    fake = Fake([entry(11, A)])
    w = make(fake, sessions)
    w.tick()
    fake.doc = []
    fake.t += 10
    poke(sessions)
    assert w.tick() == []
    assert rec(A) is None
    assert (reading_file()["tick_at"], reading_file()["listed_at"]) == (fake.t, fake.t)


def test_a_halted_tick_moves_tick_at_and_not_listed_at(sessions):
    fake = Fake([entry(11, A)])
    w = make(fake, sessions)
    w.tick()
    listed = fake.t
    fake.doc = {"agents": []}
    for _ in range(2):
        fake.t += 10
        poke(sessions)
        w.tick()
        assert (reading_file()["tick_at"], reading_file()["listed_at"]) == (fake.t, listed)
    fake.doc = [entry(11, A)]
    fake.t += 10
    w.tick()
    assert reading_file()["listed_at"] == fake.t


def test_a_tick_that_cannot_list_moves_tick_at_and_not_listed_at(sessions):
    fake = Fake([entry(11, A)])
    w = make(fake, sessions)
    w.tick()
    listed = fake.t
    fake.doc = watch.AgentsUnreadable("`claude agents --json` exited 1")
    fake.t += 10
    poke(sessions)
    w.tick()
    assert (reading_file()["tick_at"], reading_file()["listed_at"]) == (fake.t, listed)


def test_a_watcher_that_never_listed_writes_a_reading_with_listed_at_null(sessions):
    fake = Fake(watch.AgentsUnreadable("no claude on PATH"))
    w = make(fake, sessions)
    w.tick()
    assert reading_file() == {"v": 1, "pid": os.getpid(), "tick_at": fake.t,
                              "listed_at": None, "stale_after": w.stale_after,
                              "unread": [{"account": "claude", "name": "Claude Code",
                                          "reason": "no claude on PATH"}],
                              "uncovered": []}
    assert not records.record_dir().exists()


def test_a_tick_that_raises_still_writes_its_reading(sessions):
    def broken(harness, session, *, now, projects_root=None):
        raise RuntimeError("the clock broke")

    fake = Fake([entry(11, A)])
    w = watch.Watcher(agents=fake.agents, read=broken, now=fake.now,
                      started=started)
    with pytest.raises(RuntimeError):
        w.tick()
    assert (reading_file()["tick_at"], reading_file()["listed_at"]) == (fake.t, None)


def test_the_reading_carries_the_stale_after_the_records_carry(root, sessions):
    fake = Fake([entry(11, A)])
    w = make(fake, sessions)
    w.stale_after = 45
    w.tick()
    assert reading_file()["stale_after"] == rec(A)["stale_after"] == 45


def test_a_failed_reading_write_is_logged_once_per_change_and_the_tick_goes_on(
        tmp_path, sessions, caplog):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("")
    fake = Fake([entry(11, A)])
    w = make(fake, sessions, reading=blocker / "watch.json")
    with caplog.at_level(logging.WARNING, logger="moxi.cache"):
        assert w.tick() == [watch.Live(11, A)]
        fake.t += 10
        w.tick()
    assert rec(A)["seen_at"] == fake.t          # the records are written all the same
    lines = [r.getMessage() for r in caplog.records]
    assert len(lines) == 1 and "cannot write the watcher's reading" in lines[0]
    blocker.unlink()
    with caplog.at_level(logging.WARNING, logger="moxi.cache"):
        fake.t += 10
        w.tick()
        written = blocker / "watch.json"
        assert json.loads(written.read_text())["tick_at"] == fake.t
        written.unlink()
        blocker.rmdir()
        blocker.write_text("")
        fake.t += 10
        w.tick()
    lines = [r.getMessage() for r in caplog.records]
    assert len(lines) == 2                      # said again after it had been cleared


def test_the_reading_is_no_file_under_clock(root, sessions):
    fake = Fake([entry(11, A), entry(12, B)])
    w = make(fake, sessions)
    for _ in range(2):
        w.tick()
        fake.t += 10
    assert records.reading_path().parent == records.record_dir().parent
    assert sorted(p.name for p in records.record_dir().iterdir()) == [f"{A}.json",
                                                                      f"{B}.json"]
    assert [r["session"] for r in api.clock_records()] == [A, B]
    assert sorted(p.name for p in records.reading_path().parent.iterdir()) == [
        records.DIR_NAME, records.READING_NAME]


def test_a_stand_in_dir_puts_the_reading_beside_it(tmp_path, sessions):
    records_dir = tmp_path / "rt" / "cache" / "clock"
    make(Fake([entry(11, A)]), sessions, records_dir=records_dir).tick()
    assert records.reading(tmp_path / "rt" / "cache" / "watch.json")["listed_at"] is not None
    assert not records.reading_path().exists()


def test_the_reading_stays_when_the_watcher_stops(own_roots, sessions):
    stop = threading.Event()

    class Once(watch.Watcher):
        def _tick(self):
            stop.set()
            return super()._tick()
    write_cache_config(own_roots, "[watch]\ntick_s = 1\n")
    w = Once(agents=lambda account: [])
    assert watch.run(watcher=w, stop=stop) == 0
    assert records.reading() == {"v": 1, "pid": os.getpid(), "tick_at": w.tick_at,
                                 "listed_at": w.tick_at, "stale_after": 3, "unread": [],
                                 "uncovered": []}


@pytest.mark.parametrize("text", [
    None,
    '{"v": 1, "pid": 7, "tick_at": 1800000000.0, "listed_at": 18',
    "not json",
    "[]",
    '{"v": 2, "pid": 7, "tick_at": 1.0, "listed_at": null, "stale_after": 30}',
    '{"v": 1, "pid": 7, "tick_at": 1.0, "stale_after": 30}',
    '{"v": 1, "pid": "7", "tick_at": 1.0, "listed_at": null, "stale_after": 30}',
    '{"v": 1, "pid": true, "tick_at": 1.0, "listed_at": null, "stale_after": 30}',
    '{"v": 1, "pid": 7, "tick_at": null, "listed_at": null, "stale_after": 30}',
    '{"v": 1, "pid": 7, "tick_at": 1.0, "listed_at": "1.0", "stale_after": 30}',
    '{"v": 1, "pid": 7, "tick_at": 1.0, "listed_at": null, "stale_after": Infinity}',
    '{"v": 1, "pid": 7, "tick_at": 1e999, "listed_at": null, "stale_after": 30}',
    '{"v": 1, "pid": 7, "tick_at": 1' + "0" * 400 + ', "listed_at": null, "stale_after": 30}',
], ids=["absent", "cut", "not-json", "a-list", "version", "missing-key", "pid-string",
        "pid-bool", "tick-null", "listed-string", "infinite", "overflowing-float",
        "overflowing-int"])
def test_reading_is_none_for_an_absent_cut_or_malformed_file(text):
    path = records.reading_path()
    if text is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    assert records.reading() is None


def test_reading_keeps_its_fields_alone():
    path = records.reading_path()
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"v": 1, "pid": 7, "tick_at": 10, "listed_at": None,
                                "stale_after": 30, "more": "x"}))
    assert records.reading() == {"v": 1, "pid": 7, "tick_at": 10, "listed_at": None,
                                 "stale_after": 30, "unread": [], "uncovered": []}
    assert records.reading(path) == records.reading()


def test_an_unreadable_reading_is_none(tmp_path):
    (tmp_path / "watch.json").mkdir()
    assert records.reading(tmp_path / "watch.json") is None


def test_a_reader_and_the_segment_agree_on_the_record(root, sessions):
    from moxi_cache import segment

    write_transcript(A, root=root, lines=[assistant_line(2800, now=1_800_000_000.0,
                                                          tier="1h")])
    fake = Fake([entry(11, A)])
    make(fake, sessions).tick()
    found = segment.segment(A, now=fake.t)
    assert (found.text, found.band, found.dim) == ("cache:46m40s", "near", False)
    assert segment.segment(A, now=fake.t + 31).dim


def test_every_record_carries_the_watchers_thresholds_at_every_tick(root, sessions):
    write_transcript(A, root=root, lines=[assistant_line(120, now=1_800_000_000.0, tier="1h")])
    fake = Fake([entry(11, A), entry(12, B)])
    w = make(fake, sessions)
    w.warn_before, w.stale_after = 1234, 45
    w.tick()
    for session in (A, B):
        assert (rec(session)["warn_before"], rec(session)["stale_after"]) == (1234, 45)
        assert w.current[session]["warn_before"] == 1234
    # a quiet tick (no read) rewrites them too
    fake.t += 5
    w.warn_before, w.stale_after = 60, 6
    w.tick()
    assert fake.reads.count(A) == 1
    for session in (A, B):
        assert (rec(session)["warn_before"], rec(session)["stale_after"]) == (60, 6)
        assert rec(session)["seen_at"] == fake.t


class Steps(threading.Event):
    """A stop event whose wait returns at once: it notes the wait, runs the next step
    (which may change the config), and sets itself once the steps have run out."""

    def __init__(self, steps):
        super().__init__()
        self.steps = list(steps)
        self.waits: list[float] = []

    def wait(self, timeout=None):
        self.waits.append(timeout)
        if self.steps:
            self.steps.pop(0)()
        if not self.steps:
            self.set()
        return self.is_set()


def test_a_config_change_reaches_every_record_within_one_tick(own_roots, root, sessions):
    write_transcript(A, root=root, lines=[assistant_line(120, now=1_800_000_000.0, tier="1h")])
    fake = Fake([entry(11, A), entry(12, B)])
    w = make(fake, sessions)
    seen = []

    def note():
        seen.append({s: (rec(s)["warn_before"], rec(s)["stale_after"]) for s in (A, B)})

    def change(text):
        def step():
            note()
            write_cache_config(own_roots, text)
        return step
    write_cache_config(own_roots, "[watch]\ntick_s = 10\n")
    stop = Steps([change("[segment]\nwarn_before_s = 1800\n[watch]\ntick_s = 25\n"),
                  change("[segment]\nwarn_before_s = 120\n"),
                  note])
    assert watch.run(watcher=w, stop=stop) == 0
    assert seen == [
        {A: (900, 30), B: (900, 30)},
        {A: (1800, 75), B: (1800, 75)},     # both values, at the tick after the change
        {A: (120, 30), B: (120, 30)},       # back to the default tick
    ]
    # the tick that set stale_after is the tick the watcher waited
    assert stop.waits == [10, 25, 10]


def test_stale_after_is_three_effective_ticks(own_roots, sessions):
    write_cache_config(own_roots, "[watch]\ntick_s = 0\n")
    fake = Fake([entry(11, A)])
    w = make(fake, sessions)
    stop = Steps([])
    assert watch.run(watcher=w, stop=stop) == 0
    assert rec(A)["stale_after"] == 3 and stop.waits == [1]


def test_a_new_watcher_writes_the_defaults(sessions):
    fake = Fake([entry(11, A)])
    make(fake, sessions).tick()
    assert (rec(A)["warn_before"], rec(A)["stale_after"]) == (900, 30)


# --- what the timer asks ----------------------------------------------------------------------

def test_a_record_carries_what_the_timer_asks_about_its_session(sessions):
    fake = Fake([entry(11, A), entry(12, B)])
    asked = []

    def asking(session, pid):
        asked.append((session, pid))
        return ("launcher.keep-warm",) if session == A else ()

    w = make(fake, sessions, asking=asking)
    w.tick()
    assert asked == [(A, 11), (B, 12)]
    assert rec(A)["asks"] == ["launcher.keep-warm"] and rec(B)["asks"] == []
    assert w.current[A]["asks"] == ["launcher.keep-warm"]
    assert list(rec(A)) == list(records.FIELDS)


def test_a_watcher_with_no_timer_writes_asks_as_null(sessions):
    make(Fake([entry(11, A)]), sessions).tick()
    assert "asks" in rec(A) and rec(A)["asks"] is None


def first_tick_records(own_roots, sessions, t) -> dict:
    """The records `watch.run` writes at its first tick, with the timer `t`."""
    stop = threading.Event()
    seen = {}

    class Once(watch.Watcher):
        def _tick(self):
            stop.set()
            live = super()._tick()
            seen.update({s: rec(s) for s in (A, B)})
            return live
    write_cache_config(own_roots, "[watch]\ntick_s = 1\n")
    w = Once(agents=lambda account: [entry(11, A), entry(12, B)],
             started=started)
    assert watch.run(watcher=w, stop=stop, timer=t) == 0
    return seen


def test_the_first_tick_after_run_starts_carries_asks(own_roots, sessions, tmp_path,
                                                     monkeypatch):
    from moxi_cache import timer

    monkeypatch.setattr(timer, "env_checkable", lambda: True)   # the stand-in reader below

    exe = tmp_path / "bin" / "verb"
    exe.parent.mkdir()
    exe.write_text("#!/bin/sh\nexit 0\n")
    exe.chmod(0o755)
    subs = [timer.check({"name": name, "at": -900, "run": [str(exe)], **extra},
                        source=timer.CONFIG, resolve=timer.resolve_config_argv0)
            for name, extra in (("plain", {}), ("needs-v", {"requires_env": {"V": "*"}}))]
    t = timer.Timer(modules=subs, process_env={11: {"V": "x"}, 12: {}}.get,
                    spawn=lambda argv: None, log_file=tmp_path / "timer.jsonl")
    seen = first_tick_records(own_roots, sessions, t)
    assert seen[A]["asks"] == ["needs-v", "plain"]
    assert seen[B]["asks"] == ["plain"]


def test_a_timer_whose_first_load_raises_gives_asks_null(own_roots, sessions, tmp_path,
                                                          caplog):
    from moxi_cache import timer

    class Failing(timer.Timer):
        def reload(self):
            raise OSError("config unreadable")

    t = Failing(modules=[], spawn=lambda argv: None, log_file=tmp_path / "timer.jsonl")
    with caplog.at_level(logging.WARNING, logger="moxi.cache"):
        seen = first_tick_records(own_roots, sessions, t)
    assert "asks" in seen[A] and seen[A]["asks"] is None
    assert "the timer's first load failed (OSError: config unreadable)" in caplog.text


def test_write_record_replaces_whole(tmp_path):
    records_dir = tmp_path / "records"
    records_dir.mkdir()
    r = {"session": A, "v": 1}
    watch.write_record(records_dir, {"session": A, "v": 0})
    path = watch.write_record(records_dir, r)
    assert json.loads(path.read_text()) == r
    assert [p.name for p in records_dir.iterdir()] == [f"{A}.json"]


# --- running ---------------------------------------------------------------------------------

def test_run_ticks_until_stopped(sessions):
    stop = threading.Event()
    ticks = []

    class Once(watch.Watcher):
        def tick(self):
            ticks.append(1)
            stop.set()
            return []
    assert watch.run(watcher=Once(agents=lambda account: []), stop=stop) == 0
    assert ticks == [1]


def test_run_keeps_going_after_a_failed_tick(own_roots, sessions, caplog):
    stop = threading.Event()
    count = []

    class Flaky(watch.Watcher):
        def tick(self):
            count.append(1)
            if len(count) == 1:
                raise RuntimeError("boom")
            stop.set()
            return []
    write_cache_config(own_roots, "[watch]\ntick_s = 1\n")
    with caplog.at_level(logging.WARNING, logger="moxi.cache"):
        assert watch.run(watcher=Flaky(agents=lambda account: []), stop=stop) == 0
    assert len(count) == 2 and "boom" in caplog.text


def test_run_refuses_to_start_on_a_config_in_error(own_roots, capsys):
    write_cache_config(own_roots, "[watch]\ntick_s = 'ten'\n")
    assert watch.run(stop=threading.Event()) == 2
    assert "refuses the start" in capsys.readouterr().err


def test_a_tick_below_one_second_ticks_every_second(own_roots, sessions, caplog):
    from moxi.config import Config

    from moxi_cache.settings import MODULE, schema

    write_cache_config(own_roots, "[watch]\ntick_s = 0\n")
    config = Config(MODULE, schema())
    config.start()
    w = watch.Watcher(agents=lambda account: [])
    with caplog.at_level(logging.WARNING, logger="moxi.cache"):
        assert watch._interval(config, w) == 1.0
    assert "watch.tick_s is 0" in caplog.text


def test_main_takes_no_arguments(capsys):
    assert watch.main(["--now"]) == 2
    assert watch.main(["--help"]) == 0


# --- the sessions turns hosts -----------------------------------------------------------------

class Hosted:
    """A settable `turns.sessions()`, as the watcher reads it: its live Claude sessions."""

    def __init__(self, live=()):
        self.live = list(live)
        self.calls = 0

    def __call__(self):
        self.calls += 1
        if isinstance(self.live, Exception):
            raise self.live
        return self.live


def test_a_session_only_turns_lists_gets_a_record_with_the_hosts_pid(root, sessions):
    hosted = Hosted([watch.Live(77, B)])
    live = make(Fake([entry(11, A)]), sessions, hosted=hosted).tick()
    assert live == [watch.Live(11, A), watch.Live(77, B)]
    assert rec(B)["pid"] == 77 and rec(A)["pid"] == 11


def test_a_session_both_list_gets_one_record_by_claude_agents(root, sessions):
    hosted = Hosted([watch.Live(77, A)])
    live = make(Fake([entry(11, A)]), sessions, hosted=hosted).tick()
    assert live == [watch.Live(11, A)]
    assert rec(A)["pid"] == 11


def test_turns_is_asked_only_at_a_tick_that_reads_the_list(root, sessions):
    hosted = Hosted([watch.Live(77, B)])
    fake = Fake([entry(11, A)])
    w = make(fake, sessions, hosted=hosted)
    for _ in range(watch.AGENTS_EVERY):
        w.tick()
    assert (fake.calls, hosted.calls) == (1, 1)
    hosted.live = []
    w.tick()
    assert (fake.calls, hosted.calls) == (2, 2)
    assert rec(B) is None, "a hosted session that ended loses its record"


def test_a_raising_turns_keeps_claude_agents_list_and_logs_once(root, sessions, caplog):
    hosted = Hosted()
    hosted.live = RuntimeError("probe failed")
    fake = Fake([entry(11, A)])
    w = make(fake, sessions, hosted=hosted)
    with caplog.at_level(logging.WARNING, logger="moxi.cache"):
        assert w.tick() == [watch.Live(11, A)]
        hosted.live = RuntimeError("probe failed again")
        poke(sessions)
        assert w.tick() == [watch.Live(11, A)]
        hosted.live = [watch.Live(77, B)]
        poke(sessions)
        assert w.tick() == [watch.Live(11, A), watch.Live(77, B)]
        hosted.live = RuntimeError("and again")
        poke(sessions)
        w.tick()
    lines = [r.getMessage() for r in caplog.records if "turns' live sessions" in
             r.getMessage()]
    words = "; the tick keeps claude agents' list and writes no OpenCode or Codex record"
    assert lines == [f"turns' live sessions could not be listed (probe failed){words}",
                     f"turns' live sessions could not be listed (and again){words}"]


@pytest.mark.parametrize("doc", [watch.AgentsUnreadable("no claude"), {"sessions": []}])
def test_an_unreadable_list_writes_no_claude_record_turns_sessions_included(root, sessions,
                                                                            doc):
    hosted = Hosted([watch.Live(77, B)])
    w = make(Fake(doc), sessions, hosted=hosted)
    assert w.tick() == []
    assert rec(B) is None and hosted.calls == 1 and w.current is None


class _TurnsSession:
    def __init__(self, harness, pid, session_id, info=None):
        self.harness, self.pid, self.session_id = harness, pid, session_id
        self.info = dict(info or {})
        self.closed = False

    def close(self):
        self.closed = True


def test_hosted_sessions_reads_turns_claude_sessions_and_closes_each(monkeypatch):
    """A `claude` session is Claude's evidence and a `codex` one Codex's; one of a harness
    name cache has no note for is passed over."""
    from types import SimpleNamespace

    listed = [_TurnsSession("claude", 77, B), _TurnsSession("codex", 78, C),
              _TurnsSession("copilot", 80, C), _TurnsSession("claude", 79, None),
              _TurnsSession("claude", None, A)]
    api_ = SimpleNamespace(sessions=lambda: listed)
    monkeypatch.setattr(watch.modules, "load",
                        lambda name: SimpleNamespace(ok=name == "turns", api=api_))
    assert watch.hosted_sessions() == [watch.Live(77, B), watch.Live(78, C, "codex")]
    assert all(s.closed for s in listed)
    monkeypatch.setattr(watch.modules, "load",
                        lambda name: SimpleNamespace(ok=False, api=None))
    assert watch.hosted_sessions() == [], "without turns, nothing"


def test_hosted_sessions_lists_a_live_turns_endpoint():
    """The real `turns.sessions()` in the test's own runtime folder: none to begin with."""
    assert watch.hosted_sessions() == []


def test_hosted_sessions_reads_opencode_sessions_with_the_hosts_report(monkeypatch):
    from types import SimpleNamespace

    model = {"agent": "build", "model": "openai/gpt-5.6"}
    listed = [_TurnsSession("opencode", 81, "ses_1",
                            {"cache_source": "/data/opencode.db", "agent_model": model}),
              _TurnsSession("opencode", 82, "ses_2", {"cache_source": ""}),
              _TurnsSession("opencode", None, "ses_3")]
    api_ = SimpleNamespace(sessions=lambda: listed)
    monkeypatch.setattr(watch.modules, "load",
                        lambda name: SimpleNamespace(ok=name == "turns", api=api_))
    found = watch.hosted_sessions()
    assert found == [watch.Live(81, "ses_1", "opencode", cache_source="/data/opencode.db",
                                agent_model=model),
                     watch.Live(82, "ses_2", "opencode")]
    assert found[1].agent_model is api.MISSING and found[1].cache_source is None
    assert all(s.closed for s in listed)


# --- OpenCode sessions turns hosts ------------------------------------------------------------

OC = "ses_0123456789abcdefghijklmn"
OC2 = "ses_zyxwvutsrqponmlkjihgfedc"
MODEL = {"agent": "build", "model": "openai/gpt-5.6"}


class Reader:
    """A clock reader that counts its reads and the report each OpenCode read had."""

    def __init__(self, clock=None):
        self.clock = clock or Clock("warm", age_s=30.0, ttl_s=1800.0)
        self.reads: list[tuple] = []

    def __call__(self, harness, session, *, now, **report):
        self.reads.append((harness, session, report))
        return self.clock


def opencode_live(tmp_path, session=OC, pid=77) -> watch.Live:
    db = tmp_path / "opencode.db"
    if not db.exists():
        db.write_bytes(b"db")
    return watch.Live(pid, session, "opencode", cache_source=str(db), agent_model=MODEL)


def oc_watcher(fake, sessions, hosted, reader) -> watch.Watcher:
    return watch.Watcher(agents=fake.agents, read=reader, now=fake.now, started=started,
                         hosted=hosted, **STAND_INS)


def test_opencode_records_are_written_when_claude_agents_cannot_be_read(tmp_path, sessions):
    live = opencode_live(tmp_path)
    reader = Reader()
    w = oc_watcher(Fake(watch.AgentsUnreadable("no claude")), sessions, Hosted([live]), reader)
    assert w.tick() == [live]
    record = rec(OC)
    assert (record["harness"], record["pid"], record["ttl"]) == ("opencode", 77, 1800.0)
    assert reader.reads == [("opencode", OC, {"cache_source": live.cache_source,
                                              "agent_model": MODEL})]
    assert w.listed_at is None, "listed_at stays Claude's"
    assert set(w.current) == {OC}


def test_an_opencode_session_with_no_report_reads_unknown_and_has_no_clock(tmp_path,
                                                                          sessions):
    w = make(Fake([]), sessions, hosted=Hosted([watch.Live(77, OC, "opencode")]))
    w.read = api.read
    w.tick()
    record = rec(OC)
    assert (record["kind"], record["code"], record["ttl"]) == ("unknown", "no-source", None)


def test_records_leave_only_when_their_own_harness_list_was_read(root, tmp_path, sessions):
    live = opencode_live(tmp_path)
    hosted = Hosted([live])
    fake = Fake([entry(11, A)])
    w = oc_watcher(fake, sessions, hosted, Reader())
    w.tick()
    assert rec(A) and rec(OC)
    # Claude's list can't be read and turns no longer lists the OpenCode session.
    fake.doc = watch.AgentsUnreadable("exited 1")
    hosted.live = []
    poke(sessions)
    w.tick()
    assert rec(OC) is None and rec(A) is not None, "Claude's record stands still"
    # turns raises and Claude's list lacks A: A's record leaves, OC2's stays.
    hosted.live = [opencode_live(tmp_path, OC2)]
    fake.doc = [entry(11, A)]
    poke(sessions)
    w.tick()
    assert rec(OC2) is not None
    hosted.live = RuntimeError("probe failed")
    fake.doc = []
    poke(sessions)
    assert w.tick() == []
    assert rec(A) is None and rec(OC2) is not None
    assert w.held == {OC2}


def test_a_tick_whose_claude_list_fails_holds_claude_sessions_for_the_timer(root, tmp_path,
                                                                           sessions):
    live = opencode_live(tmp_path)
    fake = Fake([entry(11, A)])
    w = oc_watcher(fake, sessions, Hosted([live]), Reader())
    w.tick()
    assert w.held == set()
    fake.doc = watch.AgentsUnreadable("exited 1")
    poke(sessions)
    fake.t += 10
    w.tick()
    assert set(w.current) == {OC} and w.held == {A}


def test_turns_is_asked_again_at_the_next_tick_after_it_raised(tmp_path, sessions):
    live = opencode_live(tmp_path)
    hosted = Hosted()
    hosted.live = RuntimeError("probe failed")
    fake = Fake([])
    w = oc_watcher(fake, sessions, hosted, Reader())
    w.tick()
    assert rec(OC) is None
    hosted.live = [live]
    w.tick()
    assert (fake.calls, hosted.calls) == (1, 2)
    assert rec(OC) is not None


def test_an_opencode_clock_is_read_on_a_change_or_every_third_tick(tmp_path, sessions):
    live = opencode_live(tmp_path)
    reader = Reader()
    fake = Fake([])
    w = oc_watcher(fake, sessions, Hosted([live]), reader)
    for _ in range(7):
        w.tick()
        fake.t += 10
    assert len(reader.reads) == 3, "ticks 0, 3 and 6"
    wal = Path(live.cache_source + "-wal")
    wal.write_bytes(b"w")
    w.tick()
    assert len(reader.reads) == 4, "a new -wal file is a change"
    w.tick()
    assert len(reader.reads) == 4
    w.hosted = Hosted([watch.Live(77, OC, "opencode", cache_source=live.cache_source,
                                  agent_model={"agent": "plan", "model": None})])
    poke(sessions)
    w.tick()
    assert len(reader.reads) == 5, "a changed report is read at once"
    reader.clock = Clock("unknown", code="no-pair")
    for _ in range(3):
        w.tick()
    assert len(reader.reads) == 6, "the third tick reads, and reads unknown"
    w.tick()
    w.tick()
    assert len(reader.reads) == 8, "an unknown read is read again at each tick"


def test_a_real_turns_session_list_gives_no_opencode_session():
    assert [live for live in watch.hosted_sessions() if live.harness == "opencode"] == []


# --- every listed account -------------------------------------------------------------------

class Accounts:
    """A settable `claude agents --json` per account, by id, for a watcher of several."""

    def __init__(self, docs):
        self.docs = dict(docs)
        self.asked: list[str] = []

    def __call__(self, account):
        self.asked.append(account.id)
        doc = self.docs[account.id]
        if isinstance(doc, Exception):
            raise doc
        return doc


def two_accounts(tmp_path) -> list:
    """Two Claude accounts, `main` the default, each with a sessions folder and a projects
    root under its home."""
    found = []
    for account_id in ("main", "spare"):
        home = tmp_path / account_id
        (home / "sessions").mkdir(parents=True)
        (home / "projects").mkdir()
        found.append(Account(account_id, "claude", account_id.title(), str(home), home,
                             default=account_id == "main"))
    return found


def several(tmp_path, docs, **kw):
    fake, listed = Fake(), Accounts(docs)
    homes = two_accounts(tmp_path)
    w = watch.Watcher(agents=listed, read=fake.read, now=fake.now,
                      accounts=lambda: homes, **{**STAND_INS, "started": started, **kw})
    return w, fake, listed, homes


def test_each_account_is_listed_with_its_own_env_and_its_records_name_it(tmp_path):
    w, fake, listed, (main, spare) = several(tmp_path, {"main": [entry(11, A)],
                                                       "spare": [entry(12, B)]})
    write_transcript(B, root=spare.home_dir / "projects",
                     lines=[assistant_line(60, now=fake.t, tier="1h")])
    assert w.tick() == [watch.Live(11, A), watch.Live(12, B)]
    assert listed.asked == ["main", "spare"]
    assert (rec(A)["account"], rec(B)["account"]) == ("main", "spare")
    assert (rec(B)["kind"], rec(B)["ttl"]) == ("warm", 3600)   # read under spare's root
    assert rec(A)["code"] == "no-record"


def test_run_agents_runs_claude_as_the_account(monkeypatch, tmp_path):
    seen = {}

    def run(argv, *, timeout_s, env=None):
        seen["env"] = env
        return subprocess.CompletedProcess(argv, 0, b"[]", b"")

    monkeypatch.setattr(watch.harness_table, "binary", lambda name, env=None: "claude")
    monkeypatch.setattr(watch._proc, "run", run)
    main, spare = two_accounts(tmp_path)
    assert watch.run_agents(spare) == []
    assert seen["env"]["CLAUDE_CONFIG_DIR"] == str(spare.home_dir)
    default = Account("main", "claude", "Main", "default", tmp_path / ".claude")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "elsewhere"))
    watch.run_agents(default)
    assert "CLAUDE_CONFIG_DIR" not in seen["env"]
    watch.run_agents()
    assert seen["env"] is None


def test_one_accounts_failed_list_leaves_the_others_and_keeps_its_own_records(tmp_path,
                                                                            caplog):
    w, fake, listed, _homes = several(tmp_path, {"main": [entry(11, A)],
                                                "spare": [entry(12, B)]})
    w.tick()
    before = rec(B)
    listed.docs["spare"] = watch.AgentsUnreadable("`claude agents --json` exited 1")
    fake.t += 10
    w.listings["spare"].ask = True
    with caplog.at_level(logging.WARNING, logger="moxi.cache"):
        assert w.tick() == [watch.Live(11, A)]
        fake.t += 10
        w.tick()
    assert rec(A)["seen_at"] == fake.t and rec(B) == before   # kept, standing still
    assert set(w.current) == {A} and w.held == {B}
    lines = [r.getMessage() for r in caplog.records]
    assert len(lines) == 1 and lines[0].startswith("account spare: ")
    doc = reading_file()
    assert doc["listed_at"] == fake.t
    assert doc["unread"] == [{"account": "spare", "name": "Spare",
                              "reason": "`claude agents --json` exited 1"}]
    listed.docs["spare"] = [entry(12, B)]
    fake.t += 10
    w.tick()
    assert rec(B)["seen_at"] == fake.t and w.held == set()
    assert reading_file()["unread"] == []


def test_turns_does_not_revive_a_failed_accounts_held_session(tmp_path):
    w, fake, listed, (_main, spare) = several(
        tmp_path, {"main": [entry(11, A)], "spare": [entry(12, B)]},
        hosted=Hosted([watch.Live(77, B)]))
    write_transcript(B, root=spare.home_dir / "projects",
                     lines=[assistant_line(60, now=fake.t, tier="1h")])
    w.tick()
    before = rec(B)
    listed.docs["spare"] = watch.AgentsUnreadable("spare failed")
    fake.t += 3610
    w.listings["spare"].ask = True

    assert w.tick() == [watch.Live(11, A)]
    assert rec(B) == before
    assert set(w.current) == {A} and w.held == {B}
    subscription = timer.Subscription("probe", timer.CONFIG, 0.0, ("probe",), "probe")

    def asked(_argv, *, output):
        raise AssertionError(f"the held session was asked; output would be {output}")

    clock_timer = timer.Timer(modules=[subscription], alive=lambda _pid, _started: True,
                              spawn=asked, log_file=tmp_path / "timer.jsonl")
    assert clock_timer.tick(w.current, w.tick_at, held=w.held) == []


def test_a_shape_one_account_does_not_know_halts_that_account_alone(tmp_path):
    w, fake, listed, _homes = several(tmp_path, {"main": [entry(11, A)],
                                                "spare": {"agents": []}})
    assert w.tick() == [watch.Live(11, A)]
    assert "a dict, not a list" in reading_file()["unread"][0]["reason"]


def test_every_accounts_failed_list_writes_nothing_and_holds_every_session(tmp_path):
    w, fake, listed, _homes = several(tmp_path, {"main": [entry(11, A)],
                                                "spare": [entry(12, B)]})
    w.tick()
    listed.docs = {"main": watch.AgentsUnreadable("no claude"),
                   "spare": watch.AgentsUnreadable("no claude")}
    for listing in w.listings.values():
        listing.ask = True
    fake.t += 10
    assert w.tick() == [] and w.current is None and w.held == {A, B}
    assert reading_file()["listed_at"] == fake.t - 10


def test_a_change_in_one_accounts_sessions_dir_asks_that_account(tmp_path):
    w, fake, listed, (main, spare) = several(tmp_path, {"main": [], "spare": []})
    w.tick()
    w.tick()
    assert listed.asked == ["main", "spare"]
    (spare.home_dir / "sessions" / "9.json").write_text("{}")
    w.tick()
    assert listed.asked == ["main", "spare", "spare"]


def test_a_session_two_accounts_list_is_the_first_accounts(tmp_path):
    w, fake, listed, _homes = several(tmp_path, {"main": [entry(11, A)],
                                                "spare": [entry(12, A)]})
    assert w.tick() == [watch.Live(11, A)] and rec(A)["account"] == "main"


def test_a_session_only_turns_lists_is_the_account_whose_home_holds_it(tmp_path):
    w, fake, listed, (main, spare) = several(tmp_path, {"main": [], "spare": []},
                                             hosted=Hosted([watch.Live(77, B), watch.Live(78, C)]))
    write_transcript(B, root=spare.home_dir / "projects")
    w.tick()
    assert (rec(B)["account"], rec(C)["account"]) == ("spare", None)


def test_a_refused_accounts_setting_reads_the_own_home_and_says_so_once(sessions, caplog):
    def refused():
        raise ConfigError(Path("config.toml"), "accounts", "row 1 has no id", "give id")

    fake = Fake([entry(11, A)])
    w = make(fake, sessions, accounts=refused)
    with caplog.at_level(logging.WARNING, logger="moxi.cache"):
        w.tick()
        fake.t += 10
        w.tick()
    assert rec(A)["account"] == "claude"
    lines = [r.getMessage() for r in caplog.records]
    assert len(lines) == 1 and "accounts setting is refused" in lines[0]


def test_the_core_list_is_what_the_watcher_watches(tmp_path):
    from moxi.config import set_value

    home = tmp_path / "spare"
    set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": str(claude_config()),
         "default": True},
        {"id": "spare", "harness": "claude", "name": "Spare", "home": str(home)}], by="test")
    assert [(a.id, a.home_dir) for a in watch.listed_accounts()] == [
        ("main", claude_config()), ("spare", home)]


def test_with_no_rows_the_watcher_watches_its_own_home(sessions):
    (account,) = watch.listed_accounts()
    assert (account.id, account.home_dir, account.configured) == (
        "claude", claude_config(), False)
    assert watch.own_account() == account


def test_a_restart_keeps_the_records_of_an_account_it_cannot_list(tmp_path):
    """A new watcher knows a failed account's sessions by their records alone."""
    w, fake, listed, _homes = several(tmp_path, {"main": [], "spare": [entry(12, B)]})
    w.tick()
    kept = rec(B)
    older = {k: v for k, v in kept.items() if k != "account"} | {"session": A}
    alone = {**kept, "session": C, "account": None}
    for record in (older, alone):
        watch.write_record(records.record_dir(), record)
    again = watch.Watcher(agents=listed, read=fake.read, now=fake.now, started=started,
                          accounts=w.accounts, **STAND_INS)
    listed.docs["spare"] = watch.AgentsUnreadable("spare failed")
    again.tick()
    assert rec(B) == kept and rec(A) == older, "either may be the failed account's"
    assert rec(C) is None, "turns' list alone held it"
    listed.docs["spare"] = []
    again.tick()
    assert rec(A) is None and rec(B) is None


def test_a_failed_account_stops_no_opencode_record_and_turns_no_claude_account(tmp_path):
    live = opencode_live(tmp_path)
    hosted = Hosted([live])
    w, fake, listed, _homes = several(tmp_path, {"main": [entry(11, A)],
                                                "spare": [entry(12, B)]}, hosted=hosted)
    w.read = Reader()
    w.tick()
    assert rec(OC)["account"] is None
    listed.docs["spare"] = watch.AgentsUnreadable("spare failed")
    w.listings["spare"].ask = True
    hosted.live = []
    w.tick()
    assert rec(OC) is None and rec(B) is not None and w.held == {B}
    hosted.live = [live]
    w.tick()
    assert rec(OC) is not None
    hosted.live = RuntimeError("probe failed")
    listed.docs.update(main=[], spare=[])
    w.listings["main"].ask = True
    w.tick()
    assert rec(A) is None and rec(B) is None and rec(OC) is not None and w.held == {OC}


def test_an_account_that_leaves_the_list_takes_its_records(tmp_path):
    w, _fake, _listed, homes = several(tmp_path, {"main": [entry(11, A)],
                                                 "spare": [entry(12, B)]})
    w.tick()
    w.accounts = lambda: homes[:1]
    w.tick()
    assert set(w.current) == {A} and rec(B) is None and set(w.listings) == {"main"}


# --- sessions no watched account covers -----------------------------------------------------

def hosting(tmp_path, claude_dir, *live, **kw):
    """A watcher of two accounts with empty lists, whose turns lists `live`, each process
    using `claude_dir`."""
    return several(tmp_path, {"main": [], "spare": []}, claude_dir=lambda pid: claude_dir,
                   hosted=Hosted(live or [watch.Live(77, B)]), **kw)


def uncovered_now() -> list:
    return reading_file()["uncovered"]


def test_a_session_in_an_accounts_home_is_that_accounts(tmp_path):
    w, _fake, _listed, _homes = hosting(tmp_path, tmp_path / "main" / ".." / "spare")
    w.tick()
    assert rec(B)["account"] == "spare" and rec(B)["code"] == "no-record"
    assert uncovered_now() == []


@pytest.mark.parametrize("place", ["other", "spare/inner"])
def test_a_session_anywhere_else_is_named_with_it(tmp_path, place):
    claude_dir = tmp_path / place
    w, _fake, _listed, _homes = hosting(tmp_path, claude_dir)
    assert w.tick() == [watch.Live(77, B)], "it keeps the record it would have"
    assert rec(B)["account"] is None and set(w.current) == {B} and w.held == set()
    assert uncovered_now() == [{"session": B, "pid": 77, "folder": str(claude_dir)}]
    assert records.reading()["uncovered"] == uncovered_now()


def test_a_readable_env_decides_over_the_transcripts_place(tmp_path):
    w, fake, _listed, (_main, spare) = hosting(tmp_path, tmp_path / "other")
    write_transcript(B, root=spare.home_dir / "projects",
                     lines=[assistant_line(60, now=fake.t, tier="1h")])
    w.tick()
    assert rec(B)["account"] is None and rec(B)["kind"] == "warm"
    assert uncovered_now() == [], "its record has a clock, so it is timed"


def test_an_unreadable_env_leaves_it_to_the_transcript_then_to_age(tmp_path):
    age = {77: 60, 78: 30 * 60 - 1, 79: 30 * 60}
    w, fake, _listed, (_main, spare) = hosting(
        tmp_path, None, watch.Live(77, A), watch.Live(78, B), watch.Live(79, C),
        started=lambda pid: 1_800_000_000.0 - age[pid])
    write_transcript(A, root=spare.home_dir / "projects")
    w.tick()
    assert [rec(s)["account"] for s in (A, B, C)] == ["spare", None, None]
    assert uncovered_now() == [{"session": C, "pid": 79, "folder": None}]


def test_startless_sessions_need_a_readable_unlisted_claude_dir_and_a_turns_entry(tmp_path):
    claude_dirs = {77: tmp_path / "other", 78: tmp_path / "spare", 79: None}
    w, _fake, _listed, _homes = several(
        tmp_path, {"main": [], "spare": []}, started=lambda pid: None,
        claude_dir=claude_dirs.get,
        hosted=Hosted([watch.Live(77, A), watch.Live(78, B), watch.Live(79, C)]))

    w.tick()
    assert uncovered_now() == [{"session": A, "pid": 77,
                                "folder": str(claude_dirs[77])}]

    w.hosted.live = RuntimeError("probe failed")
    w._ask_turns = True
    w.tick()
    assert uncovered_now() == []


@pytest.mark.parametrize("before", ["other", "spare"])
def test_a_startless_pid_that_passes_to_another_session_gets_that_sessions_claude_dir(
        tmp_path, before):
    claude_dirs = {77: tmp_path / before}
    w, _fake, _listed, _homes = several(
        tmp_path, {"main": [], "spare": []}, started=lambda pid: None,
        claude_dir=claude_dirs.get, hosted=Hosted([watch.Live(77, A)]))
    w.tick()
    assert [e["session"] for e in uncovered_now()] == ([A] if before == "other" else [])

    claude_dirs[77] = tmp_path / "third"
    w.hosted.live = [watch.Live(77, B)]
    w._ask_turns = True
    w.tick()
    assert uncovered_now() == [{"session": B, "pid": 77, "folder": str(claude_dirs[77])}]


def test_an_uncovered_session_goes_with_its_process_whatever_turns_says(tmp_path):
    ended = set()
    w, _fake, _listed, _homes = hosting(
        tmp_path, tmp_path / "other", watch.Live(77, A), watch.Live(78, B),
        alive=lambda pid, at: at == started(pid) and pid not in ended)
    w.tick()
    w.hosted.live = RuntimeError("probe failed")
    w._ask_turns = True
    w.tick()
    assert [e["session"] for e in uncovered_now()] == [A, B], "the last answer is kept"
    ended.add(77)
    w.tick()
    assert [e["session"] for e in uncovered_now()] == [B]
    w.hosted.live = []
    w.tick()
    assert uncovered_now() == []


def test_a_sessions_failed_look_stops_neither_the_tick_nor_the_others(tmp_path):
    def claude_dir(pid):
        if pid == 77:
            raise RuntimeError("no look")
        return tmp_path / "spare"

    w, _fake, _listed, _homes = several(
        tmp_path, {"main": [entry(11, A)], "spare": []}, claude_dir=claude_dir,
        hosted=Hosted([watch.Live(77, B), watch.Live(78, C)]))
    w.tick()
    assert [rec(s)["account"] for s in (A, B, C)] == ["main", None, "spare"]
    assert [e["session"] for e in uncovered_now()] == [B]


def test_a_processs_env_is_read_once_for_its_pid_and_start(tmp_path):
    looks, start = [], {77: 5.0}
    w, _fake, _listed, _homes = several(
        tmp_path, {"main": [], "spare": []}, started=start.get,
        claude_dir=lambda pid: looks.append(pid), hosted=Hosted([watch.Live(77, A),
                                                             watch.Live(77, B)]))
    for _ in range(2 * watch.AGENTS_EVERY):
        w.tick()
    assert looks == [77], "a host's one process runs both"


def test_a_failed_accounts_sessions_are_covered(tmp_path):
    """Its last good list counts as its list, and its home as a watched folder."""
    w, _fake, listed, _homes = several(
        tmp_path, {"main": [], "spare": [entry(12, B)]}, claude_dir=lambda pid: tmp_path / "spare",
        hosted=Hosted([watch.Live(12, B), watch.Live(78, C)]))
    w.tick()
    listed.docs["spare"] = watch.AgentsUnreadable("spare failed")
    w.listings["spare"].ask = True
    w.tick()
    assert w.held == {B} and rec(C)["account"] == "spare" and uncovered_now() == []


def test_sessions_are_named_when_no_account_can_be_listed(tmp_path):
    w, _fake, listed, _homes = hosting(tmp_path, tmp_path / "other")
    listed.docs = dict.fromkeys(listed.docs, watch.AgentsUnreadable("no claude"))
    assert w.tick() == [] and rec(B) is None and w.current is None
    assert [e["session"] for e in uncovered_now()] == [B]
    w.hosted.live = []
    w.tick()
    assert uncovered_now() == [] and w.seen == {}


@pytest.mark.parametrize("env, named", [
    (None, None),
    ({}, None),
    ({"CLAUDE_CONFIG_DIR": "rel/dir"}, None),
    ({"CLAUDE_CONFIG_DIR": "{home}"}, "{home}"),
    ({"CLAUDE_CONFIG_DIR": ""}, "{home}/.claude"),
    ({"CLAUDE_CONFIG_DIR": "~/spare"}, "{home}/spare"),
])
def test_process_claude_dir_reads_the_processs_own_env(monkeypatch, env, named):
    home = str(core_paths.home())
    if env is not None:
        env = {k: v.format(home=home) for k, v in env.items()}
        if env:
            env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"} | env
    monkeypatch.setattr(watch._proc, "process_env", lambda pid: env)
    assert watch.process_claude_dir(5) == (None if named is None
                                       else Path(named.format(home=home)))


def test_a_process_with_no_home_has_no_claude_dir(monkeypatch):
    def none(name, env=None):
        raise LookupError("nothing places the home folder")

    monkeypatch.setattr(watch._proc, "process_env", lambda pid: {"PATH": "x"})
    monkeypatch.setattr(watch.harness_table, "own_dir", none)
    assert watch.process_claude_dir(5) is None


def test_a_real_process_in_an_unlisted_home_is_named_until_it_ends(tmp_path):
    """The whole look on this system: a child's environment, its start time and its end,
    read as the watcher reads a live session's."""
    claude_dir = tmp_path / "unlisted"
    child = subprocess.Popen(
        [sys.executable, "-c", "import sys; print('up', flush=True); sys.stdin.read()"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        env={**os.environ, "CLAUDE_CONFIG_DIR": str(claude_dir)})
    try:
        assert child.stdout.readline().strip() == b"up"
        fake = Fake()
        w = watch.Watcher(agents=Accounts({"main": [], "spare": []}), read=fake.read,
                          now=fake.now, accounts=lambda homes=two_accounts(tmp_path): homes,
                          hosted=Hosted([watch.Live(child.pid, B)]))
        w.tick()
        (named,) = uncovered_now()
        assert (named["session"], named["pid"]) == (B, child.pid)
        assert os.path.normcase(named["folder"]) == os.path.normcase(claude_dir)
        child.stdin.close()
        child.wait(timeout=30)
        w.tick()
        assert uncovered_now() == []
    finally:
        child.kill()
        child.wait(timeout=30)
        child.stdout.close()


@pytest.mark.parametrize("entry_", [
    "x", {"session": 1, "pid": 7, "folder": None}, {"session": B, "pid": True, "folder": None},
    {"session": B, "pid": 7, "folder": 3}, {"session": B, "pid": 7}])
def test_reading_leaves_out_an_uncovered_entry_not_in_the_format(entry_):
    path = records.reading_path()
    path.parent.mkdir(parents=True)
    good = {"session": A, "pid": 7, "folder": None}
    path.write_text(json.dumps({"v": 1, "pid": 7, "tick_at": 10, "listed_at": None,
                                "stale_after": 30, "uncovered": [entry_, {**good, "x": 1}]}))
    assert records.reading()["uncovered"] == [good]


# --- Codex sessions turns hosts ---------------------------------------------------------------

CX = "0190c000-0000-7000-8000-00000000000a"
CX2 = "0190c000-0000-7000-8000-00000000000b"


def test_hosted_sessions_reads_codex_sessions_with_the_hosts_sessions_dir(monkeypatch):
    from types import SimpleNamespace

    sessions_dir = os.path.join("home", "you", ".codex", "sessions")
    listed = [_TurnsSession("codex", 81, CX, {"cache_source": sessions_dir}),
              _TurnsSession("codex", 82, CX2, {"cache_source": ""}),
              _TurnsSession("codex", 83, "t3", {"cache_source": 7}),
              _TurnsSession("codex", 84, "t4"),
              _TurnsSession("codex", None, "t5", {"cache_source": sessions_dir}),
              _TurnsSession("codex", 86, None, {"cache_source": sessions_dir}),
              _TurnsSession("codex", True, "t7")]  # noqa: FBT003 -- a bool is no pid
    api_ = SimpleNamespace(sessions=lambda: listed)
    monkeypatch.setattr(watch.modules, "load",
                        lambda name: SimpleNamespace(ok=name == "turns", api=api_))
    assert watch.hosted_sessions() == [
        watch.Live(81, CX, "codex", cache_source=sessions_dir), watch.Live(82, CX2, "codex"),
        watch.Live(83, "t3", "codex"), watch.Live(84, "t4", "codex")]
    assert all(s.closed for s in listed)


class FakeStore:
    """A stand-in for the read-only drift store: only its file's path is read."""

    def __init__(self, path):
        self.path = Path(path)


class Opener:
    """A drift store opener that counts its calls; `fail` makes it raise."""

    def __init__(self, path, fail=None):
        self.path, self.fail, self.calls = path, fail, 0

    def __call__(self):
        self.calls += 1
        if self.fail is not None:
            raise self.fail
        return FakeStore(self.path)


def codex_live(tmp_path, session=CX, pid=78) -> watch.Live:
    sessions_dir = tmp_path / "codex-home" / "sessions"
    sessions_dir.mkdir(parents=True, exist_ok=True)
    return watch.Live(pid, session, "codex", cache_source=str(sessions_dir))


def cx_watcher(fake, hosted, reader, opener) -> watch.Watcher:
    return watch.Watcher(agents=fake.agents, read=reader, now=fake.now, started=started,
                         hosted=hosted, open_store=opener, **STAND_INS)


@pytest.mark.parametrize("doc", [watch.AgentsUnreadable("no claude"), []],
                         ids=["unreadable", "empty"])
def test_codex_records_are_written_whatever_claude_agents_says(tmp_path, sessions, doc):
    live = codex_live(tmp_path)
    reader = Reader()
    w = cx_watcher(Fake(doc), Hosted([live]), reader, Opener(tmp_path / "drift.json"))
    assert w.tick() == [live]
    record = rec(CX)
    assert (record["harness"], record["pid"], record["ttl"]) == ("codex", 78, 1800.0)
    assert record["account"] is None
    (harness, session, report), = reader.reads
    assert (harness, session, report["cache_source"]) == ("codex", CX, live.cache_source)
    assert isinstance(report["store"], FakeStore)
    assert set(w.current) == {CX}


def test_each_record_leaves_by_its_own_harness_list_alone(root, tmp_path, sessions):
    oc, cx = opencode_live(tmp_path), codex_live(tmp_path)
    hosted = Hosted([oc, cx])
    fake = Fake([entry(11, A)])
    w = cx_watcher(fake, hosted, Reader(), Opener(tmp_path / "drift.json"))
    w.tick()
    assert rec(A) and rec(OC) and rec(CX)
    # Claude's list is read and lacks A; turns' list raises: the hosted records stay.
    fake.doc = []
    hosted.live = RuntimeError("probe failed")
    poke(sessions)
    w.tick()
    assert rec(A) is None and rec(OC) and rec(CX)
    assert w.held == {OC, CX}
    # turns' list is read without the Codex session while Claude's can't be read.
    fake.doc = [entry(12, B)]
    hosted.live = [oc, cx]
    poke(sessions)
    w.tick()
    assert rec(B) is not None
    fake.doc = watch.AgentsUnreadable("exited 1")
    hosted.live = [oc]
    poke(sessions)
    w.tick()
    assert rec(CX) is None and rec(OC) is not None and rec(B) is not None
    hosted.live = []
    poke(sessions)
    w.tick()
    assert rec(OC) is None and rec(B) is not None, "Claude's record stands still"


def test_a_restart_removes_records_on_disk_by_their_own_harness_list(root, tmp_path,
                                                                     sessions):
    oc, cx = opencode_live(tmp_path), codex_live(tmp_path)
    fake = Fake([entry(11, A), entry(12, B)])
    cx_watcher(fake, Hosted([oc, cx]), Reader(), Opener(tmp_path / "drift.json")).tick()
    assert rec(A) and rec(B) and rec(OC) and rec(CX)
    # A new watcher: Claude's list is read without A, and turns' list raises.
    fake.doc = [entry(12, B)]
    w = cx_watcher(fake, Hosted(), Reader(), Opener(tmp_path / "drift.json"))
    w.hosted.live = RuntimeError("probe failed")
    w.tick()
    assert rec(A) is None and rec(B) and rec(OC) and rec(CX)
    # Another: Claude's list can't be read, and turns' list lacks the Codex session.
    fake.doc = watch.AgentsUnreadable("exited 1")
    cx_watcher(fake, Hosted([oc]), Reader(), Opener(tmp_path / "drift.json")).tick()
    assert rec(CX) is None and rec(OC) is not None and rec(B) is not None


def test_a_codex_clock_is_read_once_and_then_only_on_a_change(tmp_path, sessions):
    live = codex_live(tmp_path)
    rollout = (Path(live.cache_source) / "2026" / "10" / "05"
               / f"rollout-2026-10-05T15-55-21-{CX}.jsonl")
    rollout.parent.mkdir(parents=True)
    rollout.write_text("{}\n")
    store_path = tmp_path / "drift.json"
    reader = Reader()
    fake = Fake([])
    w = cx_watcher(fake, Hosted([live]), reader, Opener(store_path))
    for _ in range(7):
        w.tick()
        fake.t += 10
    assert len(reader.reads) == 1, "seven ticks with no change read once"
    rollout.write_text("{}\n{}\n")
    w.tick()
    assert len(reader.reads) == 2, "a changed rollout is read"
    w.tick()
    store_path.write_text('{"entries": []}')
    w.tick()
    assert len(reader.reads) == 3, "a changed drift record is read"
    w.tick()
    other = tmp_path / "other" / "sessions"
    other.mkdir(parents=True)
    w.hosted = Hosted([watch.Live(78, CX, "codex", cache_source=str(other))])
    poke(sessions)
    w.tick()
    assert len(reader.reads) == 4, "a changed reported folder is read"
    assert reader.reads[-1][2]["cache_source"] == str(other)
    reader.clock = Clock("unknown", code="no-record")
    w.tick()
    assert len(reader.reads) == 4
    store_path.write_text('{"entries": [], "n": 1}')
    w.tick()
    w.tick()
    w.tick()
    assert len(reader.reads) == 7, "an unknown read is read again at each tick"


def test_a_codex_session_with_no_sessions_dir_has_a_record_with_no_clock(tmp_path, sessions):
    fake = Fake([])
    w = watch.Watcher(agents=fake.agents, now=fake.now, started=started,
                      hosted=Hosted([watch.Live(78, CX, "codex")]), **STAND_INS)
    w.tick()
    record = rec(CX)
    assert (record["kind"], record["code"], record["ttl"], record["last_request"]) == (
        "unknown", "no-source", None, None)


def test_a_codex_id_that_cannot_name_a_file_gets_no_record(tmp_path, sessions, caplog):
    bad = watch.Live(78, "../x", "codex", cache_source=str(tmp_path))
    reader = Reader()
    w = cx_watcher(Fake([]), Hosted([bad]), reader, Opener(tmp_path / "drift.json"))
    with caplog.at_level(logging.WARNING, logger="moxi.cache"):
        w.tick()
        w.tick()
    assert reader.reads == [] and not w.current
    assert not list(records.record_dir().glob("*.json"))
    lines = [r.getMessage() for r in caplog.records]
    assert lines == ["turns listed a Codex session id that cannot name a record file "
                     "('../x'); it gets no clock record"]


# --- Codex: a real rollout and a real read-only store ----------------------------------------

def sol_rollout(tmp_path):
    """A `gpt-5.6-sol` thread under a Codex sessions folder, its one request 600 s before
    the clock tests' NOW, in Codex 0.153.0's shapes; and that NOW."""
    from test_codex_clock import NOW as CX_NOW
    from test_codex_clock import Rollout

    sessions_dir = tmp_path / "codex-home" / "sessions"
    sessions_dir.mkdir(parents=True, exist_ok=True)
    Rollout(CX).turn("t1", CX_NOW - 605, model="gpt-5.6-sol").write(sessions_dir)
    return watch.Live(78, CX, "codex", cache_source=str(sessions_dir)), CX_NOW


def test_a_measured_codex_model_reads_through_a_read_only_store(tmp_path, sessions):
    from moxi_cache import drift, table
    from test_codex_clock import entry as drift_entry

    live, now = sol_rollout(tmp_path)
    shipped = table.load_table().lookup("codex", "openai", "gpt-5.6-sol").seconds
    fake = Fake([], now=now)
    w = watch.Watcher(agents=fake.agents, now=fake.now, started=started,
                      hosted=Hosted([live]), **STAND_INS)
    w.tick()
    assert (rec(CX)["kind"], rec(CX)["ttl"]) == ("warm", shipped)
    assert w.store is not None and w.store.learning is False
    assert not drift.record_path().exists() and not drift.lock_path().exists()
    drift.write(drift.record_path(), [drift_entry(1800)])
    fake.t += 10
    w.tick()
    assert (rec(CX)["kind"], rec(CX)["ttl"]) == ("warm", 1800), "the lowering is read"
    assert not drift.lock_path().exists(), "no learning lock is taken"


def test_a_drift_store_that_will_not_open_is_logged_once_and_tried_again(tmp_path, sessions,
                                                                        caplog):
    live, now = sol_rollout(tmp_path)
    fake = Fake([], now=now)
    opener = Opener(tmp_path / "drift.json", fail=OSError("no state dir"))
    w = watch.Watcher(agents=fake.agents, now=fake.now, started=started,
                      hosted=Hosted([live]), open_store=opener, **STAND_INS)
    with caplog.at_level(logging.WARNING, logger="moxi.cache"):
        w.tick()
        fake.t += 10
        w.tick()
    assert (rec(CX)["kind"], rec(CX)["code"]) == ("unknown", "no-drift-record")
    assert opener.calls == 2, "each tick tries again"
    lines = [r.getMessage() for r in caplog.records]
    assert lines == ["cannot open the cache drift record (OSError: no state dir); Codex "
                     "sessions on a measured model read unknown until it opens"]
    w.open_store = watch.read_only_store
    w.tick()
    assert rec(CX)["kind"] == "warm"
