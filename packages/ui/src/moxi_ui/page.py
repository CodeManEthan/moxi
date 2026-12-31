"""The shell's own page: its routes under `/m/ui/`, served in process.

    GET  /m/ui/api/servers   the page servers' rows, sampled now, and the shell's own
    POST /m/ui/api/stop      stop the shell
    GET  /m/ui/api/modules   the Modules page's value (also the topic `ui.modules`)
    GET  /m/ui/api/catalogue  the local catalogue's modules, each with its state here
    GET  /m/ui/api/doctor    `moxi doctor [module] --json`'s rows, run in a fresh process
    GET  /m/ui/api/checks    the kept doctor run (also the topic `ui.checks`); it starts
                             one in the background when none is kept or the kept one is old
    POST /m/ui/api/checks/run  start a kept run now, unless one is going
    GET  /m/ui/api/pins      the pins (also the topic `ui.pins`), read from their file now
    POST /m/ui/api/pin       add, remove or move one pin; it answers the pins after

`servers` and `stop` take the runtime file's token and nothing a browser sends (`moxi ui
status` and `stop`, and the doctor, call them); the others take the session's cookie and
key. `/m/ui/api/health` is loopback's built-in. The push channel, `/m/ui/api/push`, is the
router's, before this page.

The page is served by loopback's in-process `app`, which resolves each handler by name, so
the handlers find the shell they serve through `current()`, which `serving(shell, app)`
sets for each request.

The settings view's routes are declared by `settings.py` and joined here as
`SETTINGS_ROUTES`, and the desktop's gateway routes (`/m/ui/api/gateway/...`) by
`moxi_ui.gateway.desk` as `GATEWAY_ROUTES`; their handlers reach the shell the same way.
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import os
import signal
import subprocess
import sys
import time
import weakref
from collections.abc import Awaitable, Callable
from typing import Any

from moxi_ui.loopback.api import BadRequest, Field, Out, Page, Refused, Route

from . import settings as _settings
from .gateway import desk as _desk
from .pins import KEY_MAX, KIND_MAX, LABEL_MAX, is_key, is_kind, is_label

__all__ = [
    "CATALOGUE_SHAPE",
    "CHECKS_SHAPE",
    "DOCTOR_AT_ONCE",
    "DOCTOR_TIMEOUT",
    "GATEWAY_ROUTES",
    "MODULES_SHAPE",
    "PAGE",
    "PINS_REFUSED",
    "PINS_SHAPE",
    "ROUTES",
    "SERVERS_SHAPE",
    "SETTINGS_ROUTES",
    "current",
    "doctor_answer",
    "doctor_argv",
    "run_doctor",
    "serving",
]

#: Seconds `moxi doctor --json` may run for the Modules page's `Check <name>`.
DOCTOR_TIMEOUT = 60.0
#: `moxi doctor` runs the doctor route runs at once; a Check past them waits its turn.
DOCTOR_AT_ONCE = 2
_HERE = "moxi_ui.page"
_log = logging.getLogger("moxi.ui.page")

_shell: contextvars.ContextVar[Any] = contextvars.ContextVar("moxi_ui_shell")


def current() -> Any:
    """The shell the request being served belongs to. Raises `LookupError` outside one."""
    return _shell.get()


def serving(shell: Any, inner: Callable[..., Awaitable[None]]) -> Callable[..., Awaitable[None]]:
    """`inner`, the page's in-process app, with `current()` giving `shell` to the handlers
    of each request it serves (offloaded handlers too: they run in the request's
    context)."""

    async def serve(scope: dict[str, Any], receive: Callable[..., Any],
                    send: Callable[..., Any]) -> None:
        token = _shell.set(shell)
        try:
            await inner(scope, receive, send)
        finally:
            _shell.reset(token)

    return serve


# --- the shapes -------------------------------------------------------------------------

_SAMPLE = Out("table", nullable=True, items={
    "pid": Out("int"), "rss": Out("int"), "cpu_s": Out("float"), "fds": Out("int"),
    "handles": Out("int")})
_BUDGET = Out("table", nullable=True, items={"rss": Out("string"), "fds": Out("int")})
_STRING = Out("string", nullable=True)
_INT = Out("int", nullable=True)
_FLOAT = Out("float", nullable=True)

#: A page server's row of `/servers`, as the starters give it, with its page's budget.
SERVER_ROW = Out("table", items={
    "module": Out("string"), "state": Out("string"), "server_id": _STRING,
    "version": _STRING, "transport": _STRING, "pid": _INT, "child": Out("bool"),
    "uptime_s": _FLOAT, "failed_for_s": _FLOAT, "log": Out("string", mark="path"),
    "starts": Out("int"), "failed_starts": Out("int"), "failed_in_row": Out("int"),
    "crashes": Out("int"), "last_exit": _INT, "last_exit_at": _STRING,
    "last_crash_at": _STRING, "reason": _STRING, "sample": _SAMPLE,
    "open": Out("table", nullable=True, items={"requests": Out("int"), "streams": Out("int")}),
    "budget": _BUDGET,
})

#: The shell's own part of `/servers`.
SHELL_ROW = Out("table", items={
    "pid": Out("int"), "port": Out("int"), "server_id": Out("string"),
    "version": Out("string"), "started_at": Out("string"), "uptime_s": Out("float"),
    "names": Out("list", items=Out("string")), "localhost": Out("bool"),
    "children": Out("int"), "streams": Out("int"), "sample": _SAMPLE, "budget": _BUDGET,
    "snapshot_error": _STRING,
})

SERVERS_SHAPE = {"shell": SHELL_ROW, "servers": Out("list", items=SERVER_ROW)}

_ATTRIBUTE = Out("table", items={
    "name": Out("string"), "type": Out("string"), "values": Out("list", items=Out("string")),
    "required": Out("bool"), "doc": Out("string")})
_COMPONENT = Out("table", items={
    "name": Out("string"), "element": Out("string"), "script": Out("string"),
    "url": Out("string"), "title": Out("string"), "doc": Out("string"),
    "contract": Out("int"), "place": Out("string"), "home": Out("bool"),
    "home_as": _STRING, "about": Out("list", nullable=True, items=Out("string")),
    "group": _STRING, "order": _INT, "panel": _STRING, "icon": _STRING, "pin_kind": _STRING,
    "band_unless": Out("list", nullable=True, items=Out("string")),
    "phone_needs": Out("list", nullable=True, items=Out("string")),
    "attributes": Out("list", items=_ATTRIBUTE)})
_MODULE = Out("table", items={
    "name": Out("string"), "state": Out("string"),
    "reason": Out("string", nullable=True, mark="redact"), "version": Out("string"), "summary": Out("string"),
    "short_summary": Out("string"), "shown_on": Out("table", items=Out("string")), "page": Out("bool"),
    "mounted": Out("bool"), "export_error": Out("string", nullable=True, mark="redact"),
    "gateway_error": _STRING, "budget": _BUDGET,
    "confirmed": Out("list", items=Out("string")),
    "components": Out("list", items=_COMPONENT),
    "refused": Out("list", items=Out("table", items={"name": Out("string"),
                                                      "reason": Out("string"),
                                                      "title": _STRING, "home_as": _STRING})),
    "requires": Out("list", items=Out("string")),
    "optional": Out("list", items=Out("table", items={
        "extra": Out("string"), "sentence": Out("string"), "installed": Out("bool")})),
    "has_settings": Out("bool"),
    "has_phone_page": Out("bool"),
    "has_phone_acts": Out("bool"),
})

#: The Modules page's value: `/m/ui/api/modules` and the topic `ui.modules`.
MODULES_SHAPE = {"at": _STRING, "error": Out("string", nullable=True, mark="redact"), "contracts": Out("list", items=Out("int")),
                 "core": Out("table", nullable=True, items={"version": Out("string"),
                                                            "short_summary": Out("string")}),
                 "modules": Out("list", items=_MODULE)}

#: The catalogue: `/m/ui/api/catalogue`, the desk's only. `at` is when its rows were read,
#: None before any run read them; `error` why the last run failed, the rows then the last
#: good ones. Each row's `state` is `present`, `broken` or `absent` as that run read it, and
#: `brings` the modules its install would add here, null when that is unknown.
CATALOGUE_SHAPE = {"at": _STRING, "error": _STRING, "modules": Out("list", items=Out(
    "table", items={"name": Out("string"), "summary": Out("string"),
                    "install": Out("string"), "state": Out("string"),
                    "brings": Out("list", nullable=True, items=Out("string"))}))}

#: A doctor row. `needs` names the part an `off` row is about while it is not installed (a
#: module, or `<module>[<extra>]`), else null. `problem` is the plain sentence of what is
#: wrong, `fix_words` the fix in words and `fix_command` the one command to copy, each null
#: when the row gives none; `fix` is the whole remedy as one text.
_ROW_WORDS = ("fix", "problem", "fix_words", "fix_command")
_ROW = Out("table", items={"module": Out("string"), "name": Out("string"),
                           "state": Out("string"), "detail": Out("string"),
                           **dict.fromkeys(_ROW_WORDS, _STRING), "needs": _STRING})
DOCTOR_SHAPE = {"rows": Out("list", items=_ROW), "error": _STRING}

_REDACTED = Out("string", nullable=True, mark="redact")
_KEPT_ROW = Out("table", items={"module": Out("string"), "name": Out("string", mark="scrub"),
                                "state": Out("string"), "detail": _REDACTED,
                                **dict.fromkeys(_ROW_WORDS, _REDACTED), "needs": _STRING})
#: The kept doctor run: `/m/ui/api/checks`, its run act and the topic `ui.checks`. `at` is
#: when the kept run ended, None while none is kept. A row's `detail`, `fix`, `problem`,
#: `fix_words` and `fix_command` and the run's `error` may hold a path, so the gateway
#: sends each as null; a row's `name` may name one too, so the gateway sends it with each
#: path cut to its last folder name. A row's `needs` is kept only in the core's form (a
#: module name, or `<module>[<extra>]`), so it holds no path and goes as sent.
CHECKS_SHAPE = {"at": _STRING, "running": Out("bool"), "rows": Out("list", items=_KEPT_ROW),
                "error": _REDACTED}

#: The pins: `/m/ui/api/pins`, the pin act's answer and the topic `ui.pins`. `state` is
#: `ok`, `unreadable`, `aside` or `unavailable` (`moxi_ui.pins`), and `aside` the file
#: name an unreadable file was set aside as, else null. A pin's `key` is an id, never a
#: path on disk, so it goes as sent; its `label` is words a page wrote, which may name a
#: path, so the gateway sends it with each path cut to its last folder name.
PINS_SHAPE = {"pins": Out("list", items=Out("table", items={
                  "kind": Out("string"), "key": Out("string"),
                  "label": Out("string", mark="scrub"), "at": Out("string")})),
              "state": Out("string"), "aside": _STRING}


# --- the handlers -----------------------------------------------------------------------


async def servers(call: Any) -> dict[str, Any]:
    """`/servers`: every page server's row with one sample each, taken now, and the
    shell's own row with its own sample and budget."""
    from .health import SHELL_BUDGET
    from .snapshot import budget_of

    shell = current()
    data = await shell.starters.servers()
    view = shell.snapshot.current if shell.snapshot is not None else None
    mounts = view.exports.mounts if view is not None else shell.mounts
    for row in data["servers"]:
        row["budget"] = budget_of(mounts.get(row["module"]))
    names = sorted(shell.listeners.names)
    push = getattr(shell.push, "streams", 0)
    data["shell"] = {
        "pid": os.getpid(),
        "port": shell.listeners.port,
        "server_id": shell.info.server_id,
        "version": shell.info.version,
        "started_at": shell.info.started_at,
        "uptime_s": round(time.monotonic() - shell.started, 3),
        "names": names,
        "localhost": "localhost" in names,
        "children": shell.starters.children(),
        "streams": push if isinstance(push, int) else 0,
        "sample": await shell.starters.sample(os.getpid()),
        "budget": dict(SHELL_BUDGET),
        "snapshot_error": view.error if view is not None else None,
    }
    return data


async def stop(call: Any) -> dict[str, Any]:
    """Stop the shell: the answer goes out, then the server stops."""
    current().stop()
    return {"ok": True}


async def modules(call: Any) -> dict[str, Any]:
    """The Modules page's value, after the first snapshot (waited for, briefly)."""
    from .snapshot import modules_value

    shell = current()
    snapshot = shell.snapshot
    if snapshot is None:
        return modules_value((), {}, {})
    snapshot.touch()
    await snapshot.ready()
    if snapshot.current is None:
        return modules_value((), {}, {}, error="the module snapshot is not ready yet")
    return snapshot.current.value


async def catalogue(call: Any) -> dict[str, Any]:
    """The catalogue's rows the snapshot keeps, after the first snapshot (waited for,
    briefly)."""
    from .snapshot import catalogue_value

    snapshot = current().snapshot
    if snapshot is None:
        return catalogue_value(None)
    snapshot.touch()
    await snapshot.ready()
    if snapshot.current is None:
        return catalogue_value(None, error="the module snapshot is not ready yet")
    return catalogue_value(snapshot.current)


def doctor_argv(module: str | None = None) -> list[str]:
    """`moxi doctor [module] --json`, in the spawn rule's form."""
    from moxi.paths import python

    return [str(python()), "-P", "-m", "moxi", "doctor", *([module] if module else []), "--json"]


_turns: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    weakref.WeakKeyDictionary())


def _turn() -> asyncio.Semaphore:
    """The running loop's semaphore of `DOCTOR_AT_ONCE` doctor runs."""
    loop = asyncio.get_running_loop()
    turn = _turns.get(loop)
    if turn is None:
        turn = _turns[loop] = asyncio.Semaphore(DOCTOR_AT_ONCE)
    return turn


async def run_doctor(argv: list[str], *, cwd: str, env: dict[str, str],
                     timeout: float) -> tuple[int, bytes]:
    """Run `argv` to its end as an asyncio child and give `(exit code, stdout)`. stdin is
    closed and stderr dropped; the child starts in a session (on Windows, a process group)
    of its own, holds no lifeline, and is killed with everything it started when `timeout`
    passes (`TimeoutError`) or the request is cancelled. No thread is held meanwhile."""
    from moxi import proc

    options: dict[str, Any] = {}
    if sys.platform == "win32":
        options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True
    env = {key: value for key, value in env.items() if key != proc.LIFELINE_ENV}
    child = await asyncio.create_subprocess_exec(
        *argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, cwd=cwd, env=env, **options)
    try:
        async with asyncio.timeout(timeout):
            out, _ = await child.communicate()
    except BaseException:
        _kill_tree(child.pid)
        await asyncio.shield(child.wait())
        raise
    return child.returncode if child.returncode is not None else -1, out


def _kill_tree(pid: int) -> None:
    """Kill process `pid` and every process below it. On POSIX it leads a group of its
    own (the shell's own group is never signalled); on Windows its tree is walked."""
    if sys.platform != "win32":
        try:
            os.killpg(pid, signal.SIGKILL)
        except OSError:
            pass
        return
    try:
        import psutil

        top = psutil.Process(pid)
        below = top.children(recursive=True)
    except Exception:  # noqa: BLE001 - psutil.Error, or it is already gone
        return
    for process in (top, *below):
        try:
            process.kill()
        except Exception:  # noqa: BLE001
            pass


async def doctor(call: Any) -> dict[str, Any]:
    """`moxi doctor [module] --json`, run in a fresh process from the shell's runtime
    dir, at most `DOCTOR_AT_ONCE` at once. It holds no worker thread: the doctor calls the
    shell's `/servers` back, and a Check that held one could leave that call none."""
    from moxi.names import is_module_name

    module = call.query.get("module")
    if module is not None and not is_module_name(module):
        return {"rows": [], "error": "not a module name"}
    return await doctor_answer(current(), module)


async def doctor_answer(shell: Any, module: str | None = None) -> dict[str, Any]:
    """`shell`'s `moxi doctor [module] --json` run to its end, as the doctor route
    answers: `{"rows": [...], "error": <why there are none, or None>}`. A row's `needs` is
    kept only in the core's form (`moxi.doctor.is_needs_value`), else None; its `fix`,
    `problem`, `fix_words` and `fix_command` are each None when the doctor gave no text. It waits its turn
    among `DOCTOR_AT_ONCE` and is killed past `DOCTOR_TIMEOUT`."""
    async with _turn():
        try:
            code, out = await run_doctor(doctor_argv(module), timeout=DOCTOR_TIMEOUT,
                                         cwd=str(shell.layout.runtime_dir()),
                                         env=shell.starters.child_env())
        except TimeoutError:
            return {"rows": [], "error": f"moxi doctor ran past {DOCTOR_TIMEOUT:g} s"}
        except OSError as exc:
            return {"rows": [], "error": f"moxi doctor could not run: {exc}"}
    try:
        listed = json.loads(out)
        if not isinstance(listed, list):
            raise TypeError("not a list")
    except (ValueError, TypeError):
        return {"rows": [], "error": f"moxi doctor exited {code} with no answer"}
    from moxi.doctor import is_needs_value

    rows = []
    for item in listed:
        if isinstance(item, dict) and all(isinstance(item.get(key), str)
                                          for key in ("module", "name", "state", "detail")):
            needs = item.get("needs")
            rows.append({"module": item["module"], "name": item["name"],
                         "state": item["state"], "detail": item["detail"],
                         **{key: item[key] if isinstance(item.get(key), str) else None
                            for key in _ROW_WORDS},
                         "needs": needs if is_needs_value(needs) else None})
    return {"rows": rows, "error": None}


async def checks(call: Any) -> dict[str, Any]:
    """The kept doctor run. When none is kept or the kept one is old, a run starts in the
    background and the answer, sent at once, says `running`."""
    return current().checks.ask()


async def checks_run(call: Any) -> dict[str, Any]:
    """Start a kept run now unless one is going; the answer says `running`."""
    return current().checks.run_now()


async def pins(call: Any) -> dict[str, Any]:
    """The pins, read from their file now."""
    return await current().pins.read()


#: The words of the pin act's 422.
PINS_REFUSED = "The pins file can't be read or written. Nothing was changed."


def _pin_body(body: dict[str, Any]) -> tuple[str, str, str, str | None,
                                             tuple[str, str] | None]:
    """The pin act's body checked: `(act, kind, key, label, before)`. Raises
    `BadRequest` naming the key at fault."""
    act, kind, key = body["act"], body["kind"], body["key"]
    label = body.get("label")
    before_kind, before_key = body.get("before_kind"), body.get("before_key")
    if not is_kind(kind):
        raise BadRequest("kind", "not lower-case words joined by hyphens")
    if not is_key(key):
        raise BadRequest("key", "not one line, or blank")
    if label is not None and act != "add":
        raise BadRequest("label", "only add takes it")
    if act == "add" and label is None:
        raise BadRequest("label", "missing key")
    if label is not None and not is_label(label):
        raise BadRequest("label", "not one line, or blank")
    before = None
    if before_kind is not None or before_key is not None:
        if act != "move":
            raise BadRequest("before_kind" if before_kind is not None else "before_key",
                             "only move takes it")
        if before_kind is None or before_key is None:
            raise BadRequest("before_kind" if before_kind is None else "before_key",
                             "missing key, which goes with the other before_ key")
        if not is_kind(before_kind):
            raise BadRequest("before_kind", "not lower-case words joined by hyphens")
        if not is_key(before_key):
            raise BadRequest("before_key", "not one line, or blank")
        before = (before_kind, before_key)
    return act, kind, key, label, before


async def pin(call: Any) -> dict[str, Any]:
    """Add, remove or move one pin, and answer with the pins after. An `OSError` on the
    file is a 422, `PINS_REFUSED`, and goes to the log."""
    act, kind, key, label, before = _pin_body(call.body)
    held = current().pins
    try:
        if act == "add":
            assert label is not None
            return await held.add(kind, key, label)
        if act == "remove":
            return await held.remove(kind, key)
        return await held.move(kind, key, before)
    except OSError:
        _log.exception("the pin act failed")
        raise Refused(PINS_REFUSED) from None


# --- the page ---------------------------------------------------------------------------

#: The shell's own routes.
ROUTES = (
    Route("/api/servers", "read", f"{_HERE}:servers", returns=SERVERS_SHAPE),
    Route("/api/stop", "act", f"{_HERE}:stop", returns={"ok": Out("bool")}),
    Route("/api/modules", "read", f"{_HERE}:modules", returns=MODULES_SHAPE, gateway=True),
    Route("/api/catalogue", "read", f"{_HERE}:catalogue", returns=CATALOGUE_SHAPE),
    Route("/api/doctor", "read", f"{_HERE}:doctor",
          query={"module": Field("string", required=False, max=64)}, returns=DOCTOR_SHAPE),
    Route("/api/checks", "read", f"{_HERE}:checks", returns=CHECKS_SHAPE, gateway=True),
    Route("/api/checks/run", "act", f"{_HERE}:checks_run", returns=CHECKS_SHAPE),
    Route("/api/pins", "read", f"{_HERE}:pins", returns=PINS_SHAPE, gateway=True),
    Route("/api/pin", "act", f"{_HERE}:pin", returns=PINS_SHAPE,
          body={"act": Field("enum", values=("add", "remove", "move")),
                "kind": Field("string", max=KIND_MAX), "key": Field("string", max=KEY_MAX),
                "label": Field("string", required=False, max=LABEL_MAX),
                "before_kind": Field("string", required=False, max=KIND_MAX),
                "before_key": Field("string", required=False, max=KEY_MAX)}),
)

#: The settings view's routes, declared by `settings.py`.
SETTINGS_ROUTES: tuple[Route, ...] = _settings.ROUTES

#: The desktop's gateway routes, declared by `moxi_ui.gateway.desk`.
GATEWAY_ROUTES: tuple[Route, ...] = _desk.ROUTES


#: The shell's page, served in process at `/m/ui/`. Its assets are the web build's
#: output, `web/`: client.js, the theme, the document and the shell's components.
PAGE = Page(routes=(*ROUTES, *SETTINGS_ROUTES, *GATEWAY_ROUTES), assets="web",
            package="moxi_ui")
