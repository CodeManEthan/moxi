"""The frame of usage's page in a browser, through a real shell that starts usage's real
page server: the tab strip and its five fixed tabs, the meter at its right end on every tab
but Overview, in no warning tone while its window fills before it resets, the band's fill line and its `See the pace`, the status line, the failure notice a
failed read leaves and the dim line of an unknown address, `Reading…` before the first answers, and the
leading window: the harness read most recently leads, Codex or Claude alike, and the meter
shows the window Overview's head shows.

The transcripts and the readings are written, and the index built with `python -m moxi
usage index`, in the shell's own environment, so they sit under the shell's home where
its page servers read them. The page's states (no index, an empty one, one that failed, a
pass running) are in `test_browser_states.py`, which starts shells of its own.
"""

from __future__ import annotations

import re
import sys

import pytest
from playwright.sync_api import expect

from tab_shells import READINGS as FILLS_EARLY
from tab_shells import build_index, seed_plain, seed_readings

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

FIRST = "0190b000-0000-7000-8000-0000000000f1"
SECOND = "0190b000-0000-7000-8000-0000000000f2"
LATER = "0190b000-0000-7000-8000-0000000000f3"
#: Two sessions of three requests each, in two projects, both inside the last seven days.
SESSIONS = [
    {"session": FIRST, "project": "proj-a", "hours_ago": 30},
    {"session": SECOND, "project": "proj-b", "hours_ago": 54},
]

#: Stores plan readings where the environment it runs in keeps them. Codex's 5-hour
#: window resets in two hours and its three readings rise a percent a minute to 79%, so
#: it fills before it resets; Codex's weekly window, 41% used, and Claude's 5-hour window
#: have one reading each, Codex's the newest of all, so Codex's week leads; Claude's
#: weekly reading is of a period that ended an hour ago.
READINGS = """
import time
from moxi_usage import readings
from moxi_usage.readings import Reading
now = time.time()
found = [
    Reading("codex", "codex", 300, "primary", used, now + 7200, now - ago, "rollout", "thread-1")
    for used, ago in ((60.0, 1200), (70.0, 600), (79.0, 60))
] + [
    Reading("codex", "codex", 10080, "secondary", 41.0, now + 3 * 86400, now - 60, "rollout", "thread-1"),
    Reading("claude", "plan", 300, "five_hour", 48.6, now + 3 * 3600, now - 240, "session-usage", "s1"),
    Reading("claude", "plan", 10080, "seven_day", 60.0, now - 3600, now - 2 * 86400, "session-usage", "s1"),
]
conn = readings.open_store()
try:
    readings.store(conn, found, now=now, days=7)
finally:
    conn.close()
"""

#: The same windows read the other way round: Claude's week, 62% used, and its 5-hour
#: window read half a minute ago, Codex's week an hour ago, so Claude's week leads.
CLAUDE_FIRST = """
import time
from moxi_usage import readings
from moxi_usage.readings import Reading
now = time.time()
found = [
    Reading("claude", "plan", 10080, "seven_day", 62.0, now + 2 * 86400, now - 30, "session-usage", "s1"),
    Reading("claude", "plan", 300, "five_hour", 20.0, now + 3 * 3600, now - 30, "session-usage", "s1"),
    Reading("codex", "codex", 10080, "secondary", 41.0, now + 3 * 86400, now - 3600, "rollout", "thread-1"),
]
conn = readings.open_store()
try:
    readings.store(conn, found, now=now, days=7)
finally:
    conn.close()
"""

#: Holds the index's lock, as a pass in another process would, until stdin closes.
HOLD = """
import sys
import moxi.files
from moxi_usage import store
with moxi.files.lock(store.lock_path()):
    print("held", flush=True)
    sys.stdin.readline()
"""

TIME = r"\d{1,2}:\d\d(?: [AP]M)?"
#: The day word before a time the page names against the page server's date: none on that
#: date, else `yesterday` or `tomorrow`, since every such time here is within hours of now
#: and so may fall on either side of midnight.
DAY = r"(?:(?:yesterday|tomorrow) )?"
WHEN = rf"{DAY}{TIME}"
WHAT_USAGE_DOES = ("Usage adds up what your sessions cost from the transcripts on this "
                   "machine, and shows your plan limits once a session has reported them.")


@pytest.fixture(scope="module")
def seeded(ui_shells, ui_shell_options):
    """A shell of the module's own: two sessions indexed, and the plan readings stored."""
    shell = ui_shells(**ui_shell_options)
    seed_plain(shell, *SESSIONS)
    build_index(shell)
    seed_readings(shell, READINGS)
    return shell


@pytest.fixture
def seeded_page(seeded, ui_contexts):
    return ui_contexts(seeded).pages[0]


@pytest.fixture(scope="module")
def times_seeded(ui_shells, ui_shell_options):
    """`seeded` again, for the tests run in ui's time arrangements (`ui_times`), which set
    its zone and clock."""
    shell = ui_shells(**ui_shell_options)
    seed_plain(shell, *SESSIONS)
    build_index(shell)
    seed_readings(shell, READINGS)
    return shell


@pytest.fixture
def times_page(times_seeded, ui_contexts, ui_times):
    return ui_times.context(times_seeded).pages[0]


@pytest.fixture
def own_shell(ui_shells, ui_shell_options, ui_contexts):
    """A shell of the test's own, with no index yet, and a signed-in page on it."""
    shell = ui_shells(**ui_shell_options)
    return shell, ui_contexts(shell).pages[0]


def open_page(page, route: str = ""):
    page.goto(f"/m/usage/{route}")
    return page.locator("#moxi-panel > moxi-usage-page")


def limit(panel, key: str):
    return panel.locator(f'[data-group=limits] [data-limit="{key}"]')


def status_of(panel):
    return panel.locator("[data-part=status]")


def tab(panel, name: str):
    return panel.get_by_role("tab", name=name)


def meter_of(panel):
    return panel.locator("[data-part=strip] [data-part=meter]")


def band_of(panel):
    return panel.locator("[data-part=band]")


def lines_of(panel):
    return panel.locator("[data-part=lines] p")


FIXED = ["Overview", "Windows", "Sessions", "Projects", "Prices"]
#: Each fixed tab but Overview and its address.
OTHER_TABS = {"Windows": "windows", "Sessions": "sessions", "Projects": "projects", "Prices": "prices"}


@pytest.fixture(scope="module")
def fills_early(ui_shells, ui_shell_options):
    """A shell of the module's own over the same sessions, with `tab_shells`' readings:
    Claude's week leads and fills before it resets."""
    shell = ui_shells(**ui_shell_options)
    seed_plain(shell, *SESSIONS)
    build_index(shell)
    seed_readings(shell, FILLS_EARLY)
    return shell


@pytest.fixture(scope="module")
def claude_first(ui_shells, ui_shell_options):
    """A shell of the module's own over the same sessions, Claude's readings the newest."""
    shell = ui_shells(**ui_shell_options)
    seed_plain(shell, *SESSIONS)
    build_index(shell)
    seed_readings(shell, CLAUDE_FIRST)
    return shell


# --- the contract --------------------------------------------------------------------------

def test_the_page_keeps_the_contract_in_text_tokens(seeded, seeded_page, ui_component_check):
    # The page reads launcher's running launches, with launcher installed.
    # The leading window's readings are asked for only once the limits answer is in, and the
    # unpriced models once the status answer is; either can come after the check has
    # settled, so the test waits for those two requests itself.
    with (seeded_page.expect_request(re.compile(r".*/m/usage/api/readings\?")) as readings,
          seeded_page.expect_request(re.compile(r".*/m/usage/api/models\?")) as models):
        check = ui_component_check(seeded_page, "usage", "page", {"route": ""},
                                   tokens=("text", "text-dim"), keep=True, allow=("launcher",))
    assert check.element == "moxi-usage-page"
    requests = [*check.requests, readings.value.url, models.value.url]
    for read in ("limits", "status", "daily?", "readings?", "models?"):
        assert any(f"/m/usage/api/{read}" in url for url in requests), (read, requests)
    expect(check.locator.locator("[data-part=head]")).to_be_visible()


# --- the strip -----------------------------------------------------------------------------

def test_the_strip_holds_the_five_tabs_and_open_with_overview_shown(seeded, seeded_page):
    panel = open_page(seeded_page)
    expect(panel.get_by_role("tablist", name="Usage views")).to_be_visible()
    tabs = panel.get_by_role("tab")
    expect(tabs).to_have_count(len(FIXED))
    for i, name in enumerate(FIXED):
        expect(tabs.nth(i)).to_have_accessible_name(name)
    expect(tab(panel, "Overview")).to_have_attribute("aria-selected", "true")
    expect(panel.get_by_role("button", name="+ Open…")).to_be_visible()
    expect(panel.locator("[data-part=view]")).to_have_attribute("data-tab", "overview")
    # Overview's head says the leading window, so the strip has no meter there.
    expect(panel.locator("[data-part=head]")).to_be_visible()
    expect(meter_of(panel)).to_have_count(0)


@pytest.mark.parametrize("name", list(OTHER_TABS))
def test_each_other_tab_shows_the_leading_windows_meter(times_page, name, ui_times):
    seeded_page = times_page
    panel = open_page(seeded_page)
    tab(panel, name).click()
    expect(seeded_page).to_have_url(re.compile(rf"/m/usage/{OTHER_TABS[name]}$"))
    expect(tab(panel, name)).to_have_attribute("aria-selected", "true")
    expect(panel.locator("[data-part=view]")).to_have_attribute("data-tab", OTHER_TABS[name])
    meter = meter_of(panel)
    expect(meter).to_have_text(re.compile(rf"^\s*Codex 59% left\s+resets \w+ {TIME}\s*$"))
    expect(meter.locator("moxi-ui-meter")).to_have_attribute(
        "label", re.compile(r"^Codex 59% left of the week, \d+% of the window gone$"))
    expect(meter.locator("moxi-ui-meter")).to_have_attribute("value", "41")
    expect(meter).to_have_attribute("title", re.compile(r"^\d+ d \d+ h to the reset$"))
    ui_times.check(seeded_page.locator("#moxi-panel"))


@pytest.mark.parametrize("width", [1280, 390])
def test_the_meter_takes_no_tone_while_its_window_fills_before_it_resets(fills_early, ui_contexts, width):
    """While the leading window fills before it resets, the meter, beside the strip or on
    its line under it, leaves the reset off and takes no tone, on every tab it is on."""
    page = ui_contexts(fills_early, viewport={"width": width, "height": 900}).pages[0]
    for route in OTHER_TABS.values():
        panel = open_page(page, route)
        expect(panel.locator("[data-part=view]")).to_have_attribute("data-tab", route)
        meter = panel.locator("[data-part=meter]")
        expect(meter).to_have_text(re.compile(r"^\s*Claude \d+% left\s*$"))
        expect(meter.locator("moxi-ui-meter")).to_have_count(1)
        assert not meter.locator("moxi-ui-meter").evaluate("(node) => node.hasAttribute('tone')"), route
        expect(panel.locator("moxi-ui-meter[tone=warn]")).to_have_count(0)


#: How long a test waits for a route it holds to reach its handler.
HELD_MS = 10_000


def until_held(page, held: list, what: str) -> None:
    """Wait, inside Playwright calls so its route handlers run, until `held` holds a route;
    fail naming `what` after `HELD_MS`."""
    for _ in range(HELD_MS // 50):
        if held:
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"{what} was not held")


@pytest.mark.parametrize("up", ["where it went down", "dragged off"])
def test_a_press_on_a_tab_that_straddles_the_limits_answer(seeded, seeded_page, up):
    """The limits answer draws the band above the strip, so the strip moves down under a
    press that went down on `Windows` before it landed. Coming up where it went down
    selects `Windows` once; dragged off the tab's old box first, nothing."""
    held: list = []
    limits = re.compile(r".*/m/usage/api/limits$")
    seeded_page.route(limits, lambda route: held.append(route))
    panel = open_page(seeded_page)
    windows = tab(panel, "Windows")
    expect(windows).to_be_visible()
    until_held(seeded_page, held, "the limits read")
    expect(band_of(panel)).to_have_count(0)
    panel.locator("[data-part=strip]").evaluate(
        "strip => { window.__usageSelected = 0; strip.addEventListener('moxi-tab-select', "
        "() => { window.__usageSelected += 1; }); }")
    box = windows.bounding_box()
    assert box is not None
    seeded_page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    seeded_page.mouse.down()

    for route in held:
        route.continue_()
    seeded_page.unroute(limits)
    expect(band_of(panel)).to_be_visible()
    moved = windows.bounding_box()
    assert moved is not None and moved["y"] >= box["y"] + box["height"], (box, moved)

    if up == "dragged off":
        seeded_page.mouse.move(box["x"] + box["width"] / 2, box["y"] - box["height"])
        seeded_page.mouse.up()
        assert seeded_page.evaluate("window.__usageSelected") == 0
        expect(tab(panel, "Overview")).to_have_attribute("aria-selected", "true")
        expect(seeded_page).to_have_url(re.compile(r"/m/usage/$"))
        return
    seeded_page.mouse.up()
    expect(seeded_page).to_have_url(re.compile(r"/m/usage/windows$"))
    expect(windows).to_have_attribute("aria-selected", "true")
    assert seeded_page.evaluate("window.__usageSelected") == 1


# --- the leading window --------------------------------------------------------------------

def test_codex_leads_when_its_reading_is_the_newest(seeded, seeded_page):
    panel = open_page(seeded_page)
    head = panel.locator("[data-part=head]")
    expect(head).to_have_attribute("data-limit", "codex/codex/10080")
    expect(head.locator("[data-part=left]")).to_have_text("59% left")
    expect(head).to_contain_text("of Codex's week")
    # Codex's 5-hour window and Claude's are lines under the head; Claude's ended week is not.
    others = head.locator("[data-part=others]")
    expect(others).to_contain_text("Codex")
    expect(others).to_contain_text("Claude")
    tab(panel, "Prices").click()
    expect(meter_of(panel)).to_have_text(re.compile(r"^\s*Codex 59% left"))


def test_claude_leads_when_its_reading_is_the_newest(claude_first, ui_contexts, ui_times):
    panel = open_page(ui_times.context(claude_first).pages[0])
    head = panel.locator("[data-part=head]")
    expect(head).to_have_attribute("data-limit", "claude/plan/10080")
    expect(head.locator("[data-part=left]")).to_have_text("38% left")
    expect(head).to_contain_text("of Claude's week")
    expect(head.locator("[data-part=others]")).to_contain_text("Codex")
    tab(panel, "Windows").click()
    expect(meter_of(panel)).to_have_text(re.compile(rf"^\s*Claude 38% left\s+resets \w+ {TIME}\s*$"))
    # Nothing fills early here, so there is no band.
    expect(band_of(panel)).to_have_count(0)
    ui_times.check(panel)


# --- the band ------------------------------------------------------------------------------

def test_the_band_names_the_window_that_fills_before_it_resets(times_page, ui_times):
    seeded_page = times_page
    panel = open_page(seeded_page)
    band = band_of(panel)
    expect(band).to_have_attribute("data-kind", "fill")
    expect(band).to_have_attribute("role", "status")
    expect(band.locator("b")).to_have_text(re.compile(rf"^Codex's 5-hour fills {DAY}at {TIME}$"))
    expect(band).to_contain_text(re.compile(
        rf"at the last hour's pace, 1 h \d\d? m before the {DAY}{TIME} reset"))
    # On Overview the band has no act: the pace is there already.
    expect(band.get_by_role("button")).to_have_count(0)
    ui_times.check(seeded_page.locator("#moxi-panel"))


def test_see_the_pace_opens_overview_from_another_tab(seeded, seeded_page):
    panel = open_page(seeded_page, "windows")
    band = band_of(panel)
    band.get_by_role("button", name="See the pace").click()
    expect(seeded_page).to_have_url(re.compile(r"/m/usage/$"))
    expect(tab(panel, "Overview")).to_have_attribute("aria-selected", "true")
    expect(panel.locator("[data-part=head] [data-part=pace]")).to_be_visible()
    expect(band.get_by_role("button")).to_have_count(0)
    # The fill line is said once, in the band: Overview draws no second one.
    expect(panel.locator("[data-part=view] [data-part=fill]")).to_have_count(0)


# --- the status line -----------------------------------------------------------------------

def test_the_status_line_says_when_the_sessions_were_read_and_offers_a_pass(times_page,
                                                                           ui_times):
    seeded_page = times_page
    panel = open_page(seeded_page, "sessions")
    status = status_of(panel)
    expect(status).to_have_attribute("data-state", "up")
    expect(status.locator(".last")).to_have_text(
        re.compile(rf"^Sessions read (?:today|yesterday) {TIME}, 2 files$"))
    expect(status.locator(".last")).to_have_attribute("title", "2 files: Claude 2")
    expect(status.get_by_role("button", name="Read new sessions")).to_be_visible()
    expect(status.locator("[data-part=prices]")).to_have_text("Costs are API list prices, not a bill")
    expect(status.locator("[data-part=keys]")).to_have_text("1–5 views, / open a session, w close tab")
    expect(lines_of(panel)).to_have_count(0)
    ui_times.check(seeded_page.locator("#moxi-panel"))


# --- dim lines and Reading… ----------------------------------------------------------------

def test_a_read_that_fails_leaves_a_notice_and_an_unknown_address_a_dim_line(seeded, seeded_page):
    seeded_page.route("**/m/usage/api/limits", lambda route: route.fulfill(
        status=500, content_type="application/json", body="{}"))
    panel = open_page(seeded_page, "nowhere")
    notice = panel.locator("[data-part=lines] moxi-ui-notice")
    expect(notice).to_have_count(1)
    expect(notice).to_have_attribute("kind", "failure")
    expect(notice).to_have_attribute("summary", "The limits can't be read")
    expect(notice).to_have_attribute("cause", "usage's page server answered 500.")
    expect(lines_of(panel)).to_have_text(["There is no such view here."])
    # The page shows Overview; with no limits there is no head, no band and no meter, and
    # cost leads.
    expect(tab(panel, "Overview")).to_have_attribute("aria-selected", "true")
    expect(panel.locator("[data-part=head]")).to_have_count(0)
    expect(band_of(panel)).to_have_count(0)
    expect(panel.locator("[data-group=cost]")).to_be_visible()
    tab(panel, "Sessions").click()
    expect(meter_of(panel)).to_have_count(0)


def test_reading_shows_until_the_first_read_answers_then_goes(seeded, seeded_page):
    held = []
    seeded_page.route(re.compile(r"/m/usage/api/(limits|status|daily)"),
                      lambda route: held.append(route))
    panel = open_page(seeded_page)
    reading = panel.locator("p[data-part=reading]")
    expect(reading).to_have_text("Reading…")
    expect(status_of(panel)).to_have_count(0)
    for route in list(held):
        route.continue_()
    seeded_page.unroute_all(behavior="wait")
    expect(reading).to_have_count(0)
    expect(panel.locator("[data-part=head]")).to_be_visible()
    expect(status_of(panel)).to_be_visible()
