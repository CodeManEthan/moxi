"""The memory scope on this machine's own systemd user manager, through `moxi-dev cap`
and the pytest plugin's re-run.

`live`: never run by a check, and only with `MOXI_TEST_LIVE=1` on Linux with a systemd
user manager that delegates the memory controller; skipped everywhere else. Each test
makes one real scope (`moxi-dev-<name>-<12 hex>.scope`, or the re-run's
`moxi-test-<12 hex>.scope`) with small figures that its command never brings to
MemoryMax, so no test here ends in a kernel OOM kill: the one end is the line watch's own
SIGKILL. Each checks that no scope of its own is left behind.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from moxi import config, proc

from moxi_dev import scope, temp
from moxi_dev.testing import wait_for

# Read when the module loads, before the fence empties the environment.
REAL_ENV = {name: os.environ[name] for name in ("XDG_RUNTIME_DIR",
                                                "DBUS_SESSION_BUS_ADDRESS")
            if name in os.environ}


def _host() -> scope.Host | str:
    return scope.find_host(scope.System(env={**REAL_ENV, "PATH": os.environ.get("PATH", "")}))


pytestmark = pytest.mark.live


@pytest.fixture(autouse=True)
def user_manager():
    found = _host()
    if not isinstance(found, scope.Host):
        pytest.skip(f"needs a systemd user manager with the memory controller ({found})")

ALLOC = """\
import os, sys, time
step_mib, top_mib, pause_s = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3])
held = []
while sum(map(len, held)) < top_mib << 20:
    held.append(os.urandom(step_mib << 20))
    time.sleep(pause_s)
time.sleep(float(sys.argv[4]))
sys.exit(int(sys.argv[5]))
"""

CACHE = """\
import os, sys
where = sys.argv[1]
block = os.urandom(1 << 20)
with open(os.path.join(where, "big"), "wb") as fh:
    for _ in range(800):
        fh.write(block)
os.remove(os.path.join(where, "big"))
many = os.path.join(where, "many")
os.mkdir(many)
for n in range(150_000):
    with open(os.path.join(many, str(n)), "wb") as fh:
        fh.write(b"x")
for n in range(150_000):
    os.remove(os.path.join(many, str(n)))
"""


#: A test that grows by 64 MiB steps, each page touched, 50 ms apart, to 2 GiB. Before
#: the step that takes it to the line (`{line_mib}`), it prints `reached <time>`.
GROWS = """\
import time

def test_grows():
    line_mib = {line_mib}
    reached = False
    held = []
    while sum(map(len, held)) < 2048 << 20:
        if not reached and sum(map(len, held)) + (64 << 20) >= line_mib * (1 << 20):
            reached = True
            print(f"reached {time.time()}", flush=True)
        held.append(b"\\x01" * (64 << 20))
        time.sleep(0.05)
"""


def caps(pattern: str = "moxi-dev-*.scope") -> set[str]:
    listed = subprocess.run(["systemctl", "--user", "list-units", "--all", "--plain",
                             "--no-legend", pattern],
                            env={**REAL_ENV, "PATH": os.environ["PATH"]},
                            capture_output=True, text=True, timeout=30).stdout
    return {line.split()[0] for line in listed.splitlines() if line.strip()}


def cap(tmp_path: Path, high_mib: int, max_mib: int, *command: str) -> tuple[int, list[str]]:
    before = caps()
    env = {**os.environ, **REAL_ENV, "PATH": os.environ["PATH"], scope.WORKERS_ENV: "1",
           scope.MEMORY_HIGH_ENV: str(high_mib), scope.MEMORY_MAX_ENV: str(max_mib)}
    done = subprocess.run([sys.executable, "-m", "moxi_dev", "cap", "--", *command],
                          env=env, cwd=tmp_path, capture_output=True, text=True,
                          timeout=600)
    assert caps() <= before, "a scope was left behind"
    return done.returncode, done.stdout.strip().splitlines()


def script(tmp_path: Path, text: str) -> str:
    path = tmp_path / "work.py"
    path.write_text(textwrap.dedent(text))
    return str(path)


def test_a_small_command_passes_its_code_and_its_leftover_is_ended(tmp_path):
    work = script(tmp_path, ALLOC)
    code, out = cap(tmp_path, 150, 200, "sh", "-c",
                    f'setsid sleep 60 & exec "{sys.executable}" "{work}" 10 20 0 1 3')
    assert code == 3, out
    assert out[-2] == "moxi-dev cap: ended 1 process the command left running"
    assert re.fullmatch(r"moxi-dev cap: memory peak \d+\.\dG, held \d+\.\dG, line 0\.1G, "
                        r"high 0\.1G, max 0\.2G, stalled \d+\.\ds", out[-1]), out


def test_page_cache_and_reclaimable_slab_at_the_cap_are_never_ended(tmp_path):
    kind = subprocess.run(["stat", "-f", "-c", "%T", str(tmp_path)], capture_output=True,
                          text=True).stdout.strip()
    if kind == "tmpfs":
        pytest.skip("the test's tmp is tmpfs, which the cap counts in full; point "
                    "PYTEST_DEBUG_TEMPROOT at a disk")
    work = script(tmp_path, CACHE)
    code, out = cap(tmp_path, 80, 400, sys.executable, work, str(tmp_path))
    assert code == 0, out
    assert not any("ended for memory" in line for line in out), out
    assert out[-1].startswith("moxi-dev cap: memory peak "), out


def test_an_anonymous_grower_is_ended_by_the_line_watch(tmp_path):
    work = script(tmp_path, ALLOC)
    code, out = cap(tmp_path, 80, 400, sys.executable, work, "10", "150", "0.3", "60", "0")
    assert code == 1, out
    ended = [line for line in out if line.startswith("moxi-dev cap: ended for memory: ")]
    assert len(ended) == 1 and "past its line 0.1G under MemoryHigh 0.1G" in ended[0], out
    assert out[-1].startswith("moxi-dev cap: memory ended past its line (held "), out
    unit = re.search(r"(moxi-dev-cap-[0-9a-f]{12}\.scope)", ended[0]).group(1)
    shown = subprocess.run(["systemctl", "--user", "show", "--property=Result", unit],
                           env={**REAL_ENV, "PATH": os.environ["PATH"]},
                           capture_output=True, text=True, timeout=30).stdout
    assert "oom-kill" not in shown


def test_a_bound_core_scope_ends_with_its_killed_outer(tmp_path):
    config.set_value("moxi", "memory_cap.dev_scopes", value=True, by="test")
    before = caps()
    env = {**os.environ, **REAL_ENV, "PATH": os.environ["PATH"], scope.WORKERS_ENV: "1",
           scope.MEMORY_HIGH_ENV: "150", scope.MEMORY_MAX_ENV: "200"}
    child = subprocess.Popen(
        [sys.executable, "-m", "moxi_dev", "cap", "--", "sleep", "60"],
        env=env, cwd=tmp_path, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    unit = ""
    try:
        wait_for(lambda: bool(caps() - before), what="the bound core scope")
        unit = (caps() - before).pop()
        child.kill()
        child.wait(timeout=10)
        wait_for(lambda: unit not in caps(), timeout=2, what="the killed outer's scope end")
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=10)
        if unit in caps():
            subprocess.run(["systemctl", "--user", "stop", unit], env=env,
                           capture_output=True, timeout=30, check=False)


def test_a_runaway_pytest_rerun_is_ended_at_its_line(tmp_path):
    held = proc.capped_here()
    if held is not None and held.kind == "run":
        pytest.skip("this run is under a run cap already, so the plugin would not re-run")
    config.set_value("moxi", "memory_cap.tests", value=True, by="test")
    (tmp_path / "test_grows.py").write_text(
        GROWS.replace("{line_mib}", str(448 * scope.LINE_SHARE)))
    env = {**{name: value for name, value in os.environ.items()
              if name != temp.FENCED_ENV},
           **REAL_ENV, "PATH": os.environ["PATH"], scope.MEMORY_HIGH_ENV: "448",
           scope.MEMORY_MAX_ENV: "512"}
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-s", "-p",
                           "no:cacheprovider", "test_grows.py"], env=env, cwd=tmp_path,
                          capture_output=True, text=True, timeout=300)
    ended_at = time.time()
    said = done.stdout + done.stderr
    assert done.returncode == 1, said
    ended = [line for line in done.stderr.splitlines()
             if line.startswith("moxi-dev test: ended for memory: moxi-test-")]
    assert len(ended) == 1 and "past its line 0.4G under MemoryHigh 0.4G" in ended[0], said
    reached = re.search(r"^reached (\d+\.\d+)$", done.stdout, re.MULTILINE)
    assert reached and ended_at - float(reached.group(1)) <= scope.LINE_HOLD_S + 5, said
    unit = re.search(r"(moxi-test-[0-9a-f]{12}\.scope)", ended[0]).group(1)
    assert unit not in caps("moxi-test-*.scope"), "its scope was left behind"
