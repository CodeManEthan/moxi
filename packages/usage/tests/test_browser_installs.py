"""usage's page on a full install and on the small one, in a browser, through real shells
that start usage's real page server. The full shell holds every module of this
environment; the small one leaves out every module but ui and usage, so it has no turns,
launcher, cache, projects or Sessions page. Leaving a module out hides it from the shell
only, so what differs is what the page decides from the shell's list, and what the small
install's records hold: with no turns Claude reports no readings.

- Full: `Projects`, `Running now` on Sessions, Cache and To resume beside a session cache
  has a record of, and `Open in Sessions` on a session's tab.
- Small: `Folders`, and none of those; Codex's reading leads, and with no reading at all
  Overview leads with cost and no tab draws a meter.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time

import pytest
from moxi import modules
from playwright.sync_api import expect

from test_browser_frame import (FIRST, SESSIONS, build_index, open_page, run, seed,
                                seed_readings, tab)

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

#: The modules the small install keeps.
SMALL = {"ui", "usage"}

#: Codex's windows alone, as an install without turns reads them.
CODEX_ONLY = """
import time
from moxi_usage import readings
from moxi_usage.readings import Reading
now = time.time()
found = [
    Reading("codex", "codex", 10080, "secondary", 41.0, now + 3 * 86400, now - 60, "rollout", "thread-1"),
    Reading("codex", "codex", 300, "primary", 12.0, now + 7200, now - 60, "rollout", "thread-1"),
]
conn = readings.open_store()
try:
    readings.store(conn, found, now=now, days=7)
finally:
    conn.close()
"""


def left_out() -> list[str]:
    """Every installed module the small install leaves out."""
    return [found.name for found in modules.scan() if found.name not in SMALL]


def put_clock(shell, session: str) -> None:
    """Writes cache's clock record of a Claude session, warm, as cache's watcher does."""
    now = time.time()
    record = {"v": 1, "session": session, "harness": "claude", "pid": 4242, "kind": "warm",
              "last_request": now - 60, "ttl": 3600, "read_at": now, "seen_at": now,
              "code": None, "warn_before": 900, "stale_after": 3600}
    records_dir = shell.runtime_dir("cache") / "clock"
    records_dir.mkdir(parents=True, exist_ok=True)
    tmp = records_dir / f"{session}.tmp"
    tmp.write_text(json.dumps(record))
    os.replace(tmp, records_dir / f"{session}.json")


def install(ui_shells, leave_out: list[str], readings: str | None):
    shell = ui_shells(leave_out=leave_out)
    seed(shell, *SESSIONS)
    build_index(shell)
    if readings is not None:
        seed_readings(shell, readings)
    put_clock(shell, FIRST)
    return shell


@pytest.fixture(scope="module")
def full(ui_shells):
    return install(ui_shells, [], CODEX_ONLY)


@pytest.fixture(scope="module")
def small(ui_shells):
    return install(ui_shells, left_out(), CODEX_ONLY)


def sessions_tab(panel):
    return panel.locator("[data-part=sessions-tab]")


def header_of(panel):
    return sessions_tab(panel).locator("table[data-table=sessions-tab] thead th")


def test_the_small_install_leaves_out_each_module_a_piece_comes_from():
    assert {"turns", "launcher", "cache", "projects", "sessions"} <= set(left_out())
    assert not SMALL & set(left_out())


def test_the_full_install_draws_each_piece_its_modules_give(full, ui_contexts):
    panel = open_page(ui_contexts(full).pages[0], "sessions")
    expect(tab(panel, "Projects")).to_be_visible()
    expect(panel.get_by_role("tab", name="Folders")).to_have_count(0)
    chips = sessions_tab(panel).locator("[data-part=chips]")
    expect(chips.get_by_role("radio", name=re.compile(r"^Running now \d+$"))).to_be_visible()
    expect(header_of(panel).filter(has_text=re.compile(r"^Cache$"))).to_have_count(1)
    expect(header_of(panel).filter(has_text=re.compile(r"^To resume$"))).to_have_count(1)
    row = sessions_tab(panel).locator(f'tr[data-row="claude/{FIRST}"]')
    expect(row.locator("td[data-col=cache]")).to_have_text(re.compile(r"^warm for \d+ m more$"))
    row.get_by_role("link").click()
    acts = panel.locator("[data-part=session-tab]")
    expect(acts.get_by_role("link", name="Open in Sessions")).to_have_attribute(
        "href", f"/m/sessions/claude/{FIRST}")
    expect(acts.locator("[data-part=cache]")).to_have_text(re.compile(r"^Warm, cold in \d+ m\. "))


def test_the_small_install_draws_none_of_the_pieces_it_lacks(small, ui_contexts):
    page = ui_contexts(small).pages[0]
    asked = []
    page.on("request", lambda request: asked.append(request.url)
            if re.search(r"/m/(launcher|cache|projects|sessions)/", request.url) else None)
    panel = open_page(page, "sessions")
    expect(tab(panel, "Folders")).to_be_visible()
    expect(panel.get_by_role("tab", name="Projects")).to_have_count(0)
    chips = sessions_tab(panel).locator("[data-part=chips]")
    expect(chips.get_by_role("radio", name=re.compile(r"^Last 30 days \d+$"))).to_be_visible()
    expect(chips.get_by_role("radio", name=re.compile("^Running now"))).to_have_count(0)
    expect(sessions_tab(panel).locator(f'tr[data-row="claude/{FIRST}"]')).to_be_visible()
    expect(header_of(panel).filter(has_text=re.compile(r"^(Cache|To resume)$"))).to_have_count(0)
    expect(sessions_tab(panel).locator("select[data-filter=place]")).to_have_accessible_name("Folder")
    sessions_tab(panel).locator(f'tr[data-row="claude/{FIRST}"]').get_by_role("link").click()
    one = panel.locator("[data-part=session-tab]")
    expect(one.get_by_role("button", name="Compare with…")).to_be_visible()
    expect(one.get_by_role("link", name="Open in Sessions")).to_have_count(0)
    expect(one.locator("[data-part=cache]")).to_have_count(0)
    # Nothing says why, and nothing is asked of a module left out. The shell hides turns,
    # but its page server still finds it, so Claude's windows say they were not read, as
    # they would on an install with turns where no Claude session reported; without
    # turns their reason is one the page says nowhere (frame-model's unit tests).
    expect(panel.locator("[data-part=lines]")).not_to_contain_text(
        re.compile(r"launcher|cache|project|folder|sessions page|installed", re.IGNORECASE))
    assert asked == []


def test_on_the_small_install_codex_leads(small, ui_contexts):
    panel = open_page(ui_contexts(small).pages[0])
    head = panel.locator("[data-part=head]")
    expect(head).to_have_attribute("data-limit", "codex/codex/10080")
    expect(head).to_contain_text("of Codex's week")
    tab(panel, "Folders").click()
    expect(panel.locator("[data-part=meter]")).to_contain_text("Codex 59% left")


def test_with_no_reading_overview_leads_with_cost_and_no_tab_has_a_meter(ui_shells, ui_contexts):
    shell = install(ui_shells, left_out(), None)
    page = ui_contexts(shell).pages[0]
    panel = open_page(page)
    expect(panel.locator("[data-group=cost] [data-cost]")).to_have_count(3)
    expect(panel.locator("[data-part=head]")).to_have_count(0)
    expect(panel.locator("[data-part=band]")).to_have_count(0)
    for name in ("Windows", "Sessions", "Folders", "Prices"):
        tab(panel, name).click()
        expect(panel.locator("[data-part=view]")).to_have_attribute(
            "data-tab", "projects" if name == "Folders" else name.lower())
        expect(panel.locator("[data-part=meter]")).to_have_count(0)
