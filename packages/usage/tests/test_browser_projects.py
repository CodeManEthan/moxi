"""The Projects tab of usage's page in a browser, through a real shell that starts usage's
real page server: a small chart a place over the range on one scale, each opening Sessions
filtered to its place, and their table; the places of the same range, dearest first, with
their count, the range select, and a row opening Sessions filtered to it; and, on a shell
that leaves projects out, the same tab named Folders, each folder written under the home.

The shells are `tab_shells`' (see there for what they hold). No test changes what one
holds, so the tests hold under pytest-xdist in any order.
"""

from __future__ import annotations

import re
import sys

import pytest
from playwright.sync_api import expect

from tab_shells import SESSIONS, open_tab, seed_shell, view_of

fetch_read = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").fetch_read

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


def test_each_place_has_a_chart_of_its_30_days_on_one_scale(page):
    _panel, tab = projects(page)
    tab.get_by_role("combobox", name="Range").select_option(label="Last 30 days")
    charts = tab.locator("[data-part=charts]")
    expect(charts.locator(".ph")).to_contain_text("Projects, each day, Last 30 days")
    expect(charts.locator(".ph")).to_contain_text("One scale for all.")
    cells = charts.locator("[data-chart]")
    expect(cells.locator(".nm")).to_have_text(["proj-a", "proj-b", "~/work/scratch"])
    expect(cells.nth(0).locator(".vv")).to_have_text(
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


def test_the_charts_follow_the_range(page):
    _panel, tab = projects(page)
    tab.get_by_role("combobox", name="Range").select_option(label="Last 7 days")
    charts = tab.locator("[data-part=charts]")
    expect(charts.locator(".ph")).to_contain_text("Projects, each day, Last 7 days")
    cells = charts.locator("[data-chart]")
    expect(cells.first.locator(".vv")).to_have_text(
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
    expect(places.locator(".ph .b")).to_have_text("This window, dearest first")
    rows = places.locator("[data-part=place-rows] tbody tr")
    expect(rows.locator("td.pn")).to_have_text(["proj-a", "proj-b"])
    expect(rows.first.locator("td").nth(1)).to_have_text(re.compile(MONEY))
    expect(places.locator("[data-part=count]")).to_have_text("2 in all. Click one to see its sessions.")
    places.get_by_role("combobox", name="Range").select_option(label="Last 30 days")
    expect(rows.locator("td.pn")).to_have_text(["proj-a", "proj-b", "~/work/scratch"])
    expect(places.locator("[data-part=count]")).to_have_text("3 in all. Click one to see its sessions.")
    places.get_by_role("button", name="Table").click()
    expect(places.locator("table").nth(1)).to_be_visible()


LONG_NAME = "a-place-with-a-name-far-too-long-for-its-column-to-hold"


@pytest.mark.parametrize("width", [1440, 390])
def test_the_places_table_fits_its_box_and_cuts_only_a_long_name(shell, ui_contexts, width):
    """The dearest place given a long name and a cost in the thousands that is not whole:
    each figure's words stay inside their cell, the name alone is cut, and the table needs
    no sideways scroll in its box."""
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
    expect(table.locator("tbody tr").first.locator("td.n").first).to_have_text("at least $6,130")
    cells = table.locator("th, td").evaluate_all("""(cells) => cells.map((cell) => {
      const words = document.createRange();
      words.selectNodeContents(cell);
      const text = words.getBoundingClientRect();
      const own = cell.getBoundingClientRect();
      const style = getComputedStyle(cell);
      return {text: cell.textContent.trim(), name: cell.matches("td.pn"),
              left: text.left, right: text.right, cellLeft: own.left, cellRight: own.right,
              cut: cell.scrollWidth > cell.clientWidth,
              clipped: style.overflowX === "hidden" && style.textOverflow === "ellipsis"};
    })""")
    scroll = box.evaluate("(node) => ({scroll: node.scrollWidth, client: node.clientWidth,"
                          " right: node.getBoundingClientRect().right})")
    assert scroll["scroll"] <= scroll["client"], scroll
    assert all(cell["cellRight"] <= scroll["right"] + 0.5 for cell in cells), (scroll, cells)
    for cell in cells:
        if cell["name"]:
            assert cell["clipped"], cell
        else:
            assert cell["cellLeft"] - 0.5 <= cell["left"] and cell["right"] <= cell["cellRight"] + 0.5, cell
    long = next(cell for cell in cells if cell["text"] == LONG_NAME)
    assert long["cut"], long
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


def test_without_projects_the_tab_is_folders_and_names_each_under_the_home(small, ui_contexts):  # noqa: MX3 -- the Folders tab's own name
    page = ui_contexts(small).pages[0]
    panel = open_tab(page, "folders")
    expect(panel.get_by_role("tab", name="Folders")).to_have_attribute("aria-selected", "true")
    expect(panel.get_by_role("tab", name="Projects")).to_have_count(0)
    tab = view_of(panel).locator("[data-part=projects]")
    expect(tab.locator("[data-part=place-rows] tbody tr").first).to_be_visible()
    tab.get_by_role("combobox", name="Range").select_option(label="Last 30 days")
    expect(tab.locator("[data-part=charts] .ph")).to_contain_text("Folders, each day, Last 30 days")
    expect(tab.locator("[data-part=place-rows] thead th").first).to_have_text("Folder")
    expect(tab.locator("[data-part=place-rows] td.pn")).to_have_text(
        ["~/work/proj-a", "~/work/proj-b", "~/work/scratch"])
    tab.locator("[data-part=place-rows]").get_by_role("link", name="~/work/proj-b").click()
    expect(sentence_of(panel)).to_contain_text(", in ~/work/proj-b,")
