"""The kit's reading pieces in a browser, on the fixture's kit page (`/m/fixture/kit`):
the frame and its pane, the window form a pop-out opens, the list keys, the toasts, the
Markdown reader, the confirm sheet before an act the page runs, the icon set, and the table of rows
that open, the plain marks, the empty state and the notices that kitStyles frames. Each piece is
seen at the desk's width and at a phone's, in the light and the dark scheme.

The test shell serves `ui` and the `fixture` module (tests/conftest.py)."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Error, expect
from moxi_ui.testing.browser import check_clipped, tab

pytestmark = [pytest.mark.browser, pytest.mark.timeout(90, method="thread")]

DESK = {"width": 1280, "height": 800}
PHONE = {"width": 390, "height": 800}
SCHEMES = ["light", "dark"]


def _kit(ui_contexts, scheme: str, size: dict, route: str = "kit"):
    """A signed-in page on the kit page at `route`, `size` wide, in `scheme`."""
    page = ui_contexts(color_scheme=scheme).pages[0]
    page.set_viewport_size(size)
    page.goto(f"/m/fixture/{route}")
    expect(page.locator("moxi-fixture-page moxi-ui-frame")).to_be_attached()
    assert page.evaluate("(dark) => matchMedia('(prefers-color-scheme: dark)').matches === dark",
                         scheme == "dark")
    return page


def _frame(page):
    return page.locator("moxi-fixture-page moxi-ui-frame")


def _item(page, name: str):
    return page.locator(f"moxi-fixture-page .item[data-name='{name}']")


def _pane(page):
    return _frame(page).locator(".pane")


def _box(locator) -> dict:
    box = locator.bounding_box()
    assert box is not None
    return box


def _no_side_scroll(page, width: int) -> None:
    assert page.evaluate("() => document.scrollingElement.scrollWidth") <= width


# --- the icons ---------------------------------------------------------------------------

@pytest.mark.parametrize("scheme", SCHEMES)
def test_every_icon_of_the_set_is_drawn_beside_its_name_in_the_texts_colour(ui_contexts, scheme):
    page = _kit(ui_contexts, scheme, DESK)
    names = page.evaluate("async () => [...(await import('/m/ui/client.js')).ICON_NAMES]")
    assert len(names) >= 24 and len(set(names)) == len(names), names
    cells = page.locator("moxi-fixture-page .icons li")
    expect(cells).to_have_count(len(names))
    expect(cells).to_have_text(names)
    expect(page.get_by_role("region", name="Icons")).to_be_visible()
    drawn = cells.evaluate_all("""(cells) => cells.map((cell) => {
      const icon = cell.querySelector("moxi-ui-icon");
      const svgs = icon.shadowRoot.querySelectorAll("svg");
      const svg = svgs[0];
      const box = svg.getBoundingClientRect();
      const range = document.createRange();
      range.selectNodeContents(cell.lastChild);
      const word = range.getBoundingClientRect();
      const shapes = [...svg.children];
      return {name: icon.getAttribute("name"), word: cell.dataset.icon, svgs: svgs.length,
              width: box.width, height: box.height, right: box.right, wordLeft: word.left,
              middle: (box.top + box.bottom) / 2, wordTop: word.top, wordBottom: word.bottom,
              hidden: svg.getAttribute("aria-hidden"),
              stroke: getComputedStyle(svg).stroke, text: getComputedStyle(cell).color,
              shapes: shapes.length, coloured: shapes.filter((shape) =>
                getComputedStyle(shape).stroke !== getComputedStyle(cell).color).length};
    })""")
    for icon in drawn:
        assert icon["name"] == icon["word"] and icon["svgs"] == 1 and icon["shapes"] > 0, icon
        assert icon["width"] == 16 and icon["height"] == 16, icon
        assert icon["right"] <= icon["wordLeft"] and icon["wordTop"] <= icon["middle"] <= icon["wordBottom"], icon
        assert icon["hidden"] == "true" and icon["stroke"] == icon["text"] and icon["coloured"] == 0, icon
    _no_side_scroll(page, DESK["width"])


def test_an_icon_named_chevron_draws_and_a_name_the_set_lacks_draws_nothing(ui_contexts):
    page = _kit(ui_contexts, "light", DESK)
    seen = page.evaluate("""() => ["chevron", "pins", ""].map((name) => {
      const icon = document.createElement("moxi-ui-icon");
      icon.setAttribute("name", name);
      document.body.append(icon);
      const out = {name, svgs: icon.shadowRoot.querySelectorAll("svg").length, width: icon.getBoundingClientRect().width};
      icon.remove();
      return out;
    })""")
    assert seen == [{"name": "chevron", "svgs": 1, "width": 16}, {"name": "pins", "svgs": 0, "width": 0},
                    {"name": "", "svgs": 0, "width": 0}], seen


def test_an_icon_the_set_lacks_takes_no_room_in_a_flex_row_either(ui_contexts):
    page = _kit(ui_contexts, "light", DESK)
    gaps = page.evaluate("""() => ["pins", "chevron", null].map((name) => {
      const line = document.createElement("div");
      line.style.cssText = "display: flex; gap: 8px; width: max-content";
      const first = document.createElement("span");
      first.textContent = "a";
      const last = document.createElement("span");
      last.textContent = "b";
      line.append(first);
      if (name !== null) {
        const icon = document.createElement("moxi-ui-icon");
        icon.setAttribute("name", name);
        line.append(icon);
      }
      line.append(last);
      document.body.append(line);
      const gap = last.getBoundingClientRect().left - first.getBoundingClientRect().right;
      line.remove();
      return gap;
    })""")
    assert gaps == [8, 8 + 16 + 8, 8], gaps


# --- the table, the marks, the empty state and the notices ------------------------------

WIDTHS = [390, 720, 1280, 1440, 1920]


def _table(page):
    return page.get_by_role("table", name="Table")


def _row(page, name: str):
    return page.locator(f"moxi-fixture-page moxi-ui-row[data-name='{name}']")


def _chevron(page, name: str):
    return _row(page, name).locator(".chev button")


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_kit_page_passes_the_clipped_text_check_at_the_four_widths(ui_contexts, scheme):
    page = _kit(ui_contexts, scheme, DESK)
    expect(_table(page)).to_be_visible()
    read = check_clipped(page)
    assert sorted({one["width"] for one in read}) == [390, 1280, 1440, 1920]
    page.set_viewport_size({"width": 720, "height": 900})
    check_clipped(page, widths=(720,), toggle_band=False)


def test_found_by_role_the_table_is_one_table_with_its_column_headers_rows_and_cells(ui_contexts):
    page = _kit(ui_contexts, "light", DESK)
    expect(page.get_by_role("table")).to_have_count(1)
    table = _table(page)
    expect(table.get_by_role("columnheader")).to_have_text(
        ["Name", "State", "Group", "Last active", "Count", "Act", "Open"])
    # The label row, two group rows, eight rows and one problem line; the opened rows are
    # not shown until a row opens.
    expect(table.get_by_role("row")).to_have_count(12)
    # A row element draws one row of its six cells and the chevron's; the host takes no role.
    atlas = _row(page, "atlas")
    expect(atlas.get_by_role("row")).to_have_count(1)
    expect(atlas.get_by_role("cell")).to_have_count(7)
    expect(atlas.get_by_role("cell").nth(1)).to_have_text("working")
    assert atlas.get_attribute("role") is None
    expect(_row(page, "builder-1").get_by_role("row")).to_have_count(2)
    expect(_row(page, "builder-1").get_by_role("row").nth(1)).to_have_text(
        "The last read failed: the store is held by another shell.")
    expect(table.get_by_role("row").filter(has_text="Working now")).to_have_count(1)
    # Every state a row's mark takes is in the table, each drawn by its own shape.
    states = table.locator("moxi-ui-mark[plain]").evaluate_all(
        "(marks) => marks.map((mark) => mark.getAttribute('state'))")
    assert sorted(states) == sorted(["running", "scheduled", "yours", "idle", "held", "off", "done", "failed"])


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_plain_mark_is_no_button_and_is_hidden_from_a_screen_reader(ui_contexts, scheme):
    page = _kit(ui_contexts, scheme, DESK)
    marks = _table(page).locator("moxi-ui-mark[plain]")
    expect(marks).to_have_count(8)
    drawn = marks.evaluate_all("""(marks) => marks.map((mark) => {
      const root = mark.shadowRoot;
      const svg = root.querySelector("svg");
      const box = svg.getBoundingClientRect();
      const word = mark.nextElementSibling.getBoundingClientRect();
      return {buttons: root.querySelectorAll("button, [role]").length, hidden: root.firstChild.getAttribute("aria-hidden"),
              width: box.width, height: box.height, before: box.right <= word.left,
              shapes: svg.innerHTML};
    })""")
    for mark in drawn:
        assert mark["buttons"] == 0 and mark["hidden"] == "true", mark
        assert mark["width"] == 11 and mark["height"] == 11 and mark["before"], mark
    assert len({mark["shapes"] for mark in drawn}) == 8
    expect(_table(page).get_by_role("img")).to_have_count(0)
    expect(_table(page).get_by_role("button", name="working")).to_have_count(0)


def test_a_row_opens_by_its_chevron_its_one_control(ui_contexts, ui_press):
    page = _kit(ui_contexts, "light", DESK)
    row = _row(page, "kestrel")
    # One tab stop of its own and one element with aria-expanded, both the chevron.
    own = row.evaluate("""(row) => {
      const all = [...row.querySelectorAll("*"), ...row.shadowRoot.querySelectorAll("*")];
      const stops = all.filter((node) => node.tabIndex >= 0 && !node.hidden && node.getClientRects().length > 0);
      return {stops: stops.map((node) => node.localName),
              expanded: all.filter((node) => node.hasAttribute("aria-expanded")).length};
    }""")
    assert own == {"stops": ["button"], "expanded": 1}, own
    chevron = _chevron(page, "kestrel")
    expect(chevron).to_have_attribute("aria-expanded", "false")
    expect(chevron).to_have_accessible_name("Open kestrel")
    opened = row.locator(".opened-text")
    expect(opened).to_be_hidden()
    ui_press(chevron)
    expect(row).to_have_attribute("open", "")
    expect(chevron).to_have_attribute("aria-expanded", "true")
    expect(chevron).to_have_accessible_name("Close kestrel")
    expect(opened).to_be_visible()
    chevron.focus()
    page.keyboard.press("Enter")
    expect(row).not_to_have_attribute("open", "")
    expect(opened).to_be_hidden()
    # A click on the line opens it too.
    ui_press(row.locator("[slot=cell].c-at"))
    expect(row).to_have_attribute("open", "")
    assert page.evaluate("() => window.__kit.toggles") == ["kestrel", "kestrel", "kestrel"]


def test_a_button_in_a_cell_does_not_toggle_the_row(ui_contexts, ui_press):
    page = _kit(ui_contexts, "light", DESK)
    ui_press(_row(page, "atlas").get_by_role("button", name="Refresh"))
    assert page.evaluate("() => window.__kit.cellActs") == ["Refresh atlas"]
    assert page.evaluate("() => window.__kit.toggles") == []
    expect(_row(page, "atlas")).not_to_have_attribute("open", "")


def test_a_row_without_toggles_has_no_chevron_and_keeps_its_column(ui_contexts):
    page = _kit(ui_contexts, "light", DESK)
    seen = _row(page, "lantern").evaluate("""(row) => {
      const before = row.querySelector("[slot=cell]").getBoundingClientRect().width;
      row.removeAttribute("toggles");
      const button = row.shadowRoot.querySelector(".chev button");
      const out = {shown: button.getClientRects().length, expanded: row.shadowRoot.querySelectorAll("[aria-expanded]:not([hidden])").length,
                   width: row.querySelector("[slot=cell]").getBoundingClientRect().width === before};
      row.setAttribute("toggles", "");
      return out;
    }""")
    assert seen == {"shown": 0, "expanded": 0, "width": True}, seen


@pytest.mark.parametrize("width", [720, 390])
def test_at_720_px_and_under_the_table_stacks_each_row_into_a_card(ui_contexts, width):
    page = _kit(ui_contexts, "dark", {"width": width, "height": 900})
    expect(page.locator("moxi-fixture-page .moxi-labels")).to_be_hidden()
    card = page.locator("moxi-fixture-page moxi-ui-row[data-name='billing-export']").evaluate("""(row) => {
      const cells = [...row.querySelectorAll("[slot=cell]")].filter((cell) => cell.getClientRects().length > 0);
      return {lefts: [...new Set(cells.map((cell) => Math.round(cell.getBoundingClientRect().left)))].length,
              tops: cells.map((cell) => cell.getBoundingClientRect().top),
              labels: cells.map((cell) => getComputedStyle(cell, "::before").content)};
    }""")
    assert card["lefts"] == 1 and card["tops"] == sorted(card["tops"]), card
    # The box is under 960 px, so the page's container query has dropped its Group column;
    # the empty Act cell takes no line.
    assert card["labels"] == ["none", '"State"', '"Last active"', '"Count"'], card
    _no_side_scroll(page, width)
    ui_page_chevron = _chevron(page, "billing-export")
    expect(ui_page_chevron).to_be_visible()


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_empty_state_draws_its_parts_and_an_act_only_when_the_page_gives_one(ui_contexts, scheme):
    page = _kit(ui_contexts, scheme, DESK)
    empty = page.locator("moxi-fixture-page moxi-ui-empty")
    expect(empty.locator(".line")).to_have_text("No services yet")
    expect(empty.locator(".detail")).to_have_text("A module's services show here once one of them runs.")
    expect(empty.get_by_role("button", name="Start one")).to_be_visible()
    drawn = empty.evaluate("""(empty) => {
      const box = empty.shadowRoot.querySelector(".box");
      const ring = empty.shadowRoot.querySelector(".ring").getBoundingClientRect();
      const bare = document.createElement("moxi-ui-empty");
      bare.setAttribute("line", "Nothing here");
      empty.after(bare);
      const act = bare.shadowRoot.querySelector(".act").getClientRects().length;
      bare.remove();
      const sunken = getComputedStyle(document.documentElement).getPropertyValue("--moxi-bg-sunken");
      const probe = document.createElement("div");
      probe.style.background = sunken;
      document.body.append(probe);
      const want = getComputedStyle(probe).backgroundColor;
      probe.remove();
      return {bg: getComputedStyle(box).backgroundColor === want, ring: [ring.width, ring.height], act,
              left: Math.round(box.getBoundingClientRect().left - empty.getBoundingClientRect().left)};
    }""")
    assert drawn == {"bg": True, "ring": [40, 40], "act": 0, "left": 0}, drawn


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_failure_notice_folds_its_detail_and_copy_copies_it(ui_contexts, ui_press, scheme):
    page = _kit(ui_contexts, scheme, DESK)
    page.evaluate("""() => {
      window.__copied = [];
      Object.defineProperty(navigator, "clipboard", {configurable: true,
        value: {writeText: async (text) => { window.__copied.push(text); }}});
    }""")
    notice = page.locator("moxi-fixture-page moxi-ui-notice[kind=failure]")
    expect(notice.locator(".summary")).to_have_text("3 reads failed: the store is held")
    expect(notice.locator(".cause")).to_have_text("Another shell holds the store. Close it, then read again.")
    reads = notice.locator("li")
    expect(reads.first).to_be_hidden()
    fold = notice.get_by_role("button", name="Show the 3 reads")
    expect(fold).to_have_attribute("aria-expanded", "false")
    ui_press(fold)
    expect(reads).to_have_count(3)
    expect(reads.first).to_be_visible()
    expect(notice.get_by_role("button", name="Hide the 3 reads")).to_have_attribute("aria-expanded", "true")
    ui_press(notice.get_by_role("button", name="Copy"))
    expect(notice.get_by_role("button", name="Copied")).to_be_visible()
    assert page.evaluate("() => window.__copied") == [
        "sessions: the store is held\nusage: the store is held\ncomms: the store is held"]
    colours = notice.evaluate("""(notice) => {
      const probe = document.createElement("div");
      probe.style.color = "var(--moxi-state-failed)";
      document.body.append(probe);
      const failed = getComputedStyle(probe).color;
      probe.remove();
      const root = notice.shadowRoot;
      return {icon: getComputedStyle(root.querySelector(".mark moxi-ui-icon")).color === failed,
              summary: getComputedStyle(root.querySelector(".summary")).color === failed,
              border: getComputedStyle(root.querySelector(".box")).borderTopColor === failed};
    }""")
    assert colours == {"icon": True, "summary": False, "border": False}, colours


def test_the_waiting_notice_draws_the_amber_diamond_before_its_bold_words(ui_contexts):
    page = _kit(ui_contexts, "light", DESK)
    notice = page.locator("moxi-fixture-page moxi-ui-notice[kind=waiting]")
    expect(notice.locator(".summary")).to_have_text("billing-export waits on you: a question")
    mark = notice.locator("moxi-ui-mark[plain][state=yours]")
    expect(mark).to_have_count(1)
    assert mark.bounding_box()["x"] < notice.locator(".summary").bounding_box()["x"]
    expect(notice.get_by_role("button")).to_have_count(0)


def test_the_toast_buttons_take_the_kits_button_and_the_pages_font(ui_contexts):
    page = _kit(ui_contexts, "light", DESK)
    fonts = page.locator("moxi-fixture-page .tools button").evaluate_all(
        "(buttons) => buttons.map((b) => [getComputedStyle(b).fontFamily, getComputedStyle(b.getRootNode().host).fontFamily])")
    assert len(fonts) == 3 and all(mine == host for mine, host in fonts), fonts


# --- the frame ---------------------------------------------------------------------------

@pytest.mark.parametrize("scheme", SCHEMES)
def test_at_the_desk_the_pane_opens_beside_a_narrowed_list_and_closes_to_its_opener(ui_contexts, ui_press,
                                                                                     scheme):
    page = _kit(ui_contexts, scheme, DESK)
    frame = _frame(page)
    expect(_pane(page)).to_be_hidden()
    rest = _box(frame.locator(".list"))
    assert rest["width"] > 1000

    ui_press(_item(page, "kestrel"))
    expect(frame).to_have_attribute("open", "")
    expect(page).to_have_url(re.compile(r"/m/fixture/kit/item/kestrel$"))
    pane = _pane(page)
    expect(pane).to_be_visible()
    expect(pane).to_have_attribute("aria-label", "kestrel")
    lst, side = _box(frame.locator(".list")), _box(pane)
    assert lst["width"] == 432
    assert side["x"] >= lst["x"] + 432 and side["x"] + side["width"] > 1100
    assert pane.evaluate("(el) => getComputedStyle(el).backgroundColor") != "rgba(0, 0, 0, 0)"
    expect(frame.locator(".back")).to_be_hidden()
    _no_side_scroll(page, DESK["width"])

    # The pane holds to the window's top and scrolls on its own.
    assert pane.evaluate("(el) => getComputedStyle(el).position") == "sticky"
    assert pane.evaluate("(el) => el.scrollHeight > el.clientHeight")
    pane.hover()
    page.mouse.wheel(0, 400)
    expect(pane).not_to_have_js_property("scrollTop", 0)

    # Another item opens in the same pane; Close sends the signal and the focus goes back.
    ui_press(_item(page, "atlas"))
    expect(page.locator("moxi-fixture-page .head h2")).to_have_text("atlas")
    page.locator("moxi-fixture-page").get_by_role("button", name="Close").click()
    expect(frame).not_to_have_attribute("open", "")
    expect(pane).to_be_hidden()
    expect(page).to_have_url(re.compile(r"/m/fixture/kit$"))
    assert page.evaluate("() => window.__kit.closes") == 1
    expect(_item(page, "atlas")).to_be_focused()


def test_a_page_sets_the_panes_width_and_the_list_takes_the_rest(ui_contexts):
    page = _kit(ui_contexts, "light", DESK, "kit/item/kestrel")
    frame = _frame(page)
    expect(frame).to_have_attribute("open", "")
    frame.evaluate("(el) => el.setAttribute('pane-width-px', '540')")
    whole, pane = _box(frame), _pane(page)
    expect(pane).to_have_js_property("offsetWidth", 540)
    lst = _box(frame.locator(".list"))
    assert lst["width"] == whole["width"] - 540
    _no_side_scroll(page, DESK["width"])
    # In a frame narrower than twice the width, the list and the pane share it evenly.
    page.set_viewport_size({"width": 900, "height": 800})
    whole = _box(frame)
    expect(pane).to_have_js_property("offsetWidth", int(whole["width"] / 2))
    assert abs(_box(frame.locator(".list"))["width"] - whole["width"] / 2) <= 1
    _no_side_scroll(page, 900)
    # A width that is no whole number leaves the list at its own column.
    page.set_viewport_size(DESK)
    frame.evaluate("(el) => el.setAttribute('pane-width-px', 'wide')")
    expect(frame.locator(".list")).to_have_js_property("offsetWidth", 432)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_on_a_narrow_screen_the_pane_takes_the_lists_place_under_the_top_line(ui_contexts, ui_press, scheme):
    page = _kit(ui_contexts, scheme, PHONE)
    ui_press(_item(page, "ledger"))
    pane = _pane(page)
    box, top = _box(pane), _box(page.locator(".moxi-top"))
    # The full width of the panel, under the shell's top line, which stays in view.
    assert box["width"] >= PHONE["width"] - 32 and box["x"] + box["width"] <= PHONE["width"]
    assert box["y"] >= top["y"] + top["height"]
    expect(page.locator(".moxi-brand")).to_be_visible()
    back = _frame(page).get_by_role("button", name="‹ Fixture")
    expect(back).to_be_visible()
    # The back link is drawn in the dim text colour: the accent marks only the selection
    # and a dialog's confirming button.
    drawn, dim, accent = back.evaluate("""(el) => {
      const colour = (token) => {
        const probe = document.createElement("span");
        probe.style.color = `var(${token})`;
        document.body.append(probe);
        const seen = getComputedStyle(probe).color;
        probe.remove();
        return seen;
      };
      return [getComputedStyle(el).color, colour("--moxi-text-dim"), colour("--moxi-accent")];
    }""")
    assert drawn == dim != accent
    # The list under the pane is out of the tab order: Tab and Shift+Tab from the back
    # link never land on an item.
    expect(_item(page, "atlas")).to_be_hidden()
    items = page.locator("moxi-fixture-page .item:focus")
    back.focus()
    tab(page, back=True)
    expect(back).not_to_be_focused()
    assert items.count() == 0
    back.focus()
    for _ in range(12):
        tab(page)
        assert items.count() == 0
    # No contents list on a narrow screen; the page's margin stands above the document.
    reader = page.locator("moxi-fixture-page moxi-ui-markdown")
    expect(reader.locator(".toc")).to_be_hidden()
    assert _box(reader.locator("div.margin"))["y"] < _box(reader.locator(".doc"))["y"]
    _no_side_scroll(page, PHONE["width"])
    back.click()
    expect(pane).to_be_hidden()
    expect(_item(page, "ledger")).to_be_focused()
    _no_side_scroll(page, PHONE["width"])


def test_on_a_narrow_screen_the_pane_reads_from_the_top_and_the_list_keeps_its_scroll(ui_contexts, ui_press):
    page = _kit(ui_contexts, "light", {"width": PHONE["width"], "height": 220})
    # The last item at the window's foot: the icons below it are out of view.
    _item(page, "lantern").evaluate("(item) => item.scrollIntoView({block: 'end'})")
    scrolled = page.evaluate("() => scrollY")
    assert scrolled > 0
    ui_press(_item(page, "lantern"))
    expect(_pane(page)).to_be_visible()
    page.wait_for_function("() => scrollY === 0")
    _frame(page).get_by_role("button", name="‹ Fixture").click()
    expect(_pane(page)).to_be_hidden()
    page.wait_for_function("(expected) => scrollY === expected", arg=scrolled)
    expect(_item(page, "lantern")).to_be_focused()


def test_a_page_that_prevents_the_close_signal_keeps_the_pane(ui_contexts, ui_press):
    page = _kit(ui_contexts, "light", DESK, "kit/item/harbour")
    frame = _frame(page)
    expect(frame).to_have_attribute("open", "")
    page.evaluate("() => { window.__kit.keepOpen = true; }")
    page.locator("moxi-fixture-page").get_by_role("button", name="Close").click()
    assert page.evaluate("() => window.__kit.closes") == 1
    expect(frame).to_have_attribute("open", "")
    page.evaluate("() => { window.__kit.keepOpen = false; }")
    page.locator("moxi-fixture-page").get_by_role("button", name="Close").click()
    expect(frame).not_to_have_attribute("open", "")


# --- the reader --------------------------------------------------------------------------

@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_reader_draws_no_raw_html_and_its_contents_bring_a_heading_into_view(ui_contexts, scheme):
    page = _kit(ui_contexts, scheme, DESK, "kit/item/compass")
    reader = page.locator("moxi-fixture-page moxi-ui-markdown")
    doc = reader.locator(".doc")
    expect(doc.locator("h1#compass")).to_have_text("compass")
    expect(doc.locator("h2#when-to-use")).to_have_text("When to use")
    expect(doc).to_contain_text("<script>window.__ran = true</script>")
    assert doc.locator("script, img").count() == 0
    assert page.evaluate("() => window.__ran") is None
    expect(doc.locator("a")).to_have_attribute("href", "https://example.com")
    expect(doc.locator("a")).to_have_attribute("target", "_blank")
    expect(doc).not_to_contain_text("Front matter the reader leaves out")
    expect(doc.locator("table td").first).to_have_text("width")
    expect(doc.locator("pre code")).to_contain_text('name = "compass"')

    toc = reader.locator(".toc")
    expect(toc.get_by_role("button")).to_have_text(["compass", "When to use", "Steps", "Notes"])
    expect(reader.locator("section[slot=margin]")).to_contain_text("SKILL.md, 2 KB")
    lst = _box(doc)
    assert _box(reader.locator("div.margin"))["x"] > lst["x"] + lst["width"]
    notes = doc.locator("h3#notes")
    toc.get_by_role("button", name="Notes").click()
    expect(notes).to_be_focused()
    expect(notes).to_be_in_viewport()


# --- the keys ----------------------------------------------------------------------------

def test_the_list_keys_walk_read_find_and_close(ui_contexts):
    page = _kit(ui_contexts, "light", DESK)
    frame = _frame(page)
    expect(page.locator("moxi-fixture-page .keys")).to_have_text(
        "j k move, Enter read, o pop out, / find, Esc close")
    page.locator("body").click(position={"x": 5, "y": 5})
    page.keyboard.press("j")
    expect(page).to_have_url(re.compile(r"/kit/item/atlas$"))
    page.keyboard.press("j")
    page.keyboard.press("j")
    page.keyboard.press("k")
    expect(page).to_have_url(re.compile(r"/kit/item/kestrel$"))
    expect(page.locator("moxi-fixture-page .item[aria-current='true']")).to_have_text("kestrel")

    # Quiet in Find: j is typed, and Escape leaves the field without closing the pane.
    page.keyboard.press("/")
    find = page.locator("moxi-fixture-page").get_by_role("searchbox", name="Find")
    expect(find).to_be_focused()
    page.keyboard.type("jk")
    expect(find).to_have_value("jk")
    expect(page).to_have_url(re.compile(r"/kit/item/kestrel$"))
    page.keyboard.press("Escape")
    expect(find).not_to_be_focused()
    expect(frame).to_have_attribute("open", "")

    # With the sheet open, Escape closes the sheet alone.
    page.locator("moxi-fixture-page").get_by_role("button", name="Replace…").click()
    sheet = page.locator("moxi-ui-confirm")
    expect(sheet).to_be_attached()
    page.keyboard.press("j")
    expect(page).to_have_url(re.compile(r"/kit/item/kestrel$"))
    page.keyboard.press("Escape")
    expect(sheet).not_to_be_attached()
    expect(frame).to_have_attribute("open", "")

    page.locator("body").click(position={"x": 5, "y": 5})
    page.keyboard.press("Escape")
    expect(frame).not_to_have_attribute("open", "")
    # A key with Ctrl held stays the browser's.
    page.keyboard.press("Control+j")
    expect(frame).not_to_have_attribute("open", "")


def test_with_the_band_opened_at_a_phones_width_escape_closes_the_band_alone(ui_contexts):
    # At a phone's width the band starts hidden and its button opens it.
    page = _kit(ui_contexts, "light", PHONE, "kit/item/kestrel")
    frame = _frame(page)
    expect(frame).to_have_attribute("open", "")
    band, button = page.locator("#moxi-pages"), page.locator("#moxi-pages-button")
    expect(band).to_be_hidden()
    button.click()
    expect(band).to_be_visible()
    # The list behind the band takes no key.
    page.keyboard.press("j")
    expect(page).to_have_url(re.compile(r"/kit/item/kestrel$"))
    page.keyboard.press("Escape")
    expect(band).to_be_hidden()
    expect(button).to_be_focused()
    expect(frame).to_have_attribute("open", "")
    # With the band closed, the next Escape is the pane's.
    page.keyboard.press("Escape")
    expect(frame).not_to_have_attribute("open", "")


def test_with_the_band_shown_under_the_top_line_the_keys_and_escape_are_the_pages(ui_contexts):
    page = _kit(ui_contexts, "light", DESK, "kit/item/kestrel")
    frame = _frame(page)
    expect(frame).to_have_attribute("open", "")
    expect(page.locator("#moxi-pages")).to_be_visible()
    page.locator("body").click(position={"x": 5, "y": 5})
    page.keyboard.press("j")
    expect(page).not_to_have_url(re.compile(r"/kit/item/kestrel$"))
    page.keyboard.press("Escape")
    expect(frame).not_to_have_attribute("open", "")
    expect(page.locator("#moxi-pages")).to_be_visible()


def test_with_a_popover_open_escape_is_the_popovers_alone(ui_contexts):
    page = _kit(ui_contexts, "light", DESK, "kit/item/kestrel")
    frame = _frame(page)
    expect(frame).to_have_attribute("open", "")
    # The page places it in its own shadow root, hung from the pane's heading.
    page.evaluate("""() => {
      const root = document.querySelector("moxi-fixture-page").shadowRoot;
      const pop = document.createElement("moxi-ui-popover");
      pop.setAttribute("label", "Choices");
      pop.textContent = "The page's own content.";
      window.__kit.popoverCloses = [];
      pop.addEventListener("moxi-popover-close", (event) => window.__kit.popoverCloses.push(event.detail.reason));
      root.append(pop);
      pop.anchor = root.querySelector(".head h2");
    }""")
    popover = page.locator("moxi-fixture-page moxi-ui-popover")
    expect(popover).to_be_visible()
    # The list behind the popover takes no key.
    page.keyboard.press("j")
    expect(page).to_have_url(re.compile(r"/kit/item/kestrel$"))
    expect(page.locator("moxi-fixture-page .item[aria-current='true']")).to_have_text("kestrel")
    page.keyboard.press("Escape")
    page.wait_for_function("() => window.__kit.popoverCloses.length > 0")
    assert page.evaluate("() => window.__kit.popoverCloses") == ["escape"]
    expect(frame).to_have_attribute("open", "")
    assert page.evaluate("() => window.__kit.closes") == 0
    # With the popover removed, the next Escape is the pane's.
    popover.evaluate("(pop) => pop.remove()")
    page.keyboard.press("Escape")
    expect(frame).not_to_have_attribute("open", "")


# --- the sheet before the page's own act -------------------------------------------------

@pytest.mark.parametrize("size", [DESK, PHONE], ids=["desk", "narrow"])
def test_the_sheet_shows_the_change_and_runs_the_pages_act_once(ui_contexts, size):
    page = _kit(ui_contexts, "dark", size, "kit/item/lantern")
    page.locator("moxi-fixture-page").get_by_role("button", name="Replace…").click()
    sheet = page.locator("moxi-ui-confirm")
    expect(sheet.get_by_role("heading")).to_have_text("Replace lantern")
    expect(sheet.locator("[data-mark='removed']")).to_contain_text("model = a")
    expect(sheet.locator("[data-mark='added']")).to_contain_text("model = b")
    sheet.get_by_role("button", name="Replace the file").dblclick()
    expect(sheet).not_to_be_attached()
    page.wait_for_function("() => window.__kit.actions.length > 0")
    assert page.evaluate("() => window.__kit.actions") == ["replace done"]
    _no_side_scroll(page, size["width"])


# --- the toasts --------------------------------------------------------------------------

@pytest.mark.parametrize(("scheme", "size"), [("light", DESK), ("dark", PHONE)], ids=["desk-light", "narrow-dark"])
def test_toasts_stack_to_three_and_an_action_runs_once(ui_contexts, scheme, size):
    page = _kit(ui_contexts, scheme, size)
    kit = page.locator("moxi-fixture-page")
    toasts = page.locator("moxi-ui-toasts .toast")
    kit.get_by_role("button", name="Toast", exact=True).click()
    kit.get_by_role("button", name="Toast with Show").click()
    kit.get_by_role("button", name="Toast with Undo").click()
    expect(toasts).to_have_count(3)
    expect(toasts.first.locator("code")).to_have_text("kestrel")
    # Upward: the newest is at the bottom.
    assert _box(toasts.nth(2))["y"] > _box(toasts.nth(0))["y"]
    kit.get_by_role("button", name="Toast", exact=True).click()
    expect(toasts).to_have_count(3)
    expect(toasts.first).to_contain_text("builder-1 asks a question.")
    for toast in (toasts.nth(0), toasts.nth(1), toasts.nth(2)):
        box = _box(toast)
        assert box["x"] >= 0 and box["x"] + box["width"] <= size["width"]
    toasts.nth(1).get_by_role("button", name="Undo").dblclick()
    expect(toasts).to_have_count(2)
    toasts.first.get_by_role("button", name="Show").click()
    expect(toasts).to_have_count(1)
    assert page.evaluate("() => window.__kit.actions") == ["Undo", "Show"]


def test_a_toast_leaves_on_its_timer_and_stays_while_pointed_at_or_focused(ui_contexts):
    page = ui_contexts().pages[0]
    page.clock.install()
    page.set_viewport_size(DESK)
    page.goto("/m/fixture/kit")
    kit = page.locator("moxi-fixture-page")
    toasts = page.locator("moxi-ui-toasts .toast")
    kit.get_by_role("button", name="Toast", exact=True).click()
    page.clock.run_for(5000)
    kit.get_by_role("button", name="Toast with Undo").click()
    page.clock.run_for(1500)
    # Each on its own timer: the first is gone, the second stays.
    expect(toasts).to_have_count(1)
    toasts.first.hover()
    page.clock.run_for(20000)
    expect(toasts).to_have_count(1)
    toasts.first.get_by_role("button", name="Undo").focus()
    page.mouse.move(5, 5)
    page.clock.run_for(20000)
    expect(toasts).to_have_count(1)
    kit.get_by_role("searchbox", name="Find").focus()
    page.clock.run_for(6100)
    expect(toasts).to_have_count(0)


# --- the pop-out and the window form -----------------------------------------------------

@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_pop_out_opens_the_window_form_and_goes_back_into_the_page(ui_contexts, ui_press, scheme):
    page = _kit(ui_contexts, scheme, DESK, "kit/item/billing-export")
    with page.expect_popup() as opened:
        page.locator("moxi-fixture-page").get_by_role("button", name="Pop out").click()
    popup = opened.value
    popup.emulate_media(color_scheme=scheme)
    expect(popup).to_have_url(re.compile(r"/w/fixture/kit/item/billing-export$"))
    _expect_window_form(popup, "billing-export")
    popup.reload()
    _expect_window_form(popup, "billing-export")

    # Back into the page shows the route in the opener's page and closes the pop-out.
    page.locator("moxi-fixture-page").get_by_role("button", name="Close").click()
    expect(page).to_have_url(re.compile(r"/m/fixture/kit$"))
    with popup.expect_event("close"):
        try:
            popup.locator("#moxi-back-into").click()
        except Error as exc:
            # The click closes its own window, at times before the click call returns, and
            # the call then says the page is gone. Only that error passes: the close this
            # block waits for is what shows the click landed.
            if type(exc).__name__ != "TargetClosedError":
                raise
    expect(page).to_have_url(re.compile(r"/m/fixture/kit/item/billing-export$"))
    expect(_frame(page)).to_have_attribute("open", "")


def _expect_window_form(popup, item: str) -> None:
    frame = _frame(popup)
    expect(frame).to_have_attribute("windowed", "")
    expect(frame).to_have_attribute("open", "")
    expect(popup.locator("#moxi-window-name")).to_have_text(f"Fixture › {item}")
    expect(popup).to_have_title(f"{item} - Fixture - Moxi")
    expect(popup.locator("#moxi-back-into")).to_have_text("Back into the page")
    expect(popup.locator("#moxi-settings")).to_be_hidden()
    expect(popup.locator("#moxi-pages-button")).to_be_hidden()
    expect(frame.locator(".list")).to_be_hidden()
    expect(frame.locator(".back")).to_be_hidden()
    kit = popup.locator("moxi-fixture-page")
    expect(kit.locator(".head h2")).to_have_text(item)
    expect(kit.get_by_role("button", name="Pop out")).to_have_count(0)
    expect(kit.locator(".keys")).to_be_hidden()


def test_the_window_form_with_no_opener_goes_back_in_place(ui_contexts):
    page = _kit(ui_contexts, "light", PHONE, "kit")
    page.goto("/w/fixture/kit/item/compass")
    _expect_window_form(page, "compass")
    _no_side_scroll(page, PHONE["width"])
    page.keyboard.press("j")
    expect(page).to_have_url(re.compile(r"/w/fixture/kit/item/compass$"))
    page.locator("#moxi-back-into").click()
    expect(page).to_have_url(re.compile(r"/m/fixture/kit/item/compass$"))
    expect(_frame(page)).not_to_have_attribute("windowed", "")
    expect(page.locator("#moxi-settings")).to_be_visible()
    expect(page.locator("#moxi-back-into")).to_be_hidden()
