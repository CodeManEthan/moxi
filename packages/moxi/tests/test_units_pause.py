"""The pause records: `moxi.units.put_pause`, `end_pauses`, `end_all_pauses`, `pauses`,
`pause_records`, `pause_of` and `has_run_out`, and that the gate reads what they write."""

from __future__ import annotations

import json
import sys
import time

import pytest

from moxi import files, run, times, units
from moxi_dev.testing import time_settings

AGENT = {"name": "agent-a", "session": "s-1"}
OTHER = {"name": "agent-b"}


def by_name(name):
    return lambda entry: entry["by"].get("name") == name


def record(name="snapshot"):
    return json.loads(run.pause_path("demo", name).read_text())


def test_an_entry_put_is_what_the_gate_reads():
    until = time.time() + 600
    assert units.put_pause("demo", "snapshot", until=until, by=AGENT, why="update") == []
    [entry] = units.pauses("demo", "snapshot")
    assert (entry["until"], entry["by"], entry["why"]) == (until, AGENT, "update")
    assert isinstance(entry["at"], float)
    entries, why = run.read_pause("demo", "snapshot")
    assert (entries, why) == ([entry], "")
    assert run.is_paused(entries, time.time())


def test_put_again_replaces_and_gives_back_what_it_removed_run_out_ones_included():
    now = time.time()
    units.put_pause("demo", "snapshot", until=now - 5, by=AGENT, why="old", at=now - 60)
    units.put_pause("demo", "snapshot", until=None, by=OTHER, why="kept")
    removed = units.put_pause("demo", "snapshot", until=now + 60, by=AGENT, why="new",
                              replacing=by_name("agent-a"))
    assert [e["why"] for e in removed] == ["old"]
    assert units.has_run_out(removed[0])
    assert [e["why"] for e in units.pauses("demo", "snapshot")] == ["kept", "new"]


def test_end_by_a_match_gives_back_each_entry_and_keeps_an_empty_file():
    now = time.time()
    units.put_pause("demo", "snapshot", until=now - 1, by=AGENT, why="ran out")
    units.put_pause("demo", "snapshot", until=None, by=OTHER, why="kept")
    removed = units.end_pauses("demo", "snapshot", by_name("agent-a"))
    assert [e["why"] for e in removed] == ["ran out"]
    assert units.end_pauses("demo", "snapshot", by_name("nobody")) == []
    assert [e["why"] for e in units.end_all_pauses("demo", "snapshot")] == ["kept"]
    assert record() == {"entries": []}
    assert units.pauses("demo", "snapshot") == []


def test_ending_where_there_is_no_record_writes_nothing():
    assert units.end_pauses("demo", "snapshot", lambda entry: True) == []
    assert units.end_all_pauses("demo", "snapshot") == []
    assert not run.pause_path("demo", "snapshot").exists()
    assert units.pauses("demo", "snapshot") == []


@pytest.mark.parametrize("text", ["{", '{"entries": [{"until": "soon"}]}', "[]"])
def test_a_record_that_cant_be_read_is_refused_and_only_force_writes_over_it(text):
    path = run.pause_path("demo", "snapshot")
    files.atomic_write(path, text)
    for call in (lambda: units.pauses("demo", "snapshot"),
                 lambda: units.put_pause("demo", "snapshot", until=None, by=AGENT, why=""),
                 lambda: units.end_pauses("demo", "snapshot", lambda entry: True),
                 lambda: units.end_all_pauses("demo", "snapshot")):
        with pytest.raises(units.PauseUnreadable) as caught:
            call()
        assert caught.value.path == str(path) and str(path) in caught.value.text
    assert path.read_text() == text
    assert units.end_all_pauses("demo", "snapshot", force=True) == []
    assert record() == {"entries": []}


@pytest.mark.parametrize("bad", [
    {"until": "soon"}, {"until": True}, {"until": float("inf")},
    {"by": {"name": 3}}, {"why": None},
])
def test_an_entry_the_gate_couldnt_read_is_never_written(bad):
    entry = {"until": None, "by": AGENT, "why": "", **bad}
    with pytest.raises(ValueError):
        units.put_pause("demo", "snapshot", **entry)
    assert not run.pause_path("demo", "snapshot").exists()


@pytest.mark.parametrize("module, name", [("Demo", "snapshot"), ("demo", "a/b"),
                                          ("demo", "")])
def test_a_bad_record_name_is_refused(module, name):
    with pytest.raises(ValueError):
        units.put_pause(module, name, until=None, by=AGENT, why="")
    with pytest.raises(ValueError):
        units.pauses(module, name)


def test_pause_records_lists_each_file_with_an_entry_or_a_fault():
    now = time.time()
    units.put_pause("demo", "snapshot", until=now - 1, by=AGENT, why="ran out")
    units.put_pause("demo", "two-words", until=None, by=AGENT, why="kept")
    units.put_pause("other", "watch", until=None, by=AGENT, why="")
    units.end_all_pauses("other", "watch")                         # an empty list
    files.atomic_write(run.pause_path("demo", "broken"), "{")
    pauses_dir = run.pause_path("demo", "x").parent
    (pauses_dir / "not-a-Name.json").write_text('{"entries": []}')
    (pauses_dir / "notes.txt").write_text("")
    got = units.pause_records()
    assert [(r.module, r.name) for r in got] == [("demo", "broken"), ("demo", "snapshot"),
                                                 ("demo", "two-words")]
    broken, snapshot, two = got
    assert broken.entries is None and "broken" in broken.problem
    assert broken.path == str(run.pause_path("demo", "broken"))
    assert [e["why"] for e in snapshot.entries] == ["ran out"]
    assert two.entries[0]["until"] is None


def test_with_no_record_at_all_nothing_is_listed():
    assert units.pause_records() == []


def test_has_run_out():
    assert units.has_run_out({"until": 10.0}, at=10.0)
    assert not units.has_run_out({"until": 10.0}, at=9.0)
    assert not units.has_run_out({"until": None}, at=1e12)


def test_pause_of_says_each_standing_entry_and_its_level():
    time_settings("UTC", "24-hour")
    now = time.time()
    assert units.pause_of("demo", "snapshot") is None
    units.put_pause("demo", "snapshot", until=now - 1, by=AGENT, why="")
    assert units.pause_of("demo", "snapshot") is None              # ran out: no pause
    until = now + 3600
    units.put_pause("demo", "snapshot", until=until, by=AGENT, why="")
    got = units.pause_of("demo", "snapshot", at=now)
    assert got.level == "off"
    assert got.text == f"paused until {times.near(until, now=now)} by agent-a"
    assert got.file == str(run.pause_path("demo", "snapshot"))
    units.put_pause("demo", "snapshot", until=None, by={"session": "s-9", "harness": "codex"},
                    why="the proof failed")
    got = units.pause_of("demo", "snapshot", at=now)
    assert got.level == "warn" and len(got.entries) == 2
    assert got.text.endswith("; kept off by s-9 codex: the proof failed")


def test_pause_of_a_record_that_cant_be_read_fails_and_names_it():
    path = run.pause_path("demo", "snapshot")
    files.atomic_write(path, '{"entries": 3}')
    got = units.pause_of("demo", "snapshot")
    assert got.level == "fail" and got.entries == ()
    assert str(path) in got.text and got.file == str(path)


@pytest.mark.skipif(sys.platform == "win32", reason="file modes are POSIX's")
def test_a_record_is_written_private():
    units.put_pause("demo", "snapshot", until=None, by=AGENT, why="")
    assert run.pause_path("demo", "snapshot").stat().st_mode & 0o077 == 0
