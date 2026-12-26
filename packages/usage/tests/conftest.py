"""Shared fixtures for usage's suite, and usage's own guard on its real roots.

Every test already runs inside the Moxi test kit's fence (`moxi_dev.testing`), which
points every home into the test's tmp and refuses a write outside it. usage adds a guard
of its own on the roots that matter most to it, kept from the suite it was ported from,
where a test once undid its own redirect and wrote into the real state tree:

* usage's real data, state, cache and config directories are worked out at import, from
  the environment pytest started in, before any fixture moves them;
* an audit hook records every write this process makes under one of them (open for
  writing, rename, replace, mkdir, remove, chmod, truncate, an SQLite connect), and the
  test that made it fails, whatever the fence let through;
* every test must end with usage's roots still inside its own tmp, so a test that undoes
  the redirect fails even when it wrote nothing;
* at the end of the run, a real usage directory whose files changed fails the run, which
  catches a subprocess a test started with the redirect gone. It leaves out the stores
  usage declares in its state directory (`STORES` in `moxi_usage.module`: the readings,
  the index, the marks, the ceiling records, the stop latches, the restart point) and
  SQLite's files beside them, the core's state files and folder and their locks, and the
  notice lock. usage's running parts on this machine write those while a run goes on (a
  reading every interval, a mark or a ceiling record as a session crosses one, and a
  notice pass every five minutes), and a change to them says nothing about the suite.
  The audit hook still fails a test that writes one.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from moxi.modules import CORE_STATE_DIRS, CORE_STATE_FILES
from moxi.paths import Layout
from moxi_sessions import api as sessions
from moxi_usage import accounts, harnesses, notices
from moxi_usage.module import STORES

MODULE = "usage"
#: The files SQLite keeps beside a database while it is written.
_SQLITE_SIDECARS = ("-wal", "-shm", "-journal")


def _real_roots() -> list[Path]:
    layout = Layout(MODULE)
    roots = {layout.data_dir(), layout.state_root() / MODULE, layout.cache_root() / MODULE,
             layout.config_dir()}
    return sorted({Path(os.path.realpath(root)) for root in roots})


def _live_stores() -> list[Path]:
    """The real paths of the stores usage declares under its state directory, which its
    running parts write whatever the suite does, with SQLite's files beside a database."""
    state = Path(os.path.realpath(Layout(MODULE).state_root() / MODULE))
    found = []
    for store in STORES.values():
        if store["root"] != "state":
            continue
        found.append(state / store["path"])
        if store["kind"] == "sqlite":
            found.extend(state / (store["path"] + end) for end in _SQLITE_SIDECARS)
    for name in CORE_STATE_FILES:
        found.append(state / name)
        found.append(state / (name + ".lock"))
    found.extend(state / name for name in CORE_STATE_DIRS)
    found.append(state / notices.lock_path().name)
    return found


GUARDED: list[Path] = _real_roots()
LIVE: list[Path] = _live_stores()
VIOLATIONS: list[str] = []
_PATH_EVENTS = {"os.rename", "os.replace", "os.mkdir", "os.remove", "os.rmdir",
                "os.symlink", "os.link", "os.chmod", "os.truncate", "shutil.copyfile",
                "shutil.rmtree", "shutil.move", "sqlite3.connect"}
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


def guarded(path) -> bool:
    """True when `path` is one of usage's real roots or anything under one."""
    if path is None or isinstance(path, int):
        return False
    try:
        text = os.fsdecode(path)
    except TypeError:
        return False
    full = Path(os.path.realpath(os.path.abspath(text)))
    return any(full == root or root in full.parents for root in GUARDED)


def _audit(event, args):
    if event == "open":
        path, mode, flags = (tuple(args) + (None, None, None))[:3]
        writing = ((isinstance(mode, str) and any(c in mode for c in "wax+"))
                   or (isinstance(flags, int) and flags & _WRITE_FLAGS))
        if writing and guarded(path):
            VIOLATIONS.append(f"open {path!r}")
    elif event in _PATH_EVENTS:
        for path in tuple(args)[:2]:
            if isinstance(path, (str, bytes, os.PathLike)) and guarded(path):
                VIOLATIONS.append(f"{event} {path!r}")


sys.addaudithook(_audit)


def _live(path: str) -> bool:
    """True when `path` is one of `LIVE` or under one."""
    full = Path(path)
    return any(full == store or store in full.parents for store in LIVE)


def _listing() -> dict[str, int]:
    found: dict[str, int] = {}
    for root in GUARDED:
        for dirpath, _dirs, files in os.walk(root):
            for name in files:
                path = os.path.join(dirpath, name)
                if _live(path):
                    continue
                try:
                    found[path] = os.stat(path).st_mtime_ns
                except OSError:
                    pass
    return found


_AT_START = _listing()


def pytest_sessionfinish(session, exitstatus):
    now = _listing()
    changed = sorted(path for path in set(now) | set(_AT_START)
                     if now.get(path) != _AT_START.get(path))
    if changed:
        sys.stderr.write("\nREAL USAGE FILES TOUCHED BY THE SUITE:\n  "
                         + "\n  ".join(changed) + "\n")
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


@pytest.fixture(autouse=True)
def usage_guard(fence, tmp_path):
    """usage's roots inside the test's tmp, before the body runs and still after."""
    VIOLATIONS.clear()
    yield
    problems = list(VIOLATIONS)
    VIOLATIONS.clear()
    layout = Layout(MODULE)
    allowed = [Path(os.path.realpath(root)) for root in fence.roots]
    for name, root in (("data", layout.data_dir()), ("config", layout.config_dir()),
                       ("state", layout.state_root())):
        real = Path(os.path.realpath(root))
        if not any(real == base or base in real.parents for base in allowed):
            problems.append(f"usage's {name} root left the test's tmp ({real}); was the "
                            "environment put back by hand?")
    if problems:
        pytest.fail("usage's real-root guard: " + "; ".join(problems))


@pytest.fixture(autouse=True)
def no_real_harness(monkeypatch, tmp_path_factory):
    """No test in this process starts a real harness for its limits, by a usage command
    (Antigravity's) or a screen (Grok's): a program found outside the tests' tmp reads as
    not installed, so a fake in the tmp still runs.

    It covers this process alone. A browser test's shell and its page servers are child
    processes with the real reader table; what keeps them off a real harness is the
    stand-in `moxi_ui.testing` puts ahead of the machine's PATH for every harness program
    the core knows, `grok` and `agy` among them.
    """
    from moxi_usage import limit_commands

    real = limit_commands._resolve
    base = Path(os.path.realpath(tmp_path_factory.getbasetemp()))

    def resolve(reader, env):
        found = real(reader, env)
        if found is None:
            return None
        return found if base in Path(os.path.realpath(found)).parents else None

    monkeypatch.setattr(limit_commands, "_resolve", resolve)


@pytest.fixture
def ui_contexts(ui_contexts):
    """ui's `ui_contexts`, with each context it opened and the context's open pages
    unrouted before ui closes them, errors ignored. A route's handler that reads an answer
    (`fetch_read`) can still be reading when its test ends; unrouted so, its read ends
    quietly with the test, and no "Response has been disposed" or "Request context
    disposed" reaches the next test. Errors are ignored rather than waited out, as some
    tests hold a route open on purpose."""
    opened = []

    def open_context(*args, **kwargs):
        context = ui_contexts(*args, **kwargs)
        opened.append(context)
        return context

    try:
        yield open_context
    finally:
        for context in opened:
            unroute_context(context)


def unroute_context(context) -> None:
    """Drop every route on `context` and its open pages, ignoring errors from handlers
    still running, as Playwright's `unroute_all(behavior="ignoreErrors")` does."""
    from playwright.sync_api import Error as PlaywrightError

    for page in list(context.pages):
        if not page.is_closed():
            try:
                page.unroute_all(behavior="ignoreErrors")
            except PlaywrightError:
                pass
    try:
        context.unroute_all(behavior="ignoreErrors")
    except PlaywrightError:
        pass


# --- helpers --------------------------------------------------------------------------

def stored(path) -> str:
    """`path` as the index stores it: its lane's root in `accounts.normalize`'s spelling
    (on Windows, in folded case), and the rest as the folder lists it."""
    text = os.fspath(path)
    for name in harnesses.SESSIONS:
        root = os.fspath(sessions.root(name))
        if text == root or text.startswith(root.rstrip(os.sep) + os.sep):
            return accounts.normalize(root) + text[len(root):]
    return accounts.normalize(text)


def write_config(text: str) -> Path:
    """Write usage's config file, in the test's tmp, and return its path."""
    path = Layout(MODULE).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def doc(models: dict | None = None, *, date: str = "2026-10-01", prefixes: dict | None = None,
        defaults: dict | None = None, variants: dict | None = None) -> dict:
    """A small model table document in the converter's shape."""
    return {"schema": 1, "snapshot": {"source": "litellm", "date": date, "sha256": "0" * 64},
            "supplement": {"as_of": date}, "defaults": defaults or {},
            "variants": variants or {}, "prefixes": prefixes or {},
            "models": {key: {**row, "provenance": {"source": "litellm", "key": key}}
                       for key, row in (models or {}).items()}}
