"""The test kit's `fetch_read` in a browser: a read whose kept-alive connection the server
closes just as the read goes out on it is sent again on a new one, where `route.fetch`
alone fails; an act is refused.

A relay in front of a small HTTP/1.1 server closes a connection, unanswered, once a
second request arrives on it: what the shell's listener does to a connection it closes
as idle at the moment Playwright sends a read on it."""

from __future__ import annotations

import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
from playwright.sync_api import Error

from moxi_ui.testing.browser import READ_RETRIES, fetch_read

pytestmark = [pytest.mark.browser, pytest.mark.timeout(90, method="thread")]


class _Answer(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802 -- http.server's name for the handler
        body = b"read"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


class _ResetRelay:
    """Relays each connection to 127.0.0.1:`port`, and closes it unanswered as a second
    request head arrives on it. `cut` counts the requests closed so."""

    def __init__(self, port: int) -> None:
        self.port = port
        self.cut = 0
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self.listener.getsockname()[1]}"
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                client, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self._relay, args=(client,), daemon=True).start()

    def _relay(self, client: socket.socket) -> None:
        upstream = socket.create_connection(("127.0.0.1", self.port))
        threading.Thread(target=self._pump, args=(upstream, client), daemon=True).start()
        heads = 0
        with client, upstream:
            while data := client.recv(65536):
                heads += data.count(b"\r\n\r\n")
                if heads >= 2:
                    self.cut += 1
                    return
                upstream.sendall(data)

    @staticmethod
    def _pump(source: socket.socket, sink: socket.socket) -> None:
        try:
            while data := source.recv(65536):
                sink.sendall(data)
        except OSError:
            pass

    def close(self) -> None:
        self.listener.close()


@pytest.fixture
def relay():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Answer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    relay = _ResetRelay(server.server_address[1])
    yield relay
    relay.close()
    server.shutdown()
    server.server_close()


def _two_reads(page, relay, fetch) -> list:
    """Two reads of the page, each answered by `fetch(route, url=...)` through `relay`,
    the second on the connection the first kept open; what each gave or raised."""
    found: list = []

    def answer(route) -> None:
        try:
            response = fetch(route, url=f"{relay.url}/read")
        except Error as exc:
            found.append(str(exc).splitlines()[0])
            route.abort()
            return
        found.append(response.text())
        route.fulfill(response=response)

    page.route("**/kit-read*", answer)
    for n in range(2):
        page.evaluate("(n) => fetch(`/kit-read?${n}`).catch(() => null)", n)
    return found


def test_a_read_cut_on_its_kept_connection_is_sent_again(ui_page, relay):
    assert _two_reads(ui_page, relay, fetch_read) == ["read", "read"]
    assert relay.cut == 1


def test_route_fetch_alone_fails_on_the_cut(ui_page, relay):
    found = _two_reads(ui_page, relay, lambda route, **args: route.fetch(**args))
    assert found[0] == "read", found
    assert "ECONNRESET" in found[1], found
    assert relay.cut == 1
    assert READ_RETRIES >= 1


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
def test_an_act_is_refused(method):
    route = SimpleNamespace(request=SimpleNamespace(method=method),
                            fetch=lambda **args: pytest.fail("an act went out"))
    with pytest.raises(ValueError, match=method):
        fetch_read(route)
    with pytest.raises(ValueError, match=method):
        fetch_read(SimpleNamespace(request=SimpleNamespace(method="GET"), fetch=route.fetch), method=method)
