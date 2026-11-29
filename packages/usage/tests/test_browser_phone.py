"""Usage's page at a phone's width, 390 px, on every tab, through a real shell over seeded
stores: no tab scrolls the page sideways or reaches past its right edge; the five fixed
tabs stay in the strip and each opens from it; the leading window's meter takes a line
under the strip (and sits at the strip's right end on a wide page); Sessions drops the
columns a phone has no room for and keeps each row's session and cost; Overview and a
session's tab stack their parts.

The transcripts and the readings are written, and the index built with `python -m moxi
usage index`, in the shell's own environment, so they sit under the shell's home where its
page servers read them. Every test reads the one module shell and changes nothing in it.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

import pytest
from moxi_ui.testing.browser import settled
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

PHONE = {"width": 390, "height": 844}
WIDE = {"width": 1280, "height": 900}
MODEL = "claude-sonnet-4-5"
FIRST = "0190b000-0000-7000-8000-0000000000a1"
SECOND = "0190b000-0000-7000-8000-0000000000a2"
#: Two sessions of three requests each, in two projects, both inside the last seven days.
SESSIONS = [
    {"session": FIRST, "project": "proj-a", "hours_ago": 30},
    {"session": SECOND, "project": "proj-b", "hours_ago": 54},
]
#: The strip's fixed tabs, in order.
FIXED = ["Overview", "Windows", "Sessions", "Projects", "Prices"]

#: Writes Claude transcripts under the harness root of the environment it runs in: each
#: entry of the JSON list in argv[1] is one session of three requests.
SEED = """
import json, sys, time
from pathlib import Path
from moxi_sessions import api as sessions
T = sessions.testing
now = time.time()
for spec in json.loads(sys.argv[1]):
    t = T.ClaudeTranscript(Path(sessions.root("claude")), session_id=spec["session"],
                           project="-work-" + spec["project"],
                           cwd="/work/" + spec["project"],
                           start=now - spec["hours_ago"] * 3600)
    for m in range(3):
        t.user("Fix the failing test.")
        t.assistant("Done.", usage=T.usage(input_tokens=200, output=1000 + m * 500),
                    request_id=f"req_{spec['session'][-2:]}{m}", model=sys.argv[2])
    t.write()
"""

#: Stores plan readings where the environment it runs in keeps them: Codex's 5-hour window
#: rises a percent a minute to 79% and fills before it resets, and its weekly window,
#: read a minute ago, leads; Claude's 5-hour window has one reading.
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
]
conn = readings.open_store()
try:
    readings.store(conn, found, now=now, days=7)
finally:
    conn.close()
"""

#: Each address, by a short name, and the tab it opens: every tab, the plan window's
#: working, and the older addresses.
ROUTES = {
    "overview": ("", "overview"),
    "limit": ("limit/codex/codex/300", "overview"),
    "kinds": ("kinds", "overview"),
    "windows": ("windows", "windows"),
    "sessions": ("sessions", "sessions"),
    "projects": ("projects", "projects"),
    "prices": ("prices", "prices"),
    "models": ("models", "prices"),
    "session": (f"sessions/claude/{FIRST}", f"session:claude/{FIRST}"),
    "compare": (f"compare/claude/{FIRST}/claude/{SECOND}", "compare"),
}


def run(shell, *argv: str) -> str:
    done = subprocess.run(list(argv), env=shell.env, capture_output=True, text=True,
                          timeout=120)
    if done.returncode != 0:
        raise AssertionError(f"{argv} failed ({done.returncode}):\n{done.stdout}{done.stderr}")
    return done.stdout


def seed_shell(shell) -> None:
    """Two sessions indexed and the plan readings stored, in `shell`'s environment."""
    run(shell, sys.executable, "-c", SEED, json.dumps(SESSIONS), MODEL)
    run(shell, sys.executable, "-m", "moxi", "usage", "index")
    run(shell, sys.executable, "-c", READINGS)


@pytest.fixture(scope="module")
def seeded(ui_shells, ui_shell_options):
    """A shell of the module's own: two sessions indexed, and the plan readings stored."""
    shell = ui_shells(**ui_shell_options)
    seed_shell(shell)
    return shell


@pytest.fixture
def phone(seeded, ui_contexts):
    return ui_contexts(seeded, viewport=PHONE).pages[0]


@pytest.fixture
def wide(seeded, ui_contexts):
    return ui_contexts(seeded, viewport=WIDE).pages[0]


def open_tab(page, route: str, tab: str):
    """The page at `route`, once `tab`'s view is drawn and no read that lays it out is out.
    The first opens the page; once it is open, the shell moves it to the address in place,
    as a link in the page does, so its reads and topics carry over."""
    panel = page.locator("#moxi-panel > moxi-usage-page")
    if "/m/usage/" in page.url:
        page.evaluate("async (route) => (await import('/m/ui/client.js')).navigate('usage', route)", route)
    else:
        page.goto(f"/m/usage/{route}")
    expect(panel.locator("[data-part=view]")).to_have_attribute("data-tab", tab)
    settled(page)
    return panel


def box(locator) -> dict:
    found = locator.bounding_box()
    assert found is not None, f"{locator} has no box"
    return found


# --- every tab -----------------------------------------------------------------------------

def test_every_tab_fits_a_phone(phone, ui_width_check):
    for name, (route, tab) in ROUTES.items():
        try:
            fits_a_phone(phone, ui_width_check, route, tab)
        except AssertionError as exc:
            raise AssertionError(f"at the address {name!r} ({route!r}): {exc}") from exc


def fits_a_phone(page, ui_width_check, route: str, tab: str) -> None:
    panel = open_tab(page, route, tab)
    strip = panel.locator("moxi-ui-tabs")
    # The five fixed tabs are all in the strip, which scrolls inside the page's width.
    for fixed in FIXED:
        expect(strip.get_by_role("tab", name=fixed, exact=True)).to_have_count(1)
    edge = box(strip)
    assert edge["x"] >= 0 and edge["x"] + edge["width"] <= PHONE["width"] + 0.5, edge
    # On every tab but Overview the meter takes its own line under the strip.
    meter = panel.locator("[data-part=meter]")
    if tab == "overview":
        expect(meter).to_have_count(0)
    else:
        expect(meter).to_have_count(1)
        expect(meter).not_to_have_attribute("slot", "end")
        drawn = box(meter)
        assert drawn["y"] >= edge["y"] + edge["height"] - 0.5, (drawn, edge)
        assert drawn["x"] + drawn["width"] <= PHONE["width"] + 0.5, drawn
        expect(meter).to_contain_text(re.compile(r"Codex \d+% left"))
    ui_width_check(page, width=PHONE["width"], height=PHONE["height"])


def test_each_fixed_tab_opens_from_the_strip_on_a_phone(phone, ui_width_check):
    panel = open_tab(phone, "prices", "prices")
    strip = panel.locator("moxi-ui-tabs")
    for name in FIXED:
        tab = strip.get_by_role("tab", name=name, exact=True)
        tab.click()
        expect(tab).to_have_attribute("aria-selected", "true")
        # The strip scrolled the tab it opened into sight, inside the page's width.
        drawn = box(tab)
        assert drawn["x"] >= -0.5 and drawn["x"] + drawn["width"] <= PHONE["width"] + 0.5, (name, drawn)
        settled(phone)
        ui_width_check(phone, width=PHONE["width"], height=PHONE["height"])


def test_the_meter_sits_at_the_strip_end_on_a_wide_page(wide):
    panel = open_tab(wide, "windows", "windows")
    meter = panel.locator("[data-part=meter]")
    expect(meter).to_have_attribute("slot", "end")
    strip, drawn = box(panel.locator("moxi-ui-tabs")), box(meter)
    assert strip["y"] <= drawn["y"] and drawn["y"] + drawn["height"] <= strip["y"] + strip["height"] + 0.5
    # It is the strip's last thing, at its right end, after the fixed tabs.
    last = box(panel.get_by_role("tab", name="Prices", exact=True))
    assert drawn["x"] >= last["x"] + last["width"], (drawn, last)


# --- Sessions ------------------------------------------------------------------------------

#: The columns Sessions drops at a phone's width, and those it keeps.
DROPPED = ["started", "active", "requests", "output"]
KEPT = ["session", "project", "context", "cost"]


def test_sessions_drops_columns_on_a_phone_and_keeps_each_session_and_its_cost(phone):
    panel = open_tab(phone, "sessions", "sessions")
    table = panel.locator("[data-table=sessions-tab]")
    expect(table.locator("tbody tr")).to_have_count(2)
    for key in DROPPED:
        expect(table.locator(f"thead th[data-col={key}]")).to_be_hidden()
    for key in KEPT:
        expect(table.locator(f"thead th[data-col={key}]")).to_be_visible()
    for row in table.locator("tbody tr").all():
        for key in ("session", "cost"):
            cell = row.locator(f"td[data-col={key}]")
            expect(cell).to_be_visible()
            drawn = box(cell)
            assert drawn["x"] >= 0 and drawn["x"] + drawn["width"] <= PHONE["width"] + 0.5, (key, drawn)
        expect(row.locator("td[data-col=session] a")).to_have_text(re.compile(r"^proj-[ab]"))
        expect(row.locator("td[data-col=cost]")).to_have_text(re.compile(r"\$\d"))
    # The table needs no sideways scroll of its own.
    scroll = table.locator("xpath=..")
    assert scroll.evaluate("el => el.scrollWidth <= el.clientWidth"), "the table scrolls sideways"


def test_sessions_keeps_every_column_on_a_wide_page(wide):
    panel = open_tab(wide, "sessions", "sessions")
    table = panel.locator("[data-table=sessions-tab]")
    for key in DROPPED + KEPT:
        expect(table.locator(f"thead th[data-col={key}]")).to_be_visible()


# --- stacking ------------------------------------------------------------------------------

def test_overview_stacks_its_parts_in_order_on_a_phone(phone):
    panel = open_tab(phone, "", "overview")
    # The head's figure, the curve and its pace, the other windows' lines, the cost, the
    # history: each under the one before it, none beside another.
    parts = ["left", "curve", "pace", "others", "cost-figure", "history-top"]
    for part in parts:
        expect(panel.locator(f"[data-part={part}]")).to_be_visible()
    boxes = [box(panel.locator(f"[data-part={part}]")) for part in parts]
    for (above, upper), (below, lower) in zip(zip(parts, boxes), zip(parts[1:], boxes[1:])):
        assert lower["y"] >= upper["y"] + upper["height"] - 0.5, (above, upper, below, lower)


def test_a_session_tab_stacks_its_head_on_a_phone(phone, ui_width_check):
    panel = open_tab(phone, f"sessions/claude/{FIRST}", f"session:claude/{FIRST}")
    name = box(panel.locator("[data-part=session-name]"))
    cost = box(panel.locator("[data-part=session-cost]"))
    compare = box(panel.locator("[data-act=compare-with]"))
    # The cost under the name, and the buttons under the cost, all from the left edge.
    assert cost["y"] >= name["y"] + name["height"] - 0.5, (name, cost)
    assert compare["y"] >= cost["y"] + cost["height"] - 0.5, (cost, compare)
    assert abs(cost["x"] - name["x"]) <= 1, (name, cost)
    ui_width_check(phone, width=PHONE["width"], height=PHONE["height"])
