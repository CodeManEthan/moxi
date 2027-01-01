"""The place button's path wraps as one label, and the preset line separates adjacent items."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import presets

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]


@pytest.fixture(scope="module")
def shell(ui_shells, tmp_path_factory):
    harness = kit.Harness(tmp_path_factory.mktemp("fake-harness"))
    with kit.first_on_path(harness.bin):
        shell = ui_shells(leave_out=["projects", "notes", "comms"])
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[project.writer]\nharness = "claude"\n')
    return shell


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


def pick_path(piece, path: str):
    place = piece.get_by_role("button", name=re.compile(r"^Where it works:"))
    place.click()
    find = piece.get_by_role("combobox", name="Find an agent or a place, or type a folder path")
    find.fill(path)
    find.press("Enter")
    expect(place).to_have_attribute("title", path)
    return place


def path_rects(place, prefix: str, leaf: str) -> list[list[dict]]:
    """Read the rendered fragments of each part of the path by its text."""
    return place.evaluate("""(button, parts) => {
      const nodes = document.createTreeWalker(button, NodeFilter.SHOW_TEXT);
      const fragments = new Map();
      const range = document.createRange();
      for (let node = nodes.nextNode(); node; node = nodes.nextNode()) {
        if (!parts.includes(node.textContent)) continue;
        range.selectNodeContents(node);
        fragments.set(node.textContent, Array.from(range.getClientRects(), rect => ({
          left: rect.left, right: rect.right, top: rect.top,
        })));
      }
      return parts.map(part => fragments.get(part) ?? []);
    }""", [prefix, leaf])


@pytest.mark.parametrize("width", [390, 1280])
def test_a_wrapping_place_path_keeps_its_prefix_on_the_first_line(page, width):
    page.set_viewport_size({"width": width, "height": 900})
    piece = kit.open_home(page)
    leaf = "quarterly-report-" * 12 + "archive"
    place = pick_path(piece, f"~/work/reports/{leaf}")

    prefix_rects, leaf_rects = path_rects(place, "~/…/", leaf)
    assert len({rect["top"] for rect in leaf_rects}) > 1, leaf_rects
    assert len(prefix_rects) == 1, prefix_rects
    assert prefix_rects[0]["top"] == pytest.approx(leaf_rects[0]["top"], abs=0.5)


def test_a_place_path_has_no_gap_between_parent_and_leaf(page):
    piece = kit.open_home(page)
    place = pick_path(piece, "~/work/notes")

    [prefix], [leaf] = path_rects(place, "~/work/", "notes")
    assert prefix["top"] == pytest.approx(leaf["top"], abs=0.5)
    assert prefix["right"] == pytest.approx(leaf["left"], abs=0.5)


@pytest.mark.parametrize("with_fill", [False, True], ids=["project-only", "project-and-fill"])
def test_the_preset_line_has_a_separator_only_between_items(page, *, with_fill):
    last = {"state": "up", "at": None, "harness": None, "values": []}
    if with_fill:
        last.update(at="2026-01-01T09:00:00.000000Z", harness="claude",
                    values=[{"name": "native_name", "value": "helper", "items": None}])
    page.route(re.compile(r"/m/launcher/api/last\?"), lambda route: route.fulfill(json=last))
    piece = kit.open_home(page)
    pick_path(piece, "~/work/notes")

    line = piece.locator(".above")
    project = line.get_by_role("button", name="Project preset none")
    expect(project).to_be_visible()
    # What was filled is counted on the Options word and listed in Options, not on the line.
    expect(piece.locator(".opt")).to_have_text("Options · 1 from last launch" if with_fill else "Options")
    expect(line.get_by_role("button", name=re.compile(r"^From last launch"))).to_have_count(0)
    expect(line.locator(":scope > :first-child")).to_contain_text("Project preset")
    expect(line.get_by_text("·", exact=True)).to_have_count(0)
