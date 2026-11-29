"""The Sessions tab of usage's page in a browser, through a real shell that starts usage's
real page server: the chips (`This window`, `Running now`, `Last 30 days`) with their
counts and the sentence under them; the range menu, which stays open with its focus while
the project list arrives or the day turns over; the harness switch, the project and
model selects and `Find a session`, each narrowing the list and named in the sentence; the
table, dearest first, sorted by a column, a row opening its session's tab and two checked
rows opening Compare; `Load more` past the first hundred rows; and the line that says the
sessions' total is not whole.

The shell holds `tab_shells`' sessions and readings, and a hundred cheap sessions more in a
folder of no project, all between five and twenty-five days old, so the last 30 days hold
more than one read of the list. No test changes what it holds, so the tests hold under
pytest-xdist in any order.
"""

from __future__ import annotations

import re
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tab_shells import DEAREST, SECOND, SESSIONS, SONNET, open_tab, run, seed_shell, session_id, view_of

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
#: argv[1], with one request on a priced model and no plan limits on it.
CODEX_SEED = """
import sys, time
from pathlib import Path
from moxi_sessions import api as sessions
T = sessions.testing
now = time.time()
r = T.CodexRollout(Path(sessions.root("codex")), thread_id=sys.argv[2], cwd=sys.argv[1],
                   start=T.today_at(600, oldest_s=600, now=now))
r.turn("gpt-5.1-codex")
r.user("Tidy the build.")
r.request(T.token_usage(input_tokens=3000, cached=1000, output=500), limits=False)
r.assistant("Done.")
r.turn_end()
r.write()
"""


@pytest.fixture(scope="module")
def shell(ui_shells, ui_shell_options):
    shell = seed_shell(ui_shells, SESSIONS + BULK, **ui_shell_options)
    run(shell, sys.executable, "-c", CODEX_SEED, str(Path(shell.env["HOME"]) / "work" / "proj-a"), CODEX)
    run(shell, sys.executable, "-m", "moxi", "usage", "index")
    return shell


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


def sessions(page):
    panel = open_tab(page, "sessions")
    tab = view_of(panel).locator("[data-part=sessions-tab]")
    expect(rows_of(tab).first).to_be_visible()
    return panel, tab


def rows_of(tab):
    return tab.locator("table[data-table=sessions-tab] tbody tr")


def names_of(tab) -> list[str]:
    return tab.locator("table[data-table=sessions-tab] tbody td[data-col=session] a").all_inner_texts()


def chip(tab, name: str):
    return tab.get_by_role("radiogroup", name="Which sessions").get_by_role("radio", name=re.compile(rf"^{name} \d+$"))


# --- the chips and the range -------------------------------------------------------------------

def test_the_chips_count_their_sessions_and_this_window_opens_first(page):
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


def test_running_now_says_none_run(page):
    _panel, tab = sessions(page)
    chip(tab, "Running now").click()
    expect(tab.locator("[data-part=sentence]")).to_have_text("The 0 sessions running now.")
    expect(rows_of(tab)).to_have_count(0)
    expect(tab.locator("[data-part=none]")).to_have_text("No session here.")


def test_last_30_days_reads_a_hundred_rows_and_load_more_reads_the_rest(page):
    # The shell's style policy holds on the page, and nothing the page writes breaks it:
    # a refused style would be a console error.
    errors: list[str] = []
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    response = page.goto("/m/usage/sessions")
    assert "style-src 'self'" in response.headers["content-security-policy"]
    _panel, tab = sessions(page)
    chip(tab, "Last 30 days").click()
    expect(tab.locator("[data-part=sentence]")).to_have_text(
        f"{IN_30_DAYS} sessions in the last 30 days, dearest first.")
    expect(rows_of(tab)).to_have_count(100)
    more = tab.get_by_role("button", name="Load more")
    more.click()
    expect(rows_of(tab)).to_have_count(IN_30_DAYS)
    expect(more).to_have_count(0)
    # The session of 45 days ago is not among them.
    assert session_id(7) not in "".join(
        tab.locator("tbody td[data-col=session] a").evaluate_all("nodes => nodes.map((node) => node.href)"))
    # The last row, past the first read, opens its session's tab.
    last = rows_of(tab).last
    last.scroll_into_view_if_needed()
    key = last.get_attribute("data-row")
    last.locator("td[data-col=requests]").click()
    expect(page).to_have_url(re.compile(r"/m/usage/sessions/claude/[0-9a-f-]+$"))
    assert page.evaluate("location.pathname").endswith(key.split("/")[-1]), key
    assert errors == []


def test_a_range_from_the_menu_sets_the_list_and_lets_go_of_the_chip(page):
    _panel, tab = sessions(page)
    range_button = tab.locator("[data-filter=range] button.pick")
    expect(range_button).to_contain_text("this window")
    range_button.click()
    menu = tab.get_by_role("menu", name="Range")
    menu.get_by_role("menuitemradio", name=re.compile(r"Last 7 days")).click()
    expect(menu).to_have_count(0)
    expect(tab.locator("[data-part=sentence]")).to_have_text("5 sessions in the last 7 days, dearest first.")
    expect(chip(tab, "This window")).to_have_attribute("aria-checked", "false")
    expect(range_button).to_contain_text("last 7 days")
    range_button.click()
    tab.get_by_role("menu", name="Range").get_by_role("menuitemradio", name=re.compile(r"^.?Today")).click()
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
    range_button = tab.locator("[data-filter=range] button.pick")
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
        answer = route.fetch()
        body = answer.json()
        if turning and isinstance(body.get("today"), str):
            body["today"] = (date.fromisoformat(body["today"]) + timedelta(days=1)).isoformat()
            tomorrow.append(body["today"])
        route.fulfill(response=answer, json=body)

    page.route(re.compile(r"/m/usage/api/status(\?|$)"), status)
    panel, tab = sessions(page)
    expect(tab.locator("select[data-filter=place] option", has_text="proj-a")).to_have_count(1)
    range_button = tab.locator("[data-filter=range] button.pick")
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


def test_a_row_opens_its_session_as_a_tab(page):
    panel, tab = sessions(page)
    rows_of(tab).first.locator("td[data-col=requests]").click()
    expect(page).to_have_url(re.compile(rf"/m/usage/sessions/claude/{DEAREST}$"))
    expect(panel.get_by_role("tab", name="fix the tests")).to_have_attribute("aria-selected", "true")
    expect(view_of(panel).locator("[data-part=session-name]")).to_have_text("fix the tests")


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
