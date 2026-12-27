"""rounds' round pins on Home's left side in a browser, through a real shell of only ui and
rounds that starts rounds' real page server, over `page_kit`'s rounds. A round found in
the shell's finder pins; its row says its step, follows the step as the board's topic
moves it with no reload, and is greyed with `closed` once the round closes. A round with
questions waiting on the operator says how many, in amber. A round the board doesn't hold
shows the label the shell stored. Five pins and the finder make one read of the board, as
one pin does."""

from __future__ import annotations

import collections
import re
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect

import page_kit
from moxi import modules
from moxi_rounds import freezing
from page_kit import BUSY, FRESH, SHUT, SMALL

_browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
press, settled = _browser.press, _browser.settled

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]

#: The modules the shell keeps: ui and rounds alone.
ONLY = ("ui", "rounds")
_FIRST_PAGE_MS = 60_000
#: The board's route, which every pin and the finder share.
ROUNDS = "/m/rounds/api/rounds"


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


def _reads(page) -> list[str]:
    seen: list[str] = []
    page.on("request", lambda request: seen.append(urlsplit(request.url).path))
    return seen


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


def test_five_pins_and_the_finder_make_the_reads_of_one_pin(shell, ui_contexts):
    made = []
    for keys in ((BUSY,), (BUSY, FRESH, SHUT, SMALL, "kestrel/never-was")):
        session = shell.session()
        for key in (BUSY, FRESH, SHUT, SMALL, "kestrel/never-was"):
            session.post("/m/ui/api/pin", {"act": "remove", "kind": "round", "key": key})
        _add(shell, *keys)
        page = ui_contexts(shell).pages[0]
        seen = _reads(page)
        _home(page)
        expect(page.locator("#moxi-side-left .moxi-pinned-row")).to_have_count(len(keys))
        expect(_fact(page, BUSY)).not_to_have_text("")
        press(page.get_by_role("button", name="Pin something", exact=True))
        expect(page.get_by_role("dialog", name="Pin something").get_by_role(
            "group", name="Rounds").get_by_role("option").first).to_be_visible()
        page.keyboard.press("Escape")
        page.wait_for_timeout(1000)
        made.append(collections.Counter(path for path in seen if path.startswith("/m/rounds/")))
        page.close()
    assert made[0][ROUNDS] >= 1 and made[0][ROUNDS] == made[1][ROUNDS], made
    assert made[0] == made[1], made
