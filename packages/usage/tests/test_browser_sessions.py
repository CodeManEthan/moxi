"""The Sessions tab of usage's page in a browser, through a real shell that starts usage's
real page server: the chips (`This window`, `Running now`, `Last 30 days`) with their
counts and the sentence under them; the range menu, which stays open with its focus while
the project list arrives or the day turns over; the harness switch, the project and
model selects and `Find a session`, each narrowing the list and named in the sentence; the
table, in the kit's look, dearest first, sorted by a column whose button reads as its
column's label, a row opening its session's tab and two checked rows opening Compare; at
1280 px and up a row of one line and no sideways scroll, with cache's two columns too; the
list read 500 rows at a time, the next page as the rows drawn near the end, only the rows
in view drawn; the row cursor on the arrow keys and `j` and `k`, Enter opening its row;
the line that says the sessions' total is not whole; and the render test of the tab.

The shell holds `tab_shells`' sessions and readings, and a hundred cheap sessions more in a
folder of no project, all between eight and twenty-eight days old, so the last 30 days hold
more rows than the box draws. It is seeded and shown in a zone where the seed runs at noon,
so its today holds at any hour of the machine's day. A test that needs a second page cuts
the first read short. No test changes what it holds, so the tests hold under pytest-xdist
in any order.
"""

from __future__ import annotations

import math
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tab_shells import (DEAREST, SECOND, SESSIONS, SONNET, cut_text, has_cache, open_tab, put_clock, run, seed_shell,
                        session_id, sideways, view_of)

_browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
fetch_read = _browser.fetch_read
press = _browser.press
read_clipped = _browser.read_clipped
settled = _browser.settled
ZONE = pytest.importorskip("moxi_ui.testing.times", reason="ui is not installed").ZONE

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

TIME = r"\d{1,2}:\d\d(?: [AP]M)?"
MONEY = r"(?:at least )?\$\d[\d,]*\.\d\d"
#: A hundred cheap sessions in `bulk`, one request each, from eight to twenty-eight days old.
BULK = [{"session": session_id(100 + n), "folder": "bulk", "model": SONNET, "requests": 1, "output": 10,
         "hours_ago": 192 + 4.8 * n, "today": False, "title": None, "agents": []} for n in range(100)]
#: A Codex thread of today, in `proj-a`.
CODEX = "0190d000-0000-7000-8000-00000000c0de"
#: The sessions of the last 30 days: the tab tests' six, the hundred and the Codex one.
IN_30_DAYS = 107

#: Writes the Codex thread under the Codex root of the environment it runs in, in folder
#: argv[1], with one request on a priced model and no plan limits on it. The optional
#: argv[4] gives the thread's age in seconds. The default is ten minutes.
CODEX_SEED = """
import sys, time
from pathlib import Path
from moxi_sessions import api as sessions
T = sessions.testing
now = time.time()
zone = sys.argv[3] if len(sys.argv) > 3 else None
age_s = float(sys.argv[4]) if len(sys.argv) > 4 else 600
r = T.CodexRollout(Path(sessions.root("codex")), thread_id=sys.argv[2], cwd=sys.argv[1],
                   start=T.today_at(
                       age_s, oldest_s=age_s, now=now,
                       **({"zone": zone} if zone is not None else {})))
r.turn("gpt-5.1-codex")
r.user("Tidy the build.")
r.request(T.token_usage(input_tokens=3000, cached=1000, output=500), limits=False)
r.assistant("Done.")
r.turn_end()
r.write()
"""


def seeded_shell(ui_shells, options, *, zone: str | None = None):
    """A shell with the sessions, the bulk and Codex's session indexed."""
    shell = seed_shell(ui_shells, SESSIONS + BULK, zone=zone, **options)
    seed_args = [
        sys.executable,
        "-c",
        CODEX_SEED,
        str(Path(shell.env["HOME"]) / "work" / "proj-a"),
        CODEX,
    ]
    if zone is not None:
        seed_args.append(zone)
    run(shell, *seed_args)
    run(shell, sys.executable, "-m", "moxi", "usage", "index")
    return shell


#: The hour of the day, in the zone `shell` is seeded and shown in, at which it is seeded:
#: far from both midnights, so what was seeded as today is still today when a test reads it.
SEED_HOUR = 12


@pytest.fixture(scope="module")
def shell(ui_shells, ui_shell_options):
    """The shell most tests read, seeded and shown in a zone where it is `SEED_HOUR` at the
    seed, so the page and the seed agree on today's date at any hour of the machine's day."""
    zone = _zone_for_hour(SEED_HOUR)
    shell = seeded_shell(ui_shells, ui_shell_options, zone=zone)
    done = shell.moxi("config", "set", "moxi", "time.zone", zone)
    assert done.returncode == 0, done.stdout + done.stderr
    return shell


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


@pytest.fixture(scope="module")
def times_shell(ui_shells, ui_shell_options):
    """The same shell again, for the tests run in ui's time arrangements (`ui_times`),
    which set its zone and clock."""
    return seeded_shell(ui_shells, ui_shell_options, zone=ZONE)


@pytest.fixture
def times_page(times_shell, ui_contexts, ui_times):
    return ui_times.context(times_shell).pages[0]


def _zone_for_hour(hour: int, *, at: float | None = None) -> str:
    """An IANA fixed-offset zone where the local hour at `at` (a time, now when None) is
    `hour` (0..23), so a clock-sensitive layout test reads the same hour width at any time
    of day."""
    moment = datetime.now(timezone.utc) if at is None else datetime.fromtimestamp(at, timezone.utc)
    offset = (hour - moment.hour) % 24
    if offset > 12:
        offset -= 24
    return "Etc/GMT" if offset == 0 else f"Etc/GMT{-offset:+d}"


#: The unpriced session of `tab_shells`, which `cached` starts a day and an hour before
#: Codex's thread.
UNPRICED_ROW = session_id(4)


@pytest.fixture(scope="module")
def cached(ui_shells, ui_shell_options):
    """`tab_shells`' sessions and Codex's session, with cache's clock records for the two of
    today, so Sessions draws Cache and To resume where cache is installed. Held at the
    widest hours the table reads on the 12-hour clock. Codex starts at the last half
    past at least ten minutes ago. The unpriced session starts 25 hours earlier. Both
    have room for their first request to stay in the intended hour."""
    begun = time.time()
    codex_start = (begun - 600 - 1800) // 3600 * 3600 + 1800
    age_s = begun - codex_start
    zone = _zone_for_hour(11, at=codex_start)
    specs = [dict(spec, hours_ago=25 + age_s / 3600) if spec["session"] == UNPRICED_ROW else spec
             for spec in SESSIONS]
    shell = seed_shell(ui_shells, specs, zone=zone, **ui_shell_options)
    run(shell, sys.executable, "-c", CODEX_SEED, str(Path(shell.env["HOME"]) / "work" / "proj-a"),
        CODEX, zone, str(age_s))
    run(shell, sys.executable, "-m", "moxi", "usage", "index")
    for key, value in (("time.clock", "12-hour"), ("time.zone", zone)):
        done = shell.moxi("config", "set", "moxi", key, value)
        assert done.returncode == 0, done.stdout + done.stderr
    put_clock(shell, DEAREST, cold=False)
    put_clock(shell, SECOND, cold=True)
    return shell


def sessions(page, *, opened: bool = False):
    """The Sessions tab's element, once its first row is drawn. `opened`: the test went to
    the page itself, so it is not opened again (a second load while the first still loads
    its scripts cuts those short, and Firefox says so on the console)."""
    if opened:
        panel = page.locator("#moxi-panel > moxi-usage-page")
        expect(panel.get_by_role("tablist", name="Usage views")).to_be_visible()
    else:
        panel = open_tab(page, "sessions")
    tab = view_of(panel).locator("[data-part=sessions-tab]")
    expect(rows_of(tab).first).to_be_visible()
    settled(page)
    return panel, tab


def rows_of(tab):
    """The session rows drawn, without the rows that keep the space of those not drawn."""
    return tab.locator("table[data-table=sessions-tab] tbody tr[data-row]")


def box_of(tab):
    return tab.locator("[data-part=rows]")


def table_of(tab):
    return tab.locator("table[data-table=sessions-tab]")


def kit_box_of(tab):
    """The rows' scroll box, read only where it sits in the kit's box."""
    return tab.locator(".moxi-box > [data-part=rows]")


#: Twenty frames of the page, long enough for a read asked on every draw to go out many times.
FRAMES = """new Promise((done) => {
  let n = 0;
  const step = () => (++n < 20 ? requestAnimationFrame(step) : done());
  requestAnimationFrame(step);
})"""


def scroll_to_end(tab) -> None:
    box_of(tab).evaluate("(box) => { box.scrollTop = box.scrollHeight; }")


def first_page_of(rows: int):
    """A route that cuts the list's first read (500 rows, no skip) to `rows`, so the
    server's own answer says how many more wait; every other read goes through."""
    def answer(route):
        url = route.request.url
        if "top=500" in url and "skip=" not in url:
            route.fulfill(response=fetch_read(route, url=url.replace("top=500", f"top={rows}")))
        else:
            route.continue_()
    return answer


def names_of(tab) -> list[str]:
    return tab.locator("table[data-table=sessions-tab] tbody td[data-col=session] a").all_inner_texts()


def chip(tab, name: str):
    return tab.get_by_role("radiogroup", name="Which sessions").get_by_role("radio", name=re.compile(rf"^{name} \d+$"))


def range_button_of(tab):
    """The range menu's button, once every chip beside it holds its count. A chip whose
    count, or the `Running now` chip itself, arrives later widens the chips and moves the
    button along the row; a press whose down came before that and whose up came after it
    lands on the chips, and the menu never opens."""
    expect(tab.get_by_role("radiogroup", name="Which sessions").get_by_role("radio")).to_have_text(
        [re.compile(rf"^{name} \d+$") for name in ("This window", "Running now", "Last 30 days")])
    return tab.locator("[data-filter=range] button.pick")


# --- the chips and the range -------------------------------------------------------------------

def test_the_chips_count_their_sessions_and_this_window_opens_first(times_page, ui_times):
    page = times_page
    _panel, tab = sessions(page)
    expect(chip(tab, "This window")).to_have_text("This window 5")
    expect(chip(tab, "This window")).to_have_attribute("aria-checked", "true")
    expect(chip(tab, "Running now")).to_have_text("Running now 0")
    expect(chip(tab, "Last 30 days")).to_have_text(f"Last 30 days {IN_30_DAYS}")
    expect(tab.locator("[data-part=sentence]")).to_have_text(
        re.compile(rf"^5 sessions since Claude's week opened [A-Z][a-z]{{2}} {TIME}, dearest first\.$"))
    expect(rows_of(tab)).to_have_count(5)
    assert names_of(tab)[:2] == ["fix the tests", "tidy the notes"]
    expect(tab.locator("[data-part=check]")).to_have_text("A row opens as a tab. Check two to compare.")
    # The columns, and the cost each row gives; the unpriced one says it has none.
    expect(tab.locator("thead th")).to_have_text(
        ["Session", "Project", "Started", "Active", "Requests", "Output", "Context", re.compile(r"^Cost")])
    expect(rows_of(tab).first.locator("td[data-col=cost]")).to_have_text(re.compile(MONEY))
    expect(rows_of(tab).last.locator("td[data-col=cost]")).to_contain_text("no price")
    ui_times.check(page.locator("#moxi-panel"))


def test_running_now_says_none_run(page):
    _panel, tab = sessions(page)
    chip(tab, "Running now").click()
    expect(tab.locator("[data-part=sentence]")).to_have_text("The 0 sessions running now.")
    expect(rows_of(tab)).to_have_count(0)
    expect(tab.locator("[data-part=none]")).to_have_attribute("line", "No session here.")


def test_last_30_days_reads_500_rows_at_once_and_draws_only_those_in_view(page):
    # The shell's style policy holds on the page, and nothing the page writes breaks it:
    # a refused style would be a console error.
    errors: list[str] = []
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    response = page.goto("/m/usage/sessions")
    assert "style-src 'self'" in response.headers["content-security-policy"]
    _panel, tab = sessions(page, opened=True)
    with page.expect_request(lambda request: "/m/usage/api/sessions?" in request.url
                             and "top=500" in request.url and "since=" in request.url) as sent:
        chip(tab, "Last 30 days").click()
    assert "skip=" not in sent.value.url, sent.value.url
    expect(tab.locator("[data-part=sentence]")).to_have_text(
        f"{IN_30_DAYS} sessions in the last 30 days, dearest first.")
    # Every row is read in one page, and no `Load more` is left; only those in view are drawn.
    expect(table_of(tab)).to_have_attribute("aria-rowcount", str(IN_30_DAYS + 1))
    expect(tab.get_by_role("button", name="Load more")).to_have_count(0)
    drawn = rows_of(tab).count()
    assert 10 <= drawn < IN_30_DAYS, drawn
    # The box keeps the height of every row, so its bottom is the last of them.
    scroll_to_end(tab)
    last = table_of(tab).locator(f"tbody tr[data-index='{IN_30_DAYS - 1}']")
    expect(last).to_be_visible()
    expect(last).to_have_attribute("aria-rowindex", str(IN_30_DAYS + 1))
    shown = box_of(tab).bounding_box()
    row = last.bounding_box()
    assert shown["y"] <= row["y"] and row["y"] + row["height"] <= shown["y"] + shown["height"] + 0.5, (shown, row)
    # The session of 45 days ago is not among them.
    assert session_id(7) not in "".join(
        tab.locator("tbody td[data-col=session] a").evaluate_all("nodes => nodes.map((node) => node.href)"))
    # The last row opens its session's tab.
    key = last.get_attribute("data-row")
    last.locator("td[data-col=requests]").click()
    expect(page).to_have_url(re.compile(r"/m/usage/sessions/claude/[0-9a-f-]+$"))
    assert page.evaluate("location.pathname").endswith(key.split("/")[-1]), key
    assert errors == []


def test_the_next_page_is_read_as_the_rows_drawn_near_the_end(page):
    page.route("**/m/usage/api/sessions?*", first_page_of(60))
    _panel, tab = sessions(page)
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url) if "skip=" in request.url else None)
    chip(tab, "Last 30 days").click()
    expect(table_of(tab)).to_have_attribute("aria-rowcount", "61")
    expect(tab.get_by_role("button", name="Load more")).to_be_visible()
    # At the top of the box the end is far: nothing more is read.
    page.evaluate(FRAMES)
    assert asked == [], asked
    with page.expect_request(lambda request: "skip=60" in request.url and "top=500" in request.url):
        scroll_to_end(tab)
    expect(table_of(tab)).to_have_attribute("aria-rowcount", str(IN_30_DAYS + 1))
    expect(tab.get_by_role("button", name="Load more")).to_have_count(0)
    scroll_to_end(tab)
    expect(table_of(tab).locator(f"tbody tr[data-index='{IN_30_DAYS - 1}']")).to_be_visible()


def test_a_next_page_that_failed_is_read_again_only_on_a_scroll_or_load_more(page):
    failed: list[str] = []
    first = first_page_of(60)

    def answer(route):
        if "skip=" in route.request.url:
            failed.append(route.request.url)
            route.fulfill(status=500, json={"error": "down"})
        else:
            first(route)

    page.route("**/m/usage/api/sessions?*", answer)
    _panel, tab = sessions(page)
    chip(tab, "Last 30 days").click()
    expect(table_of(tab)).to_have_attribute("aria-rowcount", "61")
    with page.expect_response(lambda response: "skip=60" in response.url):
        scroll_to_end(tab)
    # The draws after the failure ask nothing again, and the rows read stay.
    page.evaluate(FRAMES)
    assert len(failed) == 1, failed
    expect(table_of(tab)).to_have_attribute("aria-rowcount", "61")
    # A press reads the page again.
    page.unroute("**/m/usage/api/sessions?*")
    page.route("**/m/usage/api/sessions?*", first_page_of(60))
    with page.expect_request(lambda request: "skip=60" in request.url):
        tab.get_by_role("button", name="Load more").click()
    expect(table_of(tab)).to_have_attribute("aria-rowcount", str(IN_30_DAYS + 1))


def test_a_range_from_the_menu_sets_the_list_and_lets_go_of_the_chip(page):
    _panel, tab = sessions(page)
    range_button = range_button_of(tab)
    expect(range_button).to_contain_text("this window")
    press(range_button)
    menu = tab.get_by_role("menu", name="Range")
    press(menu.get_by_role("menuitemradio", name=re.compile(r"Last 7 days")))
    expect(menu).to_have_count(0)
    expect(tab.locator("[data-part=sentence]")).to_have_text("5 sessions in the last 7 days, dearest first.")
    expect(chip(tab, "This window")).to_have_attribute("aria-checked", "false")
    expect(range_button).to_contain_text("last 7 days")
    press(range_button)
    press(tab.get_by_role("menu", name="Range").get_by_role(
        "menuitemradio", name=re.compile(r"^.?Today")))
    expect(tab.locator("[data-part=sentence]")).to_have_text("3 sessions today, dearest first.")


def test_an_open_range_menu_keeps_its_element_and_focus_when_the_project_list_arrives(page):
    """The project select's list is read after the menu opens: drawing it leaves the open
    menu the same element, open, with the focus where it was."""
    held = []
    let_through = []
    page.route(re.compile(r"/m/usage/api/projects\?"),
               lambda route: route.continue_() if let_through else held.append(route))
    panel = open_tab(page, "sessions")
    tab = view_of(panel).locator("[data-part=sessions-tab]")
    range_button = range_button_of(tab)
    range_button.click()
    menu = tab.get_by_role("menu", name="Range")
    first = menu.get_by_role("menuitemradio").first
    first.focus()
    expect(first).to_be_focused()
    menu.evaluate("el => { el.dataset.kept = 'yes'; }")
    assert held, "the project list's read was not held"
    expect(tab.locator("select[data-filter=place] option", has_text="proj-a")).to_have_count(0)
    let_through.append(True)
    for route in held:
        route.continue_()
    expect(tab.locator("select[data-filter=place] option")).to_contain_text(["Every project", "proj-a", "proj-b"])
    expect(menu).to_have_attribute("data-kept", "yes")
    expect(range_button).to_have_attribute("aria-expanded", "true")
    expect(first).to_be_focused()


def test_an_open_range_menu_keeps_its_element_and_focus_when_the_day_turns_over(page):
    """A pass whose status gives the next day reads the lists again for it: the open menu
    stays in the page, the same element, with the focus inside it, through every change."""
    turning = []
    tomorrow = []

    def status(route):
        answer = fetch_read(route)
        body = answer.json()
        if turning and isinstance(body.get("today"), str):
            body["today"] = (date.fromisoformat(body["today"]) + timedelta(days=1)).isoformat()
            tomorrow.append(body["today"])
        route.fulfill(response=answer, json=body)

    page.route(re.compile(r"/m/usage/api/status(\?|$)"), status)
    panel, tab = sessions(page)
    expect(tab.locator("select[data-filter=place] option", has_text="proj-a")).to_have_count(1)
    range_button = range_button_of(tab)
    range_button.click()
    menu = tab.get_by_role("menu", name="Range")
    first = menu.get_by_role("menuitemradio").first
    first.focus()
    expect(first).to_be_focused()
    panel.evaluate("""el => {
        const root = el.shadowRoot;
        const menu = root.querySelector("[role=menu]");
        window.lost = [];
        new MutationObserver(() => {
            if (!menu.isConnected) window.lost.push("the menu was taken out");
            else if (!menu.contains(root.activeElement)) window.lost.push("the focus left the menu");
        }).observe(root, { subtree: true, childList: true, attributes: true });
    }""")
    turning.append(True)

    def new_day(answer) -> bool:
        return "/m/usage/api/projects?" in answer.url and bool(tomorrow) and tomorrow[-1] in answer.url

    with page.expect_response(new_day):
        panel.locator("[data-part=status]").get_by_role("button", name="Read new sessions").evaluate(
            "button => button.click()")
    panel.evaluate("el => el.updateComplete")
    expect(range_button).to_have_attribute("aria-expanded", "true")
    assert page.evaluate("() => window.lost") == []
    expect(first).to_be_focused()


# --- the filters and find ----------------------------------------------------------------------

def test_the_harness_switch_narrows_to_one_harness(page):
    _panel, tab = sessions(page)
    harness = tab.get_by_role("radiogroup", name="Harness")
    expect(harness.get_by_role("radio", name="All")).to_have_attribute("aria-checked", "true")
    harness.get_by_role("radio", name="Claude").click()
    expect(tab.locator("[data-part=sentence]")).to_have_text(re.compile(r"^4 sessions since .+, in Claude, dearest first\.$"))
    expect(rows_of(tab)).to_have_count(4)
    harness.get_by_role("radio", name="Codex").click()
    expect(tab.locator("[data-part=sentence]")).to_have_text(re.compile(r"^1 session since .+, in Codex, dearest first\.$"))
    expect(rows_of(tab).locator("td[data-col=project]")).to_have_text(["proj-a"])
    harness.get_by_role("radio", name="All").click()
    expect(rows_of(tab)).to_have_count(5)


def test_the_project_and_model_selects_each_narrow_the_list(page):
    _panel, tab = sessions(page)
    place = tab.locator("select[data-filter=place]")
    expect(place.locator("option").first).to_have_text("Every project")
    place.select_option(label="proj-b")
    expect(tab.locator("[data-part=sentence]")).to_have_text(re.compile(r"^2 sessions since .+, in proj-b, dearest first\.$"))
    expect(rows_of(tab).locator("td[data-col=project]")).to_have_text(["proj-b", "proj-b"])
    place.select_option(label="Every project")
    expect(rows_of(tab)).to_have_count(5)
    model = tab.locator("select[data-filter=model]")
    expect(model.locator("option").first).to_have_text("Every model")
    model.select_option(label="acme-large-1")
    expect(tab.locator("[data-part=sentence]")).to_have_text(re.compile(r"^1 session since .+, on acme-large-1, dearest first\.$"))
    expect(rows_of(tab)).to_have_count(1)
    expect(rows_of(tab).locator("td[data-col=cost]")).to_contain_text("no price")


def test_find_a_session_matches_its_name_and_clearing_it_lists_them_all(page):
    _panel, tab = sessions(page)
    find = tab.get_by_role("searchbox", name="Find a session")
    find.fill("notes")
    expect(tab.locator("[data-part=sentence]")).to_have_text(
        re.compile(r'^1 session since .+, matching "notes", dearest first\.$'))
    assert names_of(tab) == ["tidy the notes"]
    # One character finds nothing yet: the list stays as it was before the find.
    find.fill("t")
    expect(tab.locator("[data-part=sentence]")).not_to_contain_text("matching")
    expect(rows_of(tab)).to_have_count(5)
    find.fill("")
    expect(rows_of(tab)).to_have_count(5)


# --- the table ---------------------------------------------------------------------------------

def test_a_column_sorts_the_table_and_again_turns_it(page):
    _panel, tab = sessions(page)
    tab.get_by_role("button", name="Requests").click()
    expect(tab.locator("[data-part=sentence]")).to_contain_text("most requests first")
    expect(tab.locator("th[data-col=requests]")).to_have_attribute("aria-sort", "descending")
    expect(rows_of(tab).locator("td[data-col=requests]")).to_have_text(["10", "3", "3", "2", "1"])
    tab.get_by_role("button", name="Requests").click()
    expect(tab.locator("[data-part=sentence]")).to_contain_text("fewest requests first")
    expect(rows_of(tab).locator("td[data-col=requests]")).to_have_text(["1", "2", "3", "3", "10"])


def test_a_sort_button_reads_as_its_columns_label_and_the_sorted_one_in_the_text_colour(page):
    """The kit's header is in capitals, letter-spaced: a sort button is drawn so, as the
    label of a column that does not sort is, and the column the table is sorted by is in
    the text colour while the others are dim."""
    _panel, tab = sessions(page)
    table = table_of(tab)
    expect(table).to_have_class("moxi-table")
    expect(tab.locator("table")).to_have_count(1)
    expect(tab.locator(".tbl")).to_have_count(0)
    read = table.evaluate("""(table) => {
      const look = (node) => { const cs = getComputedStyle(node);
        return {transform: cs.textTransform, spacing: cs.letterSpacing, weight: cs.fontWeight, size: cs.fontSize,
                color: cs.color, text: node.innerText.trim()}; };
      const probe = document.createElement("span");
      probe.style.color = "var(--moxi-text)";
      table.getRootNode().append(probe);
      const text = getComputedStyle(probe).color;
      probe.remove();
      return {text, heads: [...table.tHead.rows[0].cells].map((cell) => ({
        col: cell.dataset.col, sorted: ["ascending", "descending"].includes(cell.getAttribute("aria-sort")), cell: look(cell),
        button: cell.querySelector("button.sort") === null ? null : look(cell.querySelector("button.sort"))}))};
    }""")
    plain = next(head for head in read["heads"] if head["button"] is None)
    assert plain["cell"]["transform"] == "uppercase", plain
    for head in read["heads"]:
        if head["button"] is None:
            continue
        button, cell = head["button"], head["cell"]
        assert button["transform"] == "uppercase", head
        assert (button["spacing"], button["weight"], button["size"]) == (cell["spacing"], cell["weight"], cell["size"]), head
        assert button["text"] == button["text"].upper(), head
        want = read["text"] if head["sorted"] else plain["cell"]["color"]
        assert button["color"] == want, head
    assert any(head["sorted"] and head["col"] == "cost" for head in read["heads"]), read


@pytest.mark.parametrize("width", [1280, 1440, 1920])
def test_from_1280_px_a_row_is_one_line_and_the_table_does_not_scroll_sideways(cached, ui_contexts, width):
    """At 1280 px and up the kit's table in the kit's box shows every column, Cache and To
    resume too where cache is installed, each row's cells hold one line, and the table
    needs no sideways scroll. `cached` holds the widest hours, `today 11:30 AM` beside
    `yesterday 10:30 AM` on the 12-hour clock. An unpriced row draws no cost meter, and warm
    cache reads `warm N m more`, with `no cost` beside it under To resume."""
    page = ui_contexts(cached, viewport={"width": width, "height": 900}).pages[0]
    _panel, tab = sessions(page)
    expect(tab.locator(".moxi-box table.moxi-table[data-table=sessions-tab]")).to_have_count(1)
    columns = ["session", "project", "started", "active", "requests", "output", "context", "cost"]
    if has_cache():
        expect(rows_of(tab).first.locator("td[data-col=cache]")).to_have_text(re.compile(r"^warm \d+ m more$"))
        expect(rows_of(tab).first.locator("td[data-col=resume]")).to_have_text("no cost")
        expect(rows_of(tab).nth(1).locator("td[data-col=cache]")).to_have_text("cold 1 h")
        columns += ["cache", "resume"]
    heads = table_of(tab).locator("thead th")
    expect(heads).to_have_count(len(columns))
    assert heads.evaluate_all("(cells) => cells.map((cell) => cell.dataset.col)") == columns
    assert all(head.is_visible() for head in heads.all())
    # Session and Started show the first request's time on the unnamed Codex row.
    codex_row = table_of(tab).locator(f'tbody tr[data-row="codex/{CODEX}"]')
    expect(codex_row.locator("td[data-col=session] a")).to_have_text("proj-a · started today 11:30 AM")
    expect(codex_row.locator("td[data-col=started]")).to_have_text("today 11:30 AM")
    yesterday_row = table_of(tab).locator(f'tbody tr[data-row="claude/{UNPRICED_ROW}"]')
    expect(yesterday_row.locator("td[data-col=started]")).to_have_text("yesterday 10:30 AM")
    # A priced row draws a cost meter; an unpriced row draws none.
    expect(rows_of(tab).first.locator("td[data-col=cost] moxi-ui-meter")).to_have_count(1)
    unpriced = rows_of(tab).filter(has_text="no price")
    expect(unpriced).to_have_count(1)
    expect(unpriced.locator("td[data-col=cost] moxi-ui-meter")).to_have_count(0)
    tall = table_of(tab).locator("tbody tr[data-row] td").evaluate_all("""(cells) => cells.filter((cell) => {
        const range = document.createRange();
        range.selectNodeContents(cell);
        const cs = getComputedStyle(cell);
        const line = parseFloat(cs.lineHeight) || 1.25 * parseFloat(cs.fontSize);
        return range.getBoundingClientRect().height > 1.6 * line;
    }).map((cell) => cell.textContent.trim())""")
    assert tall == []
    seen = sideways(kit_box_of(tab))
    assert seen["scroll"] <= seen["client"], seen


def test_on_a_phone_sessions_drops_to_resume_and_the_session_tab_still_shows_it(cached, ui_contexts):
    """At 390 px with cache installed, the Sessions table drops To resume alongside the
    four other hidden columns; opening a cold session's own tab still shows what a resume
    costs."""
    if not has_cache():
        pytest.skip("cache is not installed")
    page = ui_contexts(cached, viewport={"width": 390, "height": 900}).pages[0]
    panel, tab = sessions(page)
    expect(rows_of(tab).first.locator("td[data-col=cache]")).to_have_text(re.compile(r"^warm \d+ m more$"))
    expect(table_of(tab).locator("thead th[data-col=cache]")).to_be_visible()
    expect(table_of(tab).locator("thead th[data-col=resume]")).to_be_hidden()
    expect(rows_of(tab).first.locator("td[data-col=resume]")).to_be_hidden()
    cold_row = table_of(tab).locator(f'tbody tr[data-row="claude/{SECOND}"]')
    cold_row.locator("td[data-col=session] a").click()
    expect(page).to_have_url(re.compile(rf"/m/usage/sessions/claude/{SECOND}$"))
    expect(view_of(panel).locator("[data-part=session-tab] [data-part=cache]")).to_have_text(
        re.compile(r"^Cold since .+\. Resuming writes .+ tokens back to the cache, about "))


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_sessions_cuts_off_no_text_at_any_width(shell, ui_contexts, ui_render, pytestconfig):
    """The Sessions tab, seeded: with `--ui-shots` its shots; else the clipped-text check at
    each width with the band of pages shown and hidden, which finds nothing cut but what
    lies past the shown edge of a box that scrolls by design; and from 1280 px up the
    table needs no sideways scroll in the kit's box."""
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]
    _panel, tab = sessions(page)
    if pytestconfig.getoption("--ui-shots"):
        ui_render(page, module="usage", route="sessions", fixed_text=True)
        return
    read = read_clipped(page, module="usage", route="sessions")
    assert len(read) == 16
    assert cut_text(read) == []
    for width in (1280, 1440, 1920):
        page.set_viewport_size({"width": width, "height": 900})
        settled(page)
        seen = sideways(kit_box_of(tab))
        assert seen["scroll"] <= seen["client"], (width, seen)


def test_a_row_opens_its_session_as_a_tab(page):
    panel, tab = sessions(page)
    rows_of(tab).first.locator("td[data-col=requests]").click()
    expect(page).to_have_url(re.compile(rf"/m/usage/sessions/claude/{DEAREST}$"))
    expect(panel.get_by_role("tab", name="fix the tests")).to_have_attribute("aria-selected", "true")
    expect(view_of(panel).locator("[data-part=session-name]")).to_have_text("fix the tests")


def test_the_arrow_keys_and_j_and_k_move_the_row_cursor_and_enter_opens_its_row(page):
    panel, tab = sessions(page)
    rows = rows_of(tab)
    expect(rows).to_have_count(5)
    # One row at a time takes the focus: the cursor starts on the first.
    expect(tab.locator("tbody tr[tabindex='0']")).to_have_count(1)
    expect(rows.first).to_have_class("on")
    rows.first.focus()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowDown")
    third = rows.nth(2)
    expect(third).to_be_focused()
    expect(third).to_have_attribute("tabindex", "0")
    expect(third).to_have_class("on")
    page.keyboard.press("k")
    expect(rows.nth(1)).to_be_focused()
    page.keyboard.press("j")
    expect(third).to_be_focused()
    # The arrows stop at the last row.
    for _ in range(6):
        page.keyboard.press("ArrowDown")
    expect(rows.last).to_be_focused()
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowUp")
    expect(third).to_be_focused()
    name = third.locator("td[data-col=session] a").inner_text()
    page.keyboard.press("Enter")
    expect(page).to_have_url(re.compile(r"/m/usage/sessions/(claude|codex)/[0-9a-f-]+$"))
    expect(view_of(panel).locator("[data-part=session-name]")).to_have_text(name)


def test_the_cursor_row_and_its_checkbox_sit_inside_the_rows_box(page):
    _panel, tab = sessions(page)
    rows = rows_of(tab)
    rows.first.focus()
    page.keyboard.press("ArrowDown")
    cursor = rows.nth(1)
    expect(cursor).to_be_focused()
    checkbox = cursor.locator(".chk")
    box_rect = box_of(tab).bounding_box()
    row_rect = cursor.bounding_box()
    checkbox_rect = checkbox.bounding_box()
    assert checkbox_rect["x"] - 4 >= box_rect["x"], (box_rect, checkbox_rect)
    assert row_rect["x"] >= box_rect["x"] and checkbox_rect["x"] > row_rect["x"], (
        box_rect, row_rect, checkbox_rect)
    # The key a keyboard user of the engine presses: a plain Tab in WebKit on macOS
    # passes over a checkbox unless Full Keyboard Access is on.
    _browser.tab(page)
    expect(checkbox).to_be_focused()
    checkbox_rect = checkbox.bounding_box()
    assert checkbox_rect["x"] - 4 >= box_rect["x"], (box_rect, checkbox_rect)


def test_the_cursor_moves_past_the_rows_drawn_and_keeps_its_row_in_view(page):
    _panel, tab = sessions(page)
    chip(tab, "Last 30 days").click()
    expect(table_of(tab)).to_have_attribute("aria-rowcount", str(IN_30_DAYS + 1))
    rows_of(tab).first.focus()
    for _ in range(60):
        page.keyboard.press("ArrowDown")
    row = table_of(tab).locator("tbody tr[data-index='60']")
    expect(row).to_be_focused()
    expect(row).to_have_class("on")
    shown = box_of(tab).bounding_box()
    drawn = row.bounding_box()
    # Whole pixels: the row's edges go to the pixel inside them and the box's to the pixel outside, so an
    # overhang under one pixel (the browser's sub-pixel snapping) passes and one of two pixels or more fails.
    top_in = math.ceil(drawn["y"]) >= math.floor(shown["y"])
    bottom_in = math.floor(drawn["y"] + drawn["height"]) <= math.ceil(shown["y"] + shown["height"])
    assert top_in and bottom_in, (shown, drawn)
    # The first rows are no longer drawn: their space is kept above.
    expect(table_of(tab).locator("tbody tr[data-index='0']")).to_have_count(0)


def test_two_checked_rows_open_compare(page):
    panel, tab = sessions(page)
    tab.get_by_role("checkbox", name="Check fix the tests").check()
    expect(tab.locator("[data-part=check]")).to_have_text("1 checked; check one more to compare.")
    tab.get_by_role("checkbox", name="Check tidy the notes").check()
    compare = tab.locator("[data-part=check]").get_by_role("button", name="Compare")
    compare.click()
    expect(page).to_have_url(re.compile(rf"/m/usage/compare/claude/{DEAREST}/claude/{SECOND}$"))
    expect(view_of(panel).locator("[data-part=compare]")).to_be_visible()


def test_the_line_on_sessions_not_whole_follows_the_sessions_listed(page):
    panel, tab = sessions(page)
    lines = panel.locator("[data-part=lines]")
    # With no dim line the page draws no lines part at all, so the line is counted.
    not_whole = panel.locator("[data-part=lines] p", has_text="not whole")
    # This window lists the session on the model with no price.
    expect(lines).to_contain_text(re.compile(r"These sessions' total is not whole: .*acme-large-1"))
    # proj-a's sessions are all priced: the line goes, and comes back with every project.
    tab.locator("select[data-filter=place]").select_option(label="proj-a")
    expect(tab.locator("[data-part=sentence]")).to_contain_text(", in proj-a,")
    expect(not_whole).to_have_count(0)
    tab.locator("select[data-filter=place]").select_option(label="Every project")
    expect(lines).to_contain_text("These sessions' total is not whole")
    # The line is Sessions' alone.
    panel.get_by_role("tab", name="Projects").click()
    expect(view_of(panel)).to_have_attribute("data-tab", "projects")
    expect(not_whole).to_have_count(0)
