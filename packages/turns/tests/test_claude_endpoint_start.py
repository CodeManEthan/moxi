"""Claude's interactive endpoint (`moxi-turns-endpoint` with no `--harness`) at its start,
as a process: where it can't serve it ends with the leg's `failed` first line saying why
and a non-zero exit, never a traceback for something the system lacks. These run on every
system; `test_claude_endpoint.py`, which serves it, skips on Windows."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from moxi_dev.testing import PROC_WAIT_S
from conftest import write_config
from moxi_turns import claude_leg as leg

#: Claude's endpoint started as the runner starts it: no arguments, nothing on stdin.
ENDPOINT = ("from moxi_turns.claude_endpoint import main\n"
            "raise SystemExit(main())\n")

#: The same, on a signal module with no SIGHUP, as Windows' has none.
NO_SIGHUP_ENDPOINT = ("import signal\n"
                      "vars(signal).pop('SIGHUP', None)\n" + ENDPOINT)


def started(source: str) -> subprocess.CompletedProcess[str]:
    """Run `source` in a child Python with stdin empty, under the test's environment
    (`turns_env`'s config and runtime roots), and wait for it to end by itself. The
    endpoint redirects fd 1 and ignores SIGINT, so it never runs in pytest's own process."""
    return subprocess.run([sys.executable, "-c", source], stdin=subprocess.DEVNULL,
                          capture_output=True, encoding="utf-8", timeout=PROC_WAIT_S)


def failed_line(done: subprocess.CompletedProcess[str]) -> dict:
    """The leg's first line of an endpoint that ended at start, checked to be `failed`
    with a reason, after a non-zero exit with no traceback."""
    assert done.returncode != 0, done.stderr
    assert "Traceback" not in done.stderr, done.stderr
    lines = done.stdout.splitlines()
    assert lines, done.stderr
    first = json.loads(lines[0])
    assert (first["op"], first["leg"]) == (leg.LINE_FAILED, leg.LEG), first
    assert first["error"], first
    return first


@pytest.mark.skipif(sys.platform != "win32",
                    reason="on Linux and macOS the same start serves and waits for its "
                           "session")
def test_on_windows_claude_endpoint_starts_failed_saying_why(turns_env):
    first = failed_line(started(ENDPOINT))
    assert first["error"].startswith("mod.sock: "), first


def test_a_system_with_no_sighup_gets_past_the_signals_to_the_failed_line(turns_env):
    # A renamed key makes the config unreadable, so the endpoint ends at its first
    # failed branch on every system, past the lines that set its signals.
    write_config(turns_env, '[guards]\non = ["turns.removal"]\n')
    done = started(NO_SIGHUP_ENDPOINT)
    first = failed_line(done)
    assert done.returncode == 2, done.stderr
    assert "guards.on" in first["error"], first
