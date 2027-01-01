"""sessions' window block in a browser, placed as another module's page places it, through
a real shell that starts sessions' real page server: the contract check, reading only
sessions' own routes; the session's view; a subagent opened in the block itself, with
Back; a Claude Code subagent named by the `agent` attribute, and a Codex one, a session of
its own; `archived` on every read, and the usual address on the link when the answer came
from an archive folder; a session the page server can't find, shown with sessions' line;
the state the block tells its page; a moment, marked, scrolled to once and paged both ways
up to 480 records a side; the link that opens
sessions' page at the session's route; and the 360 px width check.

The records are written by `moxi_sessions.testing`'s builders under the roots the shell's
environment names (see `browser_seed`).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
from playwright.sync_api import expect

from browser_seed import AGENT, CHILD_THREAD, SESSION, THREAD, TURNS, seed, shell_options
from moxi_sessions.testing import ClaudeTranscript
from moxi_sessions.testing.claude import START
from test_browser_list import in_zone

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' block is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory) -> dict:
    return shell_options(tmp_path_factory.mktemp("harnesses"))


@pytest.fixture(scope="module")
def seeded(ui_shell) -> dict[str, str]:
    # Times are shown in the zone the shell's time setting names.
    in_zone(ui_shell)
    return seed(ui_shell.env)


#: A Claude Code session of one turn of `CALLS` tool calls, each with its result.
MOMENT = "0190b000-0000-7000-8000-00000000d0e1"
CALLS = 600
#: The tool call the moment names, by its place among the calls.
CALL = 300


@pytest.fixture(scope="module")
def moment(seeded, ui_shell) -> float:
    """Writes `MOMENT`; returns the time of call `CALL`, one record a second."""
    t = ClaudeTranscript(Path(ui_shell.env["CLAUDE_CONFIG_DIR"]) / "projects", session_id=MOMENT)
    t.user("look at every file")
    req = t.request()
    at = None
    for i in range(CALLS):
        call = req.tool_use("Read", {"file_path": f"/work/project/f{i}.md"})
        if i == CALL:
            at = START + (len(t.lines) - 1) * t.step
        t.tool_result(call, f"file {i}")
    req.text("read them all")
    t.write()
    return at


#: Counts each scroll a block asks for, in `window.__scrolls`.
_JS_COUNT_SCROLLS = """() => {
  window.__scrolls = 0;
  const own = Element.prototype.scrollIntoView;
  Element.prototype.scrollIntoView = function (...args) {
    window.__scrolls += 1;
    return own.apply(this, args);
  };
}"""


def _placed_at(page, ui_component_check, at: float, kind: str = "tool"):
    page.evaluate(_JS_COUNT_SCROLLS)
    block = ui_component_check(page, "sessions", "window",
                               {"harness": "claude", "session": MOMENT, "at": str(at),
                                "kind": kind}, keep=True).locator
    expect(block.locator('section[data-part="window"]')).to_have_attribute("data-state", "up")
    return block


def _read(page, block, action: str) -> None:
    with page.expect_response(lambda answer: "/m/sessions/api/window?" in answer.url):
        block.locator(f'[data-action="{action}"]').click()
    expect(block.get_by_role("button", name="Refresh")).to_be_enabled()


def texts(block, role: str):
    return block.locator(f'li.msg[data-role="{role}"][data-reasoning="false"] [data-line="text"]')


@pytest.mark.parametrize(("attrs", "route"), [
    ({"harness": "claude", "session": SESSION},
     f"/m/sessions/api/window?harness=claude&session={SESSION}&with_state=1"),
    ({"harness": "claude", "session": SESSION, "agent": AGENT},
     f"/m/sessions/api/window?harness=claude&session={SESSION}&agent={AGENT}&with_state=1"),
    ({"harness": "codex", "session": THREAD},
     f"/m/sessions/api/subagents?harness=codex&session={THREAD}"),
    ({"harness": "claude", "session": SESSION, "archived": "true"},
     f"/m/sessions/api/window?harness=claude&session={SESSION}&archived=1&with_state=1"),
    ({"harness": "claude", "session": SESSION, "archived": "true"},
     f"/m/sessions/api/subagents?harness=claude&session={SESSION}&archived=1"),
])
def test_the_block_keeps_the_contract(seeded, ui_contexts, ui_times, ui_component_check, attrs, route):
    page = ui_times.context().pages[0]
    check = ui_component_check(page, "sessions", "window", attrs)
    assert check.element == "moxi-sessions-window"
    assert any(url.endswith(route) for url in check.requests), check.requests
    ui_times.check(page)


def test_the_block_shows_the_sessions_last_turns(seeded, ui_contexts, ui_times, ui_component_check):
    page = ui_times.context().pages[0]
    block = ui_component_check(page, "sessions", "window",
                               {"harness": "claude", "session": SESSION}, keep=True).locator
    view = block.locator('section[data-part="window"]')
    expect(view).to_have_attribute("data-state", "up")
    expect(view.locator("h2")).to_have_text("fix the tests")
    expect(texts(block, "user")).to_have_text([f"turn {n}" for n in range(TURNS - 5, TURNS)])
    expect(block.locator('section[data-part="subagents"]')).to_have_attribute("data-state",
                                                                            "listed")
    ui_times.check(page)


def test_a_subagent_opens_in_the_block_and_back_returns(seeded, ui_contexts, ui_times, ui_component_check):
    page = ui_times.context().pages[0]
    block = ui_component_check(page, "sessions", "window",
                               {"harness": "claude", "session": SESSION}, keep=True).locator
    url = page.url
    block.locator(f'li[data-agent="{AGENT}"]').get_by_role("button",
                                                           name="general-purpose").click()
    view = block.locator('section[data-part="window"]')
    expect(view.locator('[data-field="agent"]')).to_have_text(AGENT)
    expect(texts(block, "user")).to_have_text(["look into it"])
    assert page.url == url
    block.get_by_role("button", name="Back").click()
    expect(view.locator("h2")).to_have_text("fix the tests")
    expect(block.get_by_role("button", name="Back")).to_have_count(0)
    ui_times.check(page)


def test_the_agent_attribute_opens_a_claude_subagent(seeded, ui_contexts, ui_times, ui_component_check):
    page = ui_times.context().pages[0]
    block = ui_component_check(page, "sessions", "window",
                               {"harness": "claude", "session": SESSION, "agent": AGENT},
                               keep=True).locator
    expect(texts(block, "user")).to_have_text(["look into it"])
    expect(block.locator('section[data-part="subagents"]')).to_have_count(0)
    ui_times.check(page)


MISSING = "This session's transcript isn't in any folder Sessions reads."
#: Collects every state the blocks tell the page, oldest first, in `window.__said`.
_JS_LISTEN = """() => {
  window.__said = [];
  document.addEventListener("moxi-window-state", (event) => window.__said.push(event.detail));
}"""


def said(page) -> list[dict]:
    return page.evaluate("() => window.__said")


def test_the_agent_attribute_opens_a_codex_subagent_as_its_own_session(
        seeded, ui_contexts, ui_times, ui_component_check):
    page = ui_times.context().pages[0]
    block = ui_component_check(page, "sessions", "window",
                               {"harness": "codex", "session": THREAD, "agent": CHILD_THREAD},
                               keep=True).locator
    view = block.locator('section[data-part="window"]')
    expect(view).to_have_attribute("data-state", "up")
    expect(view.locator('[data-field="session"]')).to_have_text(CHILD_THREAD)
    expect(texts(block, "user")).to_have_text(["explore"])
    expect(block.get_by_role("link", name="Open in Sessions")).to_have_attribute(
        "href", f"/m/sessions/codex/{CHILD_THREAD}")
    ui_times.check(page)


def test_an_archived_block_reads_a_live_session_as_its_own(seeded, ui_contexts, ui_times,
                                                          ui_component_check):
    page = ui_times.context().pages[0]
    block = ui_component_check(page, "sessions", "window",
                               {"harness": "claude", "session": SESSION, "archived": "true"},
                               keep=True).locator
    expect(texts(block, "user")).to_have_text([f"turn {n}" for n in range(TURNS - 5, TURNS)])
    # A live folder answered; the link is the usual address, as it is for an archived one.
    expect(block.get_by_role("link", name="Open in Sessions")).to_have_attribute(
        "href", f"/m/sessions/claude/{SESSION}")
    ui_times.check(page)


def _from_an_archive(route) -> None:
    """Answers `/api/window` with the page server's own answer, as an archive folder's."""
    answer = route.fetch()
    body = answer.json()
    if "records" in body:
        body["archive_root"] = "/older/claude-projects"
    route.fulfill(response=answer, json=body)


@pytest.mark.parametrize(("attrs", "href"), [
    ({"harness": "claude", "session": SESSION, "archived": "true"},
     f"/m/sessions/claude/{SESSION}"),
    ({"harness": "claude", "session": SESSION, "agent": AGENT, "archived": "true"},
     f"/m/sessions/claude/{SESSION}/{AGENT}"),
])
def test_an_archived_answer_links_the_usual_address(
        seeded, ui_contexts, ui_times, ui_component_check, attrs, href):
    page = ui_times.context().pages[0]
    page.route("**/m/sessions/api/window?*", _from_an_archive)
    block = ui_component_check(page, "sessions", "window", attrs, keep=True).locator
    expect(block.locator('section[data-part="window"]')).to_have_attribute("data-state", "up")
    expect(block.get_by_role("link", name="Open in Sessions")).to_have_attribute("href", href)
    ui_times.check(page)


def test_a_session_the_page_server_cannot_find_shows_why(seeded, ui_contexts, ui_times, ui_component_check):
    page = ui_times.context().pages[0]
    page.evaluate(_JS_LISTEN)
    block = ui_component_check(page, "sessions", "window",
                               {"harness": "codex", "session": "nosuch"}, keep=True).locator
    view = block.locator('section[data-part="window"]')
    expect(view).to_have_attribute("data-state", "missing")
    expect(view.locator('[data-line="missing"]')).to_have_text(MISSING)
    page.wait_for_function("() => window.__said.length > 0")
    assert said(page) == [{"state": "missing", "line": MISSING}]
    ui_times.check(page)


def test_the_block_tells_its_page_once_per_state(seeded, ui_contexts, ui_times, ui_component_check):
    page = ui_times.context().pages[0]
    page.evaluate(_JS_LISTEN)
    block = ui_component_check(page, "sessions", "window",
                               {"harness": "claude", "session": SESSION}, keep=True).locator
    view = block.locator('section[data-part="window"]')
    expect(view).to_have_attribute("data-state", "up")
    page.wait_for_function("() => window.__said.length > 0")
    with page.expect_response(lambda answer: "/m/sessions/api/window?" in answer.url):
        block.get_by_role("button", name="Refresh").click()
    expect(block.get_by_role("button", name="Refresh")).to_be_enabled()
    expect(view).to_have_attribute("data-state", "up")
    # A read that leaves the state as it was tells the page nothing.
    assert said(page) == [{"state": "shown", "line": None}]
    ui_times.check(page)


def test_a_moment_is_marked_and_scrolled_to_once(moment, ui_contexts, ui_times, ui_component_check):
    page = ui_times.context().pages[0]
    block = _placed_at(page, ui_component_check, moment)
    records = block.locator('ol[data-part="records"] > li')
    here = block.locator('li[data-here="true"]')
    expect(here).to_have_count(1)
    expect(here).to_contain_text(f"f{CALL}.md")
    expect(here.locator('[data-line="here"]')).to_have_text("The moment you opened")
    expect(records).to_have_count(61)
    expect(here).to_be_in_viewport()
    style = here.evaluate("(el) => { const s = getComputedStyle(el); "
                          "return [s.borderTopWidth, s.borderTopStyle, s.backgroundColor]; }")
    assert style[0] == "1px" and style[1] == "solid"
    assert style[2] not in ("rgba(0, 0, 0, 0)", "transparent")
    assert page.evaluate("() => window.__scrolls") == 1
    _read(page, block, "refresh")
    expect(here).to_contain_text(f"f{CALL}.md")
    assert page.evaluate("() => window.__scrolls") == 1
    ui_times.check(page)


def test_a_moment_pages_both_ways_and_keeps_its_mark(moment, ui_contexts, ui_times, ui_component_check):
    page = ui_times.context().pages[0]
    block = _placed_at(page, ui_component_check, moment)
    records = block.locator('ol[data-part="records"] > li')
    here = block.locator('li[data-here="true"]')
    expect(records).to_have_count(61)
    _read(page, block, "show-earlier")
    expect(records).to_have_count(121)
    _read(page, block, "show-later")
    expect(records).to_have_count(181)
    expect(here).to_contain_text(f"f{CALL}.md")
    # Each page reads more records; none scrolls the reader back to the moment.
    assert page.evaluate("() => window.__scrolls") == 1
    ui_times.check(page)


def test_a_side_at_480_with_more_to_come_opens_sessions_for_the_rest(
        moment, ui_contexts, ui_times, ui_component_check):
    page = ui_times.context().pages[0]
    block = _placed_at(page, ui_component_check, moment)
    records = block.locator('ol[data-part="records"] > li')
    for _ in range(8):
        _read(page, block, "show-earlier")
    # 300 calls and their results, and the turn's first line, are before the call.
    expect(records).to_have_count(480 + 1 + 30)
    rest = block.get_by_role("link", name="Open in Sessions for the rest")
    expect(rest).to_have_count(1)
    expect(rest).to_have_attribute("data-side", "earlier")
    expect(rest).to_have_attribute("href", f"/m/sessions/claude/{MOMENT}")
    expect(block.locator('[data-action="show-earlier"]')).to_have_count(0)
    expect(block.locator('[data-action="show-later"]')).to_have_count(1)
    ui_times.check(page)


def test_a_moment_at_the_sessions_start_says_so(moment, ui_contexts, ui_times, ui_component_check):
    page = ui_times.context().pages[0]
    block = _placed_at(page, ui_component_check, START - 100, kind="user")
    expect(block.locator('li[data-here="true"]')).to_contain_text("look at every file")
    expect(block.locator('[data-line="start"]')).to_have_count(1)
    expect(block.locator('[data-action="show-earlier"]')).to_have_count(0)
    expect(block.locator('[data-action="show-later"]')).to_have_count(1)
    ui_times.check(page)


def test_a_block_without_a_moment_marks_nothing(seeded, ui_contexts, ui_times, ui_component_check):
    page = ui_times.context().pages[0]
    page.evaluate(_JS_COUNT_SCROLLS)
    block = ui_component_check(page, "sessions", "window",
                               {"harness": "claude", "session": SESSION}, keep=True).locator
    expect(texts(block, "user")).to_have_text([f"turn {n}" for n in range(TURNS - 5, TURNS)])
    expect(block.locator('[data-here="true"]')).to_have_count(0)
    expect(block.locator('[data-action="show-earlier"]')).to_have_count(0)
    expect(block.get_by_role("button", name="Earlier turns")).to_have_count(1)
    assert page.evaluate("() => window.__scrolls") == 0
    ui_times.check(page)


def test_a_moment_the_block_cannot_read_is_refused(seeded, ui_contexts, ui_times, ui_component_check):
    page = ui_times.context().pages[0]
    block = ui_component_check(page, "sessions", "window",
                               {"harness": "claude", "session": SESSION, "at": "soon"},
                               keep=True).locator
    expect(block.locator('[data-line="refused"]')).to_contain_text("is not a moment")
    ui_times.check(page)


def test_the_link_opens_the_sessions_page_at_the_route(seeded, ui_contexts, ui_times, ui_component_check):
    page = ui_times.context().pages[0]
    block = ui_component_check(page, "sessions", "window",
                               {"harness": "claude", "session": SESSION, "agent": AGENT},
                               keep=True).locator
    link = block.get_by_role("link", name="Open in Sessions")
    expect(link).to_have_attribute("href", f"/m/sessions/claude/{SESSION}/{AGENT}")
    link.click()
    expect(page).to_have_url(re.compile(re.escape(f"/m/sessions/claude/{SESSION}/{AGENT}")
                                           + "$"))
    panel = page.locator("#moxi-panel > moxi-sessions-page")
    expect(panel.locator('[data-field="agent"]')).to_have_text(AGENT)
    ui_times.check(page)


def test_the_block_fits_a_phone(seeded, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context().pages[0]
    ui_width_check(page, module="sessions", name="window",
                   attrs={"harness": "claude", "session": SESSION})
    block = page.locator("#moxi-panel moxi-sessions-window").last
    expect(block.locator('section[data-part="window"]')).to_have_attribute("data-state", "up")
    ui_width_check(page)
    ui_times.check(page)
