"""`moxi-turns-mcp-bridge`: one stdio MCP server that forwards to an HTTP MCP server.

An ACP agent runs it as a stdio server: `moxi-turns-mcp-bridge --url URL [--token-env
VAR]`. It reads the bearer token from `VAR` in the environment it inherits, so the value
is never on argv, and posts each newline-framed JSON-RPC message from stdin to `URL`
(MCP's streamable HTTP transport): a JSON answer goes back on stdout, and each event of an
event-stream answer goes back as it arrives, one message per line. It keeps the server's
`Mcp-Session-Id` and the protocol version `initialize` settled, follows no redirect, uses
no proxy, and answers a request whose post failed with a JSON-RPC error, so the agent
never waits on it. It opens no server-to-client stream of its own. At stdin's end it
waits for posts in flight, ends the HTTP session where the server gave one, and exits.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import urllib.error
import urllib.request
from collections.abc import Iterable, Iterator, Mapping
from typing import BinaryIO


#: How long one post may take; a tool call can run for minutes.
POST_TIMEOUT_S = 600.0
#: How long stdin's end waits for posts in flight.
DRAIN_S = 10.0


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the token to another place; it fails the post instead."""

    def redirect_request(self, *_args, **_kwargs):
        return None


def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


class Bridge:
    """The forwarding between one stdio pair and one HTTP MCP server."""

    def __init__(self, url: str, token: str | None, out: BinaryIO):
        self.url = url
        self._token = token
        self._out = out
        self._write_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._session: str | None = None
        self._protocol: str | None = None
        self._opener = _opener()
        self._threads: list[threading.Thread] = []

    def run(self, lines: Iterable[bytes]) -> None:
        for line in lines:
            if not line.strip():
                continue
            try:
                message = json.loads(line)
            except ValueError:
                print("moxi-turns-mcp-bridge: a line on stdin is not JSON; dropped",
                      file=sys.stderr, flush=True)
                continue
            thread = threading.Thread(target=self.post, args=(message,), daemon=True,
                                      name="moxi-mcp-bridge-post")
            self._threads.append(thread)
            thread.start()
            self._threads = [t for t in self._threads if t.is_alive()]
        for thread in self._threads:
            thread.join(DRAIN_S)
        self._end_session()

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        with self._state_lock:
            if self._session:
                headers["Mcp-Session-Id"] = self._session
            if self._protocol:
                headers["MCP-Protocol-Version"] = self._protocol
        return headers

    def post(self, message: object) -> None:
        request_id = message.get("id") if isinstance(message, dict) else None
        is_request = isinstance(message, dict) and "method" in message \
            and request_id is not None
        initialize = isinstance(message, dict) and message.get("method") == "initialize"
        request = urllib.request.Request(self.url, data=json.dumps(message).encode("utf-8"),
                                         headers=self._headers(), method="POST")
        answered = False
        try:
            with self._opener.open(request, timeout=POST_TIMEOUT_S) as reply_fh:
                session = reply_fh.headers.get("Mcp-Session-Id")
                if session:
                    with self._state_lock:
                        self._session = session
                kind = reply_fh.headers.get("Content-Type") or ""
                # Each event goes out as it arrives: a progress notification reaches the
                # agent before the answer, and a request from the server can be answered
                # while this stream stays open.
                bodies = _events(reply_fh) if "text/event-stream" in kind \
                    else iter([reply_fh.read()])
                for body in bodies:
                    answered = self._forward(body, request_id, initialize=initialize) \
                        or answered
        except urllib.error.HTTPError as exc:
            body = exc.read()
            if is_request and not self._forward(body, request_id, initialize=initialize):
                self._error(request_id, f"the MCP server answered HTTP {exc.code}")
            return
        except (OSError, ValueError) as exc:
            if is_request and not answered:
                self._error(request_id, f"the MCP server could not be reached: "
                                        f"{type(exc).__name__}")
            return
        if is_request and not answered:
            self._error(request_id, "the MCP server sent no answer")

    def _forward(self, body: bytes, request_id: object, *, initialize: bool) -> bool:
        """Write each message in `body`; whether one answers `request_id`."""
        if not body or not body.strip():
            return False
        try:
            decoded = json.loads(body)
        except ValueError:
            return False
        answered = False
        for one in decoded if isinstance(decoded, list) else [decoded]:
            if not isinstance(one, dict):
                continue
            if request_id is not None and one.get("id") == request_id and "method" not in one:
                answered = True
                result = one.get("result")
                if initialize and isinstance(result, dict) \
                        and isinstance(result.get("protocolVersion"), str):
                    with self._state_lock:
                        self._protocol = result["protocolVersion"]
            self._write(one)
        return answered

    def _error(self, request_id: object, text: str) -> None:
        self._write({"jsonrpc": "2.0", "id": request_id,
                     "error": {"code": -32603, "message": text}})

    def _write(self, message: dict) -> None:
        data = json.dumps(message, separators=(",", ":")).encode("utf-8") + b"\n"
        with self._write_lock:
            try:
                self._out.write(data)
                self._out.flush()
            except (OSError, ValueError):
                pass

    def _end_session(self) -> None:
        with self._state_lock:
            session = self._session
        if not session:
            return
        request = urllib.request.Request(self.url, headers=self._headers(), method="DELETE")
        try:
            with self._opener.open(request, timeout=DRAIN_S):
                pass
        except (OSError, ValueError):
            pass


def _events(stream) -> Iterator[bytes]:
    """The data of each server-sent event in `stream`."""
    data: list[bytes] = []
    for raw in stream:
        line = raw.rstrip(b"\r\n")
        if not line:
            if data:
                yield b"\n".join(data)
                data = []
            continue
        if line.startswith(b"data:"):
            data.append(line[5:].removeprefix(b" "))
    if data:
        yield b"\n".join(data)


def _token(env: Mapping[str, str], name: str) -> str | None:
    """The token from the variable the launch named on argv; the name is data, not a
    setting."""
    return env.get(name) or None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="moxi-turns-mcp-bridge")
    parser.add_argument("--url", required=True)
    parser.add_argument("--token-env")
    args = parser.parse_args(argv)
    token = None
    if args.token_env:
        token = _token(os.environ, args.token_env)
        if not token:
            print(f"moxi-turns-mcp-bridge: {args.token_env} is not in this environment",
                  file=sys.stderr, flush=True)
            return 2
    Bridge(args.url, token, sys.stdout.buffer).run(sys.stdin.buffer)
    return 0


__all__ = ["Bridge", "main"]


if __name__ == "__main__":
    sys.exit(main())
