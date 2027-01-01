"""rounds' round block in a browser, placed as another module's page places it, through a
real shell that starts rounds' real page server over `page_kit`'s rounds. The shell has
only ui, rounds and projects: a small install; the block's lines are drawn on it and
again on a full install, every module this environment has. One test per job of the
block: the contract check, reading only rounds' own routes; a round's lines drawn as the
page draws them, in one box, with its open questions; placed with a stage, that stage's
step opened with its facts and `Next` folded; a mark opening its step and closing it
again; the link to the round on the Rounds page; a round that is not open; a new
question without a reload; while the server reads its first board, a block and its opened
step that say they are reading, never that the round isn't open; at 390 px one vertical rail, with nothing past the edge; and
each open build's words under its line at desk width."""

from __future__ import annotations

import re
import time

import pytest
from playwright.sync_api import expect

import page_kit
from moxi import modules
from moxi_rounds import asking
from page_kit import BUSY, SHUT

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
def install_page(request, times_page):
    """A page signed in on the small install's shell, then on the full one's."""
    chosen = request.getfixturevalue("shell" if request.param == "small" else "full_shell")
    return times_page(chosen)


def placed(ui_page, ui_component_check, attrs):
    return ui_component_check(ui_page, "rounds", "round", attrs, keep=True,
                              tokens=("text-dim",)).locator


def test_the_block_keeps_the_contract(shell, ui_page, ui_component_check):
    check = ui_component_check(ui_page, "rounds", "round", {"round": BUSY, "stage": "B1"},
                               tokens=("text-dim",))
    assert check.element == "moxi-rounds-round"
    assert any(url.endswith("/m/rounds/api/rounds") for url in check.requests), check.requests


def test_the_block_draws_the_rounds_lines_and_its_open_questions(install_page,
                                                                 ui_component_check):
    block = placed(install_page, ui_component_check, {"round": BUSY})
    section = block.locator(f'section[data-round="{BUSY}"]')
    expect(section.locator(".head .slug")).to_have_text("billing-export")
    expect(section.locator(f'moxi-ui-rail[data-round="{BUSY}"][data-line="0"]')).to_be_visible()
    expect(section.locator(".labels")).to_contain_text("docket")
    # The round's lines sit in one box, as on the page.
    box = section.locator(f'.box[data-box="{BUSY}"]')
    expect(box).to_have_count(1)
    expect(box.locator(f'moxi-ui-rail[data-round="{BUSY}"][data-line="0"]')).to_be_visible()
    expect(box).to_have_css("border-top-width", "1px")
    expect(box).to_have_css("border-top-left-radius", "6px")
    expect(section.locator('[data-part="questions"]')).to_contain_text("Questions")
    expect(section.locator(".q").first).to_contain_text("Which name does the export keep?")
    # Placed with no stage, nothing is opened.
    expect(section.locator('[data-part="opened"]')).to_have_count(0)


def test_placed_with_a_stage_it_opens_that_stages_step_with_next_folded(shell, ui_page,
                                                                       ui_component_check):
    block = placed(ui_page, ui_component_check, {"round": BUSY, "stage": "B1"})
    opened = block.locator('[data-part="opened"]')
    expect(opened).to_have_attribute("data-step", re.compile(r"\|B1$"))
    expect(opened.locator(".title")).to_contain_text("of B1")
    next_ = opened.locator('[data-action="next"]')
    if next_.count():
        expect(next_).to_have_attribute("aria-expanded", "false")
        next_.click()
        expect(next_).to_have_attribute("aria-expanded", "true")


def test_a_mark_opens_its_step_and_closes_it_again(shell, ui_page, ui_component_check):
    block = placed(ui_page, ui_component_check, {"round": BUSY})
    mark = block.locator(f'moxi-ui-rail[data-round="{BUSY}"][data-line="0"] '
                         'moxi-ui-mark[key="design"]')
    mark.click()
    opened = block.locator('[data-part="opened"]')
    expect(opened).to_have_attribute("data-step", "design")
    expect(opened.locator(".title")).to_have_text("design")
    expect(opened).to_contain_text("What happened")
    mark.click()
    expect(opened).to_have_count(0)


def test_the_link_opens_the_round_on_the_rounds_page(shell, ui_page, ui_component_check):
    block = placed(ui_page, ui_component_check, {"round": BUSY})
    block.get_by_role("link", name="Open on the Rounds page").click()
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/round/kestrel/billing-export$"))
    panel = ui_page.locator("#moxi-panel > moxi-rounds-page")
    expect(panel.locator(f'[data-round-btn="{BUSY}"]')).to_have_attribute("aria-expanded", "true")
    expect(panel.locator(".pop .title")).to_have_count(0)


def test_a_round_not_open_says_so(shell, ui_page, ui_component_check):
    block = placed(ui_page, ui_component_check, {"round": SHUT})
    expect(block.locator('[data-line="not-open"]')).to_contain_text("archive closed")
    expect(block.get_by_role("link", name="Open on the Rounds page")).to_be_visible()
    gone = placed(ui_page, ui_component_check, {"round": "kestrel/nowhere"})
    expect(gone.locator('[data-line="not-open"]')).to_have_text("nowhere is not an open round.")


def test_a_new_question_shows_without_a_reload(shell, ui_page, ui_component_check):
    block = placed(ui_page, ui_component_check, {"round": page_kit.FRESH})
    expect(block.locator(".head .slug")).to_have_text("ledger")
    with page_kit.under(shell):
        asking.ask(page_kit.FRESH, "Which day does the ledger close?", by="scout",
                   origin=page_kit.PTR)
    expect(block.locator(".q")).to_contain_text("Which day does the ledger close?",
                                                timeout=30_000)


def test_while_the_server_reads_its_first_board_the_block_says_it_is_reading(
        ui_shells, ui_shell_options, times_page, ui_component_check):
    # A shell of its own, so the question it adds changes no other test's counts.
    own = ui_shells(**ui_shell_options)
    with page_kit.under(own):
        page_kit.seed(page_kit.shell_home(own) / "notes")
    page = times_page(own)
    held = {"board": True, "record": True}

    def board(route):
        if not held["board"]:
            route.continue_()
            return
        route.fulfill(json={"mark": "0f0f0f0f.0", "behind": False,
                            "reading": {"done": 1, "of": 3}, "now": time.time()})

    def record(route):
        if not held["record"]:
            route.continue_()
            return
        route.fulfill(json={"gone": False, "reading": True, "record": None})

    page.route("**/m/rounds/api/rounds", board)
    page.route(re.compile(r".*/m/rounds/api/record\?.*"), record)
    block = placed(page, ui_component_check, {"round": BUSY, "stage": "B1"})
    expect(block.locator("p.dim")).to_have_text("Reading…")
    expect(block.locator('[data-line="not-open"]')).to_have_count(0)
    # The board is whole and the step's record is still being read: the lines show, and
    # the step says it is reading, never that the round isn't open.
    held["board"] = False
    section = block.locator(f'section[data-round="{BUSY}"]')
    expect(section.locator(".head .slug")).to_have_text("billing-export", timeout=10_000)
    expect(section.locator(".opened")).to_have_text("Reading…")
    expect(section.locator('[data-part="opened"]')).to_have_count(0)
    expect(block.locator('[data-line="not-open"]')).to_have_count(0)
    # The next board read again reads the record again.
    held["record"] = False
    with page_kit.under(own):
        asking.ask(page_kit.FRESH, "Which day does the ledger close?", by="scout",
                   origin=page_kit.PTR)
    opened = section.locator('[data-part="opened"]')
    expect(opened).to_have_attribute("data-step", re.compile(r"\|B1$"), timeout=30_000)
    expect(opened.locator(".title")).to_contain_text("of B1")


def test_at_390_px_the_block_is_one_vertical_rail_within_the_edge(shell, times_page,
                                                                 ui_width_check):
    page = times_page(shell, viewport={"width": 390, "height": 844})
    page.goto("/m/rounds/")
    ui_width_check(page, module="rounds", name="round", attrs={"round": BUSY, "stage": "B1"},
                   width=390)
    block = page.locator("moxi-rounds-round")
    expect(block.locator("moxi-ui-rail[vertical] moxi-ui-mark").first).to_be_visible()
    expect(block.locator(".labels")).to_have_count(0)
    expect(block.locator('[data-part="opened"]')).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= 390


def test_the_block_shows_each_open_build_s_words_under_its_line(shell, ui_page,
                                                                 ui_component_check):
    block = placed(ui_page, ui_component_check, {"round": BUSY})
    box = block.locator(f'section[data-round="{BUSY}"] .box[data-box="{BUSY}"]')
    words = box.locator(".usualin")
    expect(words.first).to_have_text(re.compile(
        r"^B\d+ commissioned .* ago, no start recorded, (usual time not known yet|a guess: built "
        r"in .+|usually built in .+)( · no guess was saved)?$"))
    # Each row comes straight after its build's line.
    assert words.first.evaluate("(one) => one.parentElement.previousElementSibling"
                                ".classList.contains('line')")


#: A range saved for an open build, as a page server with usage words it.
SAVED = {"text": "usually 0.2 to 0.8 of the 100 points of Spare's week, if it all ran there; "
                 "cloud checks not counted",
         "title": "Usual usage from 30 of the last 31 landed builds."}


def test_the_block_shows_the_range_saved_for_each_open_build(shell, ui_page, ui_component_check):
    def handle(route) -> None:
        response = route.fetch()
        body = response.json()
        if isinstance(body, dict) and "rounds" in body:
            body["build_usage"] = {f"{one['name']}:{line['stage']}": SAVED
                                   for one in body["rounds"] for line in one["lines"]
                                   if line.get("building") and line.get("stage")}
        route.fulfill(response=response, json=body)

    ui_page.route("**/m/rounds/api/rounds", handle)
    block = placed(ui_page, ui_component_check, {"round": BUSY})
    words = block.locator(f'section[data-round="{BUSY}"] .box[data-box="{BUSY}"] .usualin')
    expect(words.first).to_have_text(re.compile(
        r"^B\d+ commissioned .* ago, no start recorded, .+ · usually 0\.2 to 0\.8 of the 100 "
        r"points of Spare's week, if it all ran there; cloud checks not counted$"))
    expect(words.first).to_have_attribute("title", re.compile(r"from 30 of the last 31 landed"))
