"""moxi_ui.testing: a page's first load refused on Windows with `net::ERR_NO_BUFFER_SPACE`
is loaded once more, and nothing else is.

Playwright can't fail a request with that error, so the decision's rows give it the
failure text and the system, the helper's rows drive it with requests of their own, and
the browser rows abort a request with the engine's own error, the decision taking that
one in its place."""

from __future__ import annotations

import warnings
from typing import Any

import pytest
from moxi_ui import testing as kit
from moxi_ui.session import SIGNIN_API
from moxi_ui.testing import LANDING_PATH, NO_BUFFER_SPACE, LoadAgainWarning
from moxi_ui.testing import phone as phone_kit
from moxi_ui.testing.phone import ORIGIN, PhoneBridge, gateway_shell, pair_page, watch_loads

IN_PAGE = pytest.mark.timeout(120, method="thread")
#: Milliseconds a browser row's waits take, so a first load that fails fails soon.
SHORT_MS = 3000
CLIENT_JS = "/m/ui/client.js"
PANEL = "#moxi-panel > moxi-ui-page"


class _Request:
    def __init__(self, url: str, failure: str | None = None) -> None:
        self.url = url
        self.failure = failure


class _Source:
    """A page or context to the helper: it hands each request event to its listeners."""

    def __init__(self) -> None:
        self.listeners: dict[str, list[Any]] = {}

    def on(self, event: str, listener: Any) -> None:
        self.listeners.setdefault(event, []).append(listener)

    def remove_listener(self, event: str, listener: Any) -> None:
        self.listeners[event].remove(listener)

    def begin(self, url: str) -> None:
        for listener in list(self.listeners.get("request", [])):
            listener(_Request(url))

    def fail(self, url: str, failure: str = NO_BUFFER_SPACE) -> None:
        self.begin(url)
        for listener in list(self.listeners.get("requestfailed", [])):
            listener(_Request(url, failure))


def _on(platform: str):
    """`_load_again` as it decides on `platform`."""
    decide = kit._load_again
    return lambda failure, _platform=None: decide(failure, platform)


def _loads_again(warned: list[warnings.WarningMessage]) -> list[str]:
    return [str(one.message) for one in warned if issubclass(one.category, LoadAgainWarning)]


@pytest.mark.parametrize(("failure", "platform", "again"), [
    (NO_BUFFER_SPACE, "win32", True),
    ("net::ERR_FAILED", "win32", False),
    ("net::ERR_CONNECTION_REFUSED", "win32", False),
    ("", "win32", False),
    (NO_BUFFER_SPACE, "linux", False),
    (NO_BUFFER_SPACE, "darwin", False),
])
def test_the_decision_loads_again_only_for_no_buffer_space_on_windows(failure, platform, again):
    assert kit._load_again(failure, platform) is again


def test_a_first_load_refused_on_windows_whose_wait_fails_is_loaded_once_more_and_says_so(
        monkeypatch, request):
    monkeypatch.setattr(kit, "_load_again", _on("win32"))
    source = _Source()
    ran: list[str] = []

    def first() -> None:
        ran.append("first")
        source.fail("http://127.0.0.1:1/m/ui/client.js")
        raise TimeoutError("the panel wasn't placed")

    with warnings.catch_warnings(record=True) as warned:
        kit._first_load(source, first, lambda: ran.append("again"))
    assert ran == ["first", "again"]
    [line] = _loads_again(warned)
    assert request.node.nodeid in line
    assert "http://127.0.0.1:1/m/ui/client.js was refused with net::ERR_NO_BUFFER_SPACE" in line
    assert "loaded once more" in line
    assert source.listeners == {"requestfailed": []}


def test_a_second_refusal_fails_with_no_third_load(monkeypatch):
    monkeypatch.setattr(kit, "_load_again", _on("win32"))
    source = _Source()
    ran: list[str] = []

    def load(name: str):
        def run() -> None:
            ran.append(name)
            source.fail("http://127.0.0.1:1/m/ui/client.js")
            raise TimeoutError(f"the {name} load's panel wasn't placed")
        return run

    with warnings.catch_warnings(record=True) as warned, \
            pytest.raises(TimeoutError, match="the again load's panel") as raised:
        kit._first_load(source, load("first"), load("again"))
    assert ran == ["first", "again"]
    assert isinstance(raised.value.__cause__, TimeoutError)
    assert str(raised.value.__cause__) == "the first load's panel wasn't placed"
    assert len(_loads_again(warned)) == 1


@pytest.mark.parametrize(("platform", "failure"), [
    ("win32", "net::ERR_FAILED"),
    ("win32", "net::ERR_CONNECTION_RESET"),
    ("linux", NO_BUFFER_SPACE),
    ("darwin", NO_BUFFER_SPACE),
])
def test_another_error_or_another_system_loads_nothing_again(monkeypatch, platform, failure):
    monkeypatch.setattr(kit, "_load_again", _on(platform))
    source = _Source()
    ran: list[str] = []

    def first() -> None:
        source.fail("http://127.0.0.1:1/m/ui/client.js", failure)
        raise TimeoutError("the panel wasn't placed")

    with warnings.catch_warnings(record=True) as warned, pytest.raises(TimeoutError):
        kit._first_load(source, first, lambda: ran.append("again"))
    assert ran == []
    assert _loads_again(warned) == []


def test_a_wait_that_fails_with_no_refusal_seen_loads_nothing_again(monkeypatch):
    monkeypatch.setattr(kit, "_load_again", _on("win32"))
    ran: list[str] = []

    def first() -> None:
        raise TimeoutError("the panel wasn't placed")

    with pytest.raises(TimeoutError):
        kit._first_load(_Source(), first, lambda: ran.append("again"))
    assert ran == []


def test_a_first_load_whose_waits_passed_is_not_loaded_again_whatever_it_saw(monkeypatch):
    monkeypatch.setattr(kit, "_load_again", _on("win32"))
    source = _Source()
    ran: list[str] = []

    def first() -> None:
        source.fail("http://127.0.0.1:1/m/ui/client.js")
        ran.append("first")

    with warnings.catch_warnings(record=True) as warned:
        kit._first_load(source, first, lambda: ran.append("again"))
    assert ran == ["first"]
    assert _loads_again(warned) == []


def test_a_worker_wait_that_fails_first_runs_the_worker_and_panel_waits_again(monkeypatch):
    """An opening with the worker's wait before the panel's: the worker's wait is the one
    that fails, so the panel's never ran, and the load once more runs both from the start."""
    monkeypatch.setattr(kit, "_load_again", _on("win32"))
    source = _Source()
    ran: list[str] = []

    def worker(*, fails: bool) -> None:
        ran.append("worker")
        if fails:
            source.fail(ORIGIN + "/sw.js")
            raise AssertionError("the worker wasn't controlling the tab")

    def panel() -> None:
        ran.append("panel")

    def again() -> None:
        ran.append("reload")
        worker(fails=False)
        panel()

    def first() -> None:
        worker(fails=True)
        panel()

    with warnings.catch_warnings(record=True) as warned:
        kit._first_load(source, first, again)
    assert ran == ["worker", "reload", "worker", "panel"]
    assert len(_loads_again(warned)) == 1


def test_a_refusal_before_the_opening_begins_is_not_counted(monkeypatch):
    """The phone's pair pages come before its opening: a refusal there is not retried."""
    monkeypatch.setattr(kit, "_load_again", _on("win32"))
    source = _Source()
    ran: list[str] = []

    def reach() -> None:
        source.fail(ORIGIN + "/pair.js")
        source.begin(ORIGIN + "/m/ui/")

    def first() -> None:
        raise TimeoutError("the panel wasn't placed")

    with pytest.raises(TimeoutError):
        kit._first_load(source, first, lambda: ran.append("again"), reach=reach,
                        begins=lambda one: one.url == ORIGIN + "/m/ui/")
    assert ran == []
    assert source.listeners == {"request": [], "requestfailed": []}


def test_a_refusal_from_the_opening_s_document_on_is_counted(monkeypatch):
    monkeypatch.setattr(kit, "_load_again", _on("win32"))
    source = _Source()
    ran: list[str] = []

    def reach() -> None:
        source.begin(ORIGIN + "/m/ui/")
        source.fail(ORIGIN + "/m/ui/client.js")

    def first() -> None:
        raise TimeoutError("the panel wasn't placed")

    with warnings.catch_warnings(record=True):
        kit._first_load(source, first, lambda: ran.append("again"), reach=reach,
                        begins=lambda one: one.url == ORIGIN + "/m/ui/")
    assert ran == ["again"]


def test_a_failure_on_the_way_to_the_opening_fails_as_it_is(monkeypatch):
    monkeypatch.setattr(kit, "_load_again", _on("win32"))
    source = _Source()
    ran: list[str] = []

    def reach() -> None:
        source.fail(ORIGIN + "/m/ui/")
        raise TimeoutError("the page never reached /m/ui/")

    with pytest.raises(TimeoutError, match="never reached"):
        kit._first_load(source, lambda: ran.append("first"), lambda: ran.append("again"),
                        reach=reach)
    assert ran == []


# -- the three openings, in a browser -------------------------------------------------------


def _refuse(context: Any, pattern: str, times: int = 1) -> list[str]:
    """Abort the first `times` requests matching `pattern` in `context`; the list names
    each one aborted."""
    aborted: list[str] = []

    def handle(route: Any) -> None:
        if len(aborted) < times:
            aborted.append(route.request.url)
            route.abort()
        else:
            route.continue_()

    context.route(pattern, handle)
    return aborted


def _any_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """The decision takes whatever failure the engine gives a request a route aborts, and
    not a request the page's own navigation ended (the push stream's, say)."""
    monkeypatch.setattr(kit, "_load_again", lambda failure, platform=None: not any(
        ended in failure.lower() for ended in ("aborted", "cancel")))


def _documents(page: Any, path: str) -> list[str]:
    loads: list[str] = []
    page.on("request", lambda one: loads.append(one.url)
            if one.is_navigation_request() and one.url.endswith(path) else None)
    return loads


@pytest.mark.browser
@IN_PAGE
def test_a_context_s_first_page_refused_is_opened_once_more(ui_context, monkeypatch):
    _any_failure(monkeypatch)
    page = ui_context.pages[0]
    page.set_default_timeout(SHORT_MS)
    aborted = _refuse(ui_context, "**" + CLIENT_JS)
    loads = _documents(page, LANDING_PATH)
    with warnings.catch_warnings(record=True) as warned:
        kit._open_settled(page, LANDING_PATH)
    assert len(aborted) == 1
    assert len(loads) == 2
    [line] = _loads_again(warned)
    assert aborted[0] in line
    assert page.locator(PANEL).count() == 1


@pytest.mark.browser
@IN_PAGE
def test_a_context_s_first_page_refused_twice_fails_with_no_third_load(ui_context, monkeypatch):
    _any_failure(monkeypatch)
    page = ui_context.pages[0]
    page.set_default_timeout(SHORT_MS)
    aborted = _refuse(ui_context, "**" + CLIENT_JS, times=2)
    loads = _documents(page, LANDING_PATH)
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

    with warnings.catch_warnings(record=True) as warned, pytest.raises(PlaywrightTimeoutError):
        kit._open_settled(page, LANDING_PATH)
    assert len(aborted) == 2
    assert len(loads) == 2
    assert len(_loads_again(warned)) == 1


def _signing_in(ui_contexts: Any, ui_shell: Any, monkeypatch: pytest.MonkeyPatch):
    """A context with no sign-in, its page, and the sign-in URLs the shell gives it."""
    context = ui_contexts(sign_in=False, service_workers="block")
    context.route(kit._another_modules, lambda route: route.abort())
    page = context.new_page()
    page.set_default_timeout(SHORT_MS)
    given: list[str] = []
    signin_url = ui_shell.signin_url

    def counted() -> str:
        given.append(signin_url())
        return given[-1]

    monkeypatch.setattr(ui_shell, "signin_url", counted)
    return context, page, given


@pytest.mark.browser
@IN_PAGE
def test_a_sign_in_refused_on_the_shell_s_document_reloads_it_where_it_stands(
        ui_contexts, ui_shell, monkeypatch):
    _any_failure(monkeypatch)
    context, page, given = _signing_in(ui_contexts, ui_shell, monkeypatch)
    aborted = _refuse(context, "**" + CLIENT_JS)
    loads = _documents(page, "/m/ui/")
    with warnings.catch_warnings(record=True) as warned:
        ui_shell.sign_in(page)
    assert len(given) == 1
    assert len(aborted) == 1
    assert len(loads) == 2
    [line] = _loads_again(warned)
    assert aborted[0] in line
    assert page.url == ui_shell.url + "/m/ui/"
    assert page.locator(PANEL).count() == 1


@pytest.mark.browser
@IN_PAGE
def test_a_sign_in_refused_on_the_way_signs_in_once_more_with_a_new_ticket(
        ui_contexts, ui_shell, monkeypatch):
    _any_failure(monkeypatch)
    context, page, given = _signing_in(ui_contexts, ui_shell, monkeypatch)
    aborted = _refuse(context, "**" + SIGNIN_API)
    with warnings.catch_warnings(record=True) as warned:
        ui_shell.sign_in(page)
    assert len(aborted) == 1
    assert len(given) == 2
    assert given[0] != given[1]
    [line] = _loads_again(warned)
    assert aborted[0] in line
    assert page.locator(PANEL).count() == 1


@pytest.fixture(scope="module")
def gw(tmp_path_factory, fixture_site):
    """A gateway-mode shell and the bridge to it."""
    shell = gateway_shell(tmp_path_factory.mktemp("gw"), [fixture_site])
    bridge = PhoneBridge(shell.home, shell.gateway_port).start()
    try:
        yield shell, bridge
    finally:
        bridge.stop()
        shell.stop()


@pytest.mark.browser
@IN_PAGE
def test_a_phone_arrival_whose_worker_wait_fails_after_a_refusal_runs_both_waits_again(
        gw, ui_browser, monkeypatch):
    _any_failure(monkeypatch)
    shell, bridge = gw
    browser = bridge.launch(ui_browser.browser_type)
    try:
        context = browser.new_context(**PhoneBridge.context_args(ui_browser.browser_type.name))
        context.set_default_timeout(kit.WAIT_MS)
        watch_loads(context)
        aborted = _refuse(context, ORIGIN + CLIENT_JS)
        waited: list[int] = []
        loaded_by = phone_kit.loaded_by

        def worker_wait(page: Any, *args: Any, **kwargs: Any) -> None:
            waited.append(kwargs.get("timeout_ms", 0))
            if len(waited) == 1:
                raise AssertionError("the worker wasn't controlling the tab")
            loaded_by(page, *args, **kwargs)

        monkeypatch.setattr(phone_kit, "loaded_by", worker_wait)
        with warnings.catch_warnings(record=True) as warned:
            page = pair_page(context, shell)
        assert len(aborted) == 1
        assert waited == [phone_kit.WORKER_LOAD_MS, phone_kit.WORKER_LOAD_MS]
        [line] = _loads_again(warned)
        assert aborted[0] in line
        assert page.url == ORIGIN + "/m/ui/"
        assert page.locator(PANEL).count() == 1
    finally:
        browser.close()
