"""App-server liveness and child ownership, with synthetic processes."""

import socket
import subprocess
import sys
from types import SimpleNamespace

import pytest

from moxi_turns import codex_appserver, unix_link
from moxi_turns.codex_appserver import AppServer, AppServerBusy, socket_answers

needs_python_unix = pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows: this synthetic listener needs Python's AF_UNIX",
)


@needs_python_unix
def test_a_socket_file_is_not_liveness(tmp_path):
    path = tmp_path / "app.sock"
    path.touch()
    assert not socket_answers(path, timeout=0.01)

    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    path.unlink()
    server.bind(str(path))
    server.listen(1)
    try:
        assert socket_answers(path)
    finally:
        server.close()


@needs_python_unix
def test_a_live_socket_is_never_replaced(tmp_path):
    path = tmp_path / "app.sock"
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(path))
    listener.listen(1)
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
