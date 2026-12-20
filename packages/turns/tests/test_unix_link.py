"""The cross-platform client link to Codex's Unix socket."""

from __future__ import annotations

import os
import socket
import sys

import pytest

from moxi_turns import unix_link


class FakeApi:
    def __init__(self, *, error=10035, fail_at=None):
        self.error = error
        self.fail_at = fail_at
        self.closed = []

    def open(self):
        return 41

    def set_nonblocking(self, handle):
        if self.fail_at == "nonblocking":
            raise OSError("nonblocking failed")

    def set_blocking(self, handle):
        pass

    def connect(self, handle, path):
        if self.fail_at == "connect":
            return 10055
        return self.error

    def close(self, handle):
        self.closed.append(handle)


class FakeSocket:
    def __init__(self, *, error=0):
        self.error = error
        self.closed = False
        self.timeout = "unset"

    def getsockopt(self, level, option):
        return self.error

    def settimeout(self, timeout):
        self.timeout = timeout

    def close(self):
        self.closed = True


def windows_link(monkeypatch, api, sock, *, wait=None, wrap_error=None):
    monkeypatch.setattr(unix_link, "_WINDOWS", True)
    monkeypatch.setattr(unix_link, "_windows_api", lambda: api)

    def wrap(handle):
        if wrap_error is not None:
            raise wrap_error
        return sock

    monkeypatch.setattr(unix_link, "_wrap_windows_socket", wrap)
    if wait is not None:
        monkeypatch.setattr(unix_link, "_wait_for_windows_socket", wait)


def test_posix_connect_returns_a_blocking_socket(tmp_path):
    if sys.platform == "win32":
        pytest.skip("Python has no AF_UNIX on Windows")
    path = tmp_path / "app.sock"
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(path))
    listener.listen(1)
    link = unix_link.connect(path, timeout_s=1)
    try:
        assert link.gettimeout() is None
    finally:
        link.close()
        listener.close()


def test_windows_connect_is_bounded_and_closes_a_timed_out_socket(monkeypatch):
    api = FakeApi()
    sock = FakeSocket()
    seen = []

    def wait(link, timeout_s):
        seen.append(timeout_s)
        return [], [], []

    windows_link(monkeypatch, api, sock, wait=wait)
    with pytest.raises(TimeoutError, match="0.125 s"):
        unix_link.connect("app.sock", timeout_s=0.125)
    assert seen == [0.125]
    assert sock.closed
    assert api.closed == []


@pytest.mark.parametrize("failure", ["nonblocking", "connect", "wrap"])
def test_every_windows_failure_closes_its_handle(monkeypatch, failure):
    api = FakeApi(fail_at=failure if failure != "wrap" else None)
    sock = FakeSocket()
    windows_link(
        monkeypatch,
        api,
        sock,
        wrap_error=OSError("wrap failed") if failure == "wrap" else None,
    )
    with pytest.raises(OSError):
        unix_link.connect("app.sock", timeout_s=1)
    assert api.closed == [41]
    assert not sock.closed


def test_windows_socket_error_after_select_closes_the_wrapped_handle(monkeypatch):
    api = FakeApi()
    sock = FakeSocket(error=10055)
    windows_link(monkeypatch, api, sock, wait=lambda *args: ([], [sock], []))
    with pytest.raises(OSError) as caught:
        unix_link.connect("app.sock", timeout_s=1)
    assert caught.value.errno == 10055
    assert sock.closed
    assert not unix_link.no_server(caught.value)


def test_windows_path_limit_names_the_length_and_settings(monkeypatch):
    monkeypatch.setattr(unix_link, "_WINDOWS", True)
    path = "x" * 108
    reason = unix_link.refusal(path)
    assert reason is not None
    assert "108 UTF-8 bytes" in reason
    assert "MOXI_HOME or MOXI_TURNS_RUNTIME_DIR" in reason
    with pytest.raises(OSError) as caught:
        unix_link.connect(path, timeout_s=1)
    assert caught.value.errno != 10061


@pytest.mark.skipif(sys.platform != "win32", reason="Windows handle inheritance")
def test_winsock_opens_a_non_inheritable_handle():
    api = unix_link._Winsock()
    handle = api.open()
    try:
        assert not os.get_handle_inheritable(handle)
    finally:
        api.close(handle)
