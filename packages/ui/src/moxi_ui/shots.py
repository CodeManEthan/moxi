"""`moxi ui shots`: a shot runner for any project, with no code of the project's own.

It writes the set a project's `render.command` writes for `moxi rounds render` (the
rounds README, "The render index"): the PNGs and `index.json`, version 1, in `--out`.
Everything it knows of the project comes from its command line: the folder of a static
site (`--site`), or the command after `--` that starts the project's own server, the URL
it answers at (`--serve-url`) and its routes (`--routes`). It runs no test of the
project's and imports nothing from it.

Pages. A page is a URL path on the served origin, named `<name>:<path>`, `<path>` the
URL path without its leading `/`, percent-encoded as a URL path is, or just `<name>` for
`/`. In static mode the pages are the tracked `.html` and `.htm` files under `--site`
(`git ls-files`), the root `index.html` being the page `<name>`; in served mode they are
the `--routes`.

- *Changed*: a page file `git diff --name-only <since> HEAD` names is shot as changed,
  whatever the cap. In static mode only paths under `--site` count, and a deleted page
  is not shot; any other changed or deleted file under it calls for the sample. In served
  mode any changed path calls for the sample.
- *Named*: each page of `--pages` is shot as `named`. One that does not exist (no such
  file, or a status of 400 or more from the server), or whose module part is not
  `--name`, goes under `missing` with why.
- *The sample* (`shared`): the site's other pages, up to `--max-pages`: those whose text
  names a changed file's base name first, then the root, then the rest by path. The rest
  go under `left_out`.

Pages are served over HTTP on the loopback, never opened as `file://`. Static mode serves
`--site` from a thread of the runner on `127.0.0.1` and a port the system picks, with the
types of the files a page loads set in code, since Windows' registry can type `.js` as
text. Served mode starts the words after `--` in `--root` with a watch lifeline, only
when nothing answers at the URL yet, waits up to `--serve-wait-s` for it to answer, and
ends it with every process under it when the run ends, however it ends.

Each page is shot in Playwright's headless browser (`--browser`), in a fresh context
with no profile and service workers blocked, as `ui_render` shoots a page: one context
for each width and each dark width at device pixel ratio 1, `shot_height` high, the
clock fixed at the run's start, with `shoot_page`, `shot_stem` and `read_clipped`. With
`--fixed-text` (off by default) `shoot_page` writes each time of day and length on the
page in one fixed form just before each take (`moxi_ui.testing.browser.FixedText`), so two
runs of one commit draw the same text; the runner has no temp folder of its own to
match. A page that fails to load is still shot and carries `error`; one no picture can be taken of goes
under `missing`. The run never stops for one page.

It exits 0 whenever it wrote the index, whatever the pages show; 1 when no set could be
taken (no browser, a server that never answered, git that could not be read, an index
that could not be written); 2 for a command line it refuses.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from moxi import git

#: The file the index is written to, in `--out`, and the index's version.
INDEX_FILE = "index.json"
INDEX_VERSION = 1
#: The why of a page file the change touches, in the index.
CHANGED = "changed"
#: The module part every page name has unless `--name` gives another.
DEFAULT_NAME = "site"
#: What a page name's module part may be: the first part of rounds' page form.
NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
#: The files a static site's pages are.
PAGE_SUFFIXES = (".html", ".htm")
#: The page a folder serves at its own path.
ROOT_PAGE = "index.html"
#: Seconds one git gets: far more than any read here takes.
GIT_TIMEOUT_S = 600.0
#: The browsers `--browser` takes, as the kit's `--ui-browser`.
BROWSERS = ("chromium", "firefox", "webkit")
#: The hosts a served site's URL may name: the loopback's.
LOOPBACK_HOSTS = ("127.0.0.1", "::1", "localhost")
#: Milliseconds a page has to load.
LOAD_MS = 30000
#: Seconds between two asks of a served site's URL while its server starts.
ASK_EVERY_S = 0.5
#: Seconds one ask of a URL may take.
ASK_S = 2.0
#: The lines of a server's output a failed start prints.
TAIL_LINES = 40
#: The types the static server gives the files a page loads, whatever `mimetypes`
#: reads: on Windows it reads the registry, where `.js` can read `text/plain`, and a
#: browser refuses a module script of that type.
TYPES = {
    ".css": "text/css",
    ".htm": "text/html",
    ".html": "text/html",
    ".js": "text/javascript",
    ".json": "application/json",
    ".mjs": "text/javascript",
    ".svg": "image/svg+xml",
    ".wasm": "application/wasm",
    ".webp": "image/webp",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
}
#: What the verb says when the `testing` extra or a browser is missing.
NEEDS_EXTRA = ("moxi ui shots needs moxi-ui[testing] and a browser: install the extra, "
               "then run python -m playwright install chromium")
#: The modules the `testing` extra brings that the runner needs.
EXTRA_MODULES = ("playwright", "pytest")


class Refused(Exception):
    """A command line the runner refuses (exit 2); the message says why."""


class NoSet(Exception):
    """No set could be taken (exit 1); the message says why."""


class PageGone(Exception):
    """No picture of a page could be taken; the message is the browser's text."""


@dataclass(frozen=True)
class Request:
    """What a run is asked for: the words it gives back in the index, the widths, the
    pages named and the sample's cap."""

    since: str
    head: str
    round_name: str = ""
    stage: str = ""
    shot_at: str = "tip"
    widths: tuple[int, ...] = (390, 1280, 1440, 1920)
    dark_widths: tuple[int, ...] = (1280,)
    pages: tuple[str, ...] = ()
    max_pages: int = 6


@dataclass(frozen=True)
class Page:
    """A page of the site: its `name`, its URL `path` (no leading `/`, percent-encoded)
    and, in static mode, its file and the file's path relative to the root."""

    name: str
    path: str
    file: Path | None = None
    tracked: str | None = None

    @property
    def url_path(self) -> str:
        return "/" + self.path


@dataclass
class Shot:
    """What shooting one page gave: its shots, the clipped-text reads, and the error
    its load met, if any."""

    shots: list[dict] = field(default_factory=list)
    clipped: list[dict] = field(default_factory=list)
    error: str | None = None


@dataclass
class Plan:
    """The pages a run shoots, each with its why, in order; those left out and
    missing."""

    shoot: list[tuple[Page, str]] = field(default_factory=list)
    left_out: list[dict] = field(default_factory=list)
    missing: list[dict] = field(default_factory=list)


#: Shoots the page at a URL into a folder: `shoot(url, stem=..., shots_dir=...,
#: widths=..., dark_widths=...)`, raising `PageGone` when no picture can be taken.
Shoot = Callable[..., Shot]
#: Opens a browser: `open_browser(browser, clock_at, fixed_text=...)` is a context manager
#: that gives a `Shoot`, raising `NoSet` when the browser can't start. Tests replace it.
OpenBrowser = Callable[[str, float], contextlib.AbstractContextManager[Shoot]]


# -- pages -----------------------------------------------------------------------------

def url_path_of(text: str) -> str:
    """`text`, a path, percent-encoded as a URL path is: every character outside
    `A-Za-z0-9_.-~/` as UTF-8 `%XX`, so the name a page gets holds no blank, no comma
    and no control character."""
    return quote(text, safe="/")


def page_name(name: str, path: str) -> str:
    """The name of the page at the URL path `path` (no leading `/`): `<name>` for the
    root, else `<name>:<path>`."""
    return f"{name}:{path}" if path else name


def _git(root: Path, *args: str) -> str:
    """What `git <args>` prints in `root`, or `NoSet` with git's words, or with why it gave
    no answer. In a partial clone the read may fetch, so git may ask for a sign-in."""
    answer = git.run(root, *args, timeout_s=GIT_TIMEOUT_S, asks=True)
    if answer.state == git.NOT_RUN:
        raise NoSet(f"could not run git ({answer.error})")
    if not answer.ok:
        wrote = answer.err.decode("utf-8", "replace").strip() if answer.answered else ""
        raise NoSet(f"git {' '.join(args[:2])} in {root}: {wrote or answer.said}")
    return answer.shown


def changed_since(root: Path, since: str) -> list[str]:
    """The paths, relative to `root`, that differ between `since` and HEAD, sorted."""
    out = _git(root, "diff", "--name-only", "-z", "--no-renames", "--relative", since, "HEAD")
    return sorted(name for name in out.split("\0") if name)


def static_pages(root: Path, site: str, name: str) -> dict[str, Page]:
    """The pages of the static site in `site` (a POSIX path under `root`, `.` for the
    root itself): its tracked `.html` and `.htm` files, by page name."""
    out = _git(root, "ls-files", "-z", "--", site)
    pages = {}
    for one in sorted(part for part in out.split("\0") if part):
        rel = _under(one, site)
        if rel is None or not rel.lower().endswith(PAGE_SUFFIXES):
            continue
        path = "" if rel == ROOT_PAGE else url_path_of(rel)
        page = Page(page_name(name, path), path, root / one, one)
        pages[page.name] = page
    return pages


def _under(path: str, site: str) -> str | None:
    """`path` relative to `site`, both POSIX and relative to the root; None when it is
    not under it."""
    if site == ".":
        return path
    try:
        return PurePosixPath(path).relative_to(site).as_posix()
    except ValueError:
        return None


def served_pages(routes: Sequence[str], name: str) -> dict[str, Page]:
    """The pages of the served site: one for each route, by page name."""
    pages = {}
    for route in routes:
        path = url_path_of(unquote(route.strip().lstrip("/")))
        page = Page(page_name(name, path), path)
        pages.setdefault(page.name, page)
    return pages


def _text_of(page: Page, base_url: str) -> str:
    """The page's own text: its file's, or what the server answers for it."""
    if page.file is not None:
        try:
            return page.file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
    try:
        with urllib.request.urlopen(base_url + page.url_path, timeout=ASK_S) as answer:
            return answer.read().decode("utf-8", errors="replace")
    except (OSError, ValueError):
        return ""


def status_of(url: str) -> int | None:
    """The HTTP status `url` answers with, None when nothing answers."""
    try:
        with urllib.request.urlopen(url, timeout=ASK_S) as answer:
            return answer.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except (OSError, ValueError):
        return None


def plan(pages: dict[str, Page], changed: Sequence[str], request: Request, *, name: str,
         site: str | None, base_url: str, root: Path | None = None,
         status: Callable[[str], int | None] = status_of) -> Plan:
    """Which pages a run shoots and why (see the module doc). `site` is the static
    site's folder under `root`, None in served mode; the paths the change touches are
    given relative to the root."""
    found = Plan()
    taken: set[str] = set()
    for asked in dict.fromkeys(request.pages):
        why = _missing_why(asked, pages, name=name, site=site, base_url=base_url,
                           status=status)
        if why is not None:
            found.missing.append({"page": asked, "why": why})
        elif asked not in taken:
            found.shoot.append((pages[asked], "named"))
            taken.add(asked)
    calls: list[str] = []
    if site is None:
        calls = list(changed)
    else:
        tracked = {page.tracked: page for page in pages.values()}
        for path in changed:
            if _under(path, site) is None:
                continue
            page = tracked.get(path)
            if page is not None:
                if page.name not in taken:
                    found.shoot.append((page, CHANGED))
                    taken.add(page.name)
                continue
            if path.lower().endswith(PAGE_SUFFIXES) and root is not None \
                    and not (root / path).exists():
                continue
            calls.append(path)
    if not calls:
        return found
    bases = {PurePosixPath(path).name for path in calls}
    rest = [page for page in pages.values() if page.name not in taken]

    def order(page: Page) -> tuple[int, int, str]:
        text = _text_of(page, base_url)
        return (0 if any(base in text for base in bases) else 1,
                0 if not page.path else 1, page.path)

    for k, page in enumerate(sorted(rest, key=order)):
        if k < request.max_pages:
            found.shoot.append((page, "shared"))
        else:
            found.left_out.append({"page": page.name, "why": "over the sample cap"})
    return found


def _missing_why(asked: str, pages: dict[str, Page], *, name: str, site: str | None,
                 base_url: str, status: Callable[[str], int | None]) -> str | None:
    """Why the named page `asked` is missing, None when it is a page to shoot."""
    module, has_path, path = asked.partition(":")
    if module != name:
        return f"not a page of this site: its pages are named {name}:<path>"
    where = "the site's folder" if site in (None, ".") else f"{site}/"
    if site is not None:
        if has_path and path == ROOT_PAGE:
            return f"not a page name of this site: the root {ROOT_PAGE} is named {name}"
        if asked in pages:
            return None
        if not has_path:
            return f"no {ROOT_PAGE} under {where}"
        return f"no such file under {where}"
    if asked not in pages:
        pages[asked] = Page(asked, path if has_path else "")
    answered = status(base_url + pages[asked].url_path)
    if answered is not None and answered >= 400:
        del pages[asked]
        return f"the server answered {answered}"
    return None


# -- serving ---------------------------------------------------------------------------

class _Handler(SimpleHTTPRequestHandler):
    """The static site's handler: files from its folder with the types of `TYPES`, a
    folder with no `index.html` answers 404, and each request is a line of output."""

    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, **TYPES}

    def list_directory(self, path: Any) -> None:  # noqa: MX3 -- http.server's hook
        self.send_error(404, "no index.html in this folder")
        return None

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 -- http.server's hook
        print(f"shots: served {format % args}", flush=True)


@contextlib.contextmanager
def static_server(site_dir: Path) -> Iterator[str]:
    """Serve `site_dir` on `127.0.0.1` at a port the system picks, from a thread, while
    the block runs; gives the origin's URL."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Handler, directory=str(site_dir)))
    thread = threading.Thread(target=server.serve_forever, name="moxi-ui-shots",
                              daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def loopback_origin(url: str) -> str:
    """The origin of the served site's `url`; refuses one that is not on the loopback."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or parts.hostname not in LOOPBACK_HOSTS:
        raise Refused(f"--serve-url {url} is not on the loopback (127.0.0.1, [::1] or "
                      "localhost): a remote site is not the commit being judged")
    return f"{parts.scheme}://{parts.netloc}"


def server_argv(words: Sequence[str], root: Path) -> tuple[list[str], str | None]:
    """The argv that starts the server's `words` in `root`, and on Windows the command
    line for a batch file: the first word found on `PATH` (with `PATHEXT` on Windows),
    or under `root` when it names a path. Raises `NoSet` when it is not found."""
    first = words[0]
    found = (str(root / first) if os.path.dirname(first) and not os.path.isabs(first)
             else first)
    found = shutil.which(found) or (found if os.path.isfile(found) else None)
    if found is None:
        hint = ("" if os.path.dirname(first) else
                f"; it is looked up on PATH, so a script under --root takes a path, such "
                f"as ./{first}")
        raise NoSet(f"the server's command {first} was not found{hint}")
    argv = [found, *words[1:]]
    if sys.platform == "win32" and found.lower().endswith((".cmd", ".bat")):
        argv = ["cmd.exe", "/d", "/s", "/c", '"' + subprocess.list2cmdline(argv) + '"']
        return argv, " ".join(argv)
    return argv, None


def _tail(log_fh: Any) -> str:
    """The last `TAIL_LINES` lines of the server's output, in the open file `log_fh`."""
    log_fh.seek(0)
    lines = log_fh.read().decode("utf-8", errors="replace").splitlines()
    return "\n".join(lines[-TAIL_LINES:])


@contextlib.contextmanager
def served(words: Sequence[str], root: Path, url: str, *, wait_s: float,
           status: Callable[[str], int | None] = status_of) -> Iterator[str]:
    """Start the project's server from `words` in `root`, wait until `url` answers, and
    end it with every process under it when the block ends; gives the origin. Refuses
    when something already answers at `url`; raises `NoSet` when the server exits first
    or never answers."""
    from moxi import proc

    origin = loopback_origin(url)
    if status(url) is not None:
        raise Refused(f"something already answers at {url}: the runner starts the site's "
                      "own server there, and shooting another program's pages is worse "
                      "than none")
    argv, line = server_argv(words, root)
    with tempfile.TemporaryFile() as log_fh:
        try:
            child = proc.spawn(argv, lifeline="watch", cwd=root, stdout=log_fh,
                               stderr=subprocess.STDOUT, windows_command=line)
        except OSError as exc:
            raise NoSet(f"the server could not start: {exc}") from exc
        started = proc.identity(child.pid)
        try:
            deadline = time.monotonic() + wait_s
            while status(url) is None:
                code = child.poll()
                if code is not None:
                    raise NoSet(f"the server exited ({code}) before it answered at {url}; "
                                f"its last lines:\n{_tail(log_fh)}")
                if time.monotonic() >= deadline:
                    raise NoSet(f"the server did not answer at {url} within {wait_s:g} s; "
                                f"its last lines:\n{_tail(log_fh)}")
                time.sleep(ASK_EVERY_S)
            yield origin
        finally:
            if started is not None:
                proc.end_tree(started)
            child.lifeline.close()
            with contextlib.suppress(subprocess.TimeoutExpired):
                child.wait(timeout=10)


# -- shooting --------------------------------------------------------------------------

def needs_extra() -> str | None:
    """What the verb says when the `testing` extra is not installed, None when it is."""
    if all(importlib.util.find_spec(one) is not None for one in EXTRA_MODULES):
        return None
    return NEEDS_EXTRA


@contextlib.contextmanager
def open_browser(browser: str, clock_at: float, *, fixed_text: bool = False) -> Iterator[Shoot]:
    """Playwright's headless `browser`, giving a `Shoot` that shoots each page in fresh
    contexts with the clock fixed at `clock_at`, and with `fixed_text` the page's times
    and lengths written in one form before each take; raises `NoSet` when it can't
    start."""
    from playwright.sync_api import Error, sync_playwright

    try:
        playwright = sync_playwright().start()
    except Error as exc:
        raise NoSet(f"Playwright could not start: {exc}") from exc
    try:
        try:
            launched = getattr(playwright, browser).launch(headless=True)
        except Error as exc:
            raise NoSet(f"{browser} could not start: {exc}\nInstall it with "
                        f"python -m playwright install {browser}") from exc
        try:
            yield partial(_shoot, launched, clock_at, fixed_text=fixed_text)
        finally:
            with contextlib.suppress(Error):
                launched.close()
    finally:
        with contextlib.suppress(Error):
            playwright.stop()


def _shoot(launched: Any, clock_at: float, url: str, *, stem: str, shots_dir: Path,
           widths: Sequence[int], dark_widths: Sequence[int], fixed_text: bool = False) -> Shot:
    """Shoot the page at `url` at each width and each dark width (see the module doc)."""
    from playwright.sync_api import Error

    from .testing.browser import FixedText, _settle, shoot_page, shot_height

    fixed = FixedText() if fixed_text else None

    kept: dict[str, str] = {}
    found = Shot()
    errors: list[str] = []
    runs = [(width, "light") for width in widths] + [(width, "dark") for width in dark_widths]
    for width, theme in runs:
        context = launched.new_context(
            viewport={"width": width, "height": shot_height(width)}, device_scale_factor=1,
            color_scheme=theme, service_workers="block")
        try:
            context.clock.set_fixed_time(clock_at)
            page = context.new_page()
            page.on("pageerror", lambda exc: errors.append(f"script error: {exc}"))
            try:
                answer = page.goto(url, wait_until="load", timeout=LOAD_MS)
                if answer is not None and answer.status >= 400:
                    errors.append(f"the server answered {answer.status}")
                page.evaluate("() => document.fonts.ready.then(() => true)")
                _settle(page)
            except Error as exc:
                errors.append(f"the page did not load: {str(exc).splitlines()[0]}")
            try:
                shots, clipped = shoot_page(page, stem=stem, theme=theme, shots_dir=shots_dir,
                                            kept=kept, again=False, fixed_text=fixed)
            except (Error, AssertionError) as exc:
                raise PageGone(str(exc).splitlines()[0] if str(exc) else repr(exc)) from exc
            found.shots += shots
            found.clipped += clipped
        finally:
            with contextlib.suppress(Error):
                context.close()
    if errors:
        found.error = "; ".join(dict.fromkeys(errors))
    return found


def shoot_all(shoot: Shoot, found: Plan, base_url: str, request: Request, out_dir: Path,
              *, name: str, say: Callable[[str], None]) -> list[dict]:
    """Shoot each page of `found` into `out_dir`; returns the index's pages. A page no
    picture can be taken of goes under `found.missing`."""
    from .testing.browser import shot_stem

    pages = []
    for page, why in found.shoot:
        stem = shot_stem(page.name)
        say(f"shots: {page.name} ({why})")
        try:
            shot = shoot(base_url + page.url_path, stem=stem, shots_dir=out_dir,
                         widths=request.widths, dark_widths=request.dark_widths)
        except PageGone as exc:
            found.missing.append({"page": page.name,
                                  "why": f"no picture could be taken: {exc}"})
            continue
        entry = {"page": page.name, "stem": stem, "module": name, "route": page.path,
                 "data": "fixture", "why": why, "shots": shot.shots, "clipped": shot.clipped}
        if shot.error:
            entry["error"] = shot.error
        pages.append(entry)
    return pages


def index_of(pages: list[dict], found: Plan, request: Request) -> dict:
    """The set's `index.json`, version 1."""
    return {"version": INDEX_VERSION, "round": request.round_name, "stage": request.stage,
            "head": request.head, "since": request.since, "at": request.shot_at,
            "widths": list(request.widths), "dark_widths": list(request.dark_widths),
            "pages": pages, "left_out": found.left_out, "missing": found.missing}


# -- the verb --------------------------------------------------------------------------

def _widths(text: str, option: str) -> tuple[int, ...]:
    try:
        widths = tuple(int(part) for part in text.split(",") if part.strip())
    except ValueError:
        raise Refused(f"{option} takes widths in CSS px, comma-joined") from None
    if any(width <= 0 for width in widths):
        raise Refused(f"{option} takes widths above 0")
    return widths


def parser(prog: str = "moxi ui shots") -> argparse.ArgumentParser:
    """The verb's options; the words after `--` start a served site's server."""
    shots = argparse.ArgumentParser(
        prog=prog, description="Shoot a project's pages, from its static site's files or "
                               "its own server, and write index.json for "
                               "`moxi rounds render`, with no code of the project's.")
    add = shots.add_argument
    add("--root", type=Path, default=Path("."), help="the checkout (default the current "
                                                     "directory)")
    add("--round", default="", dest="round_name", help="the round, given back in the index")
    add("--stage", default="", help="the stage, given back in the index")
    add("--head", default=None, help="the commit the run is at, given back in the index "
                                     "(default HEAD)")
    add("--since", required=True, help="the commit whose changes up to HEAD name the pages")
    add("--at", default="tip", choices=("tip", "base"), dest="shot_at",
        help="where the set is shot, given back in the index")
    add("--out", type=Path, required=True, help="the set's folder: the PNGs and index.json")
    add("--widths", default="390,1280,1440,1920", help="the widths, CSS px, comma-joined")
    add("--dark-widths", default="1280", help="the widths also shot dark, comma-joined; "
                                              "empty for none")
    add("--pages", default="", help="pages always shot, comma-joined page names")
    add("--max-pages", type=int, default=6, help="the cap on the sample")
    add("--site", default=None, help="static mode: the folder under --root whose files are "
                                     "served (default .)")
    add("--serve-url", default=None, help="served mode: the loopback URL the server started "
                                          "by the words after -- answers at")
    add("--routes", default=None, help="served mode: the routes, comma-joined (default /)")
    add("--serve-wait-s", type=float, default=120.0, help="served mode: how long the server "
                                                         "has to answer")
    add("--name", default=DEFAULT_NAME, help="the module part of every page name")
    add("--browser", default="chromium", choices=BROWSERS, help="the browser to shoot in")
    add("--fixed-text", action="store_true",
        help="write each time of day and length on a page in one fixed form before each "
             "shot, so two runs of one commit draw the same text; for pages where no time "
             "or length is the content")
    return shots


def _split(argv: Sequence[str]) -> tuple[list[str], list[str]]:
    argv = list(argv)
    if "--" in argv:
        at = argv.index("--")
        return argv[:at], argv[at + 1:]
    return argv, []


def _site_of(root: Path, site: str) -> str:
    """`site` as a POSIX path relative to `root` (`.` for the root); refuses one that is
    not a folder under it."""
    site_dir = (root / site).resolve()
    try:
        rel = site_dir.relative_to(root)
    except ValueError:
        raise Refused(f"--site {site} is outside --root {root}") from None
    if not site_dir.is_dir():
        raise Refused(f"--site {site} is no folder under {root}")
    return rel.as_posix() or "."


def run(argv: Sequence[str], *, open_browser_: OpenBrowser = open_browser,
        say: Callable[[str], None] = print) -> int:
    """`moxi ui shots` with `argv`: shoot, write the index, and return the exit code."""
    own, words = _split(argv)
    args = parser().parse_args(own)
    try:
        lack = needs_extra()
        if lack is not None:
            raise Refused(lack)
        if args.site is not None and args.serve_url is not None:
            raise Refused("--site and --serve-url exclude each other: give one")
        if args.serve_url is None and (words or args.routes is not None):
            raise Refused("a server's command after -- and --routes need --serve-url")
        if args.serve_url is not None and not words:
            raise Refused("--serve-url needs the words that start the server, after --")
        if not NAME_PATTERN.fullmatch(args.name):
            raise Refused(f"--name {args.name!r} is no module name: letters, digits, "
                          "'.', '_' and '-', starting with a letter or digit")
        root = args.root.resolve()
        widths = _widths(args.widths, "--widths")
        if not widths:
            raise Refused("--widths names no width")
        if args.max_pages < 0:
            raise Refused("--max-pages takes 0 or more")
        site = _site_of(root, args.site or ".") if args.serve_url is None else None
        if args.serve_url is not None:
            loopback_origin(args.serve_url)
        head = args.head or _git(root, "rev-parse", "HEAD").strip()
        request = Request(
            since=args.since, head=head, round_name=args.round_name, stage=args.stage,
            shot_at=args.shot_at, widths=widths,
            dark_widths=_widths(args.dark_widths, "--dark-widths"),
            pages=tuple(part.strip() for part in args.pages.split(",") if part.strip()),
            max_pages=args.max_pages)
        changed = changed_since(root, request.since)
        if site is not None:
            pages = static_pages(root, site, args.name)
            serving = static_server(root / site)
        else:
            pages = served_pages((args.routes or "/").split(","), args.name)
            serving = served(words, root, args.serve_url, wait_s=args.serve_wait_s)
        out_dir = args.out.resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        clock_at = time.time()
        with serving as base_url:
            found = plan(pages, changed, request, name=args.name, site=site,
                         base_url=base_url, root=root)
            with open_browser_(args.browser, clock_at, fixed_text=args.fixed_text) as shoot:
                shot = shoot_all(shoot, found, base_url, request, out_dir, name=args.name,
                                 say=say)
        from moxi.files import atomic_write

        try:
            atomic_write(out_dir / INDEX_FILE,
                         json.dumps(index_of(shot, found, request), indent=1) + "\n")
        except OSError as exc:
            raise NoSet(f"the index could not be written: {exc}") from exc
    except Refused as exc:
        print(f"moxi ui shots: {exc}", file=sys.stderr)
        return 2
    except (NoSet, OSError) as exc:
        print(f"moxi ui shots: {exc}", file=sys.stderr)
        return 1
    say(f"shots: {len(shot)} pages, {len(found.left_out)} left out, "
        f"{len(found.missing)} missing; {out_dir / INDEX_FILE}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """`moxi ui shots`, from `sys.argv` when `argv` is None."""
    return run(sys.argv[1:] if argv is None else argv)
