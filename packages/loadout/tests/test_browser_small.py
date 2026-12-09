"""The Loadout shelf on the small install: core, ui and loadout only.

Optional project and repository facts disappear, while loadout's own shelf and reading
pane still answer which harnesses receive an item and what each harness reads.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from types import SimpleNamespace

import page_kit as kit
import pytest
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="loadout's page is checked in a browser on Linux; "
                                        "Windows and macOS runs are owed")]


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory) -> dict:
    return kit.small_options(tmp_path_factory)


@pytest.fixture
def world(ui_shells, ui_shell_options, ui_contexts):
    shell = ui_shells(**ui_shell_options)
    loadout_dir = kit.seed(shell, projects=False)
    page = ui_contexts(shell).pages[0]
    yield SimpleNamespace(shell=shell, page=page, dir=loadout_dir,
                          home=Path(shell.env["HOME"]))
    shell.stop()


def shelf_row(panel, name: str):
    return panel.get_by_role(
        "button", name=re.compile(rf"^{re.escape(name)}(?:agent|hook|permission|MCP|\s)"))


def test_small_install_keeps_the_shelf_and_omits_optional_module_controls(world):
    panel = kit.open_page(world.page)
    expect(panel.get_by_role("heading", name="Yours")).to_be_visible()
    expect(shelf_row(panel, "tidy-notes")).to_be_visible()
    expect(panel.locator('[data-action="project-page"]')).to_have_count(0)
    expect(panel).not_to_contain_text("moxi install projects")


def test_small_install_reads_an_item_and_its_harness_lanes(world):
    panel = kit.open_page(world.page)
    shelf_row(panel, "tidy-notes").click()
    pane = panel.locator('[slot="pane"]')
    expect(pane.get_by_role("heading", name="tidy-notes")).to_be_visible()
    expect(pane.locator(".lane")).to_have_count(3)
    expect(pane.get_by_role("tab", name="Codex")).to_be_visible()
    expect(pane.locator("moxi-ui-markdown")).to_be_visible()


@pytest.mark.parametrize(("width", "colour"), [
    (1280, "light"), (1280, "dark"), (390, "light"), (390, "dark"),
])
def test_small_install_fits_desk_and_phone_in_both_schemes(world, width, colour):
    world.page.set_viewport_size({"width": width, "height": 860})
    world.page.emulate_media(color_scheme=colour)
    panel = kit.open_page(world.page)
    shelf_row(panel, "tidy-notes").click()
    expect(panel.locator('[slot="pane"]')).to_be_visible()
    assert world.page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if width == 390:
        expect(panel.locator(".shelf-list")).not_to_be_visible()
        expect(panel.locator("moxi-ui-frame").get_by_role("button", name="‹ Loadout")).to_be_visible()
    else:
        expect(panel.locator(".shelf-list")).to_be_visible()
