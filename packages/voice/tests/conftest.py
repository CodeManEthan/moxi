"""A stand-in download server on this machine, a stand-in model it serves, and a person
at the keyboard whose answers a test gives."""

import dataclasses
import hashlib
import io
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from moxi import terminal
from moxi_voice import models

TOP_DIR = "stand-in-model"


def archive(**contents):
    """A tar.bz2 holding TOP_DIR with the files named, as bytes."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:bz2") as tar_fh:
        for name, data in contents.items():
            info = tarfile.TarInfo(f"{TOP_DIR}/{name}")
            info.size = len(data)
            tar_fh.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


GOOD = archive(**{"model.onnx": b"weights " * 512, "tokens.txt": b"a 0\nb 1\n"})


class Server:
    """Serves `body` at every path, or only its first `cut_bytes` under the whole length,
    and keeps each request it was sent."""

    def __init__(self, body):
        self.body = body
        self.cut_bytes = None
        self.requests = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 -- http.server's name
                server.requests.append(self.path)
                self.send_response(200)
                self.send_header("Content-Length", str(len(server.body)))
                self.end_headers()
                sent = server.body if server.cut_bytes is None else \
                    server.body[:server.cut_bytes]
                self.wfile.write(sent)
                self.wfile.flush()
                self.close_connection = True

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}/stand-in.tar.bz2"

    def close(self):
        self.http.shutdown()
        self.http.server_close()


@pytest.fixture
def server(monkeypatch):
    for name in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy",
                 "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("no_proxy", "*")
    stand_in = Server(GOOD)
    yield stand_in
    stand_in.close()


@pytest.fixture
def model(server, monkeypatch):
    """The parakeet row, pointed at the stand-in server and pinned to its archive."""
    row = dataclasses.replace(models.MODELS["parakeet"], url=server.url,
                              sha256=hashlib.sha256(GOOD).hexdigest(),
                              size_bytes=len(GOOD), top_dir=TOP_DIR,
                              needs=("model.onnx", "tokens.txt"))
    monkeypatch.setitem(models.MODELS, "parakeet", row)
    return row


@pytest.fixture
def person(monkeypatch):
    """A person at the keyboard, whose answers are `answers` and whose questions are kept."""
    asked = []
    answers = []
    monkeypatch.setattr(terminal, "person", lambda **kwargs: True)

    def answer(prompt):
        asked.append(prompt)
        return answers.pop(0) if answers else ""

    monkeypatch.setattr("builtins.input", answer)
    return asked, answers
