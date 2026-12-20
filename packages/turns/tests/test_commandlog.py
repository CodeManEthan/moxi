"""The command record: a taken line and a settled line per command, a command never
settled leaving its taken line alone, a command settled before it was taken leaving its
settled line alone, and the bounds (the newest lines per session, old files removed at
the next write)."""

from __future__ import annotations

import json
import os
import time

from moxi_turns import commandlog, module
from moxi_turns.commandlog import KEEP_DAYS, KEEP_LINES, CommandLog
from moxi_turns.harness import CommandRequest
from moxi_turns.results import Failed, Passed, Ran, Refused

#: The tests' clock: the real one at import, since the age bound reads files' real times.
NOW = round(time.time(), 3)


def lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def test_a_command_writes_a_taken_line_then_a_settled_line_with_its_result(tmp_path):
    log = CommandLog(tmp_path, now=lambda: NOW)
    request = CommandRequest("n-c1", "clear")
    log.taken(request, "s-1")
    log.settled(request, Ran("s-2"))
    got = lines(tmp_path / "s-1.jsonl")
    assert got == [
        {"at": NOW, "line": "taken", "request": "n-c1", "command": "clear",
         "stop_shells": False, "session": "s-1"},
        {"at": NOW, "line": "settled", "request": "n-c1", "command": "clear",
         "stop_shells": False, "session": "s-1",
         "result": {"kind": "ran", "new_session_id": "s-2", "shells": None,
                    "warning": None}},
    ]


def test_each_result_is_kept_in_its_wire_form(tmp_path):
    log = CommandLog(tmp_path, now=lambda: NOW)
    for number, result in enumerate([Passed(), Failed("expired: x"), Refused("draft")]):
        request = CommandRequest(f"n-c{number}", "exit", stop_shells=False)
        log.taken(request, "s-1")
        log.settled(request, result)
    settled = [x["result"] for x in lines(tmp_path / "s-1.jsonl") if x["line"] == "settled"]
    assert settled == [{"kind": "passed", "warning": None},
                       {"kind": "failed", "reason": "expired: x"},
                       {"kind": "refused", "reason": "draft"}]


def test_a_command_never_settled_leaves_only_its_taken_line(tmp_path):
    log = CommandLog(tmp_path, now=lambda: NOW)
    log.taken(CommandRequest("n-c1", "compact", stop_shells=True), "s-1")
    got = lines(tmp_path / "s-1.jsonl")
    assert [x["line"] for x in got] == ["taken"]
    assert got[0]["command"] == "compact" and got[0]["stop_shells"] is True


def test_a_settle_for_a_command_not_taken_is_written_alone_marked_so(tmp_path):
    log = CommandLog(tmp_path, now=lambda: NOW)
    log.settled(CommandRequest("n-c9", "compact"), Failed("expired: x"), "s-1")
    assert lines(tmp_path / "s-1.jsonl") == [
        {"at": NOW, "line": "settled", "request": "n-c9", "command": "compact",
         "stop_shells": False, "session": "s-1", "taken": False,
         "result": {"kind": "failed", "reason": "expired: x"}}]


def test_a_taken_commands_settled_line_carries_no_taken_mark(tmp_path):
    log = CommandLog(tmp_path, now=lambda: NOW)
    request = CommandRequest("n-c1", "clear")
    log.taken(request, "s-1")
    log.settled(request, Ran("s-2"), "s-2")
    got = lines(tmp_path / "s-1.jsonl")
    assert [x["line"] for x in got] == ["taken", "settled"]
    assert all("taken" not in x for x in got)
    assert not (tmp_path / "s-2.jsonl").exists()


def test_a_settled_line_goes_to_the_file_its_taken_line_went_to(tmp_path):
    log = CommandLog(tmp_path, now=lambda: NOW)
    request = CommandRequest("n-c1", "clear")
    log.taken(request, "s-1")
    log.settled(request, Ran("s-2"))
    assert [p.name for p in tmp_path.glob("*.jsonl")] == ["s-1.jsonl"]


def test_each_session_file_keeps_its_newest_lines(tmp_path):
    log = CommandLog(tmp_path, now=lambda: NOW)
    for number in range(KEEP_LINES // 2 + 10):
        request = CommandRequest(f"n-c{number}", "clear")
        log.taken(request, "s-1")
        log.settled(request, Ran("s-2"))
    log.taken(CommandRequest("other", "exit"), "s-other")
    got = lines(tmp_path / "s-1.jsonl")
    assert len(got) == KEEP_LINES
    assert got[0]["request"] == "n-c10" and got[0]["line"] == "taken"
    assert got[-1] == {**got[-1], "request": f"n-c{KEEP_LINES // 2 + 9}", "line": "settled"}
    assert len(lines(tmp_path / "s-other.jsonl")) == 1


def test_files_older_than_the_bound_go_at_the_next_write(tmp_path):
    log = CommandLog(tmp_path, now=lambda: NOW)
    log.taken(CommandRequest("old", "clear"), "s-old")
    log.taken(CommandRequest("fresh", "clear"), "s-fresh")
    old = NOW - KEEP_DAYS * 86400 - 60
    fresh = NOW - KEEP_DAYS * 86400 + 3600
    for name in ("s-old.jsonl", "s-old.jsonl.lock"):
        os.utime(tmp_path / name, (old, old))
    os.utime(tmp_path / "s-fresh.jsonl", (fresh, fresh))
    (tmp_path / "not-a-record.txt").write_text("kept")
    os.utime(tmp_path / "not-a-record.txt", (old, old))
    assert (tmp_path / "s-old.jsonl").exists()      # nothing goes before a write
    log.taken(CommandRequest("new", "exit"), "s-new")
    assert not (tmp_path / "s-old.jsonl").exists()
    assert not (tmp_path / "s-old.jsonl.lock").exists()
    assert (tmp_path / "s-fresh.jsonl").exists()
    assert (tmp_path / "s-new.jsonl").exists()
    assert (tmp_path / "not-a-record.txt").exists()


def test_a_write_that_fails_costs_a_log_line_not_the_command(tmp_path, caplog):
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the folder goes")
    log = CommandLog(blocked, now=lambda: NOW)
    request = CommandRequest("n-c1", "clear")
    log.taken(request, "s-1")
    log.settled(request, Ran("s-2"))
    assert "could not be written" in caplog.text


def test_file_names_are_the_session_id_or_a_digest_of_it():
    assert commandlog.file_name("0b6f-4e2a") == "0b6f-4e2a.jsonl"
    assert commandlog.file_name(None) == "no-session.jsonl"
    odd = commandlog.file_name("../up")
    assert odd.startswith("id-") and odd.endswith(".jsonl") and "/" not in odd
    assert commandlog.file_name("no-session") != "no-session.jsonl"


def test_the_store_is_declared_under_turns_state(monkeypatch, tmp_path):
    monkeypatch.setenv("MOXI_TURNS_STATE_HOME", str(tmp_path))
    entry = module.STORES[commandlog.STORE]
    assert entry["root"] == "state" and entry["path"] == commandlog.DIR
    assert entry["retention"] == f"{KEEP_DAYS}d"
    found = commandlog.store_dir()
    assert found.name == commandlog.DIR and found.is_relative_to(tmp_path)
