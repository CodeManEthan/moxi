"""When a down daemon stopped and what it exited with, and when a timer runs next, in a
browser through a real shell that starts services' real page server over a fake
supervisor (`browser_kit`). Each fact shows only where the supervisor gave it: a daemon
down with no known time reads `down`, and a timer that is off or never ran shows what it
knows beside a running row.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import pytest
from playwright.sync_api import expect

from browser_kit import MARKS, fake_site, moxi, seed, written

_copying = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
press = _copying.press

pytestmark = MARKS

#: The list fixture and shots use times around the real date. Audit fires just after
#: midnight, and its opened-row assertion fixes the clock just before it.
NOW = time.time()
MIDNIGHT = datetime.fromtimestamp(NOW, timezone.utc).replace(
    hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
CLOCK_AT = MIDNIGHT - timedelta(minutes=15)
AUDIT_NEXT = (MIDNIGHT + timedelta(minutes=15)).timestamp()


def _utc(seconds: float) -> str:
    return f"{datetime.fromtimestamp(seconds, timezone.utc):%Y-%m-%dT%H:%M:%SZ}"


#: ui's shell, the one module unit of the small install the page server finds.
SHELL = "ui/shell"
#: The fake supervisor's units: the operator's by row name, and ui's shell running.
UNITS = {"modules": {SHELL: {"kind": "daemon", "enabled": True, "active": True}},
         "health": {SHELL: ["ok", "the shell answers"]}, "installed": ["services", "ui"],
         "written": {
    "web": {"kind": "daemon", "enabled": True, "active": True, "since": NOW - 3600, "pid": 4242},
    "crashed": {"kind": "daemon", "enabled": True, "active": False, "failed": True,
                "ended": NOW - 40 * 60, "exit": 1},
    "dropped": {"kind": "daemon", "enabled": True, "active": False, "failed": True, "exit": 137},
    "nightly": {"kind": "timer", "enabled": True, "next_run": NOW + 40 * 60,
                "runs": [{"at": _utc(NOW - 20 * 60), "result": "ran", "exit": 0, "seconds": 2.0}]},
    "fresh": {"kind": "timer", "enabled": True, "next_run": NOW + 3 * 3600},
    "static": {"kind": "timer", "enabled": None, "active": True, "next_run": NOW + 3600},
    "report": {"kind": "timer", "enabled": False, "active": True, "next_run": NOW + 3600},
    "audit": {"kind": "timer", "enabled": True, "next_run": AUDIT_NEXT,
              "runs": [{"at": _utc(NOW - 30 * 60), "result": "ran", "exit": 1, "seconds": 1.0}]},
}}


@pytest.fixture(scope="module")
def shell(ui_shells, tmp_path_factory):
    """A shell over `UNITS`, with a row of the store for each."""
    found = ui_shells(site=[str(fake_site(tmp_path_factory.mktemp("state-facts"), UNITS))])
    moxi(found, "config", "set", "moxi", "time.zone", "UTC")
    moxi(found, "config", "set", "moxi", "time.clock", "24-hour")
    seed(found,
         written("web", doc="serves the docs"),
         written("crashed", doc="takes the uploads"),
         written("dropped", doc="sends the mail"),
         written("nightly", kind="timer", every="1h", argv=["/usr/bin/true"]),
         written("fresh", kind="timer", every="6h", argv=["/usr/bin/true"]),
         written("static", kind="timer", every="1h", argv=["/usr/bin/true"]),
         written("report", kind="timer", every="1h", argv=["/usr/bin/true"], enabled=False),
         written("audit", kind="timer", every="1h", argv=["/usr/bin/false"]))
    return found


@pytest.fixture
def desk(shell, ui_contexts):
    page = ui_contexts(shell).pages[0]
    page.clock.set_fixed_time(datetime.fromtimestamp(NOW, timezone.utc))
    return page


def panel_of(page):
    page.goto("/m/services/")
    panel = page.locator("#moxi-panel > moxi-services-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    return panel


def item(panel, name: str):
    return panel.locator(f'.item[data-id="services/{name}"]')


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_down_since_its_exit_code_and_next_run_each_show_only_when_known(desk, ui_render):
    panel = panel_of(desk)
    expect(item(panel, "crashed")).to_contain_text("down since")
    expect(item(panel, "crashed")).to_contain_text("It exited with code 1 and is not running.")
    expect(item(panel, "dropped")).to_contain_text("It exited with code 137 and is not running.")
    expect(item(panel, "dropped")).not_to_contain_text("since")
    expect(item(panel, "nightly")).to_contain_text("last ran")
    expect(item(panel, "nightly")).to_contain_text(" · next ")
    expect(item(panel, "fresh")).to_contain_text("no run yet · next ")
    expect(item(panel, "static")).to_contain_text("can't tell · next ")
    expect(item(panel, "report")).to_contain_text("off")
    expect(item(panel, "report")).not_to_contain_text("next")
    expect(item(panel, "web")).to_contain_text("running since")
    # The one that went down at a known time rises before the one with none.
    risen = panel.locator('.item[data-verdict="fail"]')
    expect(risen).to_have_count(2)
    assert [risen.nth(i).get_attribute("data-id") for i in range(2)] == [
        "services/crashed", "services/dropped"]
    desk.clock.set_fixed_time(CLOCK_AT)
    one = item(panel, "audit")
    press(one.get_by_role("button", name="Open audit", exact=True))
    expect(one.locator('[data-part="opened"]')).to_contain_text("It runs again tomorrow 00:15.")
    ui_render(desk, module="services", route="row/crashed", fixed_text=True)
    ui_render(desk, module="services", route="row/audit", fixed_text=True)
