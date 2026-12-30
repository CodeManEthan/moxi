"""The real turns Codex host behind comms, with the fake app-server binary."""

from __future__ import annotations

import os
import signal
import subprocess
import sys

import pytest
from conftest import LIVE_S, clock_reads_warm, cursor_of, wait_until

from fake_codex import calls, control_call, events, install
from moxi import proc as moxi_proc
from moxi_comms import codex_threads

#: What every test here rests on that Windows lacks, beside its own reason: turns' host
#: runs there, but comms' stand-in Codex is a sh script (`fake_codex.install`),
#: and its app-server listens on a Python AF_UNIX socket, which Python on Windows lacks.
STAND_IN = ("Windows: the stand-in Codex is a sh script whose app-server listens on a "
            "Python AF_UNIX socket")
#: The stop these tests end with: SIGTERM, then exit 0 from the wrapper, a clean stop
#: Windows doesn't give (its SIGTERM is TerminateProcess, and the exit is 1).
CLEAN_STOP = "; the wrapper is stopped by SIGTERM and must exit 0"
#: The turn's end these tests call for through the stand-in's control socket, another
#: Python AF_UNIX socket (`control_call`).
CONTROL = "; the turn is ended through the stand-in's AF_UNIX control socket"


IDENTITY = "hosted@proj-a"
#: How long a wrapper gets to stop on SIGTERM before it is killed.
STOP_GRACE = 20


@pytest.fixture
def spawn():
    """The wrappers, started tied to this worker (`moxi.proc.tie`), which nothing else
    reaps. Each one, with what it started, dies with this worker (a worker killed past
    its timeout runs no teardown), and the teardown stops every one still running,
    SIGTERM then SIGKILL, waits for it, and closes its lifeline, however the test
    ended."""
    procs = []

    def _spawn(argv, **kwargs):
        proc = moxi_proc.tie(argv, **kwargs)
        procs.append(proc)
        return proc

    yield _spawn
    for proc in procs:
        stop(proc)
        proc.lifeline.close()


def stop(proc) -> str:
    """Stop a wrapper, SIGTERM then SIGKILL after `STOP_GRACE`, and wait for it.
    Returns its output (a second call returns it again)."""
    if proc.poll() is None:
        proc.send_signal(signal.SIGTERM)
    try:
        output = proc.communicate(timeout=STOP_GRACE)[0]
    except subprocess.TimeoutExpired:
        proc.kill()
        output = proc.communicate()[0]
    return output or ""


def wrapper(spawn, records, tmp_path):
    """`moxi-comms-codex` for IDENTITY over turns' real host and the fake `codex`."""
    binary = install(tmp_path / "bin")
    work = tmp_path / "work"
    work.mkdir()
    config = tmp_path / "candidate.toml"
    config.write_text(f'[codex.agents."{IDENTITY}"]\ncwd = "{work}"\n')
    env = dict(os.environ)
    env.update({
        "PATH": f"{binary.parent}{os.pathsep}{env.get('PATH', '')}",
        "FAKE_CODEX_DIR": str(records),
        "MOXI_TURNS_RUNTIME_DIR": env["MOXI_COMMS_RUNTIME_DIR"],
    })
    return spawn(
        [sys.executable, "-m", "moxi_comms.adapters.codex", IDENTITY,
         "--config", str(config)],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def digest_with(records, message_id) -> list:
    """The `turn/start` and `turn/steer` calls whose input names the message."""
    return [c["method"] for c in calls(records)
            if c["method"] in ("turn/start", "turn/steer")
            and any(f"msg {message_id}" in (item.get("text") or "")
                    for item in c["params"].get("input") or [])]


@pytest.mark.skipif(sys.platform == "win32", reason=STAND_IN + CONTROL + CLEAN_STOP)
def test_mail_sent_through_the_daemon_reaches_the_hosted_thread_and_settles(
        rig, tmp_path, monkeypatch, spawn):
    """comms' own path over turns' real host: `moxi comms send`, the daemon, the
    wrapper, turns' host and the app-server. The cursor moves when the turn ends."""
    clock_reads_warm(monkeypatch, "codex")
    records = tmp_path / "records"
    records.mkdir()
    proc = wrapper(spawn, records, tmp_path)
    try:
        assert wait_until(lambda: IDENTITY in rig.daemon.bindings, LIVE_S), \
            proc.stdout.read() if proc.poll() is not None else "no binding"
        assert wait_until(lambda: rig.daemon.bindings[IDENTITY].session_id, LIVE_S)
        # The launch opens its thread with an injected item, not a turn, so the mail
        # starts the thread's first turn.
        assert calls(records, "thread/inject_items") and not calls(records, "turn/start")
        code, out = rig.cli(["send", "--posture", "none", IDENTITY, "through the daemon"],
                             name="main", scope="proj-a")
        assert code == 0, out
        mid = out.split()[1]
        assert wait_until(lambda: digest_with(records, mid), LIVE_S), calls(records)
        assert cursor_of(IDENTITY) != mid, "not before the turn ends"
        control_call(records, {"op": "complete"})
        assert wait_until(lambda: cursor_of(IDENTITY) == mid, LIVE_S)
    finally:
        output = stop(proc)
    assert proc.returncode == 0, output


@pytest.mark.skipif(sys.platform == "win32", reason=STAND_IN + CONTROL + CLEAN_STOP)
def test_a_launch_without_comms_start_text_starts_its_thread_and_takes_mail(
        rig, tmp_path, monkeypatch, spawn):
    """The launch leaves comms' start text out: turns' host starts the thread with no
    developer instructions, the thread's record holds no mark of them, and a message
    arrives as it does on any launch."""
    clock_reads_warm(monkeypatch, "codex")
    monkeypatch.setenv("MOXI_TURNS_START_TEXT_OFF", '["comms"]')
    records = tmp_path / "records"
    records.mkdir()
    proc = wrapper(spawn, records, tmp_path)
    try:
        assert wait_until(lambda: calls(records, "thread/start"), LIVE_S), \
            proc.stdout.read() if proc.poll() is not None else "thread/start did not arrive"
        assert not calls(records, "thread/start")[0]["params"].get("developerInstructions")
        assert wait_until(lambda: IDENTITY in rig.daemon.bindings
                          and rig.daemon.bindings[IDENTITY].session_id, LIVE_S)
        record = codex_threads.read_meta(IDENTITY)
        assert record["thread_id"] and "layer_one" not in record
        code, out = rig.cli(["send", "--posture", "none", IDENTITY, "still arrives"],
                            name="main", scope="proj-a")
        assert code == 0, out
        mid = out.split()[1]
        assert wait_until(lambda: digest_with(records, mid), LIVE_S), calls(records)
        control_call(records, {"op": "complete"})
        assert wait_until(lambda: cursor_of(IDENTITY) == mid, LIVE_S)
    finally:
        output = stop(proc)
    assert proc.returncode == 0, output


@pytest.mark.skipif(sys.platform == "win32", reason=STAND_IN + CLEAN_STOP)
def test_the_wrapper_runs_turns_real_host_and_passes_the_roster_options(
        rig, tmp_path, spawn):
    records = tmp_path / "records"
    records.mkdir()
    binary = install(tmp_path / "bin")
    work = tmp_path / "work"
    work.mkdir()
    writable = tmp_path / "writable"
    writable.mkdir()
    config = tmp_path / "candidate.toml"
    config.write_text(
        f'[codex.agents."{IDENTITY}"]\n'
        f'cwd = "{work}"\n'
        'sandbox = "workspace-write"\n'
        f'writable_roots = ["{writable}"]\n'
        'network_access = true\n'
        'model = "gpt-sample"\n'
    )
    env = dict(os.environ)
    env.update({
        "PATH": f"{binary.parent}{os.pathsep}{env.get('PATH', '')}",
        "FAKE_CODEX_DIR": str(records),
        "MOXI_TURNS_RUNTIME_DIR": env["MOXI_COMMS_RUNTIME_DIR"],
    })
    proc = spawn(
        [sys.executable, "-m", "moxi_comms.adapters.codex", IDENTITY,
         "--config", str(config)],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        assert wait_until(lambda: calls(records, "thread/start"), LIVE_S), \
            proc.stdout.read() if proc.poll() is not None else "thread/start did not arrive"
        assert wait_until(lambda: IDENTITY in rig.daemon.bindings, LIVE_S)
        params = calls(records, "thread/start")[0]["params"]
        assert params["cwd"] == str(work)
        assert params["approvalPolicy"] == "never"
        assert params["developerInstructions"]
        assert params["model"] == "gpt-sample"
        assert params["sandbox"] == "workspace-write"
        assert params["config"]["agents"] == {"enabled": False}
        settings = params["config"]["sandbox_workspace_write"]
        assert settings["network_access"] is True
        assert str(writable) in settings["writable_roots"]
        # A launch with no window gets the injected item too, with no mail sent, so its
        # thread has a rollout that a later `thread/resume` can load; and the daemon has
        # its id. No turn runs.
        assert wait_until(lambda: calls(records, "thread/inject_items"), LIVE_S)
        thread_id = calls(records, "thread/inject_items")[0]["params"]["threadId"]
        assert wait_until(
            lambda: rig.daemon.bindings[IDENTITY].session_id == thread_id, LIVE_S)
        assert proc.poll() is None
    finally:
        output = stop(proc)
    assert proc.returncode == 0, output
    assert wait_until(lambda: IDENTITY not in rig.daemon.bindings, LIVE_S)
    # The host stops its app-server and waits for it before it exits, so once the
    # wrapper has exited 0 the app-server's exit is written, or it never will be (the
    # host killed it). It is checked once.
    assert any(row["event"] == "app-server-exit" for row in events(records))


@pytest.mark.skipif(sys.platform == "win32", reason=STAND_IN + CLEAN_STOP)
def test_a_launch_told_to_resume_resumes_the_thread_under_the_same_name(
        rig, tmp_path, spawn):
    """A first launch starts a thread and injects its item; a second, `--name ...
    --resume T`, has turns' host resume T, and the name is bound to T as a resume."""
    records = tmp_path / "records"
    records.mkdir()
    first = wrapper(spawn, records, tmp_path)
    try:
        # Once the item is in, the thread has a rollout, which `thread/resume` needs.
        assert wait_until(lambda: calls(records, "thread/inject_items"), LIVE_S), \
            first.stdout.read() if first.poll() is not None else "no injected item"
        thread_id = calls(records, "thread/inject_items")[0]["params"]["threadId"]
        assert wait_until(
            lambda: rig.daemon.bindings[IDENTITY].session_id == thread_id, LIVE_S)
    finally:
        output = stop(first)
    assert first.returncode == 0, output
    assert wait_until(lambda: IDENTITY not in rig.daemon.bindings, LIVE_S)
    first_launch = codex_threads.read_meta(IDENTITY)["launch"]

    env = dict(os.environ)
    env.update({
        "PATH": f"{(tmp_path / 'bin')}{os.pathsep}{env.get('PATH', '')}",
        "FAKE_CODEX_DIR": str(records),
        "MOXI_TURNS_RUNTIME_DIR": env["MOXI_COMMS_RUNTIME_DIR"],
    })
    name, scope = IDENTITY.split("@")
    second = spawn(
        [sys.executable, "-m", "moxi_comms.adapters.codex", "--name", name, "--scope",
         scope, "--no-window", "--resume", thread_id],
        cwd=str(tmp_path / "work"), env=env, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)
    try:
        assert wait_until(lambda: calls(records, "thread/resume"), LIVE_S), \
            second.stdout.read() if second.poll() is not None else "no thread/resume"
        assert calls(records, "thread/resume")[0]["params"]["threadId"] == thread_id
        assert len(calls(records, "thread/start")) == 1, "no new thread"
        assert wait_until(lambda: IDENTITY in rig.daemon.bindings, LIVE_S)
        binding = rig.daemon.bindings[IDENTITY]
        assert (binding.session_id, binding.new_session) == (thread_id, False)
        record = wait_until(lambda: (lambda r: r if r.get("launch") != first_launch
                                     else None)(codex_threads.read_meta(IDENTITY) or {}),
                            LIVE_S)
        assert record["thread_id"] == thread_id and record["layer_one"], record
        # The first launch ran no turn: the resumed thread reads as one with none yet.
        assert rig.daemon.bindings[IDENTITY].turned is False, \
            "a resumed thread with no turn is not counted as turned"
        assert second.poll() is None
    finally:
        output = stop(second)
    assert second.returncode == 0, output
