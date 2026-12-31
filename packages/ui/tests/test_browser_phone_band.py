"""The phone's band, its desk line and the shell around them, in a browser.

The proofs run through a real gateway and the phone bridge, at `https://gw.moxi.test/`,
over this environment's modules (the full install), over them without turns, and over
the core and ui alone (the small install), each at 360 and 400 px with no policy error
logged. The render tests use a desk shell whose documents are marked as the gateway's, so
the picture set shows the phone's band and lines.
"""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from playwright.sync_api import expect

from moxi_ui.testing import WAIT_MS
from moxi_ui.testing import phone as _phone
from moxi_ui.testing.phone import ORIGIN, PhoneBridge, gateway_shell, pair_page

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]

WIDTHS = [360, 400]
FULL_BAND = ["Home", "Sessions", "Services", "Modules"]
USAGE_LINE = "Usage opens at the desk, on the computer's Moxi page."
#: Every document the shell serves under `/m/` and `/w/`.
_DOCUMENTS = re.compile(r"^https?://[^/]+/[mw]/")
NO_WORKER = "if (navigator.serviceWorker) navigator.serviceWorker.register = () => Promise.resolve();"


# --- the shells -------------------------------------------------------------------------

def _gateway(tmp_path_factory, name: str, *, only: tuple[str, ...] | None = None,
             without: tuple[str, ...] = ()):
    """A gateway-mode shell and the bridge to it, over this environment's modules, or over
    those `only` names, less those `without` names. `gateway_shell` leaves out the tunnel
    module alone, so the shell is made unstarted and told the rest; one that lost its
    picked port to another program is made again on another."""
    from moxi import modules

    left = [found.name for found in modules.scan()
            if (only is not None and found.name not in only) or found.name in without]
    for attempt in range(_phone.PORT_TRIES):
        shell = gateway_shell(tmp_path_factory.mktemp(name), [], start=False)
        shell.leave_out = tuple(dict.fromkeys([*shell.leave_out, *left]))
        shell.start()
        try:
            _phone.wait_hold(shell, shell.gateway_port)
            break
        except AssertionError:
            shell.stop()
            if attempt == _phone.PORT_TRIES - 1:
                raise
    try:
        bridge = PhoneBridge(shell.home, shell.gateway_port).start()
    except BaseException:
        shell.stop()
        raise
    return shell, bridge


@pytest.fixture(scope="module")
def full_gw(tmp_path_factory):
    shell, bridge = _gateway(tmp_path_factory, "full-gw")
    try:
        yield shell, bridge
    finally:
        bridge.stop()
        shell.stop()


@pytest.fixture(scope="module")
def no_turns_gw(tmp_path_factory):
    shell, bridge = _gateway(tmp_path_factory, "no-turns-gw", without=("turns",))
    try:
        yield shell, bridge
    finally:
        bridge.stop()
        shell.stop()


@pytest.fixture(scope="module")
def small_services_gw(tmp_path_factory):
    """The small install of Services: the core, ui and services."""
    shell, bridge = _gateway(tmp_path_factory, "small-services-gw", only=("ui", "services"))
    try:
        yield shell, bridge
    finally:
        bridge.stop()
        shell.stop()


@pytest.fixture(scope="module")
def small_sessions_gw(tmp_path_factory):
    """The small install of Sessions: the core, ui, sessions and turns, which its phone
    screen needs."""
    shell, bridge = _gateway(tmp_path_factory, "small-sessions-gw", only=("ui", "sessions", "turns"))
    try:
        yield shell, bridge
    finally:
        bridge.stop()
        shell.stop()


@pytest.fixture(scope="module")
def small_gw(tmp_path_factory):
    shell, bridge = _gateway(tmp_path_factory, "small-gw", only=("ui",))
    try:
        yield shell, bridge
    finally:
        bridge.stop()
        shell.stop()


@pytest.fixture
def phones(ui_browser):
    """`phones((shell, bridge), width)`: a phone paired with the shell, its viewport at
    `width`, and the list each error it logs is added to; each browser closed at the
    test's end. Chromium is launched per bridge, since its SPKI flag is a launch
    argument."""
    opened: list = []

    def open_phone(gw, width: int, *, acts: bool = False, **context_args: Any):
        shell, bridge = gw
        browser = bridge.launch(ui_browser.browser_type)
        opened.append(browser)
        # With the acts forced on, the shell's document comes from the network, where
        # `acts_on` serves it, through Playwright's own client, which takes no SPKI flag.
        extra: dict[str, Any] = {"service_workers": "block"} if acts else {}
        if acts:
            context_args = {"ignore_https_errors": True, **context_args}
        context = browser.new_context(**PhoneBridge.context_args(ui_browser.browser_type.name,
                                                                 **context_args), **extra)
        context.set_default_timeout(WAIT_MS)
        _phone.watch_loads(context)
        page = pair_page(context, shell, worker=not acts)
        if acts:
            acts_on(page)
        errors = logged_errors(page)
        page.set_viewport_size({"width": width, "height": 800})
        return page, errors

    try:
        yield open_phone
    finally:
        for browser in opened:
            browser.close()


def acts_on(page) -> None:
    """Serves the shell's documents with the phone's acts on, as the gateway does on its
    socket endpoint, which no system takes yet. The fetch carries the mark the gateway's
    worker puts on a navigation it sends on, since Playwright's own client sends no
    `Sec-Fetch-*` headers."""
    def serve(route) -> None:
        if route.request.resource_type != "document":
            route.fallback()
            return
        response = route.fetch(headers={**route.request.headers, "x-moxi-navigation": "1"})
        text = re.sub(r' data-gateway-reason="[^"]*"', "", response.text())
        route.fulfill(response=response, body=text.replace('data-gateway-acts="off"', 'data-gateway-acts="on"'))

    page.route(_DOCUMENTS, serve)


def logged_errors(page) -> list[str]:
    """The list every error `page` logs from here on is added to, as it is logged."""
    seen: list[str] = []
    page.on("console", lambda msg: seen.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: seen.append(str(err)))
    return seen


def policy_errors(seen: list[str]) -> list[str]:
    """The logged errors that name a policy the gateway serves the page under."""
    return [e for e in seen if "policy" in e.lower() or "trusted" in e.lower()]


def open_band(page):
    """The band, opened with the top line's page name."""
    band = page.locator("#moxi-pages")
    if band.is_hidden():
        page.locator("#moxi-pages-button").click()
    expect(band).to_be_visible()
    return band


def home_on(page):
    page.goto(ORIGIN + "/m/ui/")
    home = page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")
    expect(home).to_be_visible()
    return home


# --- the band ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
def test_the_full_installs_phone_band_is_home_sessions_services_and_modules(
        full_gw, phones, ui_width_check, width):
    page, errors = phones(full_gw, width)
    home_on(page)
    band = open_band(page)
    expect(band.locator("a")).to_have_text(FULL_BAND)
    # The desk's groups and order: Home and Sessions in daily, Services and Modules in setup.
    groups = band.locator(".moxi-pages-group")
    expect(groups).to_have_count(2)
    expect(groups.nth(0).locator("a")).to_have_text(["Home", "Sessions"])
    expect(groups.nth(1).locator("a")).to_have_text(["Services", "Modules"])
    expect(band.locator('a[aria-current="page"]')).to_have_text("Home")
    ui_width_check(page, width=width)
    assert policy_errors(errors) == [], errors


@pytest.mark.parametrize("width", WIDTHS)
def test_without_turns_the_phone_band_has_no_sessions(no_turns_gw, phones, ui_width_check, width):
    page, errors = phones(no_turns_gw, width)
    home_on(page)
    band = open_band(page)
    expect(band.locator("a")).to_have_text(["Home", "Services", "Modules"])
    ui_width_check(page, width=width)
    assert policy_errors(errors) == [], errors


@pytest.mark.parametrize("width", WIDTHS)
def test_the_small_installs_phone_band_is_home_and_modules(small_gw, phones, ui_width_check, width):
    page, errors = phones(small_gw, width)
    home_on(page)
    band = open_band(page)
    expect(band.locator("a")).to_have_text(["Home", "Modules"])
    ui_width_check(page, width=width)
    assert policy_errors(errors) == [], errors


# --- the desk line ----------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
def test_a_page_the_phone_does_not_read_shows_the_desk_line_and_the_way_home(
        full_gw, phones, ui_width_check, width):
    page, errors = phones(full_gw, width)
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url)
            if request.url.startswith(ORIGIN + "/m/usage/") else None)
    page.goto(ORIGIN + "/m/usage/")
    desk = page.locator("#moxi-panel > .moxi-desk")
    expect(desk.locator("[data-line=desk]")).to_have_text(USAGE_LINE)
    # The top line names the page and the reads-only line stands; nothing of usage's is placed.
    expect(page.locator("#moxi-pages-button")).to_have_text(re.compile(r"^Usage\s*▾$"))
    expect(page.locator("#moxi-reads")).to_be_visible()
    expect(page.locator("moxi-usage-page")).to_have_count(0)
    expect(page.locator("#moxi-panel")).not_to_contain_text("did not load")
    # Its page script is never fetched (Home's rows may fetch usage's own components).
    assert ORIGIN + "/m/usage/page.js" not in asked, asked
    ui_width_check(page, width=width)
    # Usage is not in the band, and the line's Home link reaches Home.
    expect(open_band(page).locator("a")).to_have_text(FULL_BAND)
    page.locator("#moxi-pages-button").click()
    desk.get_by_role("link", name="Home", exact=True).click()
    expect(page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")).to_be_visible()
    assert page.url == ORIGIN + "/m/ui/"
    assert policy_errors(errors) == [], errors


@pytest.mark.parametrize("width", WIDTHS)
def test_the_phones_own_pages_show_no_desk_line(full_gw, phones, width):
    page, _ = phones(full_gw, width)
    for path, element in (("/m/services/", "moxi-services-page"),
                          ("/m/ui/modules", "moxi-ui-modules")):
        page.goto(ORIGIN + path)
        expect(page.locator(f"#moxi-panel {element}")).to_be_attached()
        expect(page.locator("#moxi-panel > .moxi-desk")).to_have_count(0)


def test_the_desk_keeps_its_band_and_places_a_page_the_phone_does_not_read(ui_shells, ui_contexts):
    shell = ui_shells()
    page = ui_contexts(shell).pages[0]
    page.goto(shell.url + "/m/ui/")
    band = page.locator("#moxi-pages")
    expect(band).to_be_visible()
    for title in ("Home", "Sessions", "Usage", "Services", "Modules"):
        expect(band.get_by_role("link", name=title, exact=True)).to_be_visible()
    page.goto(shell.url + "/m/usage/")
    expect(page.locator("#moxi-panel > moxi-usage-page")).to_be_attached()
    expect(page.locator("#moxi-panel > .moxi-desk")).to_have_count(0)
    expect(page.locator("#moxi-reads")).to_be_hidden()


# --- no side panels on the phone --------------------------------------------------------

@pytest.mark.parametrize("width", [1024, 1440])
def test_a_wide_phone_page_has_no_side_panel_and_home_counts_for_itself(full_gw, phones, width):
    page, errors = phones(full_gw, width)
    home = home_on(page)
    # Home draws its rows, the Health row last among them, with no side to hand its count to.
    expect(home.get_by_text("Health", exact=True)).to_be_visible()
    expect(page.locator("#moxi-shell")).not_to_have_attribute("data-panels", "")
    expect(page.locator(".moxi-panel-toggle, .moxi-side, .moxi-panel-held")).to_have_count(0)
    # Away from Home and back, still none.
    page.goto(ORIGIN + "/m/services/")
    expect(page.locator("#moxi-panel moxi-services-page")).to_be_attached()
    home_on(page)
    expect(page.locator(".moxi-panel-toggle, .moxi-side, .moxi-panel-held")).to_have_count(0)
    assert policy_errors(errors) == [], errors


def test_the_desk_keeps_its_side_panels_on_home(desk_shell, ui_contexts):
    page = ui_contexts(desk_shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.goto(desk_shell.url + "/m/ui/")
    expect(page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")).to_be_visible()
    expect(page.locator("#moxi-shell")).to_have_attribute("data-panels", "")
    expect(page.locator(".moxi-panel-toggle").first).to_be_visible()


# --- the foot ---------------------------------------------------------------------------

#: The phone's name as `/gw/phone` gives it, read in the page with its key.
_NAME_READ = """async () => {
  const answer = await fetch("/gw/phone", { headers: { "X-Moxi-Key": localStorage.getItem("moxi-ui-key"),
                                                     Accept: "application/json" }, cache: "no-store" });
  return [answer.status, await answer.json()];
}"""


@pytest.mark.parametrize("width", WIDTHS)
def test_the_phones_band_ends_with_its_name_and_sign_out(full_gw, phones, ui_width_check, width):
    page, errors = phones(full_gw, width)
    home_on(page)
    status, data = page.evaluate(_NAME_READ)
    assert status == 200 and data["name"]
    band = open_band(page)
    foot = band.locator(".moxi-pages-foot")
    expect(foot.locator("[data-line=phone]")).to_have_text(f"This phone is {data['name']}")
    expect(foot.locator("button")).to_have_text("Sign out")
    # The foot is the band's last child, after every group.
    assert band.evaluate("(band) => band.lastElementChild.className") == "moxi-pages-foot"
    expect(band.locator("a")).to_have_text(FULL_BAND)
    ui_width_check(page)
    assert policy_errors(errors) == []


@pytest.mark.parametrize("width", WIDTHS)
def test_the_small_installs_foot_names_the_phone_too(small_gw, phones, width):
    page, errors = phones(small_gw, width)
    home_on(page)
    band = open_band(page)
    expect(band.locator(".moxi-pages-foot [data-line=phone]")).to_have_text(re.compile(r"^This phone is \S"))
    expect(band.locator(".moxi-pages-foot button")).to_have_text("Sign out")
    assert policy_errors(errors) == []


def test_tab_walks_the_band_to_sign_out_and_from_it_closes_the_band(full_gw, phones):
    page, _ = phones(full_gw, 360)
    home_on(page)
    band = open_band(page)
    page.locator("#moxi-pages-button").focus()
    for title in FULL_BAND:
        page.keyboard.press("Tab")
        expect(band.get_by_role("link", name=title, exact=True)).to_be_focused()
    page.keyboard.press("Tab")
    expect(band.get_by_role("button", name="Sign out")).to_be_focused()
    page.keyboard.press("Shift+Tab")
    expect(band.get_by_role("link", name="Modules", exact=True)).to_be_focused()
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    expect(band).to_be_hidden()


def test_with_no_name_from_the_gateway_the_foot_is_sign_out_alone(desk_shell, ui_contexts, on_page):
    # The gateway answers a device that is gone with an unmarked 403: no name. A desk shell
    # marked as the gateway's has no worker, so the route answers it.
    on_page.extend([as_phone, lambda page: page.route(re.compile(r"^https?://[^/]+/gw/phone$"),
                                                      lambda route: route.fulfill(status=403, body=""))])
    page = ui_contexts(desk_shell, viewport={"width": 360, "height": 800}).pages[0]
    asked = []
    page.on("request", lambda request: asked.append(request.url) if request.url.endswith("/gw/phone") else None)
    page.goto(desk_shell.url + "/m/ui/")
    expect(page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")).to_be_visible()
    band = open_band(page)
    expect(band.locator(".moxi-pages-foot button")).to_have_text("Sign out")
    expect(band.locator(".moxi-pages-foot [data-line=phone]")).to_have_count(0)
    assert len(asked) == 1


def test_the_desks_band_has_no_foot(desk_shell, ui_contexts):
    page = ui_contexts(desk_shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.goto(desk_shell.url + "/m/ui/")
    band = page.locator("#moxi-pages")
    expect(band.locator("a").first).to_be_visible()
    expect(band.locator(".moxi-pages-foot")).to_have_count(0)
    expect(page.get_by_role("button", name="Sign out")).to_have_count(0)


# --- signing out, and a session that ends ------------------------------------------------

SIGNIN = re.compile(r"/signin\?n=[0-9a-f]+$")


def test_sign_out_reaches_the_sign_in_page(full_gw, phones):
    page, errors = phones(full_gw, 360)
    home_on(page)
    band = open_band(page)
    band.get_by_role("button", name="Sign out").click()
    page.wait_for_url(SIGNIN)
    expect(page).to_have_title(re.compile("sign in", re.IGNORECASE))
    assert policy_errors(errors) == []


def test_a_revoke_while_home_is_open_reaches_the_sign_in_page(full_gw, phones):
    shell, _ = full_gw
    page, errors = phones(full_gw, 400)
    home_on(page)
    status, data = page.evaluate(_NAME_READ)
    assert status == 200
    status, listed = shell.session().get("/m/ui/api/gateway/devices")
    assert status == 200, listed
    ids = [device["id"] for device in listed["devices"] if device["name"] == data["name"]]
    assert ids, listed
    for device in ids:
        status, answer = shell.session().post("/m/ui/api/gateway/revoke", {"id": device})
        assert status == 200, answer
    page.wait_for_url(SIGNIN)
    expect(page.locator("moxi-ui-home")).to_have_count(0)
    assert policy_errors(errors) == []


#: Each way the client hears the computer, made to send one request in the page: a read
#: (`api`), an upload, and the push stream, which the shell opens itself.
_SEND = {
    "api": """async () => { const c = await import("/m/ui/client.js"); await c.api("ui", "api/refused"); }""",
    "upload": """async () => { const c = await import("/m/ui/client.js");
                               await c.upload("ui", "api/refused", new Blob(["x"])); }""",
}
#: Counts the push stream's requests in `window.moxiPushes`, and with `replace` stores
#: another key as the request named by `way` is answered, as another sign-in would.
_WATCH = """([way, replace]) => {
  window.moxiPushes = 0;
  const swap = () => { if (replace) localStorage.setItem("moxi-ui-key", "replaced"); };
  const fetchBefore = window.fetch;
  window.fetch = async (...args) => {
    const push = String(args[0]).includes("/api/push");
    if (push) window.moxiPushes += 1;
    const answer = await fetchBefore(...args);
    if ((way === "push" && push) || (way === "api" && String(args[0]).includes("/api/refused"))) swap();
    return answer;
  };
  const sendBefore = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function (...args) {
    if (way === "upload") swap();
    return sendBefore.apply(this, args);
  };
}"""
_REFUSED = re.compile(r"^https?://[^/]+/m/ui/api/refused$")
_PUSH = re.compile(r"^https?://[^/]+/m/ui/api/push\?")
_MARK = {"Moxi-Refused": "session"}


def _refusing(*, marked: bool, once: bool = False):
    """A route handler that answers a 403, with the gateway's mark or without; with `once`
    it answers a busy 503 after the first."""
    calls = []

    def answer(route) -> None:
        calls.append(route.request.url)
        if once and len(calls) > 1:
            route.fulfill(status=503, content_type="application/json", body='{"error": "busy"}',
                          headers={"Retry-After": "60"})
            return
        route.fulfill(status=403, body="", headers=_MARK if marked else {})
    return answer, calls


@pytest.mark.parametrize("way", ["api", "upload", "push"])
@pytest.mark.parametrize("refusal", ["unmarked", "marked", "marked, of a key replaced since"])
def test_on_the_phone_only_a_marked_refusal_of_the_key_stored_now_ends_the_session(
        desk_shell, ui_contexts, on_page, way, refusal):
    marked = refusal != "unmarked"
    replaced = refusal.endswith("since")
    handler, calls = _refusing(marked=marked, once=replaced)
    watch = f"({_WATCH})({json.dumps([way, replaced])});"
    on_page.extend([as_phone, lambda page: page.add_init_script(watch),
                    lambda page: page.route(_PUSH if way == "push" else _REFUSED, handler)])
    page = ui_contexts(desk_shell, viewport={"width": 360, "height": 800}).pages[0]
    page.goto(desk_shell.url + "/m/ui/")
    if marked and not replaced:
        if way != "push":
            expect(page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")).to_be_visible()
            page.evaluate(_SEND[way])
        page.wait_for_url(SIGNIN)
        return
    if way == "push":
        # The stream opens again after the refusal: a wait and a retry for an unmarked one,
        # at once with the new key for one of a key replaced since.
        page.wait_for_function("() => window.moxiPushes >= 2")
    else:
        expect(page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")).to_be_visible()
        page.evaluate(_SEND[way])
    # The page stays: one refused read, or one that says nothing of the session now.
    assert calls
    # (Home itself waits on the stream for what it draws, so with the stream refused its
    # place is what stays.)
    assert page.evaluate("document.querySelector('#moxi-panel > moxi-ui-page') !== null")
    expect(page.locator("#moxi-notice")).to_be_hidden()
    assert page.url == desk_shell.url + "/m/ui/"


def test_an_ended_session_goes_to_sign_in_past_a_pages_hold(desk_shell, ui_contexts, on_page):
    handler, _ = _refusing(marked=True)
    on_page.extend([as_phone, lambda page: page.route(_REFUSED, handler)])
    page = ui_contexts(desk_shell, viewport={"width": 360, "height": 800}).pages[0]
    dialogs = []
    page.on("dialog", lambda dialog: (dialogs.append(dialog.type), dialog.dismiss()))
    page.goto(desk_shell.url + "/m/ui/")
    expect(page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")).to_be_visible()
    page.evaluate("""async () => { const c = await import("/m/ui/client.js"); c.holdLeave(() => {}); }""")
    page.evaluate(_SEND["api"])
    page.wait_for_url(SIGNIN)
    assert dialogs == []


#: Each answer of `/api/signout` that doesn't sign out, as a route answers it, and its line.
NOT_SIGNED_OUT = {
    "no answer": (lambda route: route.abort(), "Not signed out: no answer from the computer."),
    "503": (lambda route: route.fulfill(status=503, body=""),
            "Not signed out: Moxi on {host} has no address for phones right now."),
    "500": (lambda route: route.fulfill(status=500, body=""), "Not signed out: the computer answered 500."),
}
_SIGNOUT = re.compile(r"^https?://[^/]+/api/signout$")


@pytest.mark.parametrize("answer", list(NOT_SIGNED_OUT))
def test_sign_out_that_isnt_answered_keeps_the_band_open_and_says_why(desk_shell, ui_contexts, on_page, answer):
    respond, words = NOT_SIGNED_OUT[answer]
    on_page.extend([as_phone, lambda page: page.route(_SIGNOUT, respond)])
    page = ui_contexts(desk_shell, viewport={"width": 360, "height": 800}).pages[0]
    page.goto(desk_shell.url + "/m/ui/")
    band = open_band(page)
    sign_out = band.get_by_role("button", name="Sign out")
    sign_out.click()
    host = page.evaluate("location.hostname")
    expect(band.locator("[data-line=not-signed-out]")).to_have_text(words.format(host=host))
    expect(band).to_be_visible()
    expect(sign_out).to_be_focused()
    assert page.url == desk_shell.url + "/m/ui/"


@pytest.mark.parametrize("answer", ["200", "403"])
def test_sign_out_answered_200_or_403_goes_to_sign_in(desk_shell, ui_contexts, on_page, answer):
    status = int(answer)
    on_page.extend([as_phone, lambda page: page.route(_SIGNOUT, lambda route: route.fulfill(
        status=status, content_type="application/json", body='{"ok": true}' if status == 200 else "",
        headers={} if status == 200 else _MARK))])
    page = ui_contexts(desk_shell, viewport={"width": 360, "height": 800}).pages[0]
    page.goto(desk_shell.url + "/m/ui/")
    open_band(page).get_by_role("button", name="Sign out").click()
    page.wait_for_url(SIGNIN)


# --- render tests: a desk shell marked as the gateway's ---------------------------------

def as_phone(page) -> None:
    """Has the shell's documents on `page` say they came through the gateway, with the
    phone's acts off, and keeps the gateway's worker from registering."""
    _marked(page, acts="off")


def _marked(page, *, acts: str) -> None:
    """`as_phone`, with the phone's acts `on` or `off`."""
    def serve(route) -> None:
        if route.request.resource_type != "document":
            route.fallback()
            return
        response = route.fetch(headers={**route.request.all_headers(), "sec-fetch-mode": "navigate",
                                        "sec-fetch-dest": "document"})
        text = response.text()
        assert response.status == 200 and "<html " in text
        route.fulfill(response=response, body=text.replace(
            "<html ", f'<html data-gateway="on" data-gateway-acts="{acts}" ', 1))

    page.add_init_script(NO_WORKER)
    page.route(_DOCUMENTS, serve)


@pytest.fixture
def on_page() -> list:
    """What a test does to the first page of each context opened after it adds to this list,
    those `ui_render` opens for its shots included."""
    return []


@pytest.fixture
def ui_contexts(ui_contexts, on_page):
    """ui's `ui_contexts`, with `on_page` done to each context's first page. A service worker
    would answer in place of the routes, so such a context has none."""
    def open_context(*args: Any, **kwargs: Any) -> Any:
        if not on_page:
            return ui_contexts(*args, **kwargs)
        context = ui_contexts(*args, **{"service_workers": "block", "open_landing": False, **kwargs})
        for act in on_page:
            act(context.pages[0])
        return context

    return open_context


@pytest.fixture(scope="module")
def desk_shell(ui_shells):
    """A desk shell over this environment's modules."""
    return ui_shells()


@pytest.mark.render
def test_the_phones_band_cuts_off_no_text(desk_shell, ui_contexts, ui_render, on_page):
    on_page.append(as_phone)
    page = ui_contexts(desk_shell, viewport={"width": 390, "height": 844}).pages[0]
    page.goto(desk_shell.url + "/m/ui/")
    band = open_band(page)
    expect(band.locator("a")).to_have_text(FULL_BAND)
    ui_render(page, module="ui")


@pytest.mark.render
def test_the_desk_line_cuts_off_no_text(desk_shell, ui_contexts, ui_render, on_page):
    on_page.append(as_phone)
    page = ui_contexts(desk_shell, viewport={"width": 390, "height": 844}).pages[0]
    page.goto(desk_shell.url + "/m/usage/")
    expect(page.locator("#moxi-panel [data-line=desk]")).to_have_text(USAGE_LINE)
    ui_render(page, module="usage", allow_desk_line=True)


def phone_named(name: str):
    """What `on_page` does so the page's `/gw/phone` answers `name`, as the gateway would."""
    def act(page) -> None:
        page.route(re.compile(r"^https?://[^/]+/gw/phone$"),
                   lambda route: route.fulfill(status=200, content_type="application/json",
                                               body='{"name": "%s"}' % name))
    return act


@pytest.mark.render
def test_the_phones_band_with_its_foot_cuts_off_no_text(desk_shell, ui_contexts, ui_render, on_page):
    on_page.extend([as_phone, phone_named("Pixel 7 of the kitchen table")])
    page = ui_contexts(desk_shell, viewport={"width": 390, "height": 844}).pages[0]
    page.goto(desk_shell.url + "/m/ui/")
    band = open_band(page)
    expect(band.locator(".moxi-pages-foot [data-line=phone]")).to_have_text(
        "This phone is Pixel 7 of the kitchen table")
    expect(band.locator(".moxi-pages-foot button")).to_have_text("Sign out")
    ui_render(page, module="ui")


@pytest.mark.render
@pytest.mark.parametrize("answer", list(NOT_SIGNED_OUT))
def test_each_not_signed_out_line_cuts_off_no_text(desk_shell, ui_contexts, ui_render, on_page, answer):
    respond, words = NOT_SIGNED_OUT[answer]
    on_page.extend([as_phone, phone_named("Pixel 7"), lambda page: page.route(_SIGNOUT, respond)])
    page = ui_contexts(desk_shell, viewport={"width": 390, "height": 844}).pages[0]
    page.goto(desk_shell.url + "/m/ui/")
    band = open_band(page)
    band.get_by_role("button", name="Sign out").click()
    line = band.locator("[data-line=not-signed-out]")
    expect(line).to_have_text(words.format(host=page.evaluate("location.hostname")))
    ui_render(page, module="ui")


# --- a page's sentence on the reads-only line --------------------------------------------

READS = "This phone reads only here."
_FIXTURE_PAGE = re.compile(r"^https?://[^/]+/m/fixture/page\.js$")
#: The fixture's page, served in place of its own: it sets a sentence while it connects,
#: and keeps on the window an element inside a nested shadow root, one in no page, and
#: `phoneLine`, so the test calls it as the page would.
_SAYING_PAGE = """
import { phoneLine } from "/m/ui/client.js";
class SayingPage extends HTMLElement {
  connectedCallback() {
    if (this.shadowRoot !== null) return;
    phoneLine(this, "Set while connecting.");
    const inner = document.createElement("div");
    this.attachShadow({ mode: "open" }).append(inner);
    const deep = document.createElement("span");
    inner.attachShadow({ mode: "open" }).append(deep);
    deep.textContent = "fixture page";
    window.__saying = { page: this, deep, loose: document.createElement("p"), phoneLine };
  }
}
customElements.define("moxi-fixture-page", SayingPage);
"""


def saying_page(page) -> None:
    """What `on_page` does so the fixture's page is `_SAYING_PAGE`."""
    page.route(_FIXTURE_PAGE, lambda route: route.fulfill(status=200, content_type="text/javascript",
                                                          body=_SAYING_PAGE))


def say(page, who: str, text: str | None) -> None:
    """`phoneLine` called with `text`, from the kept element `who` (`page`, `deep`, `loose`)."""
    page.evaluate("([who, text]) => window.__saying.phoneLine(window.__saying[who], text)", [who, text])


def reads_parts(page) -> list[str]:
    return page.locator("#moxi-reads > span").evaluate_all("(spans) => spans.map((s) => s.dataset.line)")


def fixture_open(page, url: str):
    page.goto(url + "/m/fixture/")
    expect(page.locator("#moxi-panel > moxi-fixture-page")).to_be_attached()
    page.wait_for_function("() => window.__saying !== undefined")


def test_on_the_phone_a_pages_sentence_follows_the_line_and_is_its_own_alone(ui_shell, ui_contexts, on_page):
    on_page.extend([as_phone, saying_page])
    page = ui_contexts(ui_shell, viewport={"width": 360, "height": 800}).pages[0]
    fixture_open(page, ui_shell.url)
    reads = page.locator("#moxi-reads")
    # The page set it while connecting, before the shell had connected it.
    expect(reads).to_have_text(f"{READS} Set while connecting.")
    assert reads_parts(page) == ["reads", "sentence"]
    # From an element inside a nested shadow root of the page.
    say(page, "deep", "Read the rest at the desk.")
    expect(reads).to_have_text(f"{READS} Read the rest at the desk.")
    expect(reads.locator("[data-line=sentence]")).to_have_text("Read the rest at the desk.")
    # From an element that isn't connected, nothing changes.
    say(page, "loose", "Loose.")
    say(page, "page", "  ")
    page.evaluate("() => new Promise(requestAnimationFrame)")
    expect(reads).to_have_text(READS)
    say(page, "page", "From the page.")
    expect(reads).to_have_text(f"{READS} From the page.")
    # null takes it away; the line stands.
    say(page, "page", None)
    expect(reads).to_have_text(READS)
    assert reads_parts(page) == ["reads"]


def test_on_the_phone_a_page_left_behind_marks_no_other_page(ui_shell, ui_contexts, on_page):
    on_page.extend([as_phone, saying_page])
    page = ui_contexts(ui_shell, viewport={"width": 360, "height": 800}).pages[0]
    fixture_open(page, ui_shell.url)
    reads = page.locator("#moxi-reads")
    expect(reads).to_have_text(f"{READS} Set while connecting.")
    # Away to Modules within the document: the sentence goes with the panel.
    page.evaluate("() => { window.__left = window.__saying; }")
    page.evaluate("() => import('/m/ui/client.js').then((client) => client.navigate('ui', 'modules'))")
    expect(page.locator("#moxi-panel moxi-ui-modules")).to_be_attached()
    expect(reads).to_have_text(READS)
    # A late call from the page left behind, or from inside it, marks Modules not at all.
    page.evaluate("() => window.__left.phoneLine(window.__left.page, 'Late.')")
    page.evaluate("() => window.__left.phoneLine(window.__left.deep, 'Late.')")
    page.evaluate("() => new Promise(requestAnimationFrame)")
    expect(reads).to_have_text(READS)


# --- where the line stands ---------------------------------------------------------------

#: Each page the line's rule is proven on: its address, its element, and whether the phone
#: runs an act of its page's.
LINE_PAGES = {
    "Home": ("/m/ui/", "moxi-ui-home", False),
    "Modules": ("/m/ui/modules", "moxi-ui-modules", False),
    "Services": ("/m/services/", "moxi-services-page", True),
    "Sessions": ("/m/sessions/", "moxi-sessions-page", True),
}


def check_line(page, title: str, *, acts: bool) -> None:
    """Opens the page `title` and checks the reads-only line over it: with the acts forced
    on, absent where the page runs one, and there on every other page."""
    path, element, has_acts = LINE_PAGES[title]
    page.goto(ORIGIN + path)
    expect(page.locator(f"#moxi-panel {element}")).to_be_attached()
    expect(page.locator("html")).to_have_attribute("data-gateway-acts", "on" if acts else "off")
    line = page.locator("#moxi-reads [data-line=reads]")
    if acts and has_acts:
        expect(line).to_have_count(0)
        # No sentence of its own: nothing stands under the top line.
        expect(page.locator("#moxi-reads")).to_be_hidden()
    else:
        expect(line).to_have_text(READS)
        expect(line).to_be_visible()


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("acts", [False, True], ids=["acts-off", "acts-on"])
def test_with_the_acts_on_services_and_sessions_have_no_reads_line_and_home_and_modules_do(
        full_gw, phones, ui_width_check, width, acts):
    page, errors = phones(full_gw, width, acts=acts)
    for title in LINE_PAGES:
        check_line(page, title, acts=acts)
        ui_width_check(page, width=width)
    assert policy_errors(errors) == [], errors


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("acts", [False, True], ids=["acts-off", "acts-on"])
@pytest.mark.parametrize(("install", "titles"), [("small_gw", ["Home", "Modules"]),
                                                 ("small_services_gw", ["Services"]),
                                                 ("small_sessions_gw", ["Sessions"])])
def test_on_a_small_install_the_reads_line_follows_the_same_rule(
        request, phones, ui_width_check, width, acts, install, titles):
    page, errors = phones(request.getfixturevalue(install), width, acts=acts)
    for title in titles:
        check_line(page, title, acts=acts)
        ui_width_check(page, width=width)
    assert policy_errors(errors) == [], errors


@pytest.mark.parametrize("width", WIDTHS)
def test_with_the_acts_on_a_page_the_phone_does_not_read_keeps_the_line(full_gw, phones, width):
    page, errors = phones(full_gw, width, acts=True)
    page.goto(ORIGIN + "/m/usage/")
    expect(page.locator("#moxi-panel > .moxi-desk [data-line=desk]")).to_have_text(USAGE_LINE)
    expect(page.locator("html")).to_have_attribute("data-gateway-acts", "on")
    expect(page.locator("#moxi-reads [data-line=reads]")).to_have_text(READS)
    assert policy_errors(errors) == [], errors


# --- Home's sentence ---------------------------------------------------------------------

HOME_ACTS_OFF = "Launch and answer at the desk."
HOME_ACTS_ON = "Launch at the desk."


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize(("acts", "words"), [(False, HOME_ACTS_OFF), (True, HOME_ACTS_ON)], ids=["acts-off", "acts-on"])
def test_homes_sentence_says_what_stays_at_the_desk(full_gw, phones, ui_width_check, width, acts, words):
    page, errors = phones(full_gw, width, acts=acts)
    home_on(page)
    expect(page.locator("html")).to_have_attribute("data-gateway-acts", "on" if acts else "off")
    reads = page.locator("#moxi-reads")
    expect(reads).to_have_text(f"{READS} {words}")
    expect(reads.locator("[data-line=sentence]")).to_have_text(words)
    ui_width_check(page, width=width)
    # Home's sentence stays Home's: on Services it is gone, with the line or without it.
    page.goto(ORIGIN + "/m/services/")
    expect(page.locator("#moxi-panel moxi-services-page")).to_be_attached()
    expect(reads.locator("[data-line=sentence]")).to_have_count(0)
    assert policy_errors(errors) == [], errors


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("acts", [False, True], ids=["acts-off", "acts-on"])
def test_without_launcher_home_sets_no_sentence(small_gw, phones, width, acts):
    page, errors = phones(small_gw, width, acts=acts)
    home = home_on(page)
    expect(home.locator(".rows")).to_be_attached()
    expect(page.locator("#moxi-reads")).to_have_text(READS)
    expect(page.locator("#moxi-reads [data-line=sentence]")).to_have_count(0)
    assert policy_errors(errors) == [], errors


def as_acting_phone(page) -> None:
    """`as_phone`, with the phone's acts on."""
    _marked(page, acts="on")


def test_where_the_phone_acts_a_pages_sentence_stands_alone(ui_shell, ui_contexts, on_page):
    on_page.extend([as_acting_phone, saying_page])
    page = ui_contexts(ui_shell, viewport={"width": 360, "height": 800}).pages[0]
    fixture_open(page, ui_shell.url)
    reads = page.locator("#moxi-reads")
    expect(reads).to_have_text("Set while connecting.")
    assert reads_parts(page) == ["sentence"]
    say(page, "page", None)
    expect(reads).to_be_hidden()
    # On Modules, whose row runs no act, the line is back.
    page.evaluate("() => import('/m/ui/client.js').then((client) => client.navigate('ui', 'modules'))")
    expect(page.locator("#moxi-panel moxi-ui-modules")).to_be_attached()
    expect(reads).to_have_text(READS)


def test_at_the_desk_phone_line_does_nothing(ui_shell, ui_contexts, on_page):
    on_page.append(saying_page)
    page = ui_contexts(ui_shell, viewport={"width": 1280, "height": 800}).pages[0]
    fixture_open(page, ui_shell.url)
    reads = page.locator("#moxi-reads")
    seen = "() => [document.querySelector('#moxi-reads').outerHTML, document.querySelector('#moxi-panel').innerHTML]"
    before = page.evaluate(seen)
    say(page, "page", "From the page.")
    say(page, "deep", "From deep.")
    page.evaluate("() => new Promise(requestAnimationFrame)")
    expect(reads).to_be_hidden()
    assert page.evaluate(seen) == before
    expect(page.locator("#moxi-panel > moxi-fixture-page")).to_be_attached()


@pytest.mark.render
def test_the_reads_line_with_a_pages_sentence_cuts_off_no_text(ui_shell, ui_contexts, ui_render, on_page):
    on_page.extend([as_phone, saying_page])
    page = ui_contexts(ui_shell, viewport={"width": 390, "height": 844}).pages[0]
    fixture_open(page, ui_shell.url)
    expect(page.locator("#moxi-reads")).to_have_text(f"{READS} Set while connecting.")
    ui_render(page, module="fixture")


@pytest.mark.render
def test_a_pages_sentence_standing_alone_cuts_off_no_text(ui_shell, ui_contexts, ui_render, on_page):
    on_page.extend([as_acting_phone, saying_page])
    page = ui_contexts(ui_shell, viewport={"width": 390, "height": 844}).pages[0]
    fixture_open(page, ui_shell.url)
    expect(page.locator("#moxi-reads")).to_have_text("Set while connecting.")
    ui_render(page, module="fixture")


@pytest.mark.render
@pytest.mark.parametrize(("marked", "words"), [(as_phone, HOME_ACTS_OFF), (as_acting_phone, HOME_ACTS_ON)],
                         ids=["acts-off", "acts-on"])
def test_homes_sentence_cuts_off_no_text(desk_shell, ui_contexts, ui_render, on_page, marked, words):
    on_page.append(marked)
    page = ui_contexts(desk_shell, viewport={"width": 390, "height": 844}).pages[0]
    page.goto(desk_shell.url + "/m/ui/")
    expect(page.locator("#moxi-reads")).to_have_text(f"{READS} {words}")
    ui_render(page, module="ui")
