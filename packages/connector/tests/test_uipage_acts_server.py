"""The connector's page acts over a real page server process: while a job waits, the
server doesn't exit for being idle, and once the job ends it does.

The connector announces no page, so a module made for the test announces the connector's
own declaration, `moxi_connector.uipage:PAGE`, and the runner serves it under that
module's name. Every handler is the connector's and reads the connector's folders of the
test's home, which the server inherits.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from kit import wait_for
from moxi_dev.testing import PROC_WAIT_S
from uipage_kit import loopback, seed_grants

from moxi import files, proc, terminal
from moxi_connector import grants

MODULE = "pconnector"
IDLE_S = 0.5
#: How long after the job ends the server may take to exit: the idle time, and slack for
#: its idle look and its exit.
EXIT_WITHIN = IDLE_S + 5
JOB = "0123456789abcdef0123456789abcdef"


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("connector-page-site")
    package = root / f"moxi_{MODULE}"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "module.py").write_text(
        "INTERFACES = frozenset({1})\nAPI = None\nCLI = None\n"
        "SUMMARY = 'A page served for a test.'\n"
        "OPTIONAL = {}\nGATED = {}\nINTERNAL_ENV = {}\nSETTINGS = None\nSETUP = None\n"
        "SEGMENT = None\nPAGE = 'moxi_connector.uipage:PAGE'\n")
    info = root / f"moxi_{MODULE}-0.1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: moxi-{MODULE}\n"
                                   "Version: 0.1.0\n")
    (info / "entry_points.txt").write_text(
        f"[moxi.modules]\n{MODULE} = moxi_{MODULE}.module\n")
    return root


class Server:
    """One page server of the test's module, its stdout a pipe and its stderr a file."""

    def __init__(self, site: Path, cwd: Path, log: Path):
        argv = [sys.executable, "-P", "-m", "moxi_ui.loopback.serve", MODULE,
                "--idle-s", str(IDLE_S)]
        path = os.pathsep.join([str(site), *filter(None, [os.environ.get("PYTHONPATH")])])
        env = {**os.environ, "PYTHONPATH": path, f"MOXI_{MODULE.upper()}_LOG_LEVEL": "info"}
        self.log = log
        self._err = open(log, "ab")  # noqa: SIM115 - closed in end()
        self.proc = proc.spawn(argv, lifeline="stdin", cwd=cwd, env=env,
                               stdout=subprocess.PIPE, stderr=self._err)

    def ready(self) -> None:
        line: list[bytes] = []
        reader = threading.Thread(target=lambda: line.append(self.proc.stdout.readline()),
                                  daemon=True)
        reader.start()
        reader.join(PROC_WAIT_S)
        assert line and re.fullmatch(rb"ready [0-9a-f]{32}\n", line[0]), self.stderr()

    def stderr(self) -> str:
        self._err.flush()
        return self.log.read_text(errors="replace")

    def end(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(PROC_WAIT_S)
        self.proc.stdout.close()
        self._err.close()


@pytest.fixture
def server(site, tmp_path):
    cwd = tmp_path / "cwd"
    cwd.mkdir(mode=0o700)
    started = Server(site, cwd, tmp_path / "server.log")
    yield started
    started.end()


def test_the_page_server_doesnt_exit_idle_while_a_job_runs(config_file, server):
    lb = loopback()
    config_file("")
    seed_grants()
    terminal.write(dict(os.environ))
    lock = grants.grants_path().with_name(grants.grants_path().name + ".lock")
    with files.lock(lock):
        server.ready()
        info = lb.read_runtime(MODULE)
        assert info is not None
        assert lb.call(info, "POST", "/api/revoke", {"grant": "0a0b0c0d", "job": JOB}) == (
            202, {"status": f"/api/status?job={JOB}"})
        held = time.monotonic()
        # The job waits on the grants file's lock, which this test holds. Several idle
        # runs pass; the server stays, and its job reads running.
        while time.monotonic() - held < IDLE_S * 6:
            assert server.proc.poll() is None, server.stderr()
            time.sleep(IDLE_S / 5)
        status, got = lb.call(info, "GET", f"/api/status?job={JOB}")
        assert (status, got["phase"]) == (200, "running"), got
    got = wait_for(lambda: (lambda s: s if s["phase"] != "running" else None)(
        lb.call(info, "GET", f"/api/status?job={JOB}")[1]))
    assert (got["phase"], got["outcome"]) == ("done", "revoked"), got
    assert grants.Store().view()["grants"]["0a0b0c0d"]["revoked_by"] == "page"
    ended = time.monotonic()
    deadline = ended + EXIT_WITHIN
    while server.proc.poll() is None:
        assert time.monotonic() < deadline, server.stderr()
        time.sleep(0.02)
    assert server.proc.returncode == 0, server.stderr()
    assert "stopping: idle" in server.stderr()
