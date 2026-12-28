"""The list's Upload panel, in a browser, through a real shell that starts sessions' real
page server: at the desk the filter line has `Upload`, its panel names the formats, and
one pick (a folder, or a file) is one run that the page server's own child reads, the
panel showing each file by its name and the run done; through the gateway (the phone) no
`Upload` is drawn."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import expect

from moxi_sessions.testing import ClaudeTranscript, CodexRollout
from test_browser_list import env_of

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

LIST = "#moxi-panel > moxi-sessions-page moxi-sessions-list"
SESSION = "0190b000-0000-7000-8000-00000000c1a0"
#: A run is read by a child process the page server starts; give it time to start.
READ_MS = 60_000


@pytest.fixture(scope="module")
def shell(ui_shells, tmp_path_factory):
    return ui_shells(**env_of(tmp_path_factory.mktemp("upload")))


def open_panel(page: Any):
    page.goto("/m/sessions/")
    view = page.locator(LIST)
    view.locator('button[data-action="upload"]').click()
    panel = view.locator("moxi-sessions-upload")
    expect(panel.locator('[data-line="formats"]')).to_contain_text("claude-code")
    return panel


def pick_export_dir(pick: Any, export_dir: Path) -> None:
    # Playwright 1.64.1 sets a folder pick before its own `input` listener is in place,
    # so on a busy machine it can wait for an event that has already fired. The page's
    # `change` event proves the pick arrived; from then the page repeats a plain `input`
    # event until the pick returns, so that listener gets one however late it comes.
    # The panel listens to `change` alone, so the repeats do nothing there. This helper
    # can go once `uv.lock` has Playwright 1.65.0 or later.
    pick.evaluate("node => node.addEventListener('change', () => { node.again = setInterval(() => node.dispatchEvent(new Event('input')), 50); }, {once: true})")
    pick.set_input_files(export_dir)
    pick.evaluate("node => clearInterval(node.again)")


def test_a_picked_export_dir_is_one_run_read_as_one_session(shell, ui_contexts, tmp_path):
    export = tmp_path / "export"
    transcript = ClaudeTranscript(export, session_id=SESSION)
    transcript.user("question")
    transcript.assistant("answer")
    child = transcript.subagent("abc123")
    child.user("look into it")
    child.assistant("found it")
    transcript.write()
    page = ui_contexts(shell).pages[0]
    panel = open_panel(page)
    pick_export_dir(panel.locator('input[data-pick="folder"]'), export)
    run = panel.locator('[data-line="run"]')
    expect(run).to_have_attribute("data-state", "done", timeout=READ_MS)
    expect(run).to_have_text("Done: 1 added")
    names = panel.locator('ol[data-part="files"] li .name')
    expect(names).to_have_count(3)
    expect(names.first).to_contain_text(re.compile(r"^export/"))
    expect(page.locator(LIST).locator(f'moxi-ui-row[data-key="claude/{SESSION}"]')).to_have_count(1,
                                                                                                timeout=READ_MS)


def test_a_codex_rollout_picked_alone_is_recognised(shell, ui_contexts, tmp_path):
    rollout = CodexRollout(tmp_path / "codex")
    rollout.turn()
    path = Path(rollout.write())
    panel = open_panel(ui_contexts(shell).pages[0])
    panel.locator('input[data-pick="files"]').set_input_files(path)
    run = panel.locator('[data-line="run"]')
    expect(run).to_have_attribute("data-state", "done", timeout=READ_MS)
    expect(run).to_have_text("Done: 1 added")
    expect(panel.locator('ol[data-part="files"] li')).to_have_text([re.compile(rf"^{re.escape(path.name)}\s*1 added$")])


def test_the_phone_draws_no_upload_and_reads_no_upload_route(shell, ui_contexts):
    """The phone draws no list, so no `Upload`; the list's own `gateway()` check keeps it
    off any page the gateway serves."""
    page = ui_contexts(shell, service_workers="block", viewport={"width": 390, "height": 844}).pages[0]
    page.add_init_script("if (navigator.serviceWorker) navigator.serviceWorker.register = () => Promise.resolve();")

    def serve(route: Any) -> None:
        if route.request.resource_type != "document":
            route.fallback()
            return
        response = route.fetch(headers={**route.request.all_headers(), "sec-fetch-mode": "navigate",
                                        "sec-fetch-dest": "document"})
        route.fulfill(response=response, body=response.text().replace(
            "<html ", '<html data-gateway="on" data-gateway-acts="off" ', 1))

    page.route(re.compile(r"/m/sessions/"), serve)
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    page.goto("/m/sessions/")
    expect(page.locator("html")).to_have_attribute("data-gateway", "on")
    expect(page.locator("#moxi-reads")).to_be_visible()
    expect(page.locator('button[data-action="upload"]')).to_have_count(0)
    expect(page.locator("moxi-sessions-upload")).to_have_count(0)
    assert not [url for url in asked if "/api/uploads/" in url], asked


@pytest.fixture(scope="module")
def empty_shell(ui_shells, tmp_path_factory):
    """A shell of the module's own whose list stays empty, so the line with `Upload` stays
    where it is drawn before the list is read."""
    return ui_shells(**env_of(tmp_path_factory.mktemp("empty")))


#: How long the test waits for the list read it holds to reach its handler.
HELD_MS = 10_000


def test_a_press_on_upload_that_straddles_the_list_answer_still_counts(empty_shell, ui_contexts):
    """`Upload` is drawn before the list is read. A press that goes down on it before the
    list answer lands and comes up after it opens the panel: the answer leaves the same
    button in the same place."""
    page = ui_contexts(empty_shell).pages[0]
    held: list = []
    listed = re.compile(r".*/m/sessions/api/list(\?.*)?$")
    page.route(listed, lambda route: held.append(route))
    page.goto("/m/sessions/")
    view = page.locator(LIST)
    button = view.locator('button[data-action="upload"]')
    expect(button).to_be_visible()
    for _ in range(HELD_MS // 50):
        if held:
            break
        page.wait_for_timeout(50)
    assert held, "the list read was not held"
    button.evaluate("element => { window.__sessionsPressed = element; }")
    box = button.bounding_box()
    assert box is not None
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()

    for route in held:
        route.continue_()
    page.unroute(listed)
    expect(view.locator('[data-line="empty"]')).to_be_visible()
    page.mouse.up()
    panel = view.locator("moxi-sessions-upload")
    expect(panel.locator('[data-line="formats"]')).to_contain_text("claude-code")
    expect(button).to_have_attribute("aria-expanded", "true")
    assert button.evaluate("element => element === window.__sessionsPressed")
    assert button.bounding_box() == box
