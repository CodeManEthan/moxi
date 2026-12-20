"""The states of usage's page in a browser, each on a shell of its own that starts usage's
real page server: no index, and one an older usage wrote, giving the command to copy; an
index with no request, saying what usage reads and offering a pass that brings sessions in;
an index whose last pass could not read a harness, said in the band with `Read again` while
the limits stay current and a window filling early moves into Overview; a pass running,
said on the status line in the act's place; and an index older than its newest session
read while a pass holds its lock, which the page draws as it stands, waiting on no pass.

Each test writes what it needs in its shell's own environment, as `test_browser_frame.py`
does, so the tests hold under pytest-xdist in any order.
"""

from __future__ import annotations

import re
import subprocess
import sys
import time

import pytest
from playwright.sync_api import expect

from tab_shells import build_index, run, seed_plain, seed_readings
from test_browser_frame import (DAY, FIRST, HOLD, LATER, READINGS, SESSIONS, TIME,
                                WHAT_USAGE_DOES, band_of, open_page, status_of, tab)

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

#: Lowers the index's schema version by one, as if an older usage had written it.
OLDER = """
import sqlite3
from moxi_usage import store
conn = sqlite3.connect(store.index_path())
conn.execute(f"PRAGMA user_version = {store.INDEX_VERSION - 1}")
conn.commit()
conn.close()
"""

#: Puts a file where Codex's sessions folder belongs, so a pass cannot list it.
NOT_A_DIR = """
from pathlib import Path
from moxi_sessions import api as sessions
root = Path(sessions.root("codex"))
root.parent.mkdir(parents=True, exist_ok=True)
root.write_text("")
"""


@pytest.fixture
def own_shell(ui_shells, ui_shell_options, ui_contexts):
    """A shell of the test's own, with nothing written yet, and a signed-in page on it."""
    shell = ui_shells(**ui_shell_options)
    return shell, ui_contexts(shell).pages[0]


@pytest.fixture
def own_times_shell(ui_shells, ui_shell_options, ui_contexts, ui_times):
    """`own_shell` in one of ui's time arrangements (`ui_times`)."""
    shell = ui_shells(**ui_shell_options)
    return shell, ui_times.context(shell).pages[0]


def expect_overview_alone(panel) -> None:
    """While nothing is counted the strip holds Overview alone, with no `+ Open…`, no
    meter and no status line."""
    tabs = panel.get_by_role("tab")
    expect(tabs).to_have_count(1)
    expect(tabs).to_have_accessible_name("Overview")
    expect(panel.get_by_role("button", name="+ Open…")).to_have_count(0)
    expect(panel.locator("[data-part=meter]")).to_have_count(0)
    expect(status_of(panel)).to_have_count(0)


@pytest.mark.parametrize("older", [False, True], ids=["no-index", "older-index"])
def test_with_no_index_this_usage_reads_overview_gives_the_command(own_shell, older):
    shell, page = own_shell
    if older:
        seed_plain(shell, SESSIONS[0])
        build_index(shell)
        run(shell, sys.executable, "-c", OLDER)
    seed_readings(shell, READINGS)
    panel = open_page(page)
    block = panel.locator("[data-part=nothing]")
    expect(block).to_have_attribute("data-state", "none")
    expect(block.locator(".quietline")).to_have_text("Nothing counted yet")
    expect(block.locator(".first p").first).to_have_text(WHAT_USAGE_DOES)
    expect(block.locator("code")).to_have_text("moxi usage index")
    expect(block.get_by_role("button", name="Copy")).to_be_visible()
    expect_overview_alone(panel)
    # The limits still lead, current; no pass is offered.
    expect(panel.locator('[data-group=limits][data-harness=codex]')).to_be_visible()
    expect(panel.get_by_role("button", name=re.compile("Read"))).to_have_count(0)
    expect(band_of(panel)).to_have_attribute("data-kind", "fill")


def test_an_index_with_no_request_says_what_usage_reads_and_reads_sessions_now(
        own_times_shell, ui_times):
    shell, page = own_times_shell
    build_index(shell)
    panel = open_page(page)
    block = panel.locator("[data-part=nothing]")
    expect(block).to_have_attribute("data-state", "empty")
    expect(block.locator(".quietline")).to_have_text("Usage hasn't read any sessions yet")
    expect(block.locator(".first p").first).to_have_text(re.compile(
        rf"^It reads the sessions Claude(, \w+)* and \w+ keep on this machine\. "
        rf"It found no sessions when it last looked, {DAY}at {TIME}\.$"))
    expect(block.locator("code")).to_have_count(0)
    expect_overview_alone(panel)
    seed_plain(shell, SESSIONS[0])
    block.get_by_role("button", name="Read sessions now").click()
    expect(block).to_have_count(0)
    expect(panel.get_by_role("tab")).to_have_count(5)
    expect(status_of(panel).locator(".last")).to_have_text(
        re.compile(rf"^Sessions read (?:today|yesterday) {TIME}, 1 file$"))
    ui_times.check(page.locator("#moxi-panel"))


def test_a_harness_the_pass_could_not_read_is_said_in_the_band_with_read_again(
        own_times_shell, ui_times):
    shell, page = own_times_shell
    seed_plain(shell, *SESSIONS)
    run(shell, sys.executable, "-c", NOT_A_DIR)
    build_index(shell)
    seed_readings(shell, READINGS)
    panel = open_page(page)
    band = band_of(panel)
    expect(band).to_have_attribute("data-kind", "index")
    expect(band).to_have_attribute("role", "alert")
    expect(band.locator("b")).to_have_text(re.compile(
        r"^Codex not read: \w+, sessions root is not a directory \(unmounted\?\)\.$"))
    expect(band).to_contain_text("The plan limits are still current.")
    expect(band.get_by_role("button", name="Read again")).to_be_visible()
    # The band holds one line, so the window filling early is said in Overview under the
    # head.
    fill = panel.locator("[data-part=view] [data-part=fill]")
    expect(fill.locator("b")).to_have_text(re.compile(rf"^Codex's 5-hour fills {DAY}at {TIME}$"))
    # What was read stays, counted on the status line.
    expect(panel.locator("[data-part=head]")).to_be_visible()
    expect(status_of(panel).locator(".last")).to_have_text(
        re.compile(rf"^Sessions read (?:today|yesterday) {TIME}, 2 files$"))
    tab(panel, "Sessions").click()
    expect(band.locator("b")).to_have_text(re.compile(r"^Codex not read: "))
    ui_times.check(page.locator("#moxi-panel"))


def test_while_a_pass_runs_the_status_line_says_so_in_the_acts_place(own_times_shell, ui_times):
    shell, page = own_times_shell
    seed_plain(shell, SESSIONS[0])
    build_index(shell)
    seed_plain(shell, {"session": LATER, "project": "proj-b", "hours_ago": 1})
    panel = open_page(page)
    status = status_of(panel)
    expect(status).to_have_attribute("data-state", "up")
    holder = subprocess.Popen([sys.executable, "-c", HOLD], env=shell.env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        status.get_by_role("button", name="Read new sessions").click()
        # The pass waits on the held lock, as it would on a pass in another process.
        expect(status).to_have_attribute("data-state", "running")
        expect(status.locator(".last")).to_have_text("Reading new sessions…")
        expect(panel.get_by_role("button", name="Read new sessions")).to_have_count(0)
    finally:
        holder.stdin.close()
        holder.wait(timeout=30)
    expect(status).to_have_attribute("data-state", "up", timeout=30_000)
    expect(status.locator(".last")).to_have_text(
        re.compile(rf"^Sessions read (?:today|yesterday) {TIME}, 2 files$"))
    expect(status.get_by_role("button", name="Read new sessions")).to_be_visible()
    ui_times.check(page.locator("#moxi-panel"))


def test_a_stale_index_is_read_as_it_stands_while_a_pass_holds_its_lock(own_shell):
    shell, page = own_shell
    seed_plain(shell, SESSIONS[0])
    build_index(shell)
    seed_plain(shell, {"session": LATER, "project": "proj-b", "hours_ago": 1})
    holder = subprocess.Popen([sys.executable, "-c", HOLD], env=shell.env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        no_wait = subprocess.run([sys.executable, "-m", "moxi", "usage", "index", "--no-wait"],
                                 env=shell.env, capture_output=True, text=True, timeout=60)
        assert no_wait.returncode == 75, no_wait.stderr     # the lock a pass takes is held
        http = shell.session()
        assert http.get("/m/usage/api/status")[0] == 200     # starts the page server
        started = time.monotonic()
        status, body = http.get("/m/usage/api/sessions")
        took = time.monotonic() - started
        # A read that ran a pass first would wait on the held lock for 30 s.
        assert status == 200 and took < 5, (status, took)
        assert [row["session_id"] for row in body["rows"]] == [FIRST]
        assert body["index"]["passed"] is False
        panel = open_page(page, "sessions")
        expect(panel.locator("[data-part=sessions-tab] tbody tr[data-row]")).to_have_count(1)
        expect(panel.locator(f'[data-part=sessions-tab] tr[data-row="claude/{FIRST}"]')).to_be_visible()
    finally:
        holder.stdin.close()
        holder.wait(timeout=30)
