"""App-server liveness and child ownership, with synthetic processes."""

import errno
import subprocess
import sys
from types import SimpleNamespace

import pytest

import unix_listener
from moxi_turns import codex_appserver, unix_link
from moxi_turns.codex_appserver import AppServer, AppServerBusy, socket_answers

def test_a_socket_file_is_not_liveness(turns_env):
    path = turns_env / "app.sock"
    path.touch()
    assert not socket_answers(path, timeout=0.01)

    path.unlink()
    server = unix_listener.listen(path)
    try:
        assert socket_answers(path)
    finally:
        server.close()


def test_a_live_socket_is_never_replaced(turns_env):
    path = turns_env / "app.sock"
    listener = unix_listener.listen(path)
    child = AppServer(
        path, argv=[sys.executable, "-c", "import time; time.sleep(30)"],
    )
    try:
        with pytest.raises(AppServerBusy):
            child.start()
        assert child.process is None
    finally:
        listener.close()


def test_stop_signals_only_the_child_the_server_spawned(tmp_path):
    path = tmp_path / "app.sock"
    child = AppServer(
        path, argv=[sys.executable, "-c", "import time; time.sleep(30)"],
    ).start()
    pid = child.process.pid
    child.stop(grace=0.2)
    assert child.process is None
    assert pid > 0


@pytest.mark.parametrize("code, answers", [(10061, False), (10055, None)])
def test_only_a_refused_windows_connect_means_no_server(monkeypatch, code, answers):
    def failed(path, timeout_s):
        raise OSError(code, "synthetic Winsock error")

    monkeypatch.setattr(unix_link, "connect", failed)
    monkeypatch.setattr(unix_link, "_WINDOWS", True)
    if answers is False:
        assert not socket_answers("app.sock")
    else:
        with pytest.raises(OSError) as caught:
            socket_answers("app.sock")
        assert caught.value.errno == 10055


@pytest.mark.parametrize("code", [errno.ENOTSOCK, errno.EAGAIN, errno.EACCES])
def test_off_windows_every_failed_connect_means_no_server(monkeypatch, code):
    def failed(path, timeout_s):
        raise OSError(code, "synthetic")

    monkeypatch.setattr(unix_link, "connect", failed)
    monkeypatch.setattr(unix_link, "_WINDOWS", False)
    assert not socket_answers("app.sock")


def waiting(monkeypatch, answers):
    """An AppServer with a live child whose socket gives `answers` in turn, the last again
    and again: an exception is raised."""
    left = list(answers)

    def answer(path, timeout=1.0):
        one = left.pop(0) if len(left) > 1 else left[0]
        if isinstance(one, Exception):
            raise one
        return one

    monkeypatch.setattr(codex_appserver, "socket_answers", answer)
    child = AppServer("app.sock", argv=["unused"])
    child.process = SimpleNamespace(poll=lambda: None)
    return child


def test_the_wait_goes_on_past_a_busy_moment(monkeypatch):
    busy = OSError(10055, "queue full")
    child = waiting(monkeypatch, [False, busy, TimeoutError("slow"), True])
    assert child.wait_for_socket(timeout=20, interval=0.001)


def test_the_wait_gives_the_last_error_when_its_time_runs_out(monkeypatch):
    child = waiting(monkeypatch, [OSError(10055, "queue full")])
    with pytest.raises(OSError, match="queue full"):
        child.wait_for_socket(timeout=0.05, interval=0.001)


def test_the_wait_ends_at_once_on_a_path_too_long(monkeypatch):
    child = waiting(monkeypatch, [OSError(errno.ENAMETOOLONG, "too long"), True])
    with pytest.raises(OSError, match="too long"):
        child.wait_for_socket(timeout=20, interval=0.001)


def test_a_full_windows_queue_is_never_unlinked(monkeypatch, tmp_path):
    path = tmp_path / "app.sock"
    path.touch()

    def full(path, timeout_s):
        raise OSError(10055, "queue full")

    monkeypatch.setattr(unix_link, "connect", full)
    monkeypatch.setattr(unix_link, "_WINDOWS", True)
    child = AppServer(path, argv=[sys.executable, "-c", "pass"])
    with pytest.raises(OSError) as caught:
        child.start()
    assert caught.value.errno == 10055
    assert path.exists()
    assert child.process is None


def test_a_windows_batch_app_server_gets_the_exact_command_line(monkeypatch, tmp_path):
    path = tmp_path / "app.sock"
    argv = ["cmd.exe", "/d", "/s", "/c", '"C:\\custom.cmd" "app-server"']
    seen = {}

    def tie(command, **options):
        seen["command"] = command
        seen["options"] = options
        return SimpleNamespace(pid=41, poll=lambda: None)

    monkeypatch.setattr(codex_appserver, "_WINDOWS", True)
    monkeypatch.setattr(codex_appserver.moxi_files, "private_dir", lambda path: path)
    monkeypatch.setattr(codex_appserver.moxi_proc, "tie", tie)
    AppServer(path, argv=argv).start()
    assert seen["command"] == " ".join(argv)
    assert seen["options"]["stdin"] is subprocess.DEVNULL
    assert seen["options"]["creationflags"] == codex_appserver._CREATE_NO_WINDOW
