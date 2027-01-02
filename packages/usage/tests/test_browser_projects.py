"""The Projects tab of usage's page in a browser, through a real shell that starts usage's
real page server: two sections, each found by its heading, their tables in the kit's look
and none in the page's own; a small chart a place over the range on one scale, each
opening Sessions filtered to its place, and their table, a place's name over its column as
written; the places of the same range, dearest first, with their count, and a row opening
Sessions filtered to it; the range select on a line of its own before and above both
sections, at a desktop and a phone width, with projects and without, and the two days of a
range of one's own directly under it; a long name whole in the table and over its chart;
and, on a shell that leaves projects out, the same tab named Folders, each folder written
under the home. The render test of the tab, and the same clipped-text check with the
charts' table, the figures and the two days open.

The shells are `tab_shells`' (see there for what they hold). No test changes what one
holds, so the tests hold under pytest-xdist in any order.
"""

from __future__ import annotations

import re
import sys

import pytest
from playwright.sync_api import expect

from tab_shells import SESSIONS, cut_text, open_tab, seed_shell, sideways, view_of

_browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
fetch_read = _browser.fetch_read
press = _browser.press
read_clipped = _browser.read_clipped
settled = _browser.settled

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

MONEY = r"(?:at least )?\$\d[\d,]*\.\d\d"


@pytest.fixture(scope="module")
def shell(ui_shells, ui_shell_options):
    return seed_shell(ui_shells, SESSIONS, **ui_shell_options)


@pytest.fixture(scope="module")
def small(ui_shells, ui_shell_options):
    """The same sessions on a shell that leaves projects out."""
    return seed_shell(ui_shells, SESSIONS, projects=(),
                      **{**ui_shell_options, "leave_out": ["projects"]})


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


def projects(page, route: str = "projects"):
    panel = open_tab(page, route)
    tab = view_of(panel).locator("[data-part=projects]")
    expect(tab.locator("[data-part=place-rows] tbody tr").first).to_be_visible()
    expect(tab.locator("[data-part=charts] [data-chart]").first).to_be_visible()
    return panel, tab


def sentence_of(panel):
    return view_of(panel).locator("[data-part=sessions-tab] [data-part=sentence]")


def test_the_two_sections_are_found_by_their_headings_and_their_tables_are_the_kits(page):
    _panel, tab = projects(page)
    charts = tab.get_by_role("heading", name="Projects, each day, This window")
    places = tab.get_by_role("heading", name="This window, dearest first")
    expect(charts).to_be_visible()
    expect(places).to_be_visible()
    expect(tab.get_by_role("heading", level=2)).to_have_count(2)
    expect(tab.locator("[data-part=charts] h2")).to_have_text("Projects, each day, This window")
    expect(tab.locator("[data-part=places] h2")).to_have_text("This window, dearest first")
    press(tab.locator("[data-part=charts-table]"))
    press(tab.locator("[data-part=figures-toggle]"))
    expect(tab.locator("table")).to_have_count(3)
    expect(tab.locator("table.moxi-table")).to_have_count(3)
    expect(tab.locator("table.tbl, .tbl")).to_have_count(0)


def test_each_place_has_a_chart_of_its_30_days_on_one_scale(page):
    _panel, tab = projects(page)
    tab.get_by_role("combobox", name="Range").select_option(label="Last 30 days")
    charts = tab.locator("[data-part=charts]")
    expect(charts.get_by_role("heading")).to_have_text("Projects, each day, Last 30 days")
    expect(charts).to_contain_text("One scale for all.")
    cells = charts.locator("[data-chart]")
    expect(cells.locator("[data-part=place-name]")).to_have_text(["proj-a", "proj-b", "~/work/scratch"])
    expect(cells.nth(0).locator("[data-part=place-figure]")).to_have_text(
        re.compile(rf"^{MONEY} in the last 30 days · {MONEY} this window$"))
    # Each spark is drawn on the one scale: the same top for every chart.
    sparks = cells.locator("moxi-ui-spark")
    expect(sparks).to_have_count(3)
    tops = sparks.evaluate_all("nodes => nodes.map((node) => node.getAttribute('max'))")
    assert len(tops) == 3 and len(set(tops)) == 1, tops
    charts.get_by_role("button", name="Table").click()
    # A row a day, a column a place.
    expect(charts.locator("table tbody tr")).to_have_count(30)
    expect(charts.locator("table thead th")).to_contain_text(["proj-a", "proj-b", "~/work/scratch"])
    expect(charts.locator("[data-chart]")).to_have_count(0)


def test_a_place_over_the_charts_table_keeps_its_letters_as_written(page):
    """The charts' table's header names each place as it is written, `proj-a` and not
    `PROJ-A`, while the column of days is labelled in the kit's capitals."""
    _panel, tab = projects(page)
    charts = tab.locator("[data-part=charts]")
    press(charts.get_by_role("button", name="Table"))
    heads = charts.locator("table thead th")
    expect(heads.nth(1)).to_have_text("proj-a")
    shown = heads.evaluate_all("(cells) => cells.map((cell) => cell.innerText.trim())")
    assert shown[1:3] == ["proj-a", "proj-b"], shown
    assert shown[0] == shown[0].upper(), shown


def test_the_charts_follow_the_range(page):
    _panel, tab = projects(page)
    tab.get_by_role("combobox", name="Range").select_option(label="Last 7 days")
    charts = tab.locator("[data-part=charts]")
    expect(charts.get_by_role("heading")).to_have_text("Projects, each day, Last 7 days")
    cells = charts.locator("[data-chart]")
    expect(cells.first.locator("[data-part=place-figure]")).to_have_text(
        re.compile(rf"^{MONEY} in the last 7 days · {MONEY} this window$"))
    # The figures come with the range's table and each spark with its place's own daily
    # read, so the test waits until every chart has drawn its spark.
    expect(cells.locator(".plot:not(:has(moxi-ui-spark))")).to_have_count(0)
    lengths = cells.locator("moxi-ui-spark").evaluate_all(
        "nodes => nodes.map((node) => node.getAttribute('values').trim().split(/\\s+/).length)")
    assert lengths and all(length == 7 for length in lengths), lengths
    charts.get_by_role("button", name="Table").click()
    expect(charts.locator("table tbody tr")).to_have_count(7)


def test_a_chart_opens_sessions_filtered_to_its_place(page):
    panel, tab = projects(page)
    tab.locator('[data-part=charts] a[data-chart]', has_text="proj-b").click()
    expect(page).to_have_url(re.compile(r"/m/usage/sessions$"))
    expect(sentence_of(panel)).to_contain_text(", in proj-b,")
    expect(view_of(panel).locator("select[data-filter=place] option:checked")).to_have_text("proj-b")


def test_the_places_of_this_window_are_listed_dearest_first_and_the_range_widens_them(page):
    _panel, tab = projects(page)
    places = tab.locator("[data-part=places]")
    expect(places.get_by_role("heading")).to_have_text("This window, dearest first")
    rows = places.locator("[data-part=place-rows] tbody tr")
    expect(rows.locator("td[data-col=name]")).to_have_text(["proj-a", "proj-b"])
    expect(rows.first.locator("td").nth(1)).to_have_text(re.compile(MONEY))
    expect(places.locator("[data-part=count]")).to_have_text("2 in all. Click one to see its sessions.")
    tab.locator("[data-part=range-line]").get_by_role("combobox", name="Range").select_option(label="Last 30 days")
    expect(rows.locator("td[data-col=name]")).to_have_text(["proj-a", "proj-b", "~/work/scratch"])
    expect(places.locator("[data-part=count]")).to_have_text("3 in all. Click one to see its sessions.")
    places.get_by_role("button", name="Table").click()
    expect(places.locator("table").nth(1)).to_be_visible()


#: Where the range line and the two days stand against both sections: in the markup and in
#: the order a keyboard moves through, before the first chart and the table; on the page,
#: wholly above both, whether the sections stand side by side or one under the other.
_ORDER_OF = """(tab) => {
  const line = tab.querySelector("[data-part=range-line]");
  const custom = tab.querySelector("[data-part=custom]");
  const charts = tab.querySelector("[data-part=charts]");
  const places = tab.querySelector("[data-part=places]");
  const select = line.querySelector("select[data-part=range]");
  const before = (a, b) => b !== null && Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
  const focusable = [...tab.querySelectorAll("a[href], button, select, input")];
  const box = (node) => node === null ? null : node.getBoundingClientRect().toJSON();
  return {
    lineFirst: tab.firstElementChild === line,
    customNext: custom === null ? null : line.nextElementSibling === custom,
    selectFirstFocus: focusable[0] === select,
    beforeCharts: before(line, charts), beforePlaces: before(line, places),
    beforeChart: before(select, charts.querySelector("[data-chart]")),
    beforeTable: before(select, places.querySelector("table")),
    inPlaces: places.contains(select), inCharts: charts.contains(select),
    placesHeadActs: places.querySelector(".moxi-section-head .moxi-section-acts") !== null,
    line: box(line), select: box(select), custom: box(custom), charts: box(charts), places: box(places),
    chart: box(charts.querySelector("[data-chart]")), table: box(places.querySelector("table")),
  };
}"""


def assert_menu_over_both(tab, *, label: str, drawn: bool = True) -> dict:
    """The range menu, and the two days while they show, stand before and above both
    sections: first in the markup and the keyboard's order, wholly above the first chart
    and the table (where `drawn`), and neither in the table's head nor in the charts'."""
    seen = tab.evaluate(_ORDER_OF)
    assert seen["lineFirst"] and seen["selectFirstFocus"], (label, seen)
    assert seen["beforeCharts"] and seen["beforePlaces"], (label, seen)
    assert not seen["inPlaces"] and not seen["inCharts"] and not seen["placesHeadActs"], (label, seen)
    over = seen["line"] if seen["custom"] is None else seen["custom"]
    if seen["custom"] is not None:
        assert seen["customNext"], (label, seen)
        assert seen["line"]["bottom"] <= seen["custom"]["top"] + 0.5, (label, seen)
    for part in ("charts", "places"):
        assert over["bottom"] <= seen[part]["top"] + 0.5, (label, part, seen)
    if drawn:
        assert seen["beforeChart"] and seen["beforeTable"], (label, seen)
        assert seen["select"]["bottom"] <= min(seen["chart"]["top"], seen["table"]["top"]), (label, seen)
    return seen


@pytest.mark.parametrize("width", [1440, 390])
@pytest.mark.parametrize("which", ["projects", "folders"])
def test_the_range_menu_stands_before_the_charts_and_the_table(shell, small, ui_contexts, which, width):
    """At a desktop and a phone width, with projects installed and without: the range menu
    is on a line of its own before the first chart and before the table, by its place on
    the page and in the markup, and the table's heading keeps its words with nothing at its
    right; at the desktop width the two sections stand side by side under it. Choosing a
    range there changes both sections."""
    on = shell if which == "projects" else small
    page = ui_contexts(on, viewport={"width": width, "height": 900}).pages[0]
    panel = open_tab(page, which)
    tab = view_of(panel).locator("[data-part=projects]")
    expect(tab.locator("[data-part=place-rows] tbody tr").first).to_be_visible()
    expect(tab.locator("[data-part=charts] [data-chart]").first).to_be_visible()
    noun = "Projects" if which == "projects" else "Folders"
    label = f"{which}@{width}"
    seen = assert_menu_over_both(tab, label=label)
    if width >= 1440:
        assert abs(seen["charts"]["top"] - seen["places"]["top"]) < 1, (label, seen)
    else:
        assert seen["charts"]["bottom"] <= seen["places"]["top"] + 0.5, (label, seen)
    expect(tab.locator("[data-part=places] .moxi-section-head")).to_have_text("This window, dearest first")
    tab.locator("[data-part=range-line]").get_by_role("combobox", name="Range").select_option(label="Last 30 days")
    expect(tab.locator("[data-part=charts] h2")).to_have_text(f"{noun}, each day, Last 30 days")
    expect(tab.locator("[data-part=places] h2")).to_have_text("Last 30 days, dearest first")
    expect(tab.locator("[data-part=place-rows] tbody tr")).to_have_count(3)
    assert_menu_over_both(tab, label=f"{label} last 30 days")


@pytest.mark.parametrize("width", [1440, 390])
def test_the_two_days_stand_under_the_menu_above_both_sections(shell, ui_contexts, width):
    """A range of one's own: its two days show directly under the menu, above both
    sections; `Set` takes both to them; and over days with no place and no chart the menu
    and the two days stay where they are, so another range can be chosen."""
    page = ui_contexts(shell, viewport={"width": width, "height": 900}).pages[0]
    _panel, tab = projects(page)
    menu = tab.locator("[data-part=range-line]").get_by_role("combobox", name="Range")
    menu.select_option("custom")
    form = tab.locator("[data-part=custom]")
    expect(form.locator("input[name=since]")).to_be_visible()
    assert_menu_over_both(tab, label=f"custom@{width}")
    charts_head = tab.locator("[data-part=charts] h2")
    places_head = tab.locator("[data-part=places] h2")
    form.locator("input[name=since]").fill("2020-01-01")
    form.locator("input[name=until]").fill("2020-01-02")
    form.get_by_role("button", name="Set").click()
    expect(charts_head).to_have_text(re.compile(r"^Projects, each day, .*2020"))
    expect(places_head).to_have_text(re.compile(r"2020.*, dearest first$"))
    expect(tab.locator("[data-part=place-rows]")).to_have_count(0)
    expect(tab.locator("[data-part=charts] [data-chart]")).to_have_count(0)
    expect(form).to_be_visible()
    assert_menu_over_both(tab, label=f"custom, nothing in range@{width}", drawn=False)
    menu.select_option(label="Last 30 days")
    expect(charts_head).to_have_text("Projects, each day, Last 30 days")
    expect(tab.locator("[data-part=custom]")).to_have_count(0)
    expect(tab.locator("[data-part=place-rows] tbody tr")).to_have_count(3)
    assert_menu_over_both(tab, label=f"custom, then last 30 days@{width}")


LONG_NAME = "a-place-with-a-name-far-too-long-for-its-column-to-hold"


@pytest.mark.parametrize("width", [1440, 390])
def test_the_places_table_fits_its_box_and_keeps_a_long_name_whole(shell, ui_contexts, width):
    """The dearest place given a long name and a cost in the thousands that is not whole:
    each figure's words stay on one line inside their cell, the name wraps in its column
    and is whole, the table needs no sideways scroll in its box, and over the place's chart
    the name is whole too."""
    page = ui_contexts(shell, viewport={"width": width, "height": 900}).pages[0]

    def long_place(route):
        answer = fetch_read(route)
        body = answer.json()
        body["rows"][0].update(project=LONG_NAME, cost=6130.42, complete=False, output=7.5e6)
        route.fulfill(response=answer, json=body)

    page.route(re.compile(r"/m/usage/api/projects\?"), long_place)
    _panel, tab = projects(page)
    box = tab.locator("[data-part=place-scroll]")
    table = box.locator("[data-part=place-rows]")
    expect(table.locator("tbody tr").first.locator("td[data-col=cost]")).to_have_text("at least $6,130")
    # Every answer of the places has the long name first, the one read before the leading
    # window is known too: the cells are measured once the last read is drawn, so no later
    # drawing of the rows takes a cell out between finding the cells and measuring them.
    settled(page)
    cells = table.locator("th, td").evaluate_all("""(cells) => cells.map((cell) => {
      const words = document.createRange();
      words.selectNodeContents(cell);
      const text = words.getBoundingClientRect();
      const own = cell.getBoundingClientRect();
      const style = getComputedStyle(cell);
      return {text: cell.textContent.trim(), name: cell.matches("td[data-col=name]"),
              left: text.left, right: text.right, top: text.top, bottom: text.bottom,
              cellLeft: own.left, cellRight: own.right, cellTop: own.top, cellBottom: own.bottom,
              lines: text.height / (parseFloat(style.lineHeight) || 1.25 * parseFloat(style.fontSize)),
              cut: cell.scrollWidth > cell.clientWidth,
              clipped: style.overflowX !== "visible" || style.textOverflow === "ellipsis"};
    })""")
    scroll = box.evaluate("(node) => ({scroll: node.scrollWidth, client: node.clientWidth,"
                          " right: node.getBoundingClientRect().right})")
    assert scroll["scroll"] <= scroll["client"], scroll
    assert all(cell["cellRight"] <= scroll["right"] + 0.5 for cell in cells), (scroll, cells)
    for cell in cells:
        assert not cell["clipped"] and not cell["cut"], cell
        assert cell["cellLeft"] - 0.5 <= cell["left"] and cell["right"] <= cell["cellRight"] + 0.5, cell
        assert cell["cellTop"] - 0.5 <= cell["top"] and cell["bottom"] <= cell["cellBottom"] + 0.5, cell
        if not cell["name"]:
            assert cell["lines"] < 1.6, cell
    long = next(cell for cell in cells if cell["text"] == LONG_NAME)
    assert long["lines"] >= 1.6, long
    over = tab.locator(f'[data-part=charts] [data-chart="{LONG_NAME}"] [data-part=place-name]')
    expect(over).to_have_text(LONG_NAME)
    chart = over.evaluate("""(name) => {
      const words = document.createRange();
      words.selectNodeContents(name);
      const text = words.getBoundingClientRect();
      const own = name.getBoundingClientRect();
      const style = getComputedStyle(name);
      return {left: text.left, right: text.right, ownLeft: own.left, ownRight: own.right,
              cut: name.scrollWidth > name.clientWidth,
              clipped: style.overflowX !== "visible" || style.textOverflow === "ellipsis"};
    }""")
    assert not chart["cut"] and not chart["clipped"], chart
    assert chart["ownLeft"] - 0.5 <= chart["left"] and chart["right"] <= chart["ownRight"] + 0.5, chart
    # A read the page sends again may still be in its handler as the context closes; what
    # it meets then is not the test's.
    page.unroute_all(behavior="ignoreErrors")


def test_a_place_row_opens_sessions_filtered_to_it(page):
    panel, tab = projects(page)
    tab.locator("[data-part=place-rows]").get_by_role("link", name="proj-a").click()
    expect(page).to_have_url(re.compile(r"/m/usage/sessions$"))
    expect(sentence_of(panel)).to_contain_text(", in proj-a,")
    expect(view_of(panel).locator("table[data-table=sessions-tab] td[data-col=project]")).to_have_text(
        ["proj-a", "proj-a"])


# --- the render test -------------------------------------------------------------------------

@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_projects_cuts_off_no_text_at_any_width(shell, ui_contexts, ui_render, pytestconfig):
    """The Projects tab, seeded: with `--ui-shots` its shots; else the clipped-text check at
    each width with the band of pages shown and hidden, which finds nothing cut but what
    lies past the shown edge of a box that scrolls by design; and from 1280 px up the
    places table needs no sideways scroll in the kit's box."""
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]
    _panel, tab = projects(page)
    if pytestconfig.getoption("--ui-shots"):
        ui_render(page, module="usage", route="projects", fixed_text=True)
        return
    expect(tab.locator("[data-part=range-line] [data-part=range]")).to_be_visible()
    read = read_clipped(page, module="usage", route="projects")
    assert len(read) == 16
    assert cut_text(read) == []
    for width in (1280, 1440, 1920):
        page.set_viewport_size({"width": width, "height": 900})
        settled(page)
        seen = sideways(tab.locator(".moxi-box > [data-part=place-scroll]"))
        assert seen["scroll"] <= seen["client"], (width, seen)


@pytest.mark.timeout(600, method="thread")
def test_projects_with_its_tables_open_cuts_off_no_text_at_any_width(shell, ui_contexts):
    """The Projects tab with the charts' table, every figure of the places and the two days
    of a range of one's own open under the range menu: the clipped-text check at each width
    with the band of pages shown and hidden finds nothing cut but what lies past the shown
    edge of a box that scrolls by design."""
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]
    _panel, tab = projects(page)
    press(tab.locator("[data-part=charts-table]"))
    press(tab.locator("[data-part=figures-toggle]"))
    expect(tab.locator("table.moxi-table")).to_have_count(3)
    tab.locator("[data-part=range-line]").get_by_role("combobox", name="Range").select_option("custom")
    expect(tab.locator("[data-part=custom] input[name=since]")).to_be_visible()
    read = read_clipped(page)
    assert len(read) == 16
    assert cut_text(read) == []


def test_without_projects_the_tab_is_folders_and_names_each_under_the_home(small, ui_contexts):  # noqa: MX3 -- the Folders tab's own name
    page = ui_contexts(small).pages[0]
    panel = open_tab(page, "folders")
    expect(panel.get_by_role("tab", name="Folders")).to_have_attribute("aria-selected", "true")
    expect(panel.get_by_role("tab", name="Projects")).to_have_count(0)
    tab = view_of(panel).locator("[data-part=projects]")
    expect(tab.locator("[data-part=place-rows] tbody tr").first).to_be_visible()
    tab.get_by_role("combobox", name="Range").select_option(label="Last 30 days")
    expect(tab.locator("[data-part=charts]").get_by_role("heading")).to_have_text("Folders, each day, Last 30 days")
    expect(tab.locator("[data-part=place-rows] thead th").first).to_have_text("Folder")
    expect(tab.locator("[data-part=place-rows] td[data-col=name]")).to_have_text(
        ["~/work/proj-a", "~/work/proj-b", "~/work/scratch"])
    tab.locator("[data-part=place-rows]").get_by_role("link", name="~/work/proj-b").click()
    expect(sentence_of(panel)).to_contain_text(", in ~/work/proj-b,")
