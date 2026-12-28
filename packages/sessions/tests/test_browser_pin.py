"""The pin on a Sessions row the launcher launched.

One shell holds three Claude Code sessions: one a live launch, one an ended launch, and
one started by hand. The launched rows carry ui's pin. The hand-started row does not.
Hovering a launched row shows Pin, and the row does not grow or shift. P on the ended
row's focus pins it: the shell's pins hold it, and Home's left side shows it. The list asks
launcher once for the past sessions that hold a session, not once per row. The render
mark reads the page at the clip-check widths, and with `--ui-shots` shoots it.
"""

from __future__ import annotations

import getpass
import os
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.sync_api import expect

from moxi import proc

from test_browser_list import claude, env_of, open_list, row, sid

store = pytest.importorskip("moxi_launcher.store", reason="moxi-launcher is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(600, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

LIVE = "pin-live"
KEPT = "pin-kept"
HAND = "pin-hand"
_PANELS = """(() => {
  if (!localStorage.getItem("moxi-ui-panels")) localStorage.setItem("moxi-ui-panels",
    JSON.stringify({left: {open: true, width: 280}, right: {open: false, width: 340}}));
})();"""


def _launch(shell, request_id: str, session_id: str, *, live: bool, name: str, config_dir: str) -> None:
    """A launch in the shell's log, running when `live`, holding `session_id`."""
    me = proc.identity(os.getpid())
    if me is None:
        raise RuntimeError("this process has no identity to mark a live launch")
    values = {"harness": "claude", "target": "slot", "cwd": "/work/proj-a", "model": "opus",
              "posture": "operator", "slot": "3", "name": name}
    conn = store.connect(env=shell.env)
    try:
        store.insert(conn, request_id=request_id, by=getpass.getuser(), harness="claude",
                     target="slot", cwd="/work/proj-a", values=values, argv=["claude"], env={},
                     posture="operator", session_id=session_id, slot="3",
                     base_env={"CLAUDE_CONFIG_DIR": config_dir})
        store.set_state(conn, request_id, "started", pid=me.pid, pid_started=me.started if live else 1.0)
    finally:
        conn.close()


def _bulk(url: str) -> bool:
    """Whether `url` is the list's one past-sessions read, not a read of one session."""
    if "/m/launcher/api/sessions" not in url:
        return False
    query = parse_qs(urlparse(url).query)
    return query.get("with_session") == ["true"] and "session" not in query


@pytest.fixture(scope="module")
def pin_shell(ui_shells, tmp_path_factory):
    """The three sessions, two of them launched."""
    base = tmp_path_factory.mktemp("pin")
    shell = ui_shells(**env_of(base))
    root = shell.env["CLAUDE_CONFIG_DIR"]
    projects = Path(root) / "projects"
    now = time.time()
    claude(projects, 1, now - 60, typed="Keep the live one.", name=LIVE)
    claude(projects, 2, now - 120, typed="Pin the ended one.", name=KEPT)
    claude(projects, 3, now - 180, typed="Started in a terminal.", name=HAND)
    _launch(shell, "pin-live-launch", sid(1), live=True, name=LIVE, config_dir=root)
    _launch(shell, "pin-kept-launch", sid(2), live=False, name=KEPT, config_dir=root)
    return shell


@pytest.mark.render
def test_a_launched_row_pins_and_a_hand_started_row_does_not(pin_shell, ui_contexts, ui_render):
    page = ui_contexts(pin_shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.add_init_script(_PANELS)
    reads: list[str] = []
    page.on("request", lambda request: reads.append(request.url) if "/m/launcher/api/sessions" in request.url else None)
    view = open_list(page)
    live = row(view, "claude", sid(1))
    kept = row(view, "claude", sid(2))
    hand = row(view, "claude", sid(3))
    expect(live.locator("moxi-ui-pin")).to_have_attribute("key", f"claude/{sid(1)}")
    expect(kept.locator("moxi-ui-pin")).to_have_attribute("key", f"claude/{sid(2)}")
    expect(live.locator("moxi-ui-pin")).to_have_attribute("kind", "session")
    expect(live.locator("moxi-ui-pin")).to_have_attribute("label", LIVE)
    expect(kept.locator("moxi-ui-pin")).to_have_attribute("label", KEPT)
    expect(hand.locator("moxi-ui-pin")).to_have_count(0)
    # One page covers both launches. No row asks for its own session.
    assert sum(1 for url in reads if _bulk(url)) == 1, reads
    assert all("session" not in parse_qs(urlparse(url).query) for url in reads), reads

    pin = live.locator("moxi-ui-pin")
    button = pin.get_by_role("button", name=f"Pin {LIVE}")
    expect(button).to_have_css("opacity", "0")
    # Launcher's state lands in the Harness cell after the row. Measure once it has.
    expect(live.locator(".c-harness")).to_contain_text("ok")
    before = live.bounding_box()
    project_before = live.locator(".c-project").bounding_box()
    assert before is not None and project_before is not None
    live.hover()
    expect(button).to_have_css("opacity", "1")
    after = live.bounding_box()
    project_after = live.locator(".c-project").bounding_box()
    assert after is not None and project_after is not None
    assert after["height"] == before["height"]
    assert project_after["x"] == project_before["x"]

    # P is the shell's, on a focused <moxi-ui-row>. The list handles no key of its own.
    kept.get_by_role("button", name="Open").focus()
    page.keyboard.press("p")
    expect(kept.get_by_role("button", name=f"Unpin {KEPT}")).to_be_visible()
    status, pins = pin_shell.session().get("/m/ui/api/pins")
    assert status == 200, pins
    assert any(item["kind"] == "session" and item["key"] == f"claude/{sid(2)}" for item in pins["pins"]), pins
    # The sides are Home's. Sessions keeps the row; Home shows the pin.
    page.goto("/m/ui/")
    side = page.locator("#moxi-side-left")
    expect(side).to_have_attribute("data-pose", "docked")
    expect(side.locator(".moxi-pinned-row").filter(
        has=page.locator(f'[key="claude/{sid(2)}"]'))).to_be_visible()
    ui_render(page, module="sessions", route="#pins")
