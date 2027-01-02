"""The session a marked row's run launched, and this week's cost, on the desk.

Launcher's recent launches and usage's session costs are stood in for. The list reads
each once when it opens, and launcher again only when a marked row's newest run changes.
A row with no such launch, a read that fails or is late, and a shell without launcher
read as they do without this. Without usage the session is named and no cost is shown.
Without sessions the name is text. The phone asks for neither and shows neither.
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.sync_api import expect

from browser_kit import MARKS, fake_site, get, seed, written

_copying = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
press = _copying.press
_phone = pytest.importorskip("moxi_ui.testing.phone", reason="ui is not installed")
PhoneBridge, gateway_shell, pair_page, ORIGIN = (
    _phone.PhoneBridge, _phone.gateway_shell, _phone.pair_page, _phone.ORIGIN)

pytestmark = MARKS

NOW = time.time()
WEEK, NAMED, QUIET, PLAIN, DAEMON, SWEEP = (
    "services/week", "services/named", "services/quiet", "services/plain", "services/agent", "services/sweep")
SCHEDULE = "*-*-* 08..11:00:00"
LAUNCHER = re.compile(r"/m/launcher/api/run-sessions")
USAGE = re.compile(r"/m/usage/api/sessions")


def iso(at: float) -> str:
    return f"{datetime.fromtimestamp(at, timezone.utc):%Y-%m-%dT%H:%M:%SZ}"


def one_launch(unit: str, ago: float, name: str, session: str | None) -> dict:
    return {"run_unit": unit, "started_at": iso(NOW - ago), "name": name,
            "harness": None if session is None else "claude", "session_id": session}


#: Newest first, as launcher sends them. `week`'s four launches sum to $0.60.
LAUNCHES = {"sessions": [
    one_launch(WEEK, 10, "Live notes", "s-live"),
    one_launch(DAEMON, 30, "Daemon notes", "s-daemon"),
    one_launch(WEEK, 100, "Week notes", "s-week"),
    one_launch(WEEK, 115, "side note", "s-side"),
    one_launch(NAMED, 50, "Named only", None),
    one_launch(WEEK, 590, "older notes", "s-old"),
]}
COSTS = {"rows": [
    {"harness": "claude", "session_id": "s-live", "cost": 0.05, "complete": True},
    {"harness": "claude", "session_id": "s-week", "cost": 0.20, "complete": True},
    {"harness": "claude", "session_id": "s-side", "cost": 0.20, "complete": True},
    {"harness": "claude", "session_id": "s-old", "cost": 0.15, "complete": True},
    {"harness": "claude", "session_id": "s-daemon", "cost": 1, "complete": True},
], "more": 0, "count": 5}


def run(ago: float, seconds: float | None) -> dict:
    return {"at": iso(NOW - ago), "result": "ran", "exit": 0, "seconds": seconds}


def spec_of(base: Path) -> dict:
    """The fake supervisor: `week`'s runs, some of which launched a session, and an adopted
    timer whose schedule is the raw text the opened row labels `On schedule`."""
    setup = base / "schedule.py"
    setup.write_text(
        "from moxi.units import TimerSchedule\n"
        "def schedule(ref):\n"
        f"    text = {SCHEDULE!r} if ref == 'sweep.timer' else None\n"
        "    return TimerSchedule(ref, 'systemd', text=text)\n"
        "fake.schedule = schedule\n",
        encoding="utf-8")
    return {
        "setup": str(setup),
        "written": {
            "week": {"kind": "timer", "enabled": True, "runs": [run(600, 40), run(120, 30), run(40, 5), run(20, None)]},
            "named": {"kind": "timer", "enabled": True, "runs": [run(80, 10)]},
            "quiet": {"kind": "timer", "enabled": True, "runs": [run(90, 10)]},
            "plain": {"kind": "timer", "enabled": True, "runs": [run(70, 10)]},
            "agent": {"kind": "daemon", "enabled": True, "active": True, "since": NOW - 3600, "pid": 7},
        },
        "foreign": {"sweep.timer": {"kind": "timer", "enabled": True}},
    }


def seed_rows(shell) -> None:
    seed(shell,
         written("week", kind="timer", every="1h", argv=["/usr/bin/true"], launches_session=True),
         written("named", kind="timer", every="1h", argv=["/usr/bin/true"], launches_session=True),
         written("quiet", kind="timer", every="1h", argv=["/usr/bin/true"], launches_session=True),
         written("plain", kind="timer", every="1h", argv=["/usr/bin/true"]),
         written("agent", launches_session=True),
         written("sweep", form="adopted", kind="timer", argv=None, unit="sweep.timer"))


def fulfill(page, launcher=LAUNCHES, usage=COSTS) -> None:
    """Stand in for launcher's launches and usage's costs on `page`."""
    page.route(LAUNCHER, lambda route: route.fulfill(json=launcher))
    page.route(USAGE, lambda route: route.fulfill(json=usage))


def watch(page) -> list[str]:
    """The launcher and usage reads the page makes, in order."""
    found: list[str] = []
    page.on("request", lambda request: found.append(request.url)
            if LAUNCHER.search(request.url) or USAGE.search(request.url) else None)
    return found


def panel_of(page):
    page.goto("/m/services/")
    panel = page.locator("#moxi-panel > moxi-services-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    return panel


def row(panel, ident: str):
    return panel.locator(f'.item[data-id="{ident}"]')


def opened(panel, ident: str, name: str):
    item = row(panel, ident)
    press(item.get_by_role("button", name=f"Open {name}", exact=True))
    part = item.locator('[data-part="opened"]')
    expect(part).to_be_visible()
    return part


def launcher_reads(found: list[str]) -> list[str]:
    return [url for url in found if LAUNCHER.search(url)]


def usage_reads(found: list[str]) -> list[str]:
    return [url for url in found if USAGE.search(url)]


@pytest.fixture(scope="module")
def desk(ui_shells, tmp_path_factory):
    """A shell with launcher, usage and sessions, over the fake supervisor."""
    base = tmp_path_factory.mktemp("run-sessions")
    shell = ui_shells(site=[str(fake_site(base, spec_of(base)))])
    seed_rows(shell)
    return shell


@pytest.fixture(scope="module")
def no_launcher(ui_shells, tmp_path_factory):
    base = tmp_path_factory.mktemp("no-launcher")
    shell = ui_shells(site=[str(fake_site(base, spec_of(base)))], leave_out=["launcher"])
    seed_rows(shell)
    return shell


@pytest.fixture(scope="module")
def no_usage(ui_shells, tmp_path_factory):
    base = tmp_path_factory.mktemp("no-usage")
    shell = ui_shells(site=[str(fake_site(base, spec_of(base)))], leave_out=["usage"])
    seed_rows(shell)
    return shell


@pytest.fixture(scope="module")
def no_sessions(ui_shells, tmp_path_factory):
    base = tmp_path_factory.mktemp("no-sessions")
    shell = ui_shells(site=[str(fake_site(base, spec_of(base)))], leave_out=["sessions"])
    seed_rows(shell)
    return shell


def test_a_marked_row_names_the_session_and_the_weeks_cost(desk, ui_contexts):
    page = ui_contexts(desk).pages[0]
    found = watch(page)
    fulfill(page)
    panel = panel_of(page)
    week = row(panel, WEEK).locator('[data-line="launch"]')
    expect(week).to_have_text("last started Live notes · $0.60 this week")
    expect(week.locator("a")).to_have_attribute("href", "/m/sessions/claude/s-live")
    expect(row(panel, WEEK).locator(".c-what")).to_contain_text("spends usage")
    named = row(panel, NAMED).locator('[data-line="launch"]')
    expect(named).to_have_text("last started Named only")
    expect(named.locator("a")).to_have_count(0)
    expect(row(panel, QUIET).locator('[data-line="launch"]')).to_have_count(0)
    expect(row(panel, PLAIN).locator('[data-line="launch"]')).to_have_count(0)
    daemon = row(panel, DAEMON).locator('[data-line="launch"]')
    expect(daemon).to_have_text("last started Daemon notes · $1.00 this week")
    expect(daemon.locator("a")).to_have_attribute("href", "/m/sessions/claude/s-daemon")
    assert len(launcher_reads(found)) == 1, found
    assert len(usage_reads(found)) == 1, found
    part = opened(panel, WEEK, "week")
    more = part.locator('[data-line="Last runs"] [data-line="more"]')
    expect(more).to_have_count(4)
    expect(more.nth(0)).to_contain_text("Live notes")
    expect(more.nth(0)).not_to_contain_text("more")
    expect(more.nth(0).locator("a")).to_have_attribute("href", "/m/sessions/claude/s-live")
    expect(more.nth(1)).not_to_contain_text("notes")
    expect(more.nth(2)).to_contain_text("Week notes, and 1 more")
    expect(more.nth(2).locator("a")).to_have_attribute("href", "/m/sessions/claude/s-week")
    expect(more.nth(3)).to_contain_text("older notes")
    # Opening the row reads the list's launches again only if the newest run changed.
    assert len(launcher_reads(found)) == 1, found
    expect(part.locator('[data-line="Usage"]')).to_contain_text("spend usage")


def test_usage_is_not_read_when_no_launch_names_a_session(desk, ui_contexts):
    page = ui_contexts(desk).pages[0]
    found = watch(page)
    fulfill(page, launcher={"sessions": [one_launch(NAMED, 50, "Named only", None)]})
    panel = panel_of(page)
    expect(row(panel, NAMED).locator('[data-line="launch"]')).to_have_text("last started Named only")
    expect(row(panel, WEEK).locator('[data-line="launch"]')).to_have_count(0)
    assert launcher_reads(found) and usage_reads(found) == [], found


def test_usage_is_paged_until_the_wanted_session_is_found(desk, ui_contexts):
    page = ui_contexts(desk).pages[0]
    found = watch(page)
    page.route(LAUNCHER, lambda route: route.fulfill(json={"sessions": [one_launch(WEEK, 10, "Live notes", "s-live")]}))

    def usage(route):
        skip = int(parse_qs(urlparse(route.request.url).query).get("skip", ["0"])[0])
        if skip == 0:
            rows = [{"harness": "claude", "session_id": f"pad-{n}", "cost": 0, "complete": True} for n in range(500)]
            route.fulfill(json={"rows": rows, "more": 1, "count": 501})
        else:
            route.fulfill(json={"rows": [{"harness": "claude", "session_id": "s-live", "cost": 0.6, "complete": True}],
                                 "more": 0, "count": 501})

    page.route(USAGE, usage)
    panel = panel_of(page)
    expect(row(panel, WEEK).locator('[data-line="launch"]')).to_have_text("last started Live notes · $0.60 this week")
    skips = [parse_qs(urlparse(url).query).get("skip", ["0"])[0] for url in usage_reads(found)]
    assert skips == ["0", "500"], found
    assert all("top=500" in url for url in usage_reads(found)), found


@pytest.mark.parametrize("stop", ["timeout", "newest-run", "closed-page"])
def test_a_stale_usage_read_stops_requesting_pages(desk, ui_contexts, stop):
    page = ui_contexts(desk).pages[0]
    page.clock.install(time=datetime.fromtimestamp(NOW, timezone.utc))
    page.add_init_script("""
        const fetchPage = window.fetch;
        const skips = [];
        let requested, release;
        window.firstUsageRequest = new Promise(resolve => { requested = resolve; });
        const firstPage = new Promise(resolve => { release = resolve; });
        const usagePage = (session_id, more) => ({
            status: 200,
            headers: new Headers({"Content-Type": "application/json"}),
            text: async () => JSON.stringify({
                rows: [{harness: "claude", session_id, cost: 0.6, complete: true}],
                more,
            }),
        });
        window.finishFirstUsagePage = () => new Promise(resolve => {
            release(usagePage("unrelated", 1));
            // The next task runs after the released response's promise chain.
            const {port1, port2} = new MessageChannel();
            port1.onmessage = () => {
                port1.close();
                port2.close();
                resolve(skips);
            };
            port2.postMessage(null);
        });
        window.fetch = (target, init) => {
            const url = new URL(target, location.origin);
            if (url.pathname !== "/m/usage/api/sessions") return fetchPage(target, init);
            skips.push(url.searchParams.get("skip"));
            if (skips.length !== 1) return Promise.resolve(usagePage("s-live", 0));
            requested();
            return firstPage;
        };
    """)
    page.route(LAUNCHER, lambda route: route.fulfill(json={"sessions": [LAUNCHES["sessions"][0]]}))
    body = get(desk, "api/rows")
    page.route("**/m/services/api/rows", lambda route: route.fulfill(json=body))
    page.route(re.compile(r".*/m/ui/api/push\?topics=.*services\.rows.*"), lambda route: route.abort())
    panel = panel_of(page)
    page.evaluate("() => window.firstUsageRequest")

    week = row(panel, WEEK).locator('[data-line="launch"]')
    expected_skips = ["0"]
    if stop == "timeout":
        page.clock.fast_forward(2_000)
        expect(week).to_have_text("last started Live notes")
    elif stop == "newest-run":
        next(item for item in body["rows"] if item["id"] == WEEK)["last_run"]["at"] = iso(NOW - 1)
        page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
        expect(week).to_have_text("last started Live notes · $0.60 this week")
        expected_skips.append("0")
    else:
        panel.evaluate("el => el.remove()")

    assert page.evaluate("() => window.finishFirstUsagePage()") == expected_skips


def test_the_list_is_read_again_only_when_a_newest_run_changes(desk, ui_contexts):
    page = ui_contexts(desk).pages[0]
    found = watch(page)
    fulfill(page)
    body = get(desk, "api/rows")
    page.route("**/m/services/api/rows", lambda route: route.fulfill(json=body))
    page.route(re.compile(r".*/m/ui/api/push\?topics=.*services\.rows.*"), lambda route: route.abort())
    panel = panel_of(page)
    expect(row(panel, WEEK).locator('[data-line="launch"]')).to_be_visible()
    assert len(launcher_reads(found)) == 1, found
    page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
    expect(row(panel, WEEK).locator('[data-line="launch"]')).to_be_visible()
    assert len(launcher_reads(found)) == 1, found
    for item in body["rows"]:
        if item["id"] == WEEK and item["last_run"] is not None:
            item["last_run"]["at"] = iso(NOW - 1)
    with page.expect_request(LAUNCHER):
        page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
    expect(row(panel, WEEK).locator('[data-line="launch"]')).to_be_visible()
    assert len(launcher_reads(found)) == 2, found


def test_no_marked_row_reads_neither(desk, ui_contexts):
    page = ui_contexts(desk).pages[0]
    found = watch(page)
    body = get(desk, "api/rows")
    for item in body["rows"]:
        item["launches_session"] = False
    page.route("**/m/services/api/rows", lambda route: route.fulfill(json=body))
    page.route(re.compile(r".*/m/ui/api/push\?topics=.*services\.rows.*"), lambda route: route.abort())
    panel = panel_of(page)
    expect(row(panel, WEEK).locator('[data-line="fact"]')).to_be_visible()
    expect(panel.locator('[data-line="launch"]')).to_have_count(0)
    assert found == [], found


def test_a_launcher_that_has_no_such_route_leaves_the_row_as_it_was(desk, ui_contexts):
    page = ui_contexts(desk).pages[0]
    page.route(LAUNCHER, lambda route: route.fulfill(status=404, json={}))
    panel = panel_of(page)
    expect(row(panel, WEEK).locator('[data-line="fact"]')).to_be_visible()
    expect(row(panel, WEEK).locator('[data-line="launch"]')).to_have_count(0)
    expect(row(panel, WEEK).locator(".c-what")).to_contain_text("spends usage")


def test_a_late_launcher_read_leaves_the_row_as_it_was(desk, ui_contexts):
    page = ui_contexts(desk).pages[0]
    hung: list = []
    page.clock.install(time=datetime.fromtimestamp(NOW, timezone.utc))
    page.route(LAUNCHER, lambda route: hung.append(route))
    try:
        with page.expect_request(LAUNCHER):
            page.goto("/m/services/")
        page.clock.fast_forward(2_000)
        panel = page.locator("#moxi-panel > moxi-services-page")
        expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
        expect(row(panel, WEEK).locator('[data-line="fact"]')).to_be_visible()
        expect(row(panel, WEEK).locator('[data-line="launch"]')).to_have_count(0)
    finally:
        for route in hung:
            route.abort()


def test_a_usage_read_that_fails_names_the_session_and_no_cost(desk, ui_contexts):
    page = ui_contexts(desk).pages[0]
    page.route(LAUNCHER, lambda route: route.fulfill(json=LAUNCHES))
    page.route(USAGE, lambda route: route.fulfill(status=500, json={}))
    panel = panel_of(page)
    expect(row(panel, WEEK).locator('[data-line="launch"]')).to_have_text("last started Live notes")


def test_without_launcher_the_row_reads_as_it_does_today(no_launcher, ui_contexts):
    page = ui_contexts(no_launcher).pages[0]
    found = watch(page)
    panel = panel_of(page)
    expect(row(panel, WEEK).locator('[data-line="fact"]')).to_be_visible()
    expect(panel.locator('[data-line="launch"]')).to_have_count(0)
    assert found == [], found


def test_without_usage_the_session_is_named_and_no_cost_is_shown(no_usage, ui_contexts):
    page = ui_contexts(no_usage).pages[0]
    found = watch(page)
    page.route(LAUNCHER, lambda route: route.fulfill(json=LAUNCHES))
    panel = panel_of(page)
    expect(row(panel, WEEK).locator('[data-line="launch"]')).to_have_text("last started Live notes")
    assert launcher_reads(found) and usage_reads(found) == [], found


def test_without_sessions_the_name_is_text(no_sessions, ui_contexts):
    page = ui_contexts(no_sessions).pages[0]
    fulfill(page)
    panel = panel_of(page)
    launch = row(panel, WEEK).locator('[data-line="launch"]')
    expect(launch).to_have_text("last started Live notes · $0.60 this week")
    expect(launch.locator("a")).to_have_count(0)


def test_on_schedule_stands_on_one_line_and_the_narrow_page_stacks(desk, ui_contexts):
    page = ui_contexts(desk).pages[0]
    fulfill(page)
    page.set_viewport_size({"width": 1280, "height": 900})
    panel = panel_of(page)
    part = opened(panel, SWEEP, "sweep")
    label = part.locator('[data-line="On schedule"] > .k')
    expect(label).to_have_text("On schedule")
    expect(part.locator('[data-line="On schedule"] code')).to_have_text(SCHEDULE)
    # One line, the same height as a short label, and it stops before the value.
    height = label.evaluate("el => el.getBoundingClientRect().height")
    state_h = part.locator('[data-line="State"] > .k').evaluate("el => el.getBoundingClientRect().height")
    assert height <= state_h + 1, (height, state_h)
    wide_label, wide_value = label.bounding_box(), part.locator('[data-line="On schedule"] .f').bounding_box()
    assert wide_label is not None and wide_value is not None
    assert wide_label["x"] + wide_label["width"] <= wide_value["x"] + 1
    page.set_viewport_size({"width": 390, "height": 800})
    expect(label).to_be_visible()
    expect(label).to_have_text("On schedule")
    label_box, value_box = label.bounding_box(), part.locator('[data-line="On schedule"] .f').bounding_box()
    assert label_box is not None and value_box is not None
    assert abs(label_box["x"] - value_box["x"]) < 2


@pytest.fixture(scope="module")
def phone_shell(tmp_path_factory):
    """A gateway shell with the same rows, and the bridge a phone pairs through."""
    base = tmp_path_factory.mktemp("phone-units")
    home = tmp_path_factory.mktemp("phone-gw")
    shell = gateway_shell(home, [str(fake_site(base, spec_of(base)))])
    try:
        seed_rows(shell)
        bridge = PhoneBridge(shell.home, shell.gateway_port).start()
    except BaseException:
        shell.stop()
        raise
    try:
        yield shell, bridge
    finally:
        bridge.stop()
        shell.stop()


@pytest.fixture
def phone(phone_shell, ui_browser):
    shell, bridge = phone_shell
    browser = bridge.launch(ui_browser.browser_type)
    try:
        context = browser.new_context(**PhoneBridge.context_args(ui_browser.browser_type.name,
                                                                 ignore_https_errors=True),
                                      service_workers="block")
        context.set_default_timeout(pytest.importorskip("moxi_ui.testing", reason="ui is not installed").WAIT_MS)
        yield pair_page(context, shell, worker=False)
    finally:
        browser.close()


def test_the_phone_shows_neither_fact(desk, phone_shell, ui_contexts, phone):
    shell, _ = phone_shell
    frozen = datetime.fromtimestamp(NOW, timezone.utc)
    desk_page = ui_contexts(desk).pages[0]
    desk_page.clock.install(time=frozen)
    fulfill(desk_page)
    desk_panel = panel_of(desk_page)
    desk_row = row(desk_panel, WEEK)
    expect(desk_row.locator('[data-line="launch"]')).to_contain_text("Live notes")
    fact = desk_row.locator('[data-line="fact"]').inner_text()
    found = watch(phone)
    phone.clock.install(time=frozen)
    phone.goto(f"{ORIGIN}/m/services/")
    panel = phone.locator("#moxi-panel > moxi-services-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    cell = row(panel, WEEK).locator(".c-state")
    expect(cell.locator('[data-line="fact"]')).to_have_text(fact)
    expect(cell.locator('[data-line="launch"]')).to_have_count(0)
    expect(cell).not_to_contain_text("Live notes")
    expect(cell).not_to_contain_text("this week")
    assert found == [], found


def _route_contexts(ui_browser):
    """Give every context `ui_render` opens the made-up launches. A shot opens a new
    context, so a route on the test's own page does not reach it."""
    original = ui_browser.new_context

    def new_context(*args, **kwargs):
        context = original(*args, **kwargs)
        context.route(LAUNCHER, lambda route: route.fulfill(json=LAUNCHES))
        context.route(USAGE, lambda route: route.fulfill(json=COSTS))
        return context

    ui_browser.new_context = new_context
    return original


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_the_session_line_and_on_schedule_cut_off_no_text(desk, ui_contexts, ui_browser, ui_render):
    original = _route_contexts(ui_browser)
    try:
        page = ui_contexts(desk).pages[0]
        panel = panel_of(page)
        expect(row(panel, WEEK).locator('[data-line="launch"]')).to_contain_text("$0.60 this week")
        expect(row(panel, NAMED).locator('[data-line="launch"]')).to_have_text("last started Named only")
        expect(row(panel, QUIET).locator('[data-line="launch"]')).to_have_count(0)
        ui_render(page, module="services", fixed_text=True)
        ui_render(page, module="services", route="row/week", fixed_text=True)
        ui_render(page, module="services", route="row/sweep", fixed_text=True)
    finally:
        ui_browser.new_context = original
