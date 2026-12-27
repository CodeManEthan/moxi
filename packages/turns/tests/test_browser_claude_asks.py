"""A Claude Code ask in a browser, through a real shell that starts turns' real page server
and turns' own Claude Code endpoint, its runner a stand-in. Home counts the session that
waits, names it and says what it asks; turns' Home facts say it waits on you; the Live
sessions row gives the ask's own time and leads its news with it. A second ask in the
first one's place shows its own words on both, and an empty report lets both go.

The shell and the helpers are `panel_kit`'s.
"""

from __future__ import annotations

import re
import time
from datetime import datetime

import pytest
from playwright.sync_api import expect

from moxi_turns import claude_leg as leg
from panel_kit import MARKS, T, cell, claude_ask, claude_asker, full, key_of, on, open_panel, row

pytestmark = MARKS

__all__ = ["full"]

SID = "cccccccc-5555-4555-8555-555555555555"
FIRST = "git push origin main"
SECOND = "npm publish --tag next"

# Keeps the reports Home's session facts component and turns' row send.
_KEEP_FACTS = """(() => {
  window.__facts = [];
  window.__rows = [];
  window.addEventListener("moxi-home-facts", (event) => {
    if (event.composedPath()[0].localName === "moxi-turns-session-facts") window.__facts.push(event.detail);
  }, true);
  window.addEventListener("moxi-home-row", (event) => {
    if (event.composedPath()[0].localName === "moxi-turns-asks") window.__rows.push(event.detail);
  }, true);
})()"""

_YOURS = ("key => (window.__facts.at(-1)?.facts ?? []).find(f => f.key === key && f.yours"
          " && f.since) ?? null")


@pytest.fixture
def desk_panel(full, turns_env, monkeypatch):
    return on(full, monkeypatch)


def _since(fact: dict) -> float:
    return datetime.fromisoformat(fact["since"].replace("Z", "+00:00")).timestamp()


def test_a_claude_code_ask_shows_on_home_and_live_sessions_and_a_second_shows_its_own_words(
        desk_panel, ui_contexts):
    with claude_asker(SID) as (ep, runner):
        desk_panel.listed({key_of(ep)})
        claim = f"claude/{SID}"
        page = ui_contexts(desk_panel.shell, viewport={"width": 1440, "height": 900}).pages[0]
        page.add_init_script(_KEEP_FACTS)
        page.goto("/m/ui/")
        home = page.locator("moxi-ui-home-count")
        needs = home.get_by_role("button", name=re.compile(r"^\d+ needs? you$"))
        expect(home.get_by_role("heading", name="Home")).to_be_visible()
        page.wait_for_function("() => window.__facts.length > 0")
        expect(needs).to_have_count(0)

        opened = time.time()
        runner.report(leg.R_ASKS, asks=[claude_ask("L-1", FIRST, opened)])
        expect(needs).to_have_text("1 needs you")
        needs.click()
        items = home.get_by_test_id("needs").locator(".item")
        expect(items).to_have_count(1)
        expect(items.locator(".words")).to_have_text(f"asks: {FIRST}")
        expect(items.locator(".detail")).to_have_text(re.compile(f"^since {T}$"))
        expect(items.get_by_role("link", name="Open")).to_have_attribute("href", f"/m/sessions/{claim}")
        fact = page.wait_for_function(_YOURS, arg=claim).json_value()
        assert fact["words"] == "waiting on you"
        assert abs(_since(fact) - opened) < 0.01
        # Shown a second after it opened, not before: a guard's answer would flash.
        assert time.time() >= opened + 1

        live, root = open_panel(desk_panel, ui_contexts, launches=[])
        one = row(root, key_of(ep))
        expect(cell(one, "state")).to_have_text(re.compile(f"waiting since {T}"))
        expect(cell(one, "news")).to_have_text(f"asks: {FIRST}")

        # A second ask in the first one's place: its own words on both, its own time.
        again = time.time()
        runner.report(leg.R_ASKS, asks=[claude_ask("L-2", SECOND, again)])
        page.wait_for_function("words => window.__rows.at(-1)?.items?.[0]?.words === words",
                               arg=f"asks: {SECOND}")
        # Home shows the second ask a second after it opens, as it does every ask, so the
        # count may drop to none between them, which closes the list: open it again.
        expect(needs).to_have_text("1 needs you")
        if home.get_by_test_id("needs").count() == 0:
            needs.click()
        expect(items.locator(".words")).to_have_text(f"asks: {SECOND}")
        expect(cell(one, "news")).to_have_text(f"asks: {SECOND}")
        expect(cell(one, "state")).to_have_text(re.compile(f"waiting since {T}"))
        fact = page.wait_for_function(
            f"([key, first]) => {{ const f = ({_YOURS})(key); return f && f.since !== first ? f : null; }}",
            arg=[claim, fact["since"]]).json_value()
        assert abs(_since(fact) - again) < 0.01

        runner.report(leg.R_ASKS, asks=[])
        expect(needs).to_have_count(0)
        expect(home.get_by_test_id("needs")).to_have_count(0)
        page.wait_for_function(
            "key => (window.__facts.at(-1)?.facts ?? []).every(f => f.key !== key || !f.yours)", arg=claim)
        expect(cell(one, "state")).not_to_contain_text("waiting")
        expect(cell(one, "news")).not_to_have_text(re.compile("asks:"))
        live.close()


def test_live_sessions_recovers_ask_words_on_its_next_visible_redraw(desk_panel, ui_contexts):
    reads = []

    def first_read_fails(route):
        reads.append(route.request.url)
        if len(reads) == 1:
            route.fulfill(status=503, json={})
        else:
            route.continue_()

    def before(page):
        page.clock.install()
        page.route("**/m/turns/api/asks", first_read_fails)

    with claude_asker(SID) as (ep, runner):
        runner.report(leg.R_ASKS, asks=[claude_ask("L-1", FIRST, time.time() - 10)])
        desk_panel.listed({key_of(ep)})
        live, root = open_panel(desk_panel, ui_contexts, before=before)
        one = row(root, key_of(ep))
        expect(cell(one, "state")).to_have_text("waiting")
        expect(cell(one, "news")).not_to_contain_text(FIRST)
        assert len(reads) == 1

        live.clock.fast_forward(60_000)
        expect(cell(one, "news")).to_have_text(f"asks: {FIRST}")
        expect(cell(one, "state")).to_have_text(re.compile(f"waiting since {T}"))
        assert len(reads) == 2
        live.close()

