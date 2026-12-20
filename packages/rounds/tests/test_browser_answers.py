"""rounds' answers block in a browser, placed as another module's page places it, through
a real shell that starts rounds' real page server over `page_kit`'s rounds. The shell has
only ui, rounds and projects, so nothing is sent through comms: the page records a pick
itself. One test per job of the block: the contract check, reading only rounds' own
routes; a name's open questions with their options; one question placed alone, and one
not open; a pick and own words shown in every block of the document as they are made,
and in the Rounds page's tray; `Send N answers` sending only its own questions' drafts,
with each receipt shown; and at 390 px nothing past the edge."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

import page_kit
from moxi import modules
from moxi_rounds import asking
from page_kit import BUSY

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]

#: The modules the shell keeps: a small install.
SMALL = ("ui", "rounds", "projects")


@pytest.fixture(scope="module")
def ui_shell_options():
    return {"leave_out": [found.name for found in modules.scan() if found.name not in SMALL]}


@pytest.fixture(scope="module")
def shell(ui_shell):
    with page_kit.under(ui_shell):
        page_kit.seed(page_kit.shell_home(ui_shell) / "notes")
    return ui_shell


@pytest.fixture
def times_page(ui_times, ui_contexts):
    """Open pages with the browser and root in opposite time arrangements."""
    opened = []

    def open_(shell, **options):
        page = ui_times.context(shell, **options).pages[0]
        opened.append(page)
        return page

    yield open_
    for page in opened:
        page_kit.check_times(ui_times, page)


@pytest.fixture
def ui_page(shell, times_page):
    return times_page(shell)


def placed(ui_page, ui_component_check, attrs):
    return ui_component_check(ui_page, "rounds", "answers", attrs, keep=True,
                              tokens=("text-dim",)).locator


def card(block, holder, qid):
    return block.locator(f'.card[data-question="{holder}/{qid}"]')


def test_the_block_keeps_the_contract(shell, ui_page, ui_component_check):
    check = ui_component_check(ui_page, "rounds", "answers", {"name": "scout"},
                               tokens=("text-dim",))
    assert check.element == "moxi-rounds-answers"
    assert any(url.endswith("/m/rounds/api/rounds") for url in check.requests), check.requests


def test_a_name_holds_the_questions_it_asked_with_their_options(shell, ui_page,
                                                               ui_component_check):
    block = placed(ui_page, ui_component_check, {"name": "scout"})
    expect(block.locator('[data-line="goes"]')).to_contain_text("Answers go to scout")
    first = card(block, BUSY, "Q1")
    expect(first.locator(".question")).to_have_text("Which name does the export keep?")
    expect(first.locator(".option")).to_have_count(2)
    expect(first.locator('.option[data-key="old"]')).to_contain_text("the old name")
    expect(card(block, "kestrel", "P1")).to_contain_text("Which repo keeps the ledgers?")
    expect(block.locator('[data-action="send"]')).to_be_disabled()
    other = placed(ui_page, ui_component_check, {"name": "nobody"})
    expect(other.locator('[data-line="none"]')).to_have_text("No open questions.")


def test_one_question_alone_and_one_not_open(shell, ui_page, ui_component_check):
    block = placed(ui_page, ui_component_check, {"question": f"{BUSY}/Q1"})
    expect(block.locator(".card")).to_have_count(1)
    expect(block.locator('[data-line="goes"]')).to_have_count(0)
    gone = placed(ui_page, ui_component_check, {"question": f"{BUSY}/Q99"})
    expect(gone.locator('[data-line="none"]')).to_have_text(f"Q99 of {BUSY} is not open.")
    bad = placed(ui_page, ui_component_check, {"name": "scout", "since": "yesterday"})
    expect(bad.locator('[data-line="refused"]')).to_contain_text("since and until")


def test_a_pick_and_own_words_show_in_every_block_and_the_pages_tray(shell, ui_page,
                                                                     ui_component_check):
    ui_page.goto("/m/rounds/")
    expect(ui_page.locator("moxi-rounds-page")).to_be_attached()
    one = placed(ui_page, ui_component_check, {"name": "scout"})
    other = placed(ui_page, ui_component_check, {"question": f"{BUSY}/Q1"})
    card(one, BUSY, "Q1").locator('.option[data-key="new"]').click()
    expect(card(other, BUSY, "Q1").locator('.option[data-key="new"]')).to_have_attribute(
        "aria-pressed", "true")
    tray = ui_page.locator('moxi-rounds-page section.tray[aria-label="Your answers"]')
    expect(tray.locator(".trow")).to_have_count(1)
    expect(tray.locator(".trow")).to_contain_text("Pick new")
    card(other, BUSY, "Q1").locator("textarea").press_sequentially("Keep both")
    expect(card(one, BUSY, "Q1").locator("textarea")).to_have_value("Keep both")
    expect(card(one, BUSY, "Q1").locator('.option[aria-pressed="true"]')).to_have_count(0)
    expect(tray.locator(".trow")).to_contain_text('"Keep both"')
    card(one, BUSY, "Q1").locator("textarea").fill("")
    expect(tray).to_have_count(0)


def test_send_carries_only_its_own_questions_and_shows_each_receipt(shell, ui_page,
                                                                    ui_component_check):
    with page_kit.under(shell):
        asked = asking.ask(page_kit.FRESH, "Which day does the ledger close?", by="clerk",
                           origin=page_kit.PTR, options=("mon=Monday", "fri=Friday"))
    mine = placed(ui_page, ui_component_check, {"name": "clerk"})
    theirs = placed(ui_page, ui_component_check, {"question": f"{BUSY}/Q1"})
    card(theirs, BUSY, "Q1").locator('.option[data-key="old"]').click()
    asked_card = card(mine, page_kit.FRESH, asked.id)
    expect(asked_card).to_be_visible(timeout=30_000)
    asked_card.locator('.option[data-key="fri"]').click()
    send = mine.locator('[data-action="send"]')
    expect(send).to_have_text("Record 1 answer")
    send.click()
    expect(mine).to_contain_text("Recorded by this page", timeout=30_000)
    # The other block's draft stays in the tray, unsent.
    expect(card(theirs, BUSY, "Q1").locator('.option[data-key="old"]')).to_have_attribute(
        "aria-pressed", "true")
    expect(mine.locator('[data-line="none"]')).to_have_text("No open questions.", timeout=30_000)
    expect(mine.locator(".trow")).to_contain_text("Pick fri")


def test_at_390_px_the_block_is_within_the_edge(shell, times_page, ui_width_check):
    page = times_page(shell, viewport={"width": 390, "height": 844})
    ui_width_check(page, module="rounds", name="answers", attrs={"name": "scout"}, width=390)
    block = page.locator("moxi-rounds-answers")
    expect(block.locator(".card").first).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
