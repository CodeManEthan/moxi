"""The crashed reading, from a run's server, its ended record and its server's end."""

from __future__ import annotations

import json
import signal
import sys
from types import SimpleNamespace

import pytest

from moxi import proc
from moxi_slots import backend, cli, panes, registry, runs
from moxi_slots.model import ENDED, FREE, MISSING, OCCUPIED, Last, PaneScope, RunEnd
from moxi_slots.panes import ServerNow
from moxi_slots.registry import Registry, Row

pytestmark = pytest.mark.touches("packages/slots/src/moxi_slots/runs.py",
                                 "packages/slots/src/moxi_slots/registry.py")

BOOT = "11111111-2222-3333-4444-555555555555"
OLD_BOOT = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
MAC_BOOT = "9F1C2D3E-4A5B-6C7D-8E9F-0A1B2C3D4E5F"
PANE_SCOPE = PaneScope("moxi-pane-d634831f9a63.scope",
                       "/user.slice/moxi.slice/moxi-sessions.slice/moxi-pane-d634831f9a63.scope",
                       12345, 5632, 2560)
PANE_BEGAN = 46_800.0
PANE_ENDED = 61_200.0
OWN_WORDS = ("ended: it reached its memory limit (5632 MiB and 2560 MiB of swap). "
             "Go on with it: moxi launcher run --resume session-id. "
             "Change the limit: moxi config set slots memory.pane_max_mib N")
GROUP_WORDS = "ended: the computer ran out of memory. Its own limit wasn't the cause."
#: The server answering now: started at 10000 in this boot.
NOW = ServerNow(pid=700, start_time=10000)
#: The journal read and the boot id, before the fixture stands in for them.
_real_boots = runs._journal_boots
_real_boot_id = runs.boot_id


@pytest.fixture(autouse=True)
def boots(monkeypatch):
    """This boot is `BOOT`; the journal says the old boot's last entry was at 5000."""
    monkeypatch.setattr(runs, "boot_id", lambda: BOOT)
    monkeypatch.setattr(runs, "_journal_ends", {})
    monkeypatch.setattr(runs, "_journal_misses", {})
    monkeypatch.setattr(runs, "_journal_boots",
                        lambda: {OLD_BOOT.replace("-", ""): 5000.0})


def last(server, ended=None, *, trusted=True) -> Last:
    return Last(1.0, "agent", None, "tok", server, trusted, ended)


def died(at, status=None, signal=None) -> RunEnd:
    return RunEnd(at, status, signal)


def kernel_kill(at, *, pid=PANE_SCOPE.pid, task="codex", cgroup=PANE_SCOPE.cgroup,
                cap=PANE_SCOPE.cgroup):
    constraint = (f"CONSTRAINT_MEMCG,oom_memcg={cap}" if cap
                  else "CONSTRAINT_NONE,global_oom")
    return (f"{at:.6f} host kernel: oom-kill:constraint={constraint},task_memcg={cgroup},"
            f"task={task},pid={pid},uid=1000")


@pytest.mark.parametrize(("records", "status", "ended_signal", "readable", "oomd", "words"), [
    ([kernel_kill(PANE_ENDED + 0.2)], None, 9, True, False, OWN_WORDS),
    ([kernel_kill(PANE_BEGAN + 1, pid=23456, task="chrome-headless")],
     None, 9, True, False, None),
    ([kernel_kill(PANE_BEGAN + 2, pid=23456, cap="/user.slice"),
      kernel_kill(PANE_ENDED - 1)], None, 9, True, False, OWN_WORDS),
    ([], None, 9, True, False, None),
    ([kernel_kill(PANE_BEGAN + 2, pid=23456)], 0, None, True, False, None),
    ([kernel_kill(PANE_ENDED - 20, pid=23456)], 1, None, True, False, None),
    ([kernel_kill(PANE_ENDED - 1, cap="/user.slice")], None, 9, True, False, GROUP_WORDS),
    ([kernel_kill(PANE_ENDED - 1, cap=None)], None, 9, True, False, GROUP_WORDS),
    pytest.param([kernel_kill(PANE_ENDED + 1)], None, 9, True, False, OWN_WORDS,
                 id="journal-stamp-after-end"),
    pytest.param([kernel_kill(PANE_ENDED + 5.001)], None, 9, True, False, None,
                 id="journal-stamp-past-grace"),
    ([kernel_kill(PANE_BEGAN - 1)], None, 9, True, False, None),
    ([kernel_kill(PANE_ENDED + 1, cgroup=f"{PANE_SCOPE.cgroup}/child")],
     None, 9, True, False, None),
    ([kernel_kill(PANE_ENDED + 1, pid=23456)],
     None, 9, True, False, None),
    ([], None, 9, False, False, None),
    ([], None, 9, False, True, "ended by the system because memory was short."),
])
def test_show_uses_the_panes_own_memory_evidence(
        records, status, ended_signal, readable, oomd, words, monkeypatch, tmp_path, capsys):
    stat = tmp_path / "stat"
    stat.write_text("btime 1000\n")

    def journal(*args):
        if args[:3] == ("-k", "-b", "-n"):
            return (0, "kernel line") if readable else (1, "")
        if "--user" in args:
            assert f"--unit={PANE_SCOPE.unit}" in args
            assert f"--since=@{PANE_BEGAN:.6f}" in args
            assert f"--until=@{PANE_ENDED + 5:.6f}" in args
            return 0, "systemd-oomd killed the scope" if oomd else ""
        assert f"--until=@{PANE_ENDED + 5:.6f}" in args
        return 0, "\n".join(records)

    log = proc.KillLog(journal=journal, platform="linux", stat=stat,
                       clock=lambda: 0, sleeper=lambda delay_s: None)
    scope_words = runs.memory_end_words
    monkeypatch.setattr(runs, "memory_end_words", lambda record: scope_words(record, log=log))
    monkeypatch.setattr(backend, "current", lambda: SimpleNamespace(
        snapshot=lambda reg: panes.join(reg, [], PANE_ENDED)))
    monkeypatch.setattr(cli.support, "system_ok", lambda: True)
    record = Last(PANE_BEGAN, "launcher:job", {"session_id": "session-id"}, run="tok",
                  ended=RunEnd(PANE_ENDED, status, ended_signal), scope=PANE_SCOPE)
    registry.write(Registry({1: Row(PANE_BEGAN, last=record)}))
    assert registry.read().rows[1].last == record
    assert cli.main(["show", "1"]) == 0
    out = capsys.readouterr().out
    if words is not None:
        assert words in out
    else:
        assert "memory" not in out


@pytest.mark.parametrize(("unit_at", "read_at", "words", "reads"), [
    pytest.param(PANE_ENDED + 1, PANE_ENDED + 0.9,
                 "ended by the system because memory was short.", [0.0, 0.2],
                 id="oomd-stamp-after-end"),
    pytest.param(PANE_ENDED + 5.001, PANE_ENDED + 6, None, [0.0],
                 id="oomd-stamp-past-grace"),
])
def test_slot_uses_oomd_records_within_the_grace(
        tmp_path, monkeypatch, unit_at, read_at, words, reads):
    stat = tmp_path / "stat"
    stat.write_text("btime 1000\n")
    monkeypatch.setattr(runs.time, "time", lambda: read_at)
    age_s = 0.0
    unit_reads = []

    def journal(*args):
        if args[:3] == ("-k", "-b", "-n"):
            return 0, "kernel line"
        if "--user" in args:
            unit_reads.append(age_s)
            until = next((float(arg.removeprefix("--until=@")) for arg in args
                          if arg.startswith("--until=@")), float("inf"))
            if unit_at <= min(until, read_at + age_s):
                return 0, f"{unit_at:.6f} host systemd[42]: systemd-oomd killed the scope"
        return 0, ""

    def sleep(delay_s):
        nonlocal age_s
        age_s += delay_s

    log = proc.KillLog(journal=journal, platform="linux", stat=stat,
                       clock=lambda: age_s, sleeper=sleep)
    record = Last(PANE_BEGAN, "launcher:job", {"session_id": "session-id"}, run="tok",
                  ended=RunEnd(PANE_ENDED, None, 9), scope=PANE_SCOPE)
    assert runs.memory_end_words(record, log=log) == words
    assert unit_reads == reads


@pytest.mark.parametrize("words", [OWN_WORDS, None], ids=["match", "deadline"])
def test_slot_retries_the_journal_during_the_grace(tmp_path, monkeypatch, words):
    stat = tmp_path / "stat"
    stat.write_text("btime 1000\n")
    monkeypatch.setattr(runs.time, "time", lambda: PANE_ENDED + 4)
    age_s = 0.0
    reads = []

    def journal(*args):
        if args[:3] == ("-k", "-b", "-n"):
            return 0, "kernel line"
        if "--user" in args:
            return 0, ""
        reads.append(age_s)
        lines = [kernel_kill(PANE_ENDED + 1, pid=23456),
                 kernel_kill(PANE_ENDED + 2, cgroup=f"{PANE_SCOPE.cgroup}/child")]
        if words is not None and age_s > 0:
            lines.append(kernel_kill(PANE_ENDED + 3))
        return 0, "\n".join(lines)

    def sleep(delay_s):
        nonlocal age_s
        age_s += delay_s

    log = proc.KillLog(journal=journal, platform="linux", stat=stat,
                       clock=lambda: age_s, sleeper=sleep)
    record = Last(PANE_BEGAN, "launcher:job", {"session_id": "session-id"}, run="tok",
                  ended=RunEnd(PANE_ENDED, None, 9), scope=PANE_SCOPE)
    assert runs.memory_end_words(record, log=log) == words
    assert reads[0] == 0
    if words is None:
        assert reads[-1] == 1
    else:
        assert 0 < reads[-1] < 1


THIS_OLD = f"{BOOT}:600"
EARLIER = f"{OLD_BOOT}:600"


@pytest.mark.parametrize("state,record,crashed", [
    # No end seen under an old server: the server went down with the run.
    (MISSING, last(EARLIER), True),
    (MISSING, last(THIS_OLD), True),
    (FREE, last(THIS_OLD), True),
    # A signal within 120 s before the old server's end; long before it.
    (MISSING, last(EARLIER, died(4900, signal=1)), True),
    (MISSING, last(EARLIER, died(4880, signal=15)), True),
    (MISSING, last(EARLIER, died(4879, signal=15)), False),
    # A death the journal's last entry came before (its last writes lost in a hard
    # crash): still the shutdown's, since the window has no upper edge.
    (MISSING, last(EARLIER, died(5100, signal=1)), True),
    (MISSING, last(THIS_OLD, died(9950, status=143)), True),
    (MISSING, last(THIS_OLD, died(9000, status=143)), False),
    # Ended by itself: status 0, no signal, trusted.
    (MISSING, last(EARLIER, died(4990, status=0)), False),
    # An untrusted run: the window is the whole test.
    (MISSING, last(EARLIER, died(4990, status=0), trusted=False), True),
    (MISSING, last(EARLIER, died(4000, status=0), trusted=False), False),
    # The current server, an occupied slot, no server recorded, no last launch.
    (ENDED, last(f"{BOOT}:700"), False),
    (OCCUPIED, last(EARLIER), False),
    (MISSING, last(None), False),
    (MISSING, None, False),
    # Settled.
    (MISSING, last(EARLIER, RunEnd(6000, None, None, settled="no session")), False),
])
def test_crashed(state, record, crashed):
    assert runs.crashed(state, record, NOW) is crashed


def test_no_server_answering_is_never_crashed():
    assert runs.crashed(MISSING, last(EARLIER), None) is False


def test_with_the_journal_unread_only_a_run_with_no_end_is_crashed(monkeypatch):
    monkeypatch.setattr(runs, "_journal_boots", lambda: {})
    assert runs.crashed(MISSING, last(EARLIER), NOW)
    assert not runs.crashed(MISSING, last(EARLIER, died(4990, signal=1)), NOW)
    assert not runs.crashed(MISSING, last(EARLIER, died(4990, status=0), trusted=False),
                            NOW)
    assert runs.server_end(EARLIER, NOW) is None


def test_this_boots_server_ends_when_the_current_one_started():
    assert runs.server_end(THIS_OLD, NOW) == 10000.0
    assert runs.server_end(THIS_OLD, ServerNow(700, None)) is None
    assert runs.server_end(EARLIER, NOW) == 5000.0


def test_the_journal_is_read_once_per_process(monkeypatch):
    seen = []

    def boots():
        seen.append(1)
        return {OLD_BOOT.replace("-", ""): 5000.0}

    monkeypatch.setattr(runs, "_journal_boots", boots)
    assert runs.journal_end(OLD_BOOT) == 5000.0
    assert runs.journal_end(OLD_BOOT.upper()) == 5000.0
    assert runs.journal_end("not-a-boot") is None
    assert runs.journal_end("not-a-boot") is None
    assert len(seen) == 2


def test_a_boot_the_journal_did_not_list_is_asked_about_again_later(monkeypatch):
    listed, clock = {}, [1000.0]
    monkeypatch.setattr(runs, "_journal_boots", lambda: dict(listed))
    monkeypatch.setattr(runs.time, "monotonic", lambda: clock[0])
    assert runs.journal_end(OLD_BOOT) is None
    listed[OLD_BOOT.replace("-", "")] = 5000.0
    clock[0] += runs.JOURNAL_RETRY_S - 1
    assert runs.journal_end(OLD_BOOT) is None
    clock[0] += 2
    assert runs.journal_end(OLD_BOOT) == 5000.0


def test_the_journal_is_read_before_the_module_lock_and_never_under_it(monkeypatch):
    held, reads = [False], []

    def boots():
        reads.append(held[0])
        return {OLD_BOOT.replace("-", ""): 5000.0}

    monkeypatch.setattr(runs, "_journal_boots", boots)
    record = last(EARLIER, died(4990, signal=1))
    with registry.locked():
        held[0] = True
        registry.write(Registry({1: Row(1.0, last=record)}))
        assert runs.journal_end(OLD_BOOT) is None
        assert not runs.crashed(MISSING, record, NOW)
        held[0] = False
    assert reads == []
    with registry.locked():
        held[0] = True
        assert runs.crashed(MISSING, registry.read().rows[1].last, NOW)
        held[0] = False
    assert reads == [False]
    assert runs.crashed(MISSING, record, NOW)
    assert reads == [False]


def test_a_journal_end_unread_under_the_lock_is_read_after_it(monkeypatch):
    reads = []
    monkeypatch.setattr(runs, "_journal_boots",
                        lambda: reads.append(1) or {OLD_BOOT.replace("-", ""): 5000.0})
    with runs.journal_closed():
        with runs.journal_closed():
            assert runs.journal_end(OLD_BOOT) is None
        assert runs.journal_end(OLD_BOOT) is None
    assert reads == []
    assert runs.journal_end(OLD_BOOT) == 5000.0
    assert reads == [1]


def test_rows_a_crashed_reading_would_not_ask_about_read_no_journal(monkeypatch):
    reads = []
    monkeypatch.setattr(runs, "_journal_boots",
                        lambda: reads.append(1) or {OLD_BOOT.replace("-", ""): 5000.0})
    settled = RunEnd(6000, None, None, settled="no session")
    registry.write(Registry({1: Row(1.0, last=last(EARLIER, died(4990, status=0))),
                             2: Row(1.0, last=last(EARLIER, settled)),
                             3: Row(1.0, last=last(EARLIER)),
                             4: Row(1.0, last=last(THIS_OLD, died(9950, signal=1))),
                             5: Row(1.0, last=last(None, died(4990, signal=1))),
                             6: Row(1.0)}))
    with registry.locked():
        pass
    assert reads == []
    rows = registry.read().rows
    rows[7] = Row(1.0, last=last(EARLIER, died(4990, signal=1)))
    registry.write(Registry(rows))
    with registry.locked():
        pass
    assert reads == [1]


@pytest.mark.skipif(sys.platform == "win32", reason="journalctl is Linux systemd only")
def test_the_journal_read_takes_list_boots_json(monkeypatch, fence):
    tool = fence.short / "bin" / "journalctl"
    tool.parent.mkdir(parents=True)
    tool.write_text("#!/bin/sh\n" + "echo '" + json.dumps(
        [{"index": -1, "boot_id": OLD_BOOT.replace("-", ""), "first_entry": 1,
          "last_entry": 5_000_000_000}]) + "'\n")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tool.parent))
    monkeypatch.setattr(runs, "_journal_boots", _real_boots)
    assert runs.journal_end(OLD_BOOT) == 5000.0


def test_a_journal_that_fails_is_unknown(monkeypatch, fence):
    tool = fence.short / "bin" / "journalctl"
    tool.parent.mkdir(parents=True)
    tool.write_text("#!/bin/sh\necho 'not json'\n")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tool.parent))
    monkeypatch.setattr(runs, "_journal_boots", _real_boots)
    assert runs.journal_end(OLD_BOOT) is None


def test_the_boot_id_is_this_machines():
    real = _real_boot_id()
    if sys.platform == "win32":
        assert real is None or real.isdigit()
    else:
        assert real is None or len(real.replace("-", "")) == 32


def _fake_sysctl(monkeypatch, *, out=MAC_BOOT + "\n", code=0, raises=None):
    from moxi import proc

    calls = []

    def run(argv, **kw):
        calls.append(list(argv))
        if raises is not None:
            raise raises
        return type("Done", (), {"returncode": code, "stdout": out, "stderr": ""})()

    monkeypatch.setattr(proc, "run", run)
    monkeypatch.setattr(runs, "_mac_boot", None)
    return calls


def test_macos_boot_id_comes_from_sysctl_once_per_process(monkeypatch):
    calls = _fake_sysctl(monkeypatch)
    assert _real_boot_id("darwin") == MAC_BOOT
    assert _real_boot_id("darwin") == MAC_BOOT
    assert len(calls) == 1
    assert calls[0][1:] == ["-n", "kern.bootsessionuuid"]


@pytest.mark.parametrize("fake", [dict(code=1), dict(out=""), dict(out="  \n"),
                                  dict(raises=OSError("no sysctl"))])
def test_a_failed_macos_read_is_none_and_asked_again(monkeypatch, fake):
    calls = _fake_sysctl(monkeypatch, **fake)
    assert _real_boot_id("darwin") is None
    assert _real_boot_id("darwin") is None
    assert len(calls) == 2


def test_another_system_has_no_boot_id_and_runs_nothing(monkeypatch):
    calls = _fake_sysctl(monkeypatch)
    assert _real_boot_id("freebsd14") is None
    assert calls == []


def test_windows_boot_id_reads_boot_time_without_sysctl(monkeypatch):
    calls = _fake_sysctl(monkeypatch)
    if sys.platform != "win32":
        monkeypatch.setattr(runs, "_windows_boot", lambda: "1700000000")
    got = _real_boot_id("win32")
    assert got is not None and got.isdigit()
    assert calls == []


def test_windows_boot_decodes_system_timeofday_filetime(monkeypatch):
    import ctypes

    expected_s = 1_794_703_440
    filetime = expected_s * 10_000_000 + runs._WIN_EPOCH_FILETIME
    raw_ft = filetime.to_bytes(8, byteorder="little", signed=True)

    class _Ntdll:
        def NtQuerySystemInformation(self, cls, buf, size, ret_ptr):  # noqa: N802 -- Windows ntdll API name
            assert cls == runs._WIN_TIMEOFDAY_CLASS
            assert size == runs._WIN_TIMEOFDAY_BYTES
            ctypes.memmove(buf, raw_ft, 8)
            return 0

    fake_windll = type("WinDLL", (), {"ntdll": _Ntdll()})()
    monkeypatch.setattr(ctypes, "windll", fake_windll, raising=False)
    assert runs._windows_boot() == str(expected_s)


def test_a_macos_server_names_its_boot_and_an_earlier_one(monkeypatch):
    _fake_sysctl(monkeypatch)
    monkeypatch.setattr(runs, "boot_id", lambda: _real_boot_id("darwin"))
    assert runs.server_id(321) == f"{MAC_BOOT}:321"
    assert runs._earlier_boot(f"{MAC_BOOT.lower()}:321") is None
    other = "00000000-1111-2222-3333-444444444444"
    assert runs._earlier_boot(f"{other}:321") == other


def test_server_ids_need_both_parts():
    assert runs.server_id(5, "b") == "b:5"
    assert runs.server_id(None, "b") is None
    assert runs.server_id(5) == f"{BOOT}:5"


def test_windows_server_id_distinguishes_a_reused_pid():
    first = runs.server_id(420, "1700000000", started=1700000100.25)
    reused = runs.server_id(420, "1700000000", started=1700000500.75)
    assert first != reused
    last = Last(1700000110.0, "agent", run="r1", server=first)
    same_server = ServerNow(420, 1700000100.25, server_id=first)
    restarted_same_pid = ServerNow(420, 1700000500.75, server_id=reused)
    assert not runs.crashed(MISSING, last, same_server)
    assert runs.crashed(MISSING, last, restarted_same_pid)


def test_only_if_absent_keeps_trusted_end_and_untrusted_end_never_reads_clean():
    from moxi_slots.registry import Registry, Row

    last = Last(10.0, "agent", run="tok1", server="b:1", status_trusted=True)
    registry.write(Registry({1: Row(1.0, last=last)}))
    assert runs.write_ended(1, "tok1", 0, None, 20.0)
    assert not runs.write_ended(1, "tok1", None, None, 25.0, only_if_absent=True)
    kept = registry.read().rows[1].last
    assert kept is not None and kept.ended is not None and kept.ended.status == 0
    assert runs.ended_by_itself(kept)

    # An untrusted end (status=None, signal=None) never reads as ended by itself.
    last2 = Last(10.0, "agent", run="tok2", server="b:1", status_trusted=True)
    registry.write(Registry({2: Row(1.0, last=last2)}))
    assert runs.write_ended(2, "tok2", None, None, 25.0, only_if_absent=True)
    untrusted = registry.read().rows[2].last
    assert untrusted is not None and untrusted.ended is not None
    assert untrusted.ended.status is None and untrusted.ended.signal is None
    assert not runs.ended_by_itself(untrusted)


@pytest.mark.parametrize("value,recorded", [
    ("9", 9),
    ("15", 15),
    ("term", signal.SIGTERM),
    ("SIGINT", signal.SIGINT),
    ("SigTerm", signal.SIGTERM),
    ("bogus", None),
    ("SIG", None),
    ("", None),
])
def test_the_hook_records_a_signal_given_as_a_number_or_a_name(value, recorded):
    """tmux on Linux prints `#{pane_dead_signal}` as a number and tmux on macOS as a
    name; both are recorded as the number, and anything else as no signal."""
    from moxi_slots import places

    registry.write(Registry({1: Row(1.0, last=last("b:1"))}))
    assert runs.main([str(places.state_dir()), "1", "tok", "", value, "5"]) == 0
    assert registry.read().rows[1].last.ended == RunEnd(5.0, None, recorded)
