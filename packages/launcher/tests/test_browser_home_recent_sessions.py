"""Home's left side with the launcher's sessions, in a browser, through a real shell that
starts the launcher's real page server: a live session listed under Recent sessions, pinned
from its row in Home's Launches section, then drawn in Pinned and no longer in Recent, and,
once its process ends, still pinned, greyed, with `Resume`. The render test draws Home with
both sides docked, three sessions pinned and ten under Recent sessions, one with a very long
name, at each width and theme the render kit takes.

The first test seeds a launch of its own in the shell's one launch log and takes its pin
away as it ends, so it never counts on the log or the pins being empty. The render test has
a shell of its own."""

from __future__ import annotations

import getpass
import sys
import uuid

import pytest
from playwright.sync_api import Page, expect

import launcher_page_kit as kit

pytest.importorskip("moxi_ui.testing", reason="ui is not installed")
press = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").press

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="a launch's process is read through the process table")]


#: Both sides open, as the shell saves them; a window 1024 px or wider docks them.
_BOTH_OPEN = """(() => {
  if (!localStorage.getItem("moxi-ui-panels")) localStorage.setItem("moxi-ui-panels",
    JSON.stringify({left: {open: true, width: 280}, right: {open: true, width: 340}}));
})();"""

#: The render's sessions, newest first: (name, live, minutes since its newest message,
#: pinned). None for the minutes: no transcript, so no last activity is known.
_RENDER = [
    ("kestrel-checkout-retry", True, 1, True),
    ("heron-invoice-export", False, 30, True),
    ("plover-search-ranking", False, None, True),
    ("wren-onboarding-copy", True, 0.5, False),
    ("a-very-long-session-name-for-the-quarterly-billing-reconciliation-and-refund-audit",
     True, 12, False),
    ("finch-image-resizer", False, 45, False),
    ("tern-cache-warmup", False, 90, False),
    ("swift-locale-strings", False, 180, False),
    ("lark-pdf-preview", False, None, False),
    ("robin-webhook-signing", False, 600, False),
    ("martin-map-tiles", False, 1500, False),
    ("pipit-rate-limits", False, 3000, False),
    ("dunlin-audit-log", False, 4400, False),
]


@pytest.fixture
def ui_contexts(ui_contexts, request):
    """A render test's contexts, its shot contexts too, open with both sides saved open."""
    if request.node.get_closest_marker("render") is None:
        return ui_contexts

    def open_context(*args, **kwargs):
        context = ui_contexts(*args, **kwargs)
        context.add_init_script(_BOTH_OPEN)
        return context

    return open_context


@pytest.fixture(scope="module")
def render_shell(ui_shells, tmp_path_factory):
    """A shell of its own, its log holding `_RENDER`'s launches, oldest seeded first, and
    its pins the three marked pinned."""
    shell = ui_shells()
    config_dir = tmp_path_factory.mktemp("render-claude")
    seeded = []
    try:
        for n, (name, live, minutes, pinned) in enumerate(reversed(_RENDER)):
            request_id = f"{name[:40]}-launch"
            sid = kit.seed(shell, request_id, live=live, values={"name": name},
                           cwd=f"/work/{name.split('-')[0]}", by=getpass.getuser(),
                           config_dir=config_dir, slot=str(n % 6 + 1))
            seeded.append(request_id)
            if minutes is not None:
                kit.transcript(config_dir, sid, ago_s=minutes * 60.0,
                               cwd=f"/work/{name.split('-')[0]}")
            if pinned:
                status, _ = shell.session().post("/m/ui/api/pin", {
                    "act": "add", "kind": "session", "key": f"claude/{sid}", "label": name})
                assert status == 200
        kit.published(shell, "sessions",
                      lambda data: {row["request_id"] for row in data["sessions"]} >= {
                          s for s, (_, live, _, _) in zip(seeded, reversed(_RENDER)) if live})
        yield shell
    finally:
        kit.end(shell, *seeded)


def _assert_rendered_side(page) -> None:
    side = page.locator("#moxi-side-left")
    expect(side.locator("moxi-launcher-recent-sessions li")).to_have_count(10)
    expect(side.locator(".moxi-pinned-row")).to_have_count(3)
    # Pinned keeps the order they were pinned in, the oldest launch's first.
    expect(side.locator("moxi-launcher-session-pin [data-field='name']")).to_have_text(
        [name for name, _, _, pinned in reversed(_RENDER) if pinned])
    expect(side.locator("moxi-launcher-recent-sessions [data-field='name']").filter(
        has_text="quarterly-billing")).to_have_count(1)


@pytest.mark.render
@pytest.mark.timeout(300, method="thread")
def test_home_with_both_sides_three_pinned_sessions_and_ten_recent_ones_renders_whole(
        render_shell, ui_contexts, ui_render, monkeypatch):
    page = ui_contexts(render_shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.goto("/m/ui/")
    expect(page.locator("#moxi-side-right")).to_be_visible()
    _assert_rendered_side(page)

    screenshot = Page.screenshot

    def shoot_home(page: Page, **kwargs):
        if page.viewport_size["width"] >= 1024:
            _assert_rendered_side(page)
        return screenshot(page, **kwargs)

    monkeypatch.setattr(Page, "screenshot", shoot_home)
    ui_render(page, module="ui")


def _recent(page, key: str):
    return page.locator(f"#moxi-side-left moxi-launcher-recent-sessions li[data-key='{key}']")


def _pinned(page, key: str):
    return page.locator("#moxi-side-left .moxi-pinned-row").filter(has=page.locator(f'[key="{key}"]'))


def _unpin(shell, key: str) -> None:
    status, _ = shell.session().post("/m/ui/api/pin", {"act": "remove", "kind": "session", "key": key})
    assert status == 200


def test_a_session_pinned_from_its_launches_row_shows_in_pinned_and_stays_once_it_ends(
        ui_shell, ui_page):
    name = f"pinned-{uuid.uuid4().hex[:8]}"
    request_id = f"{name}-launch"
    sid = str(uuid.uuid4())
    key = f"claude/{sid}"
    # Made by the OS user the page server runs as, whose launches Recent lists.
    kit.seed(ui_shell, request_id, live=True, session_id=sid, values={"name": name},
             cwd="/work/kestrel", by=getpass.getuser())
    try:
        kit.published(ui_shell, "sessions",
                      lambda data: any(row["request_id"] == request_id for row in data["sessions"]))
        ui_page.set_viewport_size({"width": 1440, "height": 900})
        ui_page.goto(f"/m/ui/#launch-{request_id}")

        # Recent lists the live session by its name, before anything is pinned.
        recent = _recent(ui_page, key)
        expect(recent.locator("[data-field='name']")).to_have_text(name)
        expect(recent.locator("[data-field='facts']")).to_contain_text("slot 3")

        # The Launches row the address opened carries the pin control; a press pins it.
        row = ui_page.locator("moxi-launcher-launches li[data-request='%s']" % request_id)
        control = row.locator("moxi-ui-pin")
        expect(control).to_have_attribute("key", key)
        row.hover()
        press(control.get_by_role("button", name=f"Pin {name}"))
        pinned = _pinned(ui_page, key)
        expect(pinned.locator("moxi-launcher-session-pin [data-field='name']")).to_have_text(name)
        expect(pinned.locator("moxi-launcher-session-pin .row")).to_have_attribute("data-ended", "false")
        # A pinned session isn't repeated in Recent.
        expect(_recent(ui_page, key)).to_have_count(0)

        # Once its process ends it stays pinned, greyed, with Resume.
        kit.end(ui_shell, request_id)
        expect(pinned.locator("moxi-launcher-session-pin .row")).to_have_attribute(
            "data-ended", "true", timeout=15000)
        expect(pinned.locator("moxi-launcher-session-pin [data-field='fact']")).to_contain_text("ended")
        expect(pinned.get_by_role("link", name="Resume")).to_be_visible()
        expect(control.get_by_role("button", name=f"Unpin {name}")).to_be_attached()
    finally:
        kit.end(ui_shell, request_id)
        _unpin(ui_shell, key)
