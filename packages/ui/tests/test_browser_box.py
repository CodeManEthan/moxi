"""Home's box address on an install without the launcher. The address is Home, and
nothing of the box is drawn in its place."""

from __future__ import annotations

import pytest
from moxi import modules
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.timeout(90, method="thread")]

SENTENCE = "Nothing needs you."


@pytest.fixture(scope="module")
def ui_shell_options():
    """Every module but ui left out, so no other module's piece can stand in for the box."""
    return {"leave_out": [found.name for found in modules.scan() if found.name != "ui"]}


def test_a_box_address_is_home_and_draws_nothing_in_the_boxs_place(ui_page):
    for path in ("/m/ui/box/resume/sess-1", "/m/ui/box/name/planner", "/m/ui/box/project/billing-export"):
        ui_page.goto(path)
        expect(ui_page.locator("#moxi-pages-button")).to_contain_text("Home")
        expect(ui_page).to_have_title("Home - Moxi")
        expect(ui_page.locator("moxi-launcher-prompt")).to_have_count(0)
        expect(ui_page.get_by_text(SENTENCE)).to_be_visible()
        expect(ui_page.get_by_role("link", name="Resume")).to_have_count(0)
        expect(ui_page.get_by_role("button", name="Launch")).to_have_count(0)
        expect(ui_page.get_by_role("link", name="Start a session")).to_have_count(0)
    ui_page.locator("#moxi-pages-button").click()
    expect(ui_page.locator('#moxi-pages a[aria-current="page"]')).to_have_text("Home")


def test_a_path_that_is_not_a_box_address_is_not_home(ui_page):
    ui_page.goto("/m/ui/box/other/sess-1")
    expect(ui_page.locator("#moxi-pages-button")).to_contain_text("Pages")
    expect(ui_page.get_by_role("heading", name="Nothing is here")).to_be_visible()
    expect(ui_page.locator("moxi-launcher-prompt")).to_have_count(0)
