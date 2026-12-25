"""Each wrapper's Windows path starts its adapter as `python -P -c ...`, as ui's helpers
start, so the adapter runs the same from every folder.

The wrapper's own start runs here in the test's process, with its system calls played,
on every system: the adapter's code is swapped for a line that prints
`sys.flags.safe_path`, and the start's real child, through `moxi.proc.spawn`, prints
it. The wrapper stops once that child has answered."""

from __future__ import annotations

import signal
import subprocess
import sys
from types import SimpleNamespace

import pytest

from moxi import proc as moxi_proc
from moxi_comms.adapters import (acp_wrapper, codex_wrapper, opencode_wrapper, pi_wrapper,
                                 session)
from moxi_comms.adapters.pi_adapter import PiAgent

#: What the swapped adapter runs: it prints `sys.flags.safe_path`.
REPORT = "import sys; print(sys.flags.safe_path)"


class _Answered(Exception):
    """Raised by the played spawn once the adapter's child has answered."""


def _codex(tmp_path, env):
    args = codex_wrapper.build_parser().parse_args(["--name", "coder", "--no-window"])
    launch = codex_wrapper.plan(args, cwd=str(tmp_path),
                                endpoint=lambda: (None, "comms' daemon isn't running"))
    codex_wrapper.spawn_and_wait(launch, "codex-host", env, ready_wait=0.1)


def _opencode(tmp_path, env):
    args = opencode_wrapper.build_parser().parse_args(["--name", "probe"])
    launch = opencode_wrapper.plan(args, cwd=str(tmp_path))
    opencode_wrapper.spawn_and_wait(launch, "opencode-host", env, ready_wait=0.1)


def _acp(tmp_path, env):
    args = acp_wrapper.build_parser().parse_args(
        ["--harness", "muse", "--name", "worker", "--cwd", str(tmp_path)])
    item = acp_wrapper.plan(args, check_profile=lambda _h, _m: None)
    item.key = "0123456789ab"
    host = "moxi-turns-acp-host"
    acp_wrapper._spawn_and_wait(item, item.agent, host, item.host_argv(host), env,
                                ready_wait_s=0.1)


def _pi(tmp_path, env):
    agent = PiAgent(qualified="worker", name="worker", scope="global", cwd=str(tmp_path),
                    session_id="sess-1", env={})
    pi_wrapper._spawn_and_wait(session.Session("sess-1", name="worker", harness="pi"),
                               agent, "pi", ["pi"], env, ready_wait=0.1)


def _claude(tmp_path, env):
    session.spawn_and_wait(session.Session("sess-1", name="worker"), "claude", ["claude"],
                           env, ready_wait=0.1)


@pytest.mark.parametrize("module, start", [
    (acp_wrapper, _acp),
    (codex_wrapper, _codex),
    (opencode_wrapper, _opencode),
    (pi_wrapper, _pi),
    (session, _claude),
], ids=["acp", "codex", "opencode", "pi", "claude"])
def test_the_windows_adapter_starts_with_dash_p_and_its_child_has_safe_path(
        tmp_path, monkeypatch, module, start):
    import os

    real_spawn = moxi_proc.spawn
    seen: dict = {}

    def spawn(argv, **kwargs):
        seen["argv"] = list(argv)
        kwargs["stdout"] = subprocess.PIPE
        child = real_spawn(argv, **kwargs)
        try:
            seen["said"] = child.stdout.read().decode().strip()
            seen["code"] = child.wait(timeout=30)
        finally:
            child.stdout.close()
            child.lifeline.close()
        raise _Answered

    monkeypatch.setattr(signal, "SIGBREAK", signal.SIGTERM, raising=False)
    monkeypatch.setattr(signal, "signal", lambda *_a: None)
    monkeypatch.setattr(moxi_proc, "identity",
                        lambda pid: SimpleNamespace(pid=pid, started=17.5))
    monkeypatch.setattr(moxi_proc, "spawn", spawn)
    monkeypatch.setattr(module, "ADAPTER_CODE", REPORT)
    with pytest.raises(_Answered):
        start(tmp_path, dict(os.environ))
    assert seen["argv"][:4] == [sys.executable, "-P", "-c", REPORT]
    assert (seen["code"], seen["said"]) == (0, "True")
