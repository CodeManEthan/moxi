"""The shell document in a browser: sign-in, the Modules page, the top line (its height,
its one edge, and each line under it showing one edge too), the band of pages under it,
its current page in the accent and its wrap the same on every page, shown wider than a
phone and hidden at a phone's width until opened (where Escape, a click or a focus
outside closes it again), the person's hide kept across a reload, panels, the contract
check, a cookie with no key, the page policy, and the layout at 900 and 360 px, and a
refusal of a key another sign-in has replaced since, which leaves the browser signed in.

Each test opens a fresh context on the module's one test shell, which serves `ui` and the
`fixture` module (tests/conftest.py)."""

from __future__ import annotations

import contextlib
import re

import pytest
from moxi import modules
from moxi_ui.testing import LANDING_PATH
from moxi_ui.testing.browser import press, settled, tab
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.timeout(60, method="thread")]


@pytest.fixture(scope="module")
def ui_shell_options(fixture_site):
    """The shell without launcher's desk or rounds' and comms' right sections. Home has rows
    and the band tests use the top line without side panel toggles."""
    return {"site": [fixture_site], "leave_out": ["launcher", "rounds", "comms"]}


# The doctor runs `moxi doctor --json` in a child; give it longer than a click.
DOCTOR_MS = 20_000


def _modules(page):
    return page.locator("#moxi-panel > moxi-ui-page")


def _row(page, name: str):
    """`name`'s row on the Modules page."""
    return _modules(page).locator(f"moxi-ui-modules .item[data-module={name}]")


def _open_row(page, name: str) -> None:
    """Opens `name`'s row on the Modules page with its chevron, the row's one control."""
    _row(page, name).locator(".chev button").click()


# Widths at which the band starts hidden on every page, and its button opens it: the
# narrowest desk window and a phone's.
NARROW = {"width": 700, "height": 800}
PHONE = {"width": 390, "height": 800}


def _open_home(page) -> None:
    """Open Home and wait until it has placed what it places: a main piece may take the
    focus as it arrives, and a late one moves the page under a click."""
    page.goto("/m/ui/")
    expect(_modules(page).locator("moxi-ui-home")).to_be_attached()
    settled(page)


def _button(page):
    return page.locator("#moxi-pages-button")


def _band(page):
    return page.locator("#moxi-pages")


def _pick(page, module: str, route: str = "") -> None:
    """Pick `module`'s page in the band, which lies under the top line, once the page has
    settled; the band stays."""
    press(page.locator(f"#moxi-pages a[data-module={module}][data-route='{route}']"))
    expect(_band(page)).to_be_visible()


# Names added to the band's first group until it holds twelve, and put back whenever the
# shell draws the band again: the shell's own two and the fixture's are always there, and
# the rest depends on the modules installed beside ui.
_TWELVE_NAMES = """() => {
  const band = document.getElementById("moxi-pages");
  const fill = () => {
    const group = band.querySelector("[data-group=daily]");
    if (group === null || group.querySelector("[data-extra]") !== null) return;
    const more = ["Launching", "Sittings", "Live sittings", "Budget", "Letters", "Stores",
                  "Folders", "Outfit", "Commit hooks"];
    for (const name of more.slice(0, Math.max(0, 12 - band.querySelectorAll("a").length))) {
      const link = document.createElement("a");
      link.textContent = name;
      link.href = "/m/ui/";
      link.dataset.extra = "";
      group.append(link);
    }
  };
  new MutationObserver(fill).observe(band, {childList: true});
  fill();
}"""

# Each name's box, and how far the document scrolls sideways.
_NAME_BOXES = """() => ({
  boxes: [...document.querySelectorAll("#moxi-pages a")].map((a) => {
    const box = a.getBoundingClientRect();
    return {top: box.top, left: box.left, right: box.right, height: box.height};
  }),
  line: parseFloat(getComputedStyle(document.querySelector("#moxi-pages a")).lineHeight),
  scroll: document.documentElement.scrollWidth - document.documentElement.clientWidth,
})"""


def test_signing_in_from_the_ticket_url_stores_the_key_and_leaves_a_clean_url(ui_shell, ui_contexts):
    context = ui_contexts(sign_in=False)
    page = context.new_page()
    url = ui_shell.signin_url()
    assert "#t=" in url and "?n=" in url
    page.goto(url)
    page.wait_for_url(ui_shell.url + "/m/ui/")
    expect(_modules(page)).to_be_attached()
    assert page.url == ui_shell.url + "/m/ui/"
    assert page.evaluate("location.hash + location.search") == ""
    cookies = {c["name"]: c for c in context.cookies()}
    session = cookies["moxi-ui"]
    assert session["httpOnly"] is True and session["sameSite"] == "Strict"
    assert session["path"] == "/"
    # HttpOnly: the page's script can't read it.
    assert "moxi-ui=" not in page.evaluate("document.cookie")
    key = page.evaluate("localStorage.getItem('moxi-ui-key')")
    assert isinstance(key, str) and len(key) >= 32


def test_a_used_ticket_url_does_not_sign_in(ui_shell, ui_contexts):
    url = ui_shell.signin_url()
    ui_contexts(sign_in=False).new_page().goto(url)
    page = ui_contexts(sign_in=False).new_page()
    page.goto(url)
    expect(page.locator("#say")).to_contain_text("was used or has expired")
    assert page.evaluate("localStorage.getItem('moxi-ui-key')") is None


def test_the_modules_page_lists_ui_and_fixture_and_check_fixture_shows_its_rows(ui_page):
    ui_page.goto("/m/ui/modules/fixture")
    for name in ("ui", "fixture"):
        expect(_row(ui_page, name)).to_be_visible()
    fixture = _row(ui_page, "fixture")
    expect(fixture).to_have_attribute("data-open", "true")
    expect(fixture).to_contain_text("A page module the UI's tests install")
    # The component written for a later contract is listed with the upgrade it needs.
    components = fixture.locator("[data-line=Components]")
    expect(components).to_contain_text("later")
    expect(components).to_contain_text(re.compile("upgrade moxi-ui", re.I))
    fixture.locator("[data-action=check-one]").click()
    expect(fixture.locator("[data-line=own]")).to_have_text("Checked on its own", timeout=DOCTOR_MS)
    expect(fixture.locator("[data-line=own-error]")).to_have_count(0)


def test_the_modules_page_places_the_servers_block_and_the_fixture_block(ui_page):
    ui_page.goto("/m/ui/modules/fixture/components")
    blocks = _row(ui_page, "fixture").locator(".blocks")
    block = blocks.locator("section[data-block='fixture.block']")
    expect(block.locator(".bt")).to_have_text("Fixture count")
    expect(block.locator("moxi-fixture-block").get_by_test_id("count")).to_have_text(
        re.compile(r"^Count: \d+$"))
    expect(blocks.locator("section[data-block='ui.servers']")).to_have_count(0)
    ui_page.goto("/m/ui/modules/ui/components")
    servers = _row(ui_page, "ui").locator(".blocks section[data-block='ui.servers']")
    expect(servers.locator("moxi-ui-servers")).to_be_attached()


def test_the_band_opens_the_fixture_panel_in_the_same_document_and_back_returns(ui_shell, ui_page):
    _open_home(ui_page)
    ui_page.evaluate("window.__sameDocument = true")
    button, band = _button(ui_page), _band(ui_page)
    expect(button).to_have_accessible_name("Home")
    # A first load with nothing stored shows the band under the top line.
    assert ui_page.evaluate("localStorage.getItem('moxi-ui-band')") is None
    expect(button).to_have_attribute("aria-expanded", "true")
    expect(band).to_be_visible()
    links = band.locator("a")
    # Every installed module with a page has a name between the shell's own two.
    expect(links.first).to_have_text("Home")
    expect(links.last).to_have_text("Modules")
    expect(links.last).to_have_attribute("href", "/m/ui/modules")
    expect(band.locator("a[data-module=fixture]")).to_have_text("Fixture")
    expect(band.locator("a[aria-current=page]")).to_have_text("Home")
    # Settings is in the top line, alone at the right, and not in the band.
    expect(band.get_by_text("Settings")).to_have_count(0)
    expect(ui_page.locator(".moxi-top").get_by_role("link", name="Settings")).to_be_visible()
    band.locator("a[data-module=fixture]").click()
    # A pick leaves the band shown, with the focus on the picked page's name.
    expect(band).to_be_visible()
    expect(band.locator("a[data-module=fixture]")).to_be_focused()
    panel = ui_page.locator("#moxi-panel > moxi-fixture-page")
    expect(panel.get_by_test_id("route")).to_have_text("Route: ")
    expect(ui_page).to_have_url(ui_shell.url + "/m/fixture/")
    expect(button).to_have_accessible_name("Fixture")
    expect(band.locator("a[aria-current=page]")).to_have_text("Fixture")
    # The panel's own inline tag, placed by the panel.
    expect(panel.locator("moxi-fixture-tag")).to_have_text("on the page")
    ui_page.go_back()
    expect(ui_page).to_have_url(ui_shell.url + "/m/ui/")
    expect(_modules(ui_page).locator("moxi-ui-home .rows")).to_be_visible()
    ui_page.go_forward()
    # The URL first: a failure here is the browser not going forward, and one on the
    # panel below is the shell not showing the entry it went forward to.
    expect(ui_page).to_have_url(ui_shell.url + "/m/fixture/")
    expect(panel).to_be_attached()
    # The Modules page's own link uses navigate(), with no reload either.
    panel.get_by_role("button", name="Modules").click()
    _open_row(ui_page, "fixture")
    _row(ui_page, "fixture").locator("[data-part=foot] a[href='/m/fixture/']").click()
    expect(panel).to_be_attached()
    assert ui_page.evaluate("window.__sameDocument") is True


# The fixture's page takes the hold through client.js, as a page with changes not saved
# does; each ask is counted, and the last one's `go` kept.
_HOLD = """async () => {
  const client = await import("/m/ui/client.js");
  window.__asks = 0;
  window.__release = client.holdLeave((go) => { window.__asks += 1; window.__go = go; });
}"""


def _mark_panel(page) -> None:
    page.locator("#moxi-panel > *").first.evaluate("(el) => { el.dataset.held = 'yes'; }")


def test_a_page_that_holds_is_asked_before_every_move_off_it(ui_shell, ui_page):
    ui_page.evaluate("window.__sameDocument = true")
    _pick(ui_page, "fixture")
    panel = ui_page.locator("#moxi-panel > moxi-fixture-page")
    expect(panel).to_be_attached()
    ui_page.evaluate(_HOLD)
    _mark_panel(ui_page)
    held = ui_page.locator("#moxi-panel > moxi-fixture-page[data-held=yes]")
    # The page writes its own address: the entry is replaced and nothing is drawn again.
    ui_page.evaluate("""async () => (await import("/m/ui/client.js")).setAddress("fixture", "deep")""")
    expect(ui_page).to_have_url(ui_shell.url + "/m/fixture/deep")
    expect(held).to_be_attached()
    # A band pick asks, and moves only when the page says go.
    _pick(ui_page, "ui")
    assert ui_page.evaluate("window.__asks") == 1
    expect(ui_page).to_have_url(ui_shell.url + "/m/fixture/deep")
    expect(held).to_be_attached()
    # Back asks too, with the page's own address put back.
    ui_page.go_back()
    expect(ui_page).to_have_url(ui_shell.url + "/m/fixture/deep")
    assert ui_page.evaluate("window.__asks") == 2
    expect(held).to_be_attached()
    # navigate() asks.
    ui_page.evaluate("""async () => (await import("/m/ui/client.js")).navigate("ui", "modules")""")
    assert ui_page.evaluate("window.__asks") == 3
    expect(held).to_be_attached()
    # Go: the hold is released and the move asked last is made.
    ui_page.evaluate("window.__go()")
    expect(ui_page).to_have_url(ui_shell.url + "/m/ui/modules")
    expect(_row(ui_page, "fixture")).to_be_visible()
    # Back from there finds the fixture's page at its own address, and the hold gone.
    ui_page.go_back()
    expect(ui_page).to_have_url(ui_shell.url + "/m/fixture/deep")
    expect(panel).to_be_attached()
    expect(held).to_have_count(0)
    assert ui_page.evaluate("window.__sameDocument") is True


def test_a_page_that_holds_gets_the_browser_prompt_on_a_load_of_another_document(ui_page):
    _pick(ui_page, "fixture")
    expect(ui_page.locator("#moxi-panel > moxi-fixture-page")).to_be_attached()
    ui_page.evaluate(_HOLD)
    seen = []
    ui_page.on("dialog", lambda dialog: (seen.append(dialog.type), dialog.dismiss()))
    # The browser asks only after the person has done something on the page.
    ui_page.locator("#moxi-panel").click()
    ui_page.close(run_before_unload=True)
    ui_page.wait_for_timeout(500)
    assert seen == ["beforeunload"]


def test_a_page_released_leaves_with_no_prompt(ui_page):
    _pick(ui_page, "fixture")
    ui_page.evaluate(_HOLD)
    ui_page.evaluate("window.__release()")
    _pick(ui_page, "ui")
    expect(_modules(ui_page).locator("moxi-ui-home .rows")).to_be_visible()
    assert ui_page.evaluate("window.__asks") == 0


_IN_PANEL = """() => {
  let at = document.activeElement;
  const inside = document.querySelector("#moxi-panel").contains(at);
  while (at?.shadowRoot?.activeElement) at = at.shadowRoot.activeElement;
  return inside && at !== document.body;
}"""


def test_a_hidden_band_stays_hidden_across_a_move_and_a_reload_until_shown_again(ui_page):
    _open_home(ui_page)
    button, band = _button(ui_page), _band(ui_page)
    panel = ui_page.locator("#moxi-panel")
    expect(band).to_be_visible()
    shown_at = panel.bounding_box()["y"]
    # The band lies under the top line and moves the page down by its height.
    assert band.bounding_box()["y"] >= ui_page.locator(".moxi-top").bounding_box()["height"]
    press(button)
    expect(band).to_be_hidden()
    expect(button).to_have_attribute("aria-expanded", "false")
    assert panel.bounding_box()["y"] < shown_at
    assert ui_page.evaluate("localStorage.getItem('moxi-ui-band')") == "hidden"
    # A move within the document and a reload both keep it hidden.
    ui_page.locator(".moxi-brand").click()
    expect(band).to_be_hidden()
    ui_page.reload()
    expect(_modules(ui_page)).to_be_attached()
    expect(button).to_have_attribute("aria-expanded", "false")
    expect(band).to_be_hidden()
    # Shown again, it stays shown across a reload too.
    press(button)
    expect(band).to_be_visible()
    ui_page.reload()
    expect(_modules(ui_page)).to_be_attached()
    expect(band).to_be_visible()
    expect(button).to_have_attribute("aria-expanded", "true")


def test_the_band_under_the_top_line_stays_on_escape_a_click_and_a_focus_outside(ui_page):
    _open_home(ui_page)
    button, band = _button(ui_page), _band(ui_page)
    panel = ui_page.locator("#moxi-panel")
    band.locator("a").first.focus()
    ui_page.keyboard.press("Escape")
    panel.click(position={"x": 5, "y": 300})
    tab(ui_page)
    expect(band).to_be_visible()
    expect(button).to_have_attribute("aria-expanded", "true")
    # Tab is the browser's own: from Settings on to the band's first name.
    ui_page.locator("#moxi-settings").focus()
    tab(ui_page)
    expect(band.locator("a").first).to_be_focused()


def test_at_a_phones_width_the_band_starts_hidden_and_wider_again_it_is_back(ui_page):
    button, band = _button(ui_page), _band(ui_page)
    expect(band).to_be_visible()
    ui_page.set_viewport_size(NARROW)
    expect(band).to_be_hidden()
    expect(button).to_have_attribute("aria-expanded", "false")
    # Opened and closed there, the band leaves the choice stored wider untouched.
    button.click()
    expect(band).to_be_visible()
    button.click()
    expect(band).to_be_hidden()
    assert ui_page.evaluate("localStorage.getItem('moxi-ui-band')") is None
    ui_page.set_viewport_size({"width": 1280, "height": 800})
    expect(band).to_be_visible()


def test_the_band_settles_when_the_window_crosses_the_phone_width_both_ways(ui_contexts):
    wide = {"width": 1280, "height": PHONE["height"]}
    page = ui_contexts(viewport=wide).pages[0]
    button, band = _button(page), _band(page)
    expect(band).to_be_visible()

    page.set_viewport_size(PHONE)
    expect(band).to_be_hidden(timeout=5_000)
    expect(button).to_have_attribute("aria-expanded", "false")

    page.set_viewport_size(wide)
    expect(band).to_be_visible(timeout=5_000)
    expect(button).to_have_attribute("aria-expanded", "true")


def test_at_a_phones_width_tab_walks_the_opened_band_in_the_order_it_is_seen(ui_page):
    ui_page.set_viewport_size(PHONE)
    button, band = _button(ui_page), _band(ui_page)
    expect(band).to_be_hidden()
    settings = ui_page.locator("#moxi-settings")
    names = band.locator("a")
    button.focus()
    ui_page.keyboard.press("Enter")
    expect(band).to_be_visible()
    # From the button to the band's first name, and from its last to Settings.
    tab(ui_page)
    expect(names.first).to_be_focused()
    names.last.focus()
    tab(ui_page)
    expect(settings).to_be_focused()
    expect(band).to_be_visible()
    # Shift+Tab walks back the same way.
    tab(ui_page, back=True)
    expect(names.last).to_be_focused()
    names.first.focus()
    tab(ui_page, back=True)
    expect(button).to_be_focused()
    expect(band).to_be_visible()
    tab(ui_page)
    expect(names.first).to_be_focused()
    settings.focus()
    tab(ui_page, back=True)
    expect(names.last).to_be_focused()
    # From Settings the band closes and Tab goes on into the page, past the hidden names.
    settings.focus()
    tab(ui_page)
    expect(band).to_be_hidden()
    expect(button).to_have_attribute("aria-expanded", "false")
    # The install choices' line is the next stop on the way in. It shows here: modules
    # installed beside ui ask install questions, and the test shell has none answered.
    review = ui_page.locator("#moxi-review a")
    expect(review).to_have_text(re.compile(r"^\d+ install choices? to review$"))
    expect(review).to_be_focused()
    tab(ui_page)
    assert ui_page.evaluate(_IN_PANEL)
    # With the band closed, Tab and Shift+Tab are the browser's own.
    button.focus()
    tab(ui_page)
    expect(settings).to_be_focused()
    tab(ui_page, back=True)
    expect(button).to_be_focused()
    expect(band).to_be_hidden()


def test_at_a_phones_width_the_opened_band_closes_on_escape_a_click_outside_and_a_focus_leaving(
        ui_page):
    ui_page.set_viewport_size(PHONE)
    button, band = _button(ui_page), _band(ui_page)
    expect(band).to_be_hidden()
    button.focus()
    ui_page.keyboard.press("Enter")
    expect(band).to_be_visible()
    tab(ui_page)
    expect(band.locator("a").first).to_be_focused()
    ui_page.keyboard.press("Escape")
    expect(band).to_be_hidden()
    expect(button).to_be_focused()
    expect(button).to_have_attribute("aria-expanded", "false")
    # The button closes what it opened.
    button.click()
    expect(band).to_be_visible()
    button.click()
    expect(band).to_be_hidden()
    # A click on the page under the band, which at this width is a name per line and
    # moves the page down.
    button.click()
    expect(band).to_be_visible()
    ui_page.locator("#moxi-panel").click(position={"x": 5, "y": 5})
    expect(band).to_be_hidden()
    # A focus the page moves by itself leaves the band open, and a person's Tab on into the
    # page closes it: the panel is made focusable, with a button at its end, to take the
    # focus, since what the page holds depends on the modules installed here.
    panel = ui_page.locator("#moxi-panel")
    panel.evaluate("""(node) => {
      node.tabIndex = -1;
      const next = document.createElement("button");
      next.textContent = "Next";
      node.append(next);
    }""")
    button.click()
    expect(band).to_be_visible()
    panel.focus()
    expect(panel).to_be_focused()
    expect(band).to_be_visible()
    tab(ui_page)
    expect(band).to_be_hidden()
    assert ui_page.evaluate(_IN_PANEL)
    # A person's press on the page closes it as the press moves the focus, before any click.
    button.click()
    expect(band).to_be_visible()
    box = panel.bounding_box()
    ui_page.mouse.move(box["x"] + 5, box["y"] + 5)
    ui_page.mouse.down()
    expect(band).to_be_hidden()
    ui_page.mouse.up()
    # A name picked from the keyboard moves to its page, where the band is hidden and the
    # button that opened it takes the focus.
    button.focus()
    ui_page.keyboard.press("Enter")
    band.locator("a[data-module=fixture]").focus()
    ui_page.keyboard.press("Enter")
    expect(ui_page.locator("#moxi-panel > moxi-fixture-page")).to_be_attached()
    expect(band).to_be_hidden()
    expect(button).to_be_focused()


def test_the_top_line_names_the_page_on_every_route(ui_shell, ui_page):
    button, band = _button(ui_page), _band(ui_page)
    settings = ui_page.locator("#moxi-settings")

    def shows(name: str, title: str, current: str | None) -> None:
        expect(button).to_have_accessible_name(name)
        expect(button).to_have_text(f"{name}▾")
        expect(ui_page).to_have_title(title)
        expect(band.locator("a[aria-current=page]")).to_have_text([current] if current else [])

    _open_home(ui_page)
    shows("Home", "Home - Moxi", "Home")
    _pick(ui_page, "ui", "modules")
    expect(ui_page).to_have_url(ui_shell.url + "/m/ui/modules")
    shows("Modules", "Modules - Moxi", "Modules")
    expect(_row(ui_page, "fixture")).to_be_visible()
    ui_page.goto("/m/ui/modules/fixture/components")
    shows("Modules", "Modules - Moxi", "Modules")
    _pick(ui_page, "fixture")
    shows("Fixture", "Fixture - Moxi", "Fixture")
    # On the settings no name in the band is current, and the top line hides its Settings.
    expect(settings).to_be_visible()
    settings.click()
    expect(ui_page).to_have_url(ui_shell.url + "/m/ui/settings")
    shows("Settings", "Settings - Moxi", None)
    expect(settings).to_be_hidden()
    ui_page.goto("/m/ui/settings/fixture")
    shows("Settings", "Settings - Moxi", None)
    expect(settings).to_be_hidden()
    # A deeper route of a module's page keeps the page's name.
    ui_page.goto("/m/fixture/deep/route")
    shows("Fixture", "Fixture - Moxi", "Fixture")
    expect(settings).to_be_visible()
    # Where the panel holds a message and no page, the button reads Pages.
    for path in ("/m/nosuch/", "/m/ui/elsewhere"):
        ui_page.goto(path)
        shows("Pages", "Moxi", None)
    # The brand goes Home.
    ui_page.locator(".moxi-brand").click()
    expect(ui_page).to_have_url(ui_shell.url + "/m/ui/")
    shows("Home", "Home - Moxi", "Home")


def test_home_carries_no_title_and_modules_and_settings_each_carry_their_one(ui_page):
    _open_home(ui_page)
    expect(_modules(ui_page).locator("moxi-ui-home .rows")).to_be_visible()
    expect(_modules(ui_page).locator("h1")).to_have_count(0)
    ui_page.goto("/m/ui/modules")
    expect(_row(ui_page, "ui")).to_be_visible()
    expect(_modules(ui_page).locator("h1")).to_have_text(["Modules"])
    ui_page.goto("/m/ui/settings/ui")
    view = _modules(ui_page)
    expect(view.locator("moxi-ui-settings [data-part=foot]")).to_be_visible()
    expect(view.locator("h1")).to_have_text(["Settings"])
    # ui's settings link to the Modules page, and ui's row there to its settings.
    view.locator("moxi-ui-settings [data-part=foot]").get_by_role("link", name="Modules").click()
    expect(ui_page).to_have_url(re.compile(r"/m/ui/modules$"))
    _open_row(ui_page, "ui")
    _row(ui_page, "ui").get_by_role("link", name="Settings › ui").click()
    expect(ui_page).to_have_url(re.compile(r"/m/ui/settings/ui$"))


def test_a_module_that_is_not_installed_says_so(ui_shell, ui_page):
    ui_page.goto("/m/nosuch/")
    expect(ui_page.locator("#moxi-panel h1")).to_have_text("No module named nosuch")
    ui_page.goto("/m/ui/elsewhere")
    expect(_modules(ui_page).locator("h1")).to_have_text("Nothing is here")


def test_the_contract_check_passes_on_the_fixture_block_and_tag_and_the_servers_block(
        ui_page, ui_component_check):
    block = ui_component_check(ui_page, "fixture", "block")
    assert block.tokens == ["accent"]
    assert all("/m/fixture/" in url or "/m/ui/api/push" in url for url in block.requests)
    ui_component_check(ui_page, "fixture", "tag", {"label": "x"})
    ui_component_check(ui_page, "ui", "servers", tokens=("ok",))


def test_a_context_with_the_cookie_and_no_key_gets_403_on_routes(ui_shell, ui_page):
    ui_page.evaluate("localStorage.removeItem('moxi-ui-key')")
    statuses = ui_page.evaluate("""async () => {
      const out = {};
      for (const path of ["/m/ui/api/modules", "/m/fixture/api/summary", "/m/ui/api/push?topics=ui.servers"]) {
        const answer = await fetch(path, {credentials: "same-origin"});
        out[path] = [answer.status, await answer.text()];
      }
      const wrong = await fetch("/m/ui/api/modules", {headers: {"X-Moxi-Key": "0".repeat(43)}});
      out.wrong = [wrong.status, await wrong.text()];
      const act = await fetch("/m/fixture/api/add", {method: "POST", body: "{}",
                                                     headers: {"Content-Type": "application/json"}});
      out.act = [act.status, await act.text()];
      return out;
    }""")
    assert all(value == [403, ""] for value in statuses.values()), statuses
    # Assets and navigations need the cookie only: the document still loads, and its
    # script, finding no key, says this browser is signed out.
    ui_page.reload()
    expect(ui_page.locator("#moxi-notice")).to_be_visible()
    expect(ui_page.locator("#moxi-notice")).to_contain_text("moxi ui open")
    answer = ui_page.evaluate("""async () => {
      const client = await import("/m/ui/client.js");
      return await client.api("fixture", "api/summary");
    }""")
    assert answer == {"status": 403, "data": None}


def test_a_shell_refusal_of_the_key_shows_the_signed_out_notice(ui_page):
    ui_page.evaluate("localStorage.setItem('moxi-ui-key', 'A'.repeat(43))")
    answer = ui_page.evaluate("""async () => {
      const client = await import("/m/ui/client.js");
      return await client.api("ui", "api/modules");
    }""")
    assert answer["status"] == 403
    expect(ui_page.locator("#moxi-notice")).to_be_visible()


_BAD_KEY = "A" * 43
_SUBSCRIBE_SERVERS = """async () => {
  (await import("/m/ui/client.js")).subscribe("ui", "servers", () => {});
}"""


def _push(request, key: str) -> bool:
    return "/m/ui/api/push?" in request.url and request.headers.get("x-moxi-key") == key


def test_a_refusal_of_a_key_replaced_since_it_was_sent_leaves_the_browser_signed_in(ui_page):
    held = []
    ui_page.route("**/m/ui/api/modules", lambda route: held.append(route))
    with ui_page.expect_request("**/m/ui/api/modules"):
        good = ui_page.evaluate("""async (bad) => {
          const good = localStorage.getItem("moxi-ui-key");
          localStorage.setItem("moxi-ui-key", bad);
          window.moxiAnswer = (await import("/m/ui/client.js")).api("ui", "api/modules");
          return good;
        }""", _BAD_KEY)
    # A sign-in stores the good key while the read sent with the bad one is out.
    ui_page.evaluate("(key) => localStorage.setItem('moxi-ui-key', key)", good)
    assert len(held) == 1
    held[0].fallback()
    assert ui_page.evaluate("async () => await window.moxiAnswer") == {"status": 403, "data": None}
    expect(ui_page.locator("#moxi-notice")).to_be_hidden()


def test_a_push_stream_sent_with_a_key_replaced_since_is_closed_and_the_browser_stays_signed_in(
        ui_shell, ui_page):
    held = []
    ui_page.route(lambda url: "/m/ui/api/push?" in url,
                  lambda route: held.append(route) if _push(route.request, _BAD_KEY) else route.fallback())
    good = ui_page.evaluate("""(bad) => {
      const good = localStorage.getItem("moxi-ui-key");
      localStorage.setItem("moxi-ui-key", bad);
      return good;
    }""", _BAD_KEY)
    # A topic no tab asked for: the leader opens its stream again, with the bad key.
    with ui_page.expect_request(lambda request: _push(request, _BAD_KEY)):
        ui_page.evaluate(_SUBSCRIBE_SERVERS)
    # Another tab, asking for no topic the stream doesn't carry, stores the good key while
    # that stream is out: the leader closes it and opens one with the good key.
    other = ui_page.context.new_page()
    other.goto(ui_shell.url + LANDING_PATH)
    with ui_page.expect_event("requestfailed", lambda request: _push(request, _BAD_KEY)), \
            ui_page.expect_request(lambda request: _push(request, good)):
        other.evaluate("(key) => localStorage.setItem('moxi-ui-key', key)", good)
    expect(ui_page.locator("#moxi-notice")).to_be_hidden()
    # The closed stream's request goes on to the shell, which refuses the bad key; nothing
    # on the page reads that answer. A request the page has aborted can't be continued.
    assert held
    for route in held:
        with contextlib.suppress(PlaywrightError):
            route.fallback()
    expect(ui_page.locator("#moxi-notice")).to_be_hidden()


def test_a_push_refusal_of_the_key_stored_now_shows_the_signed_out_notice(ui_page):
    ui_page.evaluate("(bad) => localStorage.setItem('moxi-ui-key', bad)", _BAD_KEY)
    with ui_page.expect_response(lambda answer: _push(answer.request, _BAD_KEY) and answer.status == 403):
        ui_page.evaluate(_SUBSCRIBE_SERVERS)
    expect(ui_page.locator("#moxi-notice")).to_be_visible()


def test_a_navigation_without_the_cookie_gets_the_signed_out_page(ui_shell, ui_contexts):
    page = ui_contexts(sign_in=False).new_page()
    for path in ("/m/ui/", "/m/fixture/", "/m/ui/settings", "/"):
        page.goto(path)
        expect(page).to_have_title("Moxi: signed out")
        expect(page.locator("body")).to_contain_text("moxi ui open")


def test_the_pages_run_under_the_policy_with_no_violation_or_error(ui_shell, ui_page):
    seen: list[str] = []
    ui_page.on("console", lambda msg: seen.append(f"console {msg.type}: {msg.text}")
               if msg.type == "error" else None)
    ui_page.on("pageerror", lambda err: seen.append(f"page error: {err}"))
    ui_page.add_init_script("""
      document.addEventListener("securitypolicyviolation", (event) => {
        console.error(`policy: ${event.violatedDirective} ${event.blockedURI}`);
      });""")
    response = ui_page.goto("/m/ui/")
    policy = response.headers["content-security-policy"]
    assert "require-trusted-types-for 'script'" in policy and "style-src 'self'" in policy
    expect(_modules(ui_page).locator("moxi-ui-home moxi-ui-health")).to_be_attached()
    # The line that says a phone only reads is the phone's.
    expect(ui_page.locator("#moxi-reads")).to_be_hidden()
    expect(_modules(ui_page).locator("moxi-ui-home moxi-fixture-row-two")).to_be_attached()
    _pick(ui_page, "ui", "modules")
    _open_row(ui_page, "fixture")
    _row(ui_page, "fixture").locator("[data-action=show-components]").click()
    expect(_row(ui_page, "fixture").locator(".blocks moxi-fixture-block")).to_be_attached()
    _pick(ui_page, "fixture")
    expect(ui_page.locator("moxi-fixture-page moxi-fixture-tag")).to_have_text("on the page")
    ui_page.locator("#moxi-settings").click()
    settings = ui_page.locator("moxi-ui-page moxi-ui-settings")
    settings.locator("[data-part=list] a[data-list=fixture]").click()
    expect(settings.locator("[data-control=limit]")).to_be_attached()
    assert ui_page.evaluate("document.documentElement.dataset.theme") == "system"
    assert ui_page.evaluate("document.documentElement.dataset.themeName") == "plain"
    assert seen == []


def test_at_360_px_nothing_scrolls_sideways_and_the_band_is_one_name_per_line(ui_page, ui_width_check):
    ui_width_check(ui_page)
    button, band = _button(ui_page), _band(ui_page)
    expect(button).to_be_visible()
    expect(ui_page.locator("#moxi-settings")).to_be_visible()
    expect(band).to_be_hidden()
    ui_page.evaluate(_TWELVE_NAMES)
    button.click()
    expect(button).to_have_attribute("aria-expanded", "true")
    expect(band.locator("a[data-module=fixture]")).to_be_visible()
    ui_width_check(ui_page)
    seen = ui_page.evaluate(_NAME_BOXES)
    assert len(seen["boxes"]) >= 12
    tops = [box["top"] for box in seen["boxes"]]
    assert tops == sorted(set(tops)), "one name per line, in order"
    assert len({box["left"] for box in seen["boxes"]}) == 1
    band.locator("a[data-module=fixture]").click()
    expect(band).to_be_hidden()
    ui_width_check(ui_page, module="fixture")
    ui_width_check(ui_page, module="ui")
    ui_width_check(ui_page, module="ui", route="modules")
    ui_width_check(ui_page, module="ui", route="settings/fixture")
    settings = ui_page.locator("moxi-ui-page moxi-ui-settings")
    # Every control type of the fixture is on that page.
    for key in ("greeting", "limit", "ratio", "loud", "colour", "folder", "tags", "extra",
                "rows.backup"):
        expect(settings.locator(f"[data-control='{key}']")).to_be_visible()


def test_twelve_names_wrap_onto_a_second_row_at_900_px_and_no_name_splits(ui_page):
    ui_page.set_viewport_size({"width": 1280, "height": 800})
    band = _band(ui_page)
    ui_page.evaluate(_TWELVE_NAMES)
    expect(band.locator("a[data-extra], a[data-module]").nth(11)).to_be_visible()
    wide = ui_page.evaluate(_NAME_BOXES)
    assert len(wide["boxes"]) >= 12
    ui_page.set_viewport_size({"width": 900, "height": 800})
    seen = ui_page.evaluate(_NAME_BOXES)
    rows = sorted({box["top"] for box in seen["boxes"]})
    assert len(rows) >= 2 and len(rows) > len({box["top"] for box in wide["boxes"]})
    assert all(box["height"] <= seen["line"] + 1 for box in seen["boxes"]), "no name splits"
    assert all(box["left"] >= 32 and box["right"] <= 900 - 32 for box in seen["boxes"])
    assert seen["scroll"] == 0
    # Further rows start at the left edge, like the first.
    assert {min(box["left"] for box in seen["boxes"] if box["top"] == top) for top in rows} == {32}


def test_with_three_pages_the_band_is_one_row_under_the_top_line_with_its_groups_apart(
        ui_shells, fixture_site, ui_contexts):
    # A small install with no review line: the shell's own two pages and the fixture's.
    others = [found.name for found in modules.scan()
              if found.ok and (found.page or found.questions)
              and found.name not in ("ui", "fixture")]
    shell = ui_shells(site=[fixture_site], leave_out=["tunnel", *others])
    page = ui_contexts(shell).pages[0]
    page.set_viewport_size({"width": 1280, "height": 800})
    band = _band(page)
    panel = page.locator("#moxi-panel")
    expect(band.locator("a")).to_have_text(["Home", "Fixture", "Modules"])
    seen = page.evaluate(_NAME_BOXES)
    assert len({box["top"] for box in seen["boxes"]}) == 1
    # Home is alone in the first group; the fixture's page, which names no group, is with
    # Modules in the second. The groups are set apart by more room than names within one.
    home, fixture, last = seen["boxes"]
    assert home["left"] == 32
    assert fixture["left"] - home["right"] == pytest.approx(44, abs=0.5)
    assert last["left"] - fixture["right"] == pytest.approx(20, abs=0.5)
    expect(band.locator("[data-group]")).to_have_count(2)
    # The band takes room under the top line, which stays in sight, and the page starts
    # under it, so none of the page is under it.
    top = page.locator(".moxi-top").bounding_box()
    shown = band.bounding_box()
    assert shown["y"] == pytest.approx(top["y"] + top["height"], abs=0.5)
    assert panel.bounding_box()["y"] == pytest.approx(shown["y"] + shown["height"], abs=0.5)
    expect(page.locator(".moxi-brand")).to_be_visible()
    expect(page.locator("#moxi-settings")).to_be_visible()
    page.locator(".moxi-brand").click(trial=True)
    # At a phone's width it starts hidden; opened, it takes room under the top line there
    # too, and the page moves down by its height.
    page.set_viewport_size({"width": 700, "height": 800})
    expect(band).to_be_hidden()
    closed = panel.bounding_box()["y"]
    _button(page).click()
    expect(band).to_be_visible()
    top = page.locator(".moxi-top").bounding_box()
    opened = band.bounding_box()
    assert opened["y"] == pytest.approx(top["y"] + top["height"], abs=0.5)
    assert panel.bounding_box()["y"] == pytest.approx(closed + opened["height"], abs=0.5)
    page.locator(".moxi-brand").click(trial=True)



# The top line's height, its bottom edge against the border token, and the middle of each
# part it shows, measured from the line's top.
_TOP_LINE = """() => {
  const top = document.querySelector(".moxi-top");
  const style = getComputedStyle(top);
  const probe = document.createElement("span");
  probe.style.color = "var(--moxi-border)";
  document.body.append(probe);
  const border = getComputedStyle(probe).color;
  probe.remove();
  const box = top.getBoundingClientRect();
  return {
    height: box.height, border,
    bottom: [style.borderBottomWidth, style.borderBottomStyle, style.borderBottomColor],
    middles: [...top.children].filter((part) => part.getClientRects().length > 0).map((part) => {
      const at = part.getBoundingClientRect();
      return at.top + at.height / 2 - box.top;
    }),
  };
}"""

# Each shown line of the shell document from the top line down, with its top and bottom
# edges' widths and where it starts and ends.
_LINES = """() => [...document.getElementById("moxi-shell").children]
  .filter((node) => node.getClientRects().length > 0 && getComputedStyle(node).position !== "fixed")
  .map((node) => {
    const style = getComputedStyle(node);
    const box = node.getBoundingClientRect();
    return {name: node.id || node.className, top: parseFloat(style.borderTopWidth),
            bottom: parseFloat(style.borderBottomWidth), from: box.top, to: box.bottom};
  })"""

# The colour, weight and underline of the band's current page.
_CURRENT = """() => {
  const link = document.querySelector("#moxi-pages a[aria-current=page]");
  const probe = document.createElement("span");
  probe.style.color = "var(--moxi-accent)";
  document.body.append(probe);
  const accent = getComputedStyle(probe).color;
  probe.remove();
  const style = getComputedStyle(link);
  const line = getComputedStyle(link, "::after");
  return {text: link.textContent, accent, color: style.color, weight: style.fontWeight,
          under: [line.content, line.position, line.height, line.backgroundColor]};
}"""


def _show_lines(page, ids) -> None:
    """Shows each of the shell's lines named by `ids`, with words where it has none."""
    page.evaluate("""(ids) => { for (const id of ids) {
      const node = document.getElementById(id);
      node.hidden = false;
      if (!node.textContent.trim()) node.textContent = "Message";
    } }""", ids)


def _one_edge_each(page, what: str) -> None:
    """Between each two shown neighbours from the top line down there is one edge: the
    upper one's bottom edge, never also the lower one's top, and nothing between them."""
    lines = page.evaluate(_LINES)
    assert lines[0]["name"] == "moxi-top" and lines[0]["bottom"] == 1, (what, lines)
    for upper, lower in zip(lines, lines[1:]):
        assert lower["top"] == 0, (what, upper["name"], lower["name"], lines)
        assert upper["bottom"] == 1 or upper["name"].startswith("moxi-reads"), (what, upper, lines)
        assert lower["from"] == pytest.approx(upper["to"], abs=0.5), (what, upper, lower)


def test_the_top_line_is_52_px_with_its_bottom_edge_and_40_px_at_a_phones_width(ui_page):
    for width, height in ((1280, 52), (390, 40)):
        ui_page.set_viewport_size({"width": width, "height": 800})
        seen = ui_page.evaluate(_TOP_LINE)
        assert seen["height"] == pytest.approx(height, abs=0.5), (width, seen)
        assert seen["bottom"] == ["1px", "solid", seen["border"]], (width, seen)
        # Each part is centred in the line above its edge.
        assert all(abs(middle - (height - 1) / 2) <= 1.5 for middle in seen["middles"]), (width, seen)


def test_the_current_page_is_in_the_accent_at_600_with_an_underline_that_moves_nothing(ui_page):
    ui_page.set_viewport_size({"width": 1280, "height": 800})
    band = _band(ui_page)
    expect(band).to_be_visible()
    before = ui_page.evaluate(_NAME_BOXES)
    band.locator("a", has_text="Modules").click()
    expect(band.locator("a[aria-current=page]")).to_have_text("Modules")
    seen = ui_page.evaluate(_CURRENT)
    assert (seen["color"], seen["weight"]) == (seen["accent"], "600"), seen
    assert seen["under"] == ['""', "absolute", "2px", seen["accent"]], seen
    # The name at 600 and its underline move no name of the band.
    assert ui_page.evaluate(_NAME_BOXES)["boxes"] == before["boxes"]
    # At a phone's width the opened band is a list: the current page in the accent at 600,
    # with no underline.
    ui_page.set_viewport_size({"width": 390, "height": 800})
    _button(ui_page).click()
    expect(band).to_be_visible()
    seen = ui_page.evaluate(_CURRENT)
    assert (seen["color"], seen["weight"], seen["under"][0]) == (seen["accent"], "600", "none"), seen


def test_the_band_wraps_the_same_on_every_page(ui_page):
    # Narrow enough that the names wrap in every system's font, and wider than a phone.
    ui_page.set_viewport_size({"width": 740, "height": 800})
    band = _band(ui_page)
    expect(band).to_be_visible()
    first = ui_page.evaluate(_NAME_BOXES)["boxes"]
    assert len({box["top"] for box in first}) >= 2, "the band wraps at 740 px"
    for name in ("Fixture", "Modules", "Home"):
        band.locator("a", has_text=name).first.click()
        expect(band.locator("a[aria-current=page]")).to_have_text(name)
        assert ui_page.evaluate(_NAME_BOXES)["boxes"] == first, name


def test_each_line_under_the_top_line_shows_one_edge_shown_or_hidden(ui_page):
    for width in (1280, 390):
        ui_page.set_viewport_size({"width": width, "height": 800})
        band = _band(ui_page)
        if width == 390:
            _button(ui_page).click()
        expect(band).to_be_visible()
        _one_edge_each(ui_page, f"band shown at {width}")
        _button(ui_page).click()
        expect(band).to_be_hidden()
        _one_edge_each(ui_page, f"band hidden at {width}")
        _show_lines(ui_page, ["moxi-review"])
        _one_edge_each(ui_page, f"review line at {width}")
        _show_lines(ui_page, ["moxi-notice", "moxi-status", "moxi-band"])
        _one_edge_each(ui_page, f"every line at {width}")
        _button(ui_page).click()
        expect(band).to_be_visible()
        _one_edge_each(ui_page, f"every line and the band at {width}")
        ui_page.evaluate("""() => { for (const id of ["moxi-notice", "moxi-status", "moxi-band", "moxi-review"])
          document.getElementById(id).hidden = true; }""")
