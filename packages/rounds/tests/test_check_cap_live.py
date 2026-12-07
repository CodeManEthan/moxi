"""Live Linux proofs for a rounds check's scope: its figure ends only that run, its
waiter binds it, and the scope ends when all of its processes are killed."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from moxi import config, proc
from moxi_dev.testing import wait_for
from test_check import ROUND, build, declare, ran, repo  # noqa: F401 -- fixtures
from test_check_run_ends import ROUNDS, rounds_proc  # noqa: F401 -- fixture

from moxi_rounds import check_line, checking

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(sys.platform != "linux", reason="Linux systemd user scopes"),
]


def _enable() -> None:
    runtime_dir = Path(os.environ["XDG_RUNTIME_DIR"])
    manager = runtime_dir / "systemd"
    if not manager.exists():
        manager.symlink_to(Path(f"/run/user/{os.getuid()}/systemd"),
                           target_is_directory=True)
    config.set_value("moxi", "memory_cap.checks", value=True, by="test")


def _memory(config_file) -> None:
    config_file.write_text(config_file.read_text(encoding="utf-8").replace(
        " }\n", ", memory_mib = 128 }\n"), encoding="utf-8")


def _started() -> tuple[proc.ProcId, str]:
    record = wait_for(
        lambda: (found := check_line.read_holder(checking.lock_file()))
        and "run_pid" in found and found,
        30, what="the capped check to start")
    first = proc.ProcId(record["run_pid"], record["run_started"])
    line = next(line for line in Path(f"/proc/{first.pid}/cgroup").read_text(
        encoding="utf-8").splitlines() if line.startswith("0::"))
    unit = line.strip().rsplit("/", 1)[-1]
    assert unit.startswith("moxi-check-") and unit.endswith(".scope")
    return first, unit


def _not_active(unit: str) -> bool:
    done = subprocess.run(["systemctl", "--user", "show", "--property=ActiveState",
                           "--value", unit], capture_output=True, text=True, check=False)
    return done.stdout.strip() not in ("active", "activating", "deactivating")


def test_a_check_past_its_figure_is_ended_alone_and_records_memory(
        build, declare, config_file):
    path, _tree, _made = build
    _enable()
    declare("held = b'\\x01' * (512 << 20)\n")
    _memory(config_file)

    done = checking.check(ROUND, "B1", by="coder")

    [event] = ran(path)
    assert done.exit_code != 0
    assert event["cap_mib"] == 128 and event["cap_end"] == "memory"
    assert proc.identity(os.getpid()) is not None


def test_a_check_scope_ends_with_its_waiter_within_two_seconds(
        build, declare, rounds_proc, config_file):
    _path, _tree, _made = build
    _enable()
    declare("import time\ntime.sleep(120)\n")
    _memory(config_file)
    rounds = rounds_proc(ROUND, ROUNDS)
    first, unit = _started()
    rounds_proc.leftovers.append(first)

    began = time.monotonic()
    rounds.kill()
    rounds.wait(timeout=10)
    wait_for(lambda: not proc.alive(first) and _not_active(unit), 2,
             what="the check scope to end with its waiter")

    assert time.monotonic() - began <= 2


def test_a_check_scope_ends_when_every_process_in_it_is_killed(
        build, declare, rounds_proc, config_file):
    path, _tree, _made = build
    _enable()
    declare("import time\ntime.sleep(120)\n")
    _memory(config_file)
    rounds = rounds_proc(ROUND, ROUNDS)
    first, unit = _started()
    rounds_proc.leftovers.append(first)

    killed = subprocess.run(["systemctl", "--user", "kill", "--kill-whom=all",
                             "--signal=SIGKILL", unit], capture_output=True, text=True,
                            check=False)
    assert killed.returncode == 0, killed.stderr
    assert rounds.wait(timeout=10) == 0
    wait_for(lambda: not proc.alive(first) and _not_active(unit), 2,
             what="the empty check scope to end")

    [event] = ran(path)
    assert event["cap_mib"] == 128 and event["exit_code"] != 0
