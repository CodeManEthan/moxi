"""The Services log preview, full log navigation and the visible page's follow loop."""

from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone

import pytest
from playwright.sync_api import expect

from browser_kit import MARKS, fake_site, moxi, seed, written

pytestmark = MARKS

REF = r"mail\x2dqueue@night.service"
LOG = "**/m/services/api/log?**"
FULL = "**/m/services/api/log?**&lines=200"
PROBLEM = "The supervisor keeps no output for this unit."

_SETUP = """\
from moxi import units

def log_lines(module, name, *, count, kind):
    if module is not None or name != {ref!r}:
        return units.LogLines(name, "systemd", problem={problem!r})
    lines = [units.LogLine(f"Queue processed batch {{n}}", 1767227100) for n in range(205)]
    lines[-8] = units.LogLine("", too_long=True)
    lines[-7] = units.LogLine("Delivery response " + "wide-response-" * 35)
    return units.LogLines(name, "systemd", tuple(lines[-count:]))

units.log_lines = log_lines
"""


@pytest.fixture(scope="module")
def shell(ui_shells, tmp_path_factory):
    base = tmp_path_factory.mktemp("services-log")
    setup = base / "setup.py"
    setup.write_text(_SETUP.format(ref=REF, problem=PROBLEM), encoding="utf-8")
    running = {"kind": "daemon", "enabled": True, "active": True}
    site = fake_site(base, {
        "installed": ["services", "ui"],
        "setup": str(setup), "foreign": {REF: running}, "written": {"quiet": running},
    })
    found = ui_shells(site=[str(site)])
    seed(found, {"name": "mail", "form": "adopted", "kind": "daemon", "unit": REF,
                 "platform": sys.platform, "enabled": True}, written("quiet"))
    moxi(found, "config", "set", "moxi", "time.zone", "UTC")
    moxi(found, "config", "set", "moxi", "time.clock", "12-hour")
    return found


@pytest.fixture
def desk(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


def copy_button(page):
    return page.get_by_role("button", name=re.compile(r"^Copy journalctl "))


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
@pytest.mark.parametrize("with_lines", [True, False])
def test_log_at_the_desk(desk, ui_render, with_lines):
    name = "mail" if with_lines else "quiet"
    row_route = f"row/{name}"
    log_route = f"log/{name}"
    pending = []
    desk.route(LOG, lambda route: pending.append(route), times=1)
    desk.goto(f"/m/services/{row_route}")
    excerpt = desk.locator('[data-line="Log"]')
    # The opened row and its existing command are drawn with the log read still held.
    expect(copy_button(excerpt)).to_be_visible()
    expect(excerpt.get_by_role("link", name="Open the full log")).to_have_count(0)
    assert len(pending) == 1
    with desk.expect_response(lambda response: "/api/log?" in response.url and response.status == 200):
        assert f"id=services%2F{name}&lines=5" in pending[0].request.url
        pending[0].continue_()

    link = excerpt.get_by_role("link", name="Open the full log")
    if with_lines:
        expect(excerpt.locator("code.log-line")).to_have_count(5)
        expect(excerpt).to_contain_text("Queue processed batch 200")
        expect(excerpt).to_contain_text("12:25:00 AM")
        expect(excerpt).not_to_contain_text("Queue processed batch 199")
        expect(excerpt).to_contain_text(REF)
        link.click()
    else:
        expect(link).to_have_count(0)
        expect(excerpt).not_to_contain_text(PROBLEM)
        desk.goto(f"/m/services/{log_route}")
    expect(desk).to_have_url(re.compile(rf"/m/services/{log_route}$"))
    expect(desk.get_by_role("heading", name=f"Log for {name}")).to_be_visible()
    expect(copy_button(desk)).to_be_visible()
    if with_lines:
        log = desk.get_by_role("region", name="Log lines")
        expect(log.locator("code")).to_have_count(200)
        expect(log.locator("code").first).to_contain_text("Queue processed batch 5")
        expect(log.locator("code").last).to_contain_text("Queue processed batch 204")
        expect(log.get_by_text("(a line too long to show)")).to_have_count(1)
        expect(log.get_by_text(re.compile("^Delivery response wide-response"))).to_have_count(1)
    else:
        expect(desk.get_by_text(PROBLEM, exact=True)).to_be_visible()
        expect(desk.get_by_role("region", name="Log lines")).to_have_count(0)
    desk.get_by_role("link", name="Back to the service").click()
    expect(desk).to_have_url(re.compile(rf"/m/services/{row_route}$"))
    expect(copy_button(excerpt)).to_be_visible()
    ui_render(desk, module="services", route=row_route, fixed_text=True)
    ui_render(desk, module="services", route=log_route, fixed_text=True)


def test_the_full_log_follows_only_when_visible_and_keeps_the_readers_place(desk):
    requests = []
    next_read = {}
    instant = datetime.now(timezone.utc)
    desk.clock.install(time=instant)
    desk.clock.pause_at(instant + timedelta(seconds=1))
    desk.add_init_script("""
        window.logVisibility = "visible";
        Object.defineProperty(document, "visibilityState", {get: () => window.logVisibility});
    """)

    def log_answer(route):
        requests.append(route)
        if len(requests) == 1:
            route.continue_()
        elif len(requests) == 3:
            route.fulfill(json=next_read)

    desk.route(FULL, log_answer)
    desk.goto("/m/services/log/mail")
    log = desk.get_by_role("region", name="Log lines")
    lines = log.locator("code")
    expect(lines).to_have_count(200)
    assert log.evaluate("e => e.scrollHeight - e.clientHeight - e.scrollTop") <= 1
    at = log.evaluate("e => { e.scrollTop = 360; return e.scrollTop - e.firstElementChild.offsetHeight; }")
    desk.evaluate('window.logVisibility = "hidden"; document.dispatchEvent(new Event("visibilitychange"))')
    desk.clock.run_for(10_000)
    assert len(requests) == 1
    with desk.expect_request(lambda request: "lines=200" in request.url):
        desk.evaluate('window.logVisibility = "visible"; document.dispatchEvent(new Event("visibilitychange"))')
    desk.clock.run_for(10_000)
    assert len(requests) == 2
    response = requests[1].fetch()
    answer = response.json()
    answer["lines"] = answer["lines"][1:] + [{"at": None, "text": "New batch"}]
    requests[1].fulfill(json=answer)
    expect(lines.last).to_have_text("New batch")
    assert log.evaluate("e => e.scrollTop") == at

    log.evaluate("e => { e.scrollTop = e.scrollHeight; }")
    next_read.update(answer)
    next_read["lines"][-1]["text"] = "Batch after that"
    with desk.expect_request(lambda request: "lines=200" in request.url):
        desk.clock.run_for(5_000)
    expect(lines.last).to_have_text("Batch after that")
    assert log.evaluate("e => e.scrollHeight - e.clientHeight - e.scrollTop") <= 1
