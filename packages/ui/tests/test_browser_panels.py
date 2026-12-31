"""Home's side panels. With no section, Home is unchanged at a wide window and a narrow
one. With a section on each side, Home at 1440 shows both: each toggle closes its side
to a 44 px strip, the page area is the window less what the sides take, and Home's
column follows that area. `panels.shows("needs")` is true only while the right side is
docked open.

The frame's sections arrive on `moxi-panel-sections` after Home is in the page. A module's
right section is a block that declares `panel`: its tile and its feed show over the
Waiting tile, which shows the number Home's count line does.

The panel keys: `[`, `]` and `\\` move the sides, typed plainly, with AltGr or with
Option, never in a text field, with Ctrl alone or with Meta; `P` presses the focused
row's pin (a copy of `test_browser_pins`' fixture, which announces the kind `round`);
and with `panels.keys` off none of the four acts and no tooltip names them. The modifier
presses are dispatched as events, so the file runs the same on Windows, macOS and
Linux."""

from __future__ import annotations

import json
import re

import fixture_kit
import pytest
from moxi import modules
from moxi_ui.testing import LANDING_PATH
from moxi_ui.testing.browser import expect_focused, press, settled, tab, webkit_on_macos
from playwright.sync_api import expect
from test_browser_home import render_shell as render_shell
from test_browser_pins import _ROUNDS, _others, _site

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]


@pytest.fixture(scope="module")
def ui_shell_options(fixture_site):
    """The shell without launcher's desk or rounds' and comms' right sections. These tests
    look at Home's column of rows and supply their own sections. `desk_shell` has the desk."""
    return {"site": [fixture_site], "leave_out": ["launcher", "rounds", "comms"]}

_COLUMN = 680
_DESK = 1120
_GUTTER = 64
_LEFT = 280
_RIGHT = 340
_STRIP = 44
# A new server's first Home reads every module's scripts: 25 to 28 s on a Windows machine.
_FIRST_HOME_MS = 60_000

_SEED = """(needs) => window.dispatchEvent(new CustomEvent("moxi-panel-sections", {detail: {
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


#: The fixture's first row reports `needs` items at needs 20, which Home counts.
_NEEDS = """(needs) => window.dispatchEvent(new CustomEvent("moxi-fixture-row", {detail: {row: "row-one",
  report: {parts: [{text: `${needs} waiting`}], needs: 20,
           items: Array.from({length: needs}, (_, n) => ({key: `k${n}`, title: `Item ${n}`, words: "waits"}))}}}))"""


def _seed(page, needs: int = 0) -> None:
    """Sections on each side; with `needs`, the fixture's row reports that many items."""
    page.evaluate(_SEED)
    if needs > 0:
        page.evaluate(_NEEDS, needs)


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
    """The frame is still there, and no side is drawn."""
    expect(page.locator("#moxi-shell")).not_to_have_attribute("data-panels", "")
    expect(page.locator(".moxi-side")).to_have_count(0)
    expect(_pinned(page)).to_have_count(0)
    expect(_needs(page)).to_have_count(0)
    expect(page.locator(".moxi-body > .moxi-page-area > #moxi-panel")).to_have_count(1)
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


# Control the fixture's tools, right feed and pin kind through the usual modules topic.
_ANNOUNCE_PARTS = r"""(() => {
  const fetchReal = window.fetch.bind(window);
  const encoder = new TextEncoder();
  let full, stream;
  let names = [];
  const shaped = () => ({...full, modules: full.modules.map((mod) => mod.name !== "fixture" ? mod : {
    ...mod, components: mod.components.filter((comp) =>
      !["tools", "feed", "pins"].includes(comp.name) || names.includes(comp.name)),
  })});
  const send = () => stream.enqueue(encoder.encode(`event: ui.modules\ndata: ${JSON.stringify(shaped())}\n\n`));
  window.fetch = async (input, init) => {
    const path = new URL(input, location.href).pathname;
    if (path === "/m/ui/api/modules") {
      full = await (await fetchReal(input, init)).json();
      return Response.json(shaped());
    }
    if (path === "/m/ui/api/push") {
      const body = new ReadableStream({start(controller) { stream = controller; send(); }});
      return new Response(body, {headers: {"Content-Type": "text/event-stream"}});
    }
    return fetchReal(input, init);
  };
  window.announceParts = (parts) => { names = parts; if (stream) send(); };
})()"""


def _watch_spot(page):
    """A part in the spot that counts connections and gives the page room to scroll."""
    page.locator("moxi-ui-home .spot > div").evaluate("""(host) => {
      customElements.define("moxi-spot-probe", class extends HTMLElement {
        connectedCallback() { this.dataset.connections = String(Number(this.dataset.connections ?? 0) + 1); }
      });
      const part = document.createElement("moxi-spot-probe");
      part.style.cssText = "display: block; height: 1800px; padding-top: 160px";
      const input = document.createElement("input");
      input.setAttribute("aria-label", "Launch draft");
      part.append(input);
      window.spotProbe = part;
      host.append(part);
    }""")
    return page.locator("moxi-spot-probe")


@pytest.mark.parametrize("change", ["resize", "right block", "pin kind", "band", "tools"])
def test_home_keeps_the_piece_in_its_spot_through_layout_changes(render_shell, ui_contexts, change):
    page = ui_contexts(render_shell).pages[0]
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script(_ANNOUNCE_PARTS)
    _open(page, 1280)
    home = page.locator("moxi-ui-home")
    if change in {"resize", "band"}:
        page.evaluate("window.announceParts", ["feed"])
        expect(_needs(page)).to_be_visible()
    probe = _watch_spot(page)
    field = probe.get_by_role("textbox", name="Launch draft")
    field.fill("Keep this draft")
    scroller = """() => document.getElementById("moxi-shell").hasAttribute("data-panels")
      ? document.getElementById("moxi-panel") : document.scrollingElement"""
    page.evaluate(f"""() => {{
      const node = ({scroller})();
      window.draftPageScrolled = node.scrollTop === 90;
      const source = node === document.scrollingElement ? document : node;
      source.addEventListener("scroll", () => {{ window.draftPageScrolled = true; }}, {{once: true}});
      node.scrollTop = 90;
    }}""")
    page.wait_for_function("() => window.draftPageScrolled", timeout=5_000)

    def kept(*, check_scroll=True):
        expect(probe).to_have_attribute("data-connections", "1", timeout=5_000)
        assert probe.evaluate("node => node === window.spotProbe")
        expect(field).to_have_value("Keep this draft")
        expect_focused(field)
        if check_scroll:
            assert page.evaluate(f"() => ({scroller})().scrollTop") == 90, page.viewport_size

    if change == "resize":
        page.evaluate("""() => {
          const shell = document.getElementById("moxi-shell");
          const band = document.getElementById("moxi-pages");
          let withSides = shell.hasAttribute("data-panels");
          window.resizeHandoffs = [];
          window.addEventListener("moxi-page-frame", () => {
            const hasSides = shell.hasAttribute("data-panels");
            if (hasSides === withSides) return;
            withSides = hasSides;
            window.resizeHandoffs.push({hasSides, bandHidden: band.hidden});
          });
        }""")
        for width in (700, 1280, 390, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            if width > 720:
                expect(_needs(page)).to_be_visible()
            else:
                expect(_needs(page)).to_have_count(0)
            kept()
        assert page.evaluate("window.resizeHandoffs") == [
            {"hasSides": False, "bandHidden": True},
            {"hasSides": True, "bandHidden": False},
            {"hasSides": False, "bandHidden": True},
            {"hasSides": True, "bandHidden": False},
        ]
    elif change == "right block":
        page.evaluate("window.announceParts", ["feed"])
        expect(_needs(page)).to_be_visible()
        kept()
        page.evaluate("window.announceParts", [])
        expect(_needs(page)).to_have_count(0)
        kept()
    elif change == "pin kind":
        page.evaluate("window.announceParts", ["pins"])
        expect(_pinned(page)).to_be_visible()
        kept()
        page.evaluate("window.announceParts", [])
        expect(_pinned(page)).to_have_count(0)
        kept()
    elif change == "band":
        for state in ("false", "true"):
            button = page.locator("#moxi-pages-button")
            button.evaluate("node => node.click()")
            expect(button).to_have_attribute("aria-expanded", state)
            kept(check_scroll=False)
    else:
        page.evaluate("window.announceParts", ["tools"])
        expect(home).to_have_attribute("desk", "")
        kept(check_scroll=False)
        page.evaluate("window.announceParts", [])
        expect(home).not_to_have_attribute("desk", "")
        kept(check_scroll=False)
    assert errors == []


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
    # The right side draws the tiles over the feed, the Waiting tile with Home's number.
    expect(ui_page.locator('#moxi-side-right .moxi-tile[data-tile="ui:needs"] .moxi-tile-figure')).to_have_text("4")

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
    # Waiting on you, then the two sections.
    right = ui_page.locator("#moxi-side-right .moxi-strip").get_by_role("button")
    expect(right).to_have_count(3)
    expect(right.nth(0)).to_have_accessible_name("Waiting on you")
    assert ui_page.evaluate(
        """() => [...document.querySelectorAll("#moxi-side-right .moxi-strip button")]
          .map((button) => button.tabIndex)""") == [0, -1, -1]
    right.nth(0).focus()
    ui_page.keyboard.press("Tab")
    expect(right.nth(1)).not_to_be_focused()
    right.nth(0).focus()
    ui_page.keyboard.press("ArrowDown")
    expect_focused(right.nth(1))
    ui_page.keyboard.press("ArrowDown")
    ui_page.keyboard.press("ArrowDown")
    expect_focused(right.nth(0))
    ui_page.keyboard.press("ArrowUp")
    expect_focused(right.nth(2))
    ui_page.keyboard.press("Enter")
    expect(ui_page.locator("#moxi-side-right")).to_have_attribute("data-pose", "docked")
    assert _shows(ui_page)["needs"] is True


def test_a_strip_entry_without_an_icon_shows_its_titles_first_letter(ui_page):
    """A collapsed strip draws the title's first letter when an entry names no icon."""
    _open(ui_page, 1280)
    ui_page.evaluate("""() => window.dispatchEvent(new CustomEvent("moxi-panel-sections", {detail: {
      sections: [
        {side: "right", id: "fixture-bare", title: "Comms", order: 0},
        {side: "right", id: "fixture-marked", title: "Rounds", icon: "start", order: 1}
      ]
    }}))""")
    strip = ui_page.locator("#moxi-side-right .moxi-strip")
    bare = strip.get_by_role("button", name="Comms", exact=True)
    expect(bare).to_be_visible()
    expect(bare.locator("moxi-ui-icon, .moxi-panel-diamond")).to_have_count(0)
    letter = bare.locator("span:not(.moxi-strip-count)")
    expect(letter).to_have_text("C")
    expect(letter).to_have_css("font-size", "12px")
    expect(letter).to_have_css("font-weight", "600")
    marked = strip.get_by_role("button", name="Rounds", exact=True)
    expect(marked.locator('moxi-ui-icon[name="start"]')).to_be_attached()
    empty = ui_page.evaluate("""() => [...document.querySelectorAll("#moxi-side-right .moxi-strip button")]
      .filter((button) => {
        if (button.querySelector("moxi-ui-icon, .moxi-panel-diamond, moxi-ui-mark")) return false;
        const text = [...button.querySelectorAll("span:not(.moxi-strip-count)")]
          .map((span) => span.textContent.trim()).join("");
        return text === "";
      }).map((button) => button.getAttribute("aria-label"))""")
    assert empty == []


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
    # The focus is inside the content, which scrolls.
    expect_focused(ui_page.locator('#moxi-side-right [role="tab"][data-filter="needs"]'))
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
    ui_page.locator("#moxi-pages").get_by_role("link", name="Fixture", exact=True).click()
    expect(ui_page.locator("moxi-fixture-page")).to_be_visible()
    _expect_plain(ui_page)
    assert ui_page.evaluate(_OPEN, "needs") is False
    ui_page.locator("#moxi-pages").get_by_role("link", name="Home").click()
    expect(ui_page.locator("moxi-ui-home")).to_be_visible()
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
    item = ui_page.locator("#moxi-side-right .moxi-strip").get_by_role("button").nth(1)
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
    items = ui_page.locator("#moxi-side-right .moxi-strip button[data-counted]")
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
    # Adding the sides keeps the focus in the page.
    act.focus()
    _seed(page, 0)
    expect(page.locator("#moxi-side-left")).to_have_attribute("data-pose", "docked")
    expect_focused(act)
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


def test_the_desk_column_narrows_beside_options_while_600_px_of_the_page_area_stay(desk_shell, ui_contexts):
    page = ui_contexts(desk_shell, viewport={"width": 1280, "height": 900}).pages[0]
    _open(page, 1280)
    expect(page.get_by_role("button", name="Act on tools")).to_be_visible()
    _seed(page, 0)
    expect(page.locator("#moxi-side-left")).to_have_attribute("data-pose", "docked")
    expect(page.locator("#moxi-side-right")).to_have_attribute("data-pose", "strip")
    # The options panel reaches 356 px past the right side's strip, which leaves 600.
    _options(page, 400)
    _expect_area(page, _LEFT + _STRIP)
    _expect_column(page, 400 - _STRIP, named=_DESK)
    # One pixel less, and the panel lies over the page.
    page.set_viewport_size({"width": 1279, "height": 900})
    _expect_area(page, _LEFT + _STRIP)
    _expect_column(page, named=_DESK)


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


# --- a module's right section: the tiles over one feed -----------------------------------

#: The fixture's right section and a row the shell refuses, on the desk.
_FEED = _TOOLS + """
COMPONENTS["agents"] = {"script": "agents.js", "title": "Fixture agents", "doc": "Agents, silent",
                        "contract": 1, "place": "block", "home": True, "home_as": "agents"}
COMPONENTS["feed"] = {"script": "feed.js", "title": "Fixture feed", "doc": "The feed's items",
                      "contract": 1, "place": "block", "panel": "right", "icon": "start", "order": 10}
COMPONENTS["broken"] = {"script": "missing.js", "title": "Fixture broken", "doc": "Refused",
                        "contract": 1, "place": "block", "home": True, "home_as": "row"}
"""

#: The section sends `window.moxiFixtureFeed` when placed, and each `moxi-fixture-feed`.
_FEED_JS = """customElements.define("moxi-fixture-feed", class extends HTMLElement {
  connectedCallback() {
    const send = (detail) => this.dispatchEvent(new CustomEvent("moxi-panel-feed", {detail, bubbles: true, composed: true}));
    if (window.moxiFixtureFeed !== undefined) send(window.moxiFixtureFeed);
    this.told = (event) => send(event.detail);
    window.addEventListener("moxi-fixture-feed", this.told);
  }
  disconnectedCallback() { window.removeEventListener("moxi-fixture-feed", this.told); }
});
"""

_QUESTION = {"one": "question", "many": "questions"}
_ROWS = {
    "row-one": {"parts": [{"text": "Mail for 2 names", "heavy": True}], "needs": 20},
    "row-two": {"parts": [{"text": "2 questions"}], "needs": 20, "items": [
        {"key": "q1", "title": "Pick a layout", "words": "waits for an answer", "noun": _QUESTION},
        {"key": "q2", "title": "Pick a colour", "words": "waits for an answer", "noun": _QUESTION}]},
}

#: Sends the feed: `jobs` job items in one minute, then three items out of time order.
_SEND = """(jobs) => {
  const now = Date.now();
  const at = (ms) => new Date(now - ms).toISOString();
  const minute = Math.floor((now - 3_600_000) / 60_000) * 60_000;
  const items = [
    {key: "mid", at: at(600_000), kind: "build", title: "round B4", words: "handed in"},
    {key: "new", at: at(60_000), kind: "launch", title: "planner", words: "launched", href: "/m/ui/modules"},
    {key: "old", at: at(7_200_000), kind: "landing", title: "round B2", words: "landed by the queue"},
    {key: "stale", at: at(90_000_000), kind: "build", title: "round B1", words: "too old"},
  ];
  for (let n = 0; n < jobs; n += 1) {
    items.push({key: `job${n}`, at: new Date(minute + n * 1000).toISOString(), kind: "job", title: `job ${n}`, words: "started"});
  }
  window.dispatchEvent(new CustomEvent("moxi-fixture-feed", {detail: {
    tiles: [{key: "live", label: "Live", count: 2, words: "builds", opens: "live"}], items,
  }}));
}"""


@pytest.fixture(scope="module")
def feed_shell(ui_shells, tmp_path_factory):
    """The desk with a right section that sends a feed, two rows that need the user, a
    silent section and a row the shell refuses."""
    site = fixture_kit.install(tmp_path_factory.mktemp("panels-feed"), main=True)
    target = site / "moxi_fixture"
    with (target / "module.py").open("a", encoding="utf-8") as fh:
        fh.write(_FEED)
    rows = target / "web" / "rows.js"
    rows.write_text(f"window.moxiFixtureRows = {json.dumps(_ROWS)};\n" + rows.read_text(encoding="utf-8"),
                    encoding="utf-8")
    for name in ("tools", "agents"):
        (target / "web" / f"{name}.js").write_text(
            f'import {{ defineRow }} from "./rows.js";\n\ndefineRow("{name}");\n', encoding="utf-8")
    (target / "web" / "feed.js").write_text(_FEED_JS, encoding="utf-8")
    return ui_shells(site=[site], leave_out=[found.name for found in modules.scan() if found.name != "ui"])


def _feed_page(feed_shell, ui_contexts):
    page = ui_contexts(feed_shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.goto("/m/ui/")
    _kept(page, left_open=False, right_open=True)
    _open(page, 1440)
    expect(page.locator("#moxi-side-right")).to_have_attribute("data-pose", "docked")
    return page


def _waiting(page):
    return page.locator('#moxi-side-right .moxi-tile[data-tile="ui:needs"]')


def _home_needs(page):
    return page.locator("moxi-ui-home moxi-ui-home-count").get_by_role("button", name=re.compile(r"needs? you$"))


def _same_number(page, number: int) -> None:
    """The Waiting tile, its strip item, the toggle and Home's line all say `number`."""
    expect(_waiting(page).locator(".moxi-tile-figure")).to_have_text(str(number))
    if number == 0:
        expect(_home_needs(page)).to_have_count(0)
        expect(page.locator(".moxi-panel-count")).to_be_hidden()
        return
    expect(_home_needs(page)).to_have_text(f"{number} need you" if number > 1 else "1 needs you")
    expect(page.locator(".moxi-panel-count")).to_have_text(str(number))


@pytest.mark.parametrize("path", [LANDING_PATH, "/m/fixture/"])
def test_a_page_away_from_home_leaves_the_rounds_panel_server_idle(
        path, ui_shells, fixture_site, ui_contexts):
    if not modules.present("rounds"):
        pytest.skip("Rounds is not installed")
    leave_out = [entry.name for entry in modules.installed() if entry.name not in {"rounds", "ui"}]
    shell = ui_shells(site=[fixture_site], leave_out=leave_out)
    page = ui_contexts(shell).pages[0]
    page.goto(path)
    name = "moxi-fixture-page" if path == "/m/fixture/" else "moxi-ui-page"
    expect(page.locator(f"#moxi-panel > {name}")).to_be_attached()
    settled(page, wait_ms=_FIRST_HOME_MS)
    expect(page.locator(".moxi-panel-host")).to_have_count(0)
    assert shell.server("rounds") is None


def test_home_removes_a_panel_block_and_places_it_once_again_on_return(feed_shell, ui_contexts):
    page = ui_contexts(feed_shell).pages[0]
    _kept(page, right=380, left_open=False, right_open=True)
    _open(page, 1440)
    page.evaluate(_SEND, 0)
    side = page.locator("#moxi-side-right")
    live = side.locator('[data-tile="fixture:live"] .moxi-tile-figure')
    block = page.locator("moxi-fixture-feed")
    expect(live).to_have_text("2")
    expect(block).to_have_count(1)
    pages = page.locator("#moxi-pages")
    pages.get_by_role("link", name="Fixture", exact=True).click()
    expect(page.locator("moxi-fixture-page")).to_be_visible()
    expect(block).to_have_count(0)
    page.evaluate("""() => { window.moxiFixtureFeed = {
      tiles: [{key: "live", label: "Live", count: 5, words: "builds", opens: "live"}]
    }; }""")
    pages.get_by_role("link", name="Home", exact=True).click()
    expect(live).to_have_text("5")
    expect(block).to_have_count(1)
    expect(side).to_have_attribute("data-pose", "docked")
    _expect_side(page, "right", 380)


def test_a_right_section_shows_its_tile_and_its_feed_in_time_order(feed_shell, ui_contexts):
    page = _feed_page(feed_shell, ui_contexts)
    tiles = page.locator("#moxi-side-right .moxi-tile")
    expect(tiles).to_have_count(1)
    page.evaluate(_SEND, 0)
    expect(tiles).to_have_count(2)
    expect(tiles.nth(1)).to_contain_text("Live")
    expect(tiles.nth(1).locator(".moxi-tile-figure")).to_have_text("2")
    press(page.locator('#moxi-side-right [role="tab"][data-filter="all"]'))
    items = page.locator("#moxi-side-right .moxi-feed-list > li")
    expect(items).to_have_count(3)
    # The titles start in one column, a line that opens something included.
    linked, plain = (page.locator(f'#moxi-side-right li[data-item="fixture:{key}"]') for key in ("new", "mid"))
    room = [line.locator(".moxi-feed-title").bounding_box()["x"] - time["x"] - time["width"]
            for line in (linked, plain) for time in [line.locator(".moxi-feed-time").bounding_box()]]
    _near(room[0], room[1], "the room before a linked line's title")
    assert [item.get_attribute("data-item") for item in items.all()] == [
        "fixture:new", "fixture:mid", "fixture:old"]
    # Live holds builds, landings, jobs and launches; a click on its tile shows it.
    press(tiles.nth(1))
    expect(page.locator('#moxi-side-right [role="tab"][data-filter="live"]')).to_have_attribute("aria-selected", "true")
    expect(items).to_have_count(3)
    # A line with a shell path moves within the document.
    press(page.locator('#moxi-side-right li[data-item="fixture:new"] a'))
    expect(page).to_have_url(re.compile(r"/m/ui/modules$"))


def test_thirty_items_of_one_kind_in_a_minute_fold_to_one_line_that_unfolds(feed_shell, ui_contexts):
    page = _feed_page(feed_shell, ui_contexts)
    page.evaluate(_SEND, 30)
    press(page.locator('#moxi-side-right [role="tab"][data-filter="all"]'))
    items = page.locator("#moxi-side-right .moxi-feed-list > li")
    expect(items).to_have_count(4)
    fold = page.locator("#moxi-side-right li[data-fold] button")
    expect(fold).to_have_count(1)
    expect(fold).to_contain_text("30 jobs started")
    press(fold)
    expect(items).to_have_count(33)
    # The focus is put inside the side's scroller, so Page Down scrolls it.
    page.set_viewport_size({"width": 1440, "height": 500})
    assert page.evaluate(_OPEN, "all") is True
    tab = page.locator('#moxi-side-right [role="tab"][data-filter="all"]')
    expect_focused(tab)
    scroller = page.locator("#moxi-side-right .moxi-open")
    page.keyboard.press("PageDown")
    page.wait_for_function("() => document.querySelector('#moxi-side-right .moxi-open').scrollTop > 0")
    # The key's smooth scroll has to end first, or it moves on after the click below.
    scroller.evaluate("""(node) => new Promise((done) => {
      let last = -1;
      const look = () => {
        if (node.scrollTop === last) return done();
        last = node.scrollTop;
        setTimeout(look, 150);
      };
      look();
    })""")
    # Scrolled away from the top, a new item waits behind `N new`.
    page.evaluate("""() => window.dispatchEvent(new CustomEvent("moxi-fixture-feed", {detail: {items: [
      {key: "fresh", at: new Date().toISOString(), kind: "launch", title: "fresh", words: "launched"}]}}))""")
    expect(page.locator("#moxi-side-right .moxi-feed-new")).to_have_text("1 new")
    expect(page.locator('#moxi-side-right li[data-item="fixture:fresh"]')).to_have_count(0)
    press(page.locator("#moxi-side-right .moxi-feed-new"))
    expect(page.locator('#moxi-side-right li[data-item="fixture:fresh"]')).to_have_count(1)
    assert scroller.evaluate("(node) => node.scrollTop") == 0
    # Far down the list the button is in sight, and the line being read stays where it is.
    scroller.evaluate("(node) => { node.scrollTop = 700; }")
    read = page.locator('#moxi-side-right li[data-item="fixture:job5"]')
    before = read.bounding_box()["y"]
    page.evaluate("""() => window.dispatchEvent(new CustomEvent("moxi-fixture-feed", {detail: {items: [
      {key: "later", at: new Date().toISOString(), kind: "launch", title: "later", words: "launched"}]}}))""")
    expect(page.locator("#moxi-side-right .moxi-feed-new")).to_have_text("1 new")
    expect(page.locator("#moxi-side-right .moxi-feed-new")).to_be_in_viewport(ratio=1)
    _near(read.bounding_box()["y"], before, "the line being read")
    # Scrolled back to the top by hand, what waited comes in without a click.
    scroller.evaluate("(node) => { node.scrollTop = 0; }")
    expect(page.locator('#moxi-side-right li[data-item="fixture:later"]')).to_have_count(1)
    expect(page.locator("#moxi-side-right .moxi-feed-new")).to_be_hidden()


def test_the_waiting_tile_shows_homes_number_at_every_report(feed_shell, ui_contexts):
    page = _feed_page(feed_shell, ui_contexts)
    # Two rows need the user; the agents section stays silent and the broken row was refused.
    _same_number(page, 3)
    expect(_waiting(page).locator(".moxi-tile-words")).to_have_text("2 questions, 1 other · couldn't read Fixture broken")
    tell = """(detail) => window.dispatchEvent(new CustomEvent("moxi-fixture-row", {detail}))"""
    three = {"parts": [{"text": "3 questions"}], "needs": 20, "items": [
        {"key": f"q{n}", "title": f"Question {n}", "words": "waits", "noun": _QUESTION} for n in range(3)]}
    page.evaluate(tell, {"row": "row-two", "report": three})
    _same_number(page, 4)
    page.evaluate(tell, {"row": "row-one", "report": None})
    _same_number(page, 3)
    expect(_waiting(page).locator(".moxi-tile-words")).to_have_text("3 questions · couldn't read Fixture broken")
    page.evaluate(tell, {"row": "row-two", "report": None})
    _same_number(page, 0)
    # The Needs you filter lists what Home counts, in Home's order.
    page.evaluate(tell, {"row": "row-two", "report": three})
    press(page.locator('#moxi-side-right [role="tab"][data-filter="needs"]'))
    expect(page.locator("#moxi-side-right .moxi-feed-list > li")).to_have_count(3)
    expect(page.locator("#moxi-side-right .moxi-feed-list > li").first).to_contain_text("Question 0")


def test_a_feed_that_comes_after_home_opened_leaves_the_focus_where_it_was(feed_shell, ui_contexts):
    page = _feed_page(feed_shell, ui_contexts)
    act = page.get_by_role("button", name="Act on tools")
    act.focus()
    page.evaluate(_SEND, 30)
    expect(page.locator("#moxi-side-right .moxi-tile")).to_have_count(2)
    expect_focused(act)
    page.evaluate("""() => window.dispatchEvent(new CustomEvent("moxi-fixture-row", {detail: {row: "row-one",
      report: {parts: [{text: "Mail"}], needs: 20}}}))""")
    _same_number(page, 3)
    expect_focused(act)


# --- the panel keys ------------------------------------------------------------------------

#: A keydown of `key` with the modifiers given, at the element that holds the focus, inside
#: shadow roots too; true when the page took it. `altGraph` sets what
#: `getModifierState("AltGraph")` answers, as AltGr does on Windows.
_KEY = """([key, mods]) => {
  let at = document.activeElement ?? document.body;
  while (at.shadowRoot && at.shadowRoot.activeElement) at = at.shadowRoot.activeElement;
  const event = new KeyboardEvent("keydown", {
    key, bubbles: true, composed: true, cancelable: true, ctrlKey: mods.ctrl === true,
    altKey: mods.alt === true, metaKey: mods.meta === true, shiftKey: mods.shift === true,
    modifierAltGraph: mods.altGraph === true,
  });
  if (mods.altGraph === true && !event.getModifierState("AltGraph")) throw new Error("no AltGraph state");
  at.dispatchEvent(event);
  return event.defaultPrevented;
}"""


def _key(page, key: str, **mods: bool) -> bool:
    return page.evaluate(_KEY, [key, mods])


def _poses(page) -> tuple[str, str]:
    return _pose(page, "left"), _pose(page, "right")


def _expect_poses(page, left: str, right: str) -> None:
    expect(page.locator("#moxi-side-left")).to_have_attribute("data-pose", left)
    expect(page.locator("#moxi-side-right")).to_have_attribute("data-pose", right)


def _calm(page) -> None:
    """The focus on the page's body, out of every field and control."""
    page.evaluate("""() => {
      let at = document.activeElement;
      while (at?.shadowRoot?.activeElement) at = at.shadowRoot.activeElement;
      at?.blur();
    }""")


def test_the_brackets_open_and_close_each_side_and_the_backslash_both(ui_page):
    _open(ui_page, 1440)
    _seed(ui_page, 0)
    _expect_poses(ui_page, "docked", "strip")
    expect(ui_page.locator("html")).to_have_attribute("data-panel-keys", "on")
    expect(_pinned(ui_page)).to_have_attribute("title", "Pinned panel  [")
    expect(_needs(ui_page)).to_have_attribute("title", "Needs you panel  ]")
    _calm(ui_page)
    expect_focused(ui_page.locator("body"))
    ui_page.keyboard.press("[")
    _expect_poses(ui_page, "strip", "strip")
    ui_page.keyboard.press("]")
    _expect_poses(ui_page, "strip", "docked")
    ui_page.keyboard.press("[")
    _expect_poses(ui_page, "docked", "docked")
    _expect_area(ui_page, _LEFT + _RIGHT)
    _expect_column(ui_page)
    # The backslash closes both, then brings both back.
    ui_page.keyboard.press("\\")
    _expect_poses(ui_page, "strip", "strip")
    ui_page.keyboard.press("\\")
    _expect_poses(ui_page, "docked", "docked")
    # It brings back only what was open, and the close is kept like a toggle's.
    ui_page.keyboard.press("]")
    _expect_poses(ui_page, "docked", "strip")
    ui_page.keyboard.press("\\")
    _expect_poses(ui_page, "strip", "strip")
    ui_page.keyboard.press("\\")
    _expect_poses(ui_page, "docked", "strip")
    ui_page.keyboard.press("\\")
    ui_page.reload()
    expect(ui_page.locator("moxi-ui-home")).to_be_attached()
    settled(ui_page)
    _seed(ui_page, 0)
    _expect_poses(ui_page, "strip", "strip")
    # The toggles still work, and a key with nothing to do is left to the page.
    press(_pinned(ui_page))
    _expect_poses(ui_page, "docked", "strip")
    ui_page.set_viewport_size({"width": 700, "height": 900})
    expect(ui_page.locator(".moxi-side")).to_have_count(0)
    _calm(ui_page)
    assert _key(ui_page, "[") is False and _key(ui_page, "\\") is False


def test_altgr_and_option_type_the_keys_and_ctrl_alone_or_meta_leave_them_to_the_browser(ui_page):
    _open(ui_page, 1440)
    _seed(ui_page, 0)
    _expect_poses(ui_page, "docked", "strip")
    _calm(ui_page)
    # Windows reports AltGr as Ctrl and Alt, with AltGraph on.
    assert _key(ui_page, "[", ctrl=True, alt=True, altGraph=True) is True
    _expect_poses(ui_page, "strip", "strip")
    assert _key(ui_page, "]", ctrl=True, alt=True, altGraph=True) is True
    _expect_poses(ui_page, "strip", "docked")
    # macOS reports Option as Alt, not as AltGraph, and Shift is not read.
    assert _key(ui_page, "[", alt=True) is True
    _expect_poses(ui_page, "docked", "docked")
    assert _key(ui_page, "\\", alt=True, shift=True) is True
    _expect_poses(ui_page, "strip", "strip")
    # Ctrl+[, Ctrl+Alt without AltGraph, and Meta are the browser's.
    for mods in ({"ctrl": True}, {"ctrl": True, "alt": True}, {"meta": True}, {"meta": True, "alt": True},
                 {"meta": True, "ctrl": True, "altGraph": True}):
        assert _key(ui_page, "[", **mods) is False, mods
        assert _key(ui_page, "\\", **mods) is False, mods
    _expect_poses(ui_page, "strip", "strip")
    # A key that only looks like one is not one.
    for key in ("{", "}", "|", "BracketLeft"):
        assert _key(ui_page, key) is False, key
    _expect_poses(ui_page, "strip", "strip")


def test_a_key_typed_in_a_text_field_goes_to_the_field(ui_page):
    _open(ui_page, 1440)
    _seed(ui_page, 0)
    _expect_poses(ui_page, "docked", "strip")
    ui_page.locator("moxi-ui-home").locator(".spot").evaluate(
        """(section) => {
          const field = document.createElement("input");
          field.dataset.typed = "";
          const text = document.createElement("div");
          text.contentEditable = "true";
          text.dataset.edited = "";
          section.firstElementChild.append(field, text);
        }""")
    field = ui_page.locator("moxi-ui-home").locator("input[data-typed]")
    field.focus()
    ui_page.keyboard.type("[]\\pP")
    expect(field).to_have_value("[]\\pP")
    assert _key(ui_page, "[", ctrl=True, alt=True, altGraph=True) is False
    edited = ui_page.locator("moxi-ui-home").locator("[data-edited]")
    edited.focus()
    ui_page.keyboard.type("[]")
    expect(edited).to_have_text("[]")
    for tag, attrs in (("textarea", {}), ("select", {}), ("input", {"type": "search"}),
                       ("input", {"type": "number"})):
        field = ui_page.evaluate_handle("""([tag, attrs]) => {
          const field = document.createElement(tag);
          for (const [name, value] of Object.entries(attrs)) field.setAttribute(name, value);
          document.body.append(field);
          field.focus();
          return field;
        }""", [tag, attrs])
        assert _key(ui_page, "[") is False, (tag, attrs)
        field.evaluate("(node) => node.remove()")
    _expect_poses(ui_page, "docked", "strip")


def test_an_input_in_the_svg_namespace_does_not_claim_panel_keys(ui_page):
    _open(ui_page, 1440)
    _seed(ui_page, 0)
    _expect_poses(ui_page, "docked", "strip")
    assert ui_page.evaluate("""() => {
      const input = document.createElementNS("http://www.w3.org/2000/svg", "input");
      document.body.append(input);
      return !input.dispatchEvent(new KeyboardEvent("keydown", {
        key: "[", bubbles: true, composed: true, cancelable: true,
      }));
    }""")
    _expect_poses(ui_page, "strip", "strip")


@pytest.mark.parametrize("host_takes_focus", [False, True], ids=["hidden-focus", "editor-claims-key"])
def test_a_closed_shadow_editor_keeps_all_four_panel_keys(ui_page, host_takes_focus):
    _open(ui_page, 1440)
    _seed(ui_page, 0)
    _expect_poses(ui_page, "docked", "strip")
    editor = ui_page.evaluate_handle("""(hostTakesFocus) => {
      const host = document.createElement("div");
      host.setAttribute("role", "listitem");
      const root = host.attachShadow({mode: "closed"});
      const input = document.createElement("input");
      const pin = document.createElement("moxi-ui-pin");
      input.dataset.presses = "0";
      pin.toggle = () => { input.dataset.presses = String(Number(input.dataset.presses) + 1); };
      if (hostTakesFocus) {
        host.tabIndex = 0;
        input.addEventListener("keydown", (event) => {
          if (["[", "]", String.fromCharCode(92), "p", "P"].includes(event.key)) event.stopPropagation();
        });
      }
      root.append(input, document.createElement("slot"));
      host.append(pin);
      document.body.append(host);
      input.focus();
      return input;
    }""", host_takes_focus)
    ui_page.keyboard.type("[]\\pP")
    assert editor.evaluate("(input) => [input.value, input.dataset.presses]") == ["[]\\pP", "0"]
    _expect_poses(ui_page, "docked", "strip")


def test_panel_keys_work_with_focus_on_an_implicit_scroll_stop(ui_page):
    if webkit_on_macos(ui_page):
        pytest.skip("WebKit on macOS makes no scroll area without a tabindex a stop of "
                    "Option-Tab, and gives it no focus by `.focus()`, so the focus can't be on one")
    _open(ui_page, 1440)
    _seed(ui_page, 0)
    _expect_poses(ui_page, "docked", "strip")
    ui_page.evaluate("""() => {
      const before = document.createElement("button");
      before.textContent = "Before the scroll area";
      const scroll = document.createElement("div");
      scroll.dataset.scrollStop = "";
      Object.assign(scroll.style, {overflow: "auto", height: "40px"});
      const content = document.createElement("div");
      content.style.height = "120px";
      scroll.append(content);
      document.body.append(before, scroll);
    }""")
    scroll = ui_page.locator("[data-scroll-stop]")
    expect(scroll).not_to_have_attribute("tabindex", re.compile(".*"))
    ui_page.get_by_role("button", name="Before the scroll area").focus()
    tab(ui_page)
    expect_focused(scroll, wait_ms=3000)
    ui_page.keyboard.press("[")
    _expect_poses(ui_page, "strip", "strip")


def test_a_held_key_acts_once_and_none_acts_in_a_modal_dialog(ui_page):
    _open(ui_page, 1440)
    _seed(ui_page, 0)
    _expect_poses(ui_page, "docked", "strip")
    _calm(ui_page)
    # Down again without an up is the browser's repeat of a held key.
    for _ in range(4):
        ui_page.keyboard.down("[")
    ui_page.keyboard.up("[")
    _expect_poses(ui_page, "strip", "strip")
    ui_page.locator("moxi-ui-home").locator(".spot").evaluate(
        """(section) => {
          const dialog = document.createElement("dialog");
          dialog.dataset.over = "";
          dialog.append(document.createElement("button"));
          section.firstElementChild.append(dialog);
          dialog.showModal();
        }""")
    dialog = ui_page.locator("moxi-ui-home").locator("dialog[data-over]")
    expect_focused(dialog.locator("button"))
    for key in ("[", "]", "\\"):
        ui_page.keyboard.press(key)
    _expect_poses(ui_page, "strip", "strip")
    dialog.evaluate("(node) => { node.close(); node.remove(); }")
    _calm(ui_page)
    ui_page.keyboard.press("[")
    _expect_poses(ui_page, "docked", "strip")


def test_escape_closes_the_options_panel_before_a_side_lying_under_it(ui_page):
    _open(ui_page, 1024)
    _seed(ui_page, 0)
    _calm(ui_page)
    ui_page.keyboard.press("]")
    _expect_poses(ui_page, "docked", "over")
    _options(ui_page, 400)
    # A stand-in for the options panel: while open, it takes the Escape typed in it and
    # closes, as the launch box's does.
    piece = ui_page.locator("moxi-ui-home").locator("[data-options]")
    piece.evaluate(
        """(piece) => {
          piece.tabIndex = 0;
          let open = true;
          piece.addEventListener("keydown", (event) => {
            if (event.key !== "Escape" || !open) return;
            open = false;
            event.stopPropagation();
            piece.dispatchEvent(new CustomEvent("moxi-home-side", {
              detail: { width: 0 }, bubbles: true, composed: true,
            }));
          });
        }""")
    # While it is open, ] does nothing and the backslash takes the left side alone; the
    # right side stays open, and docks in the room the left one leaves.
    _calm(ui_page)
    assert _key(ui_page, "]") is False
    _expect_poses(ui_page, "docked", "over")
    ui_page.keyboard.press("\\")
    _expect_poses(ui_page, "strip", "docked")
    ui_page.keyboard.press("\\")
    _expect_poses(ui_page, "docked", "over")
    # Escape outside it leaves the side under it, and the shell's own Escape waits.
    ui_page.keyboard.press("Escape")
    _expect_poses(ui_page, "docked", "over")
    piece.focus()
    ui_page.keyboard.press("Escape")
    _expect_poses(ui_page, "docked", "over")
    ui_page.keyboard.press("Escape")
    _expect_poses(ui_page, "docked", "strip")
    _calm(ui_page)
    ui_page.keyboard.press("]")
    _expect_poses(ui_page, "docked", "over")


def _keys_off(page) -> None:
    """On Home with the keys off: none of `[`, `]` and `\\` acts, and no tooltip names them."""
    expect(page.locator("html")).to_have_attribute("data-panel-keys", "off")
    expect(_pinned(page)).to_have_attribute("title", "Pinned panel")
    expect(_needs(page)).to_have_attribute("title", "Needs you panel")
    before = _poses(page)
    _calm(page)
    for key in ("[", "]", "\\"):
        assert _key(page, key) is False, key
        assert _key(page, key, ctrl=True, alt=True, altGraph=True) is False, key
        assert _key(page, key, alt=True) is False, key
    assert _poses(page) == before
    # Every act keeps its button.
    press(_pinned(page))
    expect(page.locator("#moxi-side-left")).not_to_have_attribute("data-pose", before[0])
    press(_needs(page))
    expect(page.locator("#moxi-side-right")).not_to_have_attribute("data-pose", before[1])


def test_with_panel_keys_off_the_keys_do_nothing_after_a_save_and_after_a_reload(ui_page, ui_shell):
    try:
        ui_page.set_viewport_size({"width": 1440, "height": 900})
        ui_page.goto("/m/ui/settings/ui")
        view = ui_page.locator("#moxi-panel > moxi-ui-page moxi-ui-settings")
        # Panel keys is not one of the common settings: it waits under More.
        view.locator("[data-part=more]").get_by_role("button", name="Show").click()
        row = view.locator(".set[data-key='panels.keys']")
        expect(row).to_contain_text("Panel keys")
        switch = row.locator("[role=switch][data-control='panels.keys']")
        expect(switch).to_have_attribute("aria-checked", "true")
        switch.click()
        view.locator("[data-part=save]").get_by_role("button", name="Save", exact=True).click()
        # The save sets the root at once, and the tab's Home follows with no reload.
        expect(ui_page.locator("html")).to_have_attribute("data-panel-keys", "off")
        ui_page.locator("#moxi-pages a").filter(has_text=re.compile(r"^Home$")).first.click()
        expect(ui_page.locator("moxi-ui-home")).to_be_attached()
        settled(ui_page, wait_ms=_FIRST_HOME_MS)
        _seed(ui_page, 0)
        _keys_off(ui_page)
        # A reload serves the document with the keys off.
        ui_page.reload()
        expect(ui_page.locator("moxi-ui-home")).to_be_attached()
        settled(ui_page)
        _seed(ui_page, 0)
        _keys_off(ui_page)
        # Turned on again, the tooltips name the keys and the keys act.
        assert ui_shell.moxi("config", "unset", "ui", "panels.keys").returncode == 0
        ui_page.reload()
        expect(ui_page.locator("moxi-ui-home")).to_be_attached()
        settled(ui_page)
        _seed(ui_page, 0)
        expect(_pinned(ui_page)).to_have_attribute("title", "Pinned panel  [")
        before = _pose(ui_page, "left")
        _calm(ui_page)
        ui_page.keyboard.press("[")
        expect(ui_page.locator("#moxi-side-left")).not_to_have_attribute("data-pose", before)
    finally:
        ui_shell.moxi("config", "unset", "ui", "panels.keys")


@pytest.fixture(scope="module")
def keys_shell(ui_shells, tmp_path_factory):
    """A shell over a fixture that announces the kind `round`, whose page draws rows with
    the control."""
    return ui_shells(site=[_site(tmp_path_factory, "keys-site", _ROUNDS)], leave_out=_others())


@pytest.fixture
def keys_page(keys_shell, ui_contexts):
    """A page signed in to `keys_shell`, with no pin kept and the keys on."""
    keys_shell.moxi("config", "unset", "ui", "panels.keys")
    session = keys_shell.session()
    status, value = session.get("/m/ui/api/pins")
    assert status == 200
    for item in value["pins"]:
        session.post("/m/ui/api/pin", {"act": "remove", "kind": item["kind"], "key": item["key"]})
    return ui_contexts(keys_shell).pages[0]


def _pins(shell) -> list[str]:
    status, value = shell.session().get("/m/ui/api/pins")
    assert status == 200
    return [f"{item['kind']}:{item['key']}" for item in value["pins"]]


def _rows(page, route: str) -> None:
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(f"/m/fixture/{route}")
    expect(page.locator("moxi-fixture-page")).to_be_attached()
    settled(page, wait_ms=_FIRST_HOME_MS)


def _pin_button(page, name: str):
    return page.get_by_role("button", name=name, exact=True)


def test_p_pins_and_unpins_the_focused_row_through_its_control(keys_page, keys_shell):
    _rows(keys_page, "rows")
    row = keys_page.locator('li[data-key="r1"]')
    expect(_pin_button(keys_page, "Pin Round 1")).to_be_attached()
    row.focus()
    keys_page.keyboard.press("p")
    expect(_pin_button(keys_page, "Unpin Round 1")).to_be_attached()
    assert _pins(keys_shell) == ["round:r1"]
    expect(keys_page.locator("moxi-ui-toasts .toast")).to_contain_text("Pinned Round 1.")
    # With Shift too, and on the control itself.
    keys_page.keyboard.press("Shift+P")
    expect(_pin_button(keys_page, "Pin Round 1")).to_be_attached()
    assert _pins(keys_shell) == []
    _pin_button(keys_page, "Pin Round 3").focus()
    keys_page.keyboard.press("p")
    expect(_pin_button(keys_page, "Unpin Round 3")).to_be_attached()
    assert _pins(keys_shell) == ["round:r3"]
    # Ctrl+P and Meta+P are the browser's, and pin nothing.
    row.focus()
    assert _key(keys_page, "p", ctrl=True) is False
    assert _key(keys_page, "p", meta=True) is False
    assert _pins(keys_shell) == ["round:r3"]
    # No row holds the focus: nothing.
    _calm(keys_page)
    assert _key(keys_page, "p") is False
    assert _pins(keys_shell) == ["round:r3"]


def test_p_on_a_row_without_a_control_does_nothing(keys_page, keys_shell):
    _rows(keys_page, "plain")
    asked: list[str] = []
    keys_page.on("request", lambda request: asked.append(request.url) if "/api/pin" in request.url else None)
    keys_page.locator('li[data-key="r1"]').focus()
    assert _key(keys_page, "p") is False
    keys_page.keyboard.press("P")
    keys_page.wait_for_timeout(300)
    assert [url for url in asked if url.endswith("/api/pin")] == []
    assert _pins(keys_shell) == []


@pytest.mark.parametrize("own_pin", [False, True], ids=["child-only", "one-per-row"])
def test_p_acts_only_on_the_focused_rows_own_control(keys_page, keys_shell, own_pin):
    _rows(keys_page, "rows")
    parent = keys_page.locator('li[data-key="r1"]')
    child = keys_page.locator('li[data-key="r2"]')
    parent.evaluate("""(parent, ownPin) => {
      if (!ownPin) parent.querySelector("moxi-ui-pin").remove();
      const child = parent.parentElement.querySelector('[data-key="r2"]');
      const list = document.createElement("ul");
      list.append(child);
      parent.prepend(list);
    }""", own_pin)
    parent.focus()
    assert _key(keys_page, "p") is own_pin
    if own_pin:
        expect(_pin_button(keys_page, "Unpin Round 1")).to_be_attached()
    expect(_pin_button(keys_page, "Pin Round 2")).to_be_attached()
    assert _pins(keys_shell) == (["round:r1"] if own_pin else [])

    child.focus()
    keys_page.keyboard.press("p")
    expect(_pin_button(keys_page, "Unpin Round 2")).to_be_attached()
    assert set(_pins(keys_shell)) == ({"round:r1", "round:r2"} if own_pin else {"round:r2"})


def test_p_pins_the_focused_rows_slotted_control(keys_page, keys_shell):
    _rows(keys_page, "rows")
    keys_page.locator('li[data-key="r1"]').evaluate("""(original) => {
      const host = document.createElement("div");
      const root = host.attachShadow({mode: "open"});
      const row = document.createElement("div");
      row.setAttribute("role", "row");
      row.setAttribute("aria-label", "Slotted round");
      row.tabIndex = 0;
      const slot = document.createElement("slot");
      const nested = document.createElement("div");
      nested.setAttribute("role", "row");
      nested.append(original.parentElement.querySelector('li[data-key="r2"] moxi-ui-pin'));
      row.append(slot);
      root.append(row);
      host.append(nested, original.querySelector("moxi-ui-pin"));
      original.replaceWith(host);
    }""")
    keys_page.get_by_role("row", name="Slotted round").focus()
    keys_page.keyboard.press("p")
    expect(_pin_button(keys_page, "Unpin Round 1")).to_be_attached()
    expect(_pin_button(keys_page, "Pin Round 2")).to_be_attached()
    assert _pins(keys_shell) == ["round:r1"]


def test_p_pins_a_kit_table_row_from_its_chevron(keys_page, keys_shell):
    _rows(keys_page, "rows")
    keys_page.locator('li[data-key="r1"]').evaluate("""(original) => {
      const row = document.createElement("moxi-ui-row");
      row.setAttribute("layout", "table");
      row.setAttribute("name", "Round 1");
      row.setAttribute("toggles", "");
      const cell = document.createElement("div");
      cell.slot = "cell";
      cell.append(original.querySelector("moxi-ui-pin"));
      row.append(cell);
      original.append(row);
    }""")
    keys_page.get_by_role("button", name="Open Round 1").focus()
    keys_page.keyboard.press("p")
    expect(_pin_button(keys_page, "Unpin Round 1")).to_be_attached()
    assert _pins(keys_shell) == ["round:r1"]


def test_p_on_a_row_of_pinned_unpins_it_and_the_focus_goes_on(keys_page, keys_shell):
    session = keys_shell.session()
    for key in ("r1", "r2"):
        status, _ = session.post("/m/ui/api/pin", {"act": "add", "kind": "round", "key": key, "label": f"Round {key[1]}"})
        assert status == 200
    keys_page.set_viewport_size({"width": 1280, "height": 900})
    keys_page.goto("/m/ui/")
    expect(keys_page.locator("moxi-ui-home")).to_be_attached()
    settled(keys_page, wait_ms=_FIRST_HOME_MS)
    left = keys_page.locator("#moxi-side-left")
    expect(left).to_have_attribute("data-pose", "docked")
    first = left.get_by_role("button", name=re.compile(r"^Unpin Round 1"))
    expect(first).to_be_attached()
    first.focus()
    keys_page.keyboard.press("p")
    expect(first).to_have_count(0)
    assert _pins(keys_shell) == ["round:r2"]
    expect_focused(left.get_by_role("button", name=re.compile(r"^Unpin Round 2")))


def test_with_panel_keys_off_p_pins_nothing(keys_page, keys_shell):
    try:
        assert keys_shell.moxi("config", "set", "ui", "panels.keys", "false").returncode == 0
        _rows(keys_page, "rows")
        expect(keys_page.locator("html")).to_have_attribute("data-panel-keys", "off")
        keys_page.locator('li[data-key="r1"]').focus()
        assert _key(keys_page, "p") is False
        keys_page.keyboard.press("P")
        keys_page.wait_for_timeout(300)
        assert _pins(keys_shell) == []
        # The control keeps its press.
        press(_pin_button(keys_page, "Pin Round 1"))
        expect(_pin_button(keys_page, "Unpin Round 1")).to_be_attached()
        assert _pins(keys_shell) == ["round:r1"]
    finally:
        keys_shell.moxi("config", "unset", "ui", "panels.keys")
