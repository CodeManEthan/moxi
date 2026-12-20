"""The Projects page's list in a browser, on the two installs of projects_page_kit.py: which
projects there are and where each is (each a row with its key and its folder in `~`
form), which was last worked in (by the fixture's times, bad news first, and by key
without them), and the folder that doesn't exist, with `Change folder`. The page places
the fixture's `project-facts` in a hidden host with every project and the opened one's
key, and draws its report; a failed read draws the list without the fixture's parts.
"""

from __future__ import annotations

import json
import re
import sys
import time

import pytest
from playwright.sync_api import expect

import projects_page_kit as kit

#: Each test's own time, past which it fails however far it got.
TEST_S = 120
#: How long a test whose order waits on the fixture's report waits for it: all but the
#: last seconds of its own time, so a slow machine is only ever slow, never a failure.
REPORT_S = TEST_S - 10

pytestmark = [pytest.mark.browser, pytest.mark.timeout(TEST_S, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

#: The seven by key, as the list stands with no activity source.
BY_KEY = [row.key for row in kit.SEVEN]
#: The seven as the fixture's full report orders them: the rows with bad news first, then
#: the latest activity, newest first.
BY_ACTIVITY = ["atlas-api", "lumen-docs", "quill-mobile", "kestrel-web", "orbit-cli",
               "harbor-infra", "reviewer-home"]
#: Each project's folder as line one shows it.
WHERE = {row.key: f"~/{row.root}" for row in kit.SEVEN} | {
    "reviewer-home": "~/agents/reviewer · agent's home"}
#: Line two's words for the folder that doesn't exist.
MISSING = "Its folder doesn't exist"
MISSING_FIX = "point it at where the folder went, or remove it"


def open_list(page):
    page.goto("/m/projects/")
    panel = page.locator("#moxi-panel > moxi-projects-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    return panel


def rows(panel):
    return panel.locator('section[data-part="projects"] moxi-ui-row')


def row(panel, key: str):
    return panel.locator(f'moxi-ui-row[data-key="{key}"]')


def keys_in_order(panel) -> list[str]:
    return rows(panel).evaluate_all("rows => rows.map(row => row.dataset.key)")


def expect_order(panel, keys: list[str], within: float = 10) -> None:
    """Wait until the list's rows are `keys`, in that order, for up to `within` seconds."""
    deadline = time.monotonic() + within
    while True:
        seen = keys_in_order(panel)
        if seen == keys or time.monotonic() > deadline:
            break
        panel.page.wait_for_timeout(50)
    assert seen == keys


def line_two(item):
    return item.locator(".l2")


@pytest.fixture
def fixture_page(fixture_shell, ui_contexts):
    kit.reset(fixture_shell)
    yield ui_contexts(fixture_shell).pages[0]
    kit.reset(fixture_shell)


@pytest.fixture
def timed_page(fixture_shell, ui_contexts, ui_times):
    """`fixture_page` in one of the two time arrangements, for a test whose list draws the
    fixture's times."""
    kit.reset(fixture_shell)
    yield ui_times.context(fixture_shell).pages[0]
    kit.reset(fixture_shell)


# --- the small install -------------------------------------------------------------------

def test_the_small_install_lists_each_project_where_it_is_by_key(small_shell, ui_contexts):
    panel = open_list(ui_contexts(small_shell).pages[0])
    expect(rows(panel)).to_have_count(7)
    expect_order(panel, BY_KEY)
    expect(panel.locator('[data-line="count"]')).to_have_text("7 projects")
    expect(panel.get_by_role("button", name="Add a project")).to_be_visible()
    # Seven projects: no find field, no filter, no fold.
    expect(panel.locator('[data-part="find"]')).to_have_count(0)
    expect(panel.locator('[data-part="earlier"]')).to_have_count(0)
    # Nothing places facts: no module of this install declares them.
    expect(panel.locator('[data-part="facts"] > *')).to_have_count(0)
    for key in BY_KEY:
        item = row(panel, key)
        expect(item).to_have_attribute("name", key)
        expect(item).to_have_attribute("where", WHERE[key])
        # No activity source: no time at the right, and no claim that it went unused.
        assert item.get_attribute("fact") is None
        act = item.locator('[slot="acts-one"]')
        expect(act).to_have_text("Open")
        expect(act).to_be_visible()
        if key == kit.MISSING:
            continue
        # A quiet row is one line.
        expect(line_two(item)).to_be_hidden()
        expect(item.locator('[slot="acts"]')).to_have_count(0)
        for name in ("lead", "rest", "tail"):
            assert item.get_attribute(name) is None, (key, name)


def test_a_missing_root_says_so_on_line_two_and_keeps_its_place_by_key(
        small_shell, ui_contexts):
    panel = open_list(ui_contexts(small_shell).pages[0])
    item = row(panel, kit.MISSING)
    expect(item).to_have_attribute("lead", MISSING)
    expect(item).to_have_attribute("lead-heavy", "")
    expect(item).to_have_attribute("lead-more", MISSING_FIX)
    expect(line_two(item)).to_be_visible()
    expect(line_two(item)).to_contain_text(re.compile(f"{MISSING}\\s*·\\s*{MISSING_FIX}"))
    fix = item.locator('[slot="acts"]')
    expect(fix).to_have_text("Change folder")
    expect(fix).to_be_visible()
    # With no activity source the list stays by key: bad news doesn't move a row.
    expect_order(panel, BY_KEY)
    assert keys_in_order(panel).index(kit.MISSING) == BY_KEY.index(kit.MISSING)


def test_open_opens_the_row_once_and_close_closes_it(small_shell, ui_contexts):
    panel = open_list(ui_contexts(small_shell).pages[0])
    item = row(panel, "orbit-cli")
    act = item.locator('[slot="acts-one"]')
    toggles = item.evaluate("""row => {
      window.__toggles = 0;
      row.addEventListener("moxi-row-toggle", () => { window.__toggles += 1; });
    }""")
    assert toggles is None
    act.click()
    expect(item).to_have_attribute("open", "")
    expect(act).to_have_text("Close")
    expect(act).to_have_attribute("aria-expanded", "true")
    # A press of Open is not the row's: it sends no toggle of its own.
    assert panel.page.evaluate("() => window.__toggles") == 0
    act.click()
    expect(item).not_to_have_attribute("open", "")
    expect(act).to_have_text("Open")
    # The row's own line opens it too.
    item.get_by_role("button", name="orbit-cli").click()
    expect(item).to_have_attribute("open", "")
    assert panel.page.evaluate("() => window.__toggles") == 1


# --- the fixture install -----------------------------------------------------------------

def test_the_page_places_the_fixtures_facts_hidden_with_every_project_and_the_open_one(
        fixture_shell, fixture_page):
    panel = open_list(fixture_page)
    host = panel.locator('[data-part="facts"]')
    expect(host).to_be_hidden()
    facts = host.locator("moxi-fixture-project-facts")
    expect(facts).to_have_count(1)
    given = json.loads(facts.get_attribute("projects"))
    assert sorted(given, key=lambda item: item["key"]) == kit.given(fixture_shell)
    assert facts.get_attribute("open") is None
    # The fixture says nothing: no activity source, so the list is by key.
    expect_order(panel, BY_KEY)
    row(panel, "kestrel-web").locator('[slot="acts-one"]').click()
    expect(facts).to_have_attribute("open", "kestrel-web")
    row(panel, "kestrel-web").locator('[slot="acts-one"]').click()
    expect(row(panel, "kestrel-web")).not_to_have_attribute("open", "")
    expect(facts).not_to_have_attribute("open", "kestrel-web")
    assert facts.get_attribute("open") is None


def test_the_fixtures_times_order_the_list_with_bad_news_first(fixture_shell, timed_page, ui_times):
    # The page's clock stands at noon in the root's zone and the report's times are at
    # most hours before it, so each is worded as a time on that day whatever the hour of
    # the run, in the root's zone and clock, not the browser's.
    now = kit.noon(ui_times.zone)
    timed_page.clock.set_fixed_time(now)
    report = kit.full_report(fixture_shell, now, ui_times.clock)
    kit.say(fixture_shell, report)
    panel = open_list(timed_page)
    expect_order(panel, BY_ACTIVITY)
    for key in kit.AGO_S:
        when = kit.shown_clock(report["projects"][key]["at"], ui_times.zone, ui_times.clock)
        expect(row(panel, key)).to_have_attribute("fact", f"last active {when}")
    ui_times.check(panel)
    # The fixture is a source of all activity and gave quill-mobile no time.
    expect(row(panel, kit.MISSING)).to_have_attribute("fact", "not used yet")

    atlas = row(panel, "atlas-api")
    expect(atlas).to_have_attribute("lead", f"queue-worker failed at {kit.clock_word('18:31', ui_times.clock)}")
    expect(atlas).to_have_attribute("lead-heavy", "")
    expect(atlas).to_have_attribute("tail", "2 running · $8.49 today")
    lumen = row(panel, "lumen-docs")
    expect(lumen).to_have_attribute("lead", f"a git hook broke at {kit.clock_word('17:55', ui_times.clock)}")
    expect(lumen).to_have_attribute("rest", "docs-preview is stopped")
    expect(lumen).to_have_attribute("rest-strong", "")
    expect(lumen).to_have_attribute("tail", "1 active recently · $0.36 today")
    orbit = row(panel, "orbit-cli")
    expect(orbit).to_have_attribute("rest", f"dep-audit's last run failed at {kit.clock_word('18:00', ui_times.clock)}")
    expect(orbit).to_have_attribute("tail", "1 active recently · $1.55 today")
    assert orbit.get_attribute("lead") is None
    expect(row(panel, "harbor-infra")).to_have_attribute("tail", "1 running · $3.30 today")
    quill = row(panel, kit.MISSING)
    expect(quill).to_have_attribute("lead", MISSING)
    expect(quill.locator('[slot="acts"]')).to_have_text("Change folder")
    for item in (atlas, lumen, orbit, quill):
        expect(line_two(item)).to_be_visible()


@pytest.mark.parametrize("route", ["open/kestrel-web", "edit/kestrel-web", "remove/harbor-infra"])
def test_a_row_opened_by_its_address_takes_its_place_once_the_first_order_applies(
        fixture_shell, timed_page, ui_times, route):
    now = time.time()
    kit.say(fixture_shell, kit.full_report(fixture_shell, now, ui_times.clock))
    # The page's clock stands still, so its first order is let go by the fixture's report
    # and never by the hold's time running out, and the test waits for that report as long
    # as its own time allows, however slow the machine.
    timed_page.clock.set_fixed_time(now)
    timed_page.set_default_timeout(REPORT_S * 1000)
    timed_page.goto(f"/m/projects/{route}")
    panel = timed_page.locator("#moxi-panel > moxi-projects-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute(
        "data-state", "up", timeout=REPORT_S * 1000)
    expect(row(panel, route.split("/")[1])).to_have_attribute("open", "", timeout=REPORT_S * 1000)
    expect_order(panel, BY_ACTIVITY, within=REPORT_S)
    ui_times.check(panel)


#: Resolves once the shell's module list has reached this document, the page's copy with it.
MODULES_HEARD = """async () => {
  const { subscribe } = await import("/m/ui/client.js");
  await new Promise((heard) => { subscribe("ui", "modules", () => heard()); });
}"""
#: Resolves after two frames: what was heard before is drawn.
TWO_FRAMES = "() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done())))"


def held(page, glob: str):
    """Hold the page's requests to `glob` until the function given back is called."""
    waiting: list = []
    let_go: list[bool] = []

    def hold(route):
        if let_go:
            route.continue_()
        else:
            waiting.append(route)

    page.route(glob, hold)

    def release() -> None:
        let_go.append(True)
        for route in waiting:
            route.continue_()
        waiting.clear()
    return release


@pytest.mark.parametrize("route", ["open/kestrel-web", "edit/kestrel-web", "remove/harbor-infra"])
def test_a_list_read_late_keeps_the_first_order_until_the_fixture_reports(
        fixture_shell, timed_page, ui_times, route):
    now = time.time()
    kit.say(fixture_shell, kit.full_report(fixture_shell, now, ui_times.clock))
    timed_page.clock.set_fixed_time(now)
    timed_page.set_default_timeout(REPORT_S * 1000)
    list_read = held(timed_page, "**/m/projects/api/projects")
    kinds_read = held(timed_page, "**/m/projects/api/kinds")
    timed_page.goto(f"/m/projects/{route}")
    panel = timed_page.locator("#moxi-panel > moxi-projects-page")
    # The page has heard which modules are present and draws again with the kinds read,
    # while its list is not read yet: it doesn't know which components it places, so the
    # first order still holds.
    timed_page.evaluate(MODULES_HEARD)
    with timed_page.expect_response("**/m/projects/api/kinds"):
        kinds_read()
    timed_page.evaluate(TWO_FRAMES)
    list_read()
    expect(panel.locator('section[data-part="list"]')).to_have_attribute(
        "data-state", "up", timeout=REPORT_S * 1000)
    expect(row(panel, route.split("/")[1])).to_have_attribute("open", "", timeout=REPORT_S * 1000)
    expect_order(panel, BY_ACTIVITY, within=REPORT_S)
    ui_times.check(panel)


def test_a_failed_read_draws_the_list_without_the_fixtures_parts(fixture_shell, timed_page, ui_times):
    kit.say(fixture_shell, kit.full_report(fixture_shell, clock=ui_times.clock))
    panel = open_list(timed_page)
    expect_order(panel, BY_ACTIVITY)
    ui_times.check(panel)
    kit.fail(fixture_shell)
    # The fixture reports null: no activity source, so the list is by key again, and only
    # projects' own words are left.
    expect_order(panel, BY_KEY)
    for key in BY_KEY:
        item = row(panel, key)
        expect(item).not_to_have_attribute("fact", "not used yet")
        assert item.get_attribute("fact") is None, key
        if key != kit.MISSING:
            assert item.get_attribute("tail") is None, key
            expect(line_two(item)).to_be_hidden()
    expect(row(panel, kit.MISSING)).to_have_attribute("lead", MISSING)
    kit.fail(fixture_shell, enabled=False)
    expect_order(panel, BY_ACTIVITY)
    expect(row(panel, "atlas-api")).to_have_attribute("tail", "2 running · $8.49 today")
    ui_times.check(panel)
