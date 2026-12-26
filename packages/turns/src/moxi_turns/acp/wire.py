"""A small newline-framed JSON-RPC client for ACP v1 agents."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Mapping
from concurrent.futures import Future
from typing import Any, BinaryIO

JSONRPC = "2.0"
METHOD_NOT_FOUND = -32601
INTERNAL_ERROR = -32603


class ProtocolError(Exception):
    """The peer sent a frame that is not valid ACP JSON-RPC."""


class AcpError(Exception):
    """An error response from the ACP agent."""

    def __init__(self, code: int, message: str, data: object = None):
        super().__init__(f"{message} (code {code})")
        self.code = code
        self.message = message
        self.data = data


Handler = Callable[[str, object], object]


class Reply:
    """A deferred answer to one agent request: it sends once, on its first send."""

    def __init__(self) -> None:
        #: The JSON-RPC id of the request this reply answers, once the connection
        #: has seen it; None before then.
        self.request_id: str | int | None = None
        self._lock = threading.Lock()
        self._sent = False
        self._send: Callable[[object], None] | None = None
        self._queued: object = None
        self._has_queued = False

    def _bind(self, send: Callable[[object], None]) -> None:
        with self._lock:
            self._send = send
            queued, has = self._queued, self._has_queued
            self._queued, self._has_queued = None, False
        if has:
            send(queued)

    @property
    def sent(self) -> bool:
        with self._lock:
            return self._sent

    def send(self, result: object) -> bool:
        """Send `result` once; True when this call sent it."""
        with self._lock:
            if self._sent:
                return False
            self._sent = True
            send = self._send
            if send is None:
                self._queued, self._has_queued = result, True
                return True
        send(result)
        return True


class Connection:
    """One ACP connection over an agent process's stdin and stdout.

    The reader runs independently, so a caller may leave a prompt request open while
    sending cancellation or another notification. Requests from the agent are answered
    on the reader thread; handlers therefore must not wait for another agent response.
    """

    def __init__(self, reader: BinaryIO, writer: BinaryIO, *, handler: Handler | None = None):
        self._reader = reader
        self._writer = writer
        self._handler = handler
        self._lock = threading.RLock()
        self._pending: dict[int, Future] = {}
        self._next_id = 1
        self._closed = threading.Event()
        self._reason: BaseException | None = None
        self._thread = threading.Thread(target=self._read, name="moxi-acp-reader", daemon=True)
        self._thread.start()

    @property
    def closed(self) -> bool:
        return self._closed.is_set()

    @property
    def reason(self) -> BaseException | None:
        return self._reason

    def request(self, method: str, params: object = None) -> Future:
        """Send a request and return its future without waiting for the response."""
        with self._lock:
            if self.closed:
                raise ProtocolError("the ACP connection is closed")
            request_id = self._next_id
            self._next_id += 1
            future: Future = Future()
            self._pending[request_id] = future
            frame = {"jsonrpc": JSONRPC, "id": request_id, "method": method}
            if params is not None:
                frame["params"] = params
            try:
                self._write_locked(frame)
            except BaseException:
                self._pending.pop(request_id, None)
                raise
        return future

    def call(self, method: str, params: object = None, *, timeout_s: float | None = None):
        """Send a request and wait up to ``timeout_s`` for its result."""
        return self.request(method, params).result(timeout=timeout_s)

    def notify(self, method: str, params: object = None) -> None:
        """Send a notification."""
        frame = {"jsonrpc": JSONRPC, "method": method}
        if params is not None:
            frame["params"] = params
        self._write(frame)

    def close(self) -> None:
        """Close the streams and fail requests that have no response."""
        self._finish(ProtocolError("the ACP connection closed"))
        for stream in (self._writer, self._reader):
            try:
                stream.close()
            except OSError:
                pass

    def join(self, timeout_s: float | None = None) -> None:
        self._thread.join(timeout_s)

    def _write(self, frame: Mapping[str, Any]) -> None:
        with self._lock:
            if self.closed:
                raise ProtocolError("the ACP connection is closed")
            self._write_locked(frame)

    def _write_locked(self, frame: Mapping[str, Any]) -> None:
        try:
            data = json.dumps(frame, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"
            self._writer.write(data)
            self._writer.flush()
        except (OSError, ValueError) as exc:
            self._finish(ProtocolError(f"could not write ACP frame: {exc}"))
            raise ProtocolError(f"could not write ACP frame: {exc}") from exc

    def _read(self) -> None:
        try:
            while line := self._reader.readline():
                try:
                    frame = json.loads(line)
                    self._receive(frame)
                except (json.JSONDecodeError, UnicodeDecodeError, ProtocolError) as exc:
                    self._finish(ProtocolError(f"bad ACP frame: {exc}"))
                    return
        except OSError as exc:
            self._finish(ProtocolError(f"could not read ACP frame: {exc}"))
            return
        self._finish(ProtocolError("the ACP agent closed stdout"))

    def _receive(self, frame: object) -> None:
        if not isinstance(frame, dict) or frame.get("jsonrpc") != JSONRPC:
            raise ProtocolError("a frame is not a JSON-RPC 2.0 object")
        if "method" in frame:
            self._incoming(frame)
            return
        request_id = frame.get("id")
        if isinstance(request_id, str):
            # This client numbers its requests, so a response with a string id answers
            # none of them (Grok sends one for its own skills reload): it is left unread,
            # as a response to an unknown number is.
            return
        if not isinstance(request_id, int) or isinstance(request_id, bool):
            raise ProtocolError("a response has no integer id")
        with self._lock:
            future = self._pending.pop(request_id, None)
        if future is None:
            return
        if "error" in frame:
            error = frame["error"]
            if not isinstance(error, dict) or not isinstance(error.get("code"), int):
                future.set_exception(ProtocolError("an error response has no integer code"))
                return
            future.set_exception(AcpError(error["code"], str(error.get("message", "")),
                                          error.get("data")))
        elif "result" in frame:
            future.set_result(frame["result"])
        else:
            future.set_exception(ProtocolError("a response has neither result nor error"))

    def _incoming(self, frame: dict) -> None:
        method = frame.get("method")
        if not isinstance(method, str) or not method:
            raise ProtocolError("a request has no method")
        request_id = frame.get("id")
        if request_id is not None and not isinstance(request_id, (str, int)):
            raise ProtocolError("a request id is not a string or integer")
        if self._handler is None:
            if request_id is not None:
                self._answer_error(request_id, METHOD_NOT_FOUND, f"method not found: {method}")
            return
        try:
            result = self._handler(method, frame.get("params"))
        except AcpError as exc:
            if request_id is not None:
                self._answer_error(request_id, exc.code, exc.message, exc.data)
        except Exception as exc:  # noqa: BLE001 -- the peer gets a JSON-RPC error
            if request_id is not None:
                self._answer_error(request_id, INTERNAL_ERROR, str(exc))
        else:
            if request_id is not None:
                if isinstance(result, Reply):
                    result.request_id = request_id
                    result._bind(lambda value, rid=request_id: self._write(
                        {"jsonrpc": JSONRPC, "id": rid, "result": value}))
                else:
                    self._write({"jsonrpc": JSONRPC, "id": request_id, "result": result})

    def _answer_error(self, request_id: str | int, code: int, message: str,
                      data: object = None) -> None:
        error = {"code": code, "message": message}
        if data is not None:
            error["data"] = data
        self._write({"jsonrpc": JSONRPC, "id": request_id, "error": error})

    def _finish(self, reason: BaseException) -> None:
        with self._lock:
            if self._closed.is_set():
                return
            self._reason = reason
            self._closed.set()
            pending, self._pending = self._pending, {}
        for future in pending.values():
            future.set_exception(reason)


__all__ = ["AcpError", "Connection", "ProtocolError", "Reply"]
