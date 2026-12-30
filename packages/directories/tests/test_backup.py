"""The backup pass: the walk and its fingerprint, the command, the taken state, the two
locks, the settle minute, the 24-hour bound, retries and the retry wait, the timeout, a
missing program, the emptied log, the records, the root's marker and the first backup by
hand, settings read again, and the trigger."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace

import pytest

import moxi.doctor
from moxi import files
from moxi.terminal import pasted_line

from moxi_directories import backup, kinds, state

from dirs_kit import home, set_row, unset_row

#: A command that writes its arguments and working directory to `ran.json` there, and
#: exits with the code in `MOXI_TEST_EXIT` (0 when unset).
RECORDER = ("import json, os, sys; "
            "open('ran.json', 'a').write(json.dumps([os.getcwd(), sys.argv[1:]]) + '\\n'); "
            "print('a line of output'); "
            "sys.exit(int(os.environ.get('MOXI_TEST_EXIT', '0')))")


def media_root():
    return home() / "media"


def recorder(*extra: str) -> str:
    return json.dumps([sys.executable, "-c", RECORDER, *extra])


def runs() -> list:
    ran = state.state_dir() / "ran.json"
    if not ran.exists():
        return []
    return [json.loads(line) for line in ran.read_text().splitlines()]


def records() -> dict:
    found = moxi.doctor._path("directories")
    return json.loads(found.read_text()) if found.exists() else {}


def media():
    return kinds.get("media")


def with_files(*names: str):
    for name in names:
        target = media_root() / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(name, encoding="utf-8")


def agree(notice) -> bool:
    """A yes to a run by hand's `NewRoot`, as a person gives one."""
    return True


def first_backup() -> backup.Outcome:
    """Kind media's first backup, by hand with a word: an automatic pass runs nothing on
    a root no backup has taken."""
    return backup.by_hand("media", on_new_root=agree)


@contextmanager
def held_elsewhere(path):
    """Hold lock `path` in another process for the block; gives the holder's own pid,
    which on Windows is not `Popen.pid` when `sys.executable` is a venv's launcher."""
    code = ("import os, sys, moxi.files\n"
            "with moxi.files.lock(sys.argv[1]):\n"
            "    print('held', os.getpid(), flush=True)\n"
            "    sys.stdin.read()\n")
    proc = subprocess.Popen([sys.executable, "-c", code, str(path)], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True)
    try:
        said, pid = proc.stdout.readline().split()
        assert said == "held"
        yield SimpleNamespace(pid=int(pid))
    finally:
        proc.stdin.close()
        proc.wait(timeout=20)


# --- the walk ----------------------------------------------------------------------------

def test_the_walk_counts_files_and_bytes_and_skips_the_marker():
    assert backup.walk(media_root()) is None
    with_files("code/alpha/a.png", "code/alpha/b/c.png", "code/beta/d.mp4")
    first = backup.walk(media_root())
    assert (first.files, first.size_bytes) == (3, 16 + 18 + 15)
    assert first.dir_bytes[("code",)] == 49
    assert first.dir_bytes[("code", "alpha")] == 34
    state.write_marker(media_root())
    assert backup.walk(media_root()) == first


def test_the_walk_follows_no_link(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "big.bin").write_bytes(b"x" * 1000)
    with_files("a.png")
    (media_root() / "link").symlink_to(outside)
    assert backup.walk(media_root()).files == 2  # the file and the link itself
    assert backup.walk(media_root()).size_bytes < 1000


def test_the_walk_takes_a_windows_name_surrogate_as_a_link(monkeypatch):
    with_files("a.png", "junction/b.png")
    real_lstat = os.lstat

    def lstat(path):
        found = real_lstat(path)
        if os.path.basename(path) != "junction":
            return found
        return SimpleNamespace(st_mode=found.st_mode, st_size=0, st_mtime_ns=0, st_ino=0,
                               st_ctime_ns=0, st_reparse_tag=0xA0000003)

    monkeypatch.setattr(backup.os, "lstat", lstat)
    found = backup.walk(media_root())
    assert found.files == 2  # the file and the junction itself
    assert found.size_bytes == 5
    assert ("junction",) not in found.dir_bytes


@pytest.mark.skipif(os.name != "nt", reason="directory junctions are Windows's")
def test_the_walk_follows_no_junction(tmp_path):
    import _winapi

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "big.bin").write_bytes(b"x" * 1000)
    with_files("a.png")
    _winapi.CreateJunction(str(outside), str(media_root() / "out"))
    _winapi.CreateJunction(str(media_root()), str(media_root() / "loop"))
    found = backup.walk(media_root())
    assert (found.files, found.size_bytes) == (3, 5)  # the file and the two junctions


def test_a_name_with_an_unpaired_surrogate_has_a_line_and_is_odd():
    assert backup._odd("a\ud800b") and backup._odd("a\udcffb")
    assert not backup._odd("caf\u00e9")
    lone = backup._line(("a\ud800b",), "1 2 3")
    assert lone != backup._line(("a\ud801b",), "1 2 3")
    assert backup._line(("a\udcffb",), "1") == b"a\xffb\x001\n"


@pytest.mark.skipif(os.name != "nt", reason="NTFS names are UTF-16")
def test_the_walk_takes_a_windows_name_with_an_unpaired_surrogate():
    with_files("a.png")
    (media_root() / "odd\ud800.png").write_bytes(b"y" * 5)
    found = backup.walk(media_root())
    assert (found.files, found.odd_names) == (2, 1)
    (media_root() / "odd\ud800.png").write_bytes(b"y" * 6)
    assert backup.walk(media_root()).fingerprint != found.fingerprint


@pytest.mark.skipif(sys.platform != "linux", reason="Linux names are bytes")
def test_the_walk_counts_a_linux_name_that_is_not_utf8():
    with_files("a.png")
    with open(os.fsencode(media_root()) + b"/odd\xff.png", "wb") as fh:
        fh.write(b"y" * 5)
    found = backup.walk(media_root())
    assert (found.files, found.size_bytes, found.odd_names) == (2, 10, 1)


@pytest.mark.skipif(os.name == "nt", reason="Windows has no change time in os.stat")
def test_a_same_size_replacement_under_a_kept_modified_time_moves_the_fingerprint():
    with_files("a.png")
    target = media_root() / "a.png"
    before_stat = target.stat()
    before = backup.walk(media_root())
    with open(target, "r+b") as fh:
        fh.write(b"Z")
    os.utime(target, ns=(before_stat.st_atime_ns, before_stat.st_mtime_ns))
    after_stat = target.stat()
    assert (after_stat.st_size, after_stat.st_mtime_ns) == (before_stat.st_size,
                                                            before_stat.st_mtime_ns)
    assert backup.walk(media_root()).fingerprint != before.fingerprint


# --- one go-round ------------------------------------------------------------------------

def test_a_run_replaces_placeholders_as_literal_text_in_the_state_dir():
    set_row("media.backup", recorder("{root}", "{name}", "{other}", "x{root}y", "~/x"))
    with_files("a.png")
    outcome = first_backup()
    assert outcome.state == "taken"
    [(cwd, args)] = runs()
    assert os.path.samefile(cwd, state.state_dir())
    root = str(media_root())
    assert args == [root, "media", "{other}", f"x{root}y", "~/x"]


def test_a_taken_state_records_the_walk_root_command_and_marker_and_clears_the_record():
    moxi.doctor.record("directories", "old", key="backup.media")
    set_row("media.backup", recorder())
    with_files("a.png")
    first_backup()
    taken = state.read("media")["taken"]
    assert taken["root"] == str(media_root())
    assert taken["fingerprint"] == backup.walk(media_root()).fingerprint
    assert taken["command"] == json.loads(recorder())
    assert taken["marker"] == state.read_marker(media_root())
    assert taken["files"] == 1
    assert "backup.media" not in records()


def test_an_unchanged_walk_runs_nothing_and_a_change_runs_again():
    set_row("media.backup", recorder())
    with_files("a.png")
    first_backup()
    assert backup.go_round(media(), automatic=True).state == "skipped"
    assert len(runs()) == 1
    with_files("b.png")
    assert backup.go_round(media(), automatic=True).state == "taken"
    assert len(runs()) == 2


def test_a_changed_command_on_the_same_marked_root_runs_by_itself():
    set_row("media.backup", recorder())
    with_files("a.png")
    first_backup()
    set_row("media.backup", recorder("new-remote"))
    assert backup.go_round(media(), automatic=True).state == "taken"
    assert runs()[-1][1] == ["new-remote"]


def test_an_unchanged_walk_holds_24_hours(monkeypatch):
    set_row("media.backup", recorder())
    with_files("a.png")
    first_backup()
    taken_at = state.read("media")["taken"]["at"]
    monkeypatch.setattr(backup, "_now", lambda: taken_at + backup.STALE_S - 1)
    assert backup.go_round(media(), automatic=True).state == "skipped"
    monkeypatch.setattr(backup, "_now", lambda: taken_at + backup.STALE_S + 1)
    assert backup.go_round(media(), automatic=True).state == "taken"


def test_no_command_a_missing_root_and_backed_up_elsewhere_run_nothing_but_measure():
    set_row("media.cap_mib", "1")
    assert backup.go_round(media(), automatic=True).state == "skipped"
    with_files("a.png")
    assert backup.go_round(media(), automatic=True).detail == "no backup command"
    assert state.read("media")["measured"]["bytes"] == 5
    set_row("media.backed_up_elsewhere", "true")
    assert backup.go_round(media(), automatic=True).detail == "backed up elsewhere"
    assert runs() == []


def test_a_hand_edited_kind_with_both_runs_no_command():
    from dirs_kit import write_kinds

    write_kinds(f"[media]\nbackup = {recorder()}\nbacked_up_elsewhere = true\n")
    with_files("a.png")
    assert backup.go_round(media(), automatic=True).state == "skipped"
    assert runs() == []


def test_a_failure_is_recorded_and_the_retry_wait_holds_an_automatic_pass(monkeypatch):
    set_row("media.backup", recorder())
    with_files("a.png")
    first_backup()
    with_files("b.png")
    monkeypatch.setenv("MOXI_TEST_EXIT", "3")
    outcome = backup.go_round(media(), automatic=True)
    assert (outcome.state, outcome.detail) == ("failed", "exited 3: a line of output")
    assert state.read("media")["failed"]["reason"] == "exited 3: a line of output"
    record = records()["backup.media"]
    assert record["problem"] == "The last backup run of this directory kind failed"
    assert record["fix_words"] == "Mend what the reason names, then back it up again by hand"
    assert record["fix_command"] == ["moxi", "directories", "backup", "media"]
    assert record["fix"] == ("Mend what the reason names, then back it up again by hand. "
                             "Run: " + pasted_line(["moxi", "directories", "backup", "media"]))
    assert backup.go_round(media(), automatic=True).state == "skipped"
    assert backup.go_round(media(), automatic=True, retry_wait=False).state == "failed"
    monkeypatch.setenv("MOXI_TEST_EXIT", "0")
    assert backup.go_round(media(), automatic=True, retry_wait=False).state == "taken"
    assert "failed" not in state.read("media")
    assert "backup.media" not in records()


def test_a_missing_program_fails_with_the_fix():
    set_row("media.backup", '["no-such-backup-program-here", "{root}"]')
    with_files("a.png")
    outcome = first_backup()
    assert outcome.state == "failed"
    assert "no-such-backup-program-here is not found on this PATH" in outcome.detail


def test_a_run_past_its_timeout_is_stopped_and_fails():
    set_row("media.backup", json.dumps([sys.executable, "-c",
                                        "import time; time.sleep(30)"]))
    with_files("a.png")
    kind = replace(media(), backup_timeout_minutes=0.02)
    outcome = backup.go_round(kind, automatic=False)
    assert outcome.state == "failed"
    assert outcome.detail.startswith("stopped after")


def test_the_log_holds_the_last_run_only():
    set_row("media.backup", recorder())
    with_files("a.png")
    first_backup()
    with_files("b.png")
    backup.go_round(media(), automatic=True)
    assert state.log_file("media").read_text().splitlines() == ["a line of output"]


# --- the root's marker -------------------------------------------------------------------

def test_a_root_missing_its_marker_is_refused_until_backed_up_by_hand_with_a_word():
    set_row("media.backup", recorder())
    with_files("a.png")
    first_backup()
    for name in os.listdir(media_root()):
        target = media_root() / name
        target.unlink()  # the disk is gone: an empty folder is left
    outcome = backup.go_round(media(), automatic=True)
    assert outcome.state == "refused"
    assert state.MARKER in outcome.detail
    assert len(runs()) == 1
    assert "not the folder last backed up" in records()["backup.media"]["text"]
    record = records()["backup.media"]
    assert record["problem"] == backup.MARKER_PROBLEM == (
        "The root folder is not the folder last backed up, perhaps a disk not mounted, so "
        "passes run nothing")
    assert record["fix_words"] == record["fix"] == backup.marker_words(media())
    assert "fix_command" not in record
    stopped = backup.by_hand("media")
    assert stopped.state == "asked" and backup.marker_fix(media()) in stopped.detail
    assert len(runs()) == 1
    assert backup.by_hand("media", on_new_root=agree).state == "taken"
    assert state.read_marker(media_root()) == state.read("media")["taken"]["marker"]
    assert "backup.media" not in records()


def test_a_new_root_runs_nothing_by_itself_until_a_backup_by_hand():
    set_row("media.backup", recorder())
    with_files("a.png")
    first_backup()
    set_row("media.root", "~/media-new")
    (home() / "media-new").mkdir()
    (home() / "media-new" / "x.png").write_text("x")
    outcome = backup.go_round(media(), automatic=True)
    assert outcome.state == "asked"
    assert f"the root is now {home() / 'media-new'}" in outcome.detail
    assert "moxi directories backup media by hand" in outcome.detail
    held = state.read("media")
    assert held["asked"]["root"] == str(home() / "media-new")
    assert "failed" not in held and "backup.media" not in records()
    assert len(runs()) == 1
    assert backup.by_hand("media", on_new_root=agree).state == "taken"
    assert "asked" not in state.read("media")
    assert backup.go_round(media(), automatic=True).state == "skipped"
    assert len(runs()) == 2


# --- settings read again -----------------------------------------------------------------

def test_a_failure_after_the_kind_turns_to_backed_up_elsewhere_writes_no_record(
        monkeypatch):
    set_row("media.backup", recorder())
    with_files("a.png")

    def failing(kind):
        unset_row("media.backup")
        set_row("media.backed_up_elsewhere", "true")
        return False, "exited 1"

    monkeypatch.setattr(backup, "_run", failing)
    assert backup.go_round(media(), automatic=False).state == "skipped"
    assert "failed" not in state.read("media")
    assert "backup.media" not in records()


def test_retries_twice_more_after_the_retry_wait_and_stops_when_settings_change(
        monkeypatch):
    set_row("media.backup", recorder())
    set_row("media.backup_retry_minutes", "7")
    with_files("a.png")
    first_backup()
    with_files("b.png")
    monkeypatch.setenv("MOXI_TEST_EXIT", "1")
    slept = []
    monkeypatch.setattr(backup, "_sleep", slept.append)
    assert backup.run_pass("media", settle=False) == 1
    assert len(runs()) == 4
    assert slept == [420.0, 420.0]

    slept.clear()

    def turn_off(seconds):
        slept.append(seconds)
        unset_row("media.backup")
        set_row("media.backed_up_elsewhere", "true")

    monkeypatch.setattr(backup, "_sleep", turn_off)
    set_row("media.backed_up_elsewhere", "false")
    unset_row("media.backed_up_elsewhere")
    set_row("media.backup", recorder("again"))
    state.change("media", lambda held: {k: v for k, v in held.items() if k != "failed"})
    assert backup.run_pass("media", settle=False) == 0
    assert len(runs()) == 5
    assert "backup.media" not in records()


# --- the two locks and the settle minute ---------------------------------------------------

def test_a_pass_exits_when_another_holds_the_wait_lock():
    set_row("media.backup", recorder())
    with_files("a.png")
    with held_elsewhere(backup.wait_lock("media")):
        assert backup.run_pass("media", settle=False) == 0
    assert runs() == []


def test_a_turn_in_the_settle_minute_starts_nothing_and_its_change_is_walked(monkeypatch):
    set_row("media.backup", recorder())
    with_files("a.png")
    first_backup()
    spawned = []
    monkeypatch.setattr(backup, "_spawn", lambda name, *, settle: spawned.append(name))
    slept = []

    def settle_minute(seconds):
        slept.append(seconds)
        assert backup.wait_lock_held("media")
        with_files("made-in-the-turn.png")
        backup.fire(SimpleNamespace(event="turn"))

    monkeypatch.setattr(backup, "_sleep", settle_minute)
    assert backup.run_pass("media", settle=True) == 0
    assert slept == [backup.SETTLE_S]
    assert spawned == []
    assert state.read("media")["taken"]["files"] == 2
    assert not backup.wait_lock_held("media")


def test_a_pass_waits_for_the_run_lock_and_lets_go_of_the_wait_lock_first(monkeypatch):
    set_row("media.backup", recorder())
    with_files("a.png")
    seen = []
    real = files.lock

    def watching(path, **kw):
        if str(path).endswith(".run"):
            seen.append(("run", kw.get("timeout_s"), backup.wait_lock_held("media")))
        return real(path, **kw)

    monkeypatch.setattr(files, "lock", watching)
    backup.run_pass("media", settle=False)
    # The run lock is asked for while the wait lock is still held, with no timeout.
    assert seen == [("run", None, True)]


def test_by_hand_exits_on_a_held_run_lock_and_says_so_for_a_kind_backed_up_elsewhere():
    set_row("media.backup", recorder())
    with_files("a.png")
    with held_elsewhere(backup.run_lock("media")), pytest.raises(files.LockTimeout):
        backup.by_hand("media")
    moxi.doctor.record("directories", "old", key="backup.media")
    unset_row("media.backup")
    set_row("media.backed_up_elsewhere", "true")
    assert "backed up outside Moxi" in backup.by_hand("media").detail
    assert "backup.media" not in records()
    assert runs() == []


def test_by_hand_runs_an_unchanged_root_again_with_no_word():
    set_row("media.backup", recorder())
    with_files("a.png")
    first_backup()
    assert backup.by_hand("media").state == "taken"
    assert len(runs()) == 2


# --- the trigger and the timer -------------------------------------------------------------

def test_fire_starts_a_settling_pass_for_each_kind_with_a_command_or_a_cap(monkeypatch):
    spawned = []
    monkeypatch.setattr(backup, "_spawn",
                        lambda name, *, settle: spawned.append((name, settle)))
    backup.fire(SimpleNamespace(event="turn"))
    assert spawned == []
    set_row("media.backup", recorder())
    set_row("datasets.cap_mib", "10")
    set_row("audio.root", "~/audio")
    for event in ("turn", "gone"):
        backup.fire(SimpleNamespace(event=event))
    assert spawned == [("media", True), ("datasets", True)] * 2


def test_fire_skips_a_kind_whose_wait_lock_is_held_and_does_nothing_when_off(monkeypatch):
    import moxi.config

    spawned = []
    monkeypatch.setattr(backup, "_spawn",
                        lambda name, *, settle: spawned.append((name, settle)))
    set_row("media.backup", recorder())
    with held_elsewhere(backup.wait_lock("media")):
        backup.fire(SimpleNamespace(event="turn"))
    assert spawned == []
    moxi.config.set_value("directories", "backup.session_end", "false", by="test")
    backup.fire(SimpleNamespace(event="turn"))
    assert spawned == []


def test_the_script_with_no_kind_starts_an_unsettled_pass_per_kind(monkeypatch):
    spawned = []
    monkeypatch.setattr(backup, "_spawn",
                        lambda name, *, settle: spawned.append((name, settle)))
    set_row("media.backup", recorder())
    set_row("datasets.cap_mib", "10")
    assert backup.main([]) == 0
    assert spawned == [("media", False), ("datasets", False)]


def test_the_timer_runs_the_script_behind_its_switch():
    from moxi_directories import module

    assert module.TIMERS["backup"]["command"] == backup.SCRIPT
    assert module.TIMERS["backup"]["switch"] == "backup.timer"
    assert module.TIMERS["backup"]["every"] == "15m"


def test_a_detached_pass_runs_the_console_script_to_a_taken_state():
    import time

    set_row("media.backup", recorder())
    with_files("a.png")
    first_backup()
    with_files("b.png")
    backup._spawn("media", settle=False)
    deadline = time.monotonic() + 30
    while state.read("media")["taken"]["files"] != 2 and time.monotonic() < deadline:
        time.sleep(0.1)
    assert state.read("media")["taken"]["files"] == 2
