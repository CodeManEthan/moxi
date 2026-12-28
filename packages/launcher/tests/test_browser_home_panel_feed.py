"""Launcher activity in Home's right panel, through the shell and the launch log."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import pytest
from moxi import modules
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import queue_store, store

pytest.importorskip("moxi_ui.testing", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]

OPEN_RIGHT = """if (!localStorage.getItem("moxi-ui-panels")) {
  localStorage.setItem("moxi-ui-panels", JSON.stringify({right: {open: true, width: 340}}));
}"""

SHOW_ALL = """const watchFeed = new MutationObserver(() => {
  const all = document.querySelector('#moxi-side-right .moxi-feed-filters [data-filter="all"]');
  if (all) {
    all.click();
    watchFeed.disconnect();
  }
});
watchFeed.observe(document, { childList: true, subtree: true });
"""


def _shell(ui_shells, *others):
    only = {"launcher", "ui", *others}
    return ui_shells(leave_out=[row.name for row in modules.scan() if row.name not in only])


@pytest.fixture
def ui_contexts(ui_contexts, request):
    """Open the right side, including in the fresh render contexts."""
    rendering = request.node.get_closest_marker("render") is not None

    def context(*args, **kwargs):
        browser = ui_contexts(*args, **kwargs)
        browser.add_init_script(OPEN_RIGHT)
        if rendering:
            browser.add_init_script(SHOW_ALL)
            at = datetime.now(timezone.utc) - timedelta(minutes=2)
            browser.route("**/m/rounds/api/feed", lambda route: route.fulfill(json={
                "state": "up", "now": at.timestamp(), "live": 2, "acts": [{
                    "round": "orchard/checkout-retry", "project": "orchard", "stage": "B1",
                    "n": 1, "at": store.stamp(at), "kind": "build", "act": "handed in",
                }], "questions": [], "decisions": [],
            }))
            browser.route("**/m/comms/api/mail", lambda route: route.fulfill(json={
                "state": "up", "waiting": [],
            }))
            browser.route("**/m/comms/api/mail-state", lambda route: route.fulfill(json={
                "state": "up", "queued": [], "last": [],
                "owed": [{"message_id": "42", "author": "release-planner", "at": at.timestamp()}],
                "operator_names": ["operator"], "asks": [{
                    "message_id": "42", "asker": "release-planner", "awaited": "operator",
                    "at": at.timestamp(), "read": None,
                }],
            }))
        return browser

    return context


def _end(shell, request, *, at):
    kit.end(shell, request)
    with kit.launch_log(shell) as conn:
        store.add_event(conn, "ended", request_id=request, at=store.stamp(at))


def test_ending_a_launch_updates_the_open_feed_and_tile(ui_shells, ui_contexts):
    pytest.importorskip("moxi_sessions")
    shell = _shell(ui_shells, "sessions")
    now = datetime.now(timezone.utc)
    sid = kit.seed(shell, "invoice", live=True, target="headless", values={"name": "Invoice totals"})
    page = ui_contexts(shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.clock.set_fixed_time(now)
    try:
        page.goto("/m/ui/")
        side = page.locator("#moxi-side-right")
        tile = side.get_by_role("link", name="Ended today 0 sessions")
        expect(tile).to_be_visible()
        side.get_by_role("tab", name="All", exact=True).click()
        launch = side.get_by_role("link", name=re.compile(r"Invoice totals headless · page"))
        expect(launch).to_have_attribute("href", f"/m/sessions/claude/{sid}")
        page.evaluate("window.feedWasOpen = true")

        _end(shell, "invoice", at=now)
        tile = side.get_by_role("link", name="Ended today 1 session", exact=True)
        expect(tile).to_be_visible()
        ended = side.get_by_role("link", name=re.compile(r"Invoice totals ended"))
        expect(ended).to_have_attribute("href", f"/m/sessions/claude/{sid}")
        assert page.evaluate("window.feedWasOpen")
        tile.click()
        expect(page).to_have_url(re.compile(r"/m/sessions/$"))
    finally:
        kit.end(shell, "invoice")


@pytest.mark.render
def test_home_renders_launcher_activity_beside_rounds_and_comms(ui_shells, ui_contexts, ui_render):
    pytest.importorskip("moxi_comms")
    pytest.importorskip("moxi_rounds")
    pytest.importorskip("moxi_sessions")
    shell = _shell(ui_shells, "rounds", "comms", "sessions")
    kit.seed(shell, "checkout", target="headless", values={"name": "Checkout replay"},
             cwd="/work/orchard")
    _end(shell, "checkout", at=datetime.now(timezone.utc))
    with kit.launch_log(shell) as conn:
        queue_store.add(conn, job_id="render-queue", by="planner", work="Verify receipts",
                        harness="command", chain="receipts", notify="planner", cwd="/work/orchard",
                        brief="", settings={"command": True, "argv": ["check"]})
    page = ui_contexts(shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.goto("/m/ui/")
    side = page.locator("#moxi-side-right")
    expect(side.get_by_role("button", name=re.compile(r"Waiting on you 1"))).to_be_visible()
    expect(side.get_by_text("Live", exact=True).and_(side.locator(".moxi-tile-label"))).to_be_visible()
    expect(side.get_by_role("link", name="Ended today 1 session", exact=True)).to_be_visible()
    for name in ("Checkout replay ended", "Verify receipts waiting",
                 "checkout-retry B1 handed in", "release-planner asks you"):
        expect(side.get_by_role("link", name=re.compile(re.escape(name)))).to_be_visible()
    ui_render(page, module="ui", route="#moxi-side-right")
