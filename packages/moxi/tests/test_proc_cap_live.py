"""The capped start on this machine's own systemd user manager, and inside Codex's sandbox.

`live`: only with `MOXI_TEST_LIVE=1`, on Linux with a systemd user manager that delegates
the memory controller (the Codex test needs `codex` on PATH instead); skipped everywhere
else. Each test makes its scopes in a slice of its own, whose figures it sets, and stops
that slice when it ends. The figures are small: at most a few hundred MiB move.
"""

from __future__ import annotations

import dataclasses
import os
import secrets
import shutil
import subprocess
import sys
import textwrap
import time

import pytest

from moxi import _cap, config, proc

pytestmark = [pytest.mark.live,
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="the scope backend and Codex's Linux sandbox")]

# Read when the module loads, before the fence empties the environment.
REAL_ENV = {name: os.environ[name] for name in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
            if name in os.environ}

#: Allocates in steps of `step` MiB to `top` MiB, writing to each page, then waits; first
#: it prints its slice's MemoryMax, read inside its scope before anything is held.
ALLOC = textwrap.dedent("""\
    import sys, time
    step, top, pause = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3])
    with open("/proc/self/cgroup") as fh:
        path = [line[3:].strip() for line in fh if line.startswith("0::")][0]
    with open("/sys/fs/cgroup" + path + "/../memory.max") as fh:
        print(fh.read().strip(), flush=True)
    held = []
    while sum(map(len, held)) < top << 20:
        block = bytearray(step << 20)
        block[::4096] = b"x" * (len(block) // 4096)
        held.append(block)
        time.sleep(pause)
    print("held", flush=True)
    time.sleep(60)
    """)


@pytest.fixture
def user_manager(monkeypatch):
    found = _cap.find_host(_cap.System(env={**REAL_ENV, "PATH": os.environ.get("PATH", "")}))
    if not isinstance(found, _cap.Host):
        pytest.skip(f"needs a systemd user manager with the memory controller ({found})")
    for name, value in REAL_ENV.items():
        monkeypatch.setenv(name, value)
    mark = f"t{secrets.token_hex(4)}"
    monkeypatch.setattr(_cap, "_SLICE_ROOT", f"moxi-{mark}")
    yield mark
    subprocess.run(["systemctl", "--user", "stop", f"moxi-{mark}.slice"],
                   capture_output=True, timeout=30)
    subprocess.run(["systemctl", "--user", "revert", f"moxi-{mark}-tests.slice"],
                   capture_output=True, timeout=30)
    subprocess.run(["systemctl", "--user", "reset-failed", f"moxi-test-{mark}-*.scope"],
                   capture_output=True, timeout=30)


def shown(unit: str, *names: str) -> dict[str, str]:
    said = subprocess.run(["systemctl", "--user", "show", f"--property={','.join(names)}",
                           unit], capture_output=True, text=True, timeout=30).stdout
    return dict(line.partition("=")[::2] for line in said.splitlines() if line)


def test_a_run_past_its_cap_ends_in_ram_after_its_group_figure_is_set(user_manager,
                                                                      tmp_path):
    config.set_value("moxi", "memory_cap.tests_max_mib", 256, by="test")
    plan = _cap.cap_plan(_cap.Cap(128, name=f"test-{user_manager}"))
    out = tmp_path / "out"
    child = proc.spawn([sys.executable, "-c", ALLOC, "16", "512", "0.05"], cap=plan,
                       stdout=open(out, "wb"))
    group = shown(plan.unit, "ControlGroup")["ControlGroup"]
    peak_file = _cap.CGROUP_ROOT / group.lstrip("/") / "memory.swap.peak"
    swap_peaks = []
    while child.poll() is None:
        try:
            swap_peaks.append(int(peak_file.read_text()))
        except (OSError, ValueError):
            pass
        time.sleep(0.02)
    child.wait()
    assert child.returncode == -9
    assert out.read_text().split()[0] == str(256 << 20)  # set before the scope started
    assert shown(plan.unit, "Result")["Result"] == "oom-kill"
    assert swap_peaks and set(swap_peaks) == {0}
    assert shown(plan.slice_name, "MemoryMax")["MemoryMax"] == str(256 << 20)


def wait_held(out, child: subprocess.Popen, seconds: float = 30) -> None:
    deadline = time.monotonic() + seconds
    while "held" not in out.read_text():
        assert child.poll() is None, "the run ended before it held its memory"
        assert time.monotonic() < deadline, "the run did not hold its memory"
        time.sleep(0.05)


def test_two_runs_past_their_groups_figure_end_one_whole_run(user_manager, tmp_path):
    config.set_value("moxi", "memory_cap.tests_max_mib", 256, by="test")
    cap = _cap.Cap(224, name=f"test-{user_manager}")
    runs = []
    try:
        # The first holds 96 MiB; the second grows to 192, each under its own cap, so
        # the two pass the group's 256 MiB and the group's kill takes the larger run.
        for n, top in enumerate((96, 192)):
            out = tmp_path / f"out{n}"
            child = proc.spawn([sys.executable, "-c", ALLOC, "8", str(top), "0.05"],
                               cap=cap, stdout=open(out, "wb"))
            runs.append((child, out))
            if n == 0:
                wait_held(out, child)
        (small, small_out), (large, _) = runs
        assert large.wait(30) == -9
        time.sleep(0.5)
        assert small.poll() is None
        assert "held" in small_out.read_text()
    finally:
        for child, _ in runs:
            child.lifeline.close()
            child.kill()
            child.wait()


def test_below_253_a_run_past_its_cap_still_ends_whole(user_manager):
    plan = _cap.cap_plan(_cap.Cap(128, name=f"test-{user_manager}"))
    plan = dataclasses.replace(plan, host=dataclasses.replace(plan.host, manager=252))
    argv = _cap.capped_argv(plan, ["sh", "-c", 'sleep 60 & echo $!; "$0" -c "$1" 16 512 0.01;'
                                   " wait", sys.executable, ALLOC])
    # A user manager below 253 takes no OOMPolicy, and its kernel kill ends one process.
    cut = argv.index("--")
    argv[cut:cut] = ["-p", "OOMPolicy=continue"]
    run = subprocess.Popen(argv, stdout=subprocess.PIPE, text=True, start_new_session=True)
    try:
        sleeper = proc.identity(int(run.stdout.readline()))
        assert run.wait(20) == -9
        deadline = time.monotonic() + 2
        while proc.alive(sleeper):
            assert time.monotonic() < deadline, "the run's other process outlived the kill"
            time.sleep(0.05)
    finally:
        run.kill()
        run.wait()


def test_a_capped_run_in_codexs_sandbox_says_which_backend_it_got(tmp_path):
    codex = shutil.which("codex")
    if codex is None:
        pytest.skip("Codex is not installed")
    code = textwrap.dedent("""\
        from moxi import proc
        plan = proc.cap_plan(proc.Cap(128))
        done = proc.run(["python3", "-c", "print(1)"], timeout_s=60, cap=plan)
        print(plan.backend, done.returncode, done.stdout.decode().strip())
        """)
    home = tmp_path / "codex-home"
    home.mkdir()
    done = subprocess.run([codex, "sandbox", "--", sys.executable, "-c", code],
                          env={**os.environ, "CODEX_HOME": str(home)}, capture_output=True,
                          text=True, timeout=120)
    words = done.stdout.split()
    assert done.returncode == 0, done.stderr
    assert words[0] in ("scope", "watch")
    assert words[1:] == ["0", "1"]
    print(f"Codex's sandbox gives a run the {words[0]} backend")
