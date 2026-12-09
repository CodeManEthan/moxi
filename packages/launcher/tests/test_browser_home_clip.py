"""Home in a browser, through a real shell that starts the launcher's real page server,
with six sessions running, seven launches made today and four queued jobs: the
clipped-text check over the page with the Sessions list open, one session marked as
working by a fact, and the Queue row, at 1280, 1440, 1920 and 390 px with the shell's band
of pages hidden, shown, and hidden and shown again.

The six sessions run in five harnesses: two Claude Code sessions named from their launch
names, one named by its comms identity, one whose launch name is only a date and time,
and one each of Codex, Grok Build and Antigravity, so each row draws its harness mark,
its model and its name. The seventh launch has ended. Every name fits the Launches name
column; a name longer than that column ends in an ellipsis there, which the check fails.

The shell also holds `peer`, a module of the tests' own with a Home row that says `quiet`
and a facts component that reports what the test sends it, which Home hands to the
Sessions row: the first session listed is in a turn. Of the queued jobs one runs (the first
session's launch), two wait and one is held, so the Queue row reads `1 running · 2
waiting · 1 held`.
"""

from __future__ import annotations

import os
import sys
import uuid

import pytest
from moxi import proc
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import queue_store, store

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


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory):
    return {"site": [str(kit.install_peer(tmp_path_factory.mktemp("peer-site")))]}


def _queue(conn, running: str) -> None:
    """Four queued jobs: one running as the launch `running`, two waiting, one held."""
    def add(job_id: str):
        return queue_store.add(conn, job_id=job_id, by="ann", work="build", harness="any",
                               chain=f"c-{job_id}", notify="lead", cwd="/work/kestrel",
                               brief="A brief.", settings={"cwd": "/work/kestrel"})

    job = add("clip-running")
    queue_store.update(conn, job.seq, expect=("waiting",), state="running", entry="claude",
                       request_id=running,
                       runs=[{"n": 1, "request_id": running, "entry": "claude", "harness": "claude",
                              "started_at": "2026-12-01T10:00:00Z",
                              "ends_by": "2026-12-01T14:00:00Z", "bound_s": 14400,
                              "bound_from": "job"}])
    add("clip-waiting-1")
    add("clip-waiting-2")
    held = add("clip-held")
    queue_store.update(conn, held.seq, expect=("waiting",), state="held", reason="paused")


@pytest.fixture
def launches(ui_shell):
    """The six running launches, each `(request id, harness, session id)`, and the ended
    one, in the shell's launch log, and the queued jobs; each launch ends when the test
    does."""
    me = proc.identity(os.getpid())
    ids: list[str] = []
    claims: list[tuple[str, str, str]] = []
    with kit.launch_log(ui_shell) as conn:
        for slot, (harness, name, model, identity) in enumerate(RUNNING, start=3):
            request_id = f"clip-{uuid.uuid4().hex[:8]}"
            values = {"harness": harness, "target": "slot", "cwd": "/work/kestrel", "model": model,
                      "posture": "operator", "slot": str(slot), **({"name": name} if name else {})}
            session_id = str(uuid.uuid4())
            store.insert(conn, request_id=request_id, by="ann", harness=harness, target="slot",
                         cwd="/work/kestrel", values=values, argv=[harness], env={},
                         posture="operator", session_id=session_id, slot=str(slot),
                         project_key="kestrel", identity=identity)
            store.set_state(conn, request_id, "started", pid=me.pid, pid_started=me.started)
            ids.append(request_id)
            claims.append((request_id, harness, session_id))
        ended = f"clip-{uuid.uuid4().hex[:8]}"
        store.insert(conn, request_id=ended, by="ann", harness="codex", target="headless",
                     cwd="/work/kestrel", values={"harness": "codex", "model": "gpt-5.6-sol",
                                                  "name": "20261201-1400-review"},
                     argv=["codex"], env={}, posture="operator", session_id=str(uuid.uuid4()),
                     project_key="kestrel")
        # A start time no running process has, so the launch reads ended.
        store.set_state(conn, ended, "started", pid=me.pid, pid_started=1.0)
        _queue(conn, ids[0])
    try:
        yield claims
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
    # peer's facts say the first session listed is in a turn: its row draws the mark and
    # the line counts it.
    shown = running.locator("moxi-ui-row").first.get_attribute("data-request")
    harness, session_id = next((h, sid) for request_id, h, sid in launches if request_id == shown)
    ui_page.evaluate("facts => window.dispatchEvent(new CustomEvent('peer-facts', {detail: {facts}}))",
                     [{"key": f"{harness}/{session_id}", "mark": "working", "words": "in a turn"}])
    expect(running.locator("moxi-ui-rail[data-mark='working'] moxi-ui-mark")).to_have_count(1)
    expect(sessions.locator(".row .fact")).to_have_text("6 running · 1 working")
    queue = home.locator(".entry[data-row='launcher.queue-row']")
    expect(queue.locator(".fact")).to_have_text("1 running · 2 waiting · 1 held")
    made = home.locator("moxi-launcher-launches")
    expect(made.locator(".count")).to_have_text("7 today")
    expect(made.locator("li moxi-ui-harness").first).to_be_visible()
    # Every text and control whole at three desk widths and a narrow window's, with the
    # shell's band of pages hidden, shown, and hidden and shown again.
    ui_clip_check(ui_page)
