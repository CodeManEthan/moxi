"""rounds' part of Home's right side in a browser, through a real shell of only ui and
rounds that starts rounds' real page server. With a board that holds no round, the right
side shows rounds' Live tile at 0 and the feed's empty line. Over `page_kit`'s rounds,
rounds sends its Live tile, the lines with an open build, and the feed's items: the
counted questions and decisions and the build events of the last day, each with its kind
and its link to the Rounds page; a build that moves while Home is open gives the feed its
new item with no reload. The open-side test checks clipping on Home with long round names
and a full day's feed. The render test checks Home with the right side closed and the left
open on four pinned rounds, and captures it once per shot run with `--ui-shots`."""

from __future__ import annotations

import json
import time

import pytest
from playwright.sync_api import expect

import page_kit
from moxi import modules
from moxi_rounds import log, opening
from page_kit import BUSY, SHUT, SMALL

pytest.importorskip("moxi_ui.testing", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]

#: The modules the shell keeps: ui and rounds alone.
ONLY = ("ui", "rounds")
LIVE = "rounds:live"

#: Keeps every detail rounds' right section sent, in `window.panelFeeds`, heard on its way
#: down at the window, and docks the right side open.
FEEDS = """window.panelFeeds = [];
window.addEventListener("moxi-panel-feed", (event) => {
  if (event.composedPath()[0].localName === "moxi-rounds-panel-feed") window.panelFeeds.push(event.detail);
}, true);
if (localStorage.getItem("moxi-ui-panels") === null) localStorage.setItem("moxi-ui-panels",
  JSON.stringify({left: {open: false, width: 280}, right: {open: true, width: 340}}));"""

#: A long round name, as a real one may be.
LONG = "kestrel/a-round-with-a-very-long-name-that-keeps-on-going-past-the-side"


def _leave_out() -> list[str]:
    return [found.name for found in modules.scan() if found.name not in ONLY]


def _home(shell, ui_contexts, width: int = 1440, *, right_open: bool = True,
          left_open: bool = False):
    context = ui_contexts(shell)
    context.add_init_script(FEEDS)
    page = context.pages[0]
    page.set_viewport_size({"width": width, "height": 900})
    if not right_open or left_open:
        page.goto("/m/ui/settings")
        page.evaluate("""([left, right]) => localStorage.setItem("moxi-ui-panels", JSON.stringify(
          {left: {open: left, width: 280}, right: {open: right, width: 340}}))""",
                      [left_open, right_open])
    page.goto("/m/ui/")
    pose = "docked" if right_open else "strip"
    expect(page.locator("#moxi-side-right")).to_have_attribute("data-pose", pose)
    return page


def _last(page) -> dict:
    page_kit.wait_for(lambda: page.evaluate("window.panelFeeds.length > 0"), 60,
                      what="rounds' first panel feed")
    return page.evaluate("window.panelFeeds[window.panelFeeds.length - 1]")


def _figure(page, key: str):
    return page.locator(f'#moxi-side-right .moxi-tile[data-tile="{key}"] .moxi-tile-figure')


@pytest.fixture(scope="module")
def empty_shell(ui_shells):
    """A shell of ui and rounds whose rounds hold no round."""
    shell = ui_shells(leave_out=_leave_out())
    with page_kit.under(shell):
        page_kit.add_project("kestrel", page_kit.shell_home(shell) / "notes")
        page_kit.write_config(page_kit.CONFIG)
    return shell


@pytest.fixture(scope="module")
def shell(ui_shells):
    """A shell of ui and rounds over `page_kit`'s rounds."""
    shell = ui_shells(leave_out=_leave_out())
    with page_kit.under(shell):
        page_kit.seed(page_kit.shell_home(shell) / "notes")
    return shell


def test_a_board_with_no_round_shows_live_at_0_and_the_feed_s_empty_line(empty_shell, ui_contexts):
    page = _home(empty_shell, ui_contexts)
    assert _last(page) == {
        "tiles": [{"key": "live", "label": "Live", "count": 0, "words": "builds", "opens": "live"}],
        "items": []}
    expect(_figure(page, LIVE)).to_have_text("0")
    empty = page.locator("#moxi-side-right .moxi-feed-empty")
    expect(empty).to_have_text("Nothing needs you.")
    page.locator('#moxi-side-right .moxi-feed-filters [data-filter="live"]').click()
    expect(empty).to_have_text("Nothing is running.")
    page.locator('#moxi-side-right .moxi-feed-filters [data-filter="all"]').click()
    expect(empty).to_have_text("Nothing has happened in the last day.")


def test_the_side_shows_live_and_the_feed_s_questions_decisions_and_build_events(shell, ui_contexts):
    def board():
        status, value = shell.session().get("/m/rounds/api/rounds")
        assert status == 200, value
        return value if "rounds" in value else None

    board = page_kit.wait_for(board, 60, what="rounds' first whole board")
    page = _home(shell, ui_contexts)
    sent = _last(page)
    live = sum(1 for one in board["rounds"] for line in one["lines"] if line.get("building"))
    assert sent["tiles"] == [{"key": "live", "label": "Live", "count": live,
                              "words": "build" if live == 1 else "builds", "opens": "live"}]
    expect(_figure(page, LIVE)).to_have_text(str(live))
    kinds = [one["kind"] for one in sent["items"]]
    assert kinds.count("question") == len(board["counted"]["questions"])
    assert kinds.count("decision") == len(board["counted"]["decisions"])
    acts = [one for one in sent["items"] if one["kind"] in ("build", "landing")]
    assert [one["key"] for one in acts] == [f"act/{one['round']}#{one['n']}" for one in board["acts"]]
    assert all(one["href"].startswith("/m/rounds/") for one in sent["items"])
    assert {"commissioned", "dropped"} <= {one["words"] for one in acts}
    # The shell draws them, with Waiting on you beside Live.
    expect(page.locator('#moxi-side-right .moxi-tile[data-tile="ui:needs"]')).to_be_visible()
    expect(page.locator("#moxi-side-right .moxi-feed-list > li").first).to_be_visible()


def test_a_build_that_moves_while_home_is_open_gives_the_feed_its_item_with_no_reload(
        shell, ui_contexts):
    page = _home(shell, ui_contexts)
    before = {one["key"] for one in _last(page)["items"]}
    with page_kit.under(shell):
        page_kit.append(page_kit.shell_home(shell) / "notes" / "rounds" / "billing-export",
                        "build.handed_in", stage="B1", state="done", block="state: done")

    def handed() -> list[dict]:
        last = page.evaluate("window.panelFeeds[window.panelFeeds.length - 1]")
        return [one for one in last["items"] if one["key"] not in before]

    [item] = page_kit.wait_for(handed, 60, what="the handed-in build's item")
    # The rounds are of two projects, so the round is named with its project.
    assert (item["kind"], item["words"], item["title"]) == ("build", "handed in", f"{BUSY} B1")
    assert page.evaluate("performance.getEntriesByType('navigation').length") == 1
    page.locator('#moxi-side-right .moxi-feed-filters [data-filter="live"]').click()
    expect(page.locator(f'#moxi-side-right [data-item="rounds:{item["key"]}"]').or_(
        page.locator("#moxi-side-right [data-fold]")).first).to_be_attached()


def _fill_the_day(rounds_dir) -> None:
    """A round of a long name with a build's events, one every 13 minutes over the last
    day, more than the feed holds."""
    opening.open_round(LONG, description="a round of a long name", by="planner")
    round_dir = rounds_dir / LONG.partition("/")[2]
    now_s = time.time()
    for k in range(110):
        at = log.stamp(now_s - 60 * 13 * (110 - k))
        log.append(log.round_log(round_dir), "check.ran",
                   {"stage": f"B{k % 9 + 1}", "step": "check", "commit": page_kit.TIP,
                    "argv": ["true"], "exit_code": k % 3 and 1, "duration_s": 1.0,
                    "output": f"/scratch/check-{k}.log"}, by="lead", at=at)


@pytest.fixture(scope="module")
def full_shell(ui_shells):
    """A shell of ui and rounds over `page_kit`'s rounds and a full day's feed, with four
    rounds pinned: one that waits on the operator, one in a check, one closed and one of
    a long name."""
    shell = ui_shells(leave_out=_leave_out())
    with page_kit.under(shell):
        rounds_dir = page_kit.seed(page_kit.shell_home(shell) / "notes")
        _fill_the_day(rounds_dir)
    session = shell.session()
    for key in (BUSY, SMALL, SHUT, LONG):
        status, _ = session.post("/m/ui/api/pin", {"act": "add", "kind": "round", "key": key,
                                                   "label": key})
        assert status == 200
    return shell


def test_home_with_the_right_side_open_over_a_full_day_cuts_off_no_text(
        full_shell, ui_contexts, ui_clip_check):
    page = _home(full_shell, ui_contexts)
    sent = _last(page)
    assert len([one for one in sent["items"] if one["kind"] == "build"]) == 100, json.dumps(sent)[:400]
    expect(page.locator("#moxi-side-right .moxi-feed-list > li").first).to_be_visible()
    ui_clip_check(page)


@pytest.mark.render
def test_home_renders_with_the_right_side_closed_and_the_pinned_rounds_open(
        full_shell, ui_contexts, ui_render):
    page = _home(full_shell, ui_contexts, right_open=False, left_open=True)
    _last(page)
    expect(page.locator("#moxi-side-left moxi-rounds-round-pin .fact")).to_have_count(4)
    ui_render(page, module="ui", fixed_text=True)
