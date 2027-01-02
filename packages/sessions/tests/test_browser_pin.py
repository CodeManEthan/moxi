"""The pin on a Sessions row the launcher launched.

One shell holds three Claude Code sessions: one a live launch, one an ended launch, and
one started by hand. The launched rows carry ui's pin. The hand-started row does not.
Hover and keyboard focus reveal Pin without moving or resizing the row or its cells.
P on the focused ended row pins it: the shell's pins hold it, and Home's left side shows
it. The list asks launcher once for the past sessions that hold a session, not once per
row. The render mark reads the page at the clip-check widths, and with `--ui-shots` shoots it.
"""

from __future__ import annotations

import getpass
import os
import sys
import time
from datetime import datetime, timezone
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
    ui_render(page, module="sessions", route="#pins", fixed_text=True)


def _row_boxes(launched_row):
    """Measure the row and all its cells together, including the chevron cell."""
    return launched_row.evaluate("""row => {
      const cells = [...row.querySelectorAll(':scope > [role="cell"]'),
                     row.shadowRoot.querySelector(".chev")];
      return Object.fromEntries([
        ["row", row.getBoundingClientRect().toJSON()],
        ...cells.map(cell => [cell.className, cell.getBoundingClientRect().toJSON()]),
      ]);
    }""")


@pytest.mark.parametrize("width_px", [1440, 390])
def test_revealing_pin_keeps_the_row_and_cells_in_place(pin_shell, ui_contexts, width_px):
    page = ui_contexts(pin_shell, viewport={"width": width_px, "height": 900}).pages[0]
    page.add_init_script(_PANELS)
    view = open_list(page)
    live = row(view, "claude", sid(1))
    button = live.get_by_role("button", name=f"Pin {LIVE}")
    # Launcher's state lands in the Harness cell after the row. Measure once it has.
    expect(live.locator(".c-harness")).to_contain_text("ok")
    button.scroll_into_view_if_needed()
    expect(button).to_have_css("opacity", "0")
    before = _row_boxes(live)

    live.hover()
    expect(button).to_have_css("opacity", "1")
    button.hover()
    assert _row_boxes(live) == before, "Pin hover changed the row layout"

    page.mouse.move(0, 0)
    expect(button).to_have_css("opacity", "0")
    view.get_by_label("Find a session").focus()
    for _ in range(12):
        page.keyboard.press("Tab")
        if button.evaluate("button => button.matches(':focus-visible')"):
            break
    expect(button).to_be_focused()
    expect(button).to_have_css("opacity", "1")
    assert _row_boxes(live) == before, "Keyboard focus on Pin changed the row layout"


@pytest.fixture
def pin_history(ui_shells, tmp_path):
    """Recent sessions and an older one that the first page of launches cannot name."""
    shell = ui_shells(**env_of(tmp_path))
    projects = Path(shell.env["CLAUDE_CONFIG_DIR"]) / "projects"
    now = time.time()
    claude(projects, 1, now - 60, work_dir="current-work")
    claude(projects, 2, now - 120, work_dir="current-work")
    claude(projects, 3, now - 12 * 86400, work_dir="archived-work")
    claude(projects, 4, now - 180, work_dir="current-work")
    return shell, now


def _past_pages(page, now):
    """Serve a 401-launch log at the browser's bulk route and record its cursors."""
    entries = [
        {"harness": "claude", "session_id": sid(1000 + index),
         "created_at": datetime.fromtimestamp(now - index * 3600, timezone.utc).isoformat()}
        for index in range(401)
    ]
    entries[0]["session_id"] = sid(1)
    entries[280]["session_id"] = sid(3)
    requests: list[str | None] = []

    def serve(route):
        url = route.request.url
        assert _bulk(url), url
        query = parse_qs(urlparse(url).query)
        assert query["limit"] == ["200"], url
        before = query.get("before", [None])[0]
        requests.append(before)
        remaining = [item for item in entries if before is None or item["created_at"] < before]
        route.fulfill(json={"state": "up", "sessions": remaining[:200]})

    page.route("**/m/launcher/api/sessions?*", serve)
    return entries, requests


def test_a_hand_started_row_stops_the_pin_walk_after_one_full_page(pin_history, ui_contexts):
    shell, now = pin_history
    page = ui_contexts(shell).pages[0]
    entries, requests = _past_pages(page, now)
    view = open_list(page, "?find=current-work")
    hand = row(view, "claude", sid(2))
    expect(hand).to_be_visible()
    kept = row(view, "claude", sid(1))
    expect(kept.locator("moxi-ui-pin")).to_have_attribute("key", f"claude/{sid(1)}")
    expect(hand.locator("moxi-ui-pin")).to_have_count(0)
    assert requests == [None]

    # Wait for the launcher's snapshot before writing a launch that publishes a change.
    page.evaluate("""async () => {
      const {subscribe} = await import("/m/ui/client.js");
      let stop;
      await new Promise(resolve => { stop = subscribe("launcher", "launches", resolve); });
      stop();
    }""")
    entries[1]["session_id"] = sid(4)
    _launch(shell, "pin-new-launch", sid(4), live=False, name="New launch",
            config_dir=shell.env["CLAUDE_CONFIG_DIR"])
    expect(row(view, "claude", sid(4)).locator("moxi-ui-pin")).to_have_attribute("key", f"claude/{sid(4)}")
    expect(hand.locator("moxi-ui-pin")).to_have_count(0)
    assert requests == [None, None]


def test_find_continues_the_pin_walk_for_an_older_launch(pin_history, ui_contexts):
    shell, now = pin_history
    page = ui_contexts(shell).pages[0]
    entries, requests = _past_pages(page, now)
    view = open_list(page, f"?find={sid(1)}")
    expect(row(view, "claude", sid(1)).locator("moxi-ui-pin")).to_have_attribute("key", f"claude/{sid(1)}")
    assert requests == [None]

    view.get_by_label("Find a session").fill("archived-work")
    expect(row(view, "claude", sid(3)).locator("moxi-ui-pin")).to_have_attribute("key", f"claude/{sid(3)}")
    assert requests == [None, entries[199]["created_at"]]
