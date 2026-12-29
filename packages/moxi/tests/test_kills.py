"""`moxi.proc.memory_kills` and `moxi._kills.scope_kills` on kernel log lines as
`journalctl -k -o short-unix` prints them, with the names changed. Every line is handed
in: nothing here reads this machine's journal."""

from __future__ import annotations

import subprocess
import sys

import pytest

from moxi import _kills, proc

MANAGER = "/user.slice/user-1000.slice/user@1000.service"
SESSIONS = f"{MANAGER}/moxi.slice/moxi-sessions.slice"
UNIT = "moxi-pane-0a1b2c3d4e5f.scope"
PANE = f"{SESSIONS}/{UNIT}"
OTHER = f"{SESSIONS}/moxi-pane-ffffffffffff.scope"
#: The session's start, its own process, and two times of that day four hours apart.
STARTED = 1798372800.0
AGENT_PID = 412233
ONE_PM = 1798376400.25
FIVE_PM = 1798390800.5


def oom_line(oom_memcg, *, at, task, pid, task_memcg=PANE):
    """One `oom-kill:` line; `oom_memcg` None is the whole machine out of memory."""
    where = ("constraint=CONSTRAINT_NONE,nodemask=(null),cpuset=/,mems_allowed=0,global_oom"
             if oom_memcg is None else
             f"constraint=CONSTRAINT_MEMCG,nodemask=(null),cpuset=user.slice,"
             f"mems_allowed=0,oom_memcg={oom_memcg}")
    return (f"{at:.6f} host kernel: oom-kill:{where},task_memcg={task_memcg},task={task},"
            f"pid={pid},uid=1000\n")


#: What the kernel logs around a kill, none of it a record.
NOISE = (f"{ONE_PM - 0.01:.6f} host kernel: chrome-headless invoked oom-killer: "
         f"gfp_mask=0xcc0(GFP_KERNEL), order=0, oom_score_adj=300\n"
         f"{ONE_PM + 0.01:.6f} host kernel: Memory cgroup out of memory: Killed process "
         f"398112 (chrome-headless) total-vm:1188000kB, anon-rss:388000kB\n")
READABLE = "1798391000.000000 host kernel: usb 1-2: new device\n"
STARTED_LINE = f"{STARTED:.6f} host systemd[1101]: Started {UNIT}.\n"
OOMD_LINE = (f"{FIVE_PM:.6f} host systemd[1101]: {UNIT}: systemd-oomd killed 14 process(es) "
             f"in this unit.\n")
KERNEL_KILLED_LINE = (f"{ONE_PM:.6f} host systemd[1101]: {UNIT}: The kernel OOM killer "
                      f"killed some processes in this unit.\n")


class Journal:
    """A `journalctl` that answers from handed-in text, and keeps what it was asked."""

    def __init__(self, kernel="", user=STARTED_LINE, *, readable=READABLE, code=0):
        self.kernel = [kernel] if isinstance(kernel, str) else list(kernel)
        self.user, self.readable, self.code = user, readable, code
        self.asked: list[tuple[str, ...]] = []

    def __call__(self, *args):
        self.asked.append(args)
        if "--user" in args:
            return (0, self.user) if self.user is not None else (1, "")
        if "-n" in args:
            return self.code, self.readable
        said = self.kernel.pop(0) if len(self.kernel) > 1 else self.kernel[0]
        return (said, "") if isinstance(said, int) else (0, said)


def kill_log(journal, tmp_path, *, booted_at=STARTED - 86400, platform="linux",
             now=FIVE_PM + 3600):
    stat = tmp_path / "stat"
    if booted_at is not None:
        stat.write_text(f"cpu  1 2 3\nbtime {int(booted_at)}\nprocesses 5\n")
    clock = [0.0]

    def pause(seconds):
        clock[0] = round(clock[0] + seconds, 6)

    return _kills.KillLog(journal=journal, platform=platform, stat=stat,
                          clock=lambda: clock[0], sleeper=pause, now=lambda: now)


def read(tmp_path, journal, **kwargs):
    return proc.memory_kills(PANE, STARTED, unit=UNIT, log=kill_log(journal, tmp_path),
                             **kwargs)


def test_the_sessions_own_process_at_its_limit(tmp_path):
    journal = Journal(oom_line(PANE, at=FIVE_PM, task="claude", pid=AGENT_PID))
    found = read(tmp_path, journal)
    assert found == _kills.MemoryKills(
        "read", "", (_kills.MemoryKill(at=FIVE_PM, pid=AGENT_PID, task="claude",
                                       task_memcg=PANE, oom_memcg=PANE, cap="own"),),
        is_whole=True, by_oomd=False)
    assert journal.asked == [("-k", "-b", "-n", "1"),
                             ("-k", "-o", "short-unix", f"--since=@{STARTED:.6f}"),
                             ("--user", f"--unit={UNIT}", "-o", "short-unix")]


def test_a_browser_killed_at_1_pm_is_no_record_of_an_end_at_5_pm(tmp_path):
    kernel = NOISE + oom_line(PANE, at=ONE_PM, task="chrome-headless", pid=398112)
    found = read(tmp_path, Journal(kernel, STARTED_LINE + KERNEL_KILLED_LINE))
    assert found.log == "read" and found.is_whole and found.by_oomd is False
    assert [(kill.task, kill.pid, kill.at, kill.cap) for kill in found.kills] == [
        ("chrome-headless", 398112, ONE_PM, "own")]
    # The session's process ended at 5 PM by another signal 9: no kill names it.
    assert not [kill for kill in found.kills if kill.pid == AGENT_PID]
    assert FIVE_PM - found.kills[-1].at > 60


def test_a_groups_kill_first_and_the_own_limit_later_are_both_listed_in_order(tmp_path):
    kernel = (oom_line(SESSIONS, at=ONE_PM, task="node", pid=400101)
              + oom_line(None, at=ONE_PM + 5, task="codex", pid=400177,
                         task_memcg=f"{PANE}/inner")
              + oom_line(PANE, at=FIVE_PM, task="claude", pid=AGENT_PID))
    found = read(tmp_path, Journal(kernel))
    assert [(kill.cap, kill.oom_memcg, kill.pid) for kill in found.kills] == [
        ("group", SESSIONS, 400101), ("machine", None, 400177), ("own", PANE, AGENT_PID)]
    assert found.kills[1].task_memcg == f"{PANE}/inner"
    assert found.kills[0].cap == "group"                      # the first is not the cause
    own = [kill for kill in found.kills if kill.pid == AGENT_PID]
    assert [kill.cap for kill in own] == ["own"]


def test_a_readable_log_with_no_record_says_read_and_lists_none(tmp_path):
    found = read(tmp_path, Journal(NOISE))
    assert found == _kills.MemoryKills("read", "", (), is_whole=True, by_oomd=False)


def test_a_terminal_session_that_ended_the_ordinary_way_after_a_kill_in_it(tmp_path):
    kernel = oom_line(PANE, at=ONE_PM, task="python3", pid=401500)
    found = read(tmp_path, Journal(kernel), pid=AGENT_PID)
    assert [kill.task for kill in found.kills] == ["python3"]
    assert all(kill.pid != AGENT_PID for kill in found.kills)


def test_a_kill_in_another_scope_or_one_whose_name_only_starts_alike_is_left_out(tmp_path):
    kernel = (oom_line(SESSIONS, at=ONE_PM, task="node", pid=1, task_memcg=OTHER)
              + oom_line(SESSIONS, at=ONE_PM, task="node", pid=2, task_memcg=PANE + "x")
              + oom_line(OTHER, at=ONE_PM, task="node", pid=3, task_memcg=OTHER))
    assert read(tmp_path, Journal(kernel)).kills == ()
    assert [kill.pid for kill in _kills.scope_kills(kernel, PANE + "/")] == []
    assert [(kill.pid, kill.cap) for kill in _kills.scope_kills(kernel, "")] == [
        (1, "group"), (2, "group"), (3, "group")]


def test_lines_are_read_in_each_form():
    text = (oom_line(SESSIONS, at=ONE_PM, task="a,b c", pid=7)
            + "noise\n"
            + f"host kernel: oom-kill:constraint=CONSTRAINT_MEMCG,oom_memcg={PANE},"
              f"task_memcg={PANE},task=sh\n"
            + f"{ONE_PM:.6f} host kernel: oom-kill:constraint=CONSTRAINT_MEMCG,"
              f"task_memcg={PANE},task=sh,pid=9,uid=0\n")
    assert _kills.scope_kills(text, PANE) == [
        _kills.MemoryKill(ONE_PM, 7, "a,b c", PANE, SESSIONS, "group"),
        _kills.MemoryKill(None, None, "", PANE, PANE, "own")]
    assert _kills.CAPS == ("group", "machine", "own")
    assert _kills.LOGS == ("absent", "read", "unread")


def test_systemd_oomds_line_for_the_unit_is_told_with_or_without_a_kill(tmp_path):
    found = read(tmp_path, Journal("", STARTED_LINE + OOMD_LINE))
    assert found.log == "read" and found.kills == () and found.by_oomd is True
    kernel = oom_line(PANE, at=ONE_PM, task="chrome-headless", pid=398112)
    found = read(tmp_path, Journal(kernel, STARTED_LINE + OOMD_LINE))
    assert len(found.kills) == 1 and found.by_oomd is True


def test_the_user_journal_is_not_read_without_a_unit_or_after_a_kill_when_told_so(tmp_path):
    kernel = oom_line(PANE, at=ONE_PM, task="node", pid=5)
    journal = Journal(kernel, STARTED_LINE + OOMD_LINE)
    found = read(tmp_path, journal, oomd_after_kill=False)
    assert found.by_oomd is None and not [a for a in journal.asked if "--user" in a]
    journal = Journal("", STARTED_LINE + OOMD_LINE)
    assert read(tmp_path, journal, oomd_after_kill=False).by_oomd is True
    journal = Journal(kernel)
    found = proc.memory_kills(PANE, STARTED, log=kill_log(journal, tmp_path))
    assert found.by_oomd is None and len(found.kills) == 1
    assert not [a for a in journal.asked if "--user" in a]


def test_a_user_journal_that_cannot_be_read_is_none_not_no(tmp_path):
    assert read(tmp_path, Journal("", None)).by_oomd is None
    assert read(tmp_path, Journal("", "")).by_oomd is None


@pytest.mark.parametrize(("code", "readable", "why"), [
    (0, "", "this user can't read the kernel's log (journalctl -k -b -n 1 gives no line; "
            "the groups adm, systemd-journal or wheel can read it)"),
    (1, "", "this user can't read the kernel's log (journalctl -k -b -n 1 gives no line; "
            "the groups adm, systemd-journal or wheel can read it)"),
    (_kills.NOT_STARTED, "", "journalctl could not be started"),
    (_kills.HUNG, "", "journalctl gave no answer within 10 seconds"),
])
def test_a_log_that_cannot_be_read_says_so_and_why(tmp_path, code, readable, why):
    journal = Journal(oom_line(PANE, at=ONE_PM, task="node", pid=5),
                      STARTED_LINE + OOMD_LINE, readable=readable, code=code)
    found = read(tmp_path, journal)
    assert found == _kills.MemoryKills("unread", why, (), is_whole=False, by_oomd=True)
    assert not [a for a in journal.asked if "--since" in " ".join(a)]


def test_a_read_that_hangs_midway_is_unread_and_not_tried_again(tmp_path):
    journal = Journal([_kills.HUNG, oom_line(PANE, at=ONE_PM, task="node", pid=5)])
    found = read(tmp_path, journal, wait_s=2.0)
    assert found.log == "unread" and found.kills == () and not found.is_whole
    assert found.why == "journalctl gave no answer within 10 seconds"
    assert len([a for a in journal.asked if "-o" in a and "-k" in a]) == 1


def test_no_scope_named_reads_no_kernel_log_but_still_the_units_lines(tmp_path):
    journal = Journal(oom_line(PANE, at=ONE_PM, task="node", pid=5), STARTED_LINE + OOMD_LINE)
    found = proc.memory_kills("", STARTED, unit=UNIT, log=kill_log(journal, tmp_path))
    assert found == _kills.MemoryKills(
        "unread", "no scope was named, so no kill could be tied to one", (), by_oomd=True)
    assert journal.asked == [("--user", f"--unit={UNIT}", "-o", "short-unix")]


def test_a_late_record_is_looked_for_again_until_the_wait_is_over(tmp_path):
    late = oom_line(PANE, at=FIVE_PM, task="claude", pid=AGENT_PID)
    journal = Journal(["", "", late])
    log = kill_log(journal, tmp_path)
    found = proc.memory_kills(PANE, STARTED, wait_s=2.0, log=log)
    assert len(found.kills) == 1 and log.clock() == pytest.approx(0.4)
    journal = Journal("")
    log = kill_log(journal, tmp_path)
    assert proc.memory_kills(PANE, STARTED, wait_s=2.0, log=log).kills == ()
    assert len([a for a in journal.asked if "-o" in a]) == 11
    journal = Journal("")
    proc.memory_kills(PANE, STARTED, log=kill_log(journal, tmp_path))
    assert len([a for a in journal.asked if "-o" in a]) == 1
    assert _kills.RETRY_S == 0.2


def test_with_a_pid_the_wait_goes_on_past_another_processs_kill(tmp_path):
    browser = oom_line(PANE, at=ONE_PM, task="chrome-headless", pid=398112)
    own = oom_line(PANE, at=FIVE_PM, task="claude", pid=AGENT_PID)
    journal = Journal([browser, browser, browser + own])
    log = kill_log(journal, tmp_path)
    found = proc.memory_kills(PANE, STARTED, pid=AGENT_PID, wait_s=2.0, log=log)
    assert [kill.pid for kill in found.kills] == [398112, AGENT_PID]
    assert log.clock() == pytest.approx(0.4)
    journal = Journal([browser, browser + own])
    log = kill_log(journal, tmp_path)
    found = proc.memory_kills(PANE, STARTED, wait_s=2.0, log=log)
    assert [kill.pid for kill in found.kills] == [398112] and log.clock() == 0.0


@pytest.mark.parametrize(("at", "pid", "task_memcg", "kept"), [
    pytest.param(FIVE_PM + 1, AGENT_PID, PANE, True, id="own-stamped-after-the-end"),
    pytest.param(FIVE_PM + 5.001, AGENT_PID, PANE, False, id="own-past-the-grace"),
    pytest.param(FIVE_PM + 1, 398112, PANE, False, id="another-process-after-the-end"),
    pytest.param(FIVE_PM + 1, AGENT_PID, f"{PANE}/child", False, id="own-pid-in-a-child"),
    pytest.param(FIVE_PM - 1, 398112, PANE, True, id="another-process-before-the-end"),
    pytest.param(STARTED - 1, AGENT_PID, PANE, False, id="before-the-start"),
])
def test_with_an_end_a_record_counts_within_the_grace_only_for_the_ended_process(
        tmp_path, at, pid, task_memcg, kept):
    journal = Journal(oom_line(PANE, at=at, task="claude", pid=pid, task_memcg=task_memcg))
    found = read(tmp_path, journal, pid=AGENT_PID, ended_at=FIVE_PM)
    assert [kill.at for kill in found.kills] == ([at] if kept else [])
    until = f"--until=@{FIVE_PM + _kills.MEMORY_END_GRACE_S:.6f}"
    assert journal.asked == [
        ("-k", "-b", "-n", "1"),
        ("-k", "-o", "short-unix", f"--since=@{STARTED:.6f}", until),
        ("--user", f"--unit={UNIT}", "-o", "short-unix", f"--since=@{STARTED:.6f}", until)]


@pytest.mark.parametrize(("ago_s", "waited_s"), [(4.0, 1.0), (0.0, 5.0), (6.0, 0.0)])
def test_with_an_end_the_wait_lasts_no_longer_than_the_grace(tmp_path, ago_s, waited_s):
    journal = Journal("")
    log = kill_log(journal, tmp_path, now=FIVE_PM + ago_s)
    found = proc.memory_kills(PANE, STARTED, unit=UNIT, pid=AGENT_PID, ended_at=FIVE_PM,
                              wait_s=10.0, log=log)
    assert found.kills == () and log.clock() == pytest.approx(waited_s)
    log = kill_log(Journal(""), tmp_path, now=FIVE_PM)
    proc.memory_kills(PANE, STARTED, pid=AGENT_PID, ended_at=FIVE_PM, wait_s=2.0, log=log)
    assert log.clock() == pytest.approx(2.0)


def test_with_an_end_the_wait_ends_at_the_processs_record_or_the_units_oomd_line(tmp_path):
    browser = oom_line(PANE, at=FIVE_PM - 2, task="chrome-headless", pid=398112)
    own = oom_line(PANE, at=FIVE_PM + 1, task="claude", pid=AGENT_PID)
    journal = Journal([browser, browser, browser + own])
    log = kill_log(journal, tmp_path, now=FIVE_PM)
    found = proc.memory_kills(PANE, STARTED, unit=UNIT, pid=AGENT_PID, ended_at=FIVE_PM,
                              wait_s=5.0, log=log)
    assert [kill.pid for kill in found.kills] == [398112, AGENT_PID]
    assert log.clock() == pytest.approx(0.4)
    assert len([a for a in journal.asked if "--user" in a]) == 3
    journal = Journal("", user=OOMD_LINE.replace(f"{FIVE_PM:.6f}", f"{FIVE_PM + 1:.6f}"))
    log = kill_log(journal, tmp_path, now=FIVE_PM)
    found = proc.memory_kills(PANE, STARTED, unit=UNIT, pid=AGENT_PID, ended_at=FIVE_PM,
                              wait_s=5.0, log=log)
    assert found.by_oomd is True and found.kills == () and log.clock() == 0.0


def test_with_an_end_a_log_that_cannot_be_read_is_not_waited_for(tmp_path):
    log = kill_log(Journal("", code=1, readable=""), tmp_path, now=FIVE_PM)
    found = proc.memory_kills(PANE, STARTED, pid=AGENT_PID, ended_at=FIVE_PM, wait_s=5.0,
                              log=log)
    assert found.log == "unread" and log.clock() == 0.0
    log = kill_log(Journal(""), tmp_path, platform="darwin", now=FIVE_PM)
    found = proc.memory_kills(PANE, STARTED, pid=AGENT_PID, ended_at=FIVE_PM, wait_s=5.0,
                              log=log)
    assert found.log == "absent" and log.clock() == 0.0


def test_a_log_that_starts_after_the_time_asked_for_is_not_whole(tmp_path):
    kernel = oom_line(PANE, at=FIVE_PM, task="node", pid=5)
    for booted_at, is_whole in ((STARTED - 1, True), (STARTED, True), (STARTED + 1, False),
                                (None, False)):
        where = tmp_path / str(booted_at)
        where.mkdir()
        found = proc.memory_kills(PANE, STARTED,
                                  log=kill_log(Journal(kernel), where, booted_at=booted_at))
        assert found.log == "read" and len(found.kills) == 1
        assert found.is_whole is is_whole


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_off_linux_the_answer_says_there_is_no_such_log_and_reads_nothing(tmp_path, platform):
    journal = Journal(oom_line(PANE, at=ONE_PM, task="node", pid=5), STARTED_LINE + OOMD_LINE)
    found = proc.memory_kills(PANE, STARTED, unit=UNIT, wait_s=2.0,
                              log=kill_log(journal, tmp_path, platform=platform))
    assert found == _kills.MemoryKills(
        "absent", "this system keeps no log of the kernel's memory kills (Linux does)")
    assert found.kills == () and found.by_oomd is None and not found.is_whole
    assert journal.asked == []


@pytest.mark.skipif(sys.platform.startswith("linux"),
                    reason="on Linux the function's own calls would read the real journal")
def test_on_this_system_the_function_itself_says_there_is_no_such_log():
    found = proc.memory_kills(PANE, STARTED, unit=UNIT, wait_s=2.0)
    assert found.log == "absent" and found.kills == () and found.by_oomd is None


def test_the_journal_call_names_a_hang_and_a_missing_journalctl(monkeypatch):
    asked = []

    def run(argv, **kwargs):
        asked.append((argv, kwargs))
        if "-k" in argv:
            raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
        if "--user" in argv:
            raise FileNotFoundError("journalctl")
        return subprocess.CompletedProcess(argv, 3, stdout="said\n", stderr="")

    monkeypatch.setattr(_kills.subprocess, "run", run)
    assert _kills._journal("-k", "-b") == (_kills.HUNG, "")
    assert _kills._journal("--user") == (_kills.NOT_STARTED, "")
    assert _kills._journal("-n", "1") == (3, "said\n")
    assert asked[0][0] == ["journalctl", "--no-pager", "--quiet", "-k", "-b"]
    assert asked[0][1]["timeout"] == _kills.JOURNAL_TIMEOUT_S == 10.0
    assert _kills.KillLog().journal is _kills._journal


def test_proc_gives_the_names():
    assert proc.memory_kills is _kills.memory_kills
    assert (proc.MemoryKill, proc.MemoryKills, proc.KillLog) == (
        _kills.MemoryKill, _kills.MemoryKills, _kills.KillLog)
    assert proc.MEMORY_END_GRACE_S == _kills.MEMORY_END_GRACE_S == 5.0
