"""`moxi_ui.testing`: the pytest plugin a module's own tests use to run its pages in a real
shell and check its components against the component contract.

moxi-ui installs it as a `pytest11` plugin, so every pytest run in an environment that
holds moxi-ui loads it. Loading it imports only the standard library and pytest; the shell
and Playwright load only when a test uses one of its fixtures. Whenever a test imports
Playwright's sync API, with or without these fixtures, its `expect` takes `WAIT_MS` as its
default timeout. The browser fixtures need the `testing` extra (`moxi-ui[testing]`, which
brings Playwright); a browser is installed once with `playwright install chromium`.

A module whose `ui` is an optional extra uses these fixtures by name and never imports
`moxi_ui`. Every fixture is named `ui_*`:

`ui_shell` (module scope)
    A `TestShell`: a real shell in a process of its own, over this environment's installed
    modules, its files under a temporary home. Its options come from `ui_shell_options`.
`ui_shell_options` (module scope)
    The `ui_shell`'s options, `{}` by default. Override it in a test module or a
    `conftest.py` to give `site` (directories put on the shell's `PYTHONPATH`, holding
    distributions a test installs), `child_args` (for every page server the shell starts,
    such as `["--idle-s", "0.5"]`), `leave_out` (installed modules the shell's snapshot
    leaves out, such as `["cache"]`, and as `<module>[<extra>]` extras that read not
    installed, such as `"ui[gateway]"`), `failed_for` (the seconds a page server's failed
    start answers with its failure, 10 unless given, for a test that waits out several),
    `checks` (True lets the shell run the doctor for its kept run, which a test shell
    otherwise never starts), `kept` (a doctor run written to the shell's `checks.json`
    before it starts, `{"rows": [...], "at": ..., "error": ...}`, `at` now unless given),
    `port` (the port it binds, 0 for one the system picks) or `env` (variables added to
    the shell's environment, which its page servers inherit, such as
    `{"GIT_CONFIG_NOSYSTEM": "1"}`; not one that keeps the shell under its home). No
    setting or variable reaches these.
`ui_shells` (module scope)
    `ui_shells(**options)` starts one more test shell with those options. A shell a test
    or a function-scoped fixture starts reads the test's `MOXI_ANCHOR_HOME` and stops
    after the test's browser contexts close. A shell started during setup of a wider
    fixture has its anchor under its own home and stops at module teardown.
    The factory also takes `home`, the directory the shell keeps its
    files in (a new one under pytest's temp root unless given): a test whose own sockets go
    under the shell's runtime root gives a short one, since pytest's root can make a
    socket's path too long. A test that gives `home` removes it after stopping the shell.
`ui_browser` (session scope)
    The Playwright browser, headless: Chromium, or the one `--ui-browser` names
    (`chromium`, `firefox` or `webkit`). One per pytest process, so under pytest-xdist
    each worker has its own. Tests that use no browser fixture, `asyncio.run()` among
    them, run beside browser tests in one run; `ui_times` counts as a browser fixture
    there, since it opens its context while the test runs.
`ui_contexts`
    `ui_contexts(shell=None, *, sign_in=True, **context_args)` opens a fresh browser
    context on `shell` (`ui_shell` by default), its waits `WAIT_MS`, signed in with its
    first page on the shell's document at `LANDING_PATH` (`/m/ui/blank`). That page places
    no module's component, so no module's page server starts until a test opens something
    of that module; a test that reads Home opens `/m/ui/` itself. A shell is signed in
    once without opening a page, so the sign-in starts no page server; each context after
    that starts from the cookie and key that sign-in stored, and a fresh sign-in replaces
    them once the shell refuses them. A trace is kept
    for a failed test, in `--ui-traces` (`<pytest's temp root>/ui-traces` by default). A
    relative `--ui-traces` is taken from the directory pytest started in, and the plugin
    makes that directory when the run starts, before any test is fenced in, so it may lie
    outside every test's tmp (a directory in the repository, as CI keeps them).
    Each context closes when the test ends.
`ui_context`, `ui_page`
    One `ui_contexts()` context, and its first page, signed in on `ui_shell` at
    `LANDING_PATH`.
`ui_days` (module scope)
    A `moxi_ui.testing.days.Days`: dates `days_ago` days before one today, the module's
    anchor, read the first time it is asked and past midnight when that was close: within
    what the test's pytest-timeout bound leaves after half a minute for the test, and
    within two minutes at most (`days.margin_for`). `ui_days.noon(2)` seeds a fixture's
    data and `ui_days.key(2)` names the day the page groups it under, and the two agree
    even when the run crosses midnight. `ui_days.wait_out_midnight()` waits out a midnight
    as close, for steps of a test that must fall on one date.
`ui_times`
    A `moxi_ui.testing.times.TimeArrangement`, given in turn as each of the two
    arrangements a page's times are tested in, so a test that takes it runs twice: the
    shell's root at `Asia/Kolkata` and `12-hour` with the browser's own zone
    `America/St_Johns` and locale `en-GB`, then the root at `24-hour` with the locale
    `en-US`. `ui_times.context(shell=None, **context_args)` sets the shell's core
    `time.zone` and `time.clock` and opens a `ui_contexts` context in the browser's zone and
    locale; `ui_times.check(page_or_locator)` refuses a time in its text, through open
    shadow roots, that the formatter didn't write under the root's clock. A test checks
    after each drawing it makes, and checks at least one drawn time by its exact text in
    `ui_times.zone`, which a time in the browser's zone fails. A test that opens a context
    through it takes `ui_contexts` as well, so the browser starts as the test is set up,
    before the test kit moves the test's home.
`ui_component_check`
    `check(page, module, name, attrs=None, *, tokens=("accent",), allow=(), keep=False,
    token_ms=TOKEN_MS)`: the contract check on one component (see
    `moxi_ui.testing.browser.check_component`). The shell places it, it renders into an
    open shadow root, adds no style sheet to the document, takes each of `tokens` as a
    colour (waiting up to `token_ms`, 20 s by default, for a part drawn from data), and
    requests only under `/m/<module>/`.
`ui_width_check`
    `check(page, *, module=None, name="page", attrs=None, route="", width=360, height=800,
    allow_desk_line=False)`: the document has no horizontal scroll at 360 CSS px, with
    the module's panel open or its component placed (see `moxi_ui.testing.browser.check_width`).
`ui_clip_check`
    `check(page, *, module=None, route="", widths=CLIP_WIDTHS, height=900,
    toggle_band=True, ellipsis_share=ELLIPSIS_SHARE, allow_desk_line=False)`: no text or
    control is cut off by the layout at 1280, 1440, 1920 and 390 CSS px, with the shell's
    band of pages hidden, shown, hidden again and shown again; a deliberate overlay covering
    content is no cut (see `moxi_ui.testing.browser.check_clipped`).
`ui_render`
    `render(page, *, module, route="", allow_desk_line=False, fixed_text=False, clock_at=None)`:
    a render test's look at `module`'s page at `route`, named `<module>` or
    `<module>:<route>`, in a test marked `render` (a test that takes it unmarked fails).
    `page` is a page a `ui_contexts` context opened, over the data the test seeded. Pass
    `allow_desk_line=True` to render the shell's desk line when it stands in for the
    module's page. Without `--ui-shots` it runs the clipped-text check on it
    (`check_clipped`) and returns what that read. With `--ui-shots DIR` it shoots the
    page instead, unless `--ui-shot-pages` names others, when the test is skipped. For
    each of `--ui-shot-widths` (390, 1280, 1440 and 1920 unless given) it opens a context
    on the page's shell at device pixel ratio 1, its viewport `shot_height` high (844
    below 768 px, 900 below 1920, else 1080), with the page's clock fixed (`Date`) at
    `clock_at` (seconds since the epoch), else at the second the call began, before the
    shell document that hosts the shot loads; a test whose page draws where its seeded
    times fall seeds them from the time it gives as `clock_at`. It opens
    the page through `navigate()` and shoots it with the shell's band shown, hidden and
    shown again, each top down in at most 3 viewport-high tiles. For each of
    `--ui-shot-dark-widths` (1280 unless given;
    empty for none) it does the same in a context with the dark colour scheme, band shown
    and hidden. Each shot needs two consecutive takes with identical PNG bytes, settling
    the page before each take. With `fixed_text=True` it then writes the page's times
    of day, its lengths and pytest's temp root in one fixed form
    (`moxi_ui.testing.browser.FixedText`), so two runs of one commit draw the same text;
    without it the page is shot as it draws, for a page whose time or length is its
    content. Moxi's own render tests pass it. Four takes without a match fail the test without
    publishing the page's pictures. A shot equal to one already kept is listed as
    `same_as`. It records what the clipped-text check finds at each shot
    (`read_clipped`) without failing the test. The PNGs, named from `shot_stem`, and
    the page's record, `<stem>.json`
    (`page`, `stem`, `module`, `route`, `data` (`fixture`), `test`, `clock_at`, `shots`
    and `clipped`, as `index.json` holds a page), go into a folder under pytest's temp
    root, and into `DIR` once the test's teardown is over, outside its fence, the record
    last; a page whose record `DIR` already holds fails the test or its teardown. Returns
    the record.
`ui_press`
    `press(locator, *, wait_ms=WAIT_MS, **click_args)`: clicks `locator` once it is
    visible and no read that decides its page's layout is out, which `client.js` marks
    on the page root as `data-reading="<n>"` (see `moxi_ui.testing.browser.press`). A
    test presses through it, so a late answer never moves a control under the click. A
    page that doesn't settle within `wait_ms` fails the press with the mark's count.

The fixtures' own calls to Playwright that take no timeout of their own (a context opened
or closed, a trace started or stopped, the browser closed) each end within `CALL_S`, 60 s.
Past it the fixture ends the processes `ui_browser` started, Playwright's driver and the
browser under it, and the call fails saying which call it was; so a browser that stops
answering fails a test's teardown rather than holding the run. Every later call to that
browser fails the same way. A call that returns all the same once its processes are ended
(`browser.close` and `playwright.stop` do) leaves one `BoundWarning` naming the call and
the bound, which the run's warnings summary shows, even under `-W error`; it fails
nothing. A call a test makes itself is bounded by the test's own
timeout (pytest-timeout's `method="thread"` ends even a call that waits on such a
browser).

A page's first load is the kit's opening of the shell's document, from the navigation
that reaches it to the end of the waits the kit runs on it: a signed-in context's first
page, `TestShell.sign_in`, and a phone's arrival in `phone.pair_page` (the worker's
takeover, where it has one, then the panel). On Windows, when a wait of a first load fails
after one of its requests failed with `net::ERR_NO_BUFFER_SPACE` (Windows refused the
connect for want of buffer space), the kit loads the page once more and runs those waits
again from their start, once, and leaves a `LoadAgainWarning` naming the test and the URL
refused, which the run's warnings summary shows, even under `-W error`. Any other failure,
any other system, a refusal in a load whose waits passed, and a second refusal fail as
they would.

A browser that has gone (it crashed, or something outside the run ended it) is launched
again, with Playwright, before the next test that takes `ui_browser`, so one engine's
death fails only the tests it ran under. Playwright's driver can close its whole
connection when the browser goes during a call, which would fail every later call. Gone
means Playwright reads the browser disconnected, or every process Playwright's driver
started for it has exited: Playwright's sync API marks a browser disconnected only while
a call runs, so a browser that dies after a test's last call still reads connected. A
browser the fixtures ended at `CALL_S` is not launched again.

A module's browser test, for example:

    import pytest

    pytestmark = pytest.mark.browser

    def test_the_chip_keeps_the_contract(ui_page, ui_component_check):
        ui_component_check(ui_page, "cache", "chip", {"session": "s1"}, tokens=("accent", "warn"))

    def test_the_page_fits_a_phone(ui_page, ui_width_check):
        ui_width_check(ui_page, module="cache")

A test that reads back what its page copied readies its context with
`moxi_ui.testing.browser.ready_copying(context)` and reads the text with
`moxi_ui.testing.browser.copied(page)`: the clipboard on Chromium, and elsewhere the text
the page passed to `navigator.clipboard.writeText`, since Firefox refuses a
`clipboard-read` grant and WebKit a `clipboard-write` one.

Without a browser, `ui_shell.session()` is a signed-in session over plain HTTP (one
sign-in, reused by every call while the shell honours it), and
`ui_shell.servers()` and `ui_shell.kill(module)` reach the page servers the shell runs.

A test that runs past a pytest-timeout bound of `method="thread"` in a pytest-xdist worker
ends that whole worker. pytest-timeout writes the test's stacks to the worker's terminal,
which never reaches the run's output there, so the plugin writes them to the worker's
standard error first, which does, under a line naming the test and its bound. Then
pytest-timeout ends the worker as before; the bound and the ending don't change. Under a
debugger it does neither, as pytest-timeout doesn't. A pytest-timeout without the
is_debugging() and timeout_timer(item, settings) this hands over to keeps the bound
with its own timer, and the plugin says so once per process in a warning.
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import json
import os
import re
import shutil
import sys
import threading
import time
import traceback
import warnings
import weakref
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import pytest

if TYPE_CHECKING:
    from .shell import TestShell

#: Milliseconds a browser action or wait may take before it fails: every context's default
#: timeout and that of Playwright's sync `expect`. It bounds a wait for what must happen,
#: so it is long: a passing wait returns as soon as its state holds.
WAIT_MS = 20000
#: `WAIT_MS` in seconds, for a wait on the page through a helper that takes seconds.
WAIT_S = WAIT_MS / 1000
#: Seconds one of the fixtures' own calls to Playwright that takes no timeout of its own
#: may take: past it the fixture ends the browser's processes and the call fails.
CALL_S = 60.0
#: The path a signed-in context's first page opens at: the shell's document with ui's own
#: panel, which has no view there and places no module's component, so it starts no page
#: server. A test that reads Home opens `/m/ui/` itself.
LANDING_PATH = "/m/ui/blank"

#: The widths, in CSS px, `ui_render` shoots a page at unless `--ui-shot-widths` names
#: others.
SHOT_WIDTHS = (390, 1280, 1440, 1920)
#: The widths it also shoots a page at in the dark colour scheme, unless
#: `--ui-shot-dark-widths` names others.
DARK_WIDTHS = (1280,)


#: The failure text of a request Windows refused at connect for want of buffer space
#: (WSAENOBUFS): the one failure for which the kit loads a page's first load once more.
NO_BUFFER_SPACE = "net::ERR_NO_BUFFER_SPACE"


class BoundWarning(UserWarning):
    """One of the fixtures' calls to Playwright ran past `CALL_S`: the fixture ended the
    browser's processes, and the call then returned, so nothing failed. Or a browser had
    gone and ending its Playwright failed before both were launched again."""


class LoadAgainWarning(UserWarning):
    """On Windows a request of a page's first load failed with `NO_BUFFER_SPACE`, a wait of
    that load then failed, and the kit loaded the page once more."""


#: The module whose `expect` takes `WAIT_MS`.
_SYNC_API = "playwright.sync_api"

_REPORTS = pytest.StashKey[dict[str, Any]]()
#: The shells started for a test, kept through its teardown report.
_TEST_SHELLS = pytest.StashKey[list["TestShell"]]()
#: The item whose setup, call or teardown is running in this pytest process.
_active_item: pytest.Item | None = None
#: The `--ui-traces` directory this run was given, made when the run started.
_TRACES_DIR = pytest.StashKey[Path]()
#: The `--ui-shots` directory this run was given, made when the run started.
_SHOTS_DIR = pytest.StashKey[Path]()
#: The run's `--ui-shot-pages`, `--ui-shot-widths` and `--ui-shot-dark-widths`, read.
_SHOT_PAGES = pytest.StashKey[frozenset[str]]()
_SHOT_WIDTHS = pytest.StashKey[tuple[int, ...]]()
_DARK_WIDTHS = pytest.StashKey[tuple[int, ...]]()
#: The folders under pytest's temp root a test's `ui_render` calls shot into, each with
#: the page's stem, to move into the `--ui-shots` directory after its teardown.
_STAGED = pytest.StashKey[list[tuple[Path, str]]]()
#: The shell each `ui_contexts` context was opened on.
_SHELL_OF: weakref.WeakKeyDictionary[Any, Any] = weakref.WeakKeyDictionary()
#: The processes `ui_browser` started, while it holds a browser.
_DRIVER = pytest.StashKey["_Driver"]()
#: Each test shell's stored sign-in: the browser state (cookie and key) one sign-in left.
_SIGNED_IN: weakref.WeakKeyDictionary[Any, dict[str, Any]] = weakref.WeakKeyDictionary()
KEY_ITEM = "moxi-ui-key"
#: Playwright's event loop while `ui_browser` holds a browser. Between its calls,
#: Playwright's sync API marks that loop as this thread's running loop, and then
#: `asyncio.run()` refuses to start; so a test that uses no browser fixture runs with the
#: mark taken off, and a browser and asyncio tests can share one pytest run.
_playwright_loop: asyncio.AbstractEventLoop | None = None
#: The fixtures that count as a test's browser for that mark: `ui_browser`, and
#: `ui_times`, which opens its context on `ui_browser` while the test runs.
_BROWSER_FIXTURES = frozenset({"ui_browser", "ui_times"})


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("moxi-ui", "moxi_ui.testing")
    group.addoption("--ui-browser", default="chromium", choices=("chromium", "firefox", "webkit"),
                    help="the browser moxi_ui.testing's browser fixtures run (default chromium)")
    group.addoption("--ui-traces", default=None, metavar="DIR",
                    help="where a failed browser test's Playwright trace goes (default "
                         "<pytest's temp root>/ui-traces)")
    group.addoption("--ui-shots", default=None, metavar="DIR",
                    help="where ui_render puts the shots of each render test's page; "
                         "with it a render test shoots its page rather than checking it")
    group.addoption("--ui-shot-pages", default="", metavar="LIST",
                    help="the pages to shoot, comma-joined, each <module> or "
                         "<module>:<route>; a render test of another page is skipped "
                         "(default every render test's page)")
    group.addoption("--ui-shot-widths", default=",".join(map(str, SHOT_WIDTHS)),
                    metavar="LIST", help="the widths to shoot at, in CSS px, comma-joined "
                                         "(default %(default)s)")
    group.addoption("--ui-shot-dark-widths", default=",".join(map(str, DARK_WIDTHS)),
                    metavar="LIST", help="the widths also shot in the dark colour scheme, "
                                         "comma-joined; empty for none (default %(default)s)")


class _ExpectWaits:
    """An import finder that gives Playwright's sync `expect` the default timeout
    `WAIT_MS` as `playwright.sync_api` is imported, so the plugin sets it without importing
    Playwright itself. It finds that one module through the other finders."""

    def find_spec(self, fullname: str, path: Any, target: Any = None) -> Any:
        if fullname != _SYNC_API:
            return None
        for finder in sys.meta_path:
            find = getattr(finder, "find_spec", None)
            if finder is self or find is None:
                continue
            spec = find(fullname, path, target)
            if spec is not None:
                if spec.loader is not None:
                    spec.loader = _ExpectWaitsLoader(spec.loader)
                return spec
        return None


class _ExpectWaitsLoader:
    """`playwright.sync_api`'s own loader, which then sets its `expect`'s timeout."""

    def __init__(self, loader: Any) -> None:
        self._loader = loader

    def __getattr__(self, name: str) -> Any:
        return getattr(self._loader, name)

    def create_module(self, spec: Any) -> Any:
        return self._loader.create_module(spec)

    def exec_module(self, module: Any) -> None:
        self._loader.exec_module(module)
        module.expect.set_options(timeout=WAIT_MS)


_EXPECT_WAITS = _ExpectWaits()


def _widths(config: pytest.Config, option: str) -> tuple[int, ...]:
    """The widths a comma-joined option gives, each a whole number of CSS px above 0."""
    given = [part.strip() for part in config.getoption(option).split(",") if part.strip()]
    if not all(part.isdigit() and int(part) > 0 for part in given):
        raise pytest.UsageError(f"{option} takes widths in CSS px, comma-joined, each a "
                                f"whole number above 0: {config.getoption(option)!r}")
    return tuple(int(part) for part in given)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "render: a render test, whose page ui_render checks, "
                                       "or shoots with --ui-shots")
    given = config.getoption("--ui-traces")
    if given:
        traces_dir = config.invocation_params.dir / given
        traces_dir.mkdir(parents=True, exist_ok=True)
        config.stash[_TRACES_DIR] = traces_dir
    shots = config.getoption("--ui-shots")
    if shots:
        shots_dir = config.invocation_params.dir / shots
        shots_dir.mkdir(parents=True, exist_ok=True)
        config.stash[_SHOTS_DIR] = shots_dir
    config.stash[_SHOT_PAGES] = frozenset(
        part.strip() for part in config.getoption("--ui-shot-pages").split(",") if part.strip())
    config.stash[_SHOT_WIDTHS] = _widths(config, "--ui-shot-widths")
    if not config.stash[_SHOT_WIDTHS]:
        raise pytest.UsageError("--ui-shot-widths names no width")
    config.stash[_DARK_WIDTHS] = _widths(config, "--ui-shot-dark-widths")
    sync_api = sys.modules.get(_SYNC_API)
    if sync_api is not None:
        sync_api.expect.set_options(timeout=WAIT_MS)
    elif _EXPECT_WAITS not in sys.meta_path:
        sys.meta_path.insert(0, _EXPECT_WAITS)


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo) -> Iterator[Any]:
    report = yield
    reports = item.stash.setdefault(_REPORTS, {})
    reports[report.when] = report
    if report.when == "teardown" and _TEST_SHELLS in item.stash:
        shells = item.stash[_TEST_SHELLS]
        del item.stash[_TEST_SHELLS]
        if any(one.failed for one in reports.values()):
            for number, shell in enumerate(shells, 1):
                if lines := shell.stderr()[-40:]:
                    report.sections.append((f"Captured stderr from shell {number} teardown",
                                            "\n".join(lines)))
    return report


def _without_playwright_loop(item: pytest.Item) -> Iterator[None]:
    if _playwright_loop is None or not _BROWSER_FIXTURES.isdisjoint(item.fixturenames):
        return (yield)
    if asyncio._get_running_loop() is _playwright_loop:
        asyncio._set_running_loop(None)
    try:
        return (yield)
    finally:
        if _playwright_loop is not None:
            asyncio._set_running_loop(_playwright_loop)


def _launch_again_if_gone(item: pytest.Item) -> None:
    """Tear down the session's `ui_browser` once its browser has gone (see the module
    doc), so that `item`, which takes it, launches Playwright and the browser again; one
    the fixtures ended at `CALL_S` stays. A teardown that fails (the old Playwright's pipe
    already closed) leaves a `BoundWarning` naming it."""
    fixturedefs = getattr(item, "_fixtureinfo", None)
    fixturedefs = fixturedefs and fixturedefs.name2fixturedefs.get("ui_browser")
    if not fixturedefs:
        return
    fixturedef = fixturedefs[-1]
    cached = fixturedef.cached_result
    driver = item.config.stash.get(_DRIVER, None)
    if cached is None or cached[2] is not None or driver is None or driver.ended is not None:
        return
    if cached[0].is_connected() and not driver.browser_gone():
        return
    try:
        fixturedef.finish(item._request)
    except Exception as exc:
        with warnings.catch_warnings():
            warnings.simplefilter("always", BoundWarning)
            warnings.warn(f"the browser had gone, and ending its Playwright failed: {exc}",
                          BoundWarning, stacklevel=2)


@pytest.hookimpl(tryfirst=True, optionalhook=True)
def pytest_timeout_set_timer(item: pytest.Item, settings: Any) -> bool | None:
    """In a pytest-xdist worker, a `method="thread"` bound writes the overrunning test's
    stacks to standard error before pytest-timeout's own ending (see the module doc). Any
    other bound is pytest-timeout's alone, and so is this one when pytest-timeout has no
    ending this can hand over to. Every bound is noted first, for the margin a wait out of
    midnight takes in this test (`moxi_ui.testing.days.margin_for`)."""
    from .days import note_bound

    note_bound(settings.timeout)
    if settings.method != "thread" or not hasattr(item.config, "workerinput"):
        return None
    ending = _pytest_timeouts_ending()
    if ending is None:
        return None
    timer = threading.Timer(settings.timeout, _overran, (item, settings, *ending))
    timer.name = f"moxi_ui.testing {item.nodeid}"
    timer.daemon = True

    def cancel() -> None:
        timer.cancel()
        timer.join()

    item.cancel_timeout = cancel  # pytest-timeout's own cancel hook calls it
    timer.start()
    return True


def pytest_runtest_logfinish(nodeid: str, location: tuple[str, int | None, str]) -> None:
    """The test has ended: the next one's bound is its own, or none."""
    from .days import note_bound

    note_bound(None)


#: Whether this process has said that pytest-timeout has no ending to hand over to.
_said_no_ending = False


def _pytest_timeouts_ending() -> tuple[Callable[[], bool], Callable[[Any, Any], None]] | None:
    """pytest-timeout's is_debugging() and the timeout_timer(item, settings) that ends a
    thread-method overrun, or None, said once per process in a warning, when this
    pytest-timeout has no such pair; its own timer then keeps the bound."""
    global _said_no_ending
    try:
        # By name: pytest-timeout is optional here and not one of ui's dependencies.
        pytest_timeout = importlib.import_module("pytest_timeout")
        is_debugging = pytest_timeout.is_debugging
        timeout_timer = pytest_timeout.timeout_timer
        inspect.signature(timeout_timer).bind(None, None)
        inspect.signature(is_debugging).bind()
    except (AttributeError, ImportError, TypeError, ValueError) as exc:
        if not _said_no_ending:
            _said_no_ending = True
            with warnings.catch_warnings():
                warnings.simplefilter("always", UserWarning)
                warnings.warn("moxi_ui.testing: this pytest-timeout has no is_debugging() and "
                              f"timeout_timer(item, settings) to hand an overrun to ({exc}), "
                              "so its own timer keeps the thread bounds, and an overrun's "
                              "stacks go only to the worker's terminal", UserWarning,
                              stacklevel=2)
        return None
    return is_debugging, timeout_timer


def _overran(item: pytest.Item, settings: Any, is_debugging: Callable[[], bool],
             timeout_timer: Callable[[Any, Any], None]) -> None:
    """Write `item`'s threads' stacks to the worker's standard error, then hand the
    overrun to pytest-timeout's timeout_timer(), which ends the worker; under a debugger
    it does neither, as pytest-timeout doesn't. If the hand-over fails, the worker ends
    here."""
    if not getattr(settings, "disable_debugger_detection", False) and is_debugging():
        return
    try:
        capman = item.config.pluginmanager.getplugin("capturemanager")
        if capman is not None:
            capman.suspend_global_capture(in_=True)
        here = threading.get_ident()
        names = {one.ident: one.name for one in threading.enumerate()}
        lines = [f"\n+++ {item.nodeid} ran past its {settings.timeout:g} s bound; its worker "
                 "ends now. Its threads' stacks:\n"]
        for ident, frame in sys._current_frames().items():
            if ident != here:
                lines.append(f"~~~ {names.get(ident, '<unknown>')} ({ident}) ~~~\n")
                lines.extend(traceback.format_stack(frame))
        lines.append(f"+++ end of {item.nodeid}'s stacks\n")
        sys.stderr.write("".join(lines))
        sys.stderr.flush()
    finally:
        try:
            timeout_timer(item, settings)
        except BaseException:
            traceback.print_exc()
            sys.stderr.flush()
            os._exit(1)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None) -> Iterator[None]:
    global _active_item
    previous, _active_item = _active_item, item
    try:
        return (yield)
    finally:
        _active_item = previous


@pytest.hookimpl(wrapper=True)
def pytest_runtest_setup(item: pytest.Item) -> Iterator[None]:
    if "ui_browser" in item.fixturenames:
        _launch_again_if_gone(item)
    return (yield from _without_playwright_loop(item))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Iterator[None]:
    return (yield from _without_playwright_loop(item))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item: pytest.Item, nextitem: pytest.Item | None) -> Iterator[None]:
    try:
        returned = yield from _without_playwright_loop(item)
    finally:
        # Context finalizers save their traces and close before the shells stop.
        if shells := item.stash.get(_TEST_SHELLS, None):
            _stop_shells(shells)
    # The test's fixtures are torn down, its fence among them, so the shots can leave
    # pytest's temp root.
    staged = item.stash.get(_STAGED, [])
    if staged:
        _publish(item.config.stash[_SHOTS_DIR], staged)
    return returned


def _publish(shots_dir: Path, staged: list[tuple[Path, str]]) -> None:
    """Move each staged page's shots into `shots_dir`, then write its record there; raise
    `AssertionError` for a page whose record `shots_dir` already holds, moving none of
    its files."""
    from moxi.files import atomic_write

    taken = []
    for stage_dir, stem in staged:
        record = stage_dir / f"{stem}.json"
        if (shots_dir / record.name).exists():
            taken.append(stem)
            continue
        for shot in sorted(stage_dir.glob("*.png")):
            shutil.move(shot, shots_dir / shot.name)
        atomic_write(shots_dir / record.name, record.read_bytes())
    if taken:
        raise AssertionError("another render test already shot "
                             + ", ".join(taken) + f" into {shots_dir}")


@pytest.fixture(scope="module")
def ui_shell_options() -> dict[str, Any]:
    """The `ui_shell`'s options: `site`, `child_args` and `leave_out` (see the module
    doc). Override it to give them."""
    return {}


#: The scopes of the fixtures being set up in this process now, innermost last.
_SETTING_UP: list[str] = []


@pytest.hookimpl(wrapper=True)
def pytest_fixture_setup(fixturedef: Any, request: pytest.FixtureRequest) -> Iterator[Any]:
    _SETTING_UP.append(fixturedef.scope)
    try:
        return (yield)
    finally:
        _SETTING_UP.pop()


def _in_wider_fixture() -> bool:
    """Whether the innermost fixture being set up now has a scope wider than a test's."""
    return bool(_SETTING_UP) and _SETTING_UP[-1] != "function"


def _stop_shells(shells: list[TestShell]) -> None:
    """Stop every shell, newest first, even if one stop raises."""
    with ExitStack() as stops:
        for shell in shells:
            stops.callback(shell.stop)


@pytest.fixture(scope="module")
def ui_shells(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Callable[..., Any]]:
    """Start a test shell, stopped after its test's contexts or at module teardown
    when started during setup of a wider fixture."""
    from .shell import TestShell

    started: list[TestShell] = []

    def start(**options: Any) -> TestShell:
        home = options.pop("home", None)
        wider = _in_wider_fixture()
        options.setdefault("anchor_at_home", wider)
        shell = TestShell(tmp_path_factory.mktemp("ui-shell") if home is None else home,
                          **options)
        if wider or _active_item is None:
            started.append(shell)
        else:
            _active_item.stash.setdefault(_TEST_SHELLS, []).append(shell)
        return shell.start()

    try:
        yield start
    finally:
        _stop_shells(started)


@pytest.fixture(scope="module")
def ui_shell(ui_shells: Callable[..., Any], ui_shell_options: dict[str, Any]) -> Any:
    """A test shell over this environment's modules, with `ui_shell_options`."""
    return ui_shells(**ui_shell_options)


class _Driver:
    """The processes `ui_browser` started: Playwright's driver, and through it the browser.

    `call` runs one of the fixtures' calls to Playwright that takes no timeout of its own.
    Past `CALL_S` it kills those processes and every process under them, which closes the
    driver's pipe, so the call fails and so does every later one. It kills nothing else:
    psutil refuses a process whose id another process has taken since."""

    def __init__(self, processes: list[Any]) -> None:
        self.processes = processes
        #: The processes the driver started for the browser, once it has launched.
        self.browser: list[Any] = []
        #: The call that ran past `CALL_S`, once one has.
        self.ended: str | None = None

    def launched(self) -> None:
        """Note the processes the driver has started, the browser's."""
        import psutil

        for process in self.processes:
            try:
                self.browser += process.children()
            except psutil.Error:
                pass

    def browser_gone(self) -> bool:
        """Whether every process the driver started for the browser has exited; false
        when none was found."""
        return bool(self.browser) and all(_exited(found) for found in self.browser)

    def call(self, what: str, run: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """`run(*args, **kwargs)`, bounded at `CALL_S`. Past the bound a call that fails
        raises a `RuntimeError` naming the call; one that returns gives a `BoundWarning`.
        Either comes once `end` has returned, so the processes it killed have ended."""
        timer = threading.Timer(CALL_S, self.end, args=(what,))
        timer.daemon = True
        armed = self.ended is None
        if armed:
            timer.start()
        try:
            returned = run(*args, **kwargs)
        except Exception as exc:
            if self.ended is None:
                raise
            if armed:
                # The kill closed the driver's pipe, which failed the call while `end`
                # still waits for the processes to end.
                timer.join()
            raise RuntimeError(f"the browser stopped answering: {self.ended} took more than "
                               f"{CALL_S:g} s, so its processes were ended") from exc
        finally:
            timer.cancel()
        if armed and self.ended is not None:
            timer.join()
            # Recorded as a warning whatever the run's filters say: the bound has done its
            # work, and the test it ran in stands on its own outcome.
            with warnings.catch_warnings():
                warnings.simplefilter("always", BoundWarning)
                warnings.warn(f"the browser stopped answering: {self.ended} took more than "
                              f"{CALL_S:g} s, so its processes were ended and the call "
                              f"went on", BoundWarning, stacklevel=2)
        return returned

    def end(self, what: str) -> None:
        """Kill the processes and every process under them, and wait up to `WAIT_S` for
        them to end, so that on return they have ended on every system (Windows ends a
        killed process a moment after the kill); `what` is the call that ran past
        `CALL_S`. A child of this process counts as ended once it has exited: its exit
        status is left for the code that started it (asyncio's child watcher, for
        Playwright's driver) to read."""
        import psutil

        self.ended = what
        doomed = []
        for process in self.processes:
            try:
                doomed += [*process.children(recursive=True), process]
            except psutil.Error:
                pass
        ours = {found.pid for found in psutil.Process().children()}
        for process in doomed:
            try:
                process.kill()
            except psutil.Error:
                pass
        deadline = time.monotonic() + WAIT_S
        # `wait_procs` reaps a child of this process, so it waits only for the others.
        psutil.wait_procs([found for found in doomed if found.pid not in ours], timeout=WAIT_S)
        mine = [found for found in doomed if found.pid in ours]
        while mine and time.monotonic() < deadline:
            mine = [found for found in mine if not _exited(found)]
            if mine:
                time.sleep(0.05)


def _exited(process: Any) -> bool:
    """Whether `process` has exited, read without reaping it: a zombie has."""
    import psutil

    try:
        return not process.is_running() or process.status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True


@pytest.fixture(scope="session")
def ui_browser(request: pytest.FixtureRequest) -> Iterator[Any]:
    """The Playwright browser, headless; one for the session, launched again once it has
    gone (see the module doc). Firefox or WebKit that can't start on this machine skips
    the browser tests with the reason; Chromium that can't is an error."""
    import psutil
    from playwright.sync_api import Error, sync_playwright

    global _playwright_loop
    name = request.config.getoption("--ui-browser")
    this = psutil.Process()
    before = set(this.children())
    playwright = sync_playwright().start()
    driver = _Driver([found for found in this.children() if found not in before])
    request.config.stash[_DRIVER] = driver
    _playwright_loop = asyncio._get_running_loop()
    try:
        try:
            launch_options = {"args": ["--disable-partial-raster"]} if name == "chromium" else {}
            browser = getattr(playwright, name).launch(**launch_options)
        except Error as exc:
            if name == "chromium":
                raise
            said = next((line.strip() for line in str(exc).splitlines()
                         if "error" in line.lower() and "launch" not in line.lower()),
                        str(exc).splitlines()[0])
            pytest.skip(f"{name} can't start on this machine: {said}")
        driver.launched()
        try:
            yield browser
        finally:
            # The last test's teardown may be one that runs with the loop's mark off.
            asyncio._set_running_loop(_playwright_loop)
            # A browser already ended, or found gone between tests, has nothing left to
            # close.
            if (driver.ended is None and browser.is_connected()
                    and not driver.browser_gone()):
                driver.call("closing the browser", browser.close)
    finally:
        # A dead dispatcher cannot resume and clear the loop mark left by its last call.
        # Playwright's stop drives that loop itself once the dispatcher is dead.
        if playwright._dispatcher_fiber.dead:
            asyncio._set_running_loop(None)
        try:
            driver.call("stopping Playwright", playwright.stop)
        finally:
            del request.config.stash[_DRIVER]
            _playwright_loop = None
            asyncio._set_running_loop(None)


@pytest.fixture
def ui_contexts(ui_browser: Any, request: pytest.FixtureRequest,
                tmp_path_factory: pytest.TempPathFactory) -> Iterator[Callable[..., Any]]:
    """A fresh browser context on `shell` (`ui_shell` by default), signed in unless
    `sign_in` is false. Its first page opens the shell's document at `LANDING_PATH`
    unless `open_landing` is false. The landing places no module's component. A test
    that reads Home opens `/m/ui/` itself. Closed when the test ends, its trace kept when
    the test failed.

    In Chromium, `ui_render` opens signed-in shot contexts with `open_landing=False`.
    Their first page is ready for a fixture to add routes and init scripts before
    the kit fixes its clock and opens the shell. A fixture may pass
    `open_landing=True` when its setup needs the loaded shell.

    When the fixture opens the landing and `context_args` names `color_scheme`, the page
    also takes it through `page.emulate_media`, which holds across later shell documents.
    In Firefox a context's scheme never reaches a document the shell serves, as
    each is sent with `Cross-Origin-Opener-Policy: same-origin`. Firefox drops it when
    the page moves to a document sent without that header (one a test routes itself), so
    the test calls `page.emulate_media(color_scheme=...)` again after that navigation, as
    `test_browser_borders.py` does for `/pair`. A page a test opens itself takes
    `page.emulate_media(color_scheme=...)` after its first navigation, as
    `test_browser_settings.py` does."""
    opened: list[Any] = []
    driver = request.config.stash[_DRIVER]

    def open_context(shell: Any = None, *, sign_in: bool = True, open_landing: bool = True,
                     **context_args: Any) -> Any:
        shell = shell if shell is not None else request.getfixturevalue("ui_shell")
        if sign_in:
            context_args.setdefault("storage_state", _stored_sign_in(shell))
        context = driver.call("opening a context", ui_browser.new_context, base_url=shell.url,
                              **context_args)
        context.set_default_timeout(WAIT_MS)
        _SHELL_OF[context] = shell
        driver.call("starting a trace", context.tracing.start, screenshots=True, snapshots=True)
        opened.append(context)
        if sign_in:
            page = driver.call("opening a page", context.new_page)
            if open_landing:
                _open_settled(page, LANDING_PATH)
                if "color_scheme" in context_args:
                    driver.call("setting the colour scheme", page.emulate_media,
                                color_scheme=context_args["color_scheme"])
        return context

    try:
        yield open_context
    finally:
        reports = request.node.stash.get(_REPORTS, {})
        failed = any(report.failed for report in reports.values())
        name = re.sub(r"[^A-Za-z0-9_.-]+", "-", request.node.nodeid).strip("-")
        for n, context in enumerate(opened):
            try:
                if failed:
                    # A test's fence refuses even a makedirs that would find the directory
                    # there, so it is called only for the default one, in pytest's temp root.
                    traces_dir = request.config.stash.get(_TRACES_DIR, None) \
                        or tmp_path_factory.getbasetemp() / "ui-traces"
                    if not traces_dir.is_dir():
                        os.makedirs(traces_dir, exist_ok=True)
                    driver.call("stopping a failed test's trace", context.tracing.stop,
                                path=str(traces_dir / f"{name}-{n}.zip"))
                else:
                    driver.call("stopping a trace", context.tracing.stop)
            finally:
                driver.call("closing a context", context.close)


def _load_again(failure: str, platform: str | None = None) -> bool:
    """Whether a page's first load, one of whose requests failed with `failure` and one of
    whose waits then failed, is loaded once more: only on Windows (`platform`, this
    system's `sys.platform` unless given), and only for `NO_BUFFER_SPACE`."""
    platform = sys.platform if platform is None else platform
    return platform == "win32" and NO_BUFFER_SPACE in failure


def _first_load(source: Any, first: Callable[[], None], again: Callable[[], None], *,
                reach: Callable[[], None] | None = None,
                begins: Callable[[Any], bool] | None = None) -> None:
    """Run a page's first load, `first`: the kit's opening of the shell's document and every
    wait the kit runs on it. `source`, the page or its context, is watched for failed
    requests from before the opening. When a wait of the opening fails after a request
    failed in a way `_load_again` takes, the kit records a `LoadAgainWarning` naming the
    test and the URL refused, and runs `again` once: the page loaded once more and the
    opening's waits run again from their start. What `again` comes to is the result. Any
    other failure, and a refusal in an opening whose waits all passed, change nothing.

    `reach`, run first and never again, takes the page to where its opening starts; a
    failure there fails as it is. With `begins`, a failed request counts only from the
    first request `begins` takes, that one included."""
    failed: list[tuple[str, str]] = []
    started = begins is None

    def on_request(request: Any) -> None:
        nonlocal started
        if not started and begins is not None and begins(request):
            started = True

    def on_failed(request: Any) -> None:
        if started:
            failed.append((request.url, request.failure or ""))

    if begins is not None:
        source.on("request", on_request)
    source.on("requestfailed", on_failed)
    try:
        if reach is not None:
            reach()
        try:
            first()
            return
        except Exception as exc:
            refused = next((url for url, failure in failed if _load_again(failure)), None)
            if refused is None:
                raise
            first_exc = exc
    finally:
        if begins is not None:
            source.remove_listener("request", on_request)
        source.remove_listener("requestfailed", on_failed)
    test = os.environ.get("PYTEST_CURRENT_TEST", "a test")
    with warnings.catch_warnings():
        warnings.simplefilter("always", LoadAgainWarning)
        warnings.warn(f"{test}: {refused} was refused with {NO_BUFFER_SPACE} during the "
                      "page's first load, so the page was loaded once more",
                      LoadAgainWarning, stacklevel=2)
    try:
        again()
    except Exception as exc:
        raise exc from first_exc


def _open_settled(page: Any, path: str) -> None:
    """Open the shell's document at `path`, and wait until ui's panel is placed and every
    request it began has finished, the push stream aside. A test that navigates at once
    would otherwise abort a script mid-load, and the document would log that it could not
    load. It is a first load (`_first_load`): loaded again, the page goes to `path` again
    and both waits run again."""

    def opening() -> None:
        pending: set[Any] = set()

        def begun(request: Any) -> None:
            if "/m/ui/api/push" not in request.url:
                pending.add(request)

        def on_ended(request: Any) -> None:
            pending.discard(request)

        page.on("request", begun)
        page.on("requestfinished", on_ended)
        page.on("requestfailed", on_ended)
        try:
            page.goto(path)
            page.locator("#moxi-panel > moxi-ui-page").wait_for(state="attached")
            quiet = 0
            for _ in range(WAIT_MS // 25):
                # The sync API hands over request events only inside a call to it.
                page.wait_for_timeout(25)
                quiet = quiet + 1 if not pending else 0
                if quiet >= 2:
                    break
        finally:
            page.remove_listener("request", begun)
            page.remove_listener("requestfinished", on_ended)
            page.remove_listener("requestfailed", on_ended)

    _first_load(page, opening, opening)


def _stored_sign_in(shell: Any) -> dict[str, Any]:
    """The browser state `shell`'s one sign-in stored: signed in without a page the first
    time, and again whenever the shell no longer takes the stored cookie and key (a test
    signed out, or the session expired)."""
    from moxi_ui.session import MAX_AGE

    from .shell import Session

    state = _SIGNED_IN.get(shell)
    if state is not None:
        cookie = "; ".join(f"{c['name']}={c['value']}" for c in state["cookies"])
        key = next((item["value"] for origin in state["origins"]
                    for item in origin["localStorage"] if item["name"] == KEY_ITEM), "")
        status, _ = Session(shell.port, cookie, key).get("/m/ui/api/modules")
        if status == 200:
            return state
    session = Session.sign_in(shell.port, shell.ticket())
    name, _, value = session.cookie.partition("=")
    host = urlsplit(shell.url).hostname
    if host is None:
        raise ValueError(f"the test shell has no host: {shell.url}")
    state = {
        "cookies": [{
            "name": name,
            "value": value,
            "domain": host,
            "path": "/",
            "expires": time.time() + MAX_AGE,
            "httpOnly": True,
            "secure": False,
            "sameSite": "Strict",
        }],
        "origins": [{
            "origin": shell.url,
            "localStorage": [{"name": KEY_ITEM, "value": session.key}],
        }],
    }
    _SIGNED_IN[shell] = state
    return state


def _another_modules(url: str) -> bool:
    """Whether `url` asks for a module's `/m/<module>/` other than ui's own."""
    found = re.match(r"/m/([^/]+)/", urlsplit(url).path)
    return found is not None and found.group(1) != "ui"


@pytest.fixture
def ui_context(ui_contexts: Callable[..., Any]) -> Any:
    """A fresh browser context signed in on `ui_shell`."""
    return ui_contexts()


@pytest.fixture
def ui_page(ui_context: Any) -> Any:
    """`ui_context`'s first page, on the shell's document at `LANDING_PATH`."""
    return ui_context.pages[0]


@pytest.fixture(scope="module")
def ui_days() -> Any:
    """The module's `Days`, one anchored today (`moxi_ui.testing.days`)."""
    from .days import Days

    return Days()


@pytest.fixture(params=["12-hour", "24-hour"])
def ui_times(request: pytest.FixtureRequest) -> Any:
    """One of the two arrangements a page's times are tested in (`moxi_ui.testing.times`),
    by the root's clock; a test that takes it runs in each."""
    from .times import TimeArrangement

    def open_context(shell: Any, arrangement: TimeArrangement, **context_args: Any) -> Any:
        shell = shell if shell is not None else request.getfixturevalue("ui_shell")
        arrangement.apply(shell)
        return request.getfixturevalue("ui_contexts")(
            shell, **{**arrangement.context_args, **context_args})

    return TimeArrangement(request.param, open_context)


@pytest.fixture
def ui_component_check() -> Callable[..., Any]:
    """The contract check on one component (`browser.check_component`)."""
    from .browser import check_component

    return check_component


@pytest.fixture
def ui_press() -> Callable[..., Any]:
    """The click that waits for the page to settle first (`browser.press`)."""
    from .browser import press

    return press


@pytest.fixture
def ui_width_check() -> Callable[..., Any]:
    """The 360 px width check (`browser.check_width`)."""
    from .browser import check_width

    return check_width


@pytest.fixture
def ui_clip_check() -> Callable[..., Any]:
    """The clipped-text check (`browser.check_clipped`)."""
    from .browser import check_clipped

    return check_clipped


@pytest.fixture
def ui_render(request: pytest.FixtureRequest,
              tmp_path_factory: pytest.TempPathFactory) -> Callable[..., Any]:
    """A render test's look at a page: the clipped-text check, or its shots with
    `--ui-shots` (see the module doc)."""
    from .browser import check_clipped

    config = request.config

    def render(page: Any, *, module: str, route: str = "", allow_desk_line: bool = False,
               fixed_text: bool = False, clock_at: float | None = None) -> Any:
        if request.node.get_closest_marker("render") is None:
            raise AssertionError("a test that takes ui_render is marked render "
                                 "(pytest.mark.render), so a shot run finds it")
        shots_dir = config.stash.get(_SHOTS_DIR, None)
        if shots_dir is None:
            return check_clipped(page, module=module, route=route, allow_desk_line=allow_desk_line)
        name = f"{module}:{route}" if route else module
        pages = config.stash[_SHOT_PAGES]
        if pages and name not in pages:
            pytest.skip(f"{name} is not among --ui-shot-pages")
        shell = _SHELL_OF.get(page.context)
        if shell is None:
            raise AssertionError("ui_render takes a page a ui_contexts context opened")
        return _shoot(request, tmp_path_factory, shell, shots_dir, name, module, route,
                      allow_desk_line=allow_desk_line, fixed_text=fixed_text,
                      clock_at=clock_at)

    return render


def _shoot(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory,
           shell: Any, shots_dir: Path, name: str, module: str, route: str, *,
           allow_desk_line: bool, fixed_text: bool,
           clock_at: float | None) -> dict[str, Any]:
    """`ui_render`'s shots of the page `name` on `shell`, staged under pytest's temp root
    for `pytest_runtest_teardown` to move into `shots_dir`; returns its record."""
    from moxi.files import atomic_write

    from .browser import FixedText, _open_requested_page, settled, shoot_page, shot_height, shot_stem

    stem = shot_stem(name)
    staged = request.node.stash.setdefault(_STAGED, [])
    if (shots_dir / f"{stem}.json").exists() or any(s == stem for _, s in staged):
        raise AssertionError(f"another render test already shot {name} into {shots_dir}")
    stage_dir = tmp_path_factory.mktemp("ui-shots")
    open_context = request.getfixturevalue("ui_contexts")
    clock_at = int(time.time()) if clock_at is None else clock_at
    fixed = FixedText(temp_dirs=(str(tmp_path_factory.getbasetemp()),)) if fixed_text else None
    kept: dict[str, str] = {}
    shots: list[dict[str, Any]] = []
    clipped: list[dict[str, Any]] = []
    config = request.config
    runs = [(width, "light") for width in config.stash[_SHOT_WIDTHS]]
    runs += [(width, "dark") for width in config.stash[_DARK_WIDTHS]]
    # In Chromium the context's colour scheme holds through the first navigation.
    # Firefox needs a loaded shell document for the page's emulated scheme to take.
    open_landing = config.getoption("--ui-browser") != "chromium"
    for width, theme in runs:
        context = open_context(shell, viewport={"width": width, "height": shot_height(width)},
                               device_scale_factor=1, color_scheme=theme, open_landing=open_landing)
        context.clock.set_fixed_time(clock_at)
        page = context.pages[0]
        _open_settled(page, LANDING_PATH)
        _open_requested_page(page, module, route, allow_desk_line=allow_desk_line)
        settled(page)
        taken, found = shoot_page(page, stem=stem, theme=theme, shots_dir=stage_dir,
                                  kept=kept, again=theme == "light", require_stable=True,
                                  fixed_text=fixed)
        shots += taken
        clipped += found
    record = {"page": name, "stem": stem, "module": module, "route": route,
              "data": "fixture", "test": request.node.nodeid,
              "clock_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(clock_at)),
              "shots": shots, "clipped": clipped}
    atomic_write(stage_dir / f"{stem}.json", json.dumps(record, indent=1) + "\n")
    staged.append((stage_dir, stem))
    return record
