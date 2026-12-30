"""A session's own tab and Compare on usage's page in a browser, through a real shell that
starts usage's real page server: the tab's head (name, cost, project, models, span and
requests), its acts, the chart of its requests and the restart line, what its cost went to,
its subagents' map with a cell opening that subagent's requests and its rows, and the
table; then Compare, both sessions side by side with their charts and `On one scale`, the
larger figure of each row in bold, a side's name opening its own tab; and the render tests
of the tab, the tab with a subagent opened, and Compare.

The shell is `tab_shells`' (see there for what it holds): `fix the tests` has two
subagents, `tidy the notes` none. No test changes what it holds, so the tests hold under
pytest-xdist in any order.
"""

from __future__ import annotations

import re
import sys
import time

import pytest
from playwright.sync_api import expect

from tab_shells import DEAREST, SECOND, SESSIONS, cut_text, open_tab, seed_shell, view_of

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

_browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
ZONE = pytest.importorskip("moxi_ui.testing.times", reason="ui is not installed").ZONE

TIME = r"\d{1,2}:\d\d(?: [AP]M)?"
MONEY = r"(?:at least )?\$\d[\d,]*\.\d\d"
SESSION_ROUTE = f"sessions/claude/{DEAREST}"
COMPARE_ROUTE = f"compare/claude/{DEAREST}/claude/{SECOND}"


@pytest.fixture(scope="module")
def seeded_at() -> float:
    """The time the sessions and readings are seeded from, and the render tests' shots fix
    the page's clock at: the start of the half hour the module runs in. The dearest
    session's calls, 24 to 20 minutes before it, then span no whole hour its curve would
    label, and its subagents' calls fall at the same seconds of their minute in every run,
    so the pictures draw alike."""
    return float(int(time.time()) // 1800 * 1800)


@pytest.fixture(scope="module")
def shell(ui_shells, ui_shell_options, seeded_at):
    return seed_shell(ui_shells, SESSIONS, at=seeded_at, **ui_shell_options)


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


@pytest.fixture(scope="module")
def times_shell(ui_shells, ui_shell_options):
    """The same shell again, for the tests run in ui's time arrangements (`ui_times`),
    which set its zone and clock."""
    return seed_shell(ui_shells, SESSIONS, zone=ZONE, **ui_shell_options)


@pytest.fixture
def times_page(times_shell, ui_contexts, ui_times):
    return ui_times.context(times_shell).pages[0]


def session_tab(page, route: str = SESSION_ROUTE):
    panel = open_tab(page, route)
    tab = view_of(panel).locator("[data-part=session-tab]")
    expect(tab.locator("[data-part=agent-map]")).to_be_visible()
    return panel, tab


def compare(page):
    panel = open_tab(page, COMPARE_ROUTE)
    cmp = view_of(panel).locator("[data-part=compare]")
    expect(cmp.locator("[data-part=one-scale] tbody tr").first).to_be_visible()
    return panel, cmp


# --- a session's tab ---------------------------------------------------------------------------

def test_the_head_names_the_session_its_cost_and_its_span(times_page, ui_times):
    page = times_page
    panel, tab = session_tab(page)
    expect(panel.get_by_role("tab", name="fix the tests")).to_have_attribute("aria-selected", "true")
    expect(tab).to_have_attribute("data-session", f"claude/{DEAREST}")
    expect(tab.get_by_role("heading", name="fix the tests", level=2)).to_be_visible()
    # The page's title stays its one first-level heading.
    expect(panel.get_by_role("heading", level=1)).to_have_count(1)
    expect(panel.get_by_role("heading", level=1)).to_have_text("Usage")
    expect(tab.locator("[data-part=session-meta]")).to_have_text(re.compile(
        rf"^proj-a · claude-sonnet-4-5, claude-haiku-4-5 · "
        rf"(?:today|yesterday) {TIME} to {TIME} \(\d+ m\) · "
        r"10 requests, 6 by the main agent$"))
    expect(tab.locator("[data-part=session-cost]")).to_have_text(re.compile(rf"^{MONEY}$"))
    expect(tab.get_by_role("button", name="Compare with…")).to_be_visible()
    expect(tab.get_by_role("link", name="Open in Sessions")).to_have_attribute(
        "href", re.compile(r"^/m/sessions/"))
    ui_times.check(page.locator("#moxi-panel"))


def test_the_chart_of_its_requests_and_the_restart_line(page):
    _panel, tab = session_tab(page)
    requests = tab.locator("[data-part=requests]")
    expect(requests.get_by_role("heading", level=2)).to_have_text("Each request, and the context it carried")
    expect(tab.locator("[data-part=restart]")).to_have_text(
        re.compile(r"^Restart point \d+k · 1\.5x \d+k · 2x \d+k for this session$"))


def test_what_the_cost_went_to_by_class(page):
    _panel, tab = session_tab(page)
    went = tab.locator("[data-part=went]")
    expect(went.get_by_role("heading", level=2)).to_have_text("Went to")
    expect(went.locator("li span:not(.n)")).to_contain_text(["Output", "Cache reads", "Input"])
    expect(went.locator("li[data-class] .n").first).to_have_text(re.compile(r"^(\$\d+\.\d\d|<\$0\.01)$"))


def test_the_subagents_map_opens_a_subagents_requests_and_shows_their_rows(times_page, ui_times):
    page = times_page
    _panel, tab = session_tab(page)
    expect(tab.locator("[data-part=agents-head] h2")).to_have_text(re.compile(rf"^2 subagents, {MONEY} of {MONEY}$"))
    cells = tab.locator("[data-part=agent-map]").get_by_role("button")
    expect(cells).to_have_count(2)
    # A cell is named by its model and its start, never by its id.
    expect(cells.first).to_have_attribute("aria-label", re.compile(rf"^(Haiku|Sonnet) {TIME}: {MONEY}"))
    cells.first.click()
    expect(page).to_have_url(re.compile(rf"/m/usage/sessions/claude/{DEAREST}/[\w-]+$"))
    expect(cells.first).to_have_attribute("aria-pressed", "true")
    expect(tab.locator("[data-part=opened-agent]")).to_be_visible()
    cells.first.click()
    expect(page).to_have_url(re.compile(rf"/m/usage/sessions/claude/{DEAREST}$"))
    expect(tab.locator("[data-part=opened-agent]")).to_have_count(0)
    show = tab.locator("[data-part=agents-head]").get_by_role("button", name="Show")
    show.click()
    expect(tab.locator("[data-list=agents] moxi-ui-row").first).to_be_visible()
    tab.locator("[data-part=agents-head]").get_by_role("button", name="Hide").click()
    expect(tab.locator("[data-list=agents]")).to_have_count(0)
    ui_times.check(page.locator("#moxi-panel"))


def test_the_table_opens_under_the_tab(page):
    _panel, tab = session_tab(page)
    act = tab.locator("[data-part=session-acts]").get_by_role("button", name="Table")
    act.click()
    expect(act).to_have_attribute("aria-expanded", "true")
    expect(tab.locator("[data-part=session-table] table tbody tr").first).to_be_visible()
    act.click()
    expect(tab.locator("[data-part=session-table]")).to_have_count(0)


def test_a_session_with_no_subagent_has_no_map(page):
    panel = open_tab(page, f"sessions/claude/{SECOND}")
    tab = view_of(panel).locator("[data-part=session-tab]")
    expect(tab.get_by_role("heading", name="tidy the notes")).to_be_visible()
    expect(tab.locator("[data-part=went]")).to_be_visible()
    expect(tab.locator("[data-part=agents-head]")).to_have_count(0)


# --- Compare -----------------------------------------------------------------------------------

def test_compare_puts_both_sessions_side_by_side_with_their_charts(times_page, ui_times):
    page = times_page
    panel, cmp = compare(page)
    expect(panel.get_by_role("tab", name="fix the tests")).to_have_count(1)
    expect(panel.get_by_role("tab", name="tidy the notes")).to_have_count(1)
    sides = cmp.locator("[data-side]")
    expect(sides).to_have_count(2)
    expect(sides.nth(0).locator("h2")).to_have_text("fix the tests")
    expect(sides.nth(1).locator("h2")).to_have_text("tidy the notes")
    for side in (sides.nth(0), sides.nth(1)):
        expect(side.locator(".meta")).to_have_text(
            re.compile(rf"^proj-a · (?:today|yesterday) {TIME} to {TIME}$"))
    # Only the side with subagents has a map, and its cells open nothing here.
    expect(sides.nth(0).locator("[data-part=agent-map]")).to_be_visible()
    expect(sides.nth(0).locator("[data-part=agent-map]").get_by_role("button")).to_have_count(0)
    expect(sides.nth(0).locator("[data-part=side-agents]")).to_be_visible()
    expect(sides.nth(1).locator("[data-part=side-agents]")).to_have_count(0)
    ui_times.check(page.locator("#moxi-panel"))


def test_on_one_scale_gives_each_figure_side_by_side_the_larger_in_bold(page):
    _panel, cmp = compare(page)
    scale = cmp.locator("[data-part=one-scale]")
    expect(scale.get_by_role("heading", level=2)).to_have_text("On one scale")
    expect(scale.locator("thead th")).to_have_text(["", "fix the tests", "tidy the notes"])
    labels = scale.locator("tbody th")
    expect(labels).to_contain_text(["Cost", "Cost an hour", "Active", "Requests", "Output", "Context at the end",
                                    "Subagents"])
    requests = scale.locator('tr[data-row="requests"] td')
    expect(requests).to_have_text(["10", "3"])
    expect(requests.nth(0)).to_have_class(re.compile(r"\blarger\b"))
    expect(requests.nth(1)).not_to_have_class(re.compile(r"\blarger\b"))
    expect(scale.locator('tr[data-row="subagents"] td')).to_have_text([re.compile(rf"^2, {MONEY}$"), "none"])
    style = ("el => { const s = getComputedStyle(el); return {weight: Number(s.fontWeight), color: s.color, "
             "display: s.display, align: s.textAlign, top: el.getBoundingClientRect().top}; }")
    larger, other = requests.nth(0).evaluate(style), requests.nth(1).evaluate(style)
    assert larger["weight"] >= 600 > other["weight"]
    # Bold and nothing else: the same colour as the other side's figure, on the same row.
    assert (larger["color"], larger["display"], larger["align"], larger["top"]) == (
        other["color"], other["display"], other["align"], other["top"])


def test_a_sides_name_opens_its_own_tab(page):
    panel, cmp = compare(page)
    cmp.locator('[data-side="b"]').get_by_role("button", name="tidy the notes").click()
    expect(page).to_have_url(re.compile(rf"/m/usage/sessions/claude/{SECOND}$"))
    expect(view_of(panel).locator("[data-part=session-name]")).to_have_text("tidy the notes")


# --- the render tests ------------------------------------------------------------------------

def look(page, ui_render, pytestconfig, route: str, clock_at: float) -> None:
    """With `--ui-shots` the shots of `route`, the page's clock fixed at `clock_at`; else the
    clipped-text check at each width with the band of pages shown and hidden, which finds
    nothing cut but what lies past the shown edge of a box that scrolls by design."""
    if pytestconfig.getoption("--ui-shots"):
        ui_render(page, module="usage", route=route, fixed_text=True, clock_at=clock_at)
        return
    read = _browser.read_clipped(page, module="usage", route=route)
    assert len(read) == 16
    assert cut_text(read) == []


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_a_sessions_tab_cuts_off_no_text_at_any_width(shell, ui_contexts, ui_render, pytestconfig,
                                                      seeded_at):
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]
    session_tab(page)
    look(page, ui_render, pytestconfig, SESSION_ROUTE, seeded_at)


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_a_sessions_tab_with_a_subagent_opened_cuts_off_no_text_at_any_width(shell, ui_contexts, ui_render,
                                                                             pytestconfig, seeded_at):
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]
    _panel, tab = session_tab(page)
    tab.locator("[data-part=agent-map]").get_by_role("button").first.click()
    expect(tab.locator("[data-part=opened-agent]")).to_be_visible()
    route = re.search(r"/m/usage/(sessions/claude/[^?#]+)$", page.url).group(1)
    look(page, ui_render, pytestconfig, route, seeded_at)


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_compare_cuts_off_no_text_at_any_width(shell, ui_contexts, ui_render, pytestconfig, seeded_at):
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]
    compare(page)
    look(page, ui_render, pytestconfig, COMPARE_ROUTE, seeded_at)
