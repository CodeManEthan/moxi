"""The Loadout shelf, reading pane and desk acts in a real browser.

These replace the retired harness grid's browser questions. Each check starts the real
shell and page servers against a seeded, fenced home.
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
    return kit.shell_options(tmp_path_factory)


@pytest.fixture
def world(ui_shells, ui_shell_options, ui_contexts):
    shell = ui_shells(**ui_shell_options)
    loadout_dir = kit.seed(shell, projects=True)
    page = ui_contexts(shell).pages[0]
    yield SimpleNamespace(shell=shell, page=page, dir=loadout_dir,
                          home=Path(shell.env["HOME"]))
    shell.stop()


def shelf_row(panel, name: str):
    return panel.get_by_role("button", name=re.compile(rf"^{re.escape(name)}(?:agent|hook|permission|MCP|\s)"))


def test_shelf_leads_with_needs_and_groups_every_source(world):
    panel = kit.open_page(world.page)
    needs = panel.locator('[data-group="placed"]')
    expect(needs).to_contain_text("What needs you")
    expect(needs.locator('[data-line="verdict"]')).to_have_text("2 items need you")
    expect(needs.locator(".prob")).to_have_count(2)
    expect(panel.get_by_role("heading", name="Yours")).to_be_visible()
    expect(panel.get_by_role("heading", name=re.compile("Held by projects"))).to_be_visible()
    expect(shelf_row(panel, "tidy-notes")).to_contain_text("A skill.")
    expect(shelf_row(panel, "tidy-notes")).to_contain_text("Not committed yet")
    expect(panel.get_by_role("button", name=re.compile("Global instructions"))).to_be_visible()


def test_lens_find_and_claude_only_shape_the_shelf(world):
    panel = kit.open_page(world.page)
    panel.get_by_label("Show").select_option("codex")
    expect(panel.locator(".legend")).to_have_text(
        re.compile(r"Codex gets \d+ of your \d+ skills\. Dimmed items are not given to it\."))
    expect(shelf_row(panel, "write-changelog")).to_have_class(re.compile("dimmed"))
    panel.get_by_label("Find").fill("tidy")
    expect(panel.locator("button[data-shelf-row]")).to_have_count(2)  # Global, then tidy-notes.
    panel.get_by_label("Find").fill("")
    panel.get_by_role("button", name=re.compile("Claude only")).click()
    expect(panel.locator("button[data-shelf-row]")).to_have_count(1)  # Global stays first.
    expect(panel.locator(".empty-shelf")).to_have_text("No items match.")


def test_item_opens_in_the_reading_pane_with_lanes_tabs_and_document(world):
    panel = kit.open_page(world.page)
    shelf_row(panel, "code-reviewer").click()
    frame = panel.locator("moxi-ui-frame")
    expect(frame).to_have_attribute("open", "")
    pane = panel.locator('[slot="pane"]')
    expect(pane.get_by_role("heading", name="code-reviewer")).to_be_visible()
    expect(pane).to_contain_text("When agents load it")
    expect(pane.locator(".lane")).to_have_count(3)
    expect(pane.get_by_role("tab", name="Codex")).to_be_visible()
    pane.get_by_role("tab", name="Codex").click()
    expect(world.page).to_have_url(re.compile(r"/m/loadout/item/user/agent/code-reviewer/as/codex$"))
    expect(pane.locator("moxi-ui-markdown")).to_be_visible()
    pane.get_by_role("button", name="Close").click()
    expect(frame).not_to_have_attribute("open", "")


def test_global_and_project_routes_survive_a_reload(world):
    panel = kit.open_page(world.page, "global/as/codex")
    pane = panel.locator('[slot="pane"]')
    expect(pane.get_by_role("heading", name="global", exact=True)).to_be_visible()
    expect(pane.get_by_role("tab", name="Codex")).to_be_visible()
    world.page.reload()
    expect(panel.locator("moxi-ui-frame")).to_have_attribute("open", "")

    panel = kit.open_page(world.page, "project/atlas-api")
    expect(panel.locator('[data-part="filter"]')).to_contain_text(
        "what sessions in ~/code/atlas-api load")
    expect(panel.get_by_role("heading", name=re.compile("Held by projects"))).to_be_visible()
    expect(panel.locator('[data-group="folder"]')).to_have_count(0)


def test_pop_out_route_is_the_reading_pane_without_acts(world):
    world.page.goto("/w/loadout/item/user/skill/tidy-notes")
    panel = world.page.locator("#moxi-panel > moxi-loadout-page")
    pane = panel.locator('[slot="pane"]')
    expect(pane.get_by_role("heading", name="tidy-notes")).to_be_visible()
    expect(panel.locator("moxi-ui-frame")).to_have_attribute("windowed", "")
    expect(pane.get_by_role("button", name="Pop out")).to_have_count(0)
    expect(pane.locator('[data-action="turn-off"], [data-action="remove"]')).to_have_count(0)


def test_add_opens_in_the_pane_and_lists_unlisted_files_first(world):
    panel = kit.open_page(world.page)
    panel.get_by_role("button", name="Add…").click()
    pane = panel.locator('[slot="pane"]')
    expect(pane.get_by_role("heading", name="Add to loadout")).to_be_visible()
    expect(pane.get_by_label("Kind")).to_be_visible()
    expect(pane.get_by_label("Name")).to_be_visible()
    # A direct address prefills the file that the folder read found.
    panel = kit.open_page(world.page, "add/skill/bump-version")
    expect(panel.locator('[slot="pane"]')).to_contain_text("bump-version")
    expect(panel.locator('[slot="pane"]').get_by_label("For")).to_have_value("")


def test_replace_remove_and_global_off_use_the_shared_confirm_sheet(world):
    panel = kit.open_page(world.page)
    panel.locator('[data-group="placed"] [data-action="replace"]').click()
    sheet = world.page.locator("body > moxi-ui-confirm")
    expect(sheet).to_contain_text("Put loadout's version of code-reviewer back for Codex?")
    expect(world.page).to_have_url(re.compile(r"/m/loadout/?$"))
    sheet.get_by_role("button", name="Cancel").click()

    shelf_row(panel, "tidy-notes").click()
    panel.locator('[slot="pane"]').get_by_role("button", name=re.compile(r"^Remove")).click()
    expect(world.page.locator("body > moxi-ui-confirm")).to_contain_text("Remove")
    world.page.locator("body > moxi-ui-confirm").get_by_role("button", name="Cancel").click()

    panel = kit.open_page(world.page, "global")
    panel.locator('[slot="pane"]').get_by_role("button", name="Turn off", exact=True).click()
    expect(world.page.locator("body > moxi-ui-confirm")).to_contain_text("Turn off")
    world.page.locator("body > moxi-ui-confirm").get_by_role("button", name="Cancel").click()


@pytest.mark.parametrize(("width", "colour"), [
    (1280, "light"), (760, "dark"), (390, "light"), (390, "dark"),
])
def test_wide_small_desk_and_phone_width_have_no_horizontal_spill(world, width, colour):
    world.page.set_viewport_size({"width": width, "height": 860})
    world.page.emulate_media(color_scheme=colour)
    panel = kit.open_page(world.page)
    shelf_row(panel, "tidy-notes").click()
    expect(panel.locator('[slot="pane"]')).to_be_visible()
    assert world.page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if width <= 720:
        expect(panel.locator(".shelf-list")).not_to_be_visible()
        expect(panel.locator("moxi-ui-frame").get_by_role("button", name="‹ Loadout")).to_be_visible()
        expect(panel.locator(".sort")).not_to_be_visible()
    else:
        expect(panel.locator(".shelf-list")).to_be_visible()


def test_turn_off_runs_as_a_page_job_and_refreshes_the_lane(world):
    panel = kit.open_page(world.page)
    shelf_row(panel, "tidy-notes").click()
    pane = panel.locator('[slot="pane"]')
    lane = pane.locator('[data-part="opened"] .r[data-harness="codex"]')
    lane.get_by_role("button", name="Turn off").click()
    toast = world.page.locator("moxi-ui-toasts")
    expect(toast.get_by_role("button", name="Undo")).to_be_visible()
    expect(toast.locator(".said")).to_have_text(
        "moxi loadout disable skill:tidy-notes@codex --user: done")
    expect(lane.get_by_role("button", name="Turn on")).to_be_visible(timeout=70_000)
    manifest = (world.dir / "loadout.toml").read_text(encoding="utf-8")
    assert "skill:tidy-notes@codex" in manifest
