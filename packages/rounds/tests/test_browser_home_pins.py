"""rounds' round pins on Home's left side in a browser, through a real shell of only ui and
rounds that starts rounds' real page server, over `page_kit`'s rounds. A round found in
the shell's finder pins; its row says its step, follows the step as the board's topic
moves it with no reload, and is greyed with `closed` once the round closes. A round with
questions waiting on the operator says how many, in amber. A round the board doesn't hold
shows the label the shell stored. A short pin keeps its name and fact on one line and a
long one wraps with nothing cut off. Five pins and the finder share one read of the board
and one subscription, counted at the pin component's own client."""

from __future__ import annotations

import json
import re

import pytest
from playwright.sync_api import expect

import page_kit
from moxi import modules
from moxi_rounds import freezing, opening
from page_kit import BUSY, FRESH, SHUT, SMALL

_browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
press, settled = _browser.press, _browser.settled

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]

#: The modules the shell keeps: ui and rounds alone.
ONLY = ("ui", "rounds")
_FIRST_PAGE_MS = 60_000
#: A round of a long name, as a real one may be.
LONG = "kestrel/a-round-with-a-very-long-name-that-keeps-on-going-past-the-side"


def _leave_out() -> list[str]:
    return [found.name for found in modules.scan() if found.name not in ONLY]


@pytest.fixture
def shell(ui_shells):
    """A shell of ui and rounds over `page_kit`'s rounds; each test pins anew."""
    shell = ui_shells(leave_out=_leave_out())
    with page_kit.under(shell):
        page_kit.seed(page_kit.shell_home(shell) / "notes")
    return shell


def _home(page, width: int = 1280) -> None:
    page.set_viewport_size({"width": width, "height": 900})
    page.goto("/m/ui/")
    expect(page.locator("moxi-ui-home")).to_be_attached()
    settled(page, wait_ms=_FIRST_PAGE_MS)


def _add(shell, *keys: str) -> None:
    session = shell.session()
    for key in keys:
        status, _ = session.post("/m/ui/api/pin", {"act": "add", "kind": "round", "key": key,
                                                   "label": f"Stored {key}"})
        assert status == 200


def _row(page, key: str):
    return page.locator("#moxi-side-left .moxi-pinned-row").filter(
        has=page.locator(f'moxi-rounds-round-pin[key="{key}"]'))


def _block(page, key: str):
    return page.locator(f'#moxi-side-left moxi-rounds-round-pin[key="{key}"]')


def _fact(page, key: str):
    return _block(page, key).locator(".fact")


def _rounds_dir(shell):
    return page_kit.shell_home(shell) / "notes" / "rounds"


def test_a_round_found_in_the_finder_pins_follows_its_step_and_greys_once_closed(shell, ui_contexts):
    page = ui_contexts(shell).pages[0]
    _home(page)
    expect(page.locator("#moxi-side-left .moxi-pinned")).to_contain_text(
        "Nothing pinned yet. Pin a round to keep it here.")
    press(page.get_by_role("button", name="Pin something", exact=True))
    finder = page.get_by_role("dialog", name="Pin something")
    group = finder.get_by_role("group", name="Rounds")
    expect(group).to_be_visible()
    # The open rounds first, in the board's order, then the closed one; the rounds are of
    # two projects, so each is named with its project.
    expect(group.get_by_role("option").filter(has_text=SHUT)).to_be_visible()
    names = group.get_by_role("option").evaluate_all(
        "(options) => options.map((one) => one.textContent.trim())")
    assert [one for one in names if one.startswith(SHUT)] and names[-1].startswith(SHUT), names
    assert not [one for one in names if "broken" in one], names
    page.keyboard.type("ledger")
    expect(group.get_by_role("option")).to_have_count(1)
    page.keyboard.press("Enter")
    expect(finder).to_have_count(0)
    expect(page.locator("moxi-ui-toasts .toast", has_text=f"Pinned {FRESH}.")).to_have_count(1)
    expect(_block(page, FRESH).locator(".name")).to_have_text(FRESH)
    expect(_fact(page, FRESH)).to_have_text(re.compile(r"^design\b"))
    expect(_block(page, FRESH).locator("moxi-ui-mark")).not_to_have_attribute("state", "yours")
    # Its design is frozen: the topic moves the round on, and the row says its new step.
    with page_kit.under(shell):
        page_kit.design(_rounds_dir(shell) / "ledger", FRESH, page_kit.stage("B1"))
        freezing.freeze(FRESH, by="lead")
    expect(_fact(page, FRESH)).not_to_have_text(re.compile(r"^design\b"), timeout=30_000)
    # It closes: greyed, `closed` with the day, the plain `off` mark, still pinned.
    with page_kit.under(shell):
        page_kit.append(_rounds_dir(shell) / "ledger", "round.closed")
    expect(_block(page, FRESH)).to_have_attribute("data-closed", "", timeout=30_000)
    expect(_fact(page, FRESH)).to_have_text(re.compile(r"^closed "))
    expect(_block(page, FRESH).locator("moxi-ui-mark")).to_have_attribute("state", "off")
    dim, name = _block(page, FRESH).evaluate("""(block) => {
      const probe = document.createElement("span");
      probe.style.color = "var(--moxi-text-dim)";
      block.shadowRoot.append(probe);
      const dim = getComputedStyle(probe).color;
      probe.remove();
      return [dim, getComputedStyle(block.shadowRoot.querySelector(".name")).color];
    }""")
    assert name == dim
    expect(_row(page, FRESH)).to_have_count(1)
    assert page.evaluate("performance.getEntriesByType('navigation').length") == 1


def test_a_round_with_questions_waiting_says_how_many_in_amber(shell, ui_contexts):
    _add(shell, BUSY, SMALL)
    page = ui_contexts(shell).pages[0]
    _home(page)
    waits = _block(page, BUSY).locator(".waits")
    expect(waits).to_have_text("2 questions")
    expect(_block(page, BUSY).locator("moxi-ui-mark")).to_have_attribute("state", "yours")
    amber = _block(page, BUSY).evaluate("""(block) => {
      const probe = document.createElement("span");
      probe.style.color = "var(--moxi-state-yours)";
      block.shadowRoot.append(probe);
      const color = getComputedStyle(probe).color;
      probe.remove();
      return color;
    }""")
    assert waits.evaluate("(one) => getComputedStyle(one).color") == amber
    # The other is in a check that failed, and says so as the Rounds page does.
    expect(_fact(page, SMALL)).to_have_text(re.compile(r"^check of B1: "))
    expect(_block(page, SMALL).locator(".waits")).to_have_count(0)


def test_a_round_the_board_does_not_hold_shows_its_stored_label(shell, ui_contexts):
    _add(shell, "kestrel/never-was")
    page = ui_contexts(shell).pages[0]
    _home(page)
    row = _row(page, "kestrel/never-was")
    expect(row).to_contain_text("Stored kestrel/never-was")
    expect(row).to_contain_text("not found")


def _rects(page, key: str) -> dict:
    return _block(page, key).evaluate("""(block) => {
      const box = (one) => { const r = one.getBoundingClientRect();
        return {top: r.top, bottom: r.bottom, left: r.left, right: r.right}; };
      return {block: box(block), name: box(block.shadowRoot.querySelector(".name")),
              fact: box(block.shadowRoot.querySelector(".fact"))};
    }""")


def test_a_short_pin_keeps_its_name_and_fact_on_one_line_and_a_long_one_wraps(shell, ui_contexts):
    with page_kit.under(shell):
        opening.open_round(LONG, description="a round of a long name", by="planner")
    _add(shell, SMALL, LONG)
    page = ui_contexts(shell).pages[0]
    _home(page)
    expect(_fact(page, SMALL)).not_to_have_text("")
    expect(_fact(page, LONG)).not_to_have_text("")
    short = _rects(page, SMALL)
    assert abs(short["name"]["top"] - short["fact"]["top"]) <= 2, short
    long = _rects(page, LONG)
    assert long["fact"]["top"] > long["name"]["top"], long
    assert long["fact"]["bottom"] <= long["block"]["bottom"] + 2, long
    assert long["fact"]["right"] <= long["block"]["right"] + 2, long


def test_five_pins_and_the_finder_share_one_read_and_one_subscription(shell, ui_contexts):
    def board():
        status, value = shell.session().get("/m/rounds/api/rounds")
        assert status == 200, value
        return value if "rounds" in value else None

    board = page_kit.wait_for(board, 60, what="rounds' first whole board")
    stub = f"""window.__pinProbe = {{reads: 0, subs: 0, unsubs: 0, topics: []}};
const board = {json.dumps(board)};
export async function api() {{ window.__pinProbe.reads += 1; return {{status: 200, data: board}}; }}
export function gateway() {{ return false; }}
export function subscribe(module, topic, cb) {{
  window.__pinProbe.subs += 1; window.__pinProbe.topics.push(topic);
  return () => {{ window.__pinProbe.unsubs += 1; }};
}}
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const times = {{
  clock: () => "", near: () => "", moment: () => "", day: () => "",
  date: (at) => {{ const d = new Date(at); return `${{MONTHS[d.getUTCMonth()]}} ${{d.getUTCDate()}}`; }},
  timeOfDay: (text) => text, parseTimeOfDay: (text) => text,
}};"""
    context = ui_contexts(shell)
    page = context.new_page()
    page.route("**/m/ui/client.js", lambda route: route.fulfill(
        status=200, content_type="application/javascript", body=stub))
    page.route("**/pin-probe", lambda route: route.fulfill(
        status=200, content_type="text/html",
        body="<!doctype html><body><script type=\"module\">"
             "window.__ready = import('/m/rounds/round-pin.js');</script>"))
    page.goto("/pin-probe")
    page.wait_for_function("() => window.__pinProbe !== undefined")
    keys = [BUSY, FRESH, SHUT, SMALL, "kestrel/never-was"]
    page.evaluate("""async (keys) => {
      await window.__ready;
      window.__options = null;
      window.addEventListener("moxi-pin-options", (event) => { window.__options = event.detail; });
      const pin = (key) => { const one = document.createElement("moxi-rounds-round-pin");
        one.setAttribute("key", key); document.body.append(one); };
      pin(keys[0]);
    }""", keys)
    page.wait_for_function("""() => window.__pinProbe.reads === 1 && window.__pinProbe.subs === 1
                              && document.querySelector('moxi-rounds-round-pin')
                                   .shadowRoot.querySelector('.fact')?.textContent !== ''""")
    page.evaluate("""(keys) => {
      for (const key of keys.slice(1)) { const one = document.createElement("moxi-rounds-round-pin");
        one.setAttribute("key", key); document.body.append(one); }
      const finder = document.createElement("moxi-rounds-round-pin");
      finder.setAttribute("find", ""); document.body.append(finder);
    }""", keys)
    page.wait_for_function("""() => window.__options !== null && window.__options.items.length > 0
                              && document.querySelectorAll('moxi-rounds-round-pin').length === 6""")
    page.wait_for_timeout(200)
    probe = page.evaluate("window.__pinProbe")
    assert probe == {"reads": 1, "subs": 1, "unsubs": 0, "topics": ["rounds"]}, probe
    page.evaluate("() => document.body.replaceChildren()")
    page.wait_for_function("() => window.__pinProbe.unsubs === 1")
