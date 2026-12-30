"""services' page on the small install in a browser: a shell over ui and services alone,
its supervisor holding ui's shell and no service of his (`browser_kit.fake_site`). The page reads its empty state
from the real rows (`Nothing is down`, `Yours` saying what a service is, with `Add a
service`, and under `Moxi` ui's shell, then services' own alerts timer, off by default),
and fits 1280 and 400 px wide, with a row
opened and with the panel open; the opened row says when the shell's health was checked,
in the shell's time zone and clock (`ui_times`).
"""

from __future__ import annotations

import re
import time
from datetime import datetime

import pytest
from playwright.sync_api import expect

from browser_kit import MARKS, fake_site, get, shown_clock

pytestmark = MARKS

#: The modules the small install holds; the core is under every install.
SMALL = ("services", "ui")
SHELL = "ui/shell"
#: services' own alert timer, a module row whose switch is off by default.
ALERTS = "services/alerts"
#: The fake supervisor's units: ui's shell running, and nothing of his; services' page
#: server finds the small install's modules alone, as the shell's snapshot does.
UNITS = {"written": {}, "modules": {SHELL: {"kind": "daemon", "enabled": True, "active": True}},
         "health": {SHELL: ["ok", "the shell answers"]}, "installed": list(SMALL)}


def others() -> list[str]:
    """Every installed module the small install leaves out."""
    from moxi import modules

    return [found.name for found in modules.scan() if found.name not in SMALL]


@pytest.fixture(scope="module")
def small(ui_shells, tmp_path_factory):
    return ui_shells(leave_out=others(), site=[str(fake_site(tmp_path_factory.mktemp("units"), UNITS))])


@pytest.fixture
def small_page(small, ui_contexts):
    return ui_contexts(small).pages[0]


def panel_of(page):
    page.goto("/m/services/")
    panel = page.locator("#moxi-panel > moxi-services-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    return panel


def checked_row(shell) -> dict:
    """The shell's row once a health pass has given it a checked time; a read before the
    first pass ends has none."""
    deadline = time.monotonic() + 30
    while True:
        row = next(r for r in get(shell, "api/rows")["rows"] if r["id"] == SHELL)
        if (row.get("checked") or {}).get("at"):
            return row
        assert time.monotonic() < deadline, row
        time.sleep(0.05)  # polling the page server, not waiting in a page


def ids(items) -> list[str]:
    return [item.get_attribute("data-id") for item in items.all()]


def test_the_small_install_says_what_a_service_is_and_lists_moxis_own_rows_under_moxi(small, small_page):
    listed = get(small, "api/rows")
    assert [r["id"] for r in listed["rows"]] == [ALERTS, SHELL], listed
    panel = panel_of(small_page)
    summary = panel.locator('header [data-line="summary"]')
    expect(summary.locator('moxi-ui-mark[plain]')).to_have_attribute("state", "done")
    expect(summary.locator('[data-line="sentence"]')).to_have_text("Nothing is down.")
    expect(summary.locator('[data-line="sentence-more"]')).to_have_text("You have added no services yet.")
    expect(summary.locator('[data-line="count"]')).to_have_text("2 services")
    expect(panel.locator('[data-part="first"]')).to_have_count(0)
    yours = panel.locator('[data-part="group"][data-group="yours"]')
    expect(yours).to_have_count(1)
    expect(yours.locator('[data-line="group"]')).to_have_text("Yours")
    empty = yours.locator('moxi-ui-empty[data-line="what"]')
    expect(empty).to_have_attribute("line", "You have added no services yet.")
    expect(empty).to_have_attribute(
        "detail",
        "A service is a command this computer keeps running, such as a dev server, or runs on a "
        "schedule, such as a nightly backup.")
    expect(yours.get_by_role("button", name="Add a service", exact=True)).to_have_count(1)
    expect(yours.locator(".item")).to_have_count(0)
    moxi = panel.locator('[data-part="group"][data-group="moxi"]')
    expect(moxi).to_have_count(1)
    expect(moxi.locator('[data-line="group"]')).to_have_text("Moxi")
    expect(moxi.locator(".item")).to_have_count(2)
    # The row switched off comes last.
    assert ids(moxi.locator(".item")) == [SHELL, ALERTS]
    expect(moxi.locator(f'.item[data-id="{SHELL}"] .c-what')).to_have_text("ui")
    expect(panel.locator('[data-line="module-problem"]')).to_have_count(0)


@pytest.mark.parametrize("width", [1280, 400])
def test_the_small_install_fits_the_width(small, ui_browser, ui_times, ui_width_check, width):
    # ui_browser starts the session's browser before the test's home is fenced.
    page = ui_times.context(small).pages[0]
    page.set_viewport_size({"width": width, "height": 800})
    panel = panel_of(page)
    ui_width_check(page, width=width)
    row = checked_row(small)
    item = panel.locator(f'.item[data-id="{SHELL}"]')
    name = row["title"] or row["name"]
    item.get_by_role("button", name=f"Open {name}", exact=True).click()
    opened = item.locator('[data-part="opened"]')
    expect(opened).to_be_visible()
    # The page shows the newest health pass's time; one may begin while the row opens.
    shown = "|".join(re.escape(shown_clock(datetime.fromisoformat(read["checked"]["at"]).timestamp(),
                                           ui_times.zone, ui_times.clock))
                     for read in (row, checked_row(small)))
    expect(opened).to_contain_text(re.compile(
        rf"healthy: the shell answers, checked (yesterday )?({shown})"))
    ui_times.check(opened)
    ui_width_check(page, width=width)
    panel.locator("header").get_by_role("button", name="Add a service", exact=True).click()
    expect(panel.locator('moxi-services-panel [data-part="panel"]')).to_be_visible()
    ui_width_check(page, width=width)
