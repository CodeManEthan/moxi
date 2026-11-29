"""`Resume` on an opened row and on its transcript opens Home's box on that session.

With launcher installed the link is there, and a click opens the box on the session.
Nothing is sent to `/api/resume`: the box's own button does that. Without launcher the
link is absent and nothing stands in its place. The harness command line stays either way.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from moxi import modules
from playwright.sync_api import expect

from moxi_sessions.testing import ClaudeTranscript
from test_browser_list import env_of, open_list, sid
from test_browser_opened import open_row

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

SID = sid(1)
PANEL = "#moxi-panel > moxi-sessions-page"
RESUME = "/m/launcher/api/resume"
SMALL = ("sessions", "ui")


def seed(env: dict[str, str]) -> None:
    """One Claude Code session, started in a terminal, so the list has a row to open."""
    root = Path(env["CLAUDE_CONFIG_DIR"]) / "projects"
    transcript = ClaudeTranscript(root, session_id=SID, cwd="/work/proj-a", project="-work-proj-a",
                                  start=time.time() - 600)
    transcript.user("Find out why the deploy failed.", origin="human")
    transcript.assistant("Found it: the warmer starts first.")
    transcript.write()


def posts_of(page) -> list[str]:
    """The resume posts the page makes from here on."""
    found: list[str] = []
    page.on("request", lambda request: found.append(request.url)
            if request.method == "POST" and request.url.endswith(RESUME) else None)
    return found


def opened_box(page, posts: list[str]) -> None:
    """Home's box is open on this session, and nothing has been resumed."""
    expect(page).to_have_url(f"/m/ui/box/resume/{SID}")
    expect(page.locator("#moxi-pages-button")).to_contain_text("Home")
    piece = page.locator("moxi-launcher-prompt")
    expect(piece.locator("[data-box=resume]")).to_be_visible()
    expect(piece.locator("textarea")).to_have_value("")
    expect(piece.locator('[data-line="resume"]')).to_have_text("Nothing to resume")
    expect(piece.locator(".go")).to_be_disabled()
    assert posts == []


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory) -> dict:
    return env_of(tmp_path_factory.mktemp("resume-full"))


@pytest.fixture(scope="module")
def seeded(ui_shell) -> None:
    seed(ui_shell.env)


@pytest.fixture(scope="module")
def small_shell(ui_shells, tmp_path_factory):
    """A shell that holds ui and sessions and nothing else."""
    leave_out = [found.name for found in modules.scan() if found.name not in SMALL]
    shell = ui_shells(leave_out=leave_out, **env_of(tmp_path_factory.mktemp("resume-small")))
    seed(shell.env)
    return shell


def test_resume_on_the_opened_row_and_the_transcript_opens_the_box(seeded, ui_page):
    posts = posts_of(ui_page)
    view = open_list(ui_page)
    _, detail = open_row(view, "claude", SID)
    expect(detail.locator('[data-line="resume"] code')).to_have_text(f"claude --resume {SID}")
    link = detail.get_by_role("link", name="Resume", exact=True)
    expect(link).to_have_attribute("href", f"/m/ui/box/resume/{SID}")
    link.click()
    opened_box(ui_page, posts)

    ui_page.goto(f"/m/sessions/claude/{SID}")
    panel = ui_page.locator(PANEL)
    head = panel.locator('[data-part="head"]')
    expect(head.locator(".acts > *")).to_have_text(["Resume", "Refresh"])
    link = head.get_by_role("link", name="Resume", exact=True)
    expect(link).to_have_attribute("href", f"/m/ui/box/resume/{SID}")
    link.click()
    opened_box(ui_page, posts)


def test_without_launcher_neither_place_draws_resume(small_shell, ui_contexts):
    page = ui_contexts(small_shell).pages[0]
    view = open_list(page)
    _, detail = open_row(view, "claude", SID)
    expect(detail.locator('[data-line="resume"] code')).to_have_text(f"claude --resume {SID}")
    expect(detail.locator(".foot > *")).to_have_text(["Read the transcript", "Copy id"])
    expect(detail.locator('[data-action="box"]')).to_have_count(0)
    expect(page.get_by_role("link", name="Resume", exact=True)).to_have_count(0)

    page.goto(f"/m/sessions/claude/{SID}")
    head = page.locator(PANEL).locator('[data-part="head"]')
    expect(head.locator(".acts > *")).to_have_text(["Refresh"])
    expect(head.locator('[data-action="box"]')).to_have_count(0)
    expect(page.get_by_role("link", name="Resume", exact=True)).to_have_count(0)
    expect(page.locator("moxi-launcher-prompt")).to_have_count(0)
