"""Launcher activity in Home's right panel, through the shell and the launch log."""

from __future__ import annotations

import json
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
        launch = side.get_by_role("link", name=re.compile(r"Invoice totals claude headless · page"))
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


def _near(got: float, want: float, what: str) -> None:
    assert abs(got - want) <= 1.5, f"{what}: {got} is not {want}"


def _populated(ui_shells, ui_contexts, *, width: int):
    """Home with rounds, comms and one ended launch, the right side open at `width`."""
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
    browser = ui_contexts(shell, viewport={"width": width, "height": 900})
    at = datetime.now(timezone.utc) - timedelta(minutes=2)
    browser.add_init_script(SHOW_ALL)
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
    page = browser.pages[0]
    page.goto("/m/ui/")
    return shell, page


def _tile_lines(page):
    return page.evaluate("""() => [...document.querySelectorAll("#moxi-side-right .moxi-tile")].map(tile => {
      const label = tile.querySelector(".moxi-tile-label");
      const figure = tile.querySelector(".moxi-tile-figure");
      const words = tile.querySelector(".moxi-tile-words");
      const tileBox = tile.getBoundingClientRect();
      const labelBox = label.getBoundingClientRect();
      const wordsBox = words === null ? null : words.getBoundingClientRect();
      return {
        label: label.textContent,
        lines: label.getClientRects().length,
        labelLeft: labelBox.left, labelRight: labelBox.right,
        tileLeft: tileBox.left, tileRight: tileBox.right,
        figureTop: figure.getBoundingClientRect().top,
        words: words === null ? "" : words.textContent,
        wordsTop: wordsBox === null ? null : wordsBox.top,
        wordsLines: words === null ? 0 : words.getClientRects().length,
      };
    })""")


def test_home_aligns_three_count_tiles(ui_shells, ui_contexts):
    shell, page = _populated(ui_shells, ui_contexts, width=1280)
    side = page.locator("#moxi-side-right")
    try:
        expect(side.get_by_role("link", name="Ended today 1 session", exact=True)).to_be_visible()
        words = side.locator(".moxi-tile-words")
        expect(words).to_have_count(3)
        for width in (1280, 1440, 1920):
            page.set_viewport_size({"width": width, "height": 900})
            expect(side.locator(".moxi-tile")).to_have_count(3)
            expect(words).to_have_count(3)
            rows = _tile_lines(page)
            assert [row["label"] for row in rows] == ["Waiting on you", "Live", "Ended today"]
            for row in rows:
                assert row["lines"] == 1, (width, row)
                assert row["labelLeft"] >= row["tileLeft"] - 0.5, (width, row)
                assert row["labelRight"] <= row["tileRight"] + 0.5, (width, row)
                assert row["wordsLines"] == 1, (width, row)
            for row in rows[1:]:
                _near(row["figureTop"], rows[0]["figureTop"], f"figure at {width}")
                _near(row["wordsTop"], rows[0]["wordsTop"], f"caption at {width}")
    finally:
        kit.end(shell, "checkout")


def _launch_boxes(page):
    return page.evaluate("""() => {
      const badge = document.querySelector("#moxi-side-right .moxi-feed-item moxi-ui-harness");
      const row = badge === null ? null : badge.closest(".moxi-feed-item");
      if (row === null) return null;
      const box = (el) => {
        const rect = el.getBoundingClientRect();
        return {x: rect.x, y: rect.y, w: rect.width, h: rect.height, right: rect.right, bottom: rect.bottom};
      };
      const words = row.querySelector(".moxi-feed-words");
      const plain = [...document.querySelectorAll("#moxi-side-right .moxi-feed-item")]
        .find(item => item.querySelector("moxi-ui-harness") === null && item.querySelector(".moxi-feed-title"));
      return {
        row: box(row),
        name: box(row.querySelector(".moxi-feed-name")),
        badge: box(badge),
        words: words === null ? null : box(words),
        time: box(row.querySelector(".moxi-feed-time")),
        wordsCut: words !== null && words.scrollWidth > words.clientWidth + 1,
        nameText: row.querySelector(".moxi-feed-name").textContent,
        wordsText: words === null ? "" : words.textContent,
        plain: plain === null ? null : {
          row: box(plain),
          title: box(plain.querySelector(".moxi-feed-title")),
          time: box(plain.querySelector(".moxi-feed-time")),
        },
      };
    }""")


def test_home_keeps_launch_badge_beside_title(ui_shells, ui_contexts):
    shell, page = _populated(ui_shells, ui_contexts, width=1280)
    side = page.locator("#moxi-side-right")
    try:
        launch = side.get_by_role("link", name=re.compile(r"Checkout replay claude headless"))
        expect(launch).to_be_visible()
        for width in (1280, 1440, 1920):
            page.set_viewport_size({"width": width, "height": 900})
            expect(launch).to_be_visible()
            boxes = _launch_boxes(page)
            assert boxes is not None, width
            assert boxes["nameText"] == "Checkout replay", boxes
            assert "headless" in boxes["wordsText"] and "orchard" in boxes["wordsText"], boxes
            name, badge, words, time = boxes["name"], boxes["badge"], boxes["words"], boxes["time"]
            # The mark shares the title's line: their boxes overlap, and it is not a line below.
            assert badge["y"] < name["bottom"] and badge["bottom"] > name["y"], (width, boxes)
            assert abs((badge["y"] + badge["h"] / 2) - (name["y"] + name["h"] / 2)) <= 8, (width, boxes)
            assert badge["x"] >= name["right"] - 1, (width, boxes)
            assert badge["x"] > time["right"], (width, boxes)
            assert badge["y"] < time["y"] + time["h"], (width, boxes)
            assert boxes["row"]["h"] <= 36, (width, boxes)
            assert words is not None
            _near(words["y"], name["y"], f"words line at {width}")
            assert not boxes["wordsCut"], (width, boxes)
            plain = boxes["plain"]
            assert plain is not None, width
            assert plain["row"]["h"] <= 36, (width, plain)
            _near(plain["title"]["y"], plain["time"]["y"], f"plain title line at {width}")
    finally:
        kit.end(shell, "checkout")


@pytest.mark.parametrize(("width_px", "panel_width_px"), [(1280, 340), (1280, 280), (1024, 280)])
def test_home_ellipsizes_long_launch_name(ui_shells, ui_contexts, width_px, panel_width_px):
    pytest.importorskip("moxi_sessions")
    shell = _shell(ui_shells, "sessions")
    name = "CheckoutReplayXX" * 8
    kit.seed(shell, "checkout", target="headless", values={"name": name})
    _end(shell, "checkout", at=datetime.now(timezone.utc))
    browser = ui_contexts(shell, viewport={"width": width_px, "height": 900})
    panel_state = json.dumps({"right": {"open": True, "width": panel_width_px}})
    browser.add_init_script(f'localStorage.setItem("moxi-ui-panels", {json.dumps(panel_state)})')
    page = browser.pages[0]
    page.goto("/m/ui/")
    side = page.locator("#moxi-side-right")
    side.get_by_role("tab", name="All", exact=True).click()
    launch = side.get_by_role("link", name=re.compile(rf"{re.escape(name)} claude headless"))
    badge = launch.locator("moxi-ui-harness")
    expect(badge).to_be_visible()

    layout = launch.evaluate("""row => {
      const panel = row.closest("#moxi-side-right").getBoundingClientRect();
      const name = row.querySelector(".moxi-feed-name");
      return {
        panelWidth: panel.width,
        panelRight: panel.right,
        rowRight: row.getBoundingClientRect().right,
        nameBox: name.getBoundingClientRect().toJSON(),
        badgeBox: row.querySelector("moxi-ui-harness").getBoundingClientRect().toJSON(),
        nameClipped: name.clientWidth > 0 && name.scrollWidth > name.clientWidth,
      };
    }""")
    assert layout["panelWidth"] == pytest.approx(panel_width_px, abs=1)
    assert layout["rowRight"] <= layout["panelRight"], layout
    name_box, badge_box = layout["nameBox"], layout["badgeBox"]
    assert name_box["right"] <= badge_box["left"] < badge_box["right"] <= layout["rowRight"], layout
    assert name_box["top"] < badge_box["bottom"] and badge_box["top"] < name_box["bottom"], layout
    assert layout["nameClipped"], layout
    title = launch.get_by_text(name, exact=True)
    expect(title).to_have_css("overflow-x", "hidden")
    expect(title).to_have_css("text-overflow", "ellipsis")
