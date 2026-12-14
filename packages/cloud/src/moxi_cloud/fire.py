"""Fire a cloud task: start one run of a scheduled task you made on claude.ai, through its
API trigger, from any process on your machine. No agent session is needed, so a script or
a queued command can start a cloud session.

A task is one row of cloud's `tasks` setting: its name, and the Fire URL claude.ai shows
for the task's API trigger (`https://api.anthropic.com/v1/claude_code/routines/<id>/fire`).
Its token, shown once when you generate it on the web, is the file `<name>.token` in the
`tasks` folder of cloud's state folder (`token_path`). It is read at each fire and never
printed, logged, kept in a setting or passed on a command line, and an answer or error
that holds it shows `<token>` in its place.

`fire(name, text)` POSTs `{"text": text}` to the URL with the token as a bearer token, the
beta header the endpoint ships under (`BETA`) and the API version (`API_VERSION`), through
`urllib`, bounded by `FIRE_TIMEOUT_S`. The run gets `text` in a `<routine-fire-payload>`
block that marks it as data, so the task's own prompt must say what to do with it. A 200
whose JSON gives an `https://` `claude_code_session_url` gives a `Started` with
`how="fire"`, `ok` and the session's link in `session`. It refuses, never raising, with
`code` 1 and one line in `refused`: cloud's settings that don't read, a task the `tasks`
setting doesn't name, a token file that is missing, empty, unreadable or not one
header-safe line (each before any request), an answer that isn't 200 (its status and
the first `SAID_CHARS` characters of its body; a redirect is answered as its 3xx
status and never followed), a request that failed or ran past the bound, and a 200
with no session link.
"""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path

from .api import FIRE, Started

#: The beta header the endpoint ships under, and the API version it takes.
BETA = "experimental-cc-routine-2026-04-01"
API_VERSION = "2023-06-01"
#: How long one fire may take, in seconds.
FIRE_TIMEOUT_S = 60.0
#: How much of an answer's body a refusal shows.
SAID_CHARS = 300
#: The folder, in cloud's state folder, that holds each task's token file.
TOKENS_DIR = "tasks"
#: What a refusal shows in place of the token.
MASK = "<token>"
#: Where a task and its token are made.
ROUTINES_URL = "https://claude.ai/code/routines"

#: What `post` is: given the URL, the headers, the body and the bound in seconds, it
#: returns the answer's status and body text, and raises `OSError` when no answer came.
Post = Callable[[str, Mapping[str, str], bytes, float], tuple[int, str]]


def token_path(name: str, env: Mapping[str, str] | None = None) -> Path:
    """The file that holds the task `name`'s token."""
    from moxi.paths import Layout

    from .settings import MODULE

    return Layout(MODULE).state_dir(env) / TOKENS_DIR / f"{name}.token"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect handler that follows nothing: a redirect answer raises `HTTPError`,
    so `_post` reads it as its 3xx status and the bearer token goes nowhere else."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _post(url: str, headers: Mapping[str, str], body: bytes,
          timeout_s: float) -> tuple[int, str]:
    """POST `body` to `url` with `headers`: the answer's status and its body as text."""
    import http.client
    import urllib.error
    import urllib.request

    request = urllib.request.Request(url, data=body, headers=dict(headers), method="POST")
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(request, timeout=timeout_s) as answer_fh:
            return answer_fh.status, answer_fh.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        try:
            said = exc.read().decode("utf-8", "replace")
        except (OSError, http.client.HTTPException):
            said = ""
        return exc.code, said
    except http.client.HTTPException as exc:
        raise OSError(str(exc) or type(exc).__name__) from exc


def _refused(text: str, token: str = "") -> Started:
    if token:
        text = text.replace(token, MASK)
        escaped = repr(token)[1:-1]
        if escaped != token:
            text = text.replace(escaped, MASK)
    return Started(ok=False, how=FIRE, refused=text, code=1)


def _shown(said: str, token: str = "") -> str:
    if token:
        said = said.replace(token, MASK)
    return " ".join(said.split())[:SAID_CHARS] or "(empty)"


def _why(exc: Exception) -> str:
    reason = getattr(exc, "reason", None)
    cause = reason if isinstance(reason, BaseException) else exc
    if isinstance(cause, TimeoutError):
        return f"no answer in {FIRE_TIMEOUT_S:g} s"
    return str(cause) or type(cause).__name__


def fire(name: str, text: str, *, tasks: Mapping[str, str] | None = None,
         env: Mapping[str, str] | None = None, post: Post | None = None) -> Started:
    """Start one run of the task `name` with `text`; see the module's docs. `tasks` is
    cloud's `tasks` setting (read now when None) and `post` the request (`_post` when
    None)."""
    if tasks is None:
        from moxi.config import ConfigError

        from .settings import read

        try:
            tasks = read(env).tasks
        except ConfigError as exc:
            return _refused(f"fire: cloud's settings don't read: {exc}")
    url = tasks.get(name)
    if not url:
        return _refused(f"fire: cloud's tasks setting names no task {name!r}: copy the "
                        f"Fire URL of the task's API trigger on {ROUTINES_URL}, then run "
                        f"moxi config set cloud tasks '{{ \"{name}\" = \"<Fire URL>\" }}' "
                        f"(that sets the whole tasks table, replacing any tasks in it)")
    path = token_path(name, env)
    try:
        token = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        token = ""
    except (OSError, UnicodeDecodeError) as exc:
        return _refused(f"fire: the token file {path} could not be read: {exc}")
    if not token:
        return _refused(f"fire: no token for the task {name!r}: generate one in its API "
                        f"trigger on {ROUTINES_URL} and write it, alone, to {path}")
    if any(ord(ch) < 33 or ord(ch) > 126 for ch in token):
        return _refused(f"fire: the token for the task {name!r} in {path} is not one "
                        f"header-safe line: write the token alone, on one line, to {path}")
    headers = {"Authorization": f"Bearer {token}", "anthropic-beta": BETA,
               "anthropic-version": API_VERSION, "Content-Type": "application/json"}
    body = json.dumps({"text": text}).encode("utf-8")
    try:
        status, said = (post or _post)(url, headers, body, FIRE_TIMEOUT_S)
    except (OSError, ValueError) as exc:
        return _refused(f"fire: the task {name!r} could not be fired: {_why(exc)}", token)
    if status != 200:
        return _refused(f"fire: the task {name!r} answered {status}: {_shown(said, token)}",
                        token)
    try:
        data = json.loads(said)
    except ValueError:
        data = None
    session = data.get("claude_code_session_url") if isinstance(data, dict) else None
    if not isinstance(session, str) or not session.startswith("https://"):
        return _refused(f"fire: the task {name!r} answered 200 with no session link: "
                        f"{_shown(said, token)}", token)
    return Started(ok=True, how=FIRE, session=session, code=0)


__all__ = ["API_VERSION", "BETA", "FIRE_TIMEOUT_S", "MASK", "Post", "ROUTINES_URL",
           "SAID_CHARS", "TOKENS_DIR", "fire", "token_path"]
