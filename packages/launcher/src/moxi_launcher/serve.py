"""`moxi launcher serve`: the far side of a launch, or a read, asked from another machine.

Another machine's launcher opens one ssh session whose command is `<moxi> launcher serve`,
writes one JSON request on its stdin and closes it. `serve` reads stdin to its end, takes
the request, writes an acknowledgement and one answer, and exits:

- **The answer channel.** At start, standard output is kept on a descriptor of its own and
  standard output (descriptor 1, `sys.stdout`, and on Windows the process's standard
  output handle) is pointed at standard error. Only the acknowledgement and the answer are
  written on the kept descriptor, so a child that inherits standard output (a tmux call,
  a deliverer, the harness) can't write into the answer or hold the session open.
- **The request**: `{"v": 1, "verb": ..., "words": [...], "brief": <text or null>,
  "request_id": ..., "from": <the asking machine's host name>, "to": <this machine's
  name in the asking machine's record>}`; the lines name this machine by `to`, by its
  host name when the request has none (`api.called`). A request that is not
  one JSON object is answered `{"v": 1, "refused": "request", ...}`; a version this
  doesn't speak, `{"v": 1, "refused": "version", "speaks": 1, "sent": n}`, at once.
- **The acknowledgement**, once the request parses and its version is spoken, before any
  resolve or write: `{"v": 1, "ack": <request id>, "answer_within_s": n}`, `n` this side's
  own bound on what it does next for the verb (`answer_within_s`).
- **The verbs**: `run` launches through `api.launch` with a `Remote` mark, no caller folder
  and the request's id, after each path the words give is checked against this system
  (`path_fault`); `show` and `signins` run their own code paths with the words parsed as
  the CLI parses them typed here, their output captured (a launch `show` doesn't find is
  refused with a hint naming `log --machine` and this machine) (`signins` with the search
  folders, as a read asked from another machine); `log` gives this machine's rows
  (`listing.rows`).
- **The answer**: one ASCII JSON line, `{"v": 1, "exit_code": n, "out": [lines], "err":
  [lines], "result": {...}}`.
"""

from __future__ import annotations

import contextlib
import dataclasses
import io
import json
import ntpath
import os
import posixpath
import sys
from collections.abc import Callable, Mapping, Sequence

from moxi import exit as codes

#: The request version this side speaks.
VERSION = 1
VERBS = ("run", "show", "log", "signins")
#: The bound a read verb answers within, in seconds, past which the asking side gives up.
READ_BOUND_S = 30
#: What a run's bound adds to the ready and first-turn waits: the sign-in's reads, the
#: waiter's start and a margin, in seconds.
RUN_MARGIN_S = 60
#: The example a `remote-path` hint gives per system.
PATH_EXAMPLES = {"windows": "C:\\work or ~\\work", "posix": "/srv/work or ~/work"}


class Refused(Exception):
    """A request this side won't take: `answer` is what it says."""

    def __init__(self, answer: dict):
        super().__init__(answer.get("refused"))
        self.answer = answer


def main() -> int:
    """Serve one request from stdin; the exit code is the answer's."""
    kept = _answer_channel()
    data = sys.stdin.buffer.read()
    try:
        request = read_request(data)
    except Refused as exc:
        _write(kept, exc.answer)
        return int(exc.answer.get("exit_code", codes.REFUSED))
    _write(kept, {"v": VERSION, "ack": request.get("request_id"),
                  "answer_within_s": answer_within_s(request["verb"], request)})
    answer = answer_request(request)
    _write(kept, answer)
    return int(answer["exit_code"])


def read_request(data: bytes) -> dict:
    """The request in `data`, checked; raises `Refused` with the answer to give."""
    try:
        request = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise Refused(_refused("request", f"the request is not JSON: {exc}")) from None
    if not isinstance(request, dict):
        raise Refused(_refused("request", "the request is not a JSON object"))
    sent = request.get("v")
    if sent != VERSION:
        raise Refused({**_refused("version", f"this launcher speaks request {VERSION}; "
                                  f"the request is {sent!r}"),
                       "speaks": VERSION, "sent": sent})
    verb, words = request.get("verb"), request.get("words", [])
    if verb not in VERBS:
        raise Refused(_refused("verb", f"this launcher serves {', '.join(VERBS)}, not "
                               f"{verb!r}"))
    if not isinstance(words, list) or not all(isinstance(w, str) for w in words):
        raise Refused(_refused("request", "the request's words are not a list of strings"))
    for field in ("brief", "to"):
        if request.get(field) is not None and not isinstance(request[field], str):
            raise Refused(_refused("request", f"the request's {field} is not text"))
    return request


def _refused(what: str, why: str) -> dict:
    return {"v": VERSION, "refused": what, "exit_code": codes.REFUSED, "out": [],
            "err": [f"moxi launcher serve: {why} [{what}]"], "result": None}


def answer_within_s(verb: str, request: Mapping | None = None) -> int:
    """This side's bound on answering `verb`, in seconds: a run's ready and first-turn
    waits plus `RUN_MARGIN_S`; `signins` two status reads of each harness it reads plus
    `READ_BOUND_S`; `show` and `log`, `READ_BOUND_S`."""
    if verb == "run":
        from . import settings

        current = settings.current()
        return int(current["ready.wait_s"] + current["first.wait_s"] + RUN_MARGIN_S)
    if verb == "signins":
        from . import catalog, signin

        count = (sum(1 for w in (request or {}).get("words", ()) if w == "--harness")
                 or len(catalog.HARNESSES))
        return int(2 * signin.BOUND_S * count + READ_BOUND_S)
    return READ_BOUND_S


def answer_request(request: Mapping) -> dict:
    """The answer to a checked request; never raises."""
    from . import api

    verb = request["verb"]
    out: list[str] = []
    err: list[str] = []
    try:
        with api.called(request.get("to")):
            code, result = _VERBS[verb](request, out, err)
    except Exception as exc:  # noqa: BLE001 -- the answer must say what failed, not die
        code, result = codes.ERROR, None
        err.append(f"moxi launcher serve: {verb} failed: {type(exc).__name__}: {exc}")
    return {"v": VERSION, "exit_code": int(code), "out": out, "err": err,
            "result": result}


# -- the verbs ----------------------------------------------------------------------------


def _run(request: Mapping, out: list[str], err: list[str]) -> tuple[int, dict | None]:
    from . import api, cli

    words = with_brief(request.get("words", []), request.get("brief"))
    fault = path_fault(words)
    if fault is not None:
        err.extend(fault)
        return codes.REFUSED, None
    code, args = _parsed(["run", *words], err)
    if args is None:
        return code, None
    if args.declaration is not None:
        err.append("moxi launcher run: a launch from another machine takes no "
                   "--declaration here [usage]")
        return codes.USAGE, None
    warned: list[str] = []
    try:
        with _captured(out, err):
            req = cli._request(args)
        req = dataclasses.replace(req, cwd=None, request_id=request.get("request_id"),
                                  remote=api.Remote(str(request.get("from") or "")))
        result = api.launch(req, warn=warned.append)
    except cli._errors() as exc:
        line, hint = cli.refusal_lines(exc)
        err.append(f"moxi launcher run: {line}")
        if hint:
            err.append(f"hint: {hint}")
        return api.exit_code(exc), None
    err.extend(f"warning: {line}" for line in warned)
    (out if result.exit_code == codes.OK else err).append(result.line)
    return result.exit_code, run_result(result)


def run_result(result) -> dict:
    """What a run's answer holds of its `LaunchResult`."""
    return {"request_id": result.request_id, "session_id": result.session_id,
            "state": result.state, "reason": result.reason, "harness": result.harness,
            "target": result.target, "slot": result.slot, "pid": result.pid,
            "line": result.line, "warnings": list(result.warnings),
            "duplicate": result.duplicate, "signin": result.signin}


def _show(request: Mapping, out: list[str], err: list[str]) -> tuple[int, dict | None]:
    from . import api, cli, target

    code, args = _parsed(["show", *request.get("words", [])], err)
    if args is None:
        return code, None
    with _captured(out, err):
        try:
            code = cli.VERBS["show"](args, "moxi launcher")
        except target.NotLaunched as exc:
            here = api.here_name()
            code = cli._refuse("moxi launcher", "show", target.NotLaunched(
                exc.problem, f"moxi launcher log --machine {here} lists {here}'s launches"))
        except cli._errors() as exc:
            code = cli._refuse("moxi launcher", "show", exc)
    return code, None


def _signins(request: Mapping, out: list[str], err: list[str]) -> tuple[int, dict | None]:
    from . import cli

    code, args = _parsed(["signins", "--json", *request.get("words", [])], err)
    if args is None:
        return code, None
    captured: list[str] = []
    with _captured(captured, err):
        code = cli._signins(args, "moxi launcher", remote=True)
    result = None
    for text in captured:
        with contextlib.suppress(ValueError):
            result = json.loads(text)
    return code, result


def _log(request: Mapping, out: list[str], err: list[str]) -> tuple[int, dict | None]:
    from . import listing

    code, args = _parsed(["log", *request.get("words", [])], err)
    if args is None:
        return code, None
    return codes.OK, {"rows": listing.rows(limit=args.limit, before=args.before)}


_VERBS: dict[str, Callable[[Mapping, list[str], list[str]], tuple[int, dict | None]]] = {
    "run": _run, "show": _show, "log": _log, "signins": _signins}


def _parsed(argv: Sequence[str], err: list[str]):
    """`argv` parsed as the CLI parses it typed here: `(0, args)`, or the usage exit and
    None, its lines on `err`."""
    from . import cli

    sink = io.StringIO()
    try:
        with contextlib.redirect_stderr(sink), contextlib.redirect_stdout(sink):
            return codes.OK, cli.parse(list(argv))
    except SystemExit as exc:
        err.extend(line for line in sink.getvalue().splitlines() if line.strip())
        return int(exc.code if isinstance(exc.code, int) else codes.USAGE), None


@contextlib.contextmanager
def _captured(out: list[str], err: list[str]):
    """What the code inside prints, put on `out` and `err` line by line."""
    out_sink, err_sink = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out_sink), contextlib.redirect_stderr(err_sink):
            yield
    finally:
        out.extend(line for line in out_sink.getvalue().splitlines())
        err.extend(line for line in err_sink.getvalue().splitlines())


def with_brief(words: Sequence[str], brief: str | None) -> list[str]:
    """`words` with `brief` put after their bare `--brief`, the place the asking side
    left for it, or after the words when they hold none. With no brief, `words`."""
    words = list(words)
    if brief is None:
        return words
    end = words.index("--") if "--" in words else len(words)
    if "--brief" in words[:end]:
        at = words.index("--brief")
        return [*words[:at + 1], brief, *words[at + 1:]]
    return [*words[:end], "--brief", brief, *words[end:]]


# -- paths --------------------------------------------------------------------------------


def path_flags(harness: str | None) -> dict[str, bool]:
    """Each flag of a path row (the launcher's and `harness`'s), whether it takes
    several values."""
    from . import catalog

    rows = list(catalog.launcher())
    if harness is not None:
        rows += list(catalog.load(harness))
    flags: dict[str, bool] = {}
    for row in rows:
        if row.type != "path" and not (row.type == "list" and row.items == "path"):
            continue
        for flag in (row.flag or "--" + row.name.replace("_", "-"), *row.aliases):
            flags[flag] = row.variadic
    return flags


def path_fault(words: Sequence[str], *, system: str | None = None) -> list[str] | None:
    """The refusal lines for the first path the words give that is not a full path on
    this system (`system`, default this one's), or None when each is."""
    from . import catalog, targets

    system = system or targets.SYSTEM
    end = words.index("--") if "--" in words else len(words)
    flags = path_flags(catalog.typed_harness(words))
    at = 0
    while at < end:
        word = words[at]
        flag, _, inline = word.partition("=")
        if flag not in flags:
            at += 1
            continue
        values = [inline] if inline else []
        at += 1
        while at < end and (not values or flags[flag]) and not words[at].startswith("-"):
            values.append(words[at])
            at += 1
        for value in values:
            if not full_path(value, system):
                return [f"moxi launcher run: {flag} {value} is not a full path on "
                        f"{_here()} ({system}); {_here()} writes paths like "
                        f"{PATH_EXAMPLES['windows' if system == 'windows' else 'posix']} "
                        "[remote-path]",
                        "hint: give a full path on that machine"]
    return None


def full_path(value: str, system: str) -> bool:
    """Whether `value` is a full path on `system`, as native Python there reads it: on
    Windows a drive path, a `\\\\server\\share` path or one starting with `~`; elsewhere a
    `/`-rooted path or one starting with `~`."""
    if value.startswith("~"):
        return True
    if system == "windows":
        drive, rest = ntpath.splitdrive(value)
        return bool(drive) and rest.startswith(("\\", "/")) or drive.startswith("\\\\")
    return posixpath.isabs(value)


def _here() -> str:
    from . import api

    return api.here_name()


# -- the answer channel -------------------------------------------------------------------


def _answer_channel() -> int:
    """Keep standard output on a descriptor of its own and point descriptor 1,
    `sys.stdout` and (on Windows) the standard output handle at standard error. Returns
    the kept descriptor, which no child inherits."""
    sys.stdout.flush()
    kept = os.dup(1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    if sys.platform == "win32":
        _point_handle()
    return kept


def _point_handle() -> None:
    """On Windows: the process's standard output handle made its standard error's."""
    import ctypes

    kernel32 = ctypes.windll.kernel32
    std_output, std_error = -11, -12
    kernel32.SetStdHandle(std_output, kernel32.GetStdHandle(std_error))


def _write(kept: int, answer: Mapping) -> None:
    data = (json.dumps(answer, ensure_ascii=True) + "\n").encode("ascii")
    while data:
        data = data[os.write(kept, data):]


__all__ = ["READ_BOUND_S", "RUN_MARGIN_S", "VERBS", "VERSION", "Refused", "answer_request",
           "answer_within_s", "full_path", "main", "path_fault", "read_request",
           "run_result", "with_brief"]
