"""The Windows tab of usage's page in a browser, through a real shell that starts usage's
real page server: the heading that names the leading window's periods; a bar a period with
the open one picked and its percent over it, the measure switch and the bars' table; the
calendar of the last windows, a cell picking its window; the inspector on the period
picked, its figures, models and dearest sessions, each opening its own tab; and the
53-week map under them, a day opening Sessions over that day. One test reads Overview's
head and lines: a window that reset ahead of schedule says so.

The shell is `tab_shells`' (see there for what it holds), but that last test's, which
holds `EARLY_RESET`'s readings instead. No test changes what a shell holds, so the tests
hold under pytest-xdist in any order.
"""

from __future__ import annotations

import re
import sys
from datetime import datetime, timezone

import pytest
from playwright.sync_api import Route, expect

from tab_shells import DEAREST, SESSIONS, open_tab, seed_readings, seed_shell, view_of

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

_browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
fetch_read = _browser.fetch_read

TIME = r"\d{1,2}:\d\d(?: [AP]M)?"
MONEY = r"(?:at least )?\$\d[\d,]*\.\d\d"
DAY = r"(?:[A-Z][a-z]{2} \d{1,2}|\d{4}-\d{2}-\d{2})"
OPEN_COST_LABEL = re.compile(rf"^{DAY} to {DAY}: {MONEY}, 60% so far$")
#: How many hours ago the session of the window before this one started.
LAST_WEEKS = 24 * 9

#: Stores Codex readings filed under its account: a week at 88% that reset two days ago,
#: ahead of its schedule, its new reset time moving 2 h 01 m later since, and a 5-hour
#: window that had no such reset.
EARLY_RESET = """
import time
from moxi_usage import accounts, readings
from moxi_usage.readings import Reading
now = time.time()
account = accounts.compatibility("codex").id
seen = now - 2 * 86400
def reading(minutes, slot, used, reset, at):
    return Reading("codex", "codex", minutes, slot, used, reset, at, "rollout", "thread-1",
                   usage_account_id=account)
found = [reading(10080, "secondary", 88.0, seen + 3 * 86400, seen - 600)] + [
    reading(10080, "secondary", float(n), seen + 7 * 86400 + n * 7260 / 4,
            seen + n * (2 * 86400 - 60) / 4) for n in range(5)
] + [reading(300, "primary", 12.0, now + 4 * 3600, now - 60)]
conn = readings.open_store()
try:
    readings.store(conn, found, now=now, days=8)
finally:
    conn.close()
"""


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


def windows(page):
    panel = open_tab(page, "windows")
    view = view_of(panel)
    expect(view).to_have_attribute("data-tab", "windows")
    expect(view.locator("[data-part=inspector] [data-part=sessions]")).to_be_visible()
    return panel, view


def bars_of(view):
    return view.locator("svg[data-part=bars]").get_by_role("button")


def local_day(page, hours_ago: float) -> str:
    """The browser's local date `hours_ago` hours before now, as the page keys a day."""
    return page.evaluate("""(hours) => { const d = new Date(Date.now() - hours * 3600e3);
      return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }""",
                         hours_ago)


def test_the_heading_names_the_leading_windows_periods_and_a_bar_each(times_page, ui_times):
    page = times_page
    _panel, view = windows(page)
    expect(view.locator("[data-part=heading]")).to_have_text(
        re.compile(rf"^Weekly windows, [A-Z][a-z]{{2}} to [A-Z][a-z]{{2}}, cut at the {TIME} reset$"))
    bars = bars_of(view)
    expect(bars).to_have_count(13)
    # The open period is picked and carries its plan percent; the others are not.
    last = bars.nth(12)
    expect(last).to_have_attribute("aria-pressed", "true")
    expect(last).to_have_attribute("aria-label", OPEN_COST_LABEL)
    expect(last.locator("text.pc")).to_have_text("60% so far")
    expect(bars.nth(0)).to_have_attribute("aria-pressed", "false")
    expect(view.locator("[data-part=percent-note]")).to_have_text(
        "Plan percent only for this window: readings are kept 8 days.")
    expect(view.locator(".wmain [data-part=legend] li")).to_have_text(["Claude"])
    ui_times.check(page.locator("#moxi-panel"))


def test_the_open_window_names_its_january_day_with_the_year(shell, ui_contexts):
    page = ui_contexts(shell, timezone_id="UTC").pages[0]
    page.clock.set_fixed_time(datetime(2026, 12, 29, 12, tzinfo=timezone.utc))

    def periods(route: Route) -> None:
        answer = fetch_read(route)
        body = answer.json()
        opened = next(period for period in body["periods"] if period["open"])
        body["periods"] = [{**opened, "opened": "2026-12-26T00:00:00Z",
                            "resets_at": "2027-01-02T00:00:00Z"}]
        route.fulfill(response=answer, json=body)

    page.route("**/m/usage/api/periods?*", periods)
    _panel, view = windows(page)
    expect(view.locator("[data-part=inspector]").get_by_role("heading", level=3)).to_have_text(
        "Dec 26 to 2027-01-01", timeout=5_000)
    expect(bars_of(view)).to_have_attribute("aria-label", OPEN_COST_LABEL, timeout=5_000)


def test_each_windows_column_uses_the_palettes_full_series_colours_and_the_picked_one_is_outlined_clear_of_its_words(page):
    """In each palette every segment is its series colour at full strength, and the picked
    column alone carries an outline in the accent, drawn around its bar below its figure
    and its percent and above the words under it, so the outline crosses none of them."""
    _panel, view = windows(page)
    bars = view.locator("svg[data-part=bars]")
    for palette, mode in (("plain", "light"), ("midnight-neon", "dark")):
        page.evaluate("([name, theme]) => { document.documentElement.dataset.themeName = name;"
                      " document.documentElement.dataset.theme = theme; }", [palette, mode])
        seen = bars.locator(".wb").evaluate_all("""(columns) => {
          const resolve = (node, property, token) => {
            const probe = document.createElementNS("http://www.w3.org/2000/svg", "rect");
            probe.style.setProperty(property, `var(${token})`);
            node.ownerSVGElement.append(probe);
            const value = getComputedStyle(probe).getPropertyValue(property);
            probe.remove();
            return value;
          };
          const box = (node, grow = 0) => {
            const rect = node.getBoundingClientRect();
            return {left: rect.left - grow, right: rect.right + grow, top: rect.top - grow, bottom: rect.bottom + grow};
          };
          return columns.map((column) => ({
            picked: column.classList.contains("picked"),
            outlines: [...column.querySelectorAll("rect")].filter((rect) => getComputedStyle(rect).stroke !== "none")
              .map((rect) => ({stroke: getComputedStyle(rect).stroke, accent: resolve(rect, "stroke", "--moxi-accent"),
                               box: box(rect, parseFloat(getComputedStyle(rect).strokeWidth) / 2)})),
            words: [...column.querySelectorAll("text")].filter((text) => text.textContent.trim())
              .map((text) => ({text: text.textContent, box: box(text)})),
            segments: [...column.querySelectorAll(".seg")].map((segment) => {
              const shade = [...segment.classList].find((name) => /^s[1-4]$/.test(name));
              return {fill: getComputedStyle(segment).fill,
                      token: resolve(segment, "fill", `--moxi-series-${shade.slice(1)}`),
                      opacity: getComputedStyle(segment).fillOpacity};
            }),
          }));
        }""")
        assert seen and any(column["segments"] for column in seen), (palette, seen)
        for column in seen:
            assert all(segment["fill"] == segment["token"] and segment["opacity"] == "1"
                       for segment in column["segments"]), (palette, column)
        assert all(not column["outlines"] for column in seen if not column["picked"]), (palette, seen)
        picked = next(column for column in seen if column["picked"])
        assert any(word["text"] == "60% so far" for word in picked["words"]), picked
        assert len(picked["outlines"]) == 1, (palette, picked)
        outline = picked["outlines"][0]
        assert outline["stroke"] == outline["accent"], (palette, outline)
        for word in picked["words"]:
            one, other = outline["box"], word["box"]
            apart = (one["right"] <= other["left"] or other["right"] <= one["left"]
                     or one["bottom"] <= other["top"] or other["bottom"] <= one["top"])
            assert apart, (palette, outline, word)


def test_the_bars_show_output_tokens_on_the_switch_and_their_table_on_table(page):
    _panel, view = windows(page)
    switch = view.get_by_role("radiogroup", name="Bars show")
    switch.get_by_role("radio", name="Output tokens").click()
    expect(view.locator("svg[data-part=bars]")).to_have_attribute("aria-label", "Each window's output tokens, oldest first")
    expect(bars_of(view).nth(12)).to_have_attribute("aria-label", re.compile(rf"^{DAY} to {DAY}: [\d.]+k, 60% so far$"))
    switch.get_by_role("radio", name="Cost").click()
    expect(view.locator("svg[data-part=bars]")).to_have_attribute("aria-label", "Each window's cost, oldest first")
    main = view.locator(".wmain")
    main.get_by_role("button", name="Table").first.click()
    expect(main.locator("table[data-part=table]").first.locator("tbody tr")).to_have_count(13)
    main.get_by_role("button", name="Chart").first.click()
    expect(bars_of(view)).to_have_count(13)


def test_the_inspector_gives_the_open_periods_figures_models_and_dearest_sessions(
        times_page, ui_times):
    page = times_page
    _panel, view = windows(page)
    inspector = view.locator("[data-part=inspector]")
    panel_style = inspector.evaluate("""(node) => {
      const probe = document.createElement("span");
      node.parentElement.append(probe);
      probe.style.color = "var(--moxi-border-strong)";
      const border = getComputedStyle(probe).color;
      probe.style.color = "var(--moxi-bg-raised)";
      const background = getComputedStyle(probe).color;
      probe.remove();
      const style = getComputedStyle(node);
      return {border, background, actualBorder: style.borderTopColor,
              actualBackground: style.backgroundColor};
    }""")
    assert panel_style["actualBorder"] == panel_style["border"], panel_style
    assert panel_style["actualBackground"] == panel_style["background"], panel_style
    expect(inspector.locator("h3")).to_have_text(re.compile(rf"^{DAY} to {DAY}$"))
    expect(inspector.locator("[data-part=period-status]")).to_have_text(
        re.compile(rf"^Open now\. Claude at 60%, resets [A-Z][a-z]{{2}} {TIME}\.$"))
    for line in ("Output", "Requests"):
        expect(inspector.locator("dt", has_text=line)).to_be_visible()
    models = inspector.locator("[data-part=models] dt")
    expect(models).to_have_text(["claude-sonnet-4-5", "claude-haiku-4-5", "acme-large-1"])
    expect(inspector.locator("[data-part=models] dd").nth(2)).to_contain_text("unpriced")
    sessions = inspector.locator("[data-part=sessions] li")
    expect(sessions).to_have_count(4)
    expect(sessions.first.get_by_role("link")).to_have_text("fix the tests")
    expect(inspector.locator("[data-part=sessions-all]")).to_have_text(
        re.compile(rf"^4 Claude sessions, {MONEY} in all\.$"))
    sessions.first.get_by_role("link").click()
    expect(page).to_have_url(re.compile(rf"/m/usage/sessions/claude/{DEAREST}$"))
    expect(view.locator("[data-part=session-name]")).to_have_text("fix the tests")
    ui_times.check(page.locator("#moxi-panel"))


def test_a_bar_picks_its_period_for_the_inspector(page):
    _panel, view = windows(page)
    inspector = view.locator("[data-part=inspector]")
    open_title = inspector.locator("h3").inner_text()
    before = bars_of(view).nth(11)
    before.click()
    expect(before).to_have_attribute("aria-pressed", "true")
    expect(bars_of(view).nth(12)).to_have_attribute("aria-pressed", "false")
    expect(inspector.locator("h3")).not_to_have_text(open_title)
    expect(inspector.locator("[data-part=period-status]")).to_have_text(re.compile(r"^Closed "))
    # The window before holds the one session of nine days ago.
    expect(inspector.locator("[data-part=sessions] li")).to_have_count(1)
    expect(inspector.locator("[data-part=sessions] li")).to_contain_text("proj-b")
    # The pick is held for the document's life: the tab opens again on it.
    _panel.get_by_role("tab", name="Sessions").click()
    expect(view).to_have_attribute("data-tab", "sessions")
    _panel.get_by_role("tab", name="Windows").click()
    expect(bars_of(view).nth(11)).to_have_attribute("aria-pressed", "true")
    bars_of(view).nth(12).press("Enter")
    expect(bars_of(view).nth(12)).to_have_attribute("aria-pressed", "true")


def test_a_calendar_day_picks_its_window(page):
    _panel, view = windows(page)
    group = view.locator("[data-part=calendar-group]")
    expect(group.locator(".chartn")).to_have_text(re.compile(r"^13 windows"))
    day = local_day(page, LAST_WEEKS)
    cell = group.locator(f'rect[data-day="{day}"]')
    expect(cell).to_have_attribute("role", "button")
    cell.click()
    expect(bars_of(view).nth(11)).to_have_attribute("aria-pressed", "true")
    expect(view.locator("[data-part=inspector] [data-part=sessions] li")).to_have_count(1)
    group.get_by_role("button", name="Table").click()
    table = group.locator("table[data-part=calendar-table]")
    expect(table.locator("thead th")).to_have_text(["Day", "Window", "Est. cost"])
    expect(table.locator(f'tbody tr[data-row="{day}"]')).to_have_count(1)


def test_the_53_week_map_opens_sessions_over_the_day_picked(page):
    panel, view = windows(page)
    heat = view.locator("[data-group=heat]")
    expect(heat.locator("[data-part=chart-name]")).to_have_text("Daily estimated cost — trailing 53 weeks")
    expect(heat.locator("[data-part=sentence]")).to_contain_text("Click a day to open its sessions.")
    day = local_day(page, LAST_WEEKS)
    heat.get_by_role("button", name=re.compile(rf"^{day}: [\d.]+ USD$")).click()
    expect(page).to_have_url(re.compile(r"/m/usage/sessions$"))
    tab = view_of(panel)
    expect(tab).to_have_attribute("data-tab", "sessions")
    expect(tab.locator("[data-part=sentence]")).to_have_text(re.compile(r"^1 session "))
    expect(tab.locator("table[data-table=sessions-tab] tbody tr")).to_have_count(1)


def test_a_window_that_reset_ahead_of_schedule_says_so_on_overview(
        ui_shells, ui_shell_options, ui_contexts):
    shell = seed_shell(ui_shells, SESSIONS[:1], readings=False, **ui_shell_options)
    seed_readings(shell, EARLY_RESET)
    view = view_of(open_tab(ui_contexts(shell).pages[0]))
    when = rf"(?:\w+ )*{TIME}"
    head = view.locator('[data-part=head][data-limit="codex/codex/10080"]')
    expect(head.locator("[data-part=sub]")).to_contain_text(
        re.compile(rf"Reset early {when} from 88% used, ahead of {when}\. Read "))
    five_hour = view.locator('[data-part=others] [data-limit="codex/codex/300"]')
    expect(five_hour).to_contain_text("88% left of the 5-hour")
    expect(five_hour).not_to_contain_text("reset early")
