"""Unit checks for the process waits used by the launcher's live probes."""

from __future__ import annotations

import shlex
import subprocess
import sys
import types

from test_live_acts import processes_running, wait_command


class Process:
    def __init__(self, pid: int, argv: list[str]) -> None:
        self.pid = pid
        self.argv = argv

    def cmdline(self) -> list[str]:
        return self.argv


def test_wait_discovery_ignores_a_headless_wrappers_brief(monkeypatch):
    token = "moxi-queue-wrap-unit-token"
    code = f"import time; time.sleep(120)  # {token}"
    command = wait_command(120, token)
    wrapper = Process(
        41,
        [sys.executable, "-m", "moxi_comms", "codex", "--headless", "--brief",
         f"Run the shell command `{command}` in one tool call."],
    )
    wait = Process(42, [sys.executable, "-c", code])
    monkeypatch.setattr("test_live_acts.psutil.process_iter", lambda: [wrapper, wait])

    assert processes_running(code) == [wait.pid]


def test_wait_command_quotes_for_the_system_shell(monkeypatch):
    token = "moxi-wait-command-unit-token"
    code = f"import time; time.sleep(120)  # {token}"
    argv = [sys.executable, "-c", code]

    monkeypatch.setattr("test_live_acts.os", types.SimpleNamespace(name="posix"))
    assert wait_command(120, token) == shlex.join(argv)

    monkeypatch.setattr("test_live_acts.os", types.SimpleNamespace(name="nt"))
    assert wait_command(120, token) == subprocess.list2cmdline(argv)
