"""The phone's band, its desk line and the shell around them, in a browser.

The proofs run through a real gateway and the phone bridge, at `https://gw.moxi.test/`,
over this environment's modules (the full install), over them without turns, and over
the core and ui alone (the small install), each at 360 and 400 px with no policy error
logged. The render tests use a desk shell whose documents are marked as the gateway's, so
the picture set shows the phone's band and lines.
"""

from __future__ import annotations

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

    def open_phone(gw, width: int, **context_args: Any):
        shell, bridge = gw
        browser = bridge.launch(ui_browser.browser_type)
        opened.append(browser)
        context = browser.new_context(**PhoneBridge.context_args(ui_browser.browser_type.name,
                                                                 **context_args))
        context.set_default_timeout(WAIT_MS)
        _phone.watch_loads(context)
        page = pair_page(context, shell)
        errors = logged_errors(page)
        page.set_viewport_size({"width": width, "height": 800})
        return page, errors

    try:
        yield open_phone
    finally:
        for browser in opened:
            browser.close()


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


# --- render tests: a desk shell marked as the gateway's ---------------------------------

def as_phone(page) -> None:
    """Has the shell's documents on `page` say they came through the gateway, with the
    phone's acts off, and keeps the gateway's worker from registering."""
    def serve(route) -> None:
        if route.request.resource_type != "document":
            route.fallback()
            return
        response = route.fetch(headers={**route.request.all_headers(), "sec-fetch-mode": "navigate",
                                        "sec-fetch-dest": "document"})
        text = response.text()
        assert response.status == 200 and "<html " in text
        route.fulfill(response=response, body=text.replace(
            "<html ", '<html data-gateway="on" data-gateway-acts="off" ', 1))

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
    ui_render(page, module="usage")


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
