"""Firing a scheduled task through its API trigger: the request it sends, the session link
it gives back, and each refusal, with the endpoint faked so no request leaves the test."""

from __future__ import annotations

import http.client
import http.server
import json
import socket
import ssl
import threading
import urllib.error
from contextlib import contextmanager, suppress

import pytest
from moxi import modules
from moxi.config import ConfigError
from moxi.paths import Layout

from moxi_cloud import api, module, settings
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
    """A fake endpoint: records each request and answers with `status`, `body` and
    `retry_after`, or raises `raises`."""

    def __init__(self, status=200, body=None, raises=None, retry_after=None):
        self.status = status
        self.retry_after = retry_after
        self.body = json.dumps({"type": "routine_fire", "claude_code_session_id":
                                "session_01XYZ", "claude_code_session_url": LINK}
                               ) if body is None else body
        self.raises = raises
        self.calls = []

    def __call__(self, url, headers, body, timeout_s):
        self.calls.append((url, dict(headers), json.loads(body), timeout_s))
        if self.raises is not None:
            raise self.raises
        return self.status, self.body, self.retry_after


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
            401, '{"error": "nope"}', None)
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


def kind(started):
    """What kind of answer a fire's `Started` says it got."""
    return started.ready, started.sent, started.status, started.retry_after_s


@pytest.mark.parametrize(("status", "body", "headers", "ok", "expected"), [
    (200, json.dumps({"claude_code_session_url": LINK}), {}, True, (True, True, 200, None)),
    (200, "{}", {}, False, (True, True, 200, None)),
    (202, json.dumps({"claude_code_session_url": LINK}), {}, False, (True, True, 202, None)),
    (302, "", {"Location": "/other"}, False, (True, True, 302, None)),
    (401, TOKEN, {}, False, (True, True, 401, None)),
    (429, TOKEN, {"Retry-After": "120"}, False, (True, True, 429, 120)),
    (429, "", {}, False, (True, True, 429, None)),
    (500, TOKEN, {}, False, (True, True, 500, None)),
    (503, "", {"Retry-After": "7"}, False, (True, True, 503, 7)),
])
def test_a_fire_says_the_status_and_retry_after_it_was_answered(
        status, body, headers, ok, expected):
    put_token()
    with serve({"/fire": (status, body, headers, 0.0)}) as base:
        started = firing.fire("check", "x", tasks={"check": base + "/fire"})

    assert started.ok is ok and kind(started) == expected
    assert TOKEN not in (started.refused or "")
    assert len(_Handler.hits) == 1


@pytest.mark.parametrize(("header", "seconds"), [
    (None, None), ("", None), ("0", 0), (" 60 ", 60), ("1.5", None), ("-5", None),
    ("soon", None), ("\u00b2", None), ("9" * 5000, None),
    ("Wed, 21 Oct 2026 07:28:00 GMT", None),
])
def test_retry_after_is_whole_seconds_or_none(header, seconds):
    put_token()

    started = firing.fire("check", "x", tasks={"check": URL},
                          post=Endpoint(429, "slow down", retry_after=header))

    assert kind(started) == (True, True, 429, seconds)


def test_a_refusal_before_any_request_says_nothing_was_sent():
    write_config('tasks = { check = "http://example.com/fire" }\n')
    unread = firing.fire("check", "x")
    unnamed = firing.fire("check", "x", tasks={})
    no_token = firing.fire("check", "x", tasks={"check": URL})
    put_token(token="has space")
    bad_token = firing.fire("check", "x", tasks={"check": URL})

    for started in (unread, unnamed, no_token, bad_token):
        assert not started.ok and kind(started) == (False, False, None, None)


@pytest.mark.parametrize("url", [
    "https://127.0.0.1:port/fire", "https://127.0.0.1:99999/fire", "https://127.0.0.1:0/fire",
    "https://:443/fire", "https://a..b/fire", "https://127.0.0.1/\x01/fire",
    "https://127.0.0.1/\u00e9/fire", "https://[::1/fire",
])
def test_a_url_no_request_can_be_made_to_is_not_ready(url):
    put_token()

    started = firing.fire("check", "x", tasks={"check": url})

    assert not started.ok and kind(started) == (False, False, None, None)
    assert "no request can be made to the task's URL" in started.refused
    assert firing.ROUTINES_URL in started.refused and TOKEN not in started.refused


#: A made-up password no field of a refusal may show.
PASSWORD = "made-up-pw"
#: One with a slash in it, which ends the URL's host early.
SLASHED_PASSWORD = PASSWORD + "/x"


@pytest.mark.parametrize("url", [
    "https://user@127.0.0.1/fire", f"https://user:{PASSWORD}@127.0.0.1:443/fire",
    f"https://user:{PASSWORD}@127.0.0.1/fire", f"https://:{PASSWORD}@127.0.0.1/fire",
    f"https://user%3A{PASSWORD}%40127.0.0.1/fire",
    f"https://user:{SLASHED_PASSWORD}@127.0.0.1/fire",
])
def test_a_url_with_a_user_in_it_is_not_ready_and_is_not_shown(monkeypatch, url):
    def connected(*args, **kwargs):
        raise AssertionError("a connection was tried")

    monkeypatch.setattr(socket, "create_connection", connected)
    write_config(f'tasks = {{ check = "{url}" }}\n')
    put_token()

    started = firing.fire("check", "x")

    assert not started.ok and kind(started) == (False, False, None, None)
    assert "no request can be made to the task's URL" in started.refused
    assert "made-up" not in repr(started)


@pytest.mark.parametrize("url", [
    f"http://user:{PASSWORD}@example.com/fire", f"https:/user:{PASSWORD}@h/fire",
    f"https://user:{PASSWORD}@[::1/fire", f"https://u:'{PASSWORD}@h/x",
])
def test_a_url_the_setting_refuses_is_not_shown(url):
    write_config(f'tasks = {{ check = "{url}" }}\n')
    put_token()

    started = firing.fire("check", "x")

    assert not started.ok and kind(started) == (False, False, None, None)
    assert "gives the task 'check' a Fire URL that " in started.refused
    assert "made-up" not in repr(started)


@pytest.fixture
def proxy(monkeypatch):
    """Sets the one proxy an https request goes through."""
    for name in ("no_proxy", "NO_PROXY", "HTTPS_PROXY"):
        monkeypatch.delenv(name, raising=False)
    return lambda value: monkeypatch.setenv("https_proxy", value)


@pytest.mark.parametrize("value", [
    f"http://user:{PASSWORD}@127.0.0.1:bad", f"http://user:{PASSWORD}@127.0.0.1:99999",
    f"http://user:{PASSWORD}@127.0.0.1:0", f"http://user:{PASSWORD}@:3128",
    f"http:/user:{PASSWORD}@127.0.0.1:3128", f"http://user:x@h:{PASSWORD}/y@127.0.0.1:3128",
    f"http://user:{PASSWORD}@a..b:3128", "http://", f"http://user:{PASSWORD}@",
    f"http://user:{PASSWORD}@h%3Abad", f"user:{PASSWORD}@",
])
def test_a_proxy_setting_that_cannot_be_used_is_named_and_not_shown(proxy, value):
    proxy(value)
    put_token()

    started = firing.fire("check", "x", tasks={"check": URL})

    assert not started.ok and kind(started) == (False, False, None, None)
    assert "proxy setting is at fault" in started.refused
    assert "https_proxy" in started.refused and firing.ROUTINES_URL not in started.refused
    assert "made-up" not in repr(started) and "user:" not in started.refused


@pytest.mark.parametrize("value", [
    None, f"http://user:{PASSWORD}@127.0.0.1:3128", f"http://user:{PASSWORD}@127.0.0.1:bad",
])
@pytest.mark.parametrize("url", [
    "https://127.0.0.1:port/fire", f"https://user:{PASSWORD}@h/fire",
    f"https://\u0430pi.{PASSWORD}.com/fire", f"https://{PASSWORD}%3A0/fire",
    f"https://{PASSWORD}%3Abad/fire", f"https://{PASSWORD}%2E%2Eb/fire",
    f"https://{PASSWORD}%2Fb/fire", "https://%3A443/fire", f"https://h/{PASSWORD}\u0430/fire",
])
def test_a_fault_of_the_url_names_the_url_whatever_the_proxy(proxy, monkeypatch, url, value):
    monkeypatch.delenv("https_proxy", raising=False)
    if value is not None:
        proxy(value)
    put_token()

    started = firing.fire("check", "x", tasks={"check": url})

    assert not started.ok and kind(started) == (False, False, None, None)
    assert "no request can be made to the task's URL" in started.refused
    assert "proxy" not in started.refused and "made-up" not in repr(started)


@pytest.mark.parametrize("value", ["http:/broken", "http://", "http://127.0.0.1:bad"])
def test_a_proxy_setting_that_does_not_apply_is_not_looked_at(proxy, monkeypatch, value):
    def refused(*args, **kwargs):
        raise ConnectionRefusedError("refused")

    proxy(value)
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(socket, "create_connection", refused)
    put_token()

    started = firing.fire("check", "x", tasks={"check": "https://127.0.0.1:9/fire"})

    assert kind(started) == (True, False, None, None) and "refused" in started.refused


@pytest.mark.parametrize("error", [
    ValueError(f"odd {PASSWORD}"), RuntimeError(f"odd {PASSWORD}"),
    urllib.error.URLError(f"odd {PASSWORD}"), http.client.InvalidURL(f"odd {PASSWORD}"),
])
@pytest.mark.parametrize("value", [None, f"http://user:{PASSWORD}@127.0.0.1:3128"])
def test_an_unknown_failure_with_no_connection_blames_neither_alone(
        proxy, monkeypatch, value, error):
    def failed(*args, **kwargs):
        raise error

    monkeypatch.delenv("https_proxy", raising=False)
    if value is not None:
        proxy(value)
    monkeypatch.setattr(socket, "create_connection", failed)
    put_token()

    started = firing.fire("check", "x", tasks={"check": "https://127.0.0.1:9/fire"})

    assert not started.ok and kind(started) == (False, False, None, None)
    assert "the task's URL or the proxy setting is at fault" in started.refused
    assert "made-up" not in repr(started)


@pytest.mark.parametrize(("status", "ready", "said"), [
    ("407 Sign in", False, "the proxy wants a user and password"),
    ("503 Busy", True, "Tunnel connection failed: 503"),
])
def test_a_proxy_that_refuses_the_tunnel_was_not_sent(proxy, status, ready, said):
    put_token()
    with one_connection(f"HTTP/1.1 {status}\r\n\r\n".encode(), end=b"\r\n\r\n") as (port, got):
        proxy(f"http://user:{PASSWORD}@127.0.0.1:{port}")
        started = firing.fire("check", "x", tasks={"check": URL})

    assert kind(started) == (ready, False, None, None) and said in started.refused
    assert got.startswith(b"CONNECT ") and TOKEN.encode() not in got
    assert "made-up" not in repr(started)


def test_a_url_that_does_not_parse_is_a_setting_that_does_not_read():
    write_config('tasks = { check = "https://[::1/fire" }\n')
    put_token()

    started = firing.fire("check", "x")

    assert not started.ok and kind(started) == (False, False, None, None)
    assert "is no https:// URL" in started.refused


def test_a_name_that_does_not_resolve_was_not_sent(monkeypatch):
    def unresolved(*args, **kwargs):
        raise socket.gaierror(socket.EAI_NONAME, f"no such name {TOKEN}")

    put_token()
    monkeypatch.setattr(socket, "getaddrinfo", unresolved)

    started = firing.fire("check", "x", tasks={"check": "http://fire.invalid/fire"})

    assert kind(started) == (True, False, None, None)
    assert f"no such name {firing.MASK}" in started.refused and TOKEN not in started.refused


@pytest.mark.parametrize(("error", "said"), [
    (ConnectionRefusedError(f"refused {TOKEN}"), f"refused {firing.MASK}"),
    (TimeoutError("timed out"), "no connection in 60 s"),
])
def test_a_connection_never_made_was_not_sent(monkeypatch, error, said):
    def unconnected(*args, **kwargs):
        raise error

    put_token()
    monkeypatch.setattr(socket, "create_connection", unconnected)

    started = firing.fire("check", "x", tasks={"check": "http://127.0.0.1:9/fire"})

    assert kind(started) == (True, False, None, None)
    assert said in started.refused and TOKEN not in started.refused


@contextmanager
def one_connection(answer=b"", end=b"}"):
    """A server that takes one connection, reads what it is sent up to `end`,
    sends `answer` and closes: gives its port and the bytes it read."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    listener.settimeout(10)
    got = bytearray()

    def take():
        with suppress(OSError):
            conn, _ = listener.accept()
            with conn:
                conn.settimeout(10)
                # fire's body is one JSON object, so its request ends at a brace.
                while not got.endswith(end) and (part := conn.recv(4096)):
                    got.extend(part)
                conn.sendall(answer)

    thread = threading.Thread(target=take, daemon=True)
    thread.start()
    try:
        yield listener.getsockname()[1], got
    finally:
        thread.join(timeout=15)
        listener.close()
    assert not thread.is_alive()


def test_a_certificate_that_fails_was_not_sent(monkeypatch):
    def untrusted(self, sock, *args, **kwargs):
        sock.close()
        raise ssl.SSLCertVerificationError(1, f"certificate verify failed {TOKEN}")

    put_token()
    monkeypatch.setattr(ssl.SSLContext, "wrap_socket", untrusted)
    with one_connection() as (port, got):
        started = firing.fire("check", "x", tasks={"check": f"https://127.0.0.1:{port}/fire"})

    assert kind(started) == (True, False, None, None) and got == b""
    assert "certificate verify failed" in started.refused and TOKEN not in started.refused


@pytest.mark.parametrize("answer", [b"", f"{TOKEN} is not http\r\n\r\n".encode()])
def test_a_connection_that_breaks_after_the_request_was_sent(answer):
    put_token()
    with one_connection(answer) as (port, got):
        started = firing.fire("check", "x", tasks={"check": f"http://127.0.0.1:{port}/fire"})

    assert not started.ok and kind(started) == (True, True, None, None)
    assert b'{"text": "x"}' in got
    assert "could not be fired:" in started.refused and TOKEN not in started.refused


@pytest.mark.parametrize("status", [200, 429])
def test_an_answer_whose_body_breaks_off_keeps_its_status(status):
    put_token()
    answer = f"HTTP/1.1 {status} Said\r\nRetry-After: 9\r\nContent-Length: 50\r\n\r\n{{"
    with one_connection(answer.encode()) as (port, _):
        started = firing.fire("check", "x", tasks={"check": f"http://127.0.0.1:{port}/fire"})

    assert not started.ok and kind(started) == (True, True, status, 9)


def test_no_answer_in_time_was_sent(monkeypatch):
    put_token()
    monkeypatch.setattr(firing, "FIRE_TIMEOUT_S", 0.3)
    with serve({"/fire": (200, "{}", {}, 5.0)}) as base:
        started = firing.fire("check", "x", tasks={"check": base + "/fire"})

    assert kind(started) == (True, True, None, None) and "no answer in 0.3 s" in started.refused


def test_a_start_that_is_no_fire_says_nothing_of_an_answer():
    assert kind(api.Started(ok=True, how=api.LINK)) == (None, None, None, None)


@pytest.fixture
def fresh_modules():
    modules.reset()
    yield
    modules.reset()


@pytest.mark.parametrize("interface", [1, 2, 3])
def test_cloud_loads_at_each_interface_it_offers(fresh_modules, interface):
    found = modules.load("cloud", interface=interface)

    assert not found.reason and found.api is api


def test_a_caller_that_asks_for_3_is_refused_by_a_cloud_without_it(fresh_modules, monkeypatch):
    monkeypatch.setattr(module, "INTERFACES", frozenset({1, 2}))

    found = modules.load("cloud", interface=3)

    assert found.api is None and "the caller speaks 3" in found.reason
