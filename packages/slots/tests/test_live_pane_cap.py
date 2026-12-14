"""The pane cap on this machine's own systemd user manager, with a real tmux.

`live`: only with `MOXI_TEST_LIVE=1`, on Linux with tmux 3.2 or newer and a systemd user
manager that delegates the memory controller; skipped elsewhere. Each test makes its
scopes in a slice of its own (`moxi-<mark>`), which it stops when it ends.
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest

from moxi import paths, proc
from moxi_slots import launch, places, slots, tmux

from slots_kit import kill, pane_field, record, wait_answer, wait_for

pytestmark = [pytest.mark.live,
              pytest.mark.touches("packages/slots/src/moxi_slots/shell.py",
                                  "packages/slots/src/moxi_slots/server.py",
                                  "packages/slots/src/moxi_slots/module.py")]

# Read when the module loads, before the fence empties the environment: what reaches the
# user manager.
REAL_ENV = {name: os.environ[name] for name in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
            if name in os.environ}


@pytest.fixture
def user_manager(monkeypatch):
    """A slice root of the test's own (`moxi-<mark>`), stopped at teardown; skips without
    a user manager that delegates the memory controller."""
    if not sys.platform.startswith("linux"):
        pytest.skip("the scope backend is Linux's")
    env = {**REAL_ENV, "PATH": os.environ.get("PATH", "")}
    plan = proc.cap_plan(proc.Cap(64), env=env)
    if plan.backend != "scope":
        pytest.skip(f"needs a systemd user manager with the memory controller ({plan.why})")
    mark = f"t{secrets.token_hex(4)}"
    monkeypatch.setattr("moxi._cap._SLICE_ROOT", f"moxi-{mark}")
    yield mark
    subprocess.run(["systemctl", "--user", "stop", f"moxi-{mark}.slice"],
                   env={**os.environ, **REAL_ENV}, capture_output=True, timeout=30)


def cgroup(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/cgroup") as fh:
            return next(line[3:].strip() for line in fh if line.startswith("0::"))
    except (OSError, StopIteration):
        return ""


def figures_of(where: str) -> dict[str, str]:
    """A cgroup's memory figures, read from its files."""
    return {name: (Path("/sys/fs/cgroup" + where) / name).read_text().strip()
            for name in ("memory.max", "memory.swap.max", "memory.oom.group")}


def test_a_slots_pane_runs_in_a_pane_scope_in_the_sessions_slice(server, user_manager):
    slots.create([1])
    record("memory.pane_max_mib", 256)
    record("memory.pane_swap_mib", 64)
    env = {**REAL_ENV, "PATH": os.environ["PATH"]}
    placed = launch.start(1, ["sleep", "60"], env=env, cwd="/", label="capped")
    assert placed.exec == "started"
    pid = int(pane_field(placed.pane_id, "pane_pid"))
    wait_for(lambda: pane_field(placed.pane_id, "pane_current_command") == "sleep",
             what="sleep, the pane's own pid, past systemd-run and the binder")
    where = cgroup(pid)
    assert (f"/moxi-{user_manager}.slice/moxi-{user_manager}-sessions.slice/moxi-pane-"
            in where)
    # A job scope: the kernel's kill past its MemoryMax takes one process, not the scope.
    assert figures_of(where) == {"memory.max": str(256 << 20),
                                 "memory.swap.max": str(64 << 20), "memory.oom.group": "0"}


def test_a_pane_tmux_makes_with_its_own_command_sits_in_its_servers_slice(tmux_path,
                                                                         user_manager):
    sessions = f"moxi-{user_manager}-sessions.slice"
    started = subprocess.Popen(
        ["systemd-run", "--user", "--scope", "--quiet", f"--slice={sessions}",
         str(paths.script("moxi-slots-server"))],
        env={**os.environ, **REAL_ENV}, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
    try:
        wait_answer()
        slots.create([1])
        pid = int(tmux.call("new-window", "-d", "-P", "-F", "#{pane_pid}", "-t", "=slot-1:",
                            "sleep 60").out.strip())
        assert f"/{sessions}/" in cgroup(pid)
    finally:
        kill(tmux_path, places.socket(), started)

