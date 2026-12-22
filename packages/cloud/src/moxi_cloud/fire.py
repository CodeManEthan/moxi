"""Fire a cloud task: start one run of a scheduled task you made on claude.ai, through its
API trigger, from any process on your machine. No agent session is needed, so a script or
a queued command can start a cloud session.

A task is one row of cloud's `tasks` setting: its name, and the Fire URL claude.ai shows
for the task's API trigger
(`https://api.anthropic.com/v1/claude_code/routines/<id>/fire`). Its token, shown once
when you generate it on the web, is the file `<name>.token` in the `tasks` folder of
cloud's state folder (`token_path`). It is read at each fire and never printed, logged,
kept in a setting or passed on a command line, and an answer or error that holds it
shows `<token>` in its place.

`fire(name, text)` POSTs `{"text": text}` to the URL with the token as a bearer token,
the beta header the endpoint ships under (`BETA`) and the API version (`API_VERSION`),
through `urllib`, bounded by `FIRE_TIMEOUT_S`. The run gets `text` in a
`<routine-fire-payload>` block that marks it as data, so the task's own prompt must say
what to do with it. A 200 whose JSON gives an `https://` `claude_code_session_url` gives
a `Started` with `how="fire"`, `ok` and the session's link in `session`. It refuses,
never raising, with `code` 1 and one line in `refused`: cloud's settings that don't
read, a task the `tasks` setting doesn't name, a token file that is missing, empty,
unreadable or not one header-safe line, a Fire URL no request can be made to, a proxy
setting that can't be used (each before any request), a proxy that wants a sign-in, an
answer that isn't 200 (its status and the first `SAID_CHARS` characters of its body; a
redirect is answered as its 3xx status and never followed), a request that failed or ran
past the bound, and a 200 with no session link.

No refusal shows a Fire URL or a proxy's, since either may hold a password.

Every `Started` it gives says what kind of answer it got. `ready` is false where a person
must fix something first (cloud's settings, the task's row, its URL, its token or the
proxy setting), and true once a request was tried. `sent` is false when nothing was
sent: not `ready`, or a connection never made (a name that doesn't resolve, a refused
connection, a certificate that fails). It is true once the request may have reached the
service, so a run may have started even where `ok` is false. `status` is the HTTP
status, None when no answer came, and `retry_after_s` the answer's `Retry-After` in
whole seconds, None when it is absent or not a whole number of seconds (an HTTP date is
not read).
"""

from __future__ import annotations

import http.client
import json
import re
import urllib.error
import urllib.parse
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
#: returns the answer's status, body text and `Retry-After` header (None when absent).
#: It raises `Unusable` when a person must fix the URL or the proxy setting first,
#: `NotSent` when no connection was made, and another `OSError` when one was and no
#: answer came.
Post = Callable[[str, Mapping[str, str], bytes, float], tuple[int, str, str | None]]


class NotSent(OSError):
    """No connection was made, so nothing was sent; `reason` is the error that says why."""

    def __init__(self, reason: Exception):
        super().__init__(str(reason) or type(reason).__name__)
        self.reason = reason


class Unusable(NotSent):
    """Nothing can be sent until a person fixes what `reason` names: the URL (`UrlUnusable`)
    or the proxy setting (`ProxyUnusable`). Its words show neither."""


class UrlUnusable(Unusable):
    """No request can be made to the URL."""


class ProxyUnusable(Unusable):
    """The proxy setting can't be used, or the proxy wants a sign-in it doesn't give."""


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


class _Connects:
    """Whether a connection was made: `made` turns true when one is ready to send on,
    after any proxy tunnel and TLS handshake."""

    def __init__(self):
        self.made = False

    def watched(self, http_class):
        """`http_class`, a connection class, with its `connect` telling this object."""
        connects = self

        class Watched(http_class):
            def connect(self):
                if not self.host or not 0 < self.port < 65536:
                    raise ValueError("no host, or no port from 1 to 65535")
                super().connect()
                connects.made = True

        return Watched

    def handlers(self) -> tuple[urllib.request.BaseHandler, ...]:
        """The `http` and `https` handlers whose connections this object watches."""
        connects = self

        class Http(urllib.request.HTTPHandler):
            def do_open(self, http_class, req, **kwargs):
                return super().do_open(connects.watched(http_class), req, **kwargs)

        class Https(urllib.request.HTTPSHandler):
            def do_open(self, http_class, req, **kwargs):
                return super().do_open(connects.watched(http_class), req, **kwargs)

        return Http(), Https()


def _url_problem(url: str) -> str | None:
    """Why no request can be made to `url`, in words that show none of it, or None."""
    try:
        parts = urllib.parse.urlsplit(url)
        host = urllib.request.Request(url).host or ""
        if parts.username is not None or "@" in host:
            return "it has a user in it"
        # Reading `port` refuses one that is no number from 0 to 65535.
        if not parts.hostname or parts.port == 0:
            return "it names no host, or port 0"
        parts.hostname.encode("idna")
    except ValueError:
        return "its host or port can't be read"
    try:
        # Neither call connects: they check the characters of the host and the path.
        http.client.HTTPConnection(host).putrequest("POST", parts.path)
    except (ValueError, http.client.InvalidURL):
        return "it holds a character a request can't carry"
    return None


def _proxy_problem(exc: Exception) -> str | None:
    """What is wrong with the proxy setting, where `exc`, raised before a connection was
    made to a URL `_url_problem` passes, comes from it; or None. The words show none of
    the setting."""
    # A certificate that fails is a ValueError too, and an OSError.
    if (isinstance(exc, (ValueError, http.client.InvalidURL))
            and not isinstance(exc, OSError)):
        return "it can't be read, or its host or port can't be used"
    if str(getattr(exc, "reason", exc)).startswith("Tunnel connection failed: 407"):
        return "the proxy wants a user and password, and the setting gives none it takes"
    return None


def _post(url: str, headers: Mapping[str, str], body: bytes,
          timeout_s: float) -> tuple[int, str, str | None]:
    """POST `body` to `url` with `headers`; see `Post`. An answer whose body breaks off
    keeps its status, with an empty body."""
    if problem := _url_problem(url):
        raise UrlUnusable(ValueError(problem))
    connects = _Connects()
    try:
        request = urllib.request.Request(url, data=body, headers=dict(headers),
                                         method="POST")
        opener = urllib.request.build_opener(_NoRedirect(), *connects.handlers())
        try:
            answer_fh = opener.open(request, timeout=timeout_s)
        except urllib.error.HTTPError as exc:
            answer_fh = exc
    except (OSError, ValueError, http.client.HTTPException) as exc:
        if not connects.made:
            if problem := _proxy_problem(exc):
                raise ProxyUnusable(ValueError(problem)) from None
            raise NotSent(exc) from exc
        if isinstance(exc, http.client.HTTPException):
            raise OSError(str(exc) or type(exc).__name__) from exc
        raise
    with answer_fh:
        try:
            said = answer_fh.read().decode("utf-8", "replace")
        except (OSError, http.client.HTTPException):
            said = ""
        return answer_fh.status, said, answer_fh.headers.get("Retry-After")


def _whole_seconds(header: str | None) -> int | None:
    """A `Retry-After` header as whole seconds, or None when it isn't that."""
    said = (header or "").strip()
    if not (said.isascii() and said.isdigit()):
        return None
    try:
        return int(said)
    except ValueError:  # more digits than Python reads
        return None


def _refused(text: str, token: str = "", *, ready: bool = False,
             sent: bool = False, status: int | None = None,
             retry_after_s: int | None = None) -> Started:
    if token:
        text = text.replace(token, MASK)
        escaped = repr(token)[1:-1]
        if escaped != token:
            text = text.replace(escaped, MASK)
    return Started(ok=False, how=FIRE, refused=text, code=1, ready=ready, sent=sent,
                   status=status, retry_after_s=retry_after_s)


def _shown(said: str, token: str = "") -> str:
    if token:
        said = said.replace(token, MASK)
    return " ".join(said.split())[:SAID_CHARS] or "(empty)"


def _why(exc: Exception) -> str:
    cause = exc
    while isinstance(reason := getattr(cause, "reason", None), BaseException):
        cause = reason
    if isinstance(cause, TimeoutError):
        missing = "connection" if isinstance(exc, NotSent) else "answer"
        return f"no {missing} in {FIRE_TIMEOUT_S:g} s"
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
            # The check of `tasks` shows the URL it refuses, which may hold a password.
            said = re.sub(r" = (['\"]).*\1, which ", " = <url>, which ", str(exc))
            return _refused(f"fire: cloud's settings don't read: {said}")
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
        status, said, retry_after = (post or _post)(url, headers, body, FIRE_TIMEOUT_S)
    except ProxyUnusable as exc:
        return _refused(f"fire: the task {name!r} could not be fired: this machine's proxy "
                        f"setting is at fault: {_why(exc)}: correct the https_proxy "
                        f"environment variable, or the system's proxy setting where that "
                        f"isn't set", token)
    except Unusable as exc:
        return _refused(f"fire: no request can be made to the task {name!r}'s URL in "
                        f"cloud's tasks setting: {_why(exc)}: copy the Fire URL of the "
                        f"task's API trigger on {ROUTINES_URL} into it", token)
    except (OSError, ValueError) as exc:
        return _refused(f"fire: the task {name!r} could not be fired: {_why(exc)}", token,
                        ready=True, sent=not isinstance(exc, NotSent))
    retry_after_s = _whole_seconds(retry_after)
    if status != 200:
        return _refused(f"fire: the task {name!r} answered {status}: {_shown(said, token)}",
                        token, ready=True, sent=True, status=status,
                        retry_after_s=retry_after_s)
    try:
        data = json.loads(said)
    except ValueError:
        data = None
    session = data.get("claude_code_session_url") if isinstance(data, dict) else None
    if not isinstance(session, str) or not session.startswith("https://"):
        return _refused(f"fire: the task {name!r} answered 200 with no session link: "
                        f"{_shown(said, token)}", token, ready=True, sent=True,
                        status=status, retry_after_s=retry_after_s)
    return Started(ok=True, how=FIRE, session=session, code=0, ready=True,
                   sent=True, status=status, retry_after_s=retry_after_s)


__all__ = ["API_VERSION", "BETA", "FIRE_TIMEOUT_S", "MASK", "NotSent", "Post",
           "ProxyUnusable", "ROUTINES_URL", "SAID_CHARS", "TOKENS_DIR", "Unusable",
           "UrlUnusable", "fire", "token_path"]
