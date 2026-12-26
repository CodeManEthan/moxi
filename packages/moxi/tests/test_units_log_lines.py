"""`moxi.units.log_lines`: a unit's newest whole lines, per backend, from recorded journal
output and files in tmp. No test here calls a real supervisor.

The made-up key below stands for any secret a redactor looks for: a line that holds only
part of it must never be given."""

from __future__ import annotations

import json
import os
import plistlib
import subprocess
import sys

import pytest

from moxi import units
from moxi.units import _backend, _logs
from moxi.units._backend import UnitRef
from moxi.units._fence import JOURNAL_MAX, Fence
from moxi.units._launchd import LaunchdBackend
from moxi.units._logs import LOG_BYTES_MAX, file_lines, journal_lines
from moxi.units._schtasks import SchtasksBackend
from moxi.units._systemd import SystemdBackend

pytestmark = pytest.mark.usefixtures("default_home")

KEY = "sk-test-" + "Q7f3" * 10


def _ran(cmd, out="", code=0, err=""):
    return subprocess.CompletedProcess(cmd, code, out, err)


def _never(cmd, *, env=None, timeout=None):
    raise AssertionError(f"no supervisor call: {cmd}")


def _entry(message, *, at=1_798_302_059_266_164, cut=None, stream=None) -> str:
    entry = {"__CURSOR": "s=1", "__REALTIME_TIMESTAMP": str(at), "MESSAGE": message}
    if cut:
        entry["_LINE_BREAK"] = cut
    if stream is not None:
        entry["_STREAM_ID"] = stream
        entry["_TRANSPORT"] = "stdout"
    return json.dumps(entry)


def _texts(lines) -> list[str]:
    return [line.text for line in lines]


# -- the journal -----------------------------------------------------------------------------

class Journal:
    """A runner for the systemd fence that answers `journal` with `out`."""

    def __init__(self, out="", code=0, err=""):
        self.out, self.code, self.err = out, code, err
        self.calls: list[list[str]] = []

    def __call__(self, cmd, *, env=None, timeout=None):
        self.calls.append(cmd)
        assert cmd[0] == "journalctl", cmd
        return _ran(cmd, self.out, self.code, self.err)


def test_a_journal_read_gives_each_entry_with_its_time_and_bounds_its_lookback():
    journal = Journal("\n".join([_entry("one", at=1_000_000), _entry("two", at=2_500_000)]))
    unit = UnitRef("svc", "gate", "daemon", ("moxi-svc-gate.service",))
    lines, problem = SystemdBackend().log_lines(unit, 5, Fence("systemd", journal))
    assert problem is None
    assert [(line.text, line.at, line.too_long) for line in lines] == [
        ("one", 1.0, False), ("two", 2.5, False)]
    assert journal.calls == [[
        "journalctl", "--user", "-u", "moxi-svc-gate.service", "-n", str(JOURNAL_MAX),
        "-q", "--no-pager", "-o", "json",
        "--output-fields=MESSAGE,_LINE_BREAK,_STREAM_ID,_TRANSPORT"]]


def test_a_timers_journal_is_its_services_and_a_daemons_its_service():
    journal = Journal()
    fence = Fence("systemd", journal)
    backend = SystemdBackend()
    backend.log_lines(UnitRef(None, "backup.timer", "timer",
                              ("backup.timer", "backup-run.service")), 5, fence)
    backend.log_lines(UnitRef("svc", "srv", "daemon",
                              ("moxi-svc-srv.socket", "moxi-svc-srv.service")), 5, fence)
    assert [call[3] for call in journal.calls] == ["backup-run.service",
                                                   "moxi-svc-srv.service"]


def test_a_coloured_line_comes_as_bytes_and_is_decoded_and_cleaned():
    coloured = list(b"\x1b[31merror:\x1b[0m bad\tbyte \xff here\x07")
    lines = journal_lines(_entry(coloured), 5)
    assert _texts(lines) == ["error: bad byte \ufffd here"]


def test_a_null_message_is_one_line_too_long_with_no_text():
    [line] = journal_lines(_entry(None, at=3_000_000), 5)
    assert (line.text, line.at, line.too_long) == ("", 3.0, True)


def test_an_entry_cut_at_line_max_is_too_long_and_what_goes_on_from_it_is_left_out():
    # Recorded as journald gives a stream line past LineMax: the first piece, then the
    # rest, which begins in the middle of the key, then the next line.
    out = "\n".join([
        _entry("before"),
        _entry("x" * 10 + KEY[:12], cut="line-max", stream="a"),
        _entry(KEY[12:] + " rest", cut="line-max", stream="a"),
        _entry("still the same line", stream="a"),
        _entry("after", cut="eof", stream="a"),
    ])
    lines = journal_lines(out, 10)
    assert [(line.text, line.too_long) for line in lines] == [
        ("before", False), ("", True), ("after", False)]
    assert not any(KEY[12:] in line.text for line in lines)


@pytest.mark.parametrize("count, expected", [
    (5, [("", True), ("other stream", False), ("other entry", False), ("after", False)]),
    (3, [("other entry", False), ("after", False)]),
])
def test_a_journal_cut_follows_its_stream_inside_and_before_the_window(count, expected):
    entries = [
        _entry(KEY[:8], cut="line-max", stream="a"),
        _entry("other stream", stream="b"),
        _entry("other entry"),
        _entry(KEY[8:] + " tail", stream="a"),
        _entry("after", stream="a"),
    ]
    journal = Journal("\n".join(entries))
    unit = UnitRef(None, "demo.service", "daemon", ("demo.service",))
    lines, problem = SystemdBackend().log_lines(unit, count, Fence("systemd", journal))
    assert problem is None
    assert [(line.text, line.too_long) for line in lines] == expected


def test_a_full_journal_read_drops_the_first_entry_of_a_stream_without_a_boundary():
    filler = [_entry("earlier entry")] * (JOURNAL_MAX - 5)
    journal = Journal("\n".join(filler + [
        _entry("other stream starts", stream="b"),
        _entry("other stream continues", stream="b"),
        _entry(KEY[8:] + " tail", stream="a"),
        _entry("other stream ends", stream="b"),
        _entry("after", stream="a"),
    ]))
    unit = UnitRef(None, "demo.service", "daemon", ("demo.service",))
    lines, problem = SystemdBackend().log_lines(unit, 3, Fence("systemd", journal))
    assert problem is None
    assert _texts(lines) == ["other stream ends", "after"]


def test_a_pid_change_in_mid_line_cannot_supply_a_whole_line():
    out = "\n".join([
        _entry(KEY[:8], cut="pid-change", stream="a"),
        _entry("other stream", stream="b"),
        _entry(KEY[8:] + " tail", stream="a"),
        _entry("after", stream="a"),
    ])
    assert _texts(journal_lines(out, 5)) == ["other stream", "after"]


def test_stdout_without_a_stream_id_cannot_be_matched_to_a_line_start():
    without_id = json.dumps({"_TRANSPORT": "stdout", "MESSAGE": KEY[8:]})
    out = "\n".join([without_id, _entry("other entry")])
    assert _texts(journal_lines(out, 5)) == ["other entry"]


def test_a_message_with_line_ends_is_one_line_each_and_the_count_holds():
    out = "\n".join([_entry("zero"), _entry("one\ntwo\n"), _entry("three")])
    assert _texts(journal_lines(out, 3)) == ["one", "two", "three"]
    assert _texts(journal_lines(out, 2)) == ["two", "three"]


def test_lines_that_are_no_entry_are_skipped():
    out = "-- No entries --\nnot json {\n[1]\n" + _entry("kept") + "\n{bad json\n"
    assert _texts(journal_lines(out, 5)) == ["kept"]
    assert journal_lines(json.dumps({"__CURSOR": "s"}), 5) == ()


def test_a_failed_journal_read_is_the_problem():
    journal = Journal(code=1, err="Failed to open journal: Permission denied")
    unit = UnitRef("svc", "gate", "daemon", ("moxi-svc-gate.service",))
    lines, problem = SystemdBackend().log_lines(unit, 5, Fence("systemd", journal))
    assert lines == () and "Permission denied" in problem


# -- a file ----------------------------------------------------------------------------------

def test_a_last_line_with_no_line_end_is_not_given(tmp_path):
    log = tmp_path / "gate.log"
    log.write_bytes(b"one\ntwo\n" + f"token {KEY}"[:-3].encode())
    lines, problem = file_lines(log, None, 10)
    assert (_texts(lines), problem) == (["one", "two"], None)


def test_a_file_read_from_its_start_keeps_its_first_line(tmp_path):
    log = tmp_path / "gate.log"
    log.write_bytes(b"first\r\nsecond\n\nfourth\n")
    lines, problem = file_lines(log, None, 10)
    assert (_texts(lines), problem) == (["first", "second", "", "fourth"], None)
    assert all(line.at is None and not line.too_long for line in lines)
    assert _texts(file_lines(log, None, 2)[0]) == ["", "fourth"]


def test_a_file_past_the_size_limit_drops_the_line_the_read_began_inside(tmp_path):
    log = tmp_path / "gate.log"
    # The key spans the point the read begins at.
    head = b"a" * 100 + b"\n"
    keyed = f"key {KEY} end\n".encode()
    tail_size = LOG_BYTES_MAX - len(keyed) // 2
    filler = b"".join(b"line %06d\n" % i for i in range(tail_size // 12 + 1))
    log.write_bytes(head + keyed + filler)
    lines, problem = file_lines(log, None, 400)
    assert problem is None
    assert not any("Q7f3" in line.text or "end" in line.text for line in lines)
    assert all(line.text.startswith("line ") for line in lines)
    assert len(lines) == 400


def test_a_line_longer_than_the_size_limit_gives_no_lines_and_says_so(tmp_path):
    log = tmp_path / "gate.log"
    log.write_bytes(b"ok\n" + b"z" * (LOG_BYTES_MAX + 10) + b"\n")
    lines, problem = file_lines(log, None, 5)
    assert lines == () and "longer than 256 KiB" in problem
    # A short unfinished line is no problem, only no line yet.
    log.write_bytes(b"starting")
    assert file_lines(log, None, 5) == ((), None)


def test_a_log_rolled_in_mid_line_is_read_on_from_its_older_half(tmp_path):
    log = tmp_path / "gate.log"
    older = tmp_path / "gate.log.1"
    secret = f"token {KEY} done\n".encode()
    older.write_bytes(b"x" * 9000 + b"\nolder line\n" + secret[:15])
    log.write_bytes(secret[15:] + b"newer line\n")
    lines, problem = file_lines(log, older, 10)
    assert problem is None
    assert _texts(lines) == ["older line", f"token {KEY} done", "newer line"]


def test_the_older_half_begins_inside_a_line_and_its_start_is_dropped(tmp_path):
    log = tmp_path / "gate.log"
    older = tmp_path / "gate.log.1"
    older.write_bytes(KEY[20:].encode() + b"\nwhole\n")
    log.write_bytes(b"new\n")
    assert _texts(file_lines(log, older, 10)[0]) == ["whole", "new"]
    # With the newest file gone (rolled, not written again yet), the older half alone.
    log.unlink()
    assert _texts(file_lines(log, older, 10)[0]) == ["whole"]


def test_the_size_limit_counts_both_halves_together(tmp_path):
    log = tmp_path / "gate.log"
    older = tmp_path / "gate.log.1"
    older.write_bytes(b"o" * (2 * LOG_BYTES_MAX) + b"\nold end\n")
    log.write_bytes(b"n" * (LOG_BYTES_MAX - 100) + b"\nnew\n")
    lines, _ = file_lines(log, older, 10)
    # The read took the last bytes of the older half only up to the limit, which began
    # inside its long line: so that line and nothing of it is given.
    assert _texts(lines)[-1] == "new" and "old end" in _texts(lines)
    assert not any(set(text) == {"o"} for text in _texts(lines))


def test_a_newest_file_past_the_limit_reads_no_older_half(tmp_path):
    log = tmp_path / "gate.log"
    older = tmp_path / "gate.log.1"
    older.write_bytes(b"never\n")
    log.write_bytes(b"part\n" + b"line\n" * (LOG_BYTES_MAX // 5))
    lines, _ = file_lines(log, older, 3)
    assert _texts(lines) == ["line"] * 3


def test_a_log_that_is_not_a_regular_file_is_not_read(tmp_path):
    log_dir = tmp_path / "gate.log"
    log_dir.mkdir()
    lines, problem = file_lines(log_dir, None, 5)
    assert lines == () and "is not a regular file" in problem


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="a named pipe in the file system")
def test_a_pipe_in_the_logs_place_is_refused_without_waiting(tmp_path):
    pipe = tmp_path / "gate.log"
    os.mkfifo(pipe)
    lines, problem = file_lines(pipe, None, 5)
    assert lines == () and "is not a regular file" in problem


def test_a_missing_log_is_the_problem_and_control_characters_are_taken_out(tmp_path):
    log = tmp_path / "gate.log"
    lines, problem = file_lines(log, tmp_path / "gate.log.1", 5)
    assert lines == () and problem == f"{log} is not there"
    log.write_bytes("\x1b]0;title\x07\x1b[1mbold\x1b[0m\x00 and\x7f \x9b2Kmore\x1bc\n"
                    .encode())
    assert _texts(file_lines(log, None, 5)[0]) == ["bold and more"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' share modes")
def test_on_windows_a_log_being_read_can_still_roll(tmp_path, monkeypatch):
    import threading

    from moxi import run
    from moxi._win import open_shared

    log = tmp_path / "gate.log"
    older = tmp_path / "gate.log.1"
    log.write_bytes(b"new\n")
    held = open_shared(log)
    try:
        os.replace(log, older)  # a log held by a reader can still be renamed
        assert os.read(held, 10) == b"new\n"
    finally:
        os.close(held)
    # A reader holding the `.1` makes a replace over it fail for a moment; the gate's
    # roll waits for the read to end and loses nothing.
    monkeypatch.setattr(run, "LOG_CAP", 8)
    gate = run._Log(log)
    gate.write(b"aaaa\nbbb")  # full: the next write rolls it
    held = open_shared(older)
    let_go = threading.Timer(0.1, os.close, (held,))
    let_go.start()
    try:
        gate.write(b"\ncc\n")
    finally:
        let_go.join()
        gate.close()
    assert older.read_bytes() == b"aaaa\nbbb" and log.read_bytes() == b"\ncc\n"
    with pytest.raises(FileNotFoundError):
        open_shared(tmp_path / "gone.log")


# -- the backends' files ---------------------------------------------------------------------

def test_launchd_reads_the_file_its_plist_names_and_a_moxi_units_rolled_half(tmp_path):
    log = tmp_path / "out.log"
    (tmp_path / "out.log.1").write_bytes(b"cut\nolder\n")
    log.write_bytes(b"newer\n")
    plist = tmp_path / "com.you.backup.plist"
    plist.write_bytes(plistlib.dumps({"Label": "com.you.backup",
                                      "StandardOutPath": str(log)}))
    backend = LaunchdBackend(agents=tmp_path, uid=501)
    fence = Fence("launchd", _never)
    foreign = UnitRef(None, "com.you.backup", "daemon", ("com.you.backup",), (plist,))
    marked = UnitRef("svc", "gate", "daemon", ("moxi.svc.gate",), (plist,))
    assert _texts(backend.log_lines(foreign, 5, fence)[0]) == ["newer"]
    # The rolled half began inside a line, so its first is dropped.
    assert _texts(backend.log_lines(marked, 5, fence)[0]) == ["older", "newer"]


def test_launchd_with_no_log_or_a_relative_one_says_so(tmp_path):
    plist = tmp_path / "com.you.quiet.plist"
    plist.write_bytes(plistlib.dumps({"Label": "com.you.quiet"}))
    backend = LaunchdBackend(agents=tmp_path, uid=501)
    unit = UnitRef(None, "com.you.quiet", "daemon", ("com.you.quiet",), (plist,))
    assert backend.log_lines(unit, 5, Fence("launchd", _never)) == (
        (), "com.you.quiet's plist names no log file")
    plist.write_bytes(plistlib.dumps({"Label": "com.you.quiet", "StandardOutPath": "o.log"}))
    _, problem = backend.log_lines(unit, 5, Fence("launchd", _never))
    assert "not an absolute path" in problem


def test_task_scheduler_reads_the_gates_log_and_none_for_a_foreign_task(tmp_path):
    backend = SchtasksBackend()
    log = backend.log_path("svc", "gate")
    log.parent.mkdir(parents=True, exist_ok=True)
    log.with_name("gate.log.1").write_bytes(b"\nold\npart of ")
    log.write_bytes(b"a line\nnew\n")
    fence = Fence("schtasks", _never)
    unit = UnitRef("svc", "gate", "daemon", (backend.task("svc", "gate"),))
    assert backend.log_lines(unit, 5, fence) == (
        tuple(units.LogLine(t) for t in ["old", "part of a line", "new"]), None)
    foreign = UnitRef(None, "\\Backup", "timer", ("\\Backup",))
    assert backend.log_lines(foreign, 5, fence) == (
        (), "\\Backup: Task Scheduler keeps no log of a task's output")


@pytest.mark.parametrize("backend_name", ["launchd", "schtasks"])
@pytest.mark.parametrize("have_older", [False, True])
def test_a_roll_between_reads_cannot_make_a_line(tmp_path, monkeypatch,
                                                backend_name, have_older):
    log = tmp_path / "gate.log"
    older = tmp_path / "gate.log.1"
    if backend_name == "launchd":
        backend = LaunchdBackend(agents=tmp_path, uid=501)
        plist = tmp_path / "moxi.svc.gate.plist"
        plist.write_bytes(plistlib.dumps({"StandardOutPath": str(log)}))
        unit = UnitRef("svc", "gate", "daemon", ("moxi.svc.gate",), (plist,))
    else:
        backend = SchtasksBackend()
        monkeypatch.setattr(backend, "log_path", lambda module, name: log)
        unit = UnitRef("svc", "gate", "daemon", (backend.task("svc", "gate"),))

    if have_older:
        older.write_bytes(b"prefix ")
    log.write_bytes(b"part\nwhole\nlast ")
    tail = _logs._tail

    def tail_then_roll(path, most):
        read = tail(path, most)
        if path == log:
            os.replace(log, older)
            log.write_bytes(b"tail\nnewer\n")
        return read

    monkeypatch.setattr(_logs, "_tail", tail_then_roll)
    lines, _ = backend.log_lines(unit, 5, Fence(backend_name, _never))
    assert _texts(lines) == ["whole"]


# -- the public call -------------------------------------------------------------------------

def test_the_public_call_reads_a_foreign_timers_service_journal():
    calls = []

    def run(cmd, *, env=None, timeout=None):
        calls.append(cmd)
        if cmd[0] == "systemctl":
            return _ran(cmd, "Id=backup.timer\nTriggers=backup-run.service\n"
                             "FragmentPath=\nDropInPaths=\n")
        return _ran(cmd, _entry("ran"))

    with _backend.use(SystemdBackend()):
        read = units.log_lines(None, "backup.timer", count=5, runner=run)
    assert (read.ref, read.backend, _texts(read.lines), read.problem) == (
        "backup.timer", "systemd", ["ran"], None)
    assert calls[-1][:4] == ["journalctl", "--user", "-u", "backup-run.service"]


@pytest.mark.parametrize("out, code", [
    ("", 1),
    ("Id=backup.timer\nTriggers=\n", 0),
    ("Id=backup.timer\nTriggers=backup.socket\n", 0),
])
def test_the_public_call_reports_a_foreign_timer_with_no_known_service(out, code):
    calls = []

    def run(cmd, *, env=None, timeout=None):
        calls.append(cmd[0])
        if cmd[0] == "systemctl":
            return _ran(cmd, out, code)
        return _ran(cmd, _entry("timer manager event"))

    backend = SystemdBackend()
    with _backend.use(backend):
        read = units.log_lines(None, "backup.timer", count=5, runner=run)
    assert (read.lines, read.problem, calls) == (
        (), "backup.timer: its service could not be identified", ["systemctl"])
    timer = UnitRef(None, "backup.timer", "timer", ("backup.timer",))
    assert backend.log(timer) == "journalctl --user -u backup.timer"


def test_the_public_call_reads_a_modules_unit_by_its_mark(monkeypatch):
    backend = SystemdBackend()
    unit = UnitRef("svc", "gate", "timer", ("moxi-svc-gate.timer", "moxi-svc-gate.service"))
    monkeypatch.setattr(backend, "marked", lambda module: (unit,) if module == "svc" else ())
    journal = Journal(_entry("hello"))
    with _backend.use(backend):
        read = units.log_lines("svc", "gate", count=1, runner=journal)
        missing = units.log_lines("svc", "other", count=1, runner=_never)
    assert (read.ref, _texts(read.lines)) == ("svc/gate", ["hello"])
    assert journal.calls[0][3:6] == ["moxi-svc-gate.service", "-n", str(JOURNAL_MAX)]
    assert missing.lines == () and "has no unit written by moxi" in missing.problem


def test_the_public_call_refuses_its_own_namespace_and_a_name_the_fence_refuses():
    with _backend.use(SystemdBackend()):
        own = units.log_lines(None, "moxi-svc-gate.service", count=5, runner=_never)
        bad = units.log_lines(None, "-x.service", count=5, runner=_never)
    assert "moxi's own unit namespace" in own.problem
    assert bad.lines == () and bad.problem.startswith("-x.service: ")


def test_the_public_call_with_no_supervisor(monkeypatch):
    monkeypatch.setattr(_backend, "backend", lambda: None)
    read = units.log_lines("svc", "gate", count=5)
    assert (read.lines, read.backend, read.problem) == ((), None, units.NO_SUPERVISOR)


@pytest.mark.parametrize("count", [0, 401, -1, True, 5.0, "5"])
def test_the_public_call_refuses_a_count_out_of_bounds(count):
    with pytest.raises(ValueError):
        units.log_lines("svc", "gate", count=count)


@pytest.mark.parametrize("name", ["", " gate", "gate\n", None])
def test_the_public_call_refuses_a_name_that_is_no_name(name):
    with pytest.raises(ValueError):
        units.log_lines("svc", name, count=5)


def test_the_public_call_refuses_a_kind_it_does_not_know():
    with pytest.raises(ValueError):
        units.log_lines(None, "\\Backup", count=5, kind="socket")


def test_the_most_lines_and_bytes_are_the_designs_bounds():
    assert (units.LOG_LINES_MAX, _logs.LOG_BYTES_MAX) == (400, 256 * 1024)
