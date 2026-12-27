"""The launcher's piece on Home beside the shell's band of pages, in a browser, through a
real shell that starts the launcher's real page server: the box takes the caret as the
piece arrives, and a band the person opened before it arrived stays open.

The shell runs the fake slots in slots' place and a fake `claude` first on its `PATH`, so
nothing here can start a real session.
"""

from __future__ import annotations

import sys

import pytest
from playwright.sync_api import expect

import launcher_page_kit as kit

pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="the fake harness is a script run by its #! line")]


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    return kit.Harness(tmp_path_factory.mktemp("fake-harness"))


@pytest.fixture(scope="module")
def on_path(harness):
    """The fake harness first on `PATH` for every shell this module starts."""
    with kit.first_on_path(harness.bin):
        yield


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory, on_path):
    fake = kit.FakeSlots(tmp_path_factory.mktemp("fake-slots"))
    fake.script(placed=2, slots=kit.free(2))
    return fake.options()


@pytest.fixture(autouse=True)
def own_dir(ui_shell):
    """Home opens on a folder of the test's own, so it fills nothing from another test's launch."""
    return kit.fresh_place(ui_shell)


def test_home_with_nothing_open_puts_the_caret_in_the_box(ui_page):
    piece = kit.open_home(ui_page)
    expect(piece.locator("textarea")).to_be_focused()
    # The band lies under the top line, shown, and takes no focus.
    expect(ui_page.locator("#moxi-pages")).to_be_visible()


@pytest.mark.parametrize("width", [1440, 700])
def test_the_home_link_puts_the_caret_in_the_box(ui_page, width):
    ui_page.set_viewport_size({"width": width, "height": 800})
    ui_page.goto("/m/ui/modules")
    band = ui_page.locator("#moxi-pages")
    pages = ui_page.locator("#moxi-pages-button")
    if width == 700:
        pages.click()

    home = band.get_by_role("link", name="Home", exact=True)
    script = "**/m/launcher/prompt.js*"
    held = []
    ui_page.route(script, lambda route: held.append(route), times=1)
    with ui_page.expect_request(script):
        home.click()
    expect(pages if width == 700 else home).to_be_focused(timeout=5000)
    held.pop().fallback()
    expect(kit.home_prompt(ui_page).locator("textarea")).to_be_focused(timeout=5000)


def test_the_box_put_back_on_home_leaves_focus_on_settings(ui_page):
    box = kit.open_home(ui_page).locator("textarea")
    settings = ui_page.get_by_role("link", name="Settings", exact=True)
    settings.focus()
    expect(settings).to_be_focused(timeout=5000)

    home = ui_page.locator("moxi-ui-home")
    modules = home.evaluate_handle("home => home.modules")
    home.evaluate("""(home, modules) => {
        home.modules = modules.filter(module => module.name !== "launcher");
    }""", modules)
    expect(box).to_have_count(0)
    expect(settings).to_be_focused(timeout=5000)

    home.evaluate("(home, modules) => { home.modules = modules; }", modules)
    expect(box).to_be_visible()
    expect(settings).to_be_focused(timeout=5000)


def test_a_band_opened_before_the_piece_arrives_stays_open_as_the_box_takes_the_caret(ui_page):
    held, released = [], []

    def hold(route) -> None:
        if released:
            route.fallback()
        else:
            held.append(route)

    # At a phone's width the band starts hidden and its button opens it. Everything of the
    # launcher's waits, the piece's script and its reads, until the band is open.
    ui_page.set_viewport_size({"width": 700, "height": 800})
    ui_page.route("**/m/launcher/**", hold)
    with ui_page.expect_request("**/m/launcher/**"):
        ui_page.goto("/m/ui/")
    expect(ui_page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")).to_be_attached()
    band = ui_page.locator("#moxi-pages")
    ui_page.locator("#moxi-pages-button").click()
    expect(band).to_be_visible()
    assert held, "nothing of the launcher's was held when the band opened"
    expect(kit.home_prompt(ui_page).locator("textarea")).to_have_count(0)
    released.append(True)
    for route in held:
        route.fallback()
    box = kit.home_prompt(ui_page).locator("textarea")
    expect(box).to_be_focused()
    expect(band).to_be_visible()
    band.locator("a[data-module=ui][data-route=modules]").click()
    expect(ui_page.locator("#moxi-panel > moxi-ui-page")).to_have_attribute("route", "modules")
    expect(band).to_be_hidden()
