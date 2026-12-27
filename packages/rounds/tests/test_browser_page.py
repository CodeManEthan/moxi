"""rounds' page in a browser, through a real shell that starts rounds' real page server
over `page_kit`'s rounds, seeded under the shell's own home. The shell has only ui,
rounds and projects: a small install. The tests of the board's layout run on it and
again on a full install, every module this environment has. One test per job of the
page: the contract check; no style the shell's policy refuses; what waits on the
operator and the walk through it; a question with its options and passage from its
marker; a question's references after its origin's passage; a failed check's red job, run and output file; a build in a git repo, on the
small flow, with its state and its check failed at the tip; a build's verdict; a strip
card and its stage's tabs; a strip card's step, or the step that failed, with no act
word; the card staying open with its build when the strip moves; the folds of a
many-stage round; a stage's name beside its line's rail, never on it; a long name and
branch whole on two lines, with no ellipsis on the board, strip or phone; the full
flow's board whole at desk width, its column labels clear of each other; a busy operator's board with no text or control cut off
at desk and phone widths, the band of pages hidden and shown, which is the page's render test; the busy board's branches
whole in their 38 px lines at desk widths, and wrapped after their hyphens on a board too
narrow for them, a wider font loaded after the draw included; an unreadable round's
reason inside the board when it scrolls; a current step's ▼ clear of the line above; each round in one box; a round's
card and the key; where-it-is codes with their words, and the key's list of them; an
round card's newest rulings, each with the operator's words and what it answers; an
address that opens its popover; a ruling of a round with no docket, under its line, its
words keeping their line break; a sent correction recorded with who recorded it; a sent
correction of a closed round's ruling finding what replaced it; an older ended round's
ruling outside the recent strip, from its card and its older address, offering its
correction; a new question without a reload; a board behind a newer one, saying "reading
again" and read at the next mark; the count of the server's first reading, shown from the
topic while the first read of the route waits; a server started again under an open page, its rows kept
stale until the new board; an address opened during the first reading, opened once the
board is whole; a change made while the stream is down, shown when it is back; the strip's way back to its
round; a closed round's card; the phone layout at 390 px; each step's times, on the
board, the strip, a step's record and the phone; and each open build's words, under its
line at desk width with the board no wider, and on the phone."""

from __future__ import annotations

import json
import re
import textwrap
import time
from types import SimpleNamespace

import pytest
from playwright.sync_api import Route, expect

import design_kit
import page_kit
from moxi import modules
from moxi_rounds import (asking, freezing, log, marking, notices, opening, options, queue_file,
                         ruling, telling, verdicts)
from page_kit import BUSY, SHUT

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]

#: The modules the shell keeps: a small install.
SMALL = ("ui", "rounds", "projects")


@pytest.fixture(scope="module")
def ui_shell_options():
    return {"leave_out": [found.name for found in modules.scan() if found.name not in SMALL]}


@pytest.fixture(scope="module")
def shell(ui_shell):
    """The shell, with `page_kit`'s rounds under its home."""
    with page_kit.under(ui_shell):
        page_kit.seed(page_kit.shell_home(ui_shell) / "notes")
    return ui_shell


@pytest.fixture(scope="module")
def full_shell(ui_shells):
    """A full install, every module this environment has, with `page_kit`'s rounds under
    its home."""
    full = ui_shells()
    with page_kit.under(full):
        page_kit.seed(page_kit.shell_home(full) / "notes")
    return full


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
        ui_times.check(page)


@pytest.fixture
def ui_page(shell, times_page):
    return times_page(shell)


@pytest.fixture(params=["small", "full"])
def install(request):
    """The install a test of the board's layout runs on: the small one, then the full."""
    return request.param


@pytest.fixture
def install_shell(install, request):
    """`install`'s shell, with `page_kit`'s rounds."""
    return request.getfixturevalue("shell" if install == "small" else "full_shell")


@pytest.fixture
def install_page(install_shell, times_page):
    """A page signed in on `install_shell`."""
    return times_page(install_shell)


@pytest.fixture
def install_options(install, ui_shell_options):
    """The options of a shell of `install`'s own."""
    return ui_shell_options if install == "small" else {}


def open_panel(page, route=""):
    page.goto(f"/m/rounds/{route}")
    panel = page.locator("#moxi-panel > moxi-rounds-page")
    expand = panel.get_by_role("button", name="Expand all")
    expect(expand).to_be_visible()
    # Press it without leaving the page scrolled to it: a record opened from the address
    # hangs at the top, and a scroll down to this control would take that record with it.
    expand.evaluate("el => el.click()")
    return panel


def mark(panel, key, *, round_=BUSY, line=0):
    return panel.locator(f'moxi-ui-rail[data-round="{round_}"][data-line="{line}"] '
                         f'moxi-ui-mark[key="{key}"]')


def popover(panel):
    return panel.locator(".pop")


@pytest.mark.parametrize("width", [390, 1280])
def test_closed_and_open_round_rows_fit_the_board(shell, times_page, width):
    page = times_page(shell, viewport={"width": width, "height": 900})
    page.goto(f"/m/rounds/round/{BUSY}")
    panel = page.locator("#moxi-panel > moxi-rounds-page")
    opened = panel.locator(f'[data-round-row="{BUSY}"]')
    closed = panel.locator(f'[data-round-row="{page_kit.SMALL}"]')
    expect(opened.locator(".rowbtn")).to_have_attribute("aria-expanded", "true")
    expect(closed.locator(".rowbtn")).to_have_attribute("aria-expanded", "false")
    fold = opened.get_by_role("button", name=re.compile("5 stages not started"))
    expect(fold).to_be_visible()

    assert panel.locator(".board").evaluate("""(board, [openName, closedName]) => {
      const row = name => board.querySelector(`[data-round-row="${name}"]`);
      const open = row(openName);
      const closed = row(closedName);
      const fits = (el, parent) => {
        const rect = el.getBoundingClientRect();
        const edge = parent.getBoundingClientRect();
        return rect.left >= edge.left - 1 && rect.right <= edge.right + 1;
      };
      const box = getComputedStyle(open.querySelector(".box"));
      const fold = open.querySelector(".fold");
      const boxes = [...open.querySelectorAll(".bx")].map(el => el.getBoundingClientRect());
      const phone = window.innerWidth === 390;
      return {
        rowsFit: fits(open, board) && fits(closed, board),
        doorFits: fits(open.querySelector(".door"), open),
        boardFits: !phone || board.scrollWidth <= board.clientWidth,
        foldFits: !phone || fold.scrollWidth <= fold.clientWidth,
        singleBorder: box.borderBottomWidth === "0px" && box.marginBottom === "0px",
        sixOnOneLine: !phone || (boxes.length === 6 && boxes.every(
          box => box.top === boxes[0].top && box.width >= 24 && box.width <= 56)),
      };
    }""", [BUSY, page_kit.SMALL]) == {
        "rowsFit": True,
        "doorFits": True,
        "boardFits": True,
        "foldFits": True,
        "singleBorder": True,
        "sixOnOneLine": True,
    }


@pytest.mark.parametrize("color_scheme", ["light", "dark"])
def test_wrapped_boxes_keep_one_width_when_the_page_resizes(
        ui_shells, ui_shell_options, times_page, color_scheme):
    own = ui_shells(**ui_shell_options)
    many = "kestrel/forty-shelf"
    with page_kit.under(own):
        rounds_dir = page_kit.seed(page_kit.shell_home(own) / "notes")
        opening.open_round(many, description="a round with forty builds", by="planner")
        page_kit.design(rounds_dir / "forty-shelf", many,
                        "".join(page_kit.stage(f"B{n}") for n in range(1, 41)))

    page = times_page(own, viewport={"width": 1280, "height": 900}, color_scheme=color_scheme)
    page.goto("/m/rounds/")
    wrapped = page.locator(f'[data-round-btn="{many}"] .bx')
    single = page.locator(f'[data-round-btn="{BUSY}"] .bx')
    expect(wrapped).to_have_count(40)
    expect(single).to_have_count(6)
    measure = """boxes => ({
      boxes: boxes.map(box => {
        const {top, width} = box.getBoundingClientRect();
        return {top, width};
      }),
      stripWidth: boxes[0].closest(".bxrow").getBoundingClientRect().width,
    })"""

    widths_by_viewport = {}
    for width in (1280, 390, 1440, 1920):
        page.set_viewport_size({"width": width, "height": 900})
        page.wait_for_function("""phone => {
          const panel = document.querySelector("#moxi-panel > moxi-rounds-page");
          const board = panel?.shadowRoot?.querySelector(".board");
          return board && Boolean(board.closest(".phone")) === phone && board.clientWidth > 0
            && board.style.getPropertyValue("--board-room") === `${board.clientWidth}px`;
        }""", arg=width == 390, timeout=5_000)
        boxes = wrapped.evaluate_all(measure)["boxes"]
        assert len({box["top"] for box in boxes}) > 1, width
        widths_by_viewport[width] = sorted({box["width"] for box in boxes})

        short = single.evaluate_all(measure)
        assert len({box["top"] for box in short["boxes"]}) == 1, width
        usual_width = min(56, (short["stripWidth"] - 5 * 3) / 6)
        assert [box["width"] for box in short["boxes"]] == pytest.approx([usual_width] * 6, abs=1)

    assert all(max(widths) - min(widths) <= 1 for widths in widths_by_viewport.values()), widths_by_viewport


def test_all_done_round_names_sit_apart_from_hide_them(ui_shells, ui_shell_options, times_page):
    own = ui_shells(**ui_shell_options)
    with page_kit.under(own):
        round_dir = page_kit.seed(page_kit.shell_home(own) / "notes")
        page_kit.seed_ruled_round(round_dir)
    page = times_page(own)
    page.goto("/m/rounds/")
    line = page.locator("[data-all-done]")
    show = line.get_by_role("button", name="Show them", exact=True)
    expect(show).to_be_visible()
    show.evaluate("el => el.click()")
    hide = line.get_by_role("button", name="Hide them", exact=True)
    tally = line.get_by_role("button", name="tally", exact=True)
    expect(tally).to_be_visible()
    button = hide.bounding_box()
    assert tally.bounding_box()["y"] >= button["y"] + button["height"] + 4


def test_the_page_keeps_the_contract(shell, ui_page, ui_component_check):
    # The page's accent is on answering, in a popover and the tray, so at rest it draws
    # from the waiting line's tint and the dim text.
    check = ui_component_check(ui_page, "rounds", "page", tokens=("state-yours-soft", "text-dim"))
    assert check.element == "moxi-rounds-page"
    assert any("/m/rounds/api/rounds" in url for url in check.requests), check.requests


def test_the_operator_sees_what_waits_and_walks_it_in_order(shell, ui_page):
    panel = open_panel(ui_page)
    waiting = panel.locator(".nowasks")
    expect(waiting.locator(".nowhead .n")).to_have_text("4")
    expect(waiting.get_by_role("button", name="Answer")).to_have_count(3)
    # B1's decision is not put to the operator while B1 is not finished.
    expect(waiting.get_by_role("button", name="Decide")).to_have_count(0)
    expect(waiting.get_by_role("button", name="Open")).to_have_count(1)
    waiting.get_by_role("button", name="Go through in order").click()
    pop = popover(panel)
    expect(pop.locator(".title")).to_have_text("Question Q1")
    expect(pop).to_contain_text("1 of 4")
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/walk/question/kestrel/billing-export/Q1$"))
    ui_page.keyboard.press("ArrowRight")
    expect(pop).to_contain_text("2 of 4")
    ui_page.keyboard.press("j")
    # Questions come before jobs, so the third ask is the project question and the job is last.
    expect(pop).to_contain_text("Which repo keeps the ledgers?")
    ui_page.keyboard.press("j")
    expect(pop.locator(".title")).to_have_text("Job B1.W1")
    ui_page.keyboard.press("Escape")
    expect(pop).to_have_count(0)
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/$"))


def test_a_question_opens_from_its_marker_with_its_options_and_passage(shell, ui_page):
    panel = open_panel(ui_page)
    mark(panel, "docket").click()
    pop = popover(panel)
    expect(pop.locator(".question")).to_have_text("Which name does the export keep?")
    expect(pop.locator(".option")).to_have_count(2)
    expect(pop.locator(".option").first).to_contain_text("the old name")
    expect(pop).to_contain_text("From design.md")
    expect(pop.locator(".passage")).to_contain_text("Q1 is asked here")
    # The answer goes into the tray: nothing is picked yet, so there is nothing to add.
    expect(pop.get_by_role("textbox", name="Or answer in your own words")).to_be_visible()
    expect(pop.get_by_role("button", name="Add to answers")).to_be_disabled()
    expect(pop).to_contain_text("1 of 2")


def test_a_questions_references_show_after_its_origins_passage(shell, ui_page):
    with page_kit.under(shell):
        options.fill(BUSY, "Q1", by="scout", see=["file:design.md#rule", "comms:41"])
    panel = open_panel(ui_page)
    mark(panel, "docket").click()
    pop = popover(panel)
    see = pop.get_by_text("See: file:design.md#rule, comms:41.")
    expect(see).to_be_visible()
    expect(pop.locator(".passage")).to_contain_text("Q1 is asked here")
    body = pop.locator(".body").inner_text()
    assert body.index("From design.md") < body.index("Q1 is asked here") < body.index("See:")


def test_the_page_sets_no_style_the_shells_policy_refuses(shell, ui_page):
    # The shell allows no inline style, so a style attribute is dropped with a policy
    # error: the popover kept no width of its own.
    ui_page.add_init_script(
        "window.refused = [];"
        "document.addEventListener('securitypolicyviolation',"
        " (event) => window.refused.push(event.violatedDirective));")
    panel = open_panel(ui_page)
    mark(panel, "docket").click()
    expect(popover(panel).locator(".question")).to_be_visible()
    assert popover(panel).bounding_box()["width"] == pytest.approx(560, abs=0.01)
    ui_page.keyboard.press("Escape")
    panel.get_by_role("button", name="1 closed round").click()
    panel.locator(f'.closed [data-name="{SHUT}"]').click()
    expect(popover(panel).locator(".title")).to_have_text("archive")
    assert popover(panel).bounding_box()["width"] == pytest.approx(460, abs=0.01)
    assert ui_page.evaluate("() => window.refused") == []


def test_a_failed_check_shows_its_red_job_its_run_and_its_output(shell, ui_page):
    panel = open_panel(ui_page)
    check = mark(panel, "check|B1")
    # The build has no git here, so the board can't tell its run is at the tip: the
    # marker waits, and its record still holds the red CI and the failed run.
    expect(check).to_have_attribute("label", re.compile(r"^check of B1, billing-export: "))
    check.click()
    pop = popover(panel)
    expect(pop.locator(".title")).to_have_text("check of B1")
    expect(pop).to_contain_text("CI at 1111111")
    expect(pop.locator(".t-failed").first).to_have_text("red")
    expect(pop).to_contain_text("linux")
    expect(pop.get_by_role("button", name="1 green job")).to_be_visible()
    expect(pop).to_contain_text("Checks run")
    expect(pop).to_contain_text("failed (exit 1)")
    expect(pop.locator(".mono", has_text="/scratch/check-1.log")).to_be_visible()
    expect(check).to_have_attribute("open", "")


def test_a_build_in_git_shows_its_state_and_its_check_failed_at_the_tip(shell, ui_page):
    panel = open_panel(ui_page)
    check = mark(panel, "check|B1", round_=page_kit.SMALL)
    expect(check).to_have_attribute("state", "failed")
    # Its name says how long it has been due since the seed, under a minute or a few.
    expect(check).to_have_attribute("label", re.compile(r"^check of B1, nest: failed for (<1m|\d+m)$"))
    check.click()
    pop = popover(panel)
    expect(pop.locator(".title")).to_have_text("check of B1")
    expect(pop).to_contain_text("failed (exit 1)")
    expect(pop.locator(".mono", has_text="/scratch/check-2.log")).to_be_visible()
    ui_page.keyboard.press("Escape")
    mark(panel, "build|B1", round_=page_kit.SMALL).click()
    expect(pop.locator(".title")).to_have_text("build of B1")
    expect(pop).to_contain_text("building")
    expect(pop).to_contain_text("branch-b1 holds work main does not")


def test_a_builds_verdict_shows_with_its_open_finding(shell, ui_page):
    panel = open_panel(ui_page)
    mark(panel, "verify-build|B1").click()
    pop = popover(panel)
    expect(pop).to_contain_text("fold-first")
    expect(pop).to_contain_text("1 open finding")
    expect(pop).to_contain_text("The header is lost.")


def test_a_strip_card_opens_its_step_and_moves_along_its_stage(shell, ui_page):
    panel = open_panel(ui_page)
    cards = panel.locator(".strip .card")
    expect(cards.first).to_be_visible()
    card = cards.filter(has_text="billing-export B1").first
    card.click()
    pop = popover(panel)
    expect(card).to_have_attribute("aria-expanded", "true")
    tabs = pop.locator("moxi-ui-rail.tabs moxi-ui-mark")
    expect(tabs).not_to_have_count(0)
    pop.locator('moxi-ui-rail.tabs moxi-ui-mark[key="commission|B1"]').click()
    expect(pop.locator(".title")).to_have_text("commission of B1")
    expect(pop).to_contain_text("builder-1")
    expect(pop.get_by_role("button", name="Show its round")).to_be_visible()


def test_a_strip_card_shows_the_step_its_build_is_on_or_the_step_that_failed(install_page):
    panel = open_panel(install_page)
    cards = panel.locator(".strip .card")
    busy = cards.filter(has_text="billing-export B1")
    nest = cards.filter(has_text="nest B1")
    dropped = cards.filter(has_text="billing-export B2")
    # A build sent back, or whose check failed at its tip, says so in place of the step
    # it would read next, and its rail keeps the red mark; an ended build reads how it
    # ended. No card reads its last act.
    expect(busy.locator(".on")).to_have_text("sent back")
    expect(nest.locator(".on")).to_have_text("check failed")
    expect(dropped.locator(".on")).to_have_text("dropped")
    expect(busy).to_have_attribute("aria-label", re.compile(r"^billing-export B1, sent back"))
    expect(busy.locator('moxi-ui-mark[state="failed"]')).to_have_count(1)
    expect(nest.locator('moxi-ui-mark[state="failed"]')).to_have_count(1)
    expect(busy).not_to_contain_text("build waits")
    expect(nest).not_to_contain_text("check waits")


def test_an_open_strip_card_stays_with_its_build_when_the_strip_moves(ui_shells,
                                                                      ui_shell_options,
                                                                      times_page):
    # A shell of its own, so the build it commissions changes no other test's strip.
    own = ui_shells(**ui_shell_options)
    with page_kit.under(own):
        rounds_dir = page_kit.seed(page_kit.shell_home(own) / "notes")
    panel = open_panel(times_page(own))
    cards = panel.locator(".strip .card")
    first = cards.filter(has_text="billing-export B1").first
    expect(cards.first).to_contain_text("B1")
    first.click()
    expect(first).to_have_attribute("aria-expanded", "true")
    with page_kit.under(own):
        page_kit.append(rounds_dir / "billing-export", "build.commissioned", stage="B3",
                        repo="kestrel", branch="branch-b3", base=page_kit.BASE,
                        target="main", builder="builder-1", build="0123456789abcdef")
    expect(cards.first).to_contain_text("B3", timeout=20_000)
    expect(cards.filter(has_text="billing-export B1").first).to_have_attribute("aria-expanded", "true")
    expect(cards.first).to_have_attribute("aria-expanded", "false")
    expect(panel.locator('.strip .card[aria-expanded="true"]')).to_have_count(1)
    expect(popover(panel).locator(".title")).to_contain_text("of B1")


def test_a_many_stage_round_folds_and_unfolds(shell, ui_page):
    panel = open_panel(ui_page)
    lines = panel.locator(f'moxi-ui-rail[data-round="{BUSY}"]')
    expect(lines).to_have_count(1)
    fold = panel.get_by_role("button", name=re.compile(r"stages not started"))
    expect(fold).to_have_attribute("aria-expanded", "false")
    fold.click()
    expect(fold).to_have_attribute("aria-expanded", "true")
    expect(lines).not_to_have_count(1)
    fold.click()
    expect(lines).to_have_count(1)


#: The key of the rail mark that holds the focus, through each shadow root; null when
#: the focus is not in a mark.
FOCUSED_MARK = """() => {
  let node = document.activeElement, key = null;
  while (node) {
    if (node.localName === "moxi-ui-mark") key = node.getAttribute("key");
    node = node.shadowRoot ? node.shadowRoot.activeElement : null;
  }
  return key;
}"""


def test_a_stage_name_sits_beside_the_rail_never_on_its_line(ui_shells, ui_shell_options,
                                                             times_page):
    # A shell of its own, so the round it adds changes no other test's counts.
    own = ui_shells(**ui_shell_options)
    tally = "kestrel/tally"
    with page_kit.under(own):
        rounds_dir = page_kit.seed(page_kit.shell_home(own) / "notes")
        opening.open_round(tally, description="a round of three stages", by="planner",
                           flow="staged")
        page_kit.design(rounds_dir / "tally", tally,
                        "\n".join(page_kit.stage(f"B{n}") for n in (1, 2, 3)))
    page = times_page(own)
    panel = open_panel(page)
    first = panel.locator(f'moxi-ui-rail[data-round="{tally}"][data-line="0"]')
    more = panel.get_by_role("button", name=re.compile(r"^(Show|Fold) 2 other stages of tally$"))
    expect(more).to_have_accessible_name("Show 2 other stages of tally")
    expect(more).to_have_text("+2")
    # The stage fold leads into the rail's markers in keyboard order. The round's name
    # is plain text when there is no Sessions page; its where-it-is codes open the card.
    expect(panel.locator(f'.box[data-box="{tally}"] .name').first).to_contain_text("tally")
    more.focus()
    expect(more).to_be_focused()
    page.keyboard.press("Tab")
    assert page.evaluate(FOCUSED_MARK) == first.evaluate(
        "(rail) => [...rail.children].find((mark) => mark.getAttribute('state')"
        " && !mark.hasAttribute('quiet')).getAttribute('key')")
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Enter")
    expect(more).to_have_attribute("aria-expanded", "true")
    expect(more).to_have_accessible_name("Fold 2 other stages of tally")
    expect(panel.locator(f'moxi-ui-rail[data-round="{tally}"]')).to_have_count(3)
    panel.get_by_role("button", name="1 closed round").click()
    expect(panel.locator(".line.closed")).to_have_count(1)
    expect(panel.locator("moxi-ui-mark[wide]")).to_have_count(0)
    round_line = panel.locator(".line").filter(
        has=page.locator(f'moxi-ui-rail[data-round="{tally}"][data-line="0"]'))
    expect(round_line.locator(".stagecell")).to_contain_text("B1")
    lines = panel.locator(".line").filter(has=page.locator("moxi-ui-rail"))
    assert lines.count() > 4
    stage_x = lines.first.locator(".stagecell").bounding_box()["x"]
    column_x = lines.first.locator("moxi-ui-rail").bounding_box()["x"]
    for at in range(lines.count()):
        line = lines.nth(at)
        cell = line.locator(".stagecell").bounding_box()
        rail = line.locator("moxi-ui-rail").bounding_box()
        assert cell["x"] + cell["width"] <= rail["x"] + 0.5, (at, cell, rail)
        # Every line keeps the same stage column and rail column.
        assert abs(cell["x"] - stage_x) < 0.5 and abs(rail["x"] - column_x) < 0.5, at
    # No line's text spills onto another's rail. The unreadable round's reason stays in its row.
    boxes = [box for box in (panel.locator(".line").nth(at).bounding_box()
                             for at in range(panel.locator(".line").count())) if box]
    for upper, lower in zip(boxes, boxes[1:]):
        assert upper["y"] + upper["height"] <= lower["y"] + 0.5, (upper, lower)
    reason = panel.locator(".roundrow.unread .reason").bounding_box()
    line_box = panel.locator(".roundrow.unread").bounding_box()
    assert reason["y"] >= line_box["y"] and reason["y"] + reason["height"] <= line_box["y"] + line_box["height"] + 0.5


#: The unreadable round's reason and the board, each as its left and right edge, and
#: how far the board's grid runs past its shown width.
REASON_EDGES = """(page) => {
  const board = page.shadowRoot.querySelector(".board").getBoundingClientRect();
  const reason = page.shadowRoot.querySelector(".roundrow.unread .reason").getBoundingClientRect();
  const scroller = page.shadowRoot.querySelector(".board");
  return { left: reason.left, right: reason.right, boardLeft: board.left, boardRight: board.right,
           overflow: scroller.scrollWidth - scroller.clientWidth };
}"""

#: How far past its shown width the board runs at each width the reason's test sets. The
#: board's least width moves by several pixels with the text it shows: its ages narrow
#: from `<1m` to `2m` as the seeded rounds age, so a width at the board's edge scrolls on
#: a fresh shell and not on one a test reaches minutes later.
REASON_OVERFLOW_PX = 40


def test_an_unreadable_rounds_reason_wraps_inside_the_board_when_it_scrolls(install_shell,
                                                                             times_page):
    page = times_page(install_shell, viewport={"width": 900, "height": 900})
    panel = open_panel(page)
    expect(panel.locator(".roundrow.unread")).to_have_count(1)
    for width in (900, 800):
        page.set_viewport_size({"width": width, "height": 900})
        seen = []

        def settled():
            # The board refits on the next frame after its width changes, and the
            # reason's room follows the board's width.
            edges = panel.evaluate(REASON_EDGES)
            seen.append(edges)
            return edges if (edges["right"] <= edges["boardRight"] + 0.5
                             and edges["overflow"] >= REASON_OVERFLOW_PX) else None

        what = f"the board scrolling with the reason inside it at {width} px"
        try:
            edges = page_kit.wait_for(settled, 5, what=what)
        except AssertionError as exc:
            raise AssertionError(f"{exc}: {seen[-1]}") from None
        # The board scrolls here, yet the whole reason reads in its shown width.
        assert edges["left"] >= edges["boardLeft"], edges


#: A round name and a branch of sixty characters each.
LONG_NAME = "the-quarterly-billing-export-with-its-ledger-and-header-rows"
LONG_BRANCH = "a-branch-name-that-runs-well-past-forty-characters-of-text-x"

#: The class of each element in the page that cuts its text with an ellipsis.
ELLIPSES = """(page) => [...page.shadowRoot.querySelectorAll("*")]
  .filter((one) => getComputedStyle(one).textOverflow === "ellipsis").map((one) => one.className)"""


def test_a_long_name_and_branch_show_whole_on_two_lines(ui_shells, install_options,
                                                         times_page):
    # A shell of its own, so the round it adds changes no other test's counts.
    own = ui_shells(**install_options)
    name = f"kestrel/{LONG_NAME}"
    assert len(LONG_NAME) == len(LONG_BRANCH) == 60
    with page_kit.under(own):
        rounds_dir = page_kit.seed(page_kit.shell_home(own) / "notes")
        opening.open_round(name, description="a round with a long name", by="planner",
                           flow="staged")
        page_kit.design(rounds_dir / LONG_NAME, name,
                        f'[[stage]]\nid = "B1"\nrepo = "kestrel"\nbranch = "{LONG_BRANCH}"\n'
                        'done_when = "tests"\nafter = []\n')
        page_kit.append(rounds_dir / LONG_NAME, "build.commissioned", stage="B1",
                        repo="kestrel", branch=LONG_BRANCH, base=page_kit.BASE,
                        target="main", builder="builder-1", build="0123456789abcdef",
                        worktree="/w/long")
    page = times_page(own)
    panel = open_panel(page)
    line = panel.locator(".line").filter(
        has=page.locator(f'moxi-ui-rail[data-round="{name}"][data-line="0"]'))
    named = line.locator(".name > .two")
    branch = line.locator(".branch")
    expect(named).to_have_text(LONG_NAME)
    expect(branch).to_have_text(LONG_BRANCH)
    box = line.bounding_box()
    for cell, lines in ((named, named.locator(":scope > span")),
                        (branch, branch.locator(".two > span"))):
        # Whole, on two lines, inside its line's height.
        assert cell.evaluate("(one) => one.scrollWidth <= one.clientWidth")
        expect(lines).to_have_count(2)
        assert lines.nth(1).bounding_box()["y"] > lines.nth(0).bounding_box()["y"]
        own_box = cell.bounding_box()
        assert box["y"] - 0.5 <= own_box["y"]
        assert own_box["y"] + own_box["height"] <= box["y"] + box["height"] + 0.5
    # The strip's card shows the name whole, wrapped inside the card.
    card = panel.locator(".strip .card").filter(has_text=LONG_NAME)
    expect(card.locator(".slug")).to_contain_text(LONG_NAME)
    assert card.evaluate("(one) => one.scrollWidth <= one.clientWidth")
    assert panel.evaluate(ELLIPSES) == []
    # On the phone the round and its strip row wrap inside the width.
    phone = times_page(own, viewport={"width": 390, "height": 844})
    phone.goto("/m/rounds/")
    small = phone.locator("#moxi-panel > moxi-rounds-page")
    expect(small.locator(f'[data-round-btn="{name}"]')).to_contain_text(LONG_NAME)
    expect(small.locator(".recent").filter(has_text=LONG_NAME).first).to_be_visible()
    assert small.evaluate(ELLIPSES) == []
    assert phone.evaluate("document.documentElement.scrollWidth") <= 390


#: Rounds on the full flow, in two projects, with names and branches of the length a busy
#: project's run to: each round's stages, the last one not yet commissioned.
FULL_FLOW = {
    "kestrel/billing-export-v2": {"B1": "export-count-nowrap", "B2": "export-motion",
                                  "B3": "export-workers", "B4": "export-parent-link",
                                  "B5": "billing-board-layout"},
    "kestrel/ledger-sessions": {"B3": "ledger-session-facts", "B5": "ledger-thread-page"},
    "kestrel/time-format": {"B2": "time-ui-client", "B10": "time-rounds"},
    "osprey/overseer-queue-lanes": {"B1": "queue-lanes-local-check"},
}


def test_the_full_flow_fits_a_desk_width_page(ui_shells, install_options, times_page):
    # A shell of its own, holding only full-flow rounds.
    own = ui_shells(**install_options)
    with page_kit.under(own):
        home = page_kit.shell_home(own)
        for project in ("kestrel", "osprey"):
            page_kit.add_project(project, home / f"{project}-notes")
        for name, stages in FULL_FLOW.items():
            opening.open_round(name, description="a round on the full flow", by="planner",
                               flow="full")
            project, slug = name.split("/")
            rounds_dir = home / f"{project}-notes" / "rounds" / slug
            page_kit.design(rounds_dir, name, "\n".join(
                f'[[stage]]\nid = "{stage}"\nrepo = "{project}"\nbranch = "{branch}"\n'
                'done_when = "tests"\nafter = []\n' for stage, branch in stages.items()))
            for stage, branch in list(stages.items())[:-1]:
                page_kit.append(rounds_dir, "build.commissioned", stage=stage, repo=project,
                                branch=branch, base=page_kit.BASE, target="main",
                                builder="builder-1", build="0123456789abcdef",
                                worktree="/w/" + stage)
    page = times_page(own, viewport={"width": 1280, "height": 900})
    panel = open_panel(page)
    expect(panel.locator(".box")).to_have_count(len(FULL_FLOW))
    board = panel.locator(".board")
    # The whole board shows with no scroll: every line's codes and age inside it.
    assert board.evaluate("(one) => one.scrollWidth <= one.clientWidth"), board.evaluate(
        "(one) => [one.scrollWidth, one.clientWidth]")
    shown = board.bounding_box()
    for cell in (panel.locator(".box .line .phrase .code").all()
                 + panel.locator(".box .line .age").all()):
        box = cell.bounding_box()
        assert box["x"] + box["width"] <= shown["x"] + shown["width"] + 0.5, box
    assert panel.evaluate(ELLIPSES) == []


#: A round of four open builds, one in each state its words tell: being built, handed
#: over, with no start on record, and being built again.
USUAL_ROUND = "kestrel/usual-times"
USUAL_WORDS = {"B1": "B1 started 20m ago, usual time not known yet",
               "B2": "B2 started 1h ago",
               "B3": re.compile(r"^B3 commissioned .* ago, no start recorded$"),
               "B4": "B4 started 5m ago, usual time not known yet"}


def seed_usual(own) -> None:
    """`USUAL_ROUND` under `own`'s home, its builds' claims at known times before now."""
    now = time.time()
    with page_kit.under(own):
        home = page_kit.shell_home(own)
        page_kit.add_project("kestrel", home / "kestrel-notes")
        opening.open_round(USUAL_ROUND, description="a round with its builds' times",
                           by="planner", flow="full")
        rounds_dir = home / "kestrel-notes" / "rounds" / "usual-times"
        page_kit.design(rounds_dir, USUAL_ROUND, "".join(
            page_kit.stage(stage) for stage in ("B1", "B2", "B3", "B4", "B5")))
        for stage in ("B1", "B2", "B3", "B4"):
            page_kit.append(rounds_dir, "build.commissioned", stage=stage, repo="kestrel",
                            branch=f"branch-{stage.lower()}", base=page_kit.BASE,
                            target="main", builder="builder-1", build="0123456789abcdef",
                            worktree="/w/" + stage)

        def claim(stage: str, role: str, minutes_ago: int) -> None:
            log.append(log.round_log(rounds_dir), "build.claimed", {
                "stage": stage, "build": "0123456789abcdef", "role": role, "harness": None,
                "session": None, "act": "a" * 16, "sole": False},
                by="lead", at=log.stamp(now - minutes_ago * 60 - 30))

        claim("B1", "builder", 20)
        claim("B2", "builder", 60)
        claim("B2", "checker", 30)
        claim("B4", "builder", 5)


#: Each round box's open builds' words rows, each with whether it follows its own build's
#: line in the box.
USUAL_ROWS = """(panel) => [...(panel.shadowRoot ?? panel).querySelectorAll('.box .usualin')].map((one) => {
  const row = one.parentElement, line = row.previousElementSibling;
  const box = one.getBoundingClientRect(), above = line.getBoundingClientRect();
  return { stage: one.dataset.usual, text: one.textContent.trim(),
           under: line.classList.contains('line') && line.querySelector('.stagecell .stage')?.textContent === one.dataset.usual
             && box.top >= above.bottom - 0.5 && row.parentElement.classList.contains('box') };
})"""
#: The board's grid columns and its least width, as drawn and with the words rows hidden.
USUAL_WIDTHS = """(panel) => {
  const root = panel.shadowRoot ?? panel;
  const inner = root.querySelector('.board .inner');
  const measure = () => {
    inner.style.width = 'min-content';
    const least = inner.getBoundingClientRect().width;
    inner.style.width = '';
    return { least, columns: getComputedStyle(inner).gridTemplateColumns };
  };
  const shown = measure();
  root.querySelectorAll('.usual').forEach((one) => { one.style.display = 'none'; });
  const hidden = measure();
  root.querySelectorAll('.usual').forEach((one) => { one.style.display = ''; });
  return { shown, hidden };
}"""


def test_an_open_builds_words_show_under_its_line_and_widen_nothing(ui_shells,
                                                                     ui_shell_options,
                                                                     times_page):
    own = ui_shells(**ui_shell_options)
    seed_usual(own)
    page = times_page(own, viewport={"width": 1440, "height": 900})
    panel = open_panel(page)
    box = panel.locator(f'.box[data-box="{USUAL_ROUND}"]')
    expect(box.locator(".usualin")).to_have_count(4)
    for stage, words in USUAL_WORDS.items():
        expect(box.locator(f'.usualin[data-usual="{stage}"]')).to_have_text(words)
    rows = panel.evaluate(USUAL_ROWS)
    assert [one["stage"] for one in rows] == ["B1", "B2", "B3", "B4"], rows
    assert all(one["under"] for one in rows), rows
    widths = panel.evaluate(USUAL_WIDTHS)
    assert widths["shown"] == widths["hidden"], widths
    # Its words are text in reading order, with no live region of their own.
    assert box.locator('[aria-live]').count() == 0
    # The key says it as text.
    panel.get_by_role("button", name="Key").click()
    expect(popover(panel)).to_contain_text("how long building usually takes")

    phone = times_page(own, viewport={"width": 390, "height": 844})
    phone.goto("/m/rounds/")
    found = phone.locator("#moxi-panel > moxi-rounds-page")
    row = found.locator(f'[data-round-row="{USUAL_ROUND}"]')
    row.locator(".rowbtn").click()
    expect(row.locator(".usual")).to_have_count(4)
    expect(row.locator(".usualin").nth(0)).to_have_text(USUAL_WORDS["B1"])
    expect(row.locator(".usualin").nth(3)).to_have_text(USUAL_WORDS["B4"])
    assert phone.evaluate("document.documentElement.scrollWidth") <= 390
    row.locator("[data-card-for]").click()
    sheet = found.locator(".sheet")
    expect(sheet.locator(".usual")).to_have_count(4)
    expect(sheet.locator(".usual").nth(3)).to_have_text(USUAL_WORDS["B4"])
    assert phone.evaluate("document.documentElement.scrollWidth") <= 390


#: Rounds on the full flow shaped as a busy operator's are, in three projects: names and
#: branches of the length theirs run to and a little longer, rounds of four to six
#: stages, and one round whose where it is holds four codes, its questions and builds in
#: three states. Each round's stages, the last one not yet commissioned.
BUSY_BOARD = {
    "gardeners-plant-up/plant-up-schedule": {"B2": "schedule-plant-up-pages", "B3": "schedule-reminders",
                                             "B4": "schedule-kit"},
    "kestrel/lantern-ledgers-and-shelf": {"B1": "lantern-ledge-kinds", "B2": "lantern-ledge-rows",
                                          "B3": "lantern-ledge-pickers", "B4": "lantern-ledge-tabs",
                                          "B5": "lantern-ledge-list-screen-layout",
                                          "B6": "lantern-ledge-docs"},
    "kestrel/relay-unlisted-candle": {"B1": "relay-unlisted-start", "B2": "relay-unlisted-reads",
                                      "B4": "relay-every-os-core-parts-now", "B5": "relay-unlisted-docs"},
    "osprey/patrolling-release-jobs": {"B2": "patrolling-release-notes", "B3": "patrolling-tags",
                                       "B5": "patrolling-release-full-jobs-all", "B6": "patrolling-docs"},
    "kestrel/subterranean-parcel": {"B1": "parcel-reads", "B2": "gate-limits", "B3": "parcel-writes",
                                    "B4": "unlisted-turns"},
}
#: The round whose where it is holds four codes.
FOUR_CODES = "kestrel/subterranean-parcel"


def seed_busy_board(own):
    """`BUSY_BOARD` under `own`'s home."""
    with page_kit.under(own):
        home = page_kit.shell_home(own)
        roots = {project: page_kit.add_project(project, home / f"{project}-notes")
                 for project in ("kestrel", "osprey", "gardeners-plant-up")}
        # The four-code round's B2 in git, so its check runs at its branch's tip.
        page_kit.git(roots["kestrel"], "init", "-q", "-b", "main")
        base = page_kit.commit(roots["kestrel"], "README")
        page_kit.git(roots["kestrel"], "switch", "-q", "-c", "gate-limits")
        tip = page_kit.commit(roots["kestrel"], "work")
        page_kit.git(roots["kestrel"], "switch", "-q", "main")
        for name, stages in BUSY_BOARD.items():
            opening.open_round(name, description="a busy round on the full flow", by="planner",
                               flow="full")
            project, slug = name.split("/")
            rounds_dir = home / f"{project}-notes" / "rounds" / slug
            page_kit.design(rounds_dir, name, "\n".join(
                f'[[stage]]\nid = "{stage}"\nrepo = "{project}"\nbranch = "{branch}"\n'
                'done_when = "tests"\nafter = []\n' for stage, branch in stages.items()))
            for stage, branch in list(stages.items())[:-1]:
                in_git = name == FOUR_CODES and stage == "B2"
                page_kit.append(rounds_dir, "build.commissioned", stage=stage, repo=project,
                                branch=branch, base=base if in_git else page_kit.BASE,
                                target="main", builder="builder-1", build="0123456789abcdef",
                                worktree="/w/" + stage)
        four = home / "kestrel-notes" / "rounds" / "subterranean-parcel"
        for question in ("Which gates does the parcel keep?", "Does a turn end at the limit?"):
            asking.ask(FOUR_CODES, question, by="scout", origin=page_kit.PTR)
        page_kit.append(four, "verdict.recorded", kind="build", verdict="fold-first", stage="B1",
                        head=page_kit.TIP, by="checker", model="m", report="report-1.md",
                        findings=[{"id": "F1", "severity": "major", "state": "open",
                                   "text": "The parcel reads the wrong file."}])
        page_kit.append(four, "check.ran", stage="B2", step="check", commit=tip,
                        argv=["false"], exit_code=1, duration_s=2.5, output="/scratch/check-2.log")


# The Rounds page's render test: with `--ui-shots` the small install's run shoots the busy
# board for the render judge, and the full install's is skipped, as one page is shot once.
@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_a_busy_board_cuts_off_no_text_at_any_width(ui_shells, install, install_options,
                                                    ui_contexts, ui_clip_check, ui_render,
                                                    pytestconfig):
    if install == "full" and pytestconfig.getoption("--ui-shots"):
        pytest.skip("the small install's run shoots the Rounds page")
    # A shell of its own, holding only the busy board's rounds.
    own = ui_shells(**install_options)
    seed_busy_board(own)
    page = ui_contexts(own, viewport={"width": 1280, "height": 900}).pages[0]
    panel = open_panel(page)
    expect(panel.locator(".box")).to_have_count(len(BUSY_BOARD))
    line = panel.locator(".line").filter(
        has=page.locator(f'moxi-ui-rail[data-round="{FOUR_CODES}"][data-line="0"]'))
    expect(line.locator(".phrase .code")).to_have_count(4)
    # Every text and control whole at three desk widths and a phone's, with the shell's
    # band of pages hidden, shown, and hidden and shown again; or, with `--ui-shots`, the
    # page shot at the run's widths for the judge.
    if install == "small":
        ui_render(page, module="rounds")
    else:
        ui_clip_check(page)
    assert panel.evaluate(ELLIPSES) == []


#: Thirty started builds over three rounds, each round with one more not started.
MANY_RUNNING = {f"kestrel/run-{n}": [f"run-{n}-build-{b}" for b in range(1, 12)] for n in range(1, 4)}


def seed_many_running(own):
    """`MANY_RUNNING` under `own`'s home: every build but each round's last commissioned now."""
    with page_kit.under(own):
        home = page_kit.shell_home(own)
        page_kit.add_project("kestrel", home / "kestrel-notes")
        for name, branches in MANY_RUNNING.items():
            opening.open_round(name, description="a round with many builds", by="planner", flow="full")
            rounds_dir = home / "kestrel-notes" / "rounds" / name.split("/")[1]
            page_kit.design(rounds_dir, name, "\n".join(
                f'[[stage]]\nid = "B{b}"\nrepo = "kestrel"\nbranch = "{branch}"\n'
                'done_when = "tests"\nafter = []\n' for b, branch in enumerate(branches, 1)))
            for b, branch in enumerate(branches[:-1], 1):
                page_kit.append(rounds_dir, "build.commissioned", stage=f"B{b}", repo="kestrel",
                                branch=branch, base=page_kit.BASE, target="main",
                                builder="builder-1", build="0123456789abcdef", worktree=f"/w/B{b}")


@pytest.mark.timeout(300, method="thread")
def test_thirty_running_builds_all_show_without_a_click_at_desk_and_phone(ui_shells,
                                                                          ui_shell_options,
                                                                          times_page):
    own = ui_shells(**ui_shell_options)
    seed_many_running(own)
    started = [branch for branches in MANY_RUNNING.values() for branch in branches[:-1]]
    for width, height in ((1440, 900), (390, 844)):
        page = times_page(own, viewport={"width": width, "height": height})
        page.goto("/m/rounds/")
        panel = page.locator("#moxi-panel > moxi-rounds-page")
        running = panel.locator(".running")
        expect(running.locator(".nowrow").filter(has_text="run-3-build-10")).to_have_count(1)
        # The running list is never folded: every started build is a row, none behind a click.
        expect(running.locator("[data-show-all]")).to_have_count(0)
        for branch in started:
            row = running.locator(".nowrow").filter(has=page.get_by_text(branch, exact=True))
            expect(row).to_have_count(1)
            expect(row).to_be_visible()
            expect(row).to_contain_text("waiting for a builder")
        # More than twelve: on the desk it stands under the other two, over the whole width.
        if width == 1440:
            expect(panel.locator(".now.wide")).to_have_count(1)
        # The last row of each column has no divider under it.
        expect(panel.locator(".running .nowrow.colend").last).to_be_attached()
        assert panel.evaluate("""panel => {
          const rows = [...panel.shadowRoot.querySelectorAll(".running .nowrow")];
          return rows.length > 1 && rows.every((row, i) => {
            const next = rows[i + 1];
            const end = !next || next.offsetTop < row.offsetTop;
            const border = getComputedStyle(row).borderBottomWidth;
            return end ? border === "0px" : border !== "0px";
          });
        }""")
        expect(panel.locator(".nowstuck")).to_contain_text("Nothing is stuck.")
        expect(panel.locator("[data-turns]")).to_contain_text("3 more are waiting their turn.")
        panel.locator("[data-turns]").get_by_role("button", name="Show them").click()
        expect(panel.locator("[data-turns] .turnrow")).to_have_count(3)


#: The busy board's shown width, its grid's least width with every branch whole, and
#: whether the board lets its branches wrap.
GRID_ROOM = """(page) => {
  const board = page.shadowRoot.querySelector(".board");
  const inner = board.querySelector(".inner");
  const squeezed = board.classList.contains("squeezed");
  board.classList.remove("squeezed");
  inner.style.width = "min-content";
  const least = inner.getBoundingClientRect().width;
  inner.style.width = "";
  board.classList.toggle("squeezed", squeezed);
  return { shown: board.clientWidth, least, squeezed };
}"""


def test_a_busy_boards_columns_fit_a_desk_page_with_every_branch_whole(ui_shells, install_options,
                                                                       ui_contexts):
    # At the narrowest desk width the clip check walks, the busy board holds its grid with
    # every branch whole, so it lets none wrap.
    own = ui_shells(**install_options)
    seed_busy_board(own)
    page = ui_contexts(own, viewport={"width": 1280, "height": 900}).pages[0]
    panel = open_panel(page)
    expect(panel.locator(".box")).to_have_count(len(BUSY_BOARD))
    room = panel.evaluate(GRID_ROOM)
    assert room["least"] <= room["shown"], room
    assert not room["squeezed"], room


#: Each stage cell's branch: its text, its height, and whether it is drawn on two lines;
#: and each board line's height, its stage cell's and its where-it-is cell's.
STAGE_ROWS = """(page) => {
  const board = page.shadowRoot.querySelector(".board");
  const height = (one) => one.getBoundingClientRect().height;
  return {
    branches: [...board.querySelectorAll(".line .stagecell .branch")].map((branch) => ({
      text: branch.textContent.trim(), height: height(branch), two: branch.querySelector(".two") !== null })),
    lines: [...board.querySelectorAll(".line")].map((line) => ({
      line: height(line), stage: height(line.querySelector(".stagecell")),
      phrase: height(line.querySelector(".phrase")) })),
  };
}"""


def test_a_busy_boards_branches_stay_whole_in_their_lines_at_desk_widths(ui_shells,
                                                                        install_options,
                                                                        ui_contexts):
    # A branch of 40 characters or fewer is one row at every desk width, and every stage
    # cell fits its line's 38 px: a line is taller only where its where-it-is codes wrap.
    own = ui_shells(**install_options)
    seed_busy_board(own)
    page = ui_contexts(own, viewport={"width": 1280, "height": 900}).pages[0]
    panel = open_panel(page)
    expect(panel.locator(".box")).to_have_count(len(BUSY_BOARD))
    for width in (1280, 1200, 1440, 1920):
        page.set_viewport_size({"width": width, "height": 900})
        expect(panel.locator(".board")).not_to_have_class(re.compile(r"\bsqueezed\b"))
        rows = panel.evaluate(STAGE_ROWS)
        shown = [one for one in rows["branches"] if one["text"]]
        assert shown, rows
        assert all(len(one["text"]) <= 40 and not one["two"] for one in shown), rows
        assert [one for one in shown if one["height"] > 20] == [], (width, rows)
        assert [one for one in rows["lines"] if one["stage"] > 38
                or one["line"] > max(38, one["phrase"]) + 0.5] == [], (width, rows)


def test_a_busy_board_too_narrow_for_its_whole_branches_wraps_them_and_still_fits(
        ui_shells, install_options, ui_contexts):
    # Below desk width the board can't hold its grid with every branch whole, so a branch
    # wraps after its hyphens and the board fits, its age inside it, with no sideways scroll.
    own = ui_shells(**install_options)
    seed_busy_board(own)
    page = ui_contexts(own, viewport={"width": 1100, "height": 900}).pages[0]
    panel = open_panel(page)
    expect(panel.locator(".box")).to_have_count(len(BUSY_BOARD))
    board = panel.locator(".board")
    expect(board).to_have_class(re.compile(r"\bsqueezed\b"))
    room = panel.evaluate(GRID_ROOM)
    assert room["least"] > room["shown"], room
    assert board.evaluate("(board) => board.scrollWidth - board.clientWidth") <= 0
    shown = board.bounding_box()
    for age in panel.locator(".line .age").all():
        box = age.bounding_box()
        assert box["x"] + box["width"] <= shown["x"] + shown["width"] + 0.5, box
    # Back at desk width, the branches are whole again.
    page.set_viewport_size({"width": 1280, "height": 900})
    expect(board).not_to_have_class(re.compile(r"\bsqueezed\b"))


#: Adds a face of the shell's own fonts drawn at 130% of their size, sets the page's text
#: in it, and loads it. A face from `local()` still loads, so the page's fonts finish
#: loading after the board is drawn, and the board's width stays the same.
WIDER_FONT = """() => {
  const face = new FontFace("Moxi Wider",
    'local("Adwaita Sans"), local("DejaVu Sans"), local("Arial"), local("Helvetica"), local("Segoe UI")',
    { sizeAdjust: "130%" });
  document.fonts.add(face);
  document.documentElement.style.setProperty("--moxi-font-sans", '"Moxi Wider", sans-serif');
  return face.load().then(() => face.status);
}"""


def test_a_busy_board_fits_again_when_a_wider_font_loads_after_it_is_drawn(ui_shells,
                                                                           install_options,
                                                                           ui_contexts):
    # The board's width doesn't change when its font does, so the board looks again when
    # the page's fonts finish loading: too narrow now for every branch whole, it lets them
    # wrap.
    own = ui_shells(**install_options)
    seed_busy_board(own)
    page = ui_contexts(own, viewport={"width": 1280, "height": 900}).pages[0]
    panel = open_panel(page)
    expect(panel.locator(".box")).to_have_count(len(BUSY_BOARD))
    board = panel.locator(".board")
    expect(board).not_to_have_class(re.compile(r"\bsqueezed\b"))
    shown = board.evaluate("(board) => board.clientWidth")
    page.evaluate(WIDER_FONT)
    expect(board).to_have_class(re.compile(r"\bsqueezed\b"))
    assert board.evaluate("(board) => board.clientWidth") == shown
    room = panel.evaluate(GRID_ROOM)
    assert room["least"] > room["shown"], room


#: Each board line's top and bottom, its ▼ boxes and its step words' boxes, through each
#: mark's shadow root.
LINE_BOXES = """(lines) => lines.map((line) => {
  const marks = [...line.querySelectorAll("moxi-ui-mark")].map((mark) => mark.shadowRoot);
  const boxes = (selector) => marks.flatMap((root) => [...root.querySelectorAll(selector)])
    .map((one) => one.getBoundingClientRect()).filter((box) => box.height > 0)
    .map((box) => ({ top: box.top, bottom: box.bottom }));
  const box = line.getBoundingClientRect();
  // An open build's words row: its words are its text.
  const text = line.classList.contains("usual") ? [line.querySelector(".usualin").getBoundingClientRect()]
    .map((one) => ({ top: one.top, bottom: one.bottom })) : null;
  return { top: box.top, bottom: box.bottom, heres: boxes(".here"), words: text ?? boxes(".word") };
})"""

#: The least clear space between a line's ▼ and the step words of the line above, or the
#: words of the open build above it.
CLEAR = 3


def test_a_current_steps_mark_stays_clear_of_the_line_above(ui_shells, ui_shell_options,
                                                            times_page):
    # A shell of its own: three stages, each with its build open, are three lines in a
    # row that each mark a current step.
    own = ui_shells(**ui_shell_options)
    tally = "kestrel/tally"
    with page_kit.under(own):
        rounds_dir = page_kit.seed(page_kit.shell_home(own) / "notes")
        opening.open_round(tally, description="a round of three builds", by="planner",
                           flow="staged")
        page_kit.design(rounds_dir / "tally", tally,
                        "\n".join(page_kit.stage(f"B{n}") for n in (1, 2, 3)))
        for n in (1, 2, 3):
            page_kit.append(rounds_dir / "tally", "build.commissioned", stage=f"B{n}",
                            repo="kestrel", branch=f"branch-b{n}", base=page_kit.BASE,
                            target="main", builder="builder-1", build=f"{n:016x}",
                            worktree=f"/w/tally-B{n}")
    panel = open_panel(times_page(own))
    expect(panel.locator(f'moxi-ui-rail[data-round="{tally}"]')).to_have_count(3)
    expect(panel.locator(f'moxi-ui-rail[data-round="{tally}"] .here')).to_have_count(3)
    lines = panel.locator(".line, .usual").evaluate_all(LINE_BOXES)
    checked = 0
    for upper, lower in zip(lines, lines[1:]):
        if abs(upper["bottom"] - lower["top"]) > 0.5 or not upper["words"]:
            continue
        lowest = max(word["bottom"] for word in upper["words"])
        for here in lower["heres"]:
            assert here["top"] >= lowest + CLEAR, (upper, lower)
            checked += 1
    # The tally's three lines alone give two such pairs, each under its build's words.
    assert checked >= 2, lines

def test_a_rounds_card_and_the_key_open(shell, ui_page):
    panel = open_panel(ui_page)
    panel.locator(f'.cardlink[data-name="{BUSY}"]').click()
    pop = popover(panel)
    expect(pop.locator(".title")).to_have_text("billing-export")
    expect(pop).to_contain_text("billing export")
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/card/kestrel/billing-export$"))
    panel.get_by_role("button", name="Key").click()
    expect(pop.locator(".title")).to_have_text("Key")
    expect(pop).to_contain_text("Built in a round of its own.")
    expect(pop.locator("moxi-ui-mark")).to_have_count(8)


def test_where_it_is_shows_codes_with_their_words_and_the_key_lists_them(install_page):
    panel = open_panel(install_page)
    line = panel.locator(".line").filter(
        has=install_page.locator(f'moxi-ui-rail[data-round="{BUSY}"][data-line="0"]'))
    phrase = line.locator(".phrase")
    questions = phrase.get_by_role("img", name="2 questions", exact=True)
    expect(questions).to_have_text("2Q")
    expect(questions).to_have_attribute("title", "2 questions")
    back = phrase.get_by_role("img", name="B1 sent back", exact=True)
    expect(back).to_have_text("B1 back")
    expect(back).to_have_attribute("title", "B1 sent back")
    # The words are each code's title and name, never its text.
    expect(phrase).not_to_contain_text("questions")
    expect(phrase).not_to_contain_text(",")
    panel.get_by_role("button", name="Key").click()
    pop = popover(panel)
    codes = pop.locator(".key-code")
    expect(codes).to_have_count(15)
    expect(codes.filter(has_text="21Q")).to_contain_text("21 questions wait on you.")
    expect(codes.filter(has_text="B7 start L")).to_contain_text("ready to start, by the lead")
    expect(pop).to_contain_text("Roles: L the lead, B the builder, C the checker")


#: Each round row's edges and border, and the board grid's own edges.
ROW_EDGES = """(rows) => rows.map((row) => {
  const at = row.getBoundingClientRect(), style = getComputedStyle(row);
  const grid = row.parentElement.getBoundingClientRect();
  return { name: row.dataset.roundRow, top: at.top, bottom: at.bottom, left: at.left, right: at.right,
           gridLeft: grid.left, gridRight: grid.right, border: style.borderTopWidth,
           radius: style.borderTopLeftRadius, sizing: style.boxSizing };
})"""


def test_each_round_sits_in_one_box(install_page):
    panel = open_panel(install_page)
    panel.get_by_role("button", name=re.compile(r"stages not started")).click()
    busy = panel.locator(f'[data-round-row="{BUSY}"]')
    expect(busy).to_have_count(1)
    # The round's every line and its fold are in its one box.
    rails = panel.locator(f'moxi-ui-rail[data-round="{BUSY}"]')
    expect(rails).not_to_have_count(1)
    expect(busy.locator("moxi-ui-rail[data-round]")).to_have_count(rails.count())
    expect(busy.locator(".fold")).to_have_count(1)
    rows = panel.locator(".roundrow").evaluate_all(ROW_EDGES)
    assert {row["name"] for row in rows} >= {BUSY, page_kit.SMALL}
    assert len(rows) == len({row["name"] for row in rows})
    for row in rows:
        assert row["border"] == "1px" and row["radius"] == "8px", row
        assert row["sizing"] == "border-box", row
        assert abs(row["left"] - row["gridLeft"]) < 0.5, row
        assert abs(row["right"] - row["gridRight"]) < 0.5, row
    for upper, lower in zip(rows, rows[1:]):
        assert lower["top"] - upper["bottom"] >= 8 - 0.5, (upper, lower)


def test_a_round_cards_newest_rulings_carry_the_operators_words_and_what_each_answers(
        ui_shells, ui_shell_options, times_page):
    # A shell of its own, so the rulings it adds change no other test's counts.
    own = ui_shells(**ui_shell_options)
    words = 'Asked: "What is the file named after?"\nSaid: "the account"'
    with page_kit.under(own):
        page_kit.seed(page_kit.shell_home(own) / "notes")
        ruling.rule(BUSY, item="Q1", chose="new", record=page_kit.PTR, by="lead",
                    at="2026-01-03T00:00:00Z")
        ruling.rule(BUSY, text="Exports name the file after the account.", said=words,
                    record=page_kit.PTR, by="lead", at="2026-01-04T00:00:00Z")
    page = times_page(own)
    panel = open_panel(page)
    panel.locator(f'.cardlink[data-name="{BUSY}"]').click()
    rulings = popover(panel).locator(".sec").filter(
        has=page.get_by_role("heading", name="Newest rulings"))
    rows = rulings.locator(".row")
    expect(rows).to_have_text([
        re.compile(r"^C3 Exports name the file after the account\."),
        'Said: Asked: "What is the file named after?" Said: "the account"',
        re.compile(r"^C2 "),
        "Answers Q1: Which name does the export keep?",
        "Chose new: the new name",
        re.compile(r"^C1 Exports keep a header row\."),
        "Said: the operator's words",
    ])
    # The operator's words keep their line break.
    expect(rows.nth(1)).to_have_js_property("innerText", f"Said: {words}")


def test_an_address_opens_its_popover_and_one_gone_says_so(shell, ui_page):
    panel = open_panel(ui_page, "step/kestrel/billing-export/check/B1")
    expect(popover(panel).locator(".title")).to_have_text("check of B1")
    panel = open_panel(ui_page, "question/kestrel/billing-export/Q9")
    expect(popover(panel)).to_have_count(0)
    expect(panel.locator(".foot")).to_contain_text("Question Q9 of kestrel/billing-export is no longer open")


def test_a_new_question_appears_without_a_reload(ui_shells, ui_shell_options, times_page):
    # A shell of its own, so the question it adds changes no other test's counts.
    own = ui_shells(**ui_shell_options)
    with page_kit.under(own):
        page_kit.seed(page_kit.shell_home(own) / "notes")
    panel = open_panel(times_page(own))
    waiting = panel.locator(".nowasks .nowhead .n")
    expect(waiting).to_have_text("4")
    with page_kit.under(own):
        asking.ask("kestrel/ledger", "Which ledger comes first?", by="scout", origin="comms:1")
    expect(waiting).to_have_text("5", timeout=20_000)


#: The board's route, as the page reads it.
BOARD_ROUTE = "**/m/rounds/api/rounds"
#: The shell's stream, while it carries rounds' topic.
ROUNDS_STREAM = re.compile(r".*/m/ui/api/push\?topics=.*rounds\.rounds.*")


def own_shell(ui_shells, ui_shell_options):
    """A shell of its own with `page_kit`'s rounds, so what a test changes moves no other
    test's counts."""
    own = ui_shells(**ui_shell_options)
    with page_kit.under(own):
        page_kit.seed(page_kit.shell_home(own) / "notes")
    return own


def ask_one_more(shell) -> None:
    """A question in a round with none, which turns the count of asks to 5."""
    with page_kit.under(shell):
        asking.ask("kestrel/ledger", "Which ledger comes first?", by="scout", origin="comms:1")


@pytest.mark.parametrize("folded", [False, True])
def test_docket_and_ask_popovers_return_to_the_control_that_opened_them(
        shell, ui_shells, ui_shell_options, ui_contexts, folded):
    own = own_shell(ui_shells, ui_shell_options) if folded else shell
    if folded:
        with page_kit.under(own):
            holder = "kestrel/extra-asks"
            opening.open_round(holder, description="A design with questions", by="planner", flow="full")
            for n in range(5):
                asking.ask(holder, f"What should extra field {n} be?", by="scout", blocks="all",
                           origin=page_kit.PTR, at="2026-01-01T00:00:00Z")
    page = ui_contexts(own).pages[0]
    panel = open_panel(page)
    asker = panel.locator(".nowcard").filter(has_text="Which name does the export keep?")
    question = asker.get_by_role("button", name="Answer")
    if folded:
        expect(asker).to_have_count(0, timeout=5_000)
    else:
        expect(question).to_be_visible()

    docket = mark(panel, "docket")
    docket.click()
    pop = popover(panel)
    expect(pop.locator(".title")).to_have_text("Question Q1")
    assert pop.evaluate("(pop, marker) => pop.anchor === marker", docket.element_handle())
    page.keyboard.press("Escape")
    expect(docket.get_by_role("button")).to_be_focused()

    if folded:
        panel.get_by_role("button", name="Show all 9").click()
    question.click()
    expect(pop.locator(".title")).to_have_text("Question Q1")
    assert pop.evaluate("(pop, button) => pop.anchor === button", question.element_handle())
    page.keyboard.press("Escape")
    expect(question).to_be_focused()


def test_switches_count_as_asks_without_entering_the_walk(ui_shells, ui_shell_options, ui_contexts):
    own = ui_shells(**ui_shell_options)
    name = "kestrel/switches"
    with page_kit.under(own):
        notes_dir = page_kit.shell_home(own) / "notes"
        page_kit.add_project("kestrel", notes_dir)
        opening.open_round(name, description="Two settings", by="planner")
        round_dir = notes_dir / "rounds" / "switches"
        for n in (1, 2):
            page_kit.append(round_dir, "switch.recorded", id=f"N{n}", what=f"Setting {n}",
                            how=f"Enable setting {n}", needs="operator")
    page = ui_contexts(own).pages[0]
    panel = open_panel(page)
    asks = panel.get_by_role("region", name="waiting on you")
    walk = asks.get_by_role("button", name="Go through in order")
    expect(asks.get_by_role("heading", name="2 waiting on you")).to_be_visible()
    expect(walk).to_have_count(0, timeout=5_000)

    with page_kit.under(own):
        asking.ask(name, "Which setting goes first?", by="scout", origin=page_kit.PTR)
    open_panel(page)
    expect(asks.get_by_role("heading", name="3 waiting on you")).to_be_visible()
    expect(walk).to_have_count(0)

    with page_kit.under(own):
        asking.ask(name, "Who checks the settings?", by="scout", origin=page_kit.PTR)
    open_panel(page)
    expect(asks.get_by_role("heading", name=re.compile(r"^4 waiting on you"))).to_be_visible()
    walk.click()
    pop = popover(panel)
    expect(pop.locator(".title")).to_have_text("Question Q1")
    expect(pop).to_contain_text("1 of 2")
    next_ = pop.get_by_role("button", name="Next")
    next_.click()
    expect(pop.locator(".title")).to_have_text("Question Q2")
    expect(next_).to_be_disabled()


@pytest.fixture
def stuck_with_job(ui_shells, ui_shell_options):
    own = own_shell(ui_shells, ui_shell_options)
    with page_kit.under(own):
        round_dir = page_kit.shell_home(own) / "notes" / "rounds" / "billing-export"
        old = log.stamp(time.time() - 13 * 3600)
        log.append(log.round_log(round_dir), "build.commissioned", {
            "stage": "B3", "repo": "kestrel", "branch": "branch-b3", "base": page_kit.BASE,
            "target": "main", "builder": "builder-1", "build": "3333333333333333",
            "worktree": "/w/B3"}, by="lead", at=old)
        log.append(log.round_log(round_dir), "verdict.recorded", {
            "kind": "build", "verdict": "fold-first", "stage": "B3", "head": page_kit.TIP,
            "by": "checker", "model": "m", "report": "report-3.md",
            "waits": [{"id": "W1", "text": "Review the export names."}]}, by="lead", at=old)
        page_kit.append(round_dir, "switch.recorded", id="N1", what="The export setting",
                        how="Enable the export setting", needs="operator")
    return own


def test_stuck_card_actions_open_distinct_records_and_restore_focus(stuck_with_job, ui_contexts):
    page = ui_contexts(stuck_with_job).pages[0]
    panel = open_panel(page)
    stuck = panel.get_by_role("region", name="stuck").locator(".nowcard").filter(has_text="branch-b3")
    build = stuck.get_by_role("button", name="Open", exact=True)
    job = stuck.get_by_role("button", name="You also have a job for it.")
    pop = popover(panel)
    build.click()
    expect(pop).to_be_visible()
    expect(page).to_have_url(re.compile(r"/step/.+/B3$"))
    job.click()
    expect(pop.locator(".title")).to_have_text("Job B3.W1")
    expect(job).to_have_attribute("aria-expanded", "true")
    expect(build).to_have_attribute("aria-expanded", "false")
    build.click()
    expect(pop).to_be_visible()
    expect(page).to_have_url(re.compile(r"/step/.+/B3$"))
    page.keyboard.press("Escape")
    expect(build).to_be_focused()
    job.click()
    expect(pop.locator(".title")).to_have_text("Job B3.W1")
    page.keyboard.press("Escape")
    expect(job).to_be_focused()

    asks = panel.get_by_role("region", name="waiting on you")
    asks.get_by_role("button", name=re.compile(r"^Show all")).click()
    switch = asks.locator(".nowcard").filter(has_text="The export setting").get_by_role("button", name="Open")
    switch.click()
    expect(pop.locator("[data-switch-marked]")).to_contain_text("The export setting")
    page.keyboard.press("Escape")
    expect(switch).to_be_focused()


def test_the_phone_opens_read_only_job_and_switch_records(stuck_with_job, ui_contexts):
    page = ui_contexts(stuck_with_job, viewport={"width": 390, "height": 844}).pages[0]
    panel = open_panel_phone(page)
    stuck = panel.get_by_role("region", name="stuck").locator(".nowcard").filter(has_text="branch-b3")
    stuck.get_by_role("button", name="You also have a job for it.").click()
    job = panel.get_by_role("dialog", name="Job B3.W1")
    expect(job).to_contain_text("Review the export names.", timeout=5_000)
    expect(job.get_by_role("button")).to_have_count(1)
    job.get_by_role("button", name="Close").click()
    stuck.get_by_role("button", name="Open", exact=True).click()
    expect(panel.locator(f'[data-round-btn="{BUSY}"]')).to_have_attribute("aria-expanded", "true")
    expect(panel.get_by_role("dialog", name="billing-export")).to_have_count(0)

    page.goto(f"/m/rounds/switch/{BUSY}/N1")
    card = panel.get_by_role("dialog", name="billing-export")
    marked = card.locator("[data-switch-marked]")
    expect(marked).to_contain_text("The export setting")
    expect(marked).to_contain_text("Enable the export setting")
    expect(marked).to_contain_text(f"moxi rounds rule {BUSY} N1=on|off --record PTR")
    expect(card.get_by_role("button")).to_have_count(1)


def first_reading(page, held: dict) -> list:
    """While `held["on"]`, the board route answers as a server reading its first board
    does: a mark of another start, `reading`, and no board keys. Gives the reads it
    answered so."""
    answered: list = []

    def answer(route):
        if not held["on"]:
            route.continue_()
            return
        answered.append(route.request.url)
        route.fulfill(json={"mark": "0f0f0f0f.0", "behind": False,
                            "reading": {"done": 1, "of": 3}, "now": time.time()})

    page.route(BOARD_ROUTE, answer)
    return answered


def wait_until(page, ready, what: str, timeout_s: float = 20.0) -> None:
    """Lets the page run until `ready()`; fails naming `what`."""
    end = time.monotonic() + timeout_s
    while not ready():
        assert time.monotonic() < end, f"no {what} in {timeout_s:g} s"
        page.wait_for_timeout(100)


def test_a_board_behind_says_reading_again_and_is_read_at_the_next_mark(ui_shells,
                                                                       ui_shell_options,
                                                                       times_page):
    own = own_shell(ui_shells, ui_shell_options)
    page = times_page(own)
    streams: list = []
    page.on("request", lambda request: streams.append(request.url)
            if ROUNDS_STREAM.match(request.url) else None)
    panel = open_panel(page)
    waiting = panel.locator(".nowasks .nowhead .n")
    expect(waiting).to_have_text("4")
    # The stream's first event, the board's own mark, has come and gone.
    wait_until(page, lambda: len(streams) >= 1, "stream with rounds' topic")
    page.wait_for_timeout(1_000)
    reads: list = []

    def behind(route):
        reads.append(route.request.url)
        answer = route.fetch()
        route.fulfill(response=answer, json={**answer.json(), "behind": True})

    page.route(BOARD_ROUTE, behind)
    ask_one_more(own)
    expect(waiting).to_have_text("5", timeout=25_000)
    expect(panel.locator(".foot")).to_contain_text(re.compile(r"Read .+, reading again"))
    # With the stream up and no new mark, the route isn't read again: past one of the
    # poller's looks, and well short of the 30 s a behind board waits.
    read = len(reads)
    page.wait_for_timeout(7_000)
    assert len(reads) == read, reads
    with page_kit.under(own):
        asking.ask("kestrel/ledger", "Which ledger closes first?", by="scout", origin="comms:2")
    expect(waiting).to_have_text("6", timeout=25_000)
    assert len(reads) > read


def test_a_server_started_again_under_an_open_page_keeps_its_rows_until_the_new_board(
        ui_shells, ui_shell_options, times_page):
    own = own_shell(ui_shells, ui_shell_options)
    page = times_page(own)
    panel = open_panel(page)
    waiting = panel.locator(".nowasks .nowhead .n")
    expect(waiting).to_have_text("4")
    held = {"on": True}
    answered = first_reading(page, held)
    # The change's new mark reads the route, which answers as a server just started does.
    ask_one_more(own)
    wait_until(page, lambda: len(answered) >= 1, "read of the route after the new mark", 25.0)
    expect(panel.locator(".foot")).to_contain_text("reading again")
    expect(panel.locator(".stale")).to_have_count(1)
    expect(panel.locator(f'moxi-ui-rail[data-round="{BUSY}"]').first).to_be_visible()
    expect(waiting).to_have_text("4")
    expect(panel.locator('[data-line="reading"]')).to_have_count(0)
    # It reads again by itself, with no event.
    wait_until(page, lambda: len(answered) >= 2, "second read while the server reads")
    held["on"] = False
    expect(waiting).to_have_text("5", timeout=10_000)
    expect(panel.locator(".stale")).to_have_count(0)
    expect(panel.locator(".foot")).not_to_contain_text("reading again")


def test_the_topics_count_shows_while_the_first_read_of_the_route_still_waits(shell,
                                                                             ui_page):
    told = {"mark": "0f0f0f0f.0", "read_at": None, "reading": {"done": 2, "of": 3}}
    ui_page.add_init_script(
        f"window.heldTopics = {json.dumps({'rounds.rounds': json.dumps(told)})}")
    ui_page.add_init_script(HELD_TOPICS)
    held, waiting = {"on": True}, []
    ui_page.route(BOARD_ROUTE, lambda route: waiting.append(route) if held["on"]
                  else route.continue_())
    ui_page.goto("/m/rounds/")
    panel = ui_page.locator("#moxi-panel > moxi-rounds-page")
    line = panel.locator('[data-line="reading"]')
    expect(line).to_have_text("Reading 2 of 3 rounds")
    # The one read made is still unanswered.
    assert len(waiting) == 1
    ui_page.evaluate("delete window.heldTopics['rounds.rounds']")
    held["on"] = False
    waiting[0].continue_()
    expect(panel.locator(".nowasks .nowhead .n")).to_have_text("4")
    expect(line).to_have_count(0)


def test_an_address_opened_during_the_first_reading_opens_when_the_board_is_whole(shell,
                                                                                ui_page):
    held = {"on": True}
    answered = first_reading(ui_page, held)
    ui_page.goto("/m/rounds/step/kestrel/billing-export/check/B1")
    panel = ui_page.locator("#moxi-panel > moxi-rounds-page")
    expect(panel.locator('[data-line="reading"]')).to_have_text("Reading 1 of 3 rounds")
    wait_until(ui_page, lambda: len(answered) >= 2, "second read while the server reads")
    expect(popover(panel)).to_have_count(0)
    expect(panel).not_to_contain_text("no longer open")
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/step/kestrel/billing-export/check/B1$"))
    held["on"] = False
    expect(popover(panel).locator(".title")).to_have_text("check of B1", timeout=10_000)
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/step/kestrel/billing-export/check/B1$"))
    expect(panel.locator('[data-line="reading"]')).to_have_count(0)


@pytest.fixture
def hold_first_rows(ui_page):
    held = {"on": True}

    def answer(route):
        """While held, the server's first reading with every row but SMALL's read."""
        if not held["on"]:
            route.continue_()
            return
        deadline = time.monotonic() + 10
        while True:
            timeout_ms = int((deadline - time.monotonic()) * 1_000)
            assert timeout_ms > 0, "the server did not return a whole board within 10 s"
            whole = route.fetch(timeout=timeout_ms).json()
            if whole.get("reading") is None:
                break
        so_far = {key: whole[key] for key in ("today", "columns", "waiting", "counted",
                                              "closed", "notices")}
        so_far["rounds"] = [one for one in whole["rounds"] if one["name"] != page_kit.SMALL]
        route.fulfill(json={"mark": "0f0f0f0f.0", "behind": False, "now": time.time(),
                            "reading": {"done": 2, "of": 3}, "so_far": so_far})

    ui_page.route(BOARD_ROUTE, answer)

    def release():
        held["on"] = False

    return release


def test_the_first_rows_show_under_the_count_and_one_pressed_opens_with_the_board(
        shell, ui_page, hold_first_rows):
    ui_page.goto("/m/rounds/")
    panel = ui_page.locator("#moxi-panel > moxi-rounds-page")
    expect(panel.locator('[data-line="reading"]')).to_have_text("Reading 2 of 3 rounds")
    read = panel.locator("[data-so-far]")
    expect(read.locator(".nowasks .nowhead .n")).to_have_text("4")
    # Where each build stands isn't served before the first whole board.
    expect(read.locator(".nowstuck [data-reading]")).to_have_text("still reading")
    expect(read.locator(".running [data-reading]")).to_have_text("still reading")
    read.get_by_role("button", name="Expand all").evaluate("el => el.click()")
    expect(mark(panel, "docket")).to_have_count(1)
    expect(panel.locator(f'moxi-ui-rail[data-round="{page_kit.SMALL}"]')).to_have_count(0)
    expect(panel.locator(".foot")).to_have_count(0)
    # A marker pressed now is kept, and opens once the board is whole.
    mark(panel, "docket").click()
    expect(popover(panel)).to_have_count(0)
    expect(ui_page).not_to_have_url(re.compile(r"/m/rounds/$"))
    hold_first_rows()
    pop = popover(panel)
    expect(pop.locator(".question")).to_have_text("Which name does the export keep?",
                                                  timeout=10_000)
    expect(panel.locator('[data-line="reading"]')).to_have_count(0)
    expect(panel.locator("[data-so-far]")).to_have_count(0)
    expect(mark(panel, "build|B1", round_=page_kit.SMALL)).to_have_count(1)


@pytest.mark.parametrize("close", ["all", "one"])
def test_closing_first_rows_after_expand_all_keeps_them_closed(
        shell, ui_page, hold_first_rows, close, monkeypatch):
    fetch = Route.fetch
    first = True

    def fetch_board(route, **options):
        nonlocal first
        if first:
            first = False
            # The server can return a progress answer before it has a whole board.
            return SimpleNamespace(json=lambda: {"reading": {"done": 1, "of": 3}})
        return fetch(route, **options)

    monkeypatch.setattr(Route, "fetch", fetch_board)
    ui_page.goto("/m/rounds/")
    panel = ui_page.locator("#moxi-panel > moxi-rounds-page")
    read = panel.locator("[data-so-far]")
    expand = read.get_by_role("button", name="Expand all")
    billing = panel.locator(f'[data-round-btn="{BUSY}"]')
    nest = panel.locator(f'[data-round-btn="{page_kit.SMALL}"]')
    expect(expand).to_be_visible()
    expand.evaluate("el => el.click()")
    expect(billing).to_have_attribute("aria-expanded", "true")
    if close == "all":
        read.get_by_role("button", name="Collapse all").evaluate("el => el.click()")
    else:
        billing.evaluate("el => el.click()")
    expect(billing).to_have_attribute("aria-expanded", "false")
    hold_first_rows()
    expect(read).to_have_count(0)
    expect(billing).to_have_attribute("aria-expanded", "false")
    expect(nest).to_have_attribute("aria-expanded", "false" if close == "all" else "true")


@pytest.mark.parametrize("width", [390, 1440])
def test_empty_asks_show_zero_only_after_the_first_read(ui_shells, ui_shell_options,
                                                       ui_contexts, width):
    own = ui_shells(**ui_shell_options)
    with page_kit.under(own):
        page_kit.add_project("kestrel", page_kit.shell_home(own) / "notes")
        opening.open_round("kestrel/reading", description="A round with no asks", by="planner")
    page = ui_contexts(own, viewport={"width": width, "height": 844}).pages[0]
    held = True

    def answer(route):
        if not held:
            route.continue_()
            return
        whole = route.fetch().json()
        so_far = {key: whole[key] for key in ("today", "columns", "waiting", "counted", "closed", "notices")}
        so_far["rounds"] = []
        route.fulfill(json={"mark": "0f0f0f0f.0", "behind": False, "now": time.time(),
                            "reading": {"done": 0, "of": 1}, "so_far": so_far})

    page.route(BOARD_ROUTE, answer)
    page.goto("/m/rounds/")
    asks = page.get_by_role("region", name="waiting on you")
    expect(asks.get_by_role("heading")).to_contain_text("still reading", timeout=5_000)
    expect(asks.get_by_text("Nothing waits on you.")).to_have_count(0)
    held = False
    expect(asks.get_by_role("heading", name="0 waiting on you")).to_be_visible()
    expect(asks.get_by_text("Nothing waits on you.")).to_be_visible()


def test_a_change_made_while_the_stream_is_down_shows_when_it_is_back(ui_shells,
                                                                     ui_shell_options,
                                                                     times_page):
    own = own_shell(ui_shells, ui_shell_options)
    page = times_page(own)
    streams: list = []
    page.on("request", lambda request: streams.append(request.url)
            if ROUNDS_STREAM.match(request.url) else None)
    panel = open_panel(page)
    waiting = panel.locator(".nowasks .nowhead .n")
    expect(waiting).to_have_text("4")
    wait_until(page, lambda: len(streams) >= 1, "stream with rounds' topic")
    # The stream goes down: every reopen is turned away as busy, to be tried in 1 s, and
    # one more topic makes the shell's client close the open stream and reopen it.
    page.route(ROUNDS_STREAM, lambda route: route.fulfill(
        status=503, json={"error": "busy"}, headers={"Retry-After": "1"}))
    opened = len(streams)
    page.evaluate("async () => { const client = await import('/m/ui/client.js');"
                  " client.subscribe('ui', 'checks', () => {}); }")
    wait_until(page, lambda: len(streams) > opened + 1, "reopen of the stream turned away")
    ask_one_more(own)
    key = page.evaluate("localStorage.getItem('moxi-ui-key')")

    def gathered() -> bool:
        board = page.request.get("/m/rounds/api/rounds", headers={"X-Moxi-Key": key}).json()
        return not board.get("behind") and len(board.get("waiting", {}).get("questions", [])) == 4

    wait_until(page, gathered, "board with the new question at the server", 30.0)
    expect(waiting).to_have_text("4")
    page.unroute(ROUNDS_STREAM)
    expect(waiting).to_have_text("5", timeout=15_000)


def test_a_ruling_opens_from_a_cards_newest_rulings_and_offers_its_correction(shell, ui_page):
    panel = open_panel(ui_page)
    panel.locator(f'.cardlink[data-name="{BUSY}"]').click()
    pop = popover(panel)
    expect(pop.locator(".title")).to_have_text("billing-export")
    pop.get_by_role("button", name="C1", exact=True).click()
    expect(pop.locator(".title")).to_have_text("Ruling C1")
    expect(pop.locator(".question")).to_have_text("Exports keep a header row.")
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/ruling/kestrel/billing-export/C1$"))
    expect(pop.get_by_role("button", name="That's what I said")).to_have_count(0)
    pop.get_by_role("button", name="Not what I said…").click()
    pop.get_by_role("textbox", name="What you said").fill("Exports keep no header row.")
    pop.get_by_role("button", name="Add to answers").click()
    row = panel.get_by_role("region", name="Your answers").locator(".trow")
    expect(row).to_contain_text("Not what I said")
    expect(row).to_contain_text("Exports keep no header row.")


def test_an_older_ended_rounds_ruling_opens_from_its_card_and_old_address(
        ui_shells, ui_shell_options, times_page):
    own = ui_shells(**ui_shell_options)
    with page_kit.under(own):
        rounds_dir = page_kit.seed(page_kit.shell_home(own) / "notes")
        older = page_kit.seed_older_ended_round(rounds_dir)
    page = times_page(own)
    panel = open_panel(page)
    expect(panel.locator(f'.recent [data-round="{older}"]')).to_have_count(0)
    panel.get_by_role("button", name=re.compile(r"closed rounds?$")).click()
    panel.locator(f'.closed [data-name="{older}"]').click()
    pop = popover(panel)
    expect(pop.locator(".title")).to_have_text("older")
    pop.get_by_role("button", name="C1", exact=True).click()
    expect(pop.locator(".title")).to_have_text("Ruling C1")
    expect(pop.get_by_role("button", name="Not what I said…")).to_be_visible()

    panel = open_panel(page, f"shown/{older}/C1")
    pop = popover(panel)
    expect(pop.locator(".title")).to_have_text("Ruling C1")
    expect(pop.get_by_role("button", name="Not what I said…")).to_be_visible()


def test_a_ruling_of_a_round_with_no_docket_opens_under_its_line(ui_shells, ui_shell_options,
                                                                 times_page, ui_times):
    # A shell of its own, so the round it adds changes no other test's counts.
    own = ui_shells(**ui_shell_options)
    quick = "kestrel/quick"
    with page_kit.under(own):
        page_kit.seed(page_kit.shell_home(own) / "notes")
        page_kit.write_config(page_kit.CONFIG + textwrap.dedent("""\
            [flows.quick]
            steps = [ { step = "design", by = "lead" }, { step = "build", by = "builder" },
                      { step = "finish", by = "builder" } ]
            """))
        opening.open_round(quick, description="a round with no docket", by="planner",
                           flow="quick")
        # Recorded before this second: a ruling of the second a list is read in waits
        # for the next list.
        ruling.rule(quick, text="Quick rounds skip the docket.",
                    said="the operator's words,\nin two lines", record=page_kit.PTR, by="lead",
                    at="2026-01-02T00:00:00Z")
    page = times_page(own)
    panel = open_panel(page)
    expect(panel.locator(f'moxi-ui-rail[data-round="{quick}"][data-line="0"] '
                         'moxi-ui-mark[key="docket"]')).to_have_count(0)
    page.goto(f"/m/rounds/ruling/{quick}/C1")
    pop = popover(panel)
    expect(pop.locator(".title")).to_have_text("Ruling C1")
    expect(pop).to_be_in_viewport()
    expect(pop.get_by_role("button", name="Not what I said…")).to_be_visible()
    clock = "5:30 AM" if ui_times.clock == "12-hour" else "05:30"
    expect(pop).to_contain_text(f"Ruled Jan 2 {clock}.")
    # Its older address opens the same view.
    panel = open_panel(page, f"shown/{quick}/C1")
    pop = popover(panel)
    expect(pop.locator(".title")).to_have_text("Ruling C1")
    expect(pop).to_be_in_viewport()
    # The operator's words keep their line break.
    expect(pop.get_by_text("Said: ")).to_have_js_property(
        "innerText", "Said: the operator's words,\nin two lines")


def test_a_sent_correction_reads_recorded_with_who_recorded_it(ui_shells, ui_shell_options,
                                                               times_page):
    # A shell of its own, so the rulings it adds change no other test's counts.
    own = ui_shells(**ui_shell_options)
    with page_kit.under(own):
        page_kit.seed(page_kit.shell_home(own) / "notes")
        # The agent records the correction from the message before the page looks.
        ruling.rule(BUSY, text="Exports keep no header row.", said="the operator's words", supersedes="C1",
                    record="comms:7000001", by="builder-1")
    act = "c" * 43
    sent = {"act": act, "holder": BUSY, "item": "C1", "kind": "correct", "chose": None,
            "text": "No header row.", "tell": None, "about": "Exports keep a header row.",
            "found": None,
            "receipt": {"act": act, "holder": BUSY, "item": "C1", "kind": "correct",
                        "state": "sent", "message": {"to": "atlas", "at": "2026-01-03T00:00:00Z",
                                                     "id": "7000001", "delivery": "delivered"}}}
    page = times_page(own)
    open_panel(page)
    page.evaluate("tray => localStorage.setItem(`moxi-rounds-tray:${location.origin}`, tray)",
                  json.dumps({"drafts": [], "sent": [sent], "messages": []}))
    panel = open_panel(page)
    row = panel.get_by_role("region", name="Your answers").locator(f'.trow[data-act="{act}"]')
    expect(row).to_contain_text("Recorded as C2: Exports keep no header row.")
    expect(row).to_contain_text("by builder-1")
    expect(row).not_to_contain_text("not recorded yet")


def test_a_sent_correction_finds_a_closed_rounds_replacing_ruling(ui_shells, ui_shell_options,
                                                                  times_page):
    # A shell of its own, so the round it adds changes no other test.
    own = ui_shells(**ui_shell_options)
    spare = "kestrel/spare"
    with page_kit.under(own):
        rounds_dir = page_kit.seed(page_kit.shell_home(own) / "notes")
        opening.open_round(spare, description="a round that closes", by="planner")
        ruling.rule(spare, text="Exports keep a header row.", said="the operator's words", record=page_kit.PTR, by="lead",
                    at="2026-01-02T00:00:00Z")
        ruling.rule(spare, text="Exports keep no header row.", said="the operator's words", supersedes="C1",
                    record="comms:7000001", by="builder-1", at="2026-01-03T00:00:00Z")
        page_kit.append(rounds_dir / "spare", "round.closed")
    act = "d" * 43
    sent = {"act": act, "holder": spare, "item": "C1", "kind": "correct", "chose": None,
            "text": "No header row.", "tell": None, "about": "Exports keep a header row.",
            "found": None,
            "receipt": {"act": act, "holder": spare, "item": "C1", "kind": "correct",
                        "state": "sent", "message": {"to": "atlas", "at": "2026-01-03T00:00:00Z",
                                                     "id": "7000001", "delivery": "delivered"}}}
    page = times_page(own)
    open_panel(page)
    page.evaluate("tray => localStorage.setItem(`moxi-rounds-tray:${location.origin}`, tray)",
                  json.dumps({"drafts": [], "sent": [sent], "messages": []}))
    panel = open_panel(page)
    row = panel.get_by_role("region", name="Your answers").locator(f'.trow[data-act="{act}"]')
    expect(row).to_contain_text("Recorded as C2: Exports keep no header row.")
    expect(row).to_contain_text("by builder-1")


def test_show_its_round_opens_the_round_and_scrolls_to_it(shell, ui_page):
    panel = open_panel(ui_page)
    panel.get_by_role("button", name="Collapse all").click()
    expect(panel.locator(f'[data-round-btn="{BUSY}"]')).to_have_attribute("aria-expanded", "false")
    panel.locator(".strip .card").filter(has_text="billing-export B1").first.click()
    popover(panel).get_by_role("button", name="Show its round").click()
    row = panel.locator(f'[data-round-btn="{BUSY}"]')
    expect(row).to_have_attribute("aria-expanded", "true")
    expect(row).to_be_in_viewport()
    expect(popover(panel)).to_have_count(0)
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/round/kestrel/billing-export$"))


def test_a_closed_rounds_name_opens_its_card(shell, ui_page):
    panel = open_panel(ui_page)
    panel.get_by_role("button", name="1 closed round").click()
    panel.locator(f'.closed [data-name="{SHUT}"]').click()
    pop = popover(panel)
    expect(pop.locator(".title")).to_have_text("archive")
    expect(pop).to_contain_text("Ended")


def test_stalls_and_unresolved_queue_notices_are_visible(
        ui_shells, ui_shell_options, times_page):
    own = ui_shells(**ui_shell_options)
    with page_kit.under(own):
        page_kit.seed(page_kit.shell_home(own) / "notes")
        notices.append({"event": notices.FREE, "id": "browser-free", "name": BUSY,
                        "scope": "B1", "step": "check"}, now=0)
        notices.append({"event": notices.TOLD, "id": "browser-told",
                        "recipient": "owner-a", "owner": True, "text": "stuck",
                        "stalls": [{"name": BUSY, "scope": "B1", "step": "check",
                                    "free": "browser-free",
                                    "since": "1970-01-01T00:00:00Z"}],
                        "key": ["stalls", "owner-a", "browser-told"]}, now=3600)
        notices.append({"event": notices.SENT, "told": "browser-told", "delivery": [{
                            "to": "owner-a", "delivery": telling.ERROR, "owner": True,
                            "why": "socket broke", "message_id": None}]}, now=3600)
        (notices.record_file().with_name(notices.RECORD)).write_text(
            "{\"event\": \"seen\", \"obligation\": [\"" + BUSY + "\", \"B9\", \"build\"]}\n")
        queue_file.append("kestrel", {
            "event": queue_file.TOLD, "key": "landed:lead", "to": "lead-a",
            "about": "B1 landed", "text": "B1 landed on main.",
            "delivery": telling.REFUSED, "why": "lead-a is unbound"})

    page = times_page(own)
    panel = open_panel(page)
    expect(panel.locator('[data-stall="B1:check"]')).to_contain_text(
        "Nobody has taken the check of B1. Its lead was told: owner-a error (socket broke).")
    unresolved = panel.get_by_role("region", name="Unresolved queue notices")
    expect(unresolved).to_contain_text("kestrel line 1: B1 landed to lead-a")
    expect(unresolved).to_contain_text("refused (lead-a is unbound)")

    mark(panel, "docket").click()
    pop = popover(panel)
    pop.get_by_role("button", name="old the old name").click()
    pop.get_by_role("button", name="Add to answers").click()
    expect(panel.get_by_role("region", name="Your answers")).to_contain_text("Pick old")
    # In reading order, the strip follows the waiting-turn sentence, then notices and answers.
    assert panel.evaluate("""panel => {
      const root = panel.shadowRoot;
      const strip = root.querySelector(".strip"), notices = root.querySelector(".noticebox");
      const tray = root.querySelector(".tray");
      return strip.previousElementSibling.previousElementSibling.matches("[data-turns]")
        && strip.nextElementSibling === notices && notices.nextElementSibling === tray;
    }""")


@pytest.mark.parametrize("with_asks", [True, False])
def test_the_phone_strip_precedes_the_rounds_with_or_without_your_turn(
        shell, ui_shells, ui_shell_options, ui_contexts, with_asks):
    own = shell if with_asks else ui_shells(**ui_shell_options)
    if not with_asks:
        with page_kit.under(own):
            notes_dir = page_kit.shell_home(own) / "notes"
            page_kit.add_project("kestrel", notes_dir)
            name = "kestrel/no-asks"
            opening.open_round(name, description="A build and its successor", by="planner", flow="full")
            round_dir = notes_dir / "rounds" / "no-asks"
            page_kit.design(round_dir, name, page_kit.stage("B1") + page_kit.stage("B2"))
            page_kit.append(round_dir, "build.commissioned", stage="B1", repo="kestrel",
                            branch="branch-b1", base=page_kit.BASE, target="main",
                            builder="builder-1", build="1111111111111111", worktree="/w/B1")
    page = ui_contexts(own, viewport={"width": 390, "height": 844}).pages[0]
    page.goto("/m/rounds/")
    panel = page.locator("moxi-rounds-page")
    expect(panel.locator(".recent").first).to_be_visible()
    expect(panel.locator("[data-round-row]").first).to_be_visible()
    assert panel.evaluate("""panel => {
      const root = panel.shadowRoot;
      const recent = root.querySelector(".recent");
      return recent.previousElementSibling.textContent.trim() === "Last acted on"
        && recent.previousElementSibling.previousElementSibling.matches("[data-turns]")
        && !!(recent.compareDocumentPosition(root.querySelector("[data-round-row]")) & Node.DOCUMENT_POSITION_FOLLOWING);
    }""")


def test_a_parked_stage_is_shown_with_what_parks_it_and_its_pointer(
        ui_shells, ui_shell_options, times_page):
    own = ui_shells(**ui_shell_options)
    with page_kit.under(own):
        rounds_dir = page_kit.seed(page_kit.shell_home(own) / "notes")
        # B1's open build is parked by its level; B3 and B4 carry a hold mark from a
        # log written before the park mark.
        marking.set_hold(BUSY, "B1", held=True, record="comms:9", by="planner")
        for stage in ("B3", "B4"):
            page_kit.append(rounds_dir / "billing-export", "hold.marked", stage=stage,
                            state="held", record="comms:4")
    said = ["B1 parked (level parked, record comms:9)",
            "B3, B4 parked (own mark, record comms:4)"]

    held = open_panel(times_page(own)).locator(f'[data-on-hold="{BUSY}"]')
    expect(held).to_have_text(said)

    phone = open_panel_phone(times_page(own, viewport={"width": 390, "height": 844}))
    held_row = phone.locator(f'[data-round-row="{BUSY}"]')
    held_row.locator(".rowbtn").click()
    held_row.locator("[data-card-for]").click()
    expect(phone.locator(f'.sheet [data-on-hold="{BUSY}"]')).to_have_text(said)


def test_the_phone_layout_fits_390_px_and_opens_a_sheet(shell, times_page, ui_width_check):
    page = times_page(shell, viewport={"width": 390, "height": 844})
    ui_width_check(page, module="rounds", width=390)
    panel = open_panel_phone(page)
    # The phone reads the asks with no button, and says where they are answered.
    asks = panel.locator(".nowasks")
    expect(asks.locator(".nowhead .n")).to_have_text("4")
    expect(asks.locator(".nowcard").first).to_be_visible()
    expect(asks.get_by_role("button", name="Answer")).to_have_count(0)
    expect(asks).to_contain_text("Answer these at your desk.")
    expect(panel.get_by_role("button", name="Go through in order")).to_have_count(0)
    opened = panel.locator(f'[data-round-row="{BUSY}"]')
    opened.locator(".rowbtn").click()
    opened.locator("[data-card-for]").click()
    sheet = panel.locator(".sheet")
    expect(sheet).to_contain_text("billing export")
    expect(sheet.locator("moxi-ui-rail[vertical] moxi-ui-mark").first).to_be_visible()
    expect(sheet).to_contain_text("Answer these at your desk.")
    assert page.evaluate("document.documentElement.scrollWidth") <= 390


def open_panel_phone(page):
    page.goto("/m/rounds/")
    panel = page.locator("#moxi-panel > moxi-rounds-page")
    expect(panel.get_by_role("button", name="Expand all")).to_be_visible()
    return panel


#: A round whose steps happened at known times before now, in seconds: opened, its design
#: frozen and verified, B1 commissioned, then B2; and a round opened `fresh` seconds ago,
#: its design owed. Each is half a minute past its minute, so a read in the next half
#: minute words it the same.
TIMED = "kestrel/timed"
FRESH_TIMED = "kestrel/fresh-timed"
TIMED_AGO = {"opened": 2 * 86400 + 5 * 3600 + 30, "frozen": 2 * 86400 + 3600 + 30,
             "verified": 2 * 86400 + 30, "B1": 3 * 3600 + 5 * 60 + 30, "B2": 14 * 60 + 30,
             "fresh": 13 * 3600 + 59 * 60 + 30}


def seed_timed(own) -> None:
    """Seed `TIMED` under `own`'s home, each step at its time in `TIMED_AGO`."""
    now = time.time()
    at = {key: log.stamp(now - seconds) for key, seconds in TIMED_AGO.items()}
    with page_kit.under(own):
        home = page_kit.shell_home(own)
        page_kit.add_project("kestrel", home / "kestrel-notes")
        rounds_dir = home / "kestrel-notes" / "rounds" / "timed"
        opening.open_round(TIMED, description="a round with step times", by="planner",
                           flow="full", at=at["opened"])
        opening.open_round(FRESH_TIMED, description="a round with its design owed",
                           by="planner", flow="full", at=at["fresh"])
        (rounds_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(
            "# A design\n\n```toml rounds\n" + page_kit.stage("B1") + "\n"
            + page_kit.stage("B2") + "```\n")), encoding="utf-8")
        freezing.freeze(TIMED, by="lead", at=at["frozen"])
        report = rounds_dir / "report-1.md"
        report.write_text('# Report\n\n```toml rounds\nverdict = "publishable"\npass = "full"\n'
                          'by = "checker"\nmodel = "m"\nkind = "design"\ndesign = 1\n'
                          'exists = "searched"\n```\n',
                          encoding="utf-8")
        verdicts.record(TIMED, report, by="checker", at=at["verified"])
        for stage in ("B1", "B2"):
            log.append(log.round_log(rounds_dir), "build.commissioned",
                       {"stage": stage, "repo": "kestrel", "branch": f"branch-{stage.lower()}",
                        "base": page_kit.BASE, "target": "main", "builder": "builder-1",
                        "build": "0123456789abcdef", "worktree": "/w/" + stage},
                       by="lead", at=at[stage])


def test_each_step_shows_how_long_it_took_and_how_long_ago(ui_shells, install_options,
                                                           ui_contexts):
    # A shell of its own, so the round it adds changes no other test's counts.
    own = ui_shells(**install_options)
    seed_timed(own)
    page = ui_contexts(own).pages[0]
    panel = open_panel(page)
    round_line = panel.locator(".line").filter(
        has=page.locator(f'moxi-ui-rail[data-round="{TIMED}"][data-line="0"]'))
    b2_line = panel.locator(".line").filter(
        has=page.locator(f'moxi-ui-rail[data-round="{TIMED}"][data-line="1"]'))
    # A done mark's name and title give when it was done and how long it took.
    design = mark(panel, "design", round_=TIMED)
    expect(design).to_have_attribute("label", "design, timed: done 2d 1h ago, took 4h, v1")
    expect(mark(panel, "verify-design", round_=TIMED)).to_have_attribute(
        "label", re.compile(r"^verify, timed: done 2d ago, took 1h"))
    expect(mark(panel, "commission|B1", round_=TIMED)).to_have_attribute(
        "label", re.compile(r"^commission of B1, timed: done 3h 05m ago, took 1d 20h"))
    # An owed here mark shows how long its line has been on it, in place of its word; a
    # waiting one keeps its word, and its name says how long. A round with no build yet
    # is a name on the designing line until that name is opened.
    panel.locator(f'[data-shared="{FRESH_TIMED}"]').click()
    owed = mark(panel, "design", round_=FRESH_TIMED)
    expect(owed).to_have_attribute("word", "13h")
    expect(owed).to_have_attribute("label", "design, fresh-timed: owed by lead for 13h")
    b1_build = mark(panel, "build|B1", round_=TIMED)
    expect(b1_build).to_have_attribute("word", "waits")
    expect(b1_build).to_have_attribute("label", "build of B1, timed: waiting for 3h 05m, waits")
    expect(mark(panel, "build|B2", round_=TIMED, line=1)).to_have_attribute(
        "label", "build of B2, timed: waiting for 14m, waits")
    # The age column: the round line since its newest event, a build's since its commission.
    expect(round_line.locator(".age")).to_have_text("14m")
    expect(round_line.locator(".age")).to_have_attribute("title", "14m since the round's newest event")
    expect(b2_line.locator(".age")).to_have_text("14m")
    expect(b2_line.locator(".age")).to_have_attribute("title", "14m since B2 was commissioned")
    # The strip says the time on the step each build is on.
    card = panel.locator(".strip .card").filter(has_text="timed B1")
    expect(card.locator(".on")).to_have_text("build waits")
    expect(card).to_have_attribute("aria-label", re.compile(r"^timed B1, build waits for 3h 05m"))
    # A step's record gives its times: due from, done at and took.
    mark(panel, "commission|B1", round_=TIMED).click()
    times = popover(panel).locator(".sec").filter(has=page.locator("h3", has_text="Times"))
    expect(times).to_contain_text(re.compile(r"Due from (yesterday |\w{3} |Nov |Dec |\d)"))
    expect(times).to_contain_text("Done at")
    expect(times).to_contain_text("Took 1d 20h")
    # On the phone, the round's age, the strip's rows and the sheet's names carry them too.
    phone = ui_contexts(own, viewport={"width": 390, "height": 844}).pages[0]
    phone.goto("/m/rounds/")
    small = phone.locator("#moxi-panel > moxi-rounds-page")
    row = small.locator(f'[data-round-row="{TIMED}"]')
    row.locator(".rowbtn").click()
    expect(row.locator(".line").first.locator(".age")).to_have_text("14m")
    small.locator(f'[data-shared="{FRESH_TIMED}"]').click()
    fresh = small.locator(f'[data-round-row="{FRESH_TIMED}"]')
    expect(fresh.locator(".line").first.locator(".age")).to_have_text("13h")
    row.locator("[data-card-for]").click()
    sheet = small.locator(".sheet")
    expect(sheet.locator('moxi-ui-mark[label="design: done 2d 1h ago, took 4h"]')).to_have_count(1)
    expect(sheet.locator('moxi-ui-mark[label="build of B1: waiting for 3h 05m"]')).to_have_count(1)
    assert phone.evaluate("document.documentElement.scrollWidth") <= 390


#: Replaces selected shell-push topics with test readings before the page's subscribers
#: see them. Route stubs alone are not enough: a real topic can follow the first read.
HELD_TOPICS = r"""(() => {
  const held = window.heldTopics = window.heldTopics || {};
  const fetched = window.fetch.bind(window);
  const frame = (text) => {
    const found = text.match(/^event: ?(.+)$/m);
    if (found === null || !Object.hasOwn(held, found[1].trim())) return text;
    const name = found[1].trim();
    return `event: ${name}\ndata: ${held[name]}\n\n`;
  };
  window.fetch = async (input, init) => {
    const answer = await fetched(input, init);
    const url = typeof input === "string" ? input : input.url;
    if (!url.includes("/m/ui/api/push") || answer.body === null) return answer;
    let rest = "";
    const stream = answer.body.pipeThrough(new TextDecoderStream()).pipeThrough(new TransformStream({
      transform(chunk, out) {
        rest += chunk;
        for (let end = rest.indexOf("\n\n"); end !== -1; end = rest.indexOf("\n\n")) {
          out.enqueue(frame(rest.slice(0, end + 2)));
          rest = rest.slice(end + 2);
        }
      },
      flush(out) { if (rest !== "") out.enqueue(rest); },
    })).pipeThrough(new TextEncoderStream());
    return new Response(stream, answer);
  };
})()"""


def attach_live_work(page):
    """Give a full-install page one moving worker, one stalled worker and one live round lead."""
    sessions = {"listed": True, "detail": None, "home": "/home/someone", "sessions": [{
        "harness": "codex", "session_id": "thread-1", "facts": {"turn_open": True},
        "agents": {"complete": True, "entries": [
            {"id": "agent-1", "kind": "subagent", "state": "running", "final": False},
            {"id": "agent-2", "kind": "subagent", "state": "idle", "final": False},
        ]},
        "read_error": None,
    }]}
    roster = {"state": "up", "rows": [{
        "qualified": "atlas", "live": True, "harness": "claude", "session_id": "live-lead",
    }]}
    held = {"turns.sessions": json.dumps(sessions), "comms.roster": json.dumps(roster)}
    page.add_init_script(f"window.heldTopics = {json.dumps(held)}")
    page.add_init_script(HELD_TOPICS)
    page.route("**/m/turns/api/sessions", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(sessions)))
    page.route("**/m/comms/api/roster", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(roster)))


@pytest.mark.parametrize("optional", [("sessions", "turns"), ("sessions",), ()])
def test_right_now_links_the_worker_for_the_boards_current_role(ui_shells, ui_contexts, optional):
    kept = (*SMALL, *optional)
    own = ui_shells(leave_out=[found.name for found in modules.scan() if found.name not in kept])
    name = "kestrel/live-work"
    with page_kit.under(own):
        notes_dir = page_kit.shell_home(own) / "notes"
        root = page_kit.add_project("kestrel", notes_dir)
        page_kit.git(root, "init", "-b", "main")
        base = page_kit.commit(root, "base.txt")
        page_kit.git(root, "branch", "branch-b1")
        page_kit.git(root, "switch", "-c", "branch-b2")
        tip = page_kit.commit(root, "checked.txt")
        page_kit.git(root, "switch", "main")
        opening.open_round(name, description="Build and check", by="planner", flow="full")
        round_dir = notes_dir / "rounds" / "live-work"
        page_kit.design(round_dir, name, page_kit.stage("B1") + page_kit.stage("B2"))
        for stage, branch, act, agent, role in (
            ("B1", "branch-b1", "1" * 16, "agent-1", "builder"),
            ("B2", "branch-b2", "2" * 16, "agent-2", "checker"),
        ):
            page_kit.append(round_dir, "build.commissioned", stage=stage, repo="kestrel",
                            branch=branch, base=base, target="main", builder="builder-1",
                            build=act, worktree="/w/" + stage)
            if role == "checker":
                page_kit.append(round_dir, "build.claimed", stage=stage, build=act,
                                role="builder", harness="codex", session="previous-worker",
                                act="3" * 16, sole=True)
                page_kit.append(round_dir, "build.handed_in", stage=stage, state="done",
                                tip=tip, block="state: done")
            page_kit.append(round_dir, "build.claimed", stage=stage, build=act, role=role,
                            harness="codex", session="thread-1", act=act, sole=False)
            page_kit.append(round_dir, "act.agent", act=act, agent=agent)

    page = ui_contexts(own).pages[0]
    attach_live_work(page)
    running = open_panel(page).get_by_role("region", name="running")
    builder = running.locator(".nowrow").filter(has_text="branch-b1")
    checker = running.locator(".nowrow").filter(has_text="branch-b2")
    expect(builder).to_contain_text("being built")
    expect(checker).to_contain_text("being checked")
    if "sessions" in optional:
        expect(builder.get_by_role("link", name="branch-b1")).to_have_attribute(
            "href", "/m/sessions/codex/agent-1", timeout=5_000)
        expect(checker.get_by_role("link", name="branch-b2")).to_have_attribute(
            "href", "/m/sessions/codex/agent-2", timeout=5_000)
    else:
        expect(running.get_by_role("link")).to_have_count(0)
    if "turns" in optional:
        expect(builder.locator("moxi-ui-mark[moving]")).to_have_count(1)
        expect(checker.get_by_text("nobody is on it now", exact=False)).to_be_visible()
    else:
        expect(running.locator("moxi-ui-mark[moving]")).to_have_count(0)
        expect(running.get_by_text("nobody is on it now", exact=False)).to_have_count(0)


def test_live_work_and_session_links_follow_the_installed_modules(install, install_shell,
                                                                   ui_contexts):
    motion = "osprey/motion"
    if install == "full":
        with page_kit.under(install_shell):
            home = page_kit.shell_home(install_shell)
            root = home / "roots" / "osprey"
            base = page_kit.git(root, "rev-parse", "main")
            page_kit.git(root, "branch", "motion-b1", "main")
            page_kit.git(root, "branch", "motion-b2", "main")
            rounds_dir = home / "osprey-notes" / "rounds"
            opening.open_round(motion, description="one moving build", by="planner",
                               flow="staged", lead="atlas")
            round_dir = rounds_dir / "motion"
            page_kit.design(round_dir, motion,
                            page_kit.stage("B1", "osprey") + "\n" + page_kit.stage("B2", "osprey"))
            page_kit.append(
                round_dir, "build.commissioned", stage="B1", repo="osprey",
                branch="motion-b1", base=base, target="main", builder="builder-1",
                build="2222222222222222", worktree="/w/motion",
                started_in={"harness": "claude", "session": "lead-start",
                            "act": "1111111111111111", "sole": False})
            page_kit.append(
                round_dir, "build.claimed", stage="B1", build="2222222222222222",
                role="builder", harness="codex", session="thread-1",
                act="2222222222222222", sole=False)
            page_kit.append(round_dir, "act.agent", act="1111111111111111", agent="lead-agent")
            page_kit.append(round_dir, "act.agent", act="2222222222222222", agent="agent-1")
            page_kit.append(
                round_dir, "build.commissioned", stage="B2", repo="osprey",
                branch="motion-b2", base=base, target="main", builder="builder-2",
                build="3333333333333333", worktree="/w/motion-b2")
            page_kit.append(
                round_dir, "build.claimed", stage="B2", build="3333333333333333",
                role="builder", harness="codex", session="thread-1",
                act="3333333333333333", sole=False)
            page_kit.append(round_dir, "act.agent", act="3333333333333333", agent="agent-2")

    desk = ui_contexts(install_shell, viewport={"width": 1280, "height": 900}).pages[0]
    phone = ui_contexts(install_shell, viewport={"width": 390, "height": 844}).pages[0]
    if install == "full":
        attach_live_work(desk)
        attach_live_work(phone)
        panel = open_panel(desk)
        box = panel.locator(f'.box[data-box="{motion}"]')
        expect(box.locator('.stagecell a[href="/m/sessions/codex/agent-1"]')).to_be_visible()
        expect(box.locator('.stagecell a[href="/m/sessions/codex/agent-2"]')).to_be_visible()
        expect(box.locator('moxi-ui-mark[key="build|B1"]')).to_have_attribute("moving", "")
        expect(box.locator('moxi-ui-mark[key="build|B2"]')).to_have_attribute("stalled", "")
        expect(panel.locator(".strip .card").filter(has_text="motion B1").locator("moxi-ui-mark[moving]")).to_have_count(1)
        expect(panel.locator(".strip .card").filter(has_text="motion B2").locator("moxi-ui-mark[stalled]")).to_have_count(1)
        expect(panel.locator(f'.box[data-box="{BUSY}"] .stagecell .buildplain')).to_have_attribute(
            "title", "No session seen working on this build")
        expect(box.locator('.name a[href="/m/sessions/claude/live-lead"]')).to_be_visible()
        box.locator('moxi-ui-mark[key="build|B1"]').click()
        pop = popover(panel)
        expect(pop.get_by_text("Started in", exact=True)).to_be_visible()
        expect(pop.locator('a[href="/m/sessions/claude/lead-start/lead-agent"]')).to_be_visible()
        expect(pop.get_by_text("Worked on in", exact=True)).to_be_visible()
        expect(pop.locator('a[href="/m/sessions/codex/agent-1"]')).to_be_visible()
        desk.keyboard.press("Escape")
        box.locator(".cardlink").click()
        expect(popover(panel).locator(".title")).to_have_text("motion")

        small = open_panel_phone(phone)
        expect(small.locator('.recent moxi-ui-rail[aria-label^="motion B1"] moxi-ui-mark[moving]')).to_have_count(1)
        expect(small.locator('.recent moxi-ui-rail[aria-label^="motion B2"] moxi-ui-mark[stalled]')).to_have_count(1)
        phone_box = small.locator(f'[data-round-row="{motion}"]')
        phone_box.locator(".rowbtn").click()
        expect(phone_box.locator('a.session[href="/m/sessions/claude/live-lead"]')).to_be_visible()
        expect(phone_box.locator("moxi-ui-mark[moving]")).to_have_count(1)
        phone_box.locator("[data-card-for]").click()
        expect(small.locator('.sheet moxi-ui-mark[key="build|B1"]')).to_have_attribute("moving", "")
        expect(small.locator('.sheet moxi-ui-mark[key="build|B2"]')).to_have_attribute("stalled", "")
    else:
        panel = open_panel(desk)
        busy = panel.locator(f'.box[data-box="{BUSY}"]')
        expect(busy.locator(".stagecell a.buildlink")).to_have_count(0)
        expect(busy.locator(".stagecell .buildplain")).not_to_have_attribute("title", re.compile(r".+"))
        expect(busy.locator(".name a.link")).to_have_count(0)
        expect(panel.locator("moxi-ui-mark[moving], moxi-ui-mark[stalled]")).to_have_count(0)
        busy.locator(".cardlink").click()
        expect(popover(panel).locator(".title")).to_have_text("billing-export")

        small = open_panel_phone(phone)
        phone_box = small.locator(f'[data-round-row="{BUSY}"]')
        phone_box.locator(".rowbtn").click()
        expect(phone_box.locator("a.session, .name a.link")).to_have_count(0)
        expect(phone_box.locator("moxi-ui-mark[moving], moxi-ui-mark[stalled]")).to_have_count(0)
        phone_box.locator("[data-card-for]").click()
        expect(small.locator(".sheet")).to_be_visible()

