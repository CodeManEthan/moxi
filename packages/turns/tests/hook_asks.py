"""Asking a Codex host's hook server what its ping asks, whichever server the host has:
`HookServer` on its raw socket (Linux and macOS) or `IpcHookServer` over `moxi.ipc` (a
named pipe on Windows). A test that reaches the server through these helpers runs the same
on both.

`use_ipc_hooks` puts the host on the `moxi.ipc` server on Linux and macOS too, where that
server listens on a Unix socket at `moxi.ipc.address`: it says yes for
`codex_hooks.answers_over_ipc` and for `codex_hooks.is_pipe` of each hook server's
address. It is a test's monkeypatch, in its own process only."""

from __future__ import annotations

import json
import time

from moxi_turns import codex_hooks, protocol


def is_ipc(server) -> bool:
    """Whether `server` is the `moxi.ipc` hook server."""
    return isinstance(server, codex_hooks.IpcHookServer)


def ask(server, frame: dict, *, wait_s: float = 3.0, received: bool = True) -> dict:
    """Send `frame` (the event and the fields a ping forwards) as the ping does, and
    return the answer in the raw socket's form: `ok`, and `context`, `block`, `deny`,
    `foreign` or `error` where the answer has them. Over `moxi.ipc` an answer marked
    `receipt` is acknowledged with `hook.received`, as the ping does, unless `received`
    is False."""
    if not is_ipc(server):
        conn = protocol.connect(server.address, wait_s)
        try:
            conn.send(frame)
            return conn.recv(wait_s)
        finally:
            conn.close()
    from moxi import ipc

    params = {"event": frame.get("event"), "source": frame.get("source"),
              "input": {k: v for k, v in frame.items() if k not in ("event", "stamp")}}
    if "stamp" in frame:
        params["stamp"] = frame["stamp"]
    with ipc.connect(server.address, timeout_s=wait_s) as client:
        client.hello(codex_hooks.HOOKS_VERSIONS)
        reply = client.call(codex_hooks.HOOK_METHOD, params, timeout_s=wait_s)
        if received and isinstance(reply, dict) and reply.get("receipt") is True:
            client.call(codex_hooks.RECEIVED_METHOD, timeout_s=wait_s)
    return raw_form(reply)


def raw_form(reply) -> dict:
    """A `moxi.ipc` `hook` answer read back into the raw socket's form."""
    if not isinstance(reply, dict) or not reply.get("ok"):
        return {"ok": False, "error": (reply or {}).get("error")}
    out: dict = {"ok": True}
    if reply.get("foreign"):
        out["foreign"] = True
    line = reply.get("line")
    if isinstance(line, str) and line:
        shown = json.loads(line)
        if shown.get("decision") == "block":
            out["block"] = shown["reason"]
        spec = shown.get("hookSpecificOutput") or {}
        if spec.get("permissionDecision") == "deny":
            out["deny"] = spec["permissionDecisionReason"]
        if "additionalContext" in spec:
            out["context"] = spec["additionalContext"]
    return out


def serving(server) -> bool:
    """Whether anything answers at `server`'s address now."""
    if not is_ipc(server):
        return server.socket_path.exists()
    from moxi import ipc

    try:
        with ipc.connect(server.address, timeout_s=1.0):
            return True
    except ipc.IpcError:
        return False


def use_ipc_hooks(monkeypatch) -> set[str]:
    """Put a Codex host made after this on the `moxi.ipc` hook server, and have the
    ping and `host_answers` take that server's address as a pipe. Returns the set of
    addresses taken as pipes; a test may add its own."""
    pipes: set[str] = set()
    real_is_pipe = codex_hooks.is_pipe
    real_address = protocol.address
    real_start = codex_hooks.IpcHookServer.start

    def address(name):
        found = real_address(name)
        if name.endswith(codex_hooks.HOOKS_SUFFIX):
            pipes.add(found)
        return found

    def start(self):
        started = real_start(self)
        pipes.add(self.address)
        return started

    monkeypatch.setattr(protocol, "address", address)
    monkeypatch.setattr(codex_hooks.IpcHookServer, "start", start)
    monkeypatch.setattr(codex_hooks, "answers_over_ipc", lambda: True)
    monkeypatch.setattr(codex_hooks, "is_pipe",
                        lambda found: real_is_pipe(found) or found in pipes)
    return pipes


class SlowServer(codex_hooks.IpcHookServer):
    """A `moxi.ipc` server at the hook server's address for `name` that answers the hello
    at once and each other request only after its delay in `delays` (seconds by method;
    None never answers): with `answers[method]`, or for a `hook` with no line and for
    `hook.holds` with yes."""

    def __init__(self, name: str, delays: dict):
        super().__init__(_Nobody(), name)
        self.delays = delays
        self.asked: list[str] = []
        #: The answer to each method, by method.
        self.answers: dict = {}

    async def _handle(self, conn, method: str, params) -> dict:
        import asyncio

        self.asked.append(method)
        delay = self.delays.get(method, 0)
        await asyncio.sleep(3600 if delay is None else delay)
        return self.answers.get(method, {"ok": True, "holds": True, "line": None,
                                         "block": False})


class SlowHelloServer:
    """A JSON-RPC server on a Unix socket at `address` that answers `rpc.hello`, and each
    other request, only after its delay in `delays` (None never answers): a host slow at
    the hello itself, which `moxi.ipc`'s own server answers at once. Linux and macOS
    only."""

    def __init__(self, address: str, delays: dict, answers: dict | None = None):
        import os
        import socket
        import threading

        self.address = address
        self.delays = delays
        self.answers = answers or {}
        self._stop = threading.Event()
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        os.makedirs(os.path.dirname(address), exist_ok=True)
        self._sock.bind(address)
        self._sock.listen(8)
        self._sock.settimeout(0.1)
        self._conns: list = []
        self._thread = threading.Thread(target=self._accept, daemon=True)
        self._thread.start()

    def _accept(self) -> None:
        import threading

        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except OSError:
                continue
            self._conns.append(conn)
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn) -> None:
        buf = b""
        conn.settimeout(0.1)
        while not self._stop.is_set():
            try:
                data = conn.recv(65536)
            except TimeoutError:
                continue
            except OSError:
                return
            if not data:
                return
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                message = json.loads(line)
                method = message.get("method")
                delay = self.delays.get(method, 0)
                if delay is None or self._stop.wait(delay):
                    continue
                result = {"version": 1, "capabilities": []} if method == "rpc.hello" \
                    else self.answers.get(method, {"ok": True, "holds": True,
                                                   "line": None, "block": False})
                try:
                    conn.sendall(json.dumps({"jsonrpc": "2.0", "id": message["id"],
                                             "result": result}).encode() + b"\n")
                except OSError:
                    return

    def stop(self) -> None:
        import os

        self._stop.set()
        self._sock.close()
        for conn in self._conns:
            conn.close()
        self._thread.join(2)
        os.unlink(self.address)


class _Nobody:
    name = "codex"
    session_id = None


def elapsed(fn, *args, **kwargs):
    """`fn`'s result and the seconds it took."""
    started = time.monotonic()
    result = fn(*args, **kwargs)
    return result, time.monotonic() - started


def serve_hooks(harness, endpoint):
    """The hook server a Codex host on this system would start for `harness` beside
    `endpoint`, started: `IpcHookServer` where the host answers over `moxi.ipc`
    (`codex_hooks.answers_over_ipc`), else `HookServer` in the endpoint's directory."""
    if codex_hooks.answers_over_ipc():
        return codex_hooks.IpcHookServer(
            harness, codex_hooks.hooks_name(endpoint.name)).start()
    return codex_hooks.HookServer(harness, endpoint.dir / "hooks.sock").start()
