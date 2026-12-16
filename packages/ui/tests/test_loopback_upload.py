"""Upload routes: a page act whose body is a file, streamed to a new owner-only file in a
folder under the module's state directory and handed to its handler.

One test per rule of the route: the cap is required, the folder is one segment under the
module's state directory, the folder and each file are owner-only, nothing is left behind
(on a real socket too), the shell's proxy streams the body with flat memory, and the
gateway never reaches an upload route.
"""

from __future__ import annotations

import asyncio
import os
import secrets
import socket
import stat
import sys
import threading
import tracemalloc
from pathlib import Path

import pytest
from moxi.paths import Layout
from moxi_dev.testing import wait_for

from asgi_kit import PORT, TOKEN, drive, scope
from moxi_ui.gateway import shapes
from moxi_ui.loopback import api
from moxi_ui.loopback.check import RequestView, upstream
from moxi_ui.loopback.routes import (
    BODY_CAP_MAX,
    Out,
    Page,
    PageError,
    Route,
    Table,
    export,
)
from moxi_ui.loopback.runtime import RuntimeInfo
from moxi_ui.loopback.serve import serve
from moxi_ui.loopback.server import Refused, Upload, app, guard, prove
from moxi_ui.loopback.transport import bind_tcp
from moxi_ui.proxy import Proxy
from moxi_ui.starter import Server

MODULE = "lbup"
SERVER_ID = "0123456789abcdef0123456789abcdef"
MiB = 1024 * 1024
OCTET = [(b"content-type", b"application/octet-stream")]

#: What the handler does with each call (`keep`, `raise`, `refuse`), and what it saw.
DO = {"with": "keep"}
SEEN: list[dict] = []


def taken(call):
    """The test page's upload handler."""
    upload = call.upload
    st = os.stat(upload.path)
    SEEN.append({"upload": upload, "query": dict(call.query), "mode": stat.S_IMODE(st.st_mode),
                 "size": st.st_size})
    if DO["with"] == "raise":
        raise RuntimeError("the handler failed")
    if DO["with"] == "refuse":
        raise Refused("not this file")
    return {"size_bytes": upload.size_bytes}


@pytest.fixture(autouse=True)
def _fresh():
    DO["with"] = "keep"
    SEEN.clear()
    yield
    SEEN.clear()


def upload_route(**kwargs):
    kwargs.setdefault("upload_cap_bytes", 1024)
    kwargs.setdefault("upload_dir", "incoming")
    kwargs.setdefault("returns", {"size_bytes": Out("int")})
    return Route("/api/upload", "upload", f"{__name__}:taken", **kwargs)


def make_page(**kwargs):
    return Page(routes=(upload_route(**kwargs),))


def incoming_dir():
    return Layout(MODULE).state_dir() / "incoming"


def files_in(path: Path) -> list[str]:
    return sorted(os.listdir(path)) if path.is_dir() else []


def served_app(page=None):
    inner = app(page or make_page(), module=MODULE, server_id=SERVER_ID, strict=True)
    profile = upstream(inner.table, token=TOKEN, port=PORT)
    return guard(inner, lambda: profile)


def send(body, *, query=b"", headers=OCTET, chunks=None, length=True, page=None):
    pairs = list(headers)
    if length:
        size = len(body) if chunks is None else sum(len(c) for c in chunks)
        pairs.append((b"content-length", str(size).encode()))
    sc = scope("POST", "/api/upload", query=query, headers=pairs)
    return asyncio.run(drive(served_app(page), sc, body, chunks=chunks))


# --- rule 1: the cap is required per route ----------------------------------------------


@pytest.mark.parametrize("cap", [None, 0, -1, True, 1.5, "1024"])
def test_an_upload_route_without_a_whole_cap_of_at_least_1_is_refused(cap):
    with pytest.raises(PageError, match="upload_cap_bytes"):
        upload_route(upload_cap_bytes=cap)


def test_the_cap_has_no_1_mib_ceiling():
    route = upload_route(upload_cap_bytes=4 * 1024 * MiB)
    assert route.upload_cap_bytes > BODY_CAP_MAX
    assert route.method == "POST"


@pytest.mark.parametrize("kind", ["read", "act"])
def test_no_other_kind_declares_an_upload_field(kind):
    for field in ({"upload_cap_bytes": 10}, {"upload_dir": "incoming"}):
        with pytest.raises(PageError, match="only an upload route"):
            Route("/api/x", kind, f"{__name__}:taken", returns={}, **field)


@pytest.mark.parametrize("extra", [
    {"body_cap": 2048}, {"confirmed": True, "status": "/api/s"}, {"stream": True},
])
def test_an_upload_route_is_not_confirmed_or_a_stream_and_takes_no_body_cap(extra):
    with pytest.raises(PageError):
        upload_route(**extra)


def test_a_content_length_past_the_cap_is_a_413_before_anything_is_made():
    answer = send(b"x" * 1025)
    assert answer.status == 413
    assert not incoming_dir().exists()
    assert SEEN == []


def test_a_body_that_passes_the_cap_as_it_streams_is_a_413_and_leaves_no_file():
    answer = send(b"", chunks=[b"x" * 600, b"x" * 600], length=False)
    assert answer.status == 413
    assert files_in(incoming_dir()) == []
    assert SEEN == []


def test_a_body_of_exactly_the_cap_is_taken():
    answer = send(b"y" * 1024)
    assert answer.status == 200
    assert answer.json() == {"size_bytes": 1024}


# --- rule 2: ui gives the folder, under the module's own state dir -----------------------


@pytest.mark.parametrize("name", [None, "", "a/b", "..", ".", "Incoming", "-x", "x-", "a_b",
                                  "a\\b", "con", "nul", "com1", "/abs", "a b"])
def test_the_upload_dir_is_named_by_one_lower_case_segment(name):
    with pytest.raises(PageError, match="upload_dir"):
        upload_route(upload_dir=name)


def test_the_handler_gets_a_new_file_in_the_upload_dir_under_the_modules_state_dir():
    answer = send(b"hello upload", query=b"n=3", page=Page(routes=(upload_route(
        query={"n": api.Field("int")}),)))
    assert answer.status == 200, answer.body
    (seen,) = SEEN
    upload = seen["upload"]
    assert isinstance(upload, Upload)
    assert upload.path.parent == incoming_dir()
    assert incoming_dir().parent == Layout(MODULE).state_dir()
    assert upload.size_bytes == 12 == seen["size"]
    assert seen["query"] == {"n": 3}
    # The file is the handler's from the call on: the base leaves it.
    assert upload.path.read_bytes() == b"hello upload"


def test_two_uploads_get_two_files():
    send(b"one")
    send(b"two")
    first, second = (seen["upload"].path for seen in SEEN)
    assert first != second
    assert files_in(incoming_dir()) == sorted([first.name, second.name])


# --- rule 3: owner-only on every system -------------------------------------------------


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX modes")
def test_the_upload_dir_is_0700_and_each_file_0600():
    send(b"private")
    assert stat.S_IMODE(incoming_dir().stat().st_mode) == 0o700
    assert SEEN[0]["mode"] == 0o600


_SE_FILE_OBJECT = 1
_DACL_SECURITY_INFORMATION = 0x4
_SE_DACL_PROTECTED = 0x1000
_ACL_SIZE_INFORMATION = 2
_TOKEN_QUERY = 0x8
_TOKEN_USER = 1
_ERROR_INSUFFICIENT_BUFFER = 122
#: The kinds of access-list entry this read knows: an allowed and a denied one. Both carry
#: their SID 8 bytes in (a 4-byte header, then a 4-byte mask).
_ACE_KINDS = {0: "allowed", 1: "denied"}


def access_list(path: Path) -> dict:
    """Who `path`'s access list names (allowed and denied entries alike), whether it is
    protected from its parent's, and who this user is (the user of this process's token),
    each named by its SID as text.

    Read in this process by the system's own calls, so no shell's start counts against the
    row, and apart from the product's own reader, so the row stays an outside check. A
    call that fails raises; a path with no list at all (which lets everyone in) or an entry
    of a kind this read doesn't know fails the row.
    """
    import ctypes
    from ctypes import wintypes as w

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    pointer = ctypes.c_void_p
    out = ctypes.POINTER(ctypes.c_void_p)

    def bind(dll, name, restype, *argtypes):
        call = getattr(dll, name)
        call.restype, call.argtypes = restype, argtypes
        return call

    def failed(name):
        return ctypes.WinError(ctypes.get_last_error(), f"{name} failed")

    class AclSize(ctypes.Structure):
        _fields_ = [("ace_count", w.DWORD), ("bytes_in_use", w.DWORD), ("bytes_free", w.DWORD)]

    get_named = bind(advapi32, "GetNamedSecurityInfoW", w.DWORD, w.LPCWSTR, ctypes.c_int,
                     w.DWORD, out, out, out, out, out)
    get_control = bind(advapi32, "GetSecurityDescriptorControl", w.BOOL, pointer,
                       ctypes.POINTER(w.WORD), ctypes.POINTER(w.DWORD))
    get_acl_size = bind(advapi32, "GetAclInformation", w.BOOL, pointer, pointer, w.DWORD,
                        ctypes.c_int)
    get_ace = bind(advapi32, "GetAce", w.BOOL, pointer, w.DWORD, out)
    is_valid_sid = bind(advapi32, "IsValidSid", w.BOOL, pointer)
    sid_to_text = bind(advapi32, "ConvertSidToStringSidW", w.BOOL, pointer, out)
    open_token = bind(advapi32, "OpenProcessToken", w.BOOL, w.HANDLE, w.DWORD,
                      ctypes.POINTER(w.HANDLE))
    token_info = bind(advapi32, "GetTokenInformation", w.BOOL, w.HANDLE, ctypes.c_int,
                      pointer, w.DWORD, ctypes.POINTER(w.DWORD))
    this_process = bind(kernel32, "GetCurrentProcess", w.HANDLE)
    close_handle = bind(kernel32, "CloseHandle", w.BOOL, w.HANDLE)
    local_free = bind(kernel32, "LocalFree", pointer, pointer)

    def sid_text(sid) -> str:
        if not is_valid_sid(sid):
            pytest.fail(f"{path}: an entry of its access list holds no valid SID")
        text = ctypes.c_void_p()
        if not sid_to_text(sid, ctypes.byref(text)):
            raise failed("ConvertSidToStringSidW")
        try:
            return ctypes.wstring_at(text.value)
        finally:
            local_free(text)

    def my_sid() -> str:
        token = w.HANDLE()
        if not open_token(this_process(), _TOKEN_QUERY, ctypes.byref(token)):
            raise failed("OpenProcessToken")
        try:
            size = w.DWORD()
            if (not token_info(token, _TOKEN_USER, None, 0, ctypes.byref(size))
                    and ctypes.get_last_error() != _ERROR_INSUFFICIENT_BUFFER):
                raise failed("GetTokenInformation")
            buffer = ctypes.create_string_buffer(size.value)
            if not token_info(token, _TOKEN_USER, buffer, size, ctypes.byref(size)):
                raise failed("GetTokenInformation")
            # The token's user: a pointer to its SID, then the SID's attributes.
            return sid_text(ctypes.c_void_p.from_buffer(buffer).value)
        finally:
            close_handle(token)

    dacl, descriptor = ctypes.c_void_p(), ctypes.c_void_p()
    code = get_named(str(path), _SE_FILE_OBJECT, _DACL_SECURITY_INFORMATION, None, None,
                     ctypes.byref(dacl), None, ctypes.byref(descriptor))
    if code:
        raise ctypes.WinError(code, f"reading the access list of {path} failed")
    try:
        if not dacl.value:
            pytest.fail(f"{path} has no access list at all, which lets everyone in")
        control, revision = w.WORD(), w.DWORD()
        if not get_control(descriptor, ctypes.byref(control), ctypes.byref(revision)):
            raise failed("GetSecurityDescriptorControl")
        size = AclSize()
        if not get_acl_size(dacl, ctypes.byref(size), ctypes.sizeof(size),
                            _ACL_SIZE_INFORMATION):
            raise failed("GetAclInformation")
        ids = []
        for index in range(size.ace_count):
            ace = ctypes.c_void_p()
            if not get_ace(dacl, index, ctypes.byref(ace)):
                raise failed("GetAce")
            kind = ctypes.c_uint8.from_address(ace.value).value
            if kind not in _ACE_KINDS:
                pytest.fail(f"{path}: its access list holds an entry of kind {kind}, "
                            f"which this read doesn't know")
            ids.append(sid_text(ace.value + 8))
        return {"protected": bool(control.value & _SE_DACL_PROTECTED), "ids": ids,
                "me": my_sid()}
    finally:
        local_free(descriptor)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows access lists")
def test_the_upload_dir_and_each_file_grant_only_this_user_on_windows():
    send(b"private")
    dir_acl = access_list(incoming_dir())
    assert dir_acl["protected"] is True
    assert set(dir_acl["ids"]) == {dir_acl["me"]}
    # The file takes the folder's list, passed on to everything made inside it.
    file_acl = access_list(SEEN[0]["upload"].path)
    assert set(file_acl["ids"]) == {file_acl["me"]}


@pytest.mark.skipif(sys.platform == "win32", reason="a symbolic link to a folder")
def test_an_upload_dir_that_cant_be_made_private_refuses_the_upload_and_writes_nothing(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    incoming_dir().parent.mkdir(parents=True, exist_ok=True)
    incoming_dir().symlink_to(elsewhere)
    answer = send(b"nowhere")
    assert answer.status == 500
    assert answer.json() == {"error": "the upload folder can't be made private"}
    assert files_in(elsewhere) == []
    assert SEEN == []


# --- rule 4: nothing is left behind -----------------------------------------------------


def test_a_body_short_of_its_content_length_leaves_no_file():
    sc = scope("POST", "/api/upload", headers=[*OCTET, (b"content-length", b"100")])
    answer = asyncio.run(drive(served_app(), sc, b"only ten b"))
    assert answer.status == 400
    assert answer.json() == {"error": "the body ended short of its Content-Length"}
    assert files_in(incoming_dir()) == []
    assert SEEN == []


def test_a_client_gone_mid_body_leaves_no_file():
    async def go():
        sc = scope("POST", "/api/upload", headers=[*OCTET, (b"content-length", b"1000")])
        messages = [{"type": "http.request", "body": b"x" * 300, "more_body": True},
                    {"type": "http.disconnect"}]
        sent = []

        async def receive():
            return messages.pop(0) if messages else {"type": "http.disconnect"}

        async def send_(message):
            sent.append(message)

        await served_app()(sc, receive, send_)
        return sent

    assert asyncio.run(go()) == []
    assert files_in(incoming_dir()) == []
    assert SEEN == []


@pytest.mark.parametrize("how, status", [("raise", 500), ("refuse", 422)])
def test_a_handler_that_raises_has_its_file_removed(how, status):
    DO["with"] = how
    answer = send(b"doomed")
    assert answer.status == status
    assert len(SEEN) == 1
    assert not SEEN[0]["upload"].path.exists()
    assert files_in(incoming_dir()) == []


async def held(call):
    """An async upload handler that waits until it is cancelled."""
    SEEN.append({"upload": call.upload})
    await asyncio.Event().wait()


def test_an_async_handler_cancelled_mid_call_has_its_file_removed():
    page = Page(routes=(Route("/api/upload", "upload", f"{__name__}:held",
                              upload_cap_bytes=1024, upload_dir="incoming",
                              returns={"size_bytes": Out("int")}),))

    async def go():
        sc = scope("POST", "/api/upload", headers=[*OCTET, (b"content-length", b"6")])
        task = asyncio.create_task(drive(served_app(page), sc, b"doomed"))
        while not SEEN:
            await asyncio.sleep(0.01)
        assert SEEN[0]["upload"].path.exists()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(asyncio.wait_for(go(), 10))
    assert not SEEN[0]["upload"].path.exists()
    assert files_in(incoming_dir()) == []


def test_an_upload_of_the_wrong_content_type_never_reaches_the_upload_dir():
    answer = send(b"x", headers=[(b"content-type", b"application/json")])
    assert answer.status == 403
    answer = send(b"x", headers=[(b"content-type", b"text/plain")])
    assert answer.status == 403
    assert not incoming_dir().exists()


def test_gate_matrix_sends_an_upload_route_its_refusals_and_makes_no_upload_dir():
    rows = api.gate_matrix(make_page())
    cases = {name for _, name, _, _ in rows}
    assert "upload without application/octet-stream" in cases
    assert "unknown key" in cases
    assert not Layout("matrix").state_dir().exists()


# --- rule 4 on a real socket ------------------------------------------------------------


class Running:
    """The runner's chain (guard, prove, app) served on 127.0.0.1 by `serve`, on a loop
    in a thread of its own."""

    def __init__(self, page=None):
        self.sock = bind_tcp(0)
        self.port = self.sock.getsockname()[1]
        inner = app(page or make_page(), module=MODULE, server_id=SERVER_ID, version="9.9")
        profile = upstream(inner.table, token=TOKEN, port=self.port)
        self.asgi = guard(prove(inner, token=TOKEN, server_id=SERVER_ID), lambda: profile)
        self.ready = threading.Event()
        self.error = None

        async def main():
            self.loop = asyncio.get_running_loop()
            self.should_exit = asyncio.Event()
            self.ready.set()
            await serve(self.asgi, [self.sock], should_exit=self.should_exit)

        def thread():
            try:
                asyncio.run(main())
            except BaseException as exc:  # noqa: BLE001 -- reported by the test
                self.error = exc
                self.ready.set()

        self.thread = threading.Thread(target=thread, daemon=True)
        self.thread.start()
        assert self.ready.wait(5)

    def info(self):
        return RuntimeInfo(module=MODULE, server_id=SERVER_ID, pid=os.getpid(),
                           transport="tcp", address="127.0.0.1", port=self.port,
                           token=TOKEN, version="9.9", started_at="2026-10-30T12:00:00Z")

    def head(self, length=None, *, chunked=False):
        lines = [b"POST /api/upload HTTP/1.1", b"host: 127.0.0.1:%d" % self.port,
                 b"x-moxi-token: " + TOKEN.encode(), b"content-type: application/octet-stream"]
        if chunked:
            lines.append(b"transfer-encoding: chunked")
        else:
            lines.append(b"content-length: %d" % length)
        return b"\r\n".join(lines) + b"\r\n\r\n"

    def stop(self):
        self.loop.call_soon_threadsafe(self.should_exit.set)
        self.thread.join(10)
        assert not self.thread.is_alive()
        if self.error is not None:
            raise self.error


@pytest.fixture
def running():
    server = Running()
    yield server
    server.stop()


def status_of(sock) -> int | None:
    data = b""
    sock.settimeout(10)
    while b"\r\n" not in data:
        try:
            chunk = sock.recv(4096)
        except (ConnectionResetError, TimeoutError):
            break
        if not chunk:
            break
        data += chunk
    return int(data.split()[1]) if data else None


def test_a_body_past_the_cap_on_a_real_socket_is_a_413_and_leaves_the_upload_dir_as_it_was(
        running):
    send(b"kept")  # One file the handler kept: the folder as it was.
    before = files_in(incoming_dir())
    with socket.create_connection(("127.0.0.1", running.port)) as sock:
        sock.sendall(running.head(chunked=True))
        sent = 0
        try:
            while sent <= 4096:
                sock.sendall(b"200\r\n" + b"z" * 512 + b"\r\n")
                sent += 512
        except (BrokenPipeError, ConnectionResetError):
            pass
        assert status_of(sock) == 413
    assert files_in(incoming_dir()) == before
    assert len(SEEN) == 1


def test_a_client_that_closes_mid_body_on_a_real_socket_leaves_no_file(running):
    with socket.create_connection(("127.0.0.1", running.port)) as sock:
        sock.sendall(running.head(1000))
        sock.sendall(b"q" * 400)
        # The base has its file open once part of the body is in.
        wait_for(lambda: files_in(incoming_dir()), what="the upload's file")
    wait_for(lambda: files_in(incoming_dir()) == [], what="the partial file removed")
    assert SEEN == []


def test_a_whole_body_on_a_real_socket_reaches_the_handler(running):
    with socket.create_connection(("127.0.0.1", running.port)) as sock:
        sock.sendall(running.head(1000) + b"w" * 1000)
        assert status_of(sock) == 200
    assert SEEN[0]["size"] == 1000


# --- rule 5: the shell's proxy streams the body -----------------------------------------


class OneServer:
    """The starter's surface the proxy uses, over one running page server."""

    log = "the test's log"

    def __init__(self, info):
        self.server = None if info is None else Server(MODULE, info, None, started=0.0)

    async def ensure(self, module):
        return self.server

    def lost(self, server):
        raise AssertionError("the proxy lost a server that answers")


@pytest.mark.parametrize("size", [
    32 * MiB,
    pytest.param(1024 * MiB, marks=[
        pytest.mark.slow,
        pytest.mark.touches("packages/ui/src/moxi_ui/proxy.py",
                            "packages/ui/src/moxi_ui/loopback/server.py")]),
])
def test_the_proxy_streams_an_upload_with_flat_memory(size):
    chunk = secrets.token_bytes(64 * 1024)
    cap = size + 1
    server = Running(Page(routes=(upload_route(upload_cap_bytes=cap),)))
    try:
        table = Table()
        table.mount(f"/m/{MODULE}", export(Page(routes=(upload_route(upload_cap_bytes=cap),))))
        table.freeze()
        proxy = Proxy(OneServer(server.info()), table=lambda: table)

        async def go():
            left = size
            answered = asyncio.Event()

            async def receive():
                nonlocal left
                if left == 0:
                    # A browser that sent its whole body waits for the answer.
                    await answered.wait()
                    return {"type": "http.disconnect"}
                take = min(left, len(chunk))
                left -= take
                return {"type": "http.request", "body": chunk[:take], "more_body": left > 0}

            answer = {}

            async def send_(message):
                if message["type"] == "http.response.start":
                    answer["status"] = message["status"]
                elif not message.get("more_body"):
                    answered.set()

            sc = scope("POST", f"/m/{MODULE}/api/upload",
                       headers=[*OCTET, (b"content-length", str(size).encode())])
            await proxy(sc, receive, send_)
            return answer

        tracemalloc.start()
        try:
            answer = asyncio.run(asyncio.wait_for(go(), 600))
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
    finally:
        server.stop()
    assert answer == {"status": 200}
    assert SEEN[0]["size"] == size
    # The proxy, uvicorn and the base hold a few chunks at a time, whatever the size.
    assert peak < 16 * MiB, f"{peak / MiB:.1f} MiB traced at the peak"
    SEEN[0]["upload"].path.unlink()


def test_an_upload_is_sent_upstream_as_an_act_with_its_body_streamed():
    table = Table()
    table.mount(f"/m/{MODULE}", export(make_page()))
    table.freeze()
    proxy = Proxy(OneServer(None), table=lambda: table)
    asked = {}

    async def request(module, method, target, **kwargs):
        asked.update(kwargs, module=module, method=method, target=target)
        raise asyncio.CancelledError

    proxy.client.request = request
    sc = scope("POST", f"/m/{MODULE}/api/upload", query=b"n=1", headers=OCTET)

    async def go():
        with pytest.raises(asyncio.CancelledError):
            await proxy(sc, None, None)

    asyncio.run(go())
    assert asked["act"] is True and asked["streaming"] is False
    assert asked["target"] == "/api/upload?n=1"
    # A POST's body goes as a stream, never read whole first.
    assert not isinstance(asked["body"], bytes)


# --- rule 6: desk only, with no override --------------------------------------------------


def test_an_upload_route_that_sets_gateway_true_is_refused():
    with pytest.raises(PageError, match="gateway"):
        upload_route(gateway=True)


def test_the_export_carries_the_cap_and_the_gateway_mounts_no_upload_route():
    data = export(make_page())
    (route,) = data["routes"]
    assert route["kind"] == "upload" and route["gateway"] is False
    assert route["upload_cap_bytes"] == 1024
    assert shapes.gateway_problem(data) is None
    built = shapes.table({MODULE: data})
    assert built.find("POST", f"/m/{MODULE}/api/upload") is None


def test_the_gateway_refuses_an_export_whose_upload_route_says_it_reaches_the_gateway():
    data = export(make_page())
    data["routes"][0]["gateway"] = True
    assert shapes.gateway_problem(data) == "the upload route /api/upload reaches the gateway"
    assert shapes.table({MODULE: data}).find("POST", f"/m/{MODULE}/api/upload") is None


def test_the_gateway_profile_never_finds_an_upload_route():
    from moxi_ui.loopback.check import check, gateway

    built = shapes.table({MODULE: export(make_page())})
    profile = gateway(built.freeze(), host="phone.example.com", port=443,
                      session=lambda view, entry: True)
    view = RequestView(method="POST", raw_path=f"/m/{MODULE}/api/upload".encode(),
                       headers=[(b"host", b"phone.example.com"),
                                (b"origin", b"https://phone.example.com"), *OCTET],
                       transport="tcp", port=8461)
    refusal = check(view, profile)
    assert refusal is not None and refusal.status == 404
