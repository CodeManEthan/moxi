"""`Resume` on an opened row and on its session page opens Home's box on that session.

The link is drawn only where launcher says it can resume the session: launcher's one
past-sessions entry for it (`/api/sessions?session=`) is there and resumable. A session
launcher never launched, a live one, and every session without launcher get no link, and
nothing stands in its place. A click opens the box on the session; nothing is sent to
`/api/resume`, which the box's own button does. The harness command line stays either way.
A stored copy of a cloud session draws `Open in Claude`, its claude.ai/code link, in that
place, and no command line.

The full install runs the real launcher, whose log holds no launch, so it can resume none
of the seeded sessions. Where a test needs one it can resume, the page's read of that
entry is answered in launcher's declared shape.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from moxi import modules
from playwright.sync_api import expect

from moxi_sessions import cloud
from moxi_sessions.testing import ClaudeTranscript, PiSession
from test_browser_list import env_of, in_zone, open_list, sid
from test_browser_opened import open_row

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]
with_launcher = pytest.mark.skipif(not any(found.name == "launcher" for found in modules.scan()),
                                   reason="moxi-launcher is not installed")

SID = sid(1)
CLOUD_KEY = "session_0123456789abcdefABCD"
CLOUD_SID = cloud.store_id(CLOUD_KEY)
PI_SID = "0190d000-0000-7000-8000-000000000001"
PANEL = "#moxi-panel > moxi-sessions-page"
RESUME = "/m/launcher/api/resume"
PAST = "**/m/launcher/api/sessions?session=*"
SMALL = ("sessions", "ui")


def seed(env: dict[str, str]) -> None:
    """One Claude Code session, started in a terminal, so the list has a row to open."""
    root = Path(env["CLAUDE_CONFIG_DIR"]) / "projects"
    transcript = ClaudeTranscript(root, session_id=SID, cwd="/work/proj-a", project="-work-proj-a",
                                  start=time.time() - 600)
    transcript.user("Find out why the deploy failed.", origin="human")
    transcript.assistant("Found it: the warmer starts first.")
    transcript.write()


def seed_cloud(env: dict[str, str]) -> None:
    """One stored copy of a cloud session, named in the cloud list."""
    copy = ClaudeTranscript(cloud.store_root(env), session_id=CLOUD_SID,
                            project=cloud.STORE_PROJECT, start=time.time() - 300)
    copy.user("Fix the flaky test.", origin="human")
    copy.assistant("Fixed it.")
    copy.write()
    entry = cloud.new_entry(CLOUD_KEY, "session", "hand", time.time() - 600)

    def put(doc: dict) -> None:
        doc["sessions"][cloud.HARNESS][CLOUD_KEY] = entry

    cloud.change(put, env)


def seed_pi(env: dict[str, str]) -> None:
    """One Pi session flat in the session folder the shell's environment sets, as Pi files
    it there, so Pi finds it by its id."""
    session = PiSession(env["PI_CODING_AGENT_SESSION_DIR"], session_id=PI_SID, cwd="/work/proj-pi",
                        start=time.time() - 300)
    session.path = Path(env["PI_CODING_AGENT_SESSION_DIR"]) / session.path.name
    session.user("Rename the flag.")
    session.assistant("Renamed it.")
    session.write()


def past(**fields) -> dict:
    """Launcher's answer for `SID`: its one past-sessions entry, a slot launch that ended."""
    entry = {"request_id": "r-1", "created_at": "2026-11-08T09:00:00+00:00", "harness": "claude",
             "target": "slot", "slot": "3", "cwd": "/work/proj-a", "project_key": None, "actor": "ann",
             "identity": None, "state": "started", "session_id": SID, "live": False, "resumable": True,
             "why": None, "hint": None, "unread": None, "held_by": None, "resume_of": None,
             "relaunch_of": None, "parked": None, **fields}
    return {"state": "up", "detail": None, "sessions": [entry]}


def posts_of(page) -> list[str]:
    """The resume posts the page makes from here on."""
    found: list[str] = []
    page.on("request", lambda request: found.append(request.url)
            if request.method == "POST" and request.url.endswith(RESUME) else None)
    return found


def asked(page, action, session: str = SID):
    """Runs `action` and waits for launcher's answer about `session` it makes the page ask."""
    with page.expect_response(lambda response: f"/m/launcher/api/sessions?session={session}" in response.url):
        action()


def opened_box(page, posts: list[str]) -> None:
    """Home's box is open on this session, ready to resume it, and nothing has been sent."""
    expect(page).to_have_url(f"/m/ui/box/resume/{SID}")
    expect(page.locator("#moxi-pages-button")).to_contain_text("Home")
    piece = page.locator("moxi-launcher-prompt")
    expect(piece.locator("[data-box=resume]")).to_be_visible()
    expect(piece.locator("textarea")).to_have_value("")
    expect(piece.locator(".go")).to_have_text("Resume in slot 3")
    expect(piece.locator(".go")).to_be_enabled()
    assert posts == []


def session_head(page, harness: str = "claude", session: str = SID):
    """The session page's header, once launcher has answered about its session."""
    asked(page, lambda: page.goto(f"/m/sessions/{harness}/{session}"), session)
    return page.locator(PANEL).locator('[data-part="head"]')


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory) -> dict:
    base = tmp_path_factory.mktemp("resume-full")
    options = env_of(base)
    return {"env": {**options["env"], "PI_CODING_AGENT_SESSION_DIR": str(base / "pi-sessions")}}


@pytest.fixture(scope="module")
def seeded(ui_shell) -> None:
    # Times are shown in the zone the shell's time setting names.
    in_zone(ui_shell)
    seed(ui_shell.env)
    seed_pi(ui_shell.env)


@pytest.fixture(scope="module")
def small_shell(ui_shells, tmp_path_factory):
    """A shell that holds ui and sessions and nothing else."""
    leave_out = [found.name for found in modules.scan() if found.name not in SMALL]
    shell = ui_shells(leave_out=leave_out, **env_of(tmp_path_factory.mktemp("resume-small")))
    in_zone(shell)
    seed(shell.env)
    seed_cloud(shell.env)
    return shell


@with_launcher
def test_a_session_launcher_never_launched_draws_no_resume(seeded, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    view = open_list(page)
    detail = None

    def open_it() -> None:
        nonlocal detail
        _, detail = open_row(view, "claude", SID)

    asked(page, open_it)
    expect(detail.locator('[data-line="resume"] code')).to_have_text(f"claude --resume {SID}")
    expect(detail.locator('[data-line="resume"] .k')).to_have_text("Resume")
    expect(detail.locator(".foot > *")).to_have_text(["Open", "Copy id"])
    expect(detail.locator('[data-action="box"]')).to_have_count(0)

    head = session_head(page)
    expect(head.get_by_role("button", name="Refresh", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name="Resume", exact=True)).to_have_count(0)
    ui_times.check(page)


@with_launcher
def test_a_pi_session_shows_its_resume_command_and_no_resume_link(seeded, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    view = open_list(page)
    detail = None

    def open_it() -> None:
        nonlocal detail
        _, detail = open_row(view, "pi", PI_SID)

    asked(page, open_it, PI_SID)
    expect(detail.locator('[data-line="resume"] code')).to_have_text(f"pi --session {PI_SID}")
    expect(detail.locator('[data-line="resume"] .k')).to_have_text("Resume")
    expect(detail.locator(".foot > *")).to_have_text(["Open", "Copy id"])
    expect(detail.locator('[data-action="box"]')).to_have_count(0)
    expect(page.get_by_role("link", name="Resume", exact=True)).to_have_count(0)

    head = session_head(page, "pi", PI_SID)
    expect(head.get_by_role("button", name="Refresh", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name="Resume", exact=True)).to_have_count(0)
    ui_times.check(page)


@with_launcher
def test_a_live_session_draws_no_resume(seeded, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    page.route(PAST, lambda route: route.fulfill(json=past(live=True, resumable=False, why="it is live")))
    view = open_list(page)
    detail = None

    def open_it() -> None:
        nonlocal detail
        _, detail = open_row(view, "claude", SID)

    asked(page, open_it)
    expect(detail.locator(".foot > *")).to_have_text(["Open", "Copy id"])
    head = session_head(page)
    expect(head.get_by_role("button", name="Refresh", exact=True)).to_be_visible()
    ui_times.check(page)


@with_launcher
def test_a_session_launcher_can_resume_links_the_box_from_the_row_and_the_transcript(seeded, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    page.route(PAST, lambda route: route.fulfill(json=past()))
    posts = posts_of(page)
    view = open_list(page)
    _, detail = open_row(view, "claude", SID)
    expect(detail.locator('[data-line="resume"] code')).to_have_text(f"claude --resume {SID}")
    # The command line reads apart from the link beside it.
    expect(detail.locator('[data-line="resume"] .k')).to_have_text("Resume command")
    link = detail.get_by_role("link", name="Resume", exact=True)
    expect(link).to_have_attribute("href", f"/m/ui/box/resume/{SID}")
    expect(detail.locator(".foot > *")).to_have_text(["Resume", "Open", "Copy id"])
    link.click()
    opened_box(page, posts)

    head = session_head(page)
    expect(head.get_by_role("button", name="Refresh", exact=True)).to_be_visible()
    link = head.get_by_role("link", name="Resume", exact=True)
    expect(link).to_have_attribute("href", f"/m/ui/box/resume/{SID}")
    link.click()
    opened_box(page, posts)
    ui_times.check(page)


def test_without_launcher_neither_place_draws_resume(small_shell, ui_contexts, ui_times):
    page = ui_times.context(small_shell).pages[0]
    view = open_list(page)
    _, detail = open_row(view, "claude", SID)
    expect(detail.locator('[data-line="resume"] code')).to_have_text(f"claude --resume {SID}")
    expect(detail.locator(".foot > *")).to_have_text(["Open", "Copy id"])
    expect(detail.locator('[data-action="box"]')).to_have_count(0)
    expect(page.get_by_role("link", name="Resume", exact=True)).to_have_count(0)

    page.goto(f"/m/sessions/claude/{SID}")
    head = page.locator(PANEL).locator('[data-part="head"]')
    expect(head.get_by_role("button", name="Refresh", exact=True)).to_be_visible()
    expect(head.locator('[data-action="box"]')).to_have_count(0)
    expect(page.get_by_role("link", name="Resume", exact=True)).to_have_count(0)
    expect(page.locator("moxi-launcher-prompt")).to_have_count(0)
    ui_times.check(page)


def test_a_stored_cloud_copy_links_open_in_claude_in_place_of_resume(small_shell, ui_contexts,
                                                                       ui_times):
    page = ui_times.context(small_shell).pages[0]
    view = open_list(page)
    row, detail = open_row(view, "claude", CLOUD_SID)
    expect(row).to_contain_text("cloud")
    expect(detail.locator(".foot > *")).to_have_text(["Open in Claude", "Open", "Copy id"])
    link = detail.get_by_role("link", name="Open in Claude", exact=True)
    expect(link).to_have_attribute("href", cloud.link(CLOUD_KEY))
    expect(link).to_have_attribute("target", "_blank")
    expect(detail.locator('[data-line="resume"]')).to_have_count(0)
    expect(detail.locator('[data-action="box"]')).to_have_count(0)
    ui_times.check(page)
