"""The Prices tab of usage's page in a browser, through a real shell that starts usage's
real page server: the strip's mark and the line on a model with no price; the dollars per
million tokens of the last 30 days' models and where each came from, the unknown one not in
the table; the models table with how each was priced; and the acts under it, `Find a
model`, `Check against a bill` and `Details`, each opening in place and closing again.

The shell is `tab_shells`' (see there for what it holds). No test changes what it holds,
so the tests hold under pytest-xdist in any order.
"""

from __future__ import annotations

import re
import sys

import pytest
from playwright.sync_api import expect

from tab_shells import SESSIONS, open_tab, seed_shell, view_of

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

MONEY = r"(?:at least )?\$\d[\d,]*\.\d\d"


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
    expect(tab.locator("[data-part=unpriced]")).to_have_text(re.compile(
        r"^acme-large-1 has no price, so its [\d.]+k tokens on [A-Z][a-z]{2} \d{1,2} count as \$0 and the last 30 days "
        rf"read “{MONEY}”\.$"))


def test_the_rates_of_the_last_30_days_models_and_where_each_came_from(page):
    _panel, tab = prices(page)
    rates = tab.locator("[data-part=rates]")
    expect(rates.locator(".ph .b")).to_have_text("Dollars per million tokens")
    expect(rates.locator("thead th")).to_have_text(
        ["Model", "Input", "Cache read", "Write 5 min", "Write 1 h", "Output", "From"])
    rows = rates.locator("[data-part=rate-rows] tbody tr")
    expect(rows.locator("td.b")).to_have_text(["claude-sonnet-4-5", "claude-haiku-4-5", "acme-large-1"])
    sonnet = rows.nth(0).locator("td")
    expect(sonnet).to_have_text(["claude-sonnet-4-5", "3", "0.3", "3.75", "6", "15", re.compile(r"^shipped table, ")])
    expect(rows.nth(2).locator("td").nth(1)).to_have_text("not in the table")


def test_the_models_table_gives_each_models_cost_and_how_it_was_priced(page):
    _panel, tab = prices(page)
    models = tab.locator("[data-part=models]")
    expect(models.locator(".ph .b")).to_have_text("Models, last 30 days")
    table = models.locator("table").first
    expect(table.locator("thead th")).to_have_text(["Model", "Priced by", "Requests", "Tokens", "Est. cost"])
    rows = table.locator("tbody tr")
    expect(rows).to_have_count(3)
    expect(rows.nth(0).locator("td").nth(1)).to_have_text(re.compile(r"^exact · layer shipped · row claude-sonnet-4-5"))
    expect(rows.nth(0).locator("td").nth(4)).to_have_text(re.compile(MONEY))
    expect(rows.nth(2).locator("td").nth(1)).to_have_text("unknown")
    expect(rows.nth(2).locator("td").nth(4)).to_contain_text("no price")
    expect(models.locator("[data-part=paragraph]")).to_contain_text("It is an estimate, not what you were billed")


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
