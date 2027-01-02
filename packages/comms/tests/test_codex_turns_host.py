"""The real turns Codex host behind comms, with the fake app-server binary."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import LIVE_S, clock_reads_warm, cursor_of, wait_until

from fake_app_server import FakeAppServer
from fake_codex import calls, control_call, events, install
from moxi import proc as moxi_proc
from moxi_comms import codex_threads
from moxi_dev.testing import toml_string

IDENTITY = "hosted@proj-a"
#: How long a wrapper gets to stop before it is killed.
STOP_GRACE = 20
#: A wrapper starts in a process group of its own on Windows, so a Ctrl-Break stops it
#: and what it started, and nothing else (`stop`).
NEW_GROUP = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0


@pytest.fixture
def spawn():
    """The wrappers, started tied to this worker (`moxi.proc.tie`), which nothing else
    reaps. Each one, with what it started, dies with this worker (a worker killed past
    its timeout runs no teardown), and the teardown stops every one still running
    (`stop`), waits for it, and closes its lifeline, however the test
    ended."""
    procs = []

    def _spawn(argv, **kwargs):
        proc = moxi_proc.tie(argv, **kwargs)
        proc.own_group = bool(NEW_GROUP and kwargs.get("creationflags", 0) & NEW_GROUP)
        procs.append(proc)
        return proc

    yield _spawn
    for proc in procs:
        stop(proc)
        proc.lifeline.close()


def spawn_logged(spawn, path: Path, argv, **options):
    """Capture output to a file. These tests wait until shutdown to read it, and a
    wrapper can stall when its unread pipe fills (4096 bytes on Windows)."""
    with path.open("wb") as output_fh:
        proc = spawn(argv, stdout=output_fh, stderr=subprocess.STDOUT, **options)
    proc.output_path = path
    return proc


def said(proc) -> str:
    """Read the output captured so far by a process started with `spawn_logged`."""
    return proc.output_path.read_text(errors="replace")


def stop(proc) -> str:
    """Stop a wrapper as its platform stops a hosted terminal process: SIGTERM, or a
    Ctrl-Break to a process group of its own on Windows (`NEW_GROUP`; one started without
    one is terminated); then kill it after `STOP_GRACE`, and wait for it. Returns its
    output (a second call returns it again)."""
    if proc.poll() is None:
        proc.send_signal(signal.CTRL_BREAK_EVENT if getattr(proc, "own_group", False)
                         else signal.SIGTERM)
    try:
        output = proc.communicate(timeout=STOP_GRACE)[0]
    except subprocess.TimeoutExpired:
        proc.kill()
        output = proc.communicate()[0]
    return said(proc) if hasattr(proc, "output_path") else output or ""


def wrapper(spawn, records, tmp_path):
    """`moxi-comms-codex` for IDENTITY over turns' real host and the fake `codex`."""
    binary = install(tmp_path / "bin")
    work = tmp_path / "work"
    work.mkdir()
    config = tmp_path / "candidate.toml"
    config.write_text(f'[codex.agents."{IDENTITY}"]\ncwd = {toml_string(work)}\n')
    env = dict(os.environ)
    env.update({
        "PATH": f"{binary.parent}{os.pathsep}{env.get('PATH', '')}",
        "FAKE_CODEX_DIR": str(records),
        "MOXI_TURNS_RUNTIME_DIR": env["MOXI_COMMS_RUNTIME_DIR"],
    })
    return spawn_logged(
        spawn, tmp_path / "wrapper-output.txt",
        [sys.executable, "-m", "moxi_comms.adapters.codex", IDENTITY,
         "--config", str(config)],
        env=env, creationflags=NEW_GROUP)


def digest_with(records, message_id) -> list:
    """The `turn/start` and `turn/steer` calls whose input names the message."""
    return [c["method"] for c in calls(records)
            if c["method"] in ("turn/start", "turn/steer")
            and any(f"msg {message_id}" in (item.get("text") or "")
                    for item in c["params"].get("input") or [])]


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
            said(proc) if proc.poll() is not None else "no binding"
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
            said(proc) if proc.poll() is not None else "thread/start did not arrive"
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
        f'cwd = {toml_string(work)}\n'
        'sandbox = "workspace-write"\n'
        f'writable_roots = [{toml_string(writable)}]\n'
        'network_access = true\n'
        'model = "gpt-sample"\n'
    )
    env = dict(os.environ)
    env.update({
        "PATH": f"{binary.parent}{os.pathsep}{env.get('PATH', '')}",
        "FAKE_CODEX_DIR": str(records),
        "MOXI_TURNS_RUNTIME_DIR": env["MOXI_COMMS_RUNTIME_DIR"],
    })
    proc = spawn_logged(
        spawn, tmp_path / "wrapper-output.txt",
        [sys.executable, "-m", "moxi_comms.adapters.codex", IDENTITY,
         "--config", str(config)],
        env=env, creationflags=NEW_GROUP)
    try:
        assert wait_until(lambda: calls(records, "thread/start"), LIVE_S), \
            said(proc) if proc.poll() is not None else "thread/start did not arrive"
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
    # wrapper has exited 0 the app-server has ended. Off Windows its exit is written, or
    # it never will be (the host killed it), and it is checked once; on Windows it is
    # terminated and writes nothing as it goes.
    server = next(row for row in events(records) if row["event"] == "app-server")
    found = moxi_proc.identity(server["pid"])
    assert found is None or not moxi_proc.alive(found)
    if sys.platform != "win32":
        assert any(row["event"] == "app-server-exit" for row in events(records))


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
            said(first) if first.poll() is not None else "no injected item"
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
    second = spawn_logged(
        spawn, tmp_path / "resumed-wrapper-output.txt",
        [sys.executable, "-m", "moxi_comms.adapters.codex", "--name", name, "--scope",
         scope, "--no-window", "--resume", thread_id],
        cwd=str(tmp_path / "work"), env=env, creationflags=NEW_GROUP)
    try:
        assert wait_until(lambda: calls(records, "thread/resume"), LIVE_S), \
            said(second) if second.poll() is not None else "no thread/resume"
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


#: A session-flag hook's command, as an app-server `-c` value the stand-in parses.
_SESSION_HOOK = (
    '[{hooks = [{type = "command", command = "ping", timeout = 600, async = false}]}]'
)
_WINDOWS_FLAG = "C:\\<session-flags>\\config.toml"
_POSIX_FLAG = "/<session-flags>/config.toml"


def _hook_argv(state: str | None = None) -> list[str]:
    argv = ["codex", "app-server", "-c", f"hooks.SessionStart={_SESSION_HOOK}"]
    if state is not None:
        argv += ["-c", f"hooks.state={state}"]
    return argv


def _state_toml(key: str, trusted_hash: str) -> str:
    return "{'" + key + "' = {trusted_hash = '" + trusted_hash + "'}}"


def test_session_flag_hooks_are_listed_under_the_name_of_the_system_asked():
    """The stand-in names a session-flag hook as Codex does on the system it is
    asked for, and reads `hooks.state` at that same key.

    Windows is `C:\\<session-flags>\\config.toml`. Linux and macOS are
    `/<session-flags>/config.toml`. Left unnamed, the system is this one.
    """
    windows_key = f"{_WINDOWS_FLAG}:session_start:0:0"
    posix_key = f"{_POSIX_FLAG}:session_start:0:0"
    listed = FakeAppServer.hook_states_from_argv(_hook_argv(), windows=True)
    assert list(listed) == [windows_key]
    trust, current = listed[windows_key]
    assert trust == "untrusted"
    trusted = FakeAppServer.hook_states_from_argv(
        _hook_argv(_state_toml(windows_key, current)), windows=True)
    assert trusted[windows_key] == ("trusted", current)
    other = FakeAppServer.hook_states_from_argv(
        _hook_argv(_state_toml(windows_key, current)), windows=False)
    assert list(other) == [posix_key]
    assert other[posix_key][0] == "untrusted"
    home = FakeAppServer.hook_states_from_argv(
        _hook_argv(_state_toml(posix_key, current)))
    if os.name == "nt":
        assert list(home) == [windows_key]
        assert home[windows_key][0] == "untrusted"
    else:
        assert list(home) == [posix_key]
        assert home[posix_key] == ("trusted", current)


def _windows_codex_socket(runtime: Path, short: Path, username: str) -> str:
    """The app-server socket the host checks for a Windows account `username`.

    The test's short directory there is
    ``C:\\Users\\<name>\\AppData\\Local\\Temp\\mx-<6>\\<run>\\<test>``. The
    socket is the runtime directory under it, then
    ``turns\\v2\\codex-<12>\\codex-app.sock``.
    """
    relative = runtime.resolve().relative_to(Path(short).resolve())
    head = ("C:\\Users\\" + username + "\\AppData\\Local\\Temp\\mx-" + ("x" * 6)
            + "\\r\\" + Path(short).name)
    parts = [head, *relative.parts, "turns", "v2", "codex-" + ("x" * 12),
             "codex-app.sock"]
    return "\\".join(parts)


def test_the_host_socket_stays_under_108_bytes_for_a_windows_user_name_of_20_letters(
        fence):
    """The host's socket has to stay under 108 bytes when the Windows account
    name is 20 letters, the longest a local account gets. The launches point it
    at this suite's runtime directory."""
    runtime = Path(os.environ["MOXI_COMMS_RUNTIME_DIR"])
    assert os.environ["MOXI_TURNS_RUNTIME_DIR"] == str(runtime)
    path = _windows_codex_socket(runtime, fence.short, "u" * 20)
    # 62 bytes through the short directory, 2 for \r, 43 for the socket tail.
    assert len(path.encode()) == 107, (len(path.encode()), path)
