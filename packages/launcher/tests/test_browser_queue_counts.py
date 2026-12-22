"""The run queue block's command count in a browser, through a real shell with the caps
set in its own config: the Running header's count of the jobs in the command count, the
waiting runs and the watchers, each of its cap; on each running row the words
`queue list` prints of its place in the count and a `watcher` badge where it is one;
neither on a plain command job; no sideways scroll at 390 px with a long `waits_on`; and
a row and the header following a change of a job's mark in the launch log with no reload.
"""

from __future__ import annotations

import json
import sys

import pytest
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import queue_store
from moxi_launcher.queue_store import COUNT_WAIT
from test_counting import mark, me, running_job

pytest.importorskip("moxi_ui.testing", reason="ui is not installed")

pytestmark = [
    pytest.mark.browser,
    pytest.mark.timeout(240, method="thread"),
    pytest.mark.skipif(not sys.platform.startswith("linux"),
                       reason="browser queue checks run on Linux"),
]

#: Where the queue block stands, and the block itself on that page.
QUEUE_PAGE = "/m/ui/modules/launcher/components"
QUEUE_BLOCK = 'section[data-block="launcher.queue"] moxi-launcher-queue'

DESK = {"width": 1280, "height": 800}
NARROW = {"width": 390, "height": 844}

#: The caps set in the shell's config.
CAPS = (("queue.commands_max", "8"), ("queue.run_waits_max", "4"),
        ("queue.watchers_max", "2"))
#: What the run outside the count waits on: one long word, which must wrap at 390 px.
LONG_WAIT = "the " + "sharedbuildcachelock" * 6


def _set_caps(shell) -> None:
    for key, value in CAPS:
        done = shell.moxi("config", "set", "launcher", key, value)
        assert done.returncode == 0, done.stdout + done.stderr


def _listed_words(shell) -> dict[str, str | None]:
    """Each running job's words as `moxi launcher queue list --json` gives them."""
    done = shell.moxi("launcher", "queue", "list", "--json")
    assert done.returncode == 0, done.stdout + done.stderr
    return {row["job_id"]: row["count"] for row in json.loads(done.stdout)["running"]}


def _assert_no_overflow(page) -> None:
    metrics = page.evaluate(
        "() => ({inner: window.innerWidth, scroll: document.documentElement.scrollWidth})")
    assert metrics["scroll"] <= metrics["inner"], metrics


def test_running_header_rows_and_badge_show_the_command_count_and_follow_a_mark(
        ui_shells, ui_contexts):
    shell = ui_shells()
    _set_caps(shell)
    with kit.launch_log(shell) as conn:
        outside = running_job(conn, "outside-run",
                              count_wait={**mark(me()), "waits_on": LONG_WAIT})
        running_job(conn, "watch-apart", watcher=True, apart=True)
        running_job(conn, "plain-run")
    words = _listed_words(shell)
    assert words["outside-run"].startswith(f"outside the command count: waits for {LONG_WAIT} ")
    assert words["watch-apart"] == "a watcher, counted apart (queue.watchers_max)"

    ctx = ui_contexts(shell, viewport=DESK)
    page = ctx.pages[0]
    page.goto(QUEUE_PAGE)
    block = page.locator(QUEUE_BLOCK)
    running = block.locator('[data-section="running"]')
    counts = running.locator('h3 [data-field="counts"]')
    expect(counts).to_have_text("1 of 8 in the count · 1 of 4 waiting runs · 1 of 2 watchers")

    outside_row = running.locator('li[data-job="outside-run"]')
    expect(outside_row.locator('[data-field="meta"] [data-field="count"]')).to_have_text(
        words["outside-run"])
    expect(outside_row.locator('[data-badge="watcher"]')).to_have_count(0)

    watcher_row = running.locator('li[data-job="watch-apart"]')
    expect(watcher_row.locator('[data-field="meta"] [data-field="count"]')).to_have_text(
        words["watch-apart"])
    expect(watcher_row.locator('[data-field="meta"] .badge[data-badge="watcher"]')).to_have_text(
        "watcher")

    plain_row = running.locator('li[data-job="plain-run"]')
    expect(plain_row.locator('[data-field="meta"]')).to_be_visible()
    expect(plain_row.locator('[data-field="count"]')).to_have_count(0)
    expect(plain_row.locator('[data-badge="watcher"]')).to_have_count(0)

    page.set_viewport_size(NARROW)
    expect(outside_row.locator('[data-field="count"]')).to_be_visible()
    _assert_no_overflow(page)

    with kit.launch_log(shell) as conn:
        assert queue_store.update(conn, outside.seq, counting={COUNT_WAIT: None}) is not None
    expect(counts).to_have_text("2 of 8 in the count · 0 of 4 waiting runs · 1 of 2 watchers")
    expect(outside_row.locator('[data-field="count"]')).to_have_count(0)
    expect(watcher_row.locator('[data-field="count"]')).to_have_text(words["watch-apart"])
    _assert_no_overflow(page)
