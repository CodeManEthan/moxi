"""The addresses of usage's page in a browser, through a real shell that starts usage's
real page server: each address opens its tab and the piece it names, main's older `models`
and `kinds` and `folders` among them; the keys open the fixed tabs; session tabs open from
`+ Open…` and from Sessions' rows, close by their button and by `w`, and two compare side by
side; a move to another tab is a history entry, so Back and Forward walk the tabs, while
opening a window's working adds none.

The transcripts and the readings are written, and the index built, in the shell's own
environment, as `test_browser_frame.py` does. No test changes what the shell holds.
"""

from __future__ import annotations

import json
import re
import sys

import pytest
from playwright.sync_api import expect

from tab_shells import SONNET, build_index, run, seed_readings
from test_browser_frame import READINGS, lines_of, open_page, tab

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

FIRST = "0190b000-0000-7000-8000-0000000000a1"
SECOND = "0190b000-0000-7000-8000-0000000000a2"
AGENT = "a0190b00000000a1"
#: Two sessions in two projects, the first dearer and with a subagent.
SESSIONS = [
    {"session": FIRST, "project": "alpha", "hours_ago": 2, "agent": AGENT, "output": 3000},
    {"session": SECOND, "project": "beta", "hours_ago": 30, "agent": None, "output": 1000},
]

#: Writes Claude transcripts under the harness root of the environment it runs in: each
#: entry of the JSON list in argv[1] is one session of three requests, with an optional
#: subagent of two.
SEED = """
import json, sys, time
from pathlib import Path
from moxi_sessions import api as sessions
T = sessions.testing
now = time.time()
for spec in json.loads(sys.argv[1]):
    t = T.ClaudeTranscript(Path(sessions.root("claude")), session_id=spec["session"],
                           project="-work-" + spec["project"], cwd="/work/" + spec["project"],
                           start=now - spec["hours_ago"] * 3600)
    for m in range(3):
        t.user("Fix the failing test.")
        t.assistant("Done.", usage=T.usage(input_tokens=200, output=spec["output"]),
                    request_id=f"req_{spec['session'][-2:]}{m}", model=sys.argv[2])
    if spec["agent"]:
        child = t.subagent(spec["agent"])
        for m in range(2):
            child.user("Look into it.")
            child.assistant("Found it.", usage=T.usage(input_tokens=100, output=400),
                            request_id=f"req_{spec['agent'][-4:]}{m}", model=sys.argv[2])
    t.write()
"""

#: A session's name as the page gives it: its folder and its start.
ALPHA = re.compile(r"^alpha · started ")
BETA = re.compile(r"^beta · started ")


@pytest.fixture(scope="module")
def seeded(ui_shells, ui_shell_options):
    shell = ui_shells(**ui_shell_options)
    run(shell, sys.executable, "-c", SEED, json.dumps(SESSIONS), SONNET)
    build_index(shell)
    seed_readings(shell, READINGS)
    return shell


@pytest.fixture
def page(seeded, ui_contexts):
    return ui_contexts(seeded).pages[0]


def view_of(panel):
    return panel.locator("[data-part=view]")


def session_tab(panel, name: re.Pattern):
    return panel.get_by_role("tab", name=name)


#: Each address: the tab it shows, the `data-tab` of the view, the address the page keeps,
#: and a piece only that address shows.
ADDRESSES = {
    "overview": ("", "Overview", "overview", "", "[data-part=head] [data-part=curve]"),
    "windows": ("windows", "Windows", "windows", "windows", "[data-part=windows]"),
    "sessions": ("sessions", "Sessions", "sessions", "sessions",
                 f'[data-part=sessions-tab] tr[data-row="claude/{FIRST}"]'),
    "projects": ("projects", "Projects", "projects", "projects", "[data-part=projects] [data-part=places]"),
    "folders": ("folders", "Projects", "projects", "projects", "[data-part=projects] [data-part=places]"),
    "prices": ("prices", "Prices", "prices", "prices", "[data-part=prices] [data-part=rates]"),
    "models": ("models", "Prices", "prices", "models", "[data-part=prices] section[data-part=models]"),
    "kinds": ("kinds", "Overview", "overview", "kinds", "section[data-group=kinds] [data-part=rows]"),
    "limit": ("limit/codex/codex/10080", "Overview", "overview", "limit/codex/codex/10080",
              "[data-part=head] [data-part=opened]"),
    "session": (f"sessions/claude/{FIRST}", ALPHA, f"session:claude/{FIRST}", f"sessions/claude/{FIRST}",
                f'[data-part=session-tab][data-session="claude/{FIRST}"] [data-part=session-chart]'),
    "subagent": (f"sessions/claude/{FIRST}/{AGENT}", ALPHA, f"session:claude/{FIRST}",
                 f"sessions/claude/{FIRST}/{AGENT}", "[data-part=opened-agent]"),
    "compare": (f"compare/claude/{FIRST}/claude/{SECOND}", None, "compare",
                f"compare/claude/{FIRST}/claude/{SECOND}", "[data-part=compare] [data-part=one-scale]"),
}


@pytest.mark.parametrize("name", list(ADDRESSES))
def test_each_address_opens_its_tab_and_piece(page, name):
    route, shown, data_tab, keeps, piece = ADDRESSES[name]
    panel = open_page(page, route)
    expect(view_of(panel)).to_have_attribute("data-tab", data_tab)
    expect(panel.locator(piece).first).to_be_visible()
    expect(page).to_have_url(re.compile(rf"/m/usage/{re.escape(keeps)}$"))
    if shown is not None:
        expect(panel.get_by_role("tab", name=shown, exact=True) if isinstance(shown, str)
               else session_tab(panel, shown)).to_have_attribute("aria-selected", "true")
    expect(lines_of(panel)).to_have_count(0)


def test_models_opens_prices_with_the_models_table_in_view(page):
    panel = open_page(page, "models")
    expect(panel.locator("[data-part=prices] section[data-part=models]")).to_be_in_viewport()


def test_compare_opens_both_sessions_tabs_beside_it(page):
    panel = open_page(page, f"compare/claude/{FIRST}/claude/{SECOND}")
    expect(view_of(panel)).to_have_attribute("data-tab", "compare")
    expect(panel.locator("[data-part=compare] [data-side]")).to_have_count(2)
    expect(session_tab(panel, ALPHA)).to_be_visible()
    expect(session_tab(panel, BETA)).to_be_visible()


def test_the_keys_open_the_fixed_tabs_and_none_fires_in_a_field(page):
    panel = open_page(page)
    expect(panel.locator("[data-part=head]")).to_be_visible()
    for key, address, name in (("2", "windows", "Windows"), ("3", "sessions", "Sessions"),
                               ("4", "projects", "Projects"), ("5", "prices", "Prices"),
                               ("1", "", "Overview")):
        page.keyboard.press(key)
        expect(page).to_have_url(re.compile(rf"/m/usage/{address}$"))
        expect(tab(panel, name)).to_have_attribute("aria-selected", "true")
    page.keyboard.press("3")
    find = panel.get_by_role("searchbox", name="Find a session")
    find.click()
    page.keyboard.press("2")
    expect(find).to_have_value("2")
    expect(page).to_have_url(re.compile(r"/m/usage/sessions$"))


def test_a_session_opens_from_open_as_a_tab_and_closes_by_its_button_and_w(page):
    panel = open_page(page, "windows")
    expect(panel.locator("[data-part=windows]")).to_be_visible()
    page.keyboard.press("/")
    finder = panel.locator("[data-part=finder]")
    expect(finder.get_by_role("searchbox", name="Name, folder or project")).to_be_focused()
    finder.get_by_role("button", name=BETA).click()
    expect(page).to_have_url(re.compile(rf"/m/usage/sessions/claude/{SECOND}$"))
    expect(session_tab(panel, BETA)).to_have_attribute("aria-selected", "true")
    panel.get_by_role("button", name="+ Open…").click()
    finder.get_by_role("button", name=ALPHA).click()
    expect(session_tab(panel, ALPHA)).to_have_attribute("aria-selected", "true")
    expect(panel.get_by_role("tab")).to_have_count(7)
    # Closing the tab shown opens the one in its place: here the new last one.
    panel.get_by_role("button", name=re.compile(r"^Close alpha · started ")).click()
    expect(session_tab(panel, ALPHA)).to_have_count(0)
    expect(session_tab(panel, BETA)).to_have_attribute("aria-selected", "true")
    expect(page).to_have_url(re.compile(rf"/m/usage/sessions/claude/{SECOND}$"))
    # `w` closes the session tab shown; with none left, Sessions shows.
    page.keyboard.press("w")
    expect(panel.get_by_role("tab")).to_have_count(5)
    expect(tab(panel, "Sessions")).to_have_attribute("aria-selected", "true")


def test_a_row_of_sessions_opens_its_tab_and_back_returns_to_sessions(page):
    panel = open_page(page, "sessions")
    panel.locator(f'[data-part=sessions-tab] tr[data-row="claude/{FIRST}"]').get_by_role("link").click()
    expect(page).to_have_url(re.compile(rf"/m/usage/sessions/claude/{FIRST}$"))
    expect(session_tab(panel, ALPHA)).to_have_attribute("aria-selected", "true")
    page.go_back()
    expect(page).to_have_url(re.compile(r"/m/usage/sessions$"))
    expect(tab(panel, "Sessions")).to_have_attribute("aria-selected", "true")
    # The session's tab stays open for the document's life.
    expect(session_tab(panel, ALPHA)).to_have_attribute("aria-selected", "false")


def test_compare_with_puts_two_open_sessions_side_by_side(page):
    panel = open_page(page, f"sessions/claude/{SECOND}")
    expect(session_tab(panel, BETA)).to_have_attribute("aria-selected", "true")
    # A new document would hold no tab but its address's, so the second opens from
    # `+ Open…`.
    panel.get_by_role("button", name="+ Open…").click()
    panel.locator("[data-part=finder]").get_by_role("button", name=ALPHA).click()
    expect(session_tab(panel, ALPHA)).to_have_attribute("aria-selected", "true")
    panel.locator("[data-part=session-tab]").get_by_role("button", name="Compare with…").click()
    panel.locator("[data-part=compare-pick]").get_by_role("button", name=BETA).click()
    expect(page).to_have_url(re.compile(rf"/m/usage/compare/claude/{FIRST}/claude/{SECOND}$"))
    expect(view_of(panel)).to_have_attribute("data-tab", "compare")
    expect(panel.locator("[data-part=compare] [data-side]")).to_have_count(2)


def test_back_and_forward_walk_the_tabs_and_a_working_adds_no_entry(page):
    panel = open_page(page)
    head = panel.locator("[data-part=head]")
    expect(head).to_be_visible()
    tab(panel, "Windows").click()
    expect(page).to_have_url(re.compile(r"/m/usage/windows$"))
    tab(panel, "Prices").click()
    expect(page).to_have_url(re.compile(r"/m/usage/prices$"))
    page.go_back()
    expect(page).to_have_url(re.compile(r"/m/usage/windows$"))
    expect(tab(panel, "Windows")).to_have_attribute("aria-selected", "true")
    page.go_back()
    expect(page).to_have_url(re.compile(r"/m/usage/$"))
    expect(tab(panel, "Overview")).to_have_attribute("aria-selected", "true")
    page.go_forward()
    expect(page).to_have_url(re.compile(r"/m/usage/windows$"))
    expect(view_of(panel)).to_have_attribute("data-tab", "windows")
    # A window's working opens in place of the entry it is on.
    tab(panel, "Overview").click()
    expect(page).to_have_url(re.compile(r"/m/usage/$"))
    head.get_by_role("link", name="how this is worked out").click()
    expect(page).to_have_url(re.compile(r"/m/usage/limit/codex/codex/10080$"))
    expect(head.locator("[data-part=opened]")).to_be_visible()
    page.go_back()
    expect(page).to_have_url(re.compile(r"/m/usage/windows$"))
    expect(view_of(panel)).to_have_attribute("data-tab", "windows")


def test_an_address_the_page_does_not_have_shows_overview_and_says_so(page):
    panel = open_page(page, "session/nowhere")
    expect(view_of(panel)).to_have_attribute("data-tab", "overview")
    expect(lines_of(panel)).to_have_text(["There is no such view here."])
