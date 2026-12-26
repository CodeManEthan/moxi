"""Each harness's Stop bound, written from the session's Stop bound: long for a reporting
child that awaits a reply, within the harness's own ceiling, and the main agent's
unchanged beside it."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import pytest

from claude_runner import FakeRunner, pipe_pair
from conftest import end_endpoint, write_config
from moxi_turns import claude_endpoint
from moxi_turns import claude_leg as leg
from moxi_turns import codex_hooks
from moxi_turns import report as rp
from moxi_turns.claude_endpoint import ClaudeHarness
from moxi_turns.claude_host import ClaudeHostHarness, parse
from moxi_turns.codex import CodexHarness
from moxi_turns.endpoint import Endpoint
from moxi_turns.listeners import Registry
from moxi_turns.pi_endpoint import PiHarness
from moxi_turns.run_limit import RUN_LIMIT_ENV, run_limit_stamp

pi_off_windows = pytest.mark.skipif(sys.platform == "win32",
                                    reason="Windows: Pi's extension reaches turns on a Unix "
                                    "socket, which Node can't open there")

SID = "0b6a3c34-6f8e-4a8e-9a43-2f7f6f0c1a11"
#: The ping's wait in a hook command, which writes each word quoted or bare.
WAIT = re.compile(r"--wait-s\W+([0-9.]+)")


def fork_env(*, limit_s=180):
    """A reporting child's environment: a duty that awaits `reply`, and a run limit."""
    d = rp.Duty(child="sub", parent=None, invocation="i-b", target="caller",
                await_by="reply")
    env = {**os.environ, rp.REPORT_ENV: d.stamp()}
    if limit_s:
        env[RUN_LIMIT_ENV] = run_limit_stamp(limit_s, 0)
    return env


def main_env():
    return {k: v for k, v in os.environ.items() if k not in (rp.REPORT_ENV, RUN_LIMIT_ENV)}


@pytest.fixture
def prepared(turns_env):
    made = []

    def make(harness, env):
        ep = Endpoint(harness, registry=Registry(), session_id=SID, env=env).prepare()
        made.append(ep)
        return ep

    yield make
    for ep in made:
        end_endpoint(ep)


def test_the_claude_hosts_stop_ping_and_hook_timeout(prepared, tmp_path):
    def stop_hook(env):
        plan = parse(["--cwd", str(tmp_path), "--session-id", SID, "--"], env=env)
        harness = ClaudeHostHarness(plan, env=env, ping="moxi-turns-ping",
                                    out=open(os.devnull, "wb"))
        ep = prepared(harness, env)
        (hook,) = harness._settings["hooks"]["Stop"][0]["hooks"]
        return ep, float(WAIT.search(hook["command"]).group(1)), hook["timeout"]

    fork, wait_s, timeout_s = stop_hook(fork_env())
    assert fork.stop_bound_s == 62.0
    assert (wait_s, timeout_s) == (63.0, 68)
    main, wait_s, timeout_s = stop_hook(main_env())
    assert main.stop_bound_s == main.stop_wait_s == 2.0
    assert (wait_s, timeout_s) == (3.0, 8)


def test_codexs_stop_ping_waits_the_long_bound_under_its_hook_limit(prepared, turns_env,
                                                                     short_runtime):
    write_config(turns_env, "[report]\nawait_wait_ms = 900000\n")

    def stop_wait(env):
        seen = {}

        class Server:
            def __init__(self, sock, *, env, cwd, argv):
                seen["argv"] = argv

        harness = CodexHarness(short_runtime, window=False, binary="codex", ping=["ping"],
                               app_server_factory=Server)
        ep = prepared(harness, env)
        (flag,) = [a for a in seen["argv"] if a.startswith("hooks.Stop=")]
        return ep, float(WAIT.search(flag).group(1))

    fork, wait_s = stop_wait(fork_env(limit_s=0))
    assert fork.stop_bound_s == codex_hooks.CODEX_HOOK_LIMIT_S - 1
    assert wait_s == codex_hooks.CODEX_HOOK_LIMIT_S
    main, wait_s = stop_wait(main_env())
    assert main.stop_bound_s == 2.0
    assert wait_s == 3.0


def first_line(make_harness, env):
    """The first line a leg harness writes for an endpoint with `env`."""
    r, w = pipe_pair()
    harness = make_harness(w)
    ep = Endpoint(harness, registry=Registry(), env=env)
    try:
        ep.prepare()
        harness.serve(str(Path(ep.dir) / "mod.sock"))
        runner = FakeRunner(r)
        harness.first_line()
        return runner.wait_first()
    finally:
        end_endpoint(ep)
        w.close()


def test_the_claude_runners_first_line_carries_the_bound_capped_at_its_ceiling(turns_env):
    if not leg.serves():
        pytest.skip("this Python cannot serve the leg")

    def make(w):
        return ClaudeHarness(w, pid=os.getpid())

    ceiling_ms = claude_endpoint.STOP_CEILING_S * 1000
    assert first_line(make, fork_env())["stop_wait_ms"] == ceiling_ms - 1000
    assert first_line(make, main_env())["stop_wait_ms"] == 2000


@pi_off_windows
def test_pis_first_line_carries_the_long_bound(turns_env):
    if not leg.serves():
        pytest.skip("this Python cannot serve the leg")

    def make(w):
        return PiHarness(w, pid=os.getpid())

    assert first_line(make, fork_env())["stop_wait_ms"] == 62000
    assert first_line(make, main_env())["stop_wait_ms"] == 2000


def test_acp_and_opencode_answer_the_stop_in_process_and_keep_todays_bound(
        turns_env, tmp_path):
    from fake_harness import FakeHarness
    from moxi_turns.acp.host import AcpHost
    from moxi_turns.acp.profiles import test_profile
    from moxi_turns.opencode import OpenCodeHarness

    acp = AcpHost(test_profile(("true",)), cwd=tmp_path)
    opencode = FakeHarness(can=OpenCodeHarness.can)
    for harness in (acp, opencode):
        assert "steer" not in harness.can
        ep = Endpoint(harness, registry=Registry(), env=fork_env())
        assert ep.reporter is not None
        assert ep.await_s == 0 and ep.stop_bound_s == ep.stop_wait_s == 2.0
