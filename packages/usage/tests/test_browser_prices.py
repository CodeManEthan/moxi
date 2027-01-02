"""The Prices tab of usage's page in a browser, through a real shell that starts usage's
real page server: the strip's mark and the line on a model with no price; the dollars per
million tokens of the last 30 days' models and where each came from, the unknown one not in
the table; the models table with how each was priced; the range menu, which moves the line,
the rates and the models table to the range picked; and the acts under it, `Find a model`,
`Check against a bill` and `Details`, each opening in place and closing again; and the render
test of the tab, with the bill open as well.

The shell is `tab_shells`' (see there for what it holds). No test changes what it holds,
so the tests hold under pytest-xdist in any order.
"""

from __future__ import annotations

import re
import sys

import pytest
from playwright.sync_api import expect

from tab_shells import SESSIONS, cut_text, open_tab, seed_shell, view_of

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

_browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

MONEY = r"(?:at least )?\$\d[\d,]*\.\d\d"
#: A day as the page writes it: `Dec 30`, or with its year when that is another one.
DAY = r"(?:[A-Z][a-z]{2} \d{1,2}|\d{4}-\d{2}-\d{2})"


@pytest.fixture(scope="module")
def shell(ui_shells, ui_shell_options):
    return seed_shell(ui_shells, SESSIONS, **ui_shell_options)


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


def prices(page):
    panel = open_tab(page, "prices")
    tab = view_of(panel).locator("[data-part=prices]")
    expect(tab.locator("[data-part=rate-rows] tbody tr").first).to_be_visible()
    return panel, tab


def test_the_strip_marks_prices_and_the_tab_says_what_has_no_price(page):
    panel, tab = prices(page)
    expect(panel.get_by_role("tab", name="Prices, one model has no price")).to_have_attribute("aria-selected", "true")
    notice = tab.locator("[data-part=unpriced-line] moxi-ui-notice[data-part=unpriced]")
    expect(notice).to_have_attribute("kind", "waiting")
    expect(notice).to_have_attribute("summary", "acme-large-1 has no price")
    expect(notice).to_have_attribute("cause", re.compile(
        rf"^acme-large-1 has no price, so its [\d.]+k tokens on {DAY} count as \$0 and the last 30 days "
        rf"read “{MONEY}”\.$"))


def test_the_rates_of_the_last_30_days_models_and_where_each_came_from(page):
    _panel, tab = prices(page)
    rates = tab.locator("[data-part=rates]")
    expect(rates.locator(".moxi-section-head h2")).to_have_text("Dollars per million tokens")
    expect(rates.locator("thead th")).to_have_text(
        ["Model", "Input", "Cache read", "Write 5 min", "Write 1 h", "Output", "From"])
    rows = rates.locator("[data-part=rate-rows] tbody tr")
    expect(rows.locator("td:first-child")).to_have_text(["claude-sonnet-4-5", "claude-haiku-4-5", "acme-large-1"])
    sonnet = rows.nth(0).locator("td")
    expect(sonnet).to_have_text(["claude-sonnet-4-5", "3", "0.3", "3.75", "6", "15", re.compile(r"^shipped table, ")])
    expect(rows.nth(2).locator("td").nth(1)).to_have_text("not in the table")


def test_the_models_table_gives_each_models_cost_and_how_it_was_priced(page):
    _panel, tab = prices(page)
    models = tab.locator("[data-part=models]")
    expect(models.locator(".moxi-section-head h2")).to_have_text("Models, last 30 days")
    table = models.locator("table").first
    expect(table.locator("thead th")).to_have_text(["Model", "Priced by", "Requests", "Tokens", "Est. cost"])
    rows = table.locator("tbody tr")
    expect(rows).to_have_count(3)
    expect(rows.nth(0).locator("td").nth(1)).to_have_text(re.compile(r"^exact · layer shipped · row claude-sonnet-4-5"))
    expect(rows.nth(0).locator("td").nth(4)).to_have_text(re.compile(MONEY))
    expect(rows.nth(2).locator("td").nth(1)).to_have_text("unknown")
    expect(rows.nth(2).locator("td").nth(4)).to_contain_text("no price")
    expect(models.locator("[data-part=paragraph]")).to_contain_text("It is an estimate, not what you were billed")


def test_the_range_menu_moves_the_tab_to_the_range_picked(page):
    _panel, tab = prices(page)
    menu = tab.get_by_role("combobox", name="Range")
    expect(menu).to_have_value("30d")
    models = tab.locator("[data-part=models]")
    rows = models.locator("table").first.locator("tbody tr")
    rates = tab.locator("[data-part=rate-rows] tbody tr td:first-child")
    # The last 30 days: three models, Sonnet's 14 requests, and the line on the unpriced one.
    expect(rows.nth(0).locator("td").nth(2)).to_have_text("14")
    # Today holds the two sessions of today and their subagents: no unpriced model.
    menu.select_option("today")
    expect(models.locator(".moxi-section-head h2")).to_have_text("Models, today")
    expect(rows).to_have_count(2)
    expect(rows.locator("td:first-child")).to_have_text(["claude-sonnet-4-5", "claude-haiku-4-5"])
    expect(rows.nth(0).locator("td").nth(2)).to_have_text("11")
    expect(rates).to_have_text(["claude-sonnet-4-5", "claude-haiku-4-5"])
    expect(tab.locator("[data-part=unpriced]")).to_have_count(0)
    # Check against a bill follows it too.
    tab.get_by_role("button", name="Check against a bill").click()
    bill = tab.locator("[data-part=bill] [data-part=bill-lines]")
    expect(bill).to_contain_text("claude-haiku-4-5")
    expect(bill).not_to_contain_text("acme-large-1")
    # The last 90 days reach the session of 45 days ago: one more Sonnet request.
    menu.select_option("90d")
    expect(models.locator(".moxi-section-head h2")).to_have_text("Models, last 90 days")
    expect(rows).to_have_count(3)
    expect(rows.nth(0).locator("td").nth(2)).to_have_text("15")
    expect(tab.locator("[data-part=unpriced]")).to_have_attribute("cause", re.compile(r" and the last 90 days read “"))
    expect(bill).to_contain_text("acme-large-1")
    # Two days of one's own: the form opens, and `Set` takes the range to them.
    menu.select_option("custom")
    form = tab.locator("[data-part=custom]")
    form.locator("input[name=since]").fill("2020-01-01")
    form.get_by_role("button", name="Set").click()
    expect(models.locator(".moxi-section-head h2")).to_have_text(re.compile(r"^Models, 2020-01-01 to "))
    expect(rows.nth(0).locator("td").nth(2)).to_have_text("15")


def test_find_a_model_reads_the_table_by_name(page):
    _panel, tab = prices(page)
    act = tab.get_by_role("button", name="Find a model")
    act.click()
    expect(act).to_have_attribute("aria-expanded", "true")
    under = tab.locator("[data-part=find]")
    field = under.get_by_role("searchbox", name="Find a model")
    field.fill("haiku-4-5")
    expect(under.locator("table tbody tr").first).to_contain_text("haiku-4-5")
    field.fill("no-such-model-anywhere")
    expect(under.locator("[data-part=no-match]")).to_have_text("No model matches.")
    act.click()
    expect(under).to_have_count(0)


def test_check_against_a_bill_and_details_each_open_in_place(page):
    _panel, tab = prices(page)
    bill = tab.get_by_role("button", name="Check against a bill")
    bill.click()
    expect(bill).to_have_attribute("aria-expanded", "true")
    expect(tab.locator("[data-part=bill] [data-part=bill-lines] tbody tr").first).to_be_visible()
    details = tab.get_by_role("button", name="Details")
    details.click()
    # One opens at a time.
    expect(bill).to_have_attribute("aria-expanded", "false")
    expect(tab.locator("[data-part=bill]")).to_have_count(0)
    expect(tab.locator("[data-part=details] [data-part=layers]")).to_be_visible()
    details.click()
    expect(tab.locator("[data-part=details]")).to_have_count(0)


# --- the render test -------------------------------------------------------------------------

@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_prices_cuts_off_no_text_at_any_width(shell, ui_contexts, ui_render, pytestconfig):
    """The Prices tab, seeded: with `--ui-shots` its shots; else the clipped-text check at
    each width with the band of pages shown and hidden, which finds nothing cut but what
    lies past the shown edge of a box that scrolls by design, and the same with the bill
    open under the tab."""
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]
    _panel, tab = prices(page)
    if pytestconfig.getoption("--ui-shots"):
        ui_render(page, module="usage", route="prices", fixed_text=True)
        return
    read = _browser.read_clipped(page, module="usage", route="prices")
    assert len(read) == 16
    assert cut_text(read) == []
    tab.get_by_role("button", name="Check against a bill").click()
    expect(tab.locator("[data-part=bill] [data-part=bill-lines] tbody tr").first).to_be_visible()
    read = _browser.read_clipped(page)
    assert len(read) == 16
    assert cut_text(read) == []
