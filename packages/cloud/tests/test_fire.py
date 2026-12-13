"""Firing a scheduled task through its API trigger: the request it sends, the session link
it gives back, and each refusal, with the endpoint faked so no request leaves the test."""

from __future__ import annotations

import json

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
    assert "moxi config set cloud tasks.check URL" in started.refused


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
