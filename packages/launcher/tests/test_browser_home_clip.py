"""Home in a browser, through a real shell that starts the launcher's real page server,
with six sessions running and seven launches made today: the clipped-text check over the
page with the Sessions list open, at 1280, 1440, 1920 and 390 px with the shell's band of
pages hidden, shown, and hidden and shown again.

The six sessions run in five harnesses: two Claude Code sessions named from their launch
names, one named by its comms identity, one whose launch name is only a date and time,
and one each of Codex, Grok Build and Antigravity, so each row draws its harness mark,
its model and its name. The seventh launch has ended. Every name fits the Launches name
column; a name longer than that column ends in an ellipsis there, which the check fails.
"""

from __future__ import annotations

import os
import sys
import uuid

import pytest
from moxi import proc
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import store

pytest.importorskip("moxi_ui.testing", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="a launch's process is read through the process table")]

#: Each running session: its harness, its launch name (None for none), its model and its
#: comms identity.
RUNNING = [
    ("claude", "20261201-1614-hd-draft", "opus", None),
    ("claude", None, "opus", "fleet-lead"),
    ("codex", "20261201-1602-codex-queue-lead", "gpt-5.6-sol", None),
    ("grok", "20261201-1550-page-clip", "grok-4.2-code", None),
    ("claude", "20261201-1613", "sonnet", None),
    ("antigravity", "20261201-1500-docs-pass", "gemini-3-pro", None),
]


@pytest.fixture
def launches(ui_shell):
    """The six running launches and the ended one, in the shell's launch log; each ends
    when the test does."""
    me = proc.identity(os.getpid())
    ids: list[str] = []
    with kit.launch_log(ui_shell) as conn:
        for slot, (harness, name, model, identity) in enumerate(RUNNING, start=3):
            request_id = f"clip-{uuid.uuid4().hex[:8]}"
            values = {"harness": harness, "target": "slot", "cwd": "/work/kestrel", "model": model,
                      "posture": "operator", "slot": str(slot), **({"name": name} if name else {})}
            store.insert(conn, request_id=request_id, by="ann", harness=harness, target="slot",
                         cwd="/work/kestrel", values=values, argv=[harness], env={},
                         posture="operator", session_id=str(uuid.uuid4()), slot=str(slot),
                         project_key="kestrel", identity=identity)
            store.set_state(conn, request_id, "started", pid=me.pid, pid_started=me.started)
            ids.append(request_id)
        ended = f"clip-{uuid.uuid4().hex[:8]}"
        store.insert(conn, request_id=ended, by="ann", harness="codex", target="headless",
                     cwd="/work/kestrel", values={"harness": "codex", "model": "gpt-5.6-sol",
                                                  "name": "20261201-1400-review"},
                     argv=["codex"], env={}, posture="operator", session_id=str(uuid.uuid4()),
                     project_key="kestrel")
        # A start time no running process has, so the launch reads ended.
        store.set_state(conn, ended, "started", pid=me.pid, pid_started=1.0)
    try:
        yield ids
    finally:
        kit.end(ui_shell, *ids)
        kit.published(ui_shell, "running", lambda data: data["count"] == 0)


def test_home_with_sessions_and_launches_cuts_off_no_text_at_any_width(
        ui_shell, ui_page, ui_clip_check, launches):
    kit.published(ui_shell, "running", lambda data: data["count"] == len(RUNNING))
    kit.open_home(ui_page)
    home = ui_page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")
    sessions = home.locator(".entry[data-row='launcher.running']")
    sessions.locator(".row").click()
    running = sessions.locator("moxi-launcher-running")
    expect(running.locator("moxi-ui-row")).to_have_count(4)
    expect(running.locator("moxi-ui-harness")).to_have_count(4)
    made = home.locator("moxi-launcher-launches")
    expect(made.locator(".count")).to_have_text("7 today")
    expect(made.locator("li moxi-ui-harness").first).to_be_visible()
    # Every text and control whole at three desk widths and a narrow window's, with the
    # shell's band of pages hidden, shown, and hidden and shown again.
    ui_clip_check(ui_page)
