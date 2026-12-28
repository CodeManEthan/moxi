"""Memory readers use the system's live values and can account for this test process."""

import os
import sys

import psutil
import pytest

from moxi_launcher import memory_read as read


def test_machine_figures_are_sensible():
    memory = read.read_memory()
    assert 0 <= memory.available_mib <= memory.total_mib
    assert memory.total_mib == psutil.virtual_memory().total // read.MIB
    assert memory.swap_used_mib >= 0
    assert memory.swap_free_mib >= 0
    if sys.platform == "darwin":
        assert memory.pressure in {"normal", "warning", "critical"}
    elif sys.platform == "win32":
        assert "% of commit limit free" in memory.pressure
    elif sys.platform.startswith("linux"):
        assert not memory.critical


def test_live_process_table_includes_this_test():
    pid = os.getpid()
    process = read.read_process(pid)
    assert process is not None
    assert process.name
    assert process.parent_pid == os.getppid()
    assert process.held_mib is not None and process.held_mib > 1
    holders = read.read_holders(read.read_memory(), before=lambda: True)
    assert holders is not None
    assert any(p.pid == pid and p.held_mib and p.held_mib > 1
               for group in holders.groups for p in group.processes)


def test_optional_swap_counter_can_be_unavailable(monkeypatch):
    def unavailable():
        raise RuntimeError("page-file counter unavailable")

    monkeypatch.setattr(read.psutil, "swap_memory", unavailable)
    memory = read.read_memory()
    assert memory.total_mib > 0
    assert memory.swap_used_mib == memory.swap_free_mib == 0


@pytest.mark.parametrize(("used", "critical"), [(900, False), (901, True), (1100, True)])
def test_windows_commit_cutoff(monkeypatch, used, critical):
    monkeypatch.setattr(read, "_windows_commit", lambda: (used, 1000))
    assert read.read_pressure("win32")[1] is critical


@pytest.mark.parametrize(("level", "expected"), [(1, "normal"), (2, "warning"), (4, "critical")])
def test_mac_pressure_words(monkeypatch, level, expected):
    monkeypatch.setattr(read, "_mac_pressure", lambda: level)
    assert read.read_pressure("darwin") == (expected, level == 4)


def test_groups_capped_tests_and_sessions_separately():
    process = read.ProcessMemory
    memory = read.MachineMemory(total_mib=8000, available_mib=5000)
    holders = read.account((
        process(11, 1, 2, "codex", 500, "moxi-job-aabb.scope", "codex exec"),
        process(12, 11, 3, "bash", 100, "moxi-job-aabb.scope"),
        process(13, 11, 4, "python", 600, "moxi-dev-tests-aabb.scope"),
        process(14, 13, 5, "python", 300, "moxi-dev-tests-aabb.scope"),
        process(15, 1, 6, "claude", 200),
        process(16, 1, 7, "bash", 100, "moxi-job-aabb.scope"),
        process(17, 11, 1, "other", 40),
    ), (read.SessionRoot(11, 2, "builder", "builder@work"),), {"/tmp": 100}, memory)
    groups = {holder.name: holder for holder in holders.groups}
    assert set(groups) == {"builder", "capped test or check", "claude (PID 15)", "other", "/tmp"}
    assert groups["builder"].held_mib == 700
    assert groups["builder"].launch_word == "codex exec"
    assert groups["builder"].to == "builder@work"
    assert groups["capped test or check"].held_mib == 900
    assert holders.unnamed_mib == 1060
    assert sorted(holders.sessions().values()) == [200, 700]


def test_a_reused_pid_cannot_get_an_old_sessions_name():
    memory = read.MachineMemory(total_mib=8000, available_mib=7500)
    holders = read.account((read.ProcessMemory(4, 1, 4, "python", 30),),
                           (read.SessionRoot(4, 2, "agent"),), {}, memory)
    assert [holder.name for holder in holders.groups] == ["python"]
    assert holders.sessions() == {}


def test_run_caps_take_precedence_over_session_ancestry():
    process = read.ProcessMemory
    memory = read.MachineMemory(total_mib=8000, available_mib=7500)
    marker = (30, 5, 14, 5)
    holders = read.account((
        process(11, 1, 2, "codex", 70.25),
        process(12, 11, 3, "python", 60, "moxi-check-aabb.scope"),
        process(13, 12, 4, "python", 30),
        process(14, 11, 5, "python", 60, watch=marker),
        process(15, 14, 6, "python", 40),
        process(30, 1, 5, "python", 3),
        process(31, 11, 7, "bash", 0.25, watch=(30, 1, 14, 5)),
    ), (), {}, memory)
    assert list(holders.sessions().values()) == [70.5]
    assert sorted(h.held_mib for h in holders.groups if h.key.startswith("test:")) == [90, 100]


def test_partial_scan_is_not_an_empty_snapshot(monkeypatch):
    monkeypatch.setattr(read, "read_roots", tuple)
    monkeypatch.setattr(read.psutil, "pids", lambda: [1])
    memory = read.MachineMemory(total_mib=8000, available_mib=7500)
    assert read.read_holders(memory, before=lambda: False) is None
