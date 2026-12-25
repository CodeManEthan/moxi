"""Home's side panels. With no section, Home is unchanged at a wide window and a narrow
one. With a section on each side, Home at 1440 shows both: each toggle closes its side
to a 44 px strip, the page area is the window less what the sides take, and Home's
column follows that area. `panels.shows("needs")` is true only while the right side is
docked open.

The sections arrive on `moxi-panel-sections` after Home is in the page. No installed
module sends that, so a person sees nothing of either side."""

from __future__ import annotations

import json
import re

import fixture_kit
import pytest
from moxi import modules
from moxi_ui.testing.browser import press, settled
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]

_COLUMN = 680
_DESK = 1120
_GUTTER = 64
_LEFT = 280
_RIGHT = 340
_STRIP = 44
# A new server's first Home reads every module's scripts: 25 to 28 s on a Windows machine.
_FIRST_HOME_MS = 60_000

_SEED = """(needs) => window.dispatchEvent(new CustomEvent("moxi-panel-sections", {detail: {
  needs,
  sections: [
    {side: "left", id: "fixture-left", title: "Fixture left", icon: "time", order: 0},
    {side: "right", id: "fixture-right", title: "Fixture right", icon: "start", order: 0, count: 2},
    {side: "right", id: "fixture-live", title: "Fixture live", icon: "done", order: 1}
  ]
}}))"""

_SHOWS = """async () => {
  const {panels} = await import("/m/ui/client.js");
  return {
    needs: panels.shows("needs"), live: panels.shows("live"), all: panels.shows("all"),
    other: panels.shows("other"),
  };
}"""

_OPEN = """async (section) => {
  const {panels} = await import("/m/ui/client.js");
  return panels.open(section);
}"""


def _near(got: float, want: float, what: str) -> None:
    assert abs(got - want) <= 1.5, f"{what}: {got} is not {want}"


def _open(page, width: int) -> None:
    """Home, `width` px wide, with the column in the page."""
    page.set_viewport_size({"width": width, "height": 900})
    page.goto("/m/ui/")
    expect(page.locator("moxi-ui-home")).to_be_attached()
    settled(page, wait_ms=_FIRST_HOME_MS)


def _seed(page, needs: int = 0) -> None:
    page.evaluate(_SEED, needs)


def _theme(page, mode: str) -> None:
    page.evaluate(
        """(mode) => {
          document.documentElement.dataset.theme = mode;
          document.documentElement.dataset.themeName = "plain";
        }""",
        mode,
    )


def _kept(page, *, left_open: bool, right_open: bool, left: int = _LEFT, right: int = _RIGHT) -> None:
    page.evaluate(
        """(item) => localStorage.setItem("moxi-ui-panels", item)""",
        json.dumps({"left": {"open": left_open, "width": left},
                    "right": {"open": right_open, "width": right}}),
    )


def _shows(page) -> dict:
    return page.evaluate(_SHOWS)


def _pose(page, side: str) -> str:
    return page.locator(f"#moxi-side-{side}").get_attribute("data-pose") or ""


def _expect_side(page, side: str, width: float) -> None:
    box = page.locator(f"#moxi-side-{side}").bounding_box()
    assert box is not None
    _near(box["width"], width, f"{side} width")


def _expect_area(page, taken: float) -> None:
    inner = page.evaluate("window.innerWidth")
    area = page.locator(".moxi-page-area").bounding_box()
    assert area is not None
    _near(area["width"], inner - taken, "page area")


def _expect_column(page, reserve: float = 0, named: int = _COLUMN) -> None:
    """Home's column is centred in the page area less `reserve`, at most `named` px wide."""
    area = page.locator(".moxi-page-area").bounding_box()
    home = page.locator("moxi-ui-home").bounding_box()
    assert area is not None and home is not None
    room = area["width"] - reserve - _GUTTER
    _near(home["width"], min(named, max(0, room)), "column width")
    _near(home["x"] + home["width"] / 2, area["x"] + (area["width"] - reserve) / 2, "column centre")


def _pinned(page):
    return page.get_by_role("button", name="Pinned")


def _needs(page):
    return page.get_by_role("button", name=re.compile(r"^Needs you"))


def _options(page, width: int) -> None:
    """A piece inside the spot says its options panel is `width` px, as the fixture does."""
    page.locator("moxi-ui-home").locator(".spot").evaluate(
        """(section, width) => {
          const host = section.firstElementChild;
          let piece = host.querySelector("[data-options]");
          if (piece === null) {
            piece = document.createElement("div");
            piece.dataset.options = "";
            host.append(piece);
          }
          piece.dispatchEvent(new CustomEvent("moxi-home-side", {
            detail: { width }, bubbles: true, composed: true,
          }));
        }""",
        width,
    )


def _expect_plain(page) -> None:
    """No side is drawn, and the panel is the shell's own child, as before."""
    expect(page.locator("#moxi-shell")).not_to_have_attribute("data-panels", "")
    expect(page.locator(".moxi-side")).to_have_count(0)
    expect(_pinned(page)).to_have_count(0)
    expect(_needs(page)).to_have_count(0)
    parent = page.evaluate(
        """() => {
          const panel = document.querySelector("#moxi-panel");
          return panel.parentElement && panel.parentElement.id;
        }""")
    assert parent == "moxi-shell"
    assert _shows(page) == {"needs": False, "live": False, "all": False, "other": False}


def test_with_no_section_home_is_unchanged_at_a_wide_window_and_a_narrow_one(ui_page):
    _open(ui_page, 1440)
    _expect_plain(ui_page)
    home = ui_page.locator("moxi-ui-home").bounding_box()
    inner = ui_page.evaluate("window.innerWidth")
    assert home is not None
    _near(home["width"], _COLUMN, "column")
    _near(home["x"] + home["width"] / 2, inner / 2, "centre")
    ui_page.set_viewport_size({"width": 390, "height": 900})
    _expect_plain(ui_page)
    expect(ui_page.locator("moxi-ui-home")).to_be_visible()


def test_at_1440_each_toggle_closes_its_side_and_the_column_follows_the_page_area(ui_page):
    _open(ui_page, 1440)
    _seed(ui_page, 4)
    expect(ui_page.locator("#moxi-shell")).to_have_attribute("data-panels", "")
    expect(ui_page.locator("#moxi-side-left")).to_have_attribute("data-pose", "docked")
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "strip")
    _expect_side(ui_page, "left", _LEFT)
    _expect_side(ui_page, "right", _STRIP)
    _expect_area(ui_page, _LEFT + _STRIP)
    _expect_column(ui_page)
    assert _shows(ui_page)["needs"] is False
    # The count is the amber of the theme, and only while it is above 0.
    expect(ui_page.locator(".moxi-panel-count")).to_be_visible()
    expect(ui_page.locator(".moxi-panel-count")).to_have_text(re.compile(r"4"))
    assert ui_page.evaluate(
        """() => {
          const count = document.querySelector(".moxi-panel-count");
          const probe = document.createElement("span");
          probe.style.color = "var(--moxi-state-yours)";
          document.body.append(probe);
          const want = getComputedStyle(probe).color;
          probe.remove();
          return getComputedStyle(count).color === want;
        }""")

    ui_page.evaluate(
        """() => {
          window.__panelShown = [];
          addEventListener("moxi-panels-shown", (event) => window.__panelShown.push(event.detail));
        }""")
    press(_needs(ui_page))
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "docked")
    _expect_side(ui_page, "right", _RIGHT)
    _expect_area(ui_page, _LEFT + _RIGHT)
    _expect_column(ui_page)
    assert _shows(ui_page) == {"needs": True, "live": False, "all": False, "other": False}
    assert {"section": "needs", "shows": True} in ui_page.evaluate("window.__panelShown")
    expect(ui_page.locator("#moxi-side-right")).to_contain_text("Fixture right")

    press(_pinned(ui_page))
    expect(ui_page.locator("#moxi-side-left")).to_have_attribute("data-pose", "strip")
    _expect_side(ui_page, "left", _STRIP)
    _expect_area(ui_page, _STRIP + _RIGHT)
    _expect_column(ui_page)

    press(_needs(ui_page))
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "strip")
    assert _shows(ui_page)["needs"] is False
    _expect_area(ui_page, _STRIP + _STRIP)
    _expect_column(ui_page)

    # Open again, and the right side narrows the column once the room is under 680.
    press(_pinned(ui_page))
    press(_needs(ui_page))
    ui_page.set_viewport_size({"width": 1280, "height": 900})
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "docked")
    _expect_area(ui_page, _LEFT + _RIGHT)
    _expect_column(ui_page)


def test_the_strip_is_one_tab_stop_and_its_arrows_wrap(ui_page):
    _open(ui_page, 1440)
    _seed(ui_page, 0)
    press(_pinned(ui_page))
    expect(ui_page.locator("#moxi-side-left")).to_have_attribute("data-pose", "strip")
    right = ui_page.locator("#moxi-side-right .moxi-strip").get_by_role("button")
    expect(right).to_have_count(2)
    assert ui_page.evaluate(
        """() => [...document.querySelectorAll("#moxi-side-right .moxi-strip button")]
          .map((button) => button.tabIndex)""") == [0, -1]
    right.nth(0).focus()
    ui_page.keyboard.press("Tab")
    expect(right.nth(1)).not_to_be_focused()
    right.nth(0).focus()
    ui_page.keyboard.press("ArrowDown")
    expect(right.nth(1)).to_be_focused()
    ui_page.keyboard.press("ArrowDown")
    expect(right.nth(0)).to_be_focused()
    ui_page.keyboard.press("ArrowUp")
    expect(right.nth(1)).to_be_focused()
    ui_page.keyboard.press("Enter")
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "docked")
    assert _shows(ui_page)["needs"] is True


def test_the_separator_moves_16_px_and_a_double_click_restores_the_width(ui_page):
    _open(ui_page, 1440)
    _seed(ui_page, 0)
    sep = ui_page.locator("#moxi-side-left .moxi-sep")
    sep.focus()
    ui_page.keyboard.press("ArrowRight")
    _expect_side(ui_page, "left", _LEFT + 16)
    sep.dblclick()
    _expect_side(ui_page, "left", _LEFT)
    sep.focus()
    ui_page.keyboard.press("ArrowLeft")
    _expect_side(ui_page, "left", _LEFT - 16)
    ui_page.reload()
    expect(ui_page.locator("moxi-ui-home")).to_be_attached()
    settled(ui_page)
    _seed(ui_page, 0)
    expect(ui_page.locator("#moxi-side-left")).to_have_attribute("data-pose", "docked")
    _expect_side(ui_page, "left", _LEFT - 16)


def test_a_side_scrolls_only_its_content_and_its_separator_stays_at_the_edge(ui_page):
    _open(ui_page, 1440)
    _kept(ui_page, left_open=True, right_open=True)
    ui_page.reload()
    expect(ui_page.locator("moxi-ui-home")).to_be_attached()
    settled(ui_page)
    _seed(ui_page, 0)
    for side in ("left", "right"):
        aside = ui_page.locator(f"#moxi-side-{side}")
        expect(aside).to_have_attribute("data-pose", "docked")
        got = aside.evaluate(
            """(aside) => {
              const open = aside.querySelector(".moxi-open");
              const tall = document.createElement("div");
              tall.style.height = "3000px";
              open.append(tall);
              open.scrollTop = 1500;
              const sep = aside.querySelector(".moxi-sep").getBoundingClientRect();
              const box = aside.getBoundingClientRect();
              const middle = box.top + box.height / 2;
              return {
                scrolled: open.scrollTop,
                sideways: open.scrollWidth - open.clientWidth,
                bars: getComputedStyle(aside).overflow,
                top: sep.top - box.top, bottom: sep.bottom - box.bottom,
                grabs: [sep.left + 1, sep.right - 1].map(
                  (x) => document.elementFromPoint(x, middle)?.className),
              };
            }""")
        assert got["scrolled"] == 1500, (side, got)
        assert got["bars"] == "visible", (side, got)
        assert got["sideways"] == 0, (side, got)
        _near(got["top"], 0, f"{side} separator top")
        _near(got["bottom"], 0, f"{side} separator bottom")
        assert got["grabs"] == ["moxi-sep", "moxi-sep"], (side, got)


def test_opening_the_right_side_is_a_call_and_a_covered_side_does_not_count(ui_page):
    _open(ui_page, 1440)
    _seed(ui_page, 0)
    assert ui_page.evaluate(_OPEN, "needs") is True
    expect(ui_page.locator("#moxi-side-right")).to_be_focused()
    assert _shows(ui_page)["needs"] is True
    assert ui_page.evaluate(_OPEN, "live") is True
    shows = _shows(ui_page)
    assert shows["needs"] is False and shows["live"] is True and shows["all"] is False
    assert ui_page.evaluate(_OPEN, "all") is True
    shows = _shows(ui_page)
    assert shows["live"] is True and shows["all"] is True and shows["needs"] is False
    assert ui_page.evaluate(_OPEN, "other") is False
    # The options panel covers the right side, so the call and the toggle do nothing.
    _options(ui_page, 400)
    assert _shows(ui_page)["all"] is False
    assert ui_page.evaluate(_OPEN, "needs") is False
    pose = _pose(ui_page, "right")
    press(_needs(ui_page))
    assert _pose(ui_page, "right") == pose
    # 400 px of options over a 340 px side leaves 60, and the column moves while 700 px remain.
    _expect_area(ui_page, _LEFT + _RIGHT)
    pad = ui_page.locator("#moxi-panel").evaluate("el => getComputedStyle(el).paddingRight")
    assert pad == "92px"
    _expect_column(ui_page, 60)


def test_at_1024_the_opened_right_side_lies_over_and_escape_closes_it(ui_page):
    _open(ui_page, 1024)
    _seed(ui_page, 0)
    expect(ui_page.locator("#moxi-side-left")).to_have_attribute("data-pose", "docked")
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "strip")
    _expect_area(ui_page, _LEFT + _STRIP)
    _expect_column(ui_page)
    press(_needs(ui_page))
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "over")
    expect(ui_page.locator(".moxi-panel-backdrop")).to_be_hidden()
    _expect_area(ui_page, _LEFT)
    assert _shows(ui_page)["needs"] is False
    ui_page.keyboard.press("Escape")
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "strip")
    # A click outside closes it too, and the close is kept.
    press(_needs(ui_page))
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "over")
    ui_page.locator("moxi-ui-home").click()
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "strip")
    ui_page.reload()
    expect(ui_page.locator("moxi-ui-home")).to_be_attached()
    settled(ui_page)
    _seed(ui_page, 0)
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "strip")


def test_from_721_to_1023_an_opened_side_lies_over_a_dim_page_and_starts_closed(ui_page):
    _open(ui_page, 1440)
    _seed(ui_page, 0)
    press(_needs(ui_page))
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "docked")
    ui_page.set_viewport_size({"width": 900, "height": 900})
    ui_page.reload()
    expect(ui_page.locator("moxi-ui-home")).to_be_attached()
    settled(ui_page)
    _seed(ui_page, 0)
    expect(ui_page.locator("#moxi-side-left")).to_have_attribute("data-pose", "strip")
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "strip")
    _expect_area(ui_page, _STRIP + _STRIP)
    assert _shows(ui_page)["needs"] is False
    press(_needs(ui_page))
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "over")
    expect(ui_page.locator(".moxi-panel-backdrop")).to_be_visible()
    _expect_area(ui_page, _STRIP)
    assert _shows(ui_page)["needs"] is False
    ui_page.keyboard.press("Escape")
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "strip")
    expect(ui_page.locator(".moxi-panel-backdrop")).to_be_hidden()
    press(_needs(ui_page))
    ui_page.locator(".moxi-panel-backdrop").click()
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "strip")
    ui_page.set_viewport_size({"width": 721, "height": 900})
    expect(ui_page.locator("#moxi-side-left")).to_have_attribute("data-pose", "strip")


def test_at_720_and_under_a_section_draws_nothing(ui_page):
    for width in (720, 390):
        _open(ui_page, width)
        _seed(ui_page, 4)
        _expect_plain(ui_page)


def test_options_that_leave_under_700_px_do_not_move_the_column(ui_page):
    _open(ui_page, 1024)
    _seed(ui_page, 0)
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "strip")
    _options(ui_page, 400)
    assert _shows(ui_page)["needs"] is False
    press(_needs(ui_page))
    assert _pose(ui_page, "right") == "strip"
    pad = ui_page.locator("#moxi-panel").evaluate("el => getComputedStyle(el).paddingRight")
    assert pad == "32px"
    _expect_area(ui_page, _LEFT + _STRIP)
    _expect_column(ui_page, 0)


def test_other_routes_draw_no_panels_and_a_box_address_does(ui_page):
    _open(ui_page, 1440)
    _seed(ui_page, 0)
    expect(ui_page.locator("#moxi-shell")).to_have_attribute("data-panels", "")
    ui_page.locator("#moxi-pages").get_by_role("link", name="Modules").click()
    expect(ui_page.locator("moxi-ui-modules")).to_be_visible()
    _expect_plain(ui_page)
    assert ui_page.evaluate(_OPEN, "needs") is False
    ui_page.locator("#moxi-pages").get_by_role("link", name="Home").click()
    expect(ui_page.locator("moxi-ui-home")).to_be_visible()
    expect(ui_page.locator("#moxi-shell")).to_have_attribute("data-panels", "")
    ui_page.goto("/w/ui/")
    expect(ui_page.locator("moxi-ui-home")).to_be_attached()
    settled(ui_page)
    _seed(ui_page, 0)
    _expect_plain(ui_page)
    ui_page.goto("/m/ui/box/resume/sess-1")
    expect(ui_page.locator("moxi-ui-home")).to_be_attached()
    settled(ui_page)
    _seed(ui_page, 0)
    expect(ui_page.locator("#moxi-shell")).to_have_attribute("data-panels", "")
    expect(ui_page.locator("#moxi-side-left")).to_have_attribute("data-pose", "docked")


def test_a_wide_window_keeps_what_was_open_and_a_narrow_load_does_not_apply_it(ui_page):
    _open(ui_page, 1440)
    _seed(ui_page, 0)
    press(_needs(ui_page))
    press(_pinned(ui_page))
    ui_page.reload()
    expect(ui_page.locator("moxi-ui-home")).to_be_attached()
    settled(ui_page)
    _seed(ui_page, 0)
    expect(ui_page.locator("#moxi-side-left")).to_have_attribute("data-pose", "strip")
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "docked")
    _kept(ui_page, left_open=True, right_open=True)
    ui_page.set_viewport_size({"width": 800, "height": 900})
    ui_page.reload()
    expect(ui_page.locator("moxi-ui-home")).to_be_attached()
    settled(ui_page)
    _seed(ui_page, 0)
    expect(ui_page.locator("#moxi-side-left")).to_have_attribute("data-pose", "strip")
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "strip")


def test_a_side_opened_in_a_wide_window_is_closed_once_the_window_narrows(ui_page):
    _open(ui_page, 1440)
    _seed(ui_page, 0)
    press(_needs(ui_page))
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "docked")
    ui_page.set_viewport_size({"width": 900, "height": 900})
    expect(ui_page.locator("#moxi-side-left")).to_have_attribute("data-pose", "strip")
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "strip")
    press(_needs(ui_page))
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "over")
    # Through a phone's width and back, both are closed again; a wide window has its own.
    ui_page.set_viewport_size({"width": 700, "height": 900})
    expect(ui_page.locator(".moxi-side")).to_have_count(0)
    ui_page.set_viewport_size({"width": 900, "height": 900})
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "strip")
    ui_page.set_viewport_size({"width": 1440, "height": 900})
    expect(ui_page.locator("#moxi-side-left")).to_have_attribute("data-pose", "docked")
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "docked")


def test_a_pages_own_click_opens_the_side_and_it_stays_open_over_the_page(ui_page):
    _open(ui_page, 900)
    _seed(ui_page, 0)
    ui_page.evaluate("""async () => {
      const {panels} = await import("/m/ui/client.js");
      const button = document.createElement("button");
      button.textContent = "Show me";
      button.addEventListener("click", () => { button.dataset.said = String(panels.open("needs")); });
      document.querySelector("#moxi-panel").prepend(button);
    }""")
    ui_page.get_by_role("button", name="Show me").click()
    expect(ui_page.locator("[data-said=true]")).to_have_count(1)
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "over")
    # It starts where the frame does, also once a line shows above the frame.
    level = """async () => {
      for (let frame = 0; frame < 2; frame += 1) await new Promise((done) => requestAnimationFrame(done));
      return ["#moxi-side-right", ".moxi-panel-backdrop", ".moxi-body"]
        .map((at) => document.querySelector(at).getBoundingClientRect().top);
    }"""
    before = ui_page.evaluate(level)
    assert before[0] == before[1] == before[2]
    ui_page.evaluate("""() => { const line = document.createElement("p");
      line.textContent = "One line more"; document.querySelector(".moxi-body").before(line); }""")
    after = ui_page.evaluate(level)
    assert after[0] == after[1] == after[2] > before[2]


def test_a_strip_items_words_show_beside_the_strip_on_hover_and_on_focus(ui_page):
    _open(ui_page, 1440)
    _seed(ui_page, 0)
    label = ui_page.locator(".moxi-strip-label")
    item = ui_page.locator("#moxi-side-right .moxi-strip").get_by_role("button").first
    expect(label).to_be_hidden()
    item.hover()
    expect(label).to_have_text("Fixture right, 2")
    words, strip = label.bounding_box(), ui_page.locator("#moxi-side-right").bounding_box()
    assert words is not None and strip is not None
    assert words["x"] + words["width"] <= strip["x"]
    ui_page.mouse.move(700, 600)
    expect(label).to_be_hidden()
    item.focus()
    expect(label).to_be_visible()
    ui_page.keyboard.press("ArrowDown")
    expect(label).to_have_text("Fixture live")
    ui_page.keyboard.press("Enter")
    expect(label).to_be_hidden()


def test_a_strip_items_count_leaves_its_glyph_readable(ui_page):
    _open(ui_page, 1440)
    ui_page.evaluate("""() => window.dispatchEvent(new CustomEvent("moxi-panel-sections", {detail: {needs: 0,
      sections: [3, 12, 128, 4000].map((count, order) =>
        ({side: "right", id: `count-${count}`, title: `Count ${count}`, icon: "done", order, count}))}}))""")
    items = ui_page.locator("#moxi-side-right .moxi-strip").get_by_role("button")
    expect(items).to_have_text(["3", "12", "128", "999+"])
    expect(items.last).to_have_accessible_name("Count 4000, 4000")
    for item in items.all():
        badge, glyph = item.locator(".moxi-strip-count").bounding_box(), item.locator("svg").bounding_box()
        assert badge is not None and glyph is not None
        assert badge["y"] + badge["height"] <= glyph["y"] + 1


_TOOLS = """
COMPONENTS["tools"] = {"script": "tools.js", "title": "Fixture tools", "doc": "A box per tool",
                       "contract": 1, "place": "block", "home": True, "home_as": "tools"}
"""


@pytest.fixture(scope="module")
def desk_shell(ui_shells, tmp_path_factory):
    """A shell whose Home is the desk layout: a `tools` component is installed."""
    site = fixture_kit.install(tmp_path_factory.mktemp("panels-desk"), main=True)
    target = site / "moxi_fixture"
    with (target / "module.py").open("a", encoding="utf-8") as fh:
        fh.write(_TOOLS)
    (target / "web" / "tools.js").write_text(
        'import { defineRow } from "./rows.js";\n\ndefineRow("tools");\n', encoding="utf-8")
    return ui_shells(site=[site], leave_out=[found.name for found in modules.scan() if found.name != "ui"])


def test_the_desk_layout_is_as_wide_as_its_room_between_the_sides(desk_shell, ui_contexts):
    page = ui_contexts(desk_shell, viewport={"width": 1440, "height": 900}).pages[0]
    _open(page, 1440)
    act = page.get_by_role("button", name="Act on tools")
    expect(act).to_be_visible()
    home = page.locator("moxi-ui-home").bounding_box()
    assert home is not None
    _near(home["width"], _DESK, "desk column")
    _near(home["x"] + home["width"] / 2, page.evaluate("document.documentElement.clientWidth") / 2, "centre")
    # The frame takes the page in and keeps the focus where it was.
    act.focus()
    _seed(page, 0)
    expect(page.locator("#moxi-side-left")).to_have_attribute("data-pose", "docked")
    expect(act).to_be_focused()
    _expect_column(page, named=_DESK)
    press(_needs(page))
    expect(page.locator("#moxi-side-right")).to_have_attribute("data-pose", "docked")
    for width in (1440, 1920):
        page.set_viewport_size({"width": width, "height": 900})
        _expect_area(page, _LEFT + _RIGHT)
        _expect_column(page, named=_DESK)
    # The options panel reaches 60 px past the right side, and the shell keeps those free.
    _options(page, 400)
    _expect_column(page, 60, named=_DESK)


def test_the_frame_draws_no_rule_of_its_own_and_starts_on_the_line_above_it(desk_shell, ui_contexts):
    page = ui_contexts(desk_shell, viewport={"width": 1440, "height": 900}).pages[0]
    _open(page, 1440)
    _seed(page, 0)
    body, band = page.locator(".moxi-body"), page.locator("#moxi-pages")
    expect(band).to_be_visible()
    expect(body).to_have_css("border-top-width", "0px")
    # With the band hidden the top line's own edge is the one above the frame.
    press(page.locator("#moxi-pages-button"))
    expect(band).to_be_hidden()
    expect(body).to_have_css("border-top-width", "0px")
    line, frame = page.locator(".moxi-top").bounding_box(), body.bounding_box()
    assert line is not None and frame is not None
    _near(frame["y"], line["y"] + line["height"], "the frame's top")
    page.evaluate("""() => { const line = document.querySelector("#moxi-review");
      line.textContent = "One line more"; line.hidden = false; }""")
    expect(body).to_have_css("border-top-width", "0px")


@pytest.mark.timeout(300, method="thread")
def test_no_section_clips_nothing_at_the_page_widths(ui_page, ui_clip_check):
    _open(ui_page, 1440)
    _theme(ui_page, "light")
    ui_clip_check(ui_page)


@pytest.mark.timeout(300, method="thread")
def test_the_open_sides_and_the_strips_clip_nothing(ui_page, ui_clip_check):
    _open(ui_page, 1440)
    _theme(ui_page, "light")
    _seed(ui_page, 4)
    ui_clip_check(ui_page)
    # The clip leaves the window at its last width, a phone, where a section draws nothing.
    _kept(ui_page, left_open=False, right_open=False)
    ui_page.set_viewport_size({"width": 1440, "height": 900})
    ui_page.reload()
    expect(ui_page.locator("moxi-ui-home")).to_be_attached()
    settled(ui_page)
    _theme(ui_page, "dark")
    _seed(ui_page, 4)
    expect(ui_page.locator("#moxi-side-left")).to_have_attribute("data-pose", "strip")
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "strip")
    ui_clip_check(ui_page)
    # Both open and dragged wide: at 1280 the right lies over the page.
    _kept(ui_page, left_open=True, right_open=True, left=400, right=480)
    ui_page.set_viewport_size({"width": 1280, "height": 900})
    ui_page.reload()
    expect(ui_page.locator("moxi-ui-home")).to_be_attached()
    settled(ui_page)
    _theme(ui_page, "dark")
    _seed(ui_page, 4)
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "over")
    ui_clip_check(ui_page, widths=(1280,), toggle_band=False)
    # And docked, in the dark set, with the band shown and hidden.
    _kept(ui_page, left_open=True, right_open=True, left=_LEFT, right=_RIGHT)
    ui_page.reload()
    expect(ui_page.locator("moxi-ui-home")).to_be_attached()
    settled(ui_page)
    _theme(ui_page, "dark")
    _seed(ui_page, 4)
    expect(ui_page.locator("#moxi-side-left")).to_have_attribute("data-pose", "docked")
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "docked")
    ui_clip_check(ui_page)


def test_a_side_lying_over_the_page_starts_under_the_top_line_and_each_line_shown_above(ui_page):
    _open(ui_page, 1024)
    _seed(ui_page, 0)
    press(_needs(ui_page))
    side = ui_page.locator("#moxi-side-right")
    expect(side).to_have_attribute("data-pose", "over")

    def starts_under(what: str) -> None:
        # The side's top follows the frame's, which follows the lines above it.
        frame = ui_page.locator(".moxi-body").bounding_box()
        top = ui_page.locator(".moxi-top").bounding_box()
        assert frame["y"] >= top["y"] + top["height"] - 0.5, what
        ui_page.wait_for_function(
            "() => Math.abs(document.getElementById('moxi-side-right').getBoundingClientRect().top"
            " - document.querySelector('.moxi-body').getBoundingClientRect().top) < 0.5", timeout=5_000)
        # One edge between the side and what is above it: the side draws no top edge.
        assert side.evaluate("el => getComputedStyle(el).borderTopWidth") == "0px", what

    starts_under("with the band")
    ui_page.evaluate("""() => { const line = document.getElementById("moxi-band");
      line.hidden = false; line.textContent = "Message"; }""")
    starts_under("with a line under the band")
    ui_page.locator("#moxi-pages-button").click()
    expect(ui_page.locator("#moxi-pages")).to_be_hidden()
    starts_under("with the band hidden")
