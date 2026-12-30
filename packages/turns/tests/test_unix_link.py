"""The cross-platform Unix socket link: the client to Codex's socket, and the listener
turns serves a Claude session's `mod.sock` on."""

from __future__ import annotations

import os
import sys
import threading
import time

import pytest

import unix_listener
from moxi_turns import unix_link
from moxi_turns.codex_appserver import AppServer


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


def test_connect_returns_a_blocking_socket_of_this_process_alone(turns_env):
    path = turns_env / "app.sock"
    listener = unix_listener.listen(path)
    link = unix_link.connect(path, timeout_s=5)
    try:
        assert link.gettimeout() is None
        inheritable = os.get_handle_inheritable if os.name == "nt" else os.get_inheritable
        assert not inheritable(link.fileno())
    finally:
        link.close()
        listener.close()


def test_a_listener_accepts_a_socket_no_child_inherits(turns_env):
    path = turns_env / "mod.sock"
    listener = unix_link.listen(path)
    link = unix_link.connect(path, timeout_s=5)
    far, _ = listener.accept()
    try:
        inheritable = os.get_handle_inheritable if os.name == "nt" else os.get_inheritable
        assert not inheritable(listener.fileno())
        assert not inheritable(far.fileno())
        assert far.gettimeout() is None
        link.sendall(b"ping")
        assert far.recv(16) == b"ping"
        far.sendall(b"pong")
        assert link.recv(16) == b"pong"
    finally:
        link.close()
        far.close()
        listener.close()


@pytest.mark.parametrize("left", ["a file", "a dead server's socket"])
def test_a_listen_on_a_file_in_the_way_fails_and_leaves_it(turns_env, left):
    path = turns_env / "mod.sock"
    if left == "a file":
        path.write_text("kept")
    else:
        unix_link.listen(path).close()
    with pytest.raises(OSError):
        unix_link.listen(path)
    assert path.exists()
    if left == "a file":
        assert path.read_text() == "kept"


def test_a_send_goes_out_while_another_thread_waits_in_recv(turns_env):
    path = turns_env / "app.sock"
    listener = unix_listener.listen(path)
    link = unix_link.connect(path, timeout_s=5)
    far, _ = listener.accept()
    far.settimeout(10)
    got = []
    reader = threading.Thread(target=lambda: got.append(link.recv(16)), daemon=True)
    sender = threading.Thread(target=lambda: link.sendall(b"question"), daemon=True)
    try:
        reader.start()
        # Nothing shows that a thread is inside `recv`; give it the time to get there.
        time.sleep(0.2)
        sender.start()
        # The far side answers only what it has received, so a send held up by the
        # waiting `recv` ends in `far`'s timeout here.
        assert far.recv(16) == b"question"
        far.sendall(b"answer")
        reader.join(10)
        assert got == [b"answer"]
    finally:
        link.close()
        far.close()
        listener.close()


@pytest.mark.parametrize("left", ["no file", "a dead server's file"])
def test_nobody_at_the_path_reads_as_no_server(turns_env, left):
    path = turns_env / "app.sock"
    if left != "no file":
        unix_listener.listen(path).close()
        assert path.exists()
    with pytest.raises(OSError) as caught:
        unix_link.connect(path, timeout_s=5)
    assert unix_link.no_server(caught.value)


@pytest.mark.skipif(os.name != "nt", reason="off Windows a full queue reads as no server")
def test_a_full_queue_is_a_server_and_keeps_its_file(turns_env):
    path = turns_env / "app.sock"
    listener = unix_listener.listen(path, backlog=1)
    links = []
    try:
        with pytest.raises(OSError) as caught:
            for _ in range(64):
                links.append(unix_link.connect(path, timeout_s=1))
        assert not unix_link.no_server(caught.value)
        child = AppServer(path, argv=[sys.executable, "-c", "pass"])
        with pytest.raises(OSError):
            child.start()
        assert child.process is None and path.exists()
    finally:
        for link in links:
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


class NoFamilyApi:
    def __init__(self, error):
        self.error = error
        self.shut = []

    def open(self):
        if self.error is None:
            return 41
        raise unix_link._windows_error(self.error)

    def close(self, handle):
        self.shut.append(handle)


@pytest.mark.parametrize(("error", "has"), [(None, True), (10047, False), (10055, True)])
def test_only_an_unsupported_family_reads_as_no_unix_sockets(monkeypatch, error, has):
    api = NoFamilyApi(error)
    monkeypatch.setattr(unix_link, "_windows_api", lambda: api)
    assert unix_link.has_unix_sockets() is has
    assert api.shut == ([41] if error is None else [])


@pytest.mark.skipif(os.name != "nt", reason="Windows: Winsock is asked there alone")
def test_this_windows_has_unix_sockets():
    assert unix_link.has_unix_sockets()


def test_a_refusal_names_the_socket_its_caller_names(monkeypatch):
    monkeypatch.setattr(unix_link, "_WINDOWS", True)
    path = "x" * 108
    assert unix_link.refusal(path).startswith(f"the Codex app-server socket path '{path}' ")
    assert unix_link.refusal(path, "the Claude session socket").startswith(
        f"the Claude session socket path '{path}' is 108 UTF-8 bytes")
    assert unix_link.refusal("x" * 107, "the Claude session socket") is None
    with pytest.raises(OSError, match="the Unix socket path"):
        unix_link.listen(path)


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
