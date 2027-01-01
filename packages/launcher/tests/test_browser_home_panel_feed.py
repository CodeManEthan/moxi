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
    ui_render(page, module="ui", route="#moxi-side-right", fixed_text=True)


def _near(got: float, want: float, what: str) -> None:
    assert abs(got - want) <= 1.5, f"{what}: {got} is not {want}"


def _populated(ui_shells, ui_contexts, *, width: int, cwd: str = "/work/orchard"):
    """Home with rounds, comms and one ended launch, the right side open at `width`."""
    pytest.importorskip("moxi_comms")
    pytest.importorskip("moxi_rounds")
    pytest.importorskip("moxi_sessions")
    shell = _shell(ui_shells, "rounds", "comms", "sessions")
    kit.seed(shell, "checkout", target="headless", values={"name": "Checkout replay"},
             cwd=cwd)
    # Equal timestamps put the ended entry just after its launch with the same clock label.
    _end(shell, "checkout", at=store.parse_time(kit.launched(shell, "checkout").created_at))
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


TILE_LINES = """() => {
  const tiles = [...document.querySelectorAll("#moxi-side-right .moxi-tile")];
  if (tiles.length !== 3) return null;
  const rows = [];
  for (const tile of tiles) {
    const label = tile.querySelector(".moxi-tile-label");
    const figure = tile.querySelector(".moxi-tile-figure");
    const words = tile.querySelector(".moxi-tile-words");
    if (label === null || figure === null || words === null) return null;
    const tileBox = tile.getBoundingClientRect();
    const labelBox = label.getBoundingClientRect();
    rows.push({
      label: label.textContent,
      lines: label.getClientRects().length,
      labelLeft: labelBox.left, labelRight: labelBox.right,
      tileLeft: tileBox.left, tileRight: tileBox.right,
      figureTop: figure.getBoundingClientRect().top,
      wordsTop: words.getBoundingClientRect().top,
      wordsLines: words.getClientRects().length,
    });
  }
  return rows;
}"""


def _tile_lines(page):
    """Read all three tiles in one poll once each has its label, figure and caption."""
    return page.wait_for_function(TILE_LINES).json_value()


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


LAUNCH_BOXES = r"""(withPlain) => {
  const panel = document.querySelector("#moxi-side-right");
  const line = panel?.querySelector('[data-item="launcher:launch/checkout"]');
  const row = line?.querySelector("a");
  const title = row?.querySelector(".moxi-feed-title");
  const name = row?.querySelector(".moxi-feed-name");
  const badge = row?.querySelector("moxi-ui-harness");
  const time = row?.querySelector(".moxi-feed-time");
  const words = row?.querySelector(".moxi-feed-words");
  if (!panel || !line || !row || !title || !name || !badge || !time || !words) return null;
  const mark = badge.shadowRoot?.querySelector('[role="img"]');
  if (!mark || !badge.getClientRects().length) return null;

  let plain = null;
  if (withPlain) {
    const ended = line.nextElementSibling;
    const endedTitle = ended?.querySelector(".moxi-feed-title");
    const endedTime = ended?.querySelector(".moxi-feed-time");
    const endedWords = ended?.querySelector(".moxi-feed-words");
    if (ended?.dataset.kind !== "ended" || !endedTitle || !endedTime || !endedWords) return null;
    const titleBox = endedTitle.getBoundingClientRect();
    plain = {
      h: ended.getBoundingClientRect().height,
      titleX: titleBox.left,
      titleY: titleBox.top,
      timeY: endedTime.getBoundingClientRect().top,
      fontSize: getComputedStyle(endedWords).fontSize,
    };
  }
  const box = (el) => el.getBoundingClientRect().toJSON();
  const wordsStyle = getComputedStyle(words);
  const wordsRange = document.createRange();
  wordsRange.selectNodeContents(words);
  const wordsLines = new Set(Array.from(wordsRange.getClientRects(), rect => rect.top)).size;
  wordsRange.setEnd(words.firstChild, words.textContent.split(/\s/u, 1)[0].length);
  return {
    panel: box(panel), line: box(line), row: box(row), time: box(time),
    title: box(title), name: box(name), badge: box(badge), mark: box(mark), words: box(words), plain,
    nameScroll: name.scrollWidth, nameClient: name.clientWidth,
    wordsScroll: words.scrollWidth, wordsClient: words.clientWidth,
    wordsLines, firstWordWidth: wordsRange.getBoundingClientRect().width,
    wordsEllipsis: wordsStyle.textOverflow === "ellipsis" && wordsStyle.overflowX === "hidden",
    fontFamily: wordsStyle.fontFamily,
    fontSize: wordsStyle.fontSize,
  };
}"""


def _launch_boxes(page, *, with_plain=False):
    """Read the live launch and its parts together, retrying if a redraw removes any."""
    return page.wait_for_function(LAUNCH_BOXES, arg=with_plain).json_value()


def _assert_launch_line(boxes):
    row, line, panel = boxes["row"], boxes["line"], boxes["panel"]
    time, name, badge, words = boxes["time"], boxes["name"], boxes["badge"], boxes["words"]
    assert line["height"] <= 36, boxes
    assert row["right"] <= line["right"] <= panel["right"], boxes
    assert badge["width"] == boxes["mark"]["width"] == 20, boxes
    assert boxes["mark"]["left"] == badge["left"], boxes
    assert name["right"] <= badge["left"] < badge["right"] <= row["right"], boxes
    for part in (time, name, badge, words):
        assert row["left"] <= part["left"] <= part["right"] <= row["right"] + 0.5, boxes
        assert line["top"] <= part["top"] <= part["bottom"] <= line["bottom"], boxes
    for before, after in ((time, name), (name, badge), (badge, words)):
        assert before["right"] <= after["left"] + 0.5, boxes
    assert badge["left"] > time["right"], boxes
    assert badge["top"] < time["bottom"], boxes
    assert badge["top"] < name["bottom"] and badge["bottom"] > name["top"], boxes
    assert abs((badge["top"] + badge["height"] / 2) - (name["top"] + name["height"] / 2)) <= 8, boxes
    _near(words["top"], name["top"], "words line")


def test_home_keeps_launch_badge_beside_title(ui_shells, ui_contexts):
    shell, page = _populated(ui_shells, ui_contexts, width=1280)
    side = page.locator("#moxi-side-right")
    try:
        launch = side.get_by_role("link", name=re.compile(r"Checkout replay claude headless · orchard"))
        title = launch.get_by_text("Checkout replay", exact=True)
        expect(launch).to_be_visible()
        page.evaluate("() => document.fonts.ready.then(() => {})")
        font_family = _launch_boxes(page, with_plain=True)["fontFamily"]
        for width in (1280, 1440, 1920):
            page.set_viewport_size({"width": width, "height": 900})
            expect(title).to_be_visible()
            boxes = _launch_boxes(page, with_plain=True)
            _assert_launch_line(boxes)
            assert boxes["nameScroll"] == boxes["nameClient"], (width, boxes)
            assert boxes["wordsLines"] == 1, (width, boxes)
            assert boxes["words"]["right"] <= boxes["row"]["right"] + 0.5, (width, boxes)
            assert boxes["wordsEllipsis"], (width, boxes)
            if boxes["wordsScroll"] > boxes["wordsClient"]:
                assert 0 < boxes["firstWordWidth"] <= boxes["wordsClient"], (width, boxes)
            assert boxes["fontFamily"] == font_family, (width, boxes)
            plain = boxes["plain"]
            assert plain["h"] <= 36, (width, plain)
            _near(plain["titleY"], plain["timeY"], f"plain title line at {width}")
            assert boxes["title"]["left"] == pytest.approx(plain["titleX"], abs=1), (width, boxes)
            assert boxes["fontSize"] == plain["fontSize"], (width, boxes)
    finally:
        kit.end(shell, "checkout")


def test_home_keeps_short_launch_words_whole(ui_shells, ui_contexts):
    shell, page = _populated(ui_shells, ui_contexts, width=1280, cwd="/")
    side = page.locator("#moxi-side-right")
    try:
        launch = side.get_by_role("link", name=re.compile(r"Checkout replay claude headless$"))
        expect(launch.get_by_text("headless", exact=True)).to_be_visible()
        page.evaluate("() => document.fonts.ready.then(() => {})")
        boxes = _launch_boxes(page)
        _assert_launch_line(boxes)
        assert boxes["wordsLines"] == 1, boxes
        assert 0 < boxes["wordsScroll"] <= boxes["wordsClient"], boxes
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

    boxes = _launch_boxes(page)
    assert boxes["panel"]["width"] == pytest.approx(panel_width_px, abs=1)
    _assert_launch_line(boxes)
    assert 0 < boxes["nameClient"] < boxes["nameScroll"], boxes
    assert boxes["wordsClient"] == 0 < boxes["wordsScroll"], boxes
    assert boxes["wordsEllipsis"], boxes
    title = launch.get_by_text(name, exact=True)
    expect(title).to_have_css("overflow-x", "hidden")
    expect(title).to_have_css("text-overflow", "ellipsis")
