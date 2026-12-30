"""Acting from rounds' page in a browser, through a real shell whose page server finds
comms installed with no daemon of its own to send through: the page records its own
kinds and reads `recorded, not told`, and an answer in the operator's own words marks its
question answered with nobody told, since comms takes no message to anyone. One test per
act: a pick with its receipt, and an own-words answer marked answered with nobody told
(the sent receipt, which needs a message comms takes, is the in-process and Node
tests'); a correction from a
pick's receipt; a parked question opened from the foot and unparked; and a question the
page parked itself, unparked from its popover while the park's row stands, then
answered; and a question closed by an earlier ruling named in its popover. The time check
each page ends with passes a record pointer drawn whole and fails a raw time beside it."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

import page_kit
from moxi import modules
from moxi_rounds import asking, listing, opening, ruling

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]

SMALL = ("ui", "rounds", "projects")
ROUND = "kestrel/billing-export"
#: The ruling the shell records, and the question it answers.
EARLIER: list = []


@pytest.fixture(scope="module")
def ui_shell_options():
    return {"leave_out": [found.name for found in modules.scan() if found.name not in SMALL]}


@pytest.fixture
def shell(ui_shells, ui_shell_options):
    """The shell, with one round of six questions under its home, the fourth parked, and
    a ruling that answers the sixth (`EARLIER`)."""
    own = ui_shells(**ui_shell_options)
    with page_kit.under(own):
        notes = page_kit.shell_home(own) / "notes"
        page_kit.add_project("kestrel", notes)
        page_kit.write_config(page_kit.FLOWS)
        opening.open_round(ROUND, description="billing export", by="planner", flow="staged",
                           lead="atlas")
        page_kit.design(notes / "rounds" / "billing-export", ROUND, page_kit.stage("B1"))
        asking.ask(ROUND, "Which name does the export keep?", by="scout", origin=page_kit.PTR,
                   options=("old=the old name", "new=the new name"))
        asking.ask(ROUND, "How should totals round?", by="scout", origin=page_kit.PTR)
        asking.ask(ROUND, "Which header does the export keep?", by="scout", origin=page_kit.PTR,
                   options=("short=the short header", "long=the long header"))
        asking.ask(ROUND, "When does the archive go?", by="scout", origin=page_kit.PTR)
        asking.ask(ROUND, "Which archive does the export use?", by="scout", origin=page_kit.PTR,
                   options=("cold=the cold archive", "warm=the warm archive"))
        ruling.rule(ROUND, item="park:Q4", record=page_kit.PTR, by="lead")
        EARLIER.clear()
        EARLIER.append(ruling.rule(ROUND, text="Exports keep the old names.",
                                   said="the operator's words", record=page_kit.PTR, by="lead"))
        EARLIER.append(asking.ask(ROUND, "Does the ledger export keep its name?", by="scout", origin=page_kit.PTR))
    return own


@pytest.fixture
def ui_page(shell, ui_times, ui_contexts):
    """A page with the browser and root in opposite time arrangements, whose times are
    checked when the test ends (`page_kit.check_times`)."""
    page = ui_times.context(shell).pages[0]
    yield page
    page_kit.check_times(ui_times, page)


def open_panel(page, route=""):
    page.goto(f"/m/rounds/{route}")
    panel = page.locator("#moxi-panel > moxi-rounds-page")
    expand = panel.get_by_role("button", name="Expand all")
    expect(expand).to_be_visible()
    expand.evaluate("el => el.click()")
    return panel


def tray(panel):
    return panel.get_by_role("region", name="Your answers")


def open_in_rounds(shell) -> list[str]:
    """The ids of the round's questions rounds reads as open."""
    with page_kit.under(shell):
        found = dict(listing.waiting("kestrel", read_git=False).found)
    return [one.id for one in found.get("open", ()) if one.holder == ROUND]


def test_a_pick_reads_its_receipt_and_own_words_nobody_can_be_told_are_marked_answered(shell, ui_page, ui_press):
    panel = open_panel(ui_page, f"question/{ROUND}/Q1")
    pop = panel.locator(".pop")
    ui_press(pop.get_by_role("button", name="old the old name"))
    ui_press(pop.get_by_role("button", name="Add to answers"))
    answers = tray(panel)
    expect(answers).to_contain_text("Pick old")
    expect(answers).to_contain_text("page records it on Send")

    panel = open_panel(ui_page, f"question/{ROUND}/Q2")
    pop = panel.locator(".pop")
    pop.get_by_role("textbox", name="Or answer in your own words").fill("Half up, to the cent.")
    ui_press(pop.get_by_role("button", name="Add to answers"))
    answers = tray(panel)
    # The tray came back from the browser's storage, with the pick still in it.
    expect(answers).to_contain_text("Pick old")
    expect(answers).to_contain_text("atlas words and records it")

    # The popover closes, as the operator turns to the tray.
    ui_page.keyboard.press("Escape")
    ui_press(answers.get_by_role("button", name="Send", exact=True))
    sent = answers.locator(".trow", has_text="Pick old")
    expect(sent).to_contain_text("Recorded by this page at")
    expect(sent).to_contain_text("page:rounds/")
    expect(sent).to_contain_text("Recorded as C")
    expect(sent).to_contain_text("Not told: ")
    expect(sent.get_by_role("button", name="Send again").first).to_be_visible()
    # comms refused every name the words could go to, so the question is marked answered
    # with the words kept on the record and nobody told.
    words = answers.locator(".trow", has_text="Your words")
    expect(words).to_contain_text("Q2 marked answered at")
    expect(words).to_contain_text("recorded; nobody to tell")
    expect(words.get_by_role("button", name="Send now to atlas")).to_have_count(0)
    assert "Q2" not in open_in_rounds(shell)

    panel = open_panel(ui_page, f"question/{ROUND}/Q1")
    expect(panel.locator(".pop")).to_contain_text("Recorded by this page at")


def test_a_pick_is_corrected_from_its_receipt(shell, ui_page, ui_press):
    panel = open_panel(ui_page, f"question/{ROUND}/Q3")
    pop = panel.locator(".pop")
    ui_press(pop.get_by_role("button", name="long the long header"))
    ui_press(pop.get_by_role("button", name="Send now to atlas"))
    receipt = pop.locator(".receipt")
    expect(receipt).to_contain_text("Recorded as C")
    expect(receipt.get_by_role("button", name="That's what I said")).to_have_count(0)
    ui_press(receipt.get_by_role("button", name="Not what I said…"))
    pop.get_by_role("textbox", name="What you said").fill("The short header, not the long one.")
    # The correction's own button, in the receipt: once the record is read again after the
    # send, the question's form shows its own beside it.
    ui_press(receipt.get_by_role("button", name="Add to answers"))
    correction = tray(panel).locator(".trow").filter(has=ui_page.locator(".top", has_text="Not what I said"))
    expect(correction).to_contain_text("The short header, not the long one.")
    expect(correction).to_contain_text("atlas words and records it")


#: A raw time the page never draws, set beside a drawn pointer.
RAW = "2026-11-08T19:12:30Z"


def test_the_time_check_passes_a_drawn_pointer_and_fails_a_raw_time_beside_it(
        shell, ui_page, ui_press, ui_times):
    panel = open_panel(ui_page, f"question/{ROUND}/Q3")
    pop = panel.locator(".pop")
    ui_press(pop.get_by_role("button", name="long the long header"))
    ui_press(pop.get_by_role("button", name="Send now to atlas"))
    receipt = pop.locator(".receipt")
    expect(receipt).to_contain_text("page:rounds/")

    page_kit.check_times(ui_times, receipt)
    with pytest.raises(AssertionError, match="a raw time"):
        ui_times.check(receipt)

    # Sets the drawn pointer's text to `to`, or adds `add` after it, and gives back what
    # it was.
    change = """(node, change) => {
      const walk = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
      while (walk.nextNode()) {
        const at = walk.currentNode;
        if (at.textContent.includes("page:rounds/")) {
          const drawn = at.textContent;
          at.textContent = change.to ?? `${drawn} ${change.add}`;
          return drawn;
        }
      }
      return null;
    }"""
    drawn = receipt.evaluate(change, {"add": RAW})
    assert drawn is not None and "page:rounds/" in drawn
    with pytest.raises(AssertionError, match=RAW[:16]):
        page_kit.check_times(ui_times, receipt)
    receipt.evaluate(change, {"to": drawn})
    page_kit.check_times(ui_times, receipt)


def test_a_parked_question_opens_from_the_foot_and_is_unparked(shell, ui_page, ui_press):
    panel = open_panel(ui_page)
    parked = panel.get_by_role("button", name="1 parked question")
    # Wheel down to the foot before clicking. Firefox can drop the click after
    # Playwright's automatic scroll to this offscreen button.
    expect(parked).to_be_visible()
    expect(parked).not_to_be_in_viewport()
    viewport = ui_page.viewport_size
    ui_page.mouse.move(viewport["width"] / 2, viewport["height"] / 2)
    # Firefox moves by at most about a screen per wheel event. Reach the rounds
    # controls first, then wheel from there to the foot.
    ui_page.mouse.wheel(0, viewport["height"])
    expect(panel.get_by_role("button", name="Collapse all")).to_be_in_viewport()
    ui_page.mouse.wheel(0, viewport["height"])
    expect(parked).to_be_in_viewport(ratio=1)
    ui_press(parked)
    expect(parked).to_have_attribute("aria-expanded", "true")
    questions = panel.get_by_role("list", name="Parked questions")
    ui_press(questions.get_by_role("button", name="Q4 When does the archive go?"))
    pop = panel.locator(".pop")
    expect(pop).to_contain_text("Parked by C")
    ui_press(pop.get_by_role("button", name="Unpark"))
    answers = tray(panel)
    expect(answers).to_contain_text("Unpark")
    ui_page.keyboard.press("Escape")
    ui_press(answers.get_by_role("button", name="Send", exact=True))
    expect(answers.locator(".trow", has_text="Unpark")).to_contain_text("Q4 unparked: open again")
    # Open again, the question waits on the operator once more: rounds reads it open, and
    # the waiting line counts what rounds reads.
    open_now = open_in_rounds(shell)
    assert "Q4" in open_now
    # Past five asks the list folds: unfold it, once it shows the fold, to count them all.
    if len(open_now) > 5:
        panel.locator('[data-show-all="asks"]').click()
    expect(panel.locator('.nowasks [data-now^="ask:question:"]')).to_have_count(len(open_now))
    expect(panel.get_by_role("button", name="1 parked question")).to_have_count(0)


def test_a_question_the_page_parked_is_unparked_and_answered_from_its_popover(shell, ui_page, ui_press):
    panel = open_panel(ui_page, f"question/{ROUND}/Q5")
    pop = panel.locator(".pop")
    ui_press(pop.get_by_role("button", name="Park"))
    answers = tray(panel)
    park = answers.locator(".trow", has_text=f"{ROUND} Q5")
    ui_page.keyboard.press("Escape")
    ui_press(park.get_by_role("button", name="Send now to atlas"))
    # comms refuses the message, so the park's row stays in the tray, recorded and not told.
    expect(park).to_contain_text("Not told: ")
    expect(park).to_contain_text("recorded, not told")

    panel = open_panel(ui_page, f"question/{ROUND}/Q5")
    pop = panel.locator(".pop")
    expect(pop).to_contain_text("Parked by C")
    expect(pop).to_contain_text("Q5 parked")
    ui_press(pop.get_by_role("button", name="Unpark"))
    ui_press(pop.get_by_role("button", name="Send now to atlas"))
    expect(pop).to_contain_text("Q5 unparked: open again")
    # Open again, it offers its answer form in the same popover, with the rows still there.
    ui_press(pop.get_by_role("button", name="warm the warm archive"))
    expect(pop.get_by_role("textbox", name="Or answer in your own words")).to_be_visible()
    ui_press(pop.get_by_role("button", name="Send now to atlas"))
    expect(pop).to_contain_text("Recorded as C")
    expect(pop.get_by_role("button", name="Add to answers")).to_have_count(0)


def test_a_question_an_earlier_ruling_answers_is_closed_from_its_popover(shell, ui_page, ui_press):
    earlier, asked = EARLIER
    panel = open_panel(ui_page, f"question/{ROUND}/{asked.id}")
    pop = panel.locator(".pop")
    pop.get_by_role("textbox", name="Answered by an earlier ruling").fill(earlier.id)
    ui_press(pop.get_by_role("button", name="Add to answers"))
    answers = tray(panel)
    row = answers.locator(".trow", has_text=f"{ROUND} {asked.id}")
    expect(row).to_contain_text(f"Answered by {earlier.id}")
    expect(row).to_contain_text("page records it on Send")
    ui_page.keyboard.press("Escape")
    ui_press(row.get_by_role("button", name="Send now to atlas"))
    expect(row).to_contain_text(f"Answered by {earlier.id}: Exports keep the old names.")
    # Recorded with the earlier ruling's own pointer, and closed: rounds no longer reads
    # it open.
    expect(row).to_contain_text(page_kit.PTR)
    assert asked.id not in open_in_rounds(shell)
