"""The rounds page's rows of boxes, on a small install (ui, rounds and projects only).

A row opens in place and stays there when a later board sorts differently and adds an
ask above it. At the top of the page that update does not move the scroll. A `round/`
address opens the row, and the card opens from it and returns to it. A `card/` address
opens the card and the row. The keyboard opens a row, and Escape leaves it open. The
project picker narrows Right now and the rows, and leaves the strip and the foot's
parked questions. Expand all, when it sits below the fold, is wheeled into view before
it is pressed.
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

import page_kit
from moxi import modules
from moxi_rounds import asking, opening, ruling

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]

SMALL = ("ui", "rounds", "projects")
BUSY = page_kit.BUSY
NEST = page_kit.SMALL


@pytest.fixture(scope="module")
def ui_shell_options():
    return {"leave_out": [found.name for found in modules.scan() if found.name not in SMALL]}


@pytest.fixture(scope="module")
def shell(ui_shell):
    """The shell, with `page_kit`'s rounds under its home."""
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
        ui_times.check(page)


@pytest.fixture
def ui_page(shell, times_page):
    return times_page(shell)


def panel_of(page):
    page.goto("/m/rounds/")
    return page.locator("#moxi-panel > moxi-rounds-page")


def own_shell(ui_shells, ui_shell_options):
    """A shell of its own, so a test that writes a round changes no other test's board."""
    own = ui_shells(**ui_shell_options)
    with page_kit.under(own):
        page_kit.seed(page_kit.shell_home(own) / "notes")
    return own


def test_an_open_round_stays_put_when_a_later_board_sorts_differently(
        ui_shells, ui_shell_options, times_page):
    # The small install has no sessions, so an open door draws no session link.
    own = own_shell(ui_shells, ui_shell_options)
    page = times_page(own, viewport={"width": 1280, "height": 800})
    panel = panel_of(page)
    billing = panel.locator(f'[data-round-btn="{BUSY}"]')
    expect(billing).to_be_visible()
    expect(panel.locator("a.session")).to_have_count(0)
    billing.click()
    expect(billing).to_have_attribute("aria-expanded", "true")
    expect(page).to_have_url(re.compile(r"/m/rounds/$"))
    nest = panel.locator(f'[data-round-btn="{NEST}"]')
    nest.click()
    expect(nest).to_have_attribute("aria-expanded", "true")
    # Opening a row below the fold scrolls it into view. The top of the page is the
    # case where a later board must not pull the scroll back down.
    page.evaluate(
        """async () => {
          const host = document.querySelector("#moxi-panel > moxi-rounds-page");
          if (host && host.updateComplete) await host.updateComplete;
          window.scrollTo(0, 0);
        }""")
    page.wait_for_function("() => window.scrollY === 0")

    asks = panel.locator(".nowasks .nowhead .n")
    expect(asks).to_have_text("4")
    with page_kit.under(own):
        asking.ask("kestrel/ledger", "Which ledger comes first?", by="scout", origin="comms:1")
    expect(asks).to_have_text("5", timeout=20_000)
    assert page.evaluate("() => window.scrollY") == 0

    row = panel.locator(f'[data-round-row="{BUSY}"]')
    desc = row.locator(".desc")
    expect(desc).to_have_text("billing export")
    page.wait_for_function(
        """(el) => { el.scrollIntoView({ block: "center" }); return window.scrollY > 0; }""",
        arg=row.element_handle())
    billing.focus()
    expect(billing).to_be_focused()
    selected = desc.evaluate(
        """(el) => {
          const range = document.createRange();
          range.selectNodeContents(el);
          const root = el.getRootNode();
          const sel = root.getSelection ? root.getSelection() : window.getSelection();
          sel.removeAllRanges();
          sel.addRange(range);
          return sel.toString();
        }""")
    assert selected == "billing export"
    top = row.evaluate("(el) => el.getBoundingClientRect().top")

    with page_kit.under(own):
        name = "kestrel/aaa-first"
        notes = page_kit.shell_home(own) / "notes"
        opening.open_round(name, description="a first round", by="planner", flow="staged")
        round_dir = notes / "rounds" / "aaa-first"
        page_kit.design(round_dir, name, page_kit.stage("B1"))
        page_kit.append(round_dir, "build.commissioned", stage="B1", repo="kestrel",
                        branch="branch-b1", base=page_kit.BASE, target="main",
                        builder="builder-1", build="aaaafirst00000001", worktree="/w/aaa")
        asking.ask(name, "What comes first?", by="scout", origin="comms:2")

    arrived = panel.locator('[data-round-row="kestrel/aaa-first"]')
    expect(arrived).to_be_attached(timeout=20_000)
    page.wait_for_function(
        """([sel, was]) => {
          const host = document.querySelector("#moxi-panel > moxi-rounds-page");
          const el = host && host.shadowRoot.querySelector(sel);
          return !!el && Math.abs(el.getBoundingClientRect().top - was) < 2;
        }""",
        arg=[f'[data-round-row="{BUSY}"]', top], timeout=20_000)
    expect(billing).to_be_focused()
    expect(nest).to_have_attribute("aria-expanded", "true")
    expect(billing).to_have_attribute("aria-expanded", "true")
    kept = desc.evaluate(
        """(el) => {
          const root = el.getRootNode();
          const sel = root.getSelection ? root.getSelection() : window.getSelection();
          return sel ? sel.toString() : "";
        }""")
    assert kept == "billing export"
    expect(panel.locator(".rowbtn").last).to_have_attribute("data-round-btn", "kestrel/aaa-first")


def test_a_focused_toolbar_control_stays_put_when_an_ask_arrives(
        ui_shells, ui_shell_options, times_page):
    own = own_shell(ui_shells, ui_shell_options)
    page = times_page(own, viewport={"width": 1280, "height": 420})
    panel = panel_of(page)
    expand = panel.get_by_role("button", name="Expand all")
    billing = panel.locator(f'[data-round-btn="{BUSY}"]')
    expect(billing).to_be_visible()
    billing.evaluate("(el) => el.click()")
    expect(billing).to_have_attribute("aria-expanded", "true")
    asks = panel.locator(".nowasks .nowhead .n")
    expect(asks).to_have_text("4")
    top = expand.evaluate("""(el) => {
      el.scrollIntoView({ block: "center" });
      el.focus({ preventScroll: true });
      return el.getBoundingClientRect().top;
    }""")
    expect(expand).to_be_focused()
    expect(expand).to_be_in_viewport()
    page.wait_for_function("() => window.scrollY > 0")

    with page_kit.under(own):
        asking.ask("kestrel/ledger", "Which ledger comes first?", by="scout", origin="comms:1")
    expect(asks).to_have_text("5", timeout=20_000)
    assert expand.evaluate("(el) => el.getBoundingClientRect().top") == pytest.approx(top, abs=1)
    expect(expand).to_be_focused()
    expect(billing).to_have_attribute("aria-expanded", "true")


def test_a_round_address_opens_the_row_and_the_card_returns_to_it(shell, ui_page):
    ui_page.goto(f"/m/rounds/round/{BUSY}")
    panel = ui_page.locator("#moxi-panel > moxi-rounds-page")
    billing = panel.locator(f'[data-round-btn="{BUSY}"]')
    expect(billing).to_have_attribute("aria-expanded", "true")
    expect(panel.locator(".pop .title")).to_have_count(0)
    expect(panel.locator("[data-designing]")).to_contain_text("ledger")
    card = panel.locator(f'[data-card-for="{BUSY}"]')
    card.click()
    expect(ui_page).to_have_url(re.compile(rf"/m/rounds/card/{re.escape(BUSY)}$"))
    expect(panel.locator(".pop .title")).to_have_text("billing-export")
    ui_page.keyboard.press("Escape")
    expect(ui_page).to_have_url(re.compile(rf"/m/rounds/round/{re.escape(BUSY)}$"))
    expect(card).to_be_focused()
    expect(billing).to_have_attribute("aria-expanded", "true")
    expect(panel.locator(".pop .title")).to_have_count(0)


def test_a_round_link_clears_the_project_picker_when_it_hides_the_round(shell, ui_page):
    panel = panel_of(ui_page)
    picker = panel.get_by_label("Project")
    billing = panel.locator(f'[data-round-btn="{BUSY}"]')
    expect(billing).to_be_visible()
    picker.select_option("osprey")
    expect(billing).to_have_count(0)

    # Set the route on the existing panel, where the picker selection is still in effect.
    panel.evaluate('(el, route) => el.setAttribute("route", route)', f"round/{BUSY}")

    expect(picker).to_have_value("")
    expect(billing).to_have_attribute("aria-expanded", "true")
    expect(billing).to_be_in_viewport()
    expect(billing).to_be_focused()


def test_a_card_address_opens_the_card_and_its_row(shell, ui_page):
    ui_page.goto(f"/m/rounds/card/{BUSY}")
    panel = ui_page.locator("#moxi-panel > moxi-rounds-page")
    expect(panel.locator(f'[data-round-btn="{BUSY}"]')).to_have_attribute("aria-expanded", "true")
    expect(panel.locator(".pop .title")).to_have_text("billing-export")


def test_the_keyboard_opens_a_row_and_escape_leaves_it_open(shell, ui_page):
    panel = panel_of(ui_page)
    billing = panel.locator(f'[data-round-btn="{BUSY}"]')
    billing.focus()
    ui_page.keyboard.press("Enter")
    expect(billing).to_have_attribute("aria-expanded", "true")
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/$"))
    # The row's pin follows its button in the header line, then the open part.
    ui_page.keyboard.press("Tab")
    expect(panel.get_by_role("button", name="Pin billing-export", exact=True)).to_be_focused()
    ui_page.keyboard.press("Tab")
    expect(panel.locator(f'[data-card-for="{BUSY}"]')).to_be_focused()
    ui_page.keyboard.press("Escape")
    expect(billing).to_have_attribute("aria-expanded", "true")
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/$"))

    ui_page.keyboard.press("Tab")
    expect(panel.get_by_role("region", name="Build path for billing-export")).to_be_focused()
    ui_page.keyboard.press("Tab")
    design = panel.get_by_role("button", name="Design", exact=True)
    expect(design).to_be_focused()
    ui_page.keyboard.press("Enter")
    expect(panel.locator(".pop .title")).to_have_text("design")
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/step/kestrel/billing-export/design$"))
    ui_page.keyboard.press("Escape")
    expect(design).to_be_focused()
    expect(billing).to_have_attribute("aria-expanded", "true")
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/round/kestrel/billing-export$"))


def test_the_project_picker_narrows_the_rows_and_leaves_the_strip_and_the_foot(
        ui_shells, ui_shell_options, times_page):
    own = own_shell(ui_shells, ui_shell_options)
    with page_kit.under(own):
        ruling.rule(BUSY, item="park:Q1", record=page_kit.PTR, by="lead")
    page = times_page(own, viewport={"width": 1280, "height": 900})
    panel = panel_of(page)
    parked = panel.get_by_role("button", name="1 parked question")
    expect(parked).to_be_visible()
    panel.get_by_label("Project").select_option("osprey")
    expect(panel.locator(f'[data-round-row="{BUSY}"]')).to_have_count(0)
    expect(panel.locator(f'[data-round-row="{NEST}"]')).to_be_visible()
    expect(panel.locator(".strip")).to_contain_text("billing-export")
    expect(panel.locator(".nowasks")).not_to_contain_text("Which name does the export keep?")
    expect(parked).to_be_visible()


def test_expand_all_below_the_fold_is_wheeled_into_view_before_it_is_pressed(shell, times_page):
    page = times_page(shell, viewport={"width": 1280, "height": 420})
    panel = panel_of(page)
    expand = panel.get_by_role("button", name="Expand all")
    expect(expand).to_be_visible()
    expect(expand).not_to_be_in_viewport()
    viewport = page.viewport_size
    page.mouse.move(viewport["width"] / 2, viewport["height"] / 2)
    for _ in range(8):
        box = expand.bounding_box()
        if box and 0 <= box["y"] and box["y"] + box["height"] <= viewport["height"]:
            break
        page.mouse.wheel(0, viewport["height"])
    expect(expand).to_be_in_viewport()
    expand.click()
    expect(panel.locator(f'[data-round-btn="{BUSY}"]')).to_have_attribute("aria-expanded", "true")
