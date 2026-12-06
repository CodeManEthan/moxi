"""The launcher's components in a browser, through a real shell that starts the launcher's
real page server: the contract check on the queue, the sessions block and the state
component; a command job on the queue; a red session in the error colour; the sessions
block's plain heading, and its empty line naming Home; a session's state followed through
a clear on Home's Launches list; and the sessions block alone at 360 px.

The shell runs with a fake `claude` first on its `PATH`, which prints a line and exits.
Every test seeds rows of its own in the shell's one launch log, so a test never counts on
the log being empty.
"""

from __future__ import annotations

import re
import sys

import pytest
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import queue_store

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="the fake harness is a script run by its #! line")]

#: A directory long enough to wrap at 360 px.
LONG_CWD = "/work/" + "/".join(["a-directory-with-a-long-name"] * 6)


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    return kit.Harness(tmp_path_factory.mktemp("fake-harness"))


@pytest.fixture(scope="module")
def ui_shell_options(harness):
    """The shell's options, given once the fake harness is first on `PATH`, so the shell,
    which copies `PATH` as it starts, hands it to its page servers."""
    with kit.first_on_path(harness.bin):
        yield {}


def red_session(shell, request_id: str) -> str:
    """A live launch whose last relaunch failed, as the `sessions` topic holds it once
    published; returns its session id."""
    sid = kit.seed(shell, request_id, live=True)
    kit.failed_run(shell, request_id)
    kit.published(shell, "sessions", kit.holding_session(sid, red=True))
    return sid


def seed_command(shell, job_id: str) -> None:
    """One waiting command job in the page server's isolated launch log."""
    with kit.launch_log(shell) as conn:
        job = queue_store.add(conn, job_id=job_id, by="ann", work="command",
                              harness="command", chain=job_id, notify="lead",
                              cwd="/work/page", brief="", settings={
                                  "command": True,
                                  "argv": [sys.executable, "command.py", "check"],
                                  "cwd": "/work/page", "one_per": "repo"})
        queue_store.add_event(conn, job, "notice", {"kind": "terminal", "text": "done"},
                              once_key=f"terminal:{job_id}")
        [notice] = queue_store.untold(conn, job.seq)
        queue_store.set_told(conn, notice.id, {
            "state": "incomplete", "resolved": False,
            "owner": {"name": "owner-a", "state": "error"},
            "copies": [{"name": "lead", "state": "live"}]})


# --- the contract ---------------------------------------------------------------------------

def test_command_jobs_show_as_command_on_the_queue(ui_shell, ui_page, ui_component_check):
    seed_command(ui_shell, "page-command")
    check = ui_component_check(ui_page, "launcher", "queue", keep=True)
    assert check.element == "moxi-launcher-queue"
    row = check.locator.locator('li[data-job="page-command"]')
    expect(row).to_have_attribute("data-harness", "command")
    expect(row.locator(".kind")).to_contain_text("command")
    expect(row.locator(".kind")).to_contain_text("command.py")
    expect(row.locator('[data-notice="terminal"]')).to_have_text(
        "terminal: owner owner-a error; copies lead live; unresolved")


def test_the_sessions_block_keeps_the_contract_and_shows_red_in_the_error_colour(
        ui_shell, ui_page, ui_component_check):
    sid = red_session(ui_shell, "red-block")
    # No accent: the block has no link.
    check = ui_component_check(ui_page, "launcher", "sessions", tokens=("text", "error"),
                               keep=True)
    assert check.element == "moxi-launcher-sessions"
    row = check.locator.locator(f'li[data-session="{sid}"]')
    expect(row).to_have_attribute("data-red", "true")
    expect(row).to_have_attribute("data-word", "failed")
    word = row.locator('[data-field="word"]')
    expect(word).to_have_text("failed")
    expect(row.locator('[data-field="head"]')).to_contain_text("the new session did not start")
    kit.assert_colour(word, "error")
    # The heading is plain text: the launcher has no page for it to go to.
    expect(check.locator.locator("h2")).to_have_text("Sessions")
    expect(check.locator.locator("h2 a")).to_have_count(0)


def test_with_nothing_running_the_sessions_block_names_homes_box(ui_shells, ui_contexts,
                                                                 ui_component_check):
    page = ui_contexts(ui_shells()).pages[0]
    check = ui_component_check(page, "launcher", "sessions", tokens=("text-dim",), keep=True)
    expect(check.locator.locator('[data-line="empty"]')).to_have_text(
        "No launched session is running. Start one from Home's box, or with "
        "moxi launcher run.")
    expect(check.locator.locator("a")).to_have_count(0)


def test_the_state_component_keeps_the_contract_and_shows_red_in_the_error_colour(
        ui_shell, ui_page, ui_component_check):
    sid = red_session(ui_shell, "red-state")
    check = ui_component_check(ui_page, "launcher", "state", {"session": sid}, keep=True)
    assert check.element == "moxi-launcher-state"
    assert any(f"/m/launcher/api/state?session={sid}" in url for url in check.requests)
    span = check.locator.locator("span.state")
    expect(span).to_have_attribute("data-red", "true")
    expect(span).to_have_attribute("data-word", "failed")
    expect(span).to_have_attribute("title", re.compile("the new session did not start"))
    kit.assert_colour(span, "error")


# --- a session's state through a clear --------------------------------------------------------

def test_a_live_session_given_a_new_id_by_a_clear_keeps_its_state_on_homes_launches(
        ui_shell, ui_page):
    sid = kit.seed(ui_shell, "cleared", live=True)
    kit.published(ui_shell, "sessions", kit.holding_session(sid, red=False))
    ui_page.goto("/m/ui/#launch-cleared")
    row = ui_page.locator('moxi-launcher-launches li[data-request="cleared"]')
    expect(row).to_have_attribute("data-open", "true")
    chip = row.locator("moxi-launcher-state span.state")
    expect(chip).to_have_attribute("data-state", "up")
    # A clear gives the session a new id; the launch row keeps the first, which the chip
    # was placed with, and the state comes under the new one.
    newer = kit.learned(ui_shell, "cleared")
    kit.published(ui_shell, "sessions", kit.holding_session(newer, red=False))
    kit.failed_run(ui_shell, "cleared")
    expect(chip).to_have_attribute("data-red", "true")
    expect(chip).to_have_attribute("data-state", "up")
    expect(chip).to_have_text("failed")


# --- 360 px ---------------------------------------------------------------------------------

def test_the_sessions_block_alone_fits_a_phone(ui_shell, ui_page, ui_width_check):
    sid = red_session(ui_shell, "narrow-live")
    kit.seed(ui_shell, "narrow-past", target="terminal", cwd=LONG_CWD)
    ui_page.goto("/m/ui/")
    ui_width_check(ui_page, module="launcher", name="sessions")
    block = ui_page.locator("moxi-launcher-sessions")
    session = block.locator(f'li[data-session="{sid}"]')
    expect(session).to_be_visible()
    expect(session).to_have_attribute("data-red", "true")
    expect(session.locator(".lines")).to_contain_text("recycle: on expiry off")
    expect(session.locator(".lines")).to_contain_text("keep warm: off")
