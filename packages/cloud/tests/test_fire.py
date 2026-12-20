"""Firing a scheduled task through its API trigger: the request it sends, the session link
it gives back, and each refusal, with the endpoint faked so no request leaves the test."""

from __future__ import annotations

import http.server
import json
import socket
import threading
from contextlib import contextmanager, suppress

import pytest
from moxi.config import ConfigError
from moxi.paths import Layout

from moxi_cloud import api, settings
from moxi_cloud import fire as firing

URL = "https://api.anthropic.com/v1/claude_code/routines/trig_01ABC/fire"
LINK = "https://example.invalid/run/01XYZ"
TOKEN = "fake-fire-token-01"


def write_config(text):
    path = Layout("cloud").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def put_token(name="check", token=TOKEN):
    path = firing.token_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token + "\n")
    return path


class Endpoint:
    """A fake endpoint: records each request and answers with `status` and `body`, or
    raises `raises`."""

    def __init__(self, status=200, body=None, raises=None):
        self.status = status
        self.body = json.dumps({"type": "routine_fire", "claude_code_session_id":
                                "session_01XYZ", "claude_code_session_url": LINK}
                               ) if body is None else body
        self.raises = raises
        self.calls = []

    def __call__(self, url, headers, body, timeout_s):
        self.calls.append((url, dict(headers), json.loads(body), timeout_s))
        if self.raises is not None:
            raise self.raises
        return self.status, self.body


def test_a_fire_posts_the_text_with_the_token_and_gives_the_session_link():
    write_config(f'tasks = {{ check = "{URL}" }}\n')
    put_token()
    endpoint = Endpoint()

    started = firing.fire("check", "tip abc123\nbranch work", post=endpoint)

    assert started.ok and started.code == 0 and started.how == api.FIRE
    assert started.session == LINK and started.refused is None
    [(url, headers, body, timeout_s)] = endpoint.calls
    assert url == URL and body == {"text": "tip abc123\nbranch work"}
    assert headers["Authorization"] == f"Bearer {TOKEN}"
    assert headers["anthropic-beta"] == "experimental-cc-routine-2026-04-01"
    assert headers["anthropic-version"] == "2023-06-01"
    assert timeout_s == firing.FIRE_TIMEOUT_S == 60


def test_the_interface_gives_fire(monkeypatch):
    seen = []
    monkeypatch.setattr(firing, "fire", lambda name, text: seen.append((name, text)) or "x")

    assert api.fire("check", "hi") == "x" and seen == [("check", "hi")]
    assert "fire" in api.__all__ and "FIRE" in api.__all__


def test_a_task_the_setting_does_not_name_is_refused_before_any_request():
    put_token()
    endpoint = Endpoint()

    started = firing.fire("check", "x", post=endpoint)

    assert not started.ok and started.code == 1 and endpoint.calls == []
    assert started.how == api.FIRE
    assert "names no task 'check'" in started.refused
    assert "moxi config set cloud tasks '{ \"check\" = \"<Fire URL>\" }'" in started.refused
    assert "replacing any tasks in it" in started.refused


@pytest.mark.parametrize("token", [None, "", "  \n"])
def test_no_token_is_refused_before_any_request_saying_where_it_goes(token):
    write_config(f'tasks = {{ check = "{URL}" }}\n')
    if token is not None:
        put_token(token=token)
    endpoint = Endpoint()

    started = firing.fire("check", "x", post=endpoint)

    assert not started.ok and started.code == 1 and endpoint.calls == []
    assert str(firing.token_path("check")) in started.refused


@pytest.mark.parametrize(("make", "said"), [
    (lambda: Endpoint(401, f'{{"error": "bad token {TOKEN}"}}'), "answered 401: "),
    (lambda: Endpoint(429, "slow down"), "answered 429: slow down"),
    (lambda: Endpoint(200, "{}"), "200 with no session link: {}"),
    (lambda: Endpoint(200, "not json"), "200 with no session link: not json"),
    (lambda: Endpoint(raises=TimeoutError("timed out")), "could not be fired: no answer in 60 s"),
    (lambda: Endpoint(raises=OSError(f"no route for {TOKEN}")), "could not be fired: no route"),
])
def test_an_answer_with_no_session_is_refused_and_never_shows_the_token(make, said):
    endpoint = make()
    write_config(f'tasks = {{ check = "{URL}" }}\n')
    put_token()

    started = firing.fire("check", "x", post=endpoint)

    assert not started.ok and started.code == 1 and started.session is None
    assert said in started.refused
    assert TOKEN not in started.refused
    assert len(endpoint.calls) == 1


def test_a_refusal_shows_at_most_the_first_said_chars_of_the_answer():
    write_config(f'tasks = {{ check = "{URL}" }}\n')
    put_token()

    started = firing.fire("check", "x", post=Endpoint(500, "a" * 1000))

    assert started.refused.endswith("answered 500: " + "a" * firing.SAID_CHARS)


def test_settings_that_do_not_read_are_refused_not_raised():
    write_config('tasks = { check = "http://example.com/fire" }\n')
    put_token()
    endpoint = Endpoint()

    started = firing.fire("check", "x", post=endpoint)

    assert not started.ok and started.code == 1 and endpoint.calls == []
    assert "tasks" in started.refused


def test_the_setting_reads_name_to_url():
    write_config(f'tasks = {{ check = "{URL}", "nightly.v2_a-b" = "{URL}" }}\n')

    assert dict(settings.read().tasks) == {"check": URL, "nightly.v2_a-b": URL}


@pytest.mark.parametrize("text", [
    'tasks = { check = "http://api.anthropic.com/x/fire" }\n',
    'tasks = { check = "https://api.anthropic.com/x/run" }\n',
    'tasks = { check = "https://api.anthropic.com/x/fire?a=1" }\n',
    'tasks = { "bad name" = "https://api.anthropic.com/x/fire" }\n',
    'tasks = { ".." = "https://api.anthropic.com/x/fire" }\n',
])
def test_the_setting_refuses_what_is_no_task(text):
    with pytest.raises(ConfigError) as caught:
        settings.check(text)

    assert "tasks" in str(caught.value)


def test_a_token_across_the_shown_cut_is_masked_before_the_cut():
    write_config(f'tasks = {{ check = "{URL}" }}\n')
    put_token()

    started = firing.fire("check", "x", post=Endpoint(401, "x" * 290 + TOKEN))

    assert not started.ok
    assert TOKEN not in started.refused and TOKEN[:6] not in started.refused
    assert firing.MASK in started.refused


@pytest.mark.parametrize("token", ["line-one\nline-two", "has space", "has\ttab"])
def test_a_token_that_is_not_one_header_safe_line_is_refused_before_any_request(token):
    write_config(f'tasks = {{ check = "{URL}" }}\n')
    put_token(token=token)
    endpoint = Endpoint()

    started = firing.fire("check", "x", post=endpoint)

    assert not started.ok and started.code == 1 and endpoint.calls == []
    assert "not one header-safe line" in started.refused
    assert str(firing.token_path("check")) in started.refused
    assert token not in started.refused
    assert "line-one" not in started.refused and "line-two" not in started.refused


class _Handler(http.server.BaseHTTPRequestHandler):
    routes = {}
    hits = []
    #: Set when the server stops, so a held answer is let go with its row.
    leave = threading.Event()

    def log_message(self, format, *args):  # noqa: A002 -- the name http.server calls
        pass

    def _handle(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        type(self).hits.append((self.command, self.path,
                                self.headers.get("Authorization")))
        status, body, extra, delay_s = type(self).routes.get(
            self.path, (404, "no such path", {}, 0.0))
        if delay_s:
            type(self).leave.wait(delay_s)
        data = body.encode()
        # A client that gave up (the time-out row's, by design) has gone: its answer
        # ends quietly rather than printing into the next row's stderr.
        with suppress(ConnectionError):
            self.send_response(status)
            for key, value in extra.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    do_GET = _handle  # noqa: N815 -- the name http.server calls
    do_POST = _handle  # noqa: N815 -- the name http.server calls


class _Server(http.server.ThreadingHTTPServer):
    # server_close() joins each request's thread, so none outlives its row.
    daemon_threads = False


@contextmanager
def serve(routes):
    _Handler.routes = routes
    _Handler.hits = []
    _Handler.leave = threading.Event()
    server = _Server(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        _Handler.leave.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_the_real_post_reads_a_401_and_fire_refuses_it():
    put_token()
    with serve({"/fire": (401, '{"error": "nope"}', {}, 0.0)}) as base:
        url = base + "/fire"
        assert firing._post(url, {"Authorization": f"Bearer {TOKEN}"}, b"{}", 5) == (
            401, '{"error": "nope"}')
        started = firing.fire("check", "x", tasks={"check": url})

    assert not started.ok and "answered 401:" in started.refused
    assert '{"error": "nope"}' in started.refused
    assert _Handler.hits[-1] == ("POST", "/fire", f"Bearer {TOKEN}")


def test_the_real_post_refuses_a_redirect_and_sends_the_token_nowhere_else():
    put_token()
    routes = {"/fire": (302, "", {"Location": "/other"}, 0.0),
              "/other": (200, json.dumps({"claude_code_session_url": LINK}), {}, 0.0)}
    with serve(routes) as base:
        started = firing.fire("check", "x", tasks={"check": base + "/fire"})

    assert not started.ok and "answered 302:" in started.refused
    assert [path for _, path, _ in _Handler.hits] == ["/fire"]


def test_the_real_post_refuses_a_closed_port():
    put_token()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    started = firing.fire("check", "x", tasks={"check": f"http://127.0.0.1:{port}/fire"})

    assert not started.ok and "could not be fired:" in started.refused
    assert TOKEN not in started.refused


def test_the_real_post_times_out():
    with serve({"/fire": (200, "{}", {}, 1.0)}) as base:
        with pytest.raises(OSError):
            firing._post(base + "/fire", {}, b"{}", 0.2)


def test_the_real_post_wraps_a_bad_answer_as_oserror():
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    def answer():
        conn, _ = listener.accept()
        with conn:
            conn.recv(4096)
            conn.sendall(b"not http at all\r\n\r\n")
        listener.close()

    thread = threading.Thread(target=answer, daemon=True)
    thread.start()
    with pytest.raises(OSError):
        firing._post(f"http://127.0.0.1:{port}/fire", {}, b"{}", 5)
    thread.join(timeout=5)
