"""The Overview tab of usage's page in a browser, through a real shell that starts usage's
real page server: the page's title and summary over the band; its order (the limits, the
warning, the cost figure, what needs a look, what the rest of the window buys, then the
history) with no tokens headline; the leading window's tile and each other window's, a
fill time on each exactly when its row has one and no state's tone on any; the cost
figure; the unpriced model under `Needs a look`, one notice with `Price it` under it; the working of what the rest buys; the
daily chart's switches; Token kinds' line, its count at the line's end however long its
figures; the calendar of the last windows, drawn as the Windows tab draws it, its month
names clear of each other; the pace chart's end labels clear of its lines; the window's
dearest sessions, each opening its own tab; and the render test of Overview and the
Windows tab, and the same clipped-text check with their charts shown as tables.

The shell is `tab_shells`' (see there for what it holds). No test changes what it holds,
so the tests hold under pytest-xdist in any order.
"""

from __future__ import annotations

import json
import re
import sys

import pytest
from playwright.sync_api import expect

from tab_shells import DEAREST, SESSIONS, cut_text, open_tab, seed_readings, seed_shell, view_of

_browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
fetch_read = _browser.fetch_read
press = _browser.press
read_clipped = _browser.read_clipped

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

TIME = r"\d{1,2}:\d\d(?: [AP]M)?"
#: A time the page names against its own date: none on that date, else `today`,
#: `yesterday`, `tomorrow`, a weekday or a date (`Nov 3`, `Nov 3, 2027`).
WHEN = rf"(?:(?:today|yesterday|tomorrow|[A-Z][a-z]{{2}}(?: \d{{1,2}}(?:, \d{{4}})?)?) )?(?:at )?{TIME}"
MONEY = r"(?:at least )?\$\d[\d,]*\.\d\d"
#: A figure of tokens, as a headline of them would give it: `51.2M output tokens`, `Output 51.2M`.
TOKENS_FIGURE = re.compile(r"\d[\d.,]*[kMB]?\s+(?:output\s+)?tokens|Output\s+\d", re.I)
#: The parts of Overview in the order the page draws them, as each is marked.
PARTS = ("[data-part=head], [data-part=fill], [data-part=cost-figure], [data-group=looks], "
         "[data-group=buys], [data-group=chart], [data-group=kinds], [data-group=calendar], "
         "[data-group=dearest]")


@pytest.fixture(scope="module")
def shell(ui_shells, ui_shell_options):
    return seed_shell(ui_shells, SESSIONS, **ui_shell_options)


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


@pytest.fixture(scope="module")
def times_shell(ui_shells, ui_shell_options):
    """The same shell again, for the tests run in ui's time arrangements (`ui_times`),
    which set its zone and clock."""
    return seed_shell(ui_shells, SESSIONS, **ui_shell_options)


@pytest.fixture
def times_page(times_shell, ui_contexts, ui_times):
    return ui_times.context(times_shell).pages[0]


def overview(page):
    panel = open_tab(page)
    expect(panel.locator("[data-part=view]")).to_have_attribute("data-tab", "overview")
    return panel


def part_of(name: str) -> str:
    """The selector of `PARTS` that marks the part `parts_in_order` calls `name`."""
    return next(one for one in PARTS.split(", ") if one.endswith(f"={name}]"))


def parts_in_order(panel) -> list[str]:
    return view_of(panel).evaluate(f"""el => [...el.querySelectorAll({json.dumps(PARTS)})]
        .map((node) => node.dataset.part || node.dataset.group)""")


def limit_rows(page, route: str = "") -> list[dict]:
    """Opens the page at `route` and returns the rows of the limits answer it read."""
    with page.expect_response(re.compile(r"/m/usage/api/limits(\?|$)")) as answer:
        panel = open_tab(page, route)
    return panel, answer.value.json()["rows"]


def key_of(row: dict) -> str:
    return f"{row['harness']}/{row['limit_id']}/{row['window_minutes']}"


@pytest.fixture(scope="module")
def direct_answer_shell(ui_shells, ui_shell_options):
    shell = seed_shell(ui_shells, SESSIONS, readings=False, **ui_shell_options)
    done = shell.moxi("config", "set", "usage", "limits.pull_claude", "false")
    assert done.returncode == 0, done.stdout + done.stderr
    seed_readings(shell, """
import time
from moxi_usage import readings

now = time.time()
with readings.open_store() as conn:
    readings.keep_claude_answer(conn, "claude", [
        readings.Reading("claude", "plan", 300, "five_hour", None, None,
                         now - 60, readings.CLAUDE_USAGE),
        readings.Reading("claude", "plan", 10080, "seven_day", 40, now + 86400,
                         now - 60, readings.CLAUDE_USAGE),
    ])
""")
    return shell


def test_an_idle_claude_answer_shows_its_week_and_explains_its_missing_five_hours(
        direct_answer_shell, ui_contexts):
    page = ui_contexts(direct_answer_shell).pages[0]
    panel = overview(page)
    head = panel.locator('[data-part="head"][data-limit="claude/plan/10080"]')
    expect(head.get_by_text("60% left", exact=False).first).to_be_visible()
    expect(head.get_by_text(re.compile(r"Resets .*Read", re.DOTALL))).to_be_visible()
    expect(head.locator("moxi-ui-meter[tick]")).to_have_count(0)
    expect(head.locator("[data-part=say]")).to_have_count(0)
    expect(panel.get_by_text("Claude reports no such window for this account now")).to_be_visible()


# --- the order -----------------------------------------------------------------------------

def test_overview_runs_limits_warning_cost_looks_buys_then_history(page):
    panel = overview(page)
    view = view_of(panel)
    order = ["head", "cost-figure", "looks", "buys", "chart", "kinds", "calendar", "dearest"]
    # Most parts come from a read of their own, in no set order: the order is read once
    # each is drawn.
    for name in order:
        expect(view.locator(part_of(name))).to_be_visible()
    assert parts_in_order(panel) == order
    # The warning sits over the strip, on every tab; Overview does not draw it again
    # while the band holds it.
    band = panel.locator("[data-part=band]")
    expect(band).to_have_attribute("data-kind", "fill")
    strip = panel.get_by_role("tablist", name="Usage views")
    assert band.bounding_box()["y"] < strip.bounding_box()["y"] < view.bounding_box()["y"]
    expect(view.locator("[data-part=fill]")).to_have_count(0)
    # Nothing comes between the limits and the cost figure.
    assert view.locator("[data-part=head]").evaluate(
        "el => el.nextElementSibling && el.nextElementSibling.dataset.part") == "cost-figure"


def test_the_page_opens_with_its_title_and_summary_over_the_band_and_the_strip(page):
    panel = overview(page)
    header = panel.locator("[data-part=header]")
    expect(header.get_by_role("heading", level=1)).to_have_text("Usage")
    summary = header.locator("[data-part=summary]")
    expect(summary.locator("[data-piece=lead]")).to_have_text("Claude's week leads")
    expect(summary.locator("[data-piece=cost]")).to_have_text(re.compile(rf"^{MONEY} this window$"))
    expect(summary.locator("[data-piece=read]")).to_have_text(re.compile(rf"^read {WHEN}$"))
    band = panel.locator("[data-part=band]")
    expect(band).to_be_visible()
    top = header.bounding_box()
    assert top["y"] + top["height"] <= band.bounding_box()["y"], (top, band.bounding_box())


def test_overviews_tiles_carry_no_state_colour(page):
    """A tile a window, the lead's first, and no meter on them in a state's tone, though
    Codex's week fills before it resets."""
    view = view_of(overview(page))
    tiles = view.locator("[data-part=tiles]")
    expect(tiles.locator("[data-part=lead]")).to_be_visible()
    expect(tiles.locator("[data-tile]")).to_have_count(3)
    expect(tiles.locator("moxi-ui-meter")).to_have_count(4)
    expect(tiles.locator("moxi-ui-meter[tone]")).to_have_count(0)
    # Each meter's bar runs the width of its tile's content.
    bars = tiles.locator("moxi-ui-meter").evaluate_all("""nodes => nodes.map((node) => [
        node.shadowRoot.querySelector(".bar").getBoundingClientRect().width,
        node.parentElement.clientWidth - parseFloat(getComputedStyle(node.parentElement).paddingLeft)
            - parseFloat(getComputedStyle(node.parentElement).paddingRight)])""")
    assert all(bar > 0 and abs(bar - room) <= 1 for bar, room in bars), bars


def test_no_headline_counts_tokens_and_tokens_wait_on_the_charts_switch(page):
    panel = overview(page)
    view = view_of(panel)
    expect(view.locator("[data-part=cost-figure] [data-part=figure]")).to_have_text(re.compile(MONEY))
    for part in ("head", "cost-figure"):
        expect(view.locator(f"[data-part={part}]")).not_to_contain_text(TOKENS_FIGURE)
    measure = view.get_by_role("radiogroup", name="Chart shows")
    expect(measure.get_by_role("radio", name="Cost")).to_have_attribute("aria-checked", "true")
    expect(measure.get_by_role("radio", name="Tokens")).to_have_attribute("aria-checked", "false")


# --- the limits ----------------------------------------------------------------------------

def test_the_head_names_the_leading_window_and_says_when_it_fills_and_resets(times_page, ui_times):
    page = times_page
    panel, rows = limit_rows(page)
    head = view_of(panel).locator("[data-part=head]")
    expect(head).to_have_attribute("data-limit", "claude/plan/10080")
    lead = next(row for row in rows if key_of(row) == "claude/plan/10080")
    assert lead["full_at"] is not None
    expect(head.locator("[data-part=left]")).to_have_text("40% left")
    expect(head.locator(".ov-of")).to_have_text("of Claude's week")
    expect(head.locator("[data-part=sub]")).to_have_text(re.compile(
        rf"^Resets {WHEN}, in \d+ d \d+ h\. Fills {WHEN} at the last hour's pace\. "
        rf"Read (?:today|yesterday) {TIME} from .+\.how this is worked out$"))
    # The curve and the pace say when it fills too.
    expect(head.locator("[data-part=curve]")).to_be_visible()
    expect(head.locator("[data-part=curve] [data-part=newest]")).to_have_text("60% used now")
    expect(head.locator("[data-part=recent]")).to_contain_text(re.compile(rf"The last hour alone would fill it {WHEN}"))
    # The meter at the strip's end is on every tab but Overview.
    expect(panel.locator("[data-part=meter]")).to_have_count(0)
    ui_times.check(page.locator("#moxi-panel"))


def test_each_other_windows_line_says_its_fill_time_exactly_when_its_row_has_one(
        times_page, ui_times):
    page = times_page
    panel, rows = limit_rows(page)
    others = view_of(panel).locator("[data-part=others]")
    expect(others.locator("[data-limit]")).to_have_count(3)
    keyed = {key_of(row): row for row in rows}
    seen = others.locator("[data-limit]").evaluate_all("nodes => nodes.map((node) => node.dataset.limit)")
    assert sorted(seen) == ["claude/plan/300", "codex/codex/10080", "codex/codex/300"]
    for key in seen:
        line = others.locator(f'[data-limit="{key}"]')
        expect(line).to_contain_text(re.compile(rf"% left of the (5-hour|week), resets {WHEN}"))
        if keyed[key]["full_at"] is None:
            expect(line).not_to_contain_text("fills")
        else:
            expect(line).to_contain_text(re.compile(rf", fills {WHEN}"))
    # Of the seeded windows only Codex's week fills before it resets.
    assert keyed["codex/codex/10080"]["full_at"] is not None
    assert keyed["claude/plan/300"]["full_at"] is None
    assert keyed["codex/codex/300"]["full_at"] is None
    ui_times.check(page.locator("#moxi-panel"))


def test_with_no_fill_time_on_its_row_the_head_says_none(times_page, ui_times):
    page = times_page
    def without_fill(route):
        answer = fetch_read(route)
        body = answer.json()
        for row in body["rows"]:
            row["full_at"] = None
        route.fulfill(response=answer, json=body)

    page.route(re.compile(r"/m/usage/api/limits(\?|$)"), without_fill)
    # The topic `limits` opens with the server's own value, fill times and all, and replaces
    # the read's; with the push stream refused the read's value is the one the page keeps.
    page.route(re.compile(r"/m/ui/api/push(\?|$)"), lambda route: route.abort())
    panel = overview(page)
    head = view_of(panel).locator("[data-part=head]")
    expect(head.locator("[data-part=sub]")).to_have_text(
        re.compile(rf"^Resets {WHEN}, in \d+ d \d+ h\. Read (?:today|yesterday)"))
    expect(head.locator("[data-part=sub]")).not_to_contain_text("Fills")
    expect(view_of(panel).locator("[data-part=others]")).not_to_contain_text("fills")
    ui_times.check(page.locator("#moxi-panel"))


def test_a_windows_line_opens_its_working_and_close_shuts_it(page):
    panel = overview(page)
    view = view_of(panel)
    line = view.locator('[data-part=others] a[data-limit="codex/codex/10080"]')
    press(line)
    expect(page).to_have_url(re.compile(r"/m/usage/limit/codex/codex/10080$"))
    expect(line).to_have_attribute("aria-expanded", "true")
    expect(view.locator("[data-part=others] [data-part=opened]")).to_be_visible()
    press(line)
    expect(page).to_have_url(re.compile(r"/m/usage/$"))
    expect(view.locator("[data-part=opened]")).to_have_count(0)


# --- cost, looks and buys ------------------------------------------------------------------

def test_the_cost_figure_gives_this_windows_cost_its_trend_and_spark(page):
    panel = overview(page)
    cost = view_of(panel).locator("[data-part=cost-figure]")
    expect(cost.locator(".cap")).to_have_text("This window so far, Claude")
    # A session used a model with no price, so the figure is a floor and says so.
    expect(cost.locator("[data-part=figure]")).to_contain_text(re.compile(r"^at least \$\d+\.\d\d"))
    expect(cost.locator("[data-part=figure] [data-part=not-whole]")).to_have_count(1)
    expect(cost.locator("[data-part=trend]")).to_have_text(re.compile(r"^[▲▼] [\d,]+% on last window"))
    expect(cost.locator("moxi-ui-spark")).to_be_visible()


def test_needs_a_look_tells_the_model_with_no_price_as_one_notice_with_price_it_under_it(page):
    panel = overview(page)
    looks = view_of(panel).locator("[data-group=looks]")
    expect(looks.locator(".gk")).to_have_text("Needs a look")
    notice = looks.locator("moxi-ui-notice[data-notice=unpriced]")
    expect(notice).to_have_count(1)
    expect(notice).to_have_attribute("kind", "waiting")
    expect(notice).to_have_attribute("summary", "acme-large-1 has no price")
    expect(notice).to_have_attribute(
        "cause", re.compile(r'^[\d.]+k tokens in the last 30 days count as \$0, so 30-day totals read "at least"\.$'))
    # No running session is past its mark, so there is no box of rows, and the model is no row.
    expect(looks.locator(".gl")).to_have_count(0)
    expect(looks.locator("[data-look]")).to_have_count(0)
    # Price it stands directly under the notice, not folded into it.
    price = looks.locator('[data-unpriced="acme-large-1"]')
    expect(price.get_by_role("button", name="Price it")).to_be_visible()
    assert notice.evaluate("el => el.nextElementSibling.dataset.unpriced") == "acme-large-1"
    assert notice.bounding_box()["y"] + notice.bounding_box()["height"] <= price.bounding_box()["y"]


def test_what_the_rest_buys_opens_its_working_and_closes_it(page):
    panel = overview(page)
    buys = view_of(panel).locator("[data-group=buys]")
    expect(buys.locator("[data-part=buys] b")).to_have_text(re.compile(r"^40% left buys about"))
    how = buys.get_by_role("button", name="how this is worked out")
    press(how)
    expect(buys.locator("[data-part=working] li").first).to_be_visible()
    press(buys.get_by_role("button", name="Close"))
    expect(buys.locator("[data-part=working]")).to_have_count(0)
    expect(how).to_have_attribute("aria-expanded", "false")


# --- the history ---------------------------------------------------------------------------

def test_the_daily_chart_switches_between_cost_and_tokens_and_its_splits(page):
    panel = overview(page)
    chart = view_of(panel).locator("[data-group=chart]")
    expect(chart.locator(".gk")).to_have_text("Each day, last 30")
    svg = chart.locator("svg[data-part=chart]").first
    expect(svg).to_have_attribute("aria-label", re.compile("cost", re.I))
    split = chart.get_by_role("radiogroup", name="Split")
    for name in ("By kind", "By model", "By project"):
        expect(split.get_by_role("radio", name=name)).to_be_visible()
    press(split.get_by_role("radio", name="By model"))
    expect(chart.locator("[data-part=legend] li")).to_contain_text(["claude-sonnet-4-5", "claude-haiku-4-5"])
    press(chart.get_by_role("radiogroup", name="Chart shows").get_by_role("radio", name="Tokens"))
    expect(chart.locator("svg[data-part=chart]").first).to_have_attribute("aria-label", re.compile("token", re.I))
    # The page's choices are held for the document's life: Cost again leaves the split.
    press(chart.get_by_role("radiogroup", name="Chart shows").get_by_role("radio", name="Cost"))
    expect(split.get_by_role("radio", name="By model")).to_have_attribute("aria-checked", "true")


def test_a_long_token_kinds_line_keeps_its_count_at_the_lines_end(shell, ui_contexts):
    """Token kinds' one line under the chart, with figures in the billions and each `at
    least`, its longest words: the count that opens it ends where the line ends, and the
    words end before it."""
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]

    def long_figures(route):
        answer = fetch_read(route)
        body = answer.json()
        body["total"]["unknown_rows"] = 3
        for item in body["total"]["split"]:
            item["cost"] *= 1e7
        route.fulfill(response=answer, json=body)

    page.route(re.compile(r"/m/usage/api/terms\?(?!.*by=agent)"), long_figures)
    kinds = view_of(overview(page)).locator("[data-group=kinds]")
    expect(kinds.locator("[data-part=closed]")).to_contain_text("at least $")
    count = kinds.locator("[data-part=count]")
    expect(count).to_have_text(re.compile(r" tokens$"))
    line = kinds.locator(".one").bounding_box()
    link = count.bounding_box()
    words = kinds.locator("[data-part=closed]").bounding_box()
    assert abs((link["x"] + link["width"]) - (line["x"] + line["width"])) <= 0.5, (link, line)
    assert words["x"] + words["width"] <= link["x"], (words, link)


def test_the_dearest_session_over_the_chart_opens_its_tab(page):
    panel = overview(page)
    top = view_of(panel).locator("[data-part=dearest-session]")
    expect(top).to_have_text(re.compile(rf"^Dearest session\s*fix the tests\s*{MONEY}$"))
    press(top.get_by_role("link", name="fix the tests"))
    expect(page).to_have_url(re.compile(rf"/m/usage/sessions/claude/{DEAREST}$"))
    expect(panel.get_by_role("tab", name="fix the tests")).to_have_attribute("aria-selected", "true")


def test_the_calendar_has_a_column_a_window_and_its_table_a_row_a_day(page):
    panel = overview(page)
    calendar = view_of(panel).locator("[data-group=calendar]")
    expect(calendar.locator(".gk")).to_have_text("13 windows, a column each")
    cells = calendar.locator("svg rect[data-day]")
    expect(cells.first).to_be_visible()
    columns = cells.evaluate_all("nodes => new Set(nodes.map((node) => node.getAttribute('x'))).size")
    assert columns == 13
    days = cells.evaluate_all("nodes => nodes.map((node) => node.dataset.day)")
    today = days[-1]
    press(calendar.get_by_role("button", name="Table"))
    table = calendar.locator("table[data-part=calendar-table]")
    expect(table.locator("thead th")).to_have_text(["Day", "Window", "Est. cost"])
    # A row a day up to today, as the chart has a cell a day.
    expect(table.locator("tbody tr")).to_have_count(len(days))
    expect(table.locator(f'tbody tr[data-row="{today}"] td').nth(2)).to_have_text(re.compile(MONEY))
    press(calendar.get_by_role("button", name="Chart"))
    expect(cells.first).to_be_visible()


@pytest.mark.parametrize("width", [390, 1280])
def test_the_calendars_month_names_and_the_pace_charts_end_labels_stay_clear(shell, ui_contexts, width):
    """No month's name over the calendar touches the one before it, and the pace chart's
    end labels are drawn after its every line and dot, in a halo of the box's colour."""
    page = ui_contexts(shell, viewport={"width": width, "height": 900}).pages[0]
    view = view_of(overview(page))
    heads = view.locator("[data-group=calendar] svg text.head")
    expect(heads.first).to_be_visible()
    boxes = sorted((heads.nth(at).bounding_box() for at in range(heads.count())), key=lambda box: box["x"])
    for before, after in zip(boxes, boxes[1:]):
        assert before["x"] + before["width"] < after["x"], (before, after)
    ends = view.locator("svg.ov-curve text.end")
    expect(ends.first).to_be_attached()
    drawn = view.locator("svg.ov-curve").evaluate("""svg => {
        const nodes = [...svg.querySelectorAll("*")];
        const first = nodes.findIndex((node) => node.matches("text.end"));
        const box = getComputedStyle(svg.closest("[data-part=run]")).backgroundColor;
        return {
          past: [...svg.querySelectorAll("text.end[text-anchor=middle], text.end[text-anchor=end]")]
            .filter((node) => node.getBBox().x + node.getBBox().width > svg.querySelector(".resetl").x1.baseVal.value - 2)
            .map((node) => node.textContent),
          after: nodes.slice(first).filter((node) => node.matches("line, path, circle, polyline, rect")).length,
          halos: [...svg.querySelectorAll("text.end")].map((node) => {
            const style = getComputedStyle(node);
            return [style.paintOrder.split(" ")[0], style.stroke === box, parseFloat(style.strokeWidth) >= 6];
          }),
        };
    }""")
    assert drawn["after"] == 0, drawn
    assert drawn["past"] == [], "a fill time ends left of the reset line"
    assert drawn["halos"] and all(halo == ["stroke", True, True] for halo in drawn["halos"]), drawn


@pytest.mark.parametrize("route", ["", "windows"])
def test_on_a_phone_a_tables_words_stay_whole_and_the_parts_keep_their_edges(shell, ui_contexts, route):
    """At 390 px each cell of a chart's table keeps its words on one line, in a box that
    scrolls; Token kinds' count, once under its line, starts where the line does; and the
    Windows tab's inspector is as wide as the chart over it."""
    page = ui_contexts(shell, viewport={"width": 390, "height": 844}).pages[0]
    view = view_of(open_tab(page, route))
    expect(view).to_have_attribute("data-tab", route or "overview")
    expect(view.locator("svg.cal").first).to_be_visible()
    if route:
        chart, inspector = (view.locator(part).bounding_box() for part in (".wmain", ".winsp"))
        assert abs(chart["width"] - inspector["width"]) <= 1, (chart, inspector)
    else:
        kinds = view.locator("[data-group=kinds]")
        words, count = (kinds.locator(f"[data-part={part}]").bounding_box() for part in ("closed", "count"))
        assert abs(words["x"] - count["x"]) <= 1, (words, count)
    toggles = view.locator("[data-part=table-toggle]", has_text="Table")
    expect(toggles.first).to_be_visible()
    while toggles.count() > 0:
        press(toggles.first)
    expect(view.locator("table.moxi-table").first).to_be_visible()
    broken = view.locator("table.moxi-table :is(th, td)").evaluate_all("""cells => cells.filter((cell) => {
        const range = document.createRange();
        range.selectNodeContents(cell);
        return range.getBoundingClientRect().height > 1.6 * parseFloat(getComputedStyle(cell).lineHeight);
    }).map((cell) => cell.textContent.trim())""")
    assert broken == []


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_day_of_little_use_is_told_from_a_day_of_none(shell, ui_contexts, theme):
    """The heat map's lowest step, over the box's colour, stands clear of an unused day's."""
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]
    page.emulate_media(color_scheme=theme)
    view = view_of(open_tab(page, "windows"))
    expect(view.locator("svg .hc.h1").first).to_be_attached()
    low, none = view.evaluate("""view => {
        const grey = (text) => text.match(/[0-9.]+/g).slice(0, 3).map(Number).reduce((a, b) => a + b) / 3;
        const low = view.querySelector("svg .hc.h1");
        let box = low.closest("svg");
        while (/rgba\\(.*, 0\\)|transparent/.test(getComputedStyle(box).backgroundColor)) box = box.parentElement;
        const style = getComputedStyle(low);
        const share = parseFloat(style.fillOpacity);
        return [grey(style.fill) * share + grey(getComputedStyle(box).backgroundColor) * (1 - share),
                grey(getComputedStyle(view.querySelector("svg .hc.h0")).fill)];
    }""")
    assert abs(low - none) >= 16, (low, none)


def test_the_calendar_puts_each_day_in_the_same_window_as_the_windows_tab(page):
    """One calendar, drawn on both tabs: each day sits in the same window's column."""
    def columns_of(calendar) -> dict[str, int]:
        return calendar.locator("svg rect[data-day]").evaluate_all("""nodes => {
          const xs = [...new Set(nodes.map((node) => Number(node.getAttribute('x'))))].sort((a, b) => a - b);
          return Object.fromEntries(nodes.map((node) => [node.dataset.day, xs.indexOf(Number(node.getAttribute('x')))]));
        }""")

    panel = overview(page)
    on_overview = view_of(panel).locator("[data-group=calendar]")
    expect(on_overview.locator("svg rect[data-day]").first).to_be_visible()
    first = columns_of(on_overview)
    press(panel.get_by_role("tab", name="Windows"))
    on_windows = view_of(panel).locator("[data-part=calendar]")
    expect(on_windows.locator("rect[data-day]").first).to_be_visible()
    second = columns_of(view_of(panel).locator("[data-part=calendar-group]"))
    assert first == second
    # `now` sits under the open window's column, the last, on both tabs.
    for calendar in (on_windows, on_overview):
        if calendar is on_overview:
            press(panel.get_by_role("tab", name="Overview"))
        now = calendar.locator("text.now")
        expect(now).to_have_text("now")
        last = calendar.locator("rect[data-day]").evaluate_all(
            "nodes => Math.max(...nodes.map((node) => Number(node.getAttribute('x'))))")
        assert float(now.get_attribute("x")) == last


def test_the_windows_dearest_sessions_each_open_their_tab_and_all_sessions_opens_sessions(page):
    panel = overview(page)
    dearest = view_of(panel).locator("[data-group=dearest]")
    expect(dearest.locator(".gk")).to_have_text("Dearest this window")
    links = dearest.locator("[data-part=dearest] a[data-session]")
    expect(links).to_have_count(3)
    expect(links.first).to_have_text("fix the tests")
    expect(links.nth(1)).to_have_text("tidy the notes")
    expect(dearest.locator(".foot")).to_have_text(re.compile(rf"^4 sessions, {MONEY} in all\. All sessions$"))
    press(links.nth(1))
    expect(page).to_have_url(re.compile(r"/m/usage/sessions/claude/[0-9a-f-]+$"))
    expect(view_of(panel).locator("[data-part=session-name]")).to_have_text("tidy the notes")
    page.go_back()
    press(view_of(panel).get_by_role("link", name="All sessions"))
    expect(page).to_have_url(re.compile(r"/m/usage/sessions$"))
    expect(view_of(panel)).to_have_attribute("data-tab", "sessions")


def test_the_line_on_a_total_not_whole_is_not_on_overview(page):
    """The line that says a total is not whole belongs to Sessions, whose filters set what
    it lists; Overview's own figures mark themselves."""
    panel = overview(page)
    expect(view_of(panel).locator("[data-group=dearest]")).to_be_visible()
    # With no dim line to draw the page draws no lines part at all, so count the line.
    expect(panel.locator("[data-part=lines] p", has_text="total is not whole")).to_have_count(0)


# --- the render test -------------------------------------------------------------------------

#: The boxes on these tabs that scroll sideways by design when what they hold is wider than
#: they are, as at 390 px: the tab strip (ui's tabs) and the Windows tab's bars. What lies
#: past their shown edge is scrolled to, not cut.
SCROLL_BOXES = ("the scroll box moxi-usage-page > moxi-ui-tabs > div.list",
                "the scroll box moxi-usage-page > div.scroll")


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
@pytest.mark.parametrize("route", ["", "windows"])
def test_overview_and_windows_cut_off_no_text_at_any_width(shell, ui_contexts, ui_render, pytestconfig,
                                                           route):
    """Overview and the Windows tab, seeded: with `--ui-shots` their shots; else the
    clipped-text check at each width with the band of pages shown and hidden, which finds
    nothing cut but what lies past the shown edge of a box that scrolls by design."""
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]
    panel = open_tab(page, route)
    expect(view_of(panel)).to_have_attribute("data-tab", route or "overview")
    if pytestconfig.getoption("--ui-shots"):
        ui_render(page, module="usage", route=route, fixed_text=True)
        return
    read = read_clipped(page, module="usage", route=route)
    assert len(read) == 16
    cut = [f"at {one['width']} px, {one['band']}: {found}" for one in read for found in one["found"]
           if not any(box in found for box in SCROLL_BOXES)]
    assert cut == []


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_overview_with_an_idle_claude_answer_at_any_width(
        direct_answer_shell, ui_contexts, ui_render, pytestconfig):
    # The fragment gives these shots their own name while opening Overview.
    route = "#idle-claude"
    page = ui_contexts(direct_answer_shell, viewport={"width": 1280, "height": 900}).pages[0]
    panel = open_tab(page, route)
    expect(view_of(panel)).to_have_attribute("data-tab", "overview")
    head = panel.locator('[data-part="head"][data-limit="claude/plan/10080"]')
    expect(head.get_by_text("60% left", exact=False).first).to_be_visible()
    expect(head.get_by_text(re.compile(r"Resets .*Read", re.DOTALL))).to_be_visible()
    expect(head.locator("moxi-ui-meter")).to_be_visible()
    expect(head.locator("moxi-ui-meter[tick]")).to_have_count(0)
    expect(head.locator("[data-part=say]")).to_have_count(0)
    expect(panel.get_by_text("Claude reports no such window for this account now")).to_be_visible()
    if pytestconfig.getoption("--ui-shots"):
        ui_render(page, module="usage", route=route, fixed_text=True)
        return
    read = read_clipped(page)
    assert len(read) == 16
    assert cut_text(read) == []


@pytest.mark.timeout(600, method="thread")
@pytest.mark.parametrize("route", ["", "windows"])
def test_overview_and_windows_tables_cut_off_no_text_at_any_width(shell, ui_contexts, route):
    """Overview and the Windows tab with every chart shown as its table, in the kit's table
    look: the clipped-text check at each width with the band of pages shown and hidden finds
    nothing cut but what lies past the shown edge of a box that scrolls by design."""
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]
    panel = open_tab(page, route)
    view = view_of(panel)
    expect(view).to_have_attribute("data-tab", route or "overview")
    expect(view.locator("svg.cal").first).to_be_visible()
    toggles = view.locator("[data-part=table-toggle]", has_text="Table")
    expect(toggles.first).to_be_visible()
    while toggles.count() > 0:
        press(toggles.first)
    calendar = view.locator("button", has_text="Table")
    while calendar.count() > 0:
        press(calendar.first)
    expect(view.locator("table.moxi-table").first).to_be_visible()
    assert view.locator("table.moxi-table").count() >= 2
    read = read_clipped(page)
    assert len(read) == 16
    cut = [f"at {one['width']} px, {one['band']}: {found}" for one in read for found in one["found"]
           if not any(box in found for box in SCROLL_BOXES)]
    assert cut == []
