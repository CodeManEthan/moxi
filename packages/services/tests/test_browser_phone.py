"""services' page on the phone, through a gateway-mode test shell reached by `PhoneBridge`,
its page server acting on a fake supervisor (`browser_kit`): with the phone's acts off, the
rows with no act, no `Open` and no command; with them on, `Open` on every row, each foot
act of his daemon and his timer through the shell's sheet to its kept confirmed route, a
Stop and a Run now followed to their ends, slots' server's Stop with the count it ends,
no `Turn on` or `Turn off` on a Moxi row, no Remove; a waiting row's block through the
gateway whole with the person mark and nothing of it without, and its Approve through the
sheet; and no route of services' reached but the gateway's reads and the confirmed acts; and a block
just under the page's cap, past ASCII, through the gateway whole. The page a phone reads
fits 360 and 400 px with the acts off and on, on this install and on a small one (ui and
services alone), and violates none of the gateway's policy.

The gateway mounts the phone's acts only on its socket endpoint, which no system takes
yet, so for the acts-on tests the shell's document is served with its acts flag on, and
the gateway's own prepare and commit are stood in for: the prepare echoes what the page
sent, and the commit sends it to the act's confirmed route through the desk, as the
gateway does on the socket endpoint. What reaches services is then real.
"""

from __future__ import annotations

import http.client
import json
import re
import secrets

import pytest
from playwright.sync_api import expect

from moxi_services import pagehandlers

from browser_kit import (MARKS, acted, fake_site, forget, get, moxi, python, seed, slots_said,
                         unmarked, written)

WAIT_MS = pytest.importorskip("moxi_ui.testing", reason="ui is not installed").WAIT_MS
_phone = pytest.importorskip("moxi_ui.testing.phone", reason="ui is not installed")
_times = pytest.importorskip("moxi_ui.testing.times", reason="ui is not installed")
press = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").press
PhoneBridge, gateway_shell, pair_page, ORIGIN = (_phone.PhoneBridge, _phone.gateway_shell,
                                                 _phone.pair_page, _phone.ORIGIN)

pytestmark = MARKS

#: His daemon `web` and timer `backup`, his `paused` daemon left stopped, and Moxi's rows:
#: a daemon of cache's, slots' server and ui's shell, each running.
UNITS = {"written": {"web": {"kind": "daemon", "enabled": True, "active": True},
                     "backup": {"kind": "timer", "enabled": True},
                     "paused": {"kind": "daemon", "enabled": True, "active": True},
                     "nightly": {"kind": "timer", "enabled": False}},
         "modules": {"cache/watch": {"kind": "daemon", "enabled": True, "active": True},
                     "slots/server": {"kind": "daemon", "enabled": True, "active": True},
                     "ui/shell": {"kind": "daemon", "enabled": True, "active": True}},
         "health": {"slots/server": ["ok", "tmux answers"], "ui/shell": ["ok", "the shell answers"]},
         "slots": True}
WEB, BACKUP, PAUSED, NIGHTLY = "services/web", "services/backup", "services/paused", "services/nightly"
SLOTS, CACHE = "slots/server", "cache/watch"
COMMAND = "/usr/bin/python3"
#: The routes of services' the phone may reach: the gateway's reads and the confirmed acts.
REACHED = {"/api/rows", "/api/row", "/api/ends", "/api/status", "/api/events", "/api/start",
           "/api/stop", "/api/restart", "/api/run", "/api/enable", "/api/disable", "/api/approve",
           "/api/decline"}
THREE = tuple({"number": n, "state": "occupied", "idle": False, "label": label}
              for n, label in ((1, "kestrel-web"), (3, "planner"), (4, "builder-1")))

RELAY = "relay/forward"
TITLE = "Document relay"
PURPOSE = "Forwards incoming documents to the archive."
NEEDED_BY = "New documents wait here until the relay runs again."
RAW_SCHEDULE = "*-*-* 08..11:00:00"
ANNOUNCEMENT = f"""\
ANNOUNCES = 6
SUMMARY = "Relays documents"
DAEMONS = {{
    "forward": {{"command": "moxi-relay-forward", "doc": "Forwarding daemon.",
                 "title": {TITLE!r}, "purpose": {PURPOSE!r}, "needed_by": {NEEDED_BY!r}}},
    "index": {{"command": "moxi-relay-index", "doc": "Indexes archived documents."}},
}}
"""


def words_site(base, spec):
    """A fake module with unit words and a supervisor that knows three timer schedules."""
    setup = base / "setup.py"
    setup.write_text(f"""\
from moxi.units import TimerSchedule

def schedule(ref):
    if ref in ("archive.timer", "preview.timer"):
        return TimerSchedule(ref, "systemd", at=("03:15",))
    if ref == "sweep.timer":
        return TimerSchedule(ref, "systemd", text={RAW_SCHEDULE!r})
    return TimerSchedule(ref, "systemd")

fake.schedule = schedule
""", encoding="utf-8")
    modules = {name: {"kind": "daemon", "enabled": True, "active": True}
               for name in (RELAY, "relay/index")}
    foreign = {name: {"kind": "timer", "enabled": True}
               for name in ("archive.timer", "preview.timer", "sweep.timer")}
    site = fake_site(base, {**spec, "setup": str(setup),
                            "modules": {**spec.get("modules", {}), **modules},
                            "foreign": {**spec.get("foreign", {}), **foreign}})
    package = site / "moxi_relay"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "module.py").write_text(ANNOUNCEMENT, encoding="utf-8")
    info = site / "moxi_relay-0.1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: moxi-relay\nVersion: 0.1.0\n", encoding="utf-8")
    (info / "entry_points.txt").write_text("[moxi.modules]\nrelay = moxi_relay.module\n", encoding="utf-8")
    return site


def seed_timers(shell):
    seed(shell, written("archive", form="adopted", kind="timer", argv=None, unit="archive.timer", every="5m",
                        doc="Archives incoming documents."),
         written("sweep", form="adopted", kind="timer", argv=None, unit="sweep.timer"))



@pytest.fixture(scope="module", params=["12-hour", "24-hour"])
def ui_times(request):
    """One of the two time arrangements, for the module: each has a gateway of its own,
    since the acts' tests change their rows for good. The phone opens its own context."""
    return _times.TimeArrangement(request.param)


@pytest.fixture(scope="module")
def gw(tmp_path_factory, ui_times):
    """A gateway-mode shell whose services page server acts on the fake supervisor, his
    rows seeded, the bridge to it, and where the fake slots API's answer is kept; one for
    each time arrangement."""
    base = tmp_path_factory.mktemp("services-units")
    shell = gateway_shell(tmp_path_factory.mktemp("gw"), [words_site(base, UNITS)])
    try:
        seed(shell, written("web"), written("paused"),
             written("backup", kind="timer", every="5m", argv=["/usr/bin/true"]),
             written("nightly", kind="timer", every="1h", argv=["/usr/bin/true", "nightly-run"],
                     enabled=False))
        seed_timers(shell)
        bridge = PhoneBridge(shell.home, shell.gateway_port).start()
    except BaseException:
        shell.stop()
        raise
    try:
        yield shell, bridge, base
    finally:
        bridge.stop()
        shell.stop()


@pytest.fixture
def phone(gw, ui_browser, ui_times):
    """A phone paired with the gateway's shell, in one of the two time arrangements (its
    rows carry times); its browser closed at the test's end, after a check that the
    services page's text holds no time the formatter didn't write under the root's clock.
    Chromium is launched per bridge, since its SPKI flag is a launch argument. Its
    service worker is blocked, so the shell's document comes from the network, where
    `acts_on` serves it; `acts_on` fetches it with Playwright's own client, which takes
    no SPKI flag, so the context ignores certificate errors on every engine."""
    shell, bridge, _ = gw
    ui_times.apply(shell)
    browser = bridge.launch(ui_browser.browser_type)
    try:
        context = browser.new_context(**PhoneBridge.context_args(ui_browser.browser_type.name,
                                                                 ignore_https_errors=True),
                                      service_workers="block", **ui_times.context_args)
        context.set_default_timeout(WAIT_MS)
        page = pair_page(context, shell, worker=False)
        yield page
        panel = page.locator("moxi-services-page")
        if panel.count():
            ui_times.check(panel)
    finally:
        browser.close()


class StandIn:
    """The gateway's prepare and commit, stood in for on `page`: each prepare is kept as
    `(path, body)` and echoed; a commit sends the last prepared act to its confirmed route
    on the desk, with a fresh idempotency key, and answers as the gateway does."""

    def __init__(self, page, shell):
        self.shell = shell
        self.prepared: list[tuple[str, dict]] = []
        self.committed: list[tuple[str, dict]] = []
        page.route(f"{ORIGIN}/gw/act/prepare", self._prepare)
        page.route(f"{ORIGIN}/gw/act/commit", self._commit)

    def _prepare(self, route):
        sent = route.request.post_data_json
        assert sent["module"] == "services", sent
        self.prepared.append((sent["path"], sent["body"]))
        route.fulfill(json={"act": f"a{len(self.prepared)}", "module": "services", "path": sent["path"],
                            "body": sent["body"]})

    def _commit(self, route):
        path, body = self.prepared[-1]
        self.committed.append((path, body))
        session = self.shell.session()
        conn = http.client.HTTPConnection("127.0.0.1", session.port, timeout=30)
        try:
            conn.request("POST", f"/m/services{path}", body=json.dumps(body).encode(),
                         headers={**session.headers(act=True), "Idempotency-Key": secrets.token_urlsafe(32)})
            answer = conn.getresponse()
            data = json.loads(answer.read() or b"null")
        finally:
            conn.close()
        act = f"a{len(self.prepared)}"
        if answer.status == 202:
            route.fulfill(status=202, json={"act": act, "outcome": "accepted", "status": data["status"]})
        else:
            route.fulfill(status=202, json={"act": act, "outcome": "refused", "code": answer.status,
                                            "text": (data or {}).get("refused") or f"answered {answer.status}"})


def acts_on(page) -> None:
    """Serves the shell's document with the phone's acts on, as the gateway does on its
    socket endpoint. The fetch carries the mark the gateway's worker puts on a navigation
    it sends on, since Playwright's own client sends no `Sec-Fetch-*` headers."""
    def serve(route):
        response = route.fetch(headers={**route.request.headers, "x-moxi-navigation": "1"})
        text = re.sub(r' data-gateway-reason="[^"]*"', "", response.text())
        route.fulfill(response=response, body=text.replace('data-gateway-acts="off"', 'data-gateway-acts="on"'))

    page.route(re.compile(re.escape(ORIGIN) + r"/m/services/(\?.*)?$"), serve)


def acts_shown(page) -> None:
    expect(page.locator("html")).to_have_attribute("data-gateway-acts", "on")


def reached(page) -> list[str]:
    """Every route of services' the page requests, by its page path, as it is requested."""
    found: list[str] = []
    page.on("request", lambda request: found.append(request.url.split("/m/services", 1)[1].split("?", 1)[0])
            if request.url.startswith(f"{ORIGIN}/m/services/api/") else None)
    return found


def services_on(page):
    page.goto(f"{ORIGIN}/m/services/")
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


def outside_the_block(part) -> str:
    """The opened row's text but the block a press approves."""
    return part.evaluate("e => [...e.children].filter((c) => c.dataset.part !== 'approve')"
                         ".map((c) => c.textContent).join(' ')")


def foot(part):
    return part.locator('[data-part="foot"] button')


def sheet(page):
    return page.locator("moxi-ui-confirm dialog")


def logged_errors(page) -> list[str]:
    """The list every error `page` logs from here on is added to, as it is logged."""
    seen: list[str] = []
    page.on("console", lambda msg: seen.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: seen.append(str(err)))
    return seen


def policy_errors(seen: list[str]) -> list[str]:
    """The logged errors that name a policy the gateway serves the page under."""
    return [e for e in seen if "policy" in e.lower() or "trusted" in e.lower()]


@pytest.mark.parametrize("width", [360, 400])
def test_the_phones_page_fits_the_width_with_the_acts_off_and_on_and_breaks_no_policy(
        gw, phone, ui_width_check, width):
    errors = logged_errors(phone)
    phone.set_viewport_size({"width": width, "height": 800})
    panel = services_on(phone)
    expect(row(panel, WEB)).to_be_visible()
    expect(panel.locator("button:visible")).to_have_count(0)
    ui_width_check(phone, width=width)
    acts_on(phone)
    panel = services_on(phone)
    acts_shown(phone)
    part = opened(panel, WEB, "web")
    expect(foot(part).first).to_be_visible()
    ui_width_check(phone, width=width)
    assert policy_errors(errors) == [], errors


#: The modules the small install holds; the core is under every install.
SMALL = ("services", "ui")
SMALL_UNITS = {"written": {}, "modules": {"ui/shell": {"kind": "daemon", "enabled": True, "active": True}},
               "health": {"ui/shell": ["ok", "the shell answers"]}, "installed": list(SMALL)}


@pytest.fixture(scope="module")
def small_gw(tmp_path_factory):
    """A gateway-mode shell over ui and services alone, its supervisor holding ui's shell
    and no service of the operator's, and the bridge to it. `gateway_shell` leaves out the
    tunnel module alone, so the shell is made unstarted and told the rest; a shell that
    lost its picked port to another program is made again on another."""
    from moxi import modules

    left = [found.name for found in modules.scan() if found.name not in SMALL]
    for attempt in range(_phone.PORT_TRIES):
        site = fake_site(tmp_path_factory.mktemp("small-units"), SMALL_UNITS)
        shell = gateway_shell(tmp_path_factory.mktemp("small-gw"), [site], start=False)
        shell.leave_out = tuple(dict.fromkeys([*shell.leave_out, *left]))
        shell.start()
        try:
            _phone.wait_hold(shell, shell.gateway_port)
            break
        except AssertionError:
            shell.stop()
            if attempt == _phone.PORT_TRIES - 1:
                raise
    try:
        bridge = PhoneBridge(shell.home, shell.gateway_port).start()
    except BaseException:
        shell.stop()
        raise
    try:
        yield shell, bridge
    finally:
        bridge.stop()
        shell.stop()


@pytest.mark.parametrize("width", [360, 400])
def test_the_small_installs_phone_page_fits_the_width_and_breaks_no_policy(
        small_gw, ui_browser, ui_width_check, width):
    shell, bridge = small_gw
    browser = bridge.launch(ui_browser.browser_type)
    try:
        context = browser.new_context(**PhoneBridge.context_args(ui_browser.browser_type.name))
        context.set_default_timeout(WAIT_MS)
        page = pair_page(context, shell)
        errors = logged_errors(page)
        page.set_viewport_size({"width": width, "height": 800})
        panel = services_on(page)
        expect(row(panel, "ui/shell")).to_be_visible()
        expect(panel.locator("button:visible")).to_have_count(0)
        ui_width_check(page, width=width)
        assert policy_errors(errors) == [], errors
    finally:
        browser.close()


def test_with_the_phones_acts_off_no_row_offers_an_act_open_or_command(gw, phone):
    seen = reached(phone)
    panel = services_on(phone)
    for ident in (WEB, BACKUP, SLOTS, CACHE):
        expect(row(panel, ident)).to_be_visible()
    expect(panel.locator("button:visible")).to_have_count(0)
    expect(panel.locator("moxi-ui-row[toggles]")).to_have_count(0)
    expect(panel.locator('[data-part="panel"]')).to_have_count(0)
    expect(panel).not_to_contain_text(COMMAND)
    expect(panel.locator('[data-line="desk"]')).to_have_count(0)
    assert set(seen) <= REACHED, seen


def test_the_phone_cannot_read_the_log_route(gw, phone):
    shell, bridge, _ = gw
    acts_on(phone)
    seen = reached(phone)
    panel = services_on(phone)
    part = opened(panel, WEB, "web")
    expect(part.get_by_role("link", name="Open the full log")).to_have_count(0)
    expect(part.locator('[data-line="Log"]')).to_have_count(0)
    phone.goto(f"{ORIGIN}/m/services/log/web")
    expect(phone.get_by_text("The log is read at the desk.", exact=True)).to_be_visible()
    expect(phone.get_by_role("region", name="Log lines")).to_have_count(0)
    assert "/api/log" not in seen
    status, _, _ = bridge.pair(shell).request("GET", "/m/services/api/log?id=services%2Fweb&lines=5")
    assert status == 404


def test_his_daemons_foot_acts_go_through_the_sheet_and_stop_is_followed_to_its_end(gw, phone):
    shell, _, _ = gw
    acts_on(phone)
    stand_in = StandIn(phone, shell)
    seen = reached(phone)
    panel = services_on(phone)
    acts_shown(phone)
    for ident in (WEB, BACKUP, SLOTS, CACHE):
        expect(row(panel, ident).get_by_role("button", name=re.compile(r"^Open "))).to_have_count(1)
    expect(panel.locator('[data-action="add"]')).to_have_count(0)
    part = opened(panel, WEB, "web")
    expect(foot(part)).to_have_text(["Restart", "Stop", "Turn off"])
    # The command line reaches the phone only in the block a press with the person mark
    # approves (it has never been approved), never in the row's own lines.
    expect(part.locator('[data-part="approve"] [data-line="block"]')).to_contain_text(COMMAND)
    assert COMMAND not in outside_the_block(part)
    # Each act's sheet says what it does to which row; Cancel sends nothing.
    for label, path in (("Restart", "/api/restart"), ("Turn off", "/api/disable")):
        foot(part).filter(has_text=label).click()
        expect(sheet(phone).locator("p").first).to_have_text(f"{label} web.")
        assert stand_in.prepared[-1] == (path, {"id": WEB}), stand_in.prepared
        sheet(phone).get_by_role("button", name="Cancel").click()
        expect(sheet(phone)).to_have_count(0)
    foot(part).filter(has_text="Stop").click()
    expect(sheet(phone).locator("p").first).to_have_text("Stop web.")
    sheet(phone).get_by_role("button", name="Confirm").click()
    expect(row(panel, WEB)).to_have_attribute("data-cause", "stopped")
    assert stand_in.committed == [("/api/stop", {"id": WEB})], stand_in.committed
    assert set(seen) <= REACHED, seen


def test_his_timers_foot_acts_go_through_the_sheet_and_run_now_is_followed_to_its_end(gw, phone):
    shell, _, _ = gw
    acts_on(phone)
    stand_in = StandIn(phone, shell)
    panel = services_on(phone)
    part = opened(panel, BACKUP, "backup")
    expect(foot(part)).to_have_text(["Run now", "Turn off", "Run again", "Stop run"])
    for label, path, body in (("Run again", "/api/run", {"id": BACKUP, "restart": True}),
                              ("Stop run", "/api/stop", {"id": BACKUP}),
                              ("Turn off", "/api/disable", {"id": BACKUP})):
        foot(part).filter(has_text=label).click()
        expect(sheet(phone).locator("p").first).to_have_text(f"{label} backup.")
        assert stand_in.prepared[-1] == (path, body), stand_in.prepared
        sheet(phone).get_by_role("button", name="Cancel").click()
        expect(sheet(phone)).to_have_count(0)
    with phone.expect_response(lambda r: "/m/services/api/status?job=" in r.url
                               and r.json().get("state") != "running") as ended:
        foot(part).filter(has_text="Run now").click()
        sheet(phone).get_by_role("button", name="Confirm").click()
    assert ended.value.json()["state"] == "done", ended.value.json()
    assert stand_in.committed == [("/api/run", {"id": BACKUP})], stand_in.committed


def test_a_stopped_daemons_closed_row_offers_start_and_a_moxi_row_no_turn_on_or_remove(gw, phone):
    shell, _, _ = gw
    acts_on(phone)
    StandIn(phone, shell)
    panel = services_on(phone)
    # `paused`, stopped by hand: Start on its closed row.
    _phone_stop(phone, panel, PAUSED, "paused")
    expect(row(panel, PAUSED).locator('button[data-action="start"]')).to_have_text("Start")
    item = row(panel, CACHE)
    press(item.get_by_role("button", name=re.compile(r"^Open ")))
    part = item.locator('[data-part="opened"]')
    expect(foot(part)).to_have_text(["Restart", "Stop"])
    expect(part.locator('[data-action="enable"], [data-action="disable"], [data-action="remove"]')).to_have_count(0)
    expect(panel.locator('[data-action="remove"]')).to_have_count(0)


#: services' own alert timer, whose switch's setting carries a label.
ALERTS = "services/alerts"


def test_a_switchs_label_reaches_the_desk_and_not_the_phone(gw, phone):
    shell, _, _ = gw
    acts_on(phone)
    panel = services_on(phone)
    desk = get(shell, f"api/row?id={ALERTS}")
    assert desk["switch_label"] == "Alert on failing checks", desk
    name = desk["row"]["name"]
    with phone.expect_response(lambda r: "/m/services/api/row?" in r.url and r.status == 200) as read:
        part = opened(panel, ALERTS, name)
    assert read.value.json()["switch_label"] is None, read.value.json()
    switch = part.locator('[data-line="Switch"]')
    expect(switch.locator('[data-line="text"]')).to_have_text("off" if desk["row"]["flag"] is False else "on")
    expect(switch).not_to_contain_text("Alert on failing checks")
    expect(switch).to_contain_text("alerts.enabled")


def test_new_desk_words_do_not_change_the_phone_rows(gw, phone):
    shell, _, _ = gw
    acts_on(phone)
    panel = services_on(phone)
    desk = get(shell, f"api/row?id={RELAY}")["row"]
    assert [desk[key] for key in ("title", "purpose", "needed_by")] == [TITLE, PURPOSE, NEEDED_BY]
    expect(row(panel, RELAY).locator('[data-line="name"]')).to_have_text("forward")
    with phone.expect_response(lambda r: "/m/services/api/row?" in r.url and r.status == 200) as read:
        part = opened(panel, RELAY, "forward")
    sent = read.value.json()["row"]
    assert sent["name"] == desk["name"]
    assert [sent[key] for key in ("title", "purpose", "needed_by")] == [None, None, None]
    expect(part.locator('[data-line="For"], [data-line="Needs it"]')).to_have_count(0)

    desk_schedule = get(shell, "api/row?id=services/sweep")["adopted_schedule"]
    assert desk_schedule["text"] == RAW_SCHEDULE
    with phone.expect_response(lambda r: "/m/services/api/row?" in r.url and r.status == 200) as read:
        sweep = opened(panel, "services/sweep", "sweep")
    assert read.value.json()["adopted_schedule"]["text"] is None
    expect(sweep).not_to_contain_text("On schedule")
    expect(sweep).not_to_contain_text(RAW_SCHEDULE)
    expect(opened(panel, "services/archive", "archive")).not_to_contain_text("On schedule:")


@pytest.fixture(scope="module")
def words_shell(ui_shells, tmp_path_factory):
    site = words_site(tmp_path_factory.mktemp("unit-words"), {"installed": ["relay", "services", "ui"]})
    shell = ui_shells(site=[str(site)])
    moxi(shell, "config", "set", "moxi", "time.clock", "12-hour")
    moxi(shell, "config", "set", "moxi", "time.zone", "Pacific/Kiritimati")
    seed_timers(shell)
    return shell


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
@pytest.mark.parametrize("route", ["", "row/relay/forward", "row/archive", "row/sweep"])
def test_unit_words_at_the_desk(words_shell, ui_contexts, ui_render, route):
    desk = ui_contexts(words_shell).pages[0]
    desk.goto(f"/m/services/{route}")
    panel = desk.locator("#moxi-panel > moxi-services-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    timing = "On schedule: daily at 3:15 AM machine time"
    if route == "":
        expect(row(panel, RELAY).locator('[data-line="name"]')).to_have_text(TITLE)
        expect(row(panel, "relay/index").locator('[data-line="name"]')).to_have_text("index")
        find = panel.locator('input[data-action="find"]')
        for query in ("document relay", RELAY):
            find.fill(query)
            expect(panel.locator("moxi-ui-row.item")).to_have_count(1)
            expect(row(panel, RELAY)).to_be_visible()
        find.clear()
    elif route == "row/relay/forward":
        item = row(panel, RELAY)
        expect(item.get_by_role("button", name=f"Close {TITLE}", exact=True)).to_be_visible()
        expect(item.locator('[data-line="For"] [data-line="text"]')).to_have_text(PURPOSE)
        expect(item.locator('[data-line="Needs it"] [data-line="text"]')).to_have_text(NEEDED_BY)
        item.get_by_text("Details", exact=True).click()
        expect(item.locator('[data-line="Details"]')).to_contain_text(RELAY)
    elif route == "row/archive":
        item = row(panel, "services/archive")
        expect(item.get_by_text(timing, exact=True)).to_be_visible()
        expect(item.locator('[data-line="For"]')).to_contain_text("Archives incoming documents.")
        expect(item).not_to_contain_text("every 5 minutes")
    else:
        item = row(panel, "services/sweep")
        expect(item.locator("code").get_by_text(RAW_SCHEDULE, exact=True)).to_be_visible()
        expect(item.locator('[data-line="For"]')).to_have_count(0)
    ui_render(desk, module="services", route=route, fixed_text=True)


def test_adopt_panel_shows_the_typed_units_schedule(words_shell, ui_contexts, ui_clip_check):
    desk = ui_contexts(words_shell).pages[0]
    desk.goto("/m/services/adopt")
    panel = desk.locator("moxi-services-panel")
    unit = panel.get_by_label("Unit", exact=True)
    unit.fill("preview.timer")
    timing = panel.get_by_text("On schedule: daily at 3:15 AM machine time", exact=True)
    expect(timing).to_be_visible()
    ui_clip_check(desk, toggle_band=False)
    unit.fill("sweep.timer")
    expect(panel.locator("code").get_by_text(RAW_SCHEDULE, exact=True)).to_be_visible()
    expect(timing).to_have_count(0)
    unit.fill("absent.timer")
    expect(panel.get_by_text("Your system has no unit by that name.")).to_be_visible()
    expect(panel.get_by_text("On schedule:", exact=False)).to_have_count(0)


def _phone_stop(page, panel, ident: str, name: str) -> None:
    part = opened(panel, ident, name)
    press(foot(part).filter(has_text="Stop"))
    press(sheet(page).get_by_role("button", name="Confirm"))
    expect(row(panel, ident)).to_have_attribute("data-cause", "stopped")
    row(panel, ident).get_by_role("button", name=f"Close {name}", exact=True).click()


def test_the_slots_servers_stop_says_the_count_it_ends_and_sends_it(gw, phone):
    shell, _, base = gw
    slots_said(base, slots=THREE)
    acts_on(phone)
    stand_in = StandIn(phone, shell)
    seen = reached(phone)
    panel = services_on(phone)
    item = row(panel, SLOTS)
    press(item.get_by_role("button", name=re.compile(r"^Open ")))
    part = item.locator('[data-part="opened"]')
    press(foot(part).filter(has_text=re.compile(r"^Stop$")))
    lines = sheet(phone).locator("p")
    expect(lines.first).to_have_text("Stop the slots server and end 3 sessions?")
    expect(sheet(phone)).to_contain_text("Ends now: 3 sessions")
    expect(sheet(phone)).not_to_contain_text("kestrel-web")
    expect(sheet(phone)).to_contain_text("A working session is cut off mid-turn. This cannot be taken back.")
    assert stand_in.prepared[-1] == ("/api/stop", {"id": SLOTS, "ends": 3}), stand_in.prepared
    sheet(phone).get_by_role("button", name="Cancel").click()
    expect(sheet(phone)).to_have_count(0)
    # Read before the sheet, and drawn in the warning colour once read.
    expect(part.locator('[data-part="foot"] button[data-warn="true"]')).to_have_text(["Restart", "Stop"])
    assert "/api/ends" in seen and set(seen) <= REACHED, seen
    assert stand_in.committed == []


NO_MARK = ("This page was signed in from a run that isn't the operator's own terminal. "
           "Approving, declining and turning a timer on need a page opened with "
           "`moxi ui open` there.")
APPROVE_SHEET = "This approves what the row shows, as it is now, and turns nothing on."


def _row_read(page, ident: str, name: str, panel):
    """Opens `ident` and returns its own read as it came through the gateway."""
    with page.expect_response(lambda r: "/m/services/api/row?" in r.url and r.status == 200) as read:
        part = opened(panel, ident, name)
    expect(part.locator('[data-part="foot"]')).to_be_visible()
    return part, read.value.json()


def test_a_waiting_rows_block_comes_whole_through_the_gateway_with_the_mark_and_not_without(gw, phone):
    shell, _, base = gw
    acts_on(phone)
    stand_in = StandIn(phone, shell)
    seen = reached(phone)
    try:
        unmarked(base)
        assert acted(shell, "enable", NIGHTLY)["state"] == "refused"
        panel = services_on(phone)
        # Without the mark: nothing of the block, no Approve, and the page says why.
        part, value = _row_read(phone, NIGHTLY, "nightly", panel)
        assert value["approve"] == {"block": None, "code": None, "request": None, "digest": None,
                                    "why": "mark"}, value["approve"]
        assert value["row"]["approval"]["state"] == "waiting", value["row"]
        expect(part.locator('[data-line="note"]')).to_have_text(NO_MARK)
        expect(part.locator('[data-part="approve-acts"]')).to_have_count(0)
        expect(part).not_to_contain_text("nightly-run")
        press(row(panel, NIGHTLY).get_by_role("button", name="Close nightly", exact=True))
        # With it: the block whole, though the row's own command line stays redacted.
        unmarked(base, gone=False)
        desk = get(shell, f"api/row?id={NIGHTLY}")["approve"]
        part, value = _row_read(phone, NIGHTLY, "nightly", panel)
        assert value["approve"] == desk and desk["block"], (value["approve"], desk)
        assert any("/usr/bin/true nightly-run" in line for line in desk["block"]), desk
        assert value["row"]["argv"] is None, value["row"]
        expect(part.locator('[data-line="block"]')).to_have_text("\n".join(desk["block"]))
        buttons = part.locator('[data-part="approve-acts"] button')
        expect(buttons).to_have_text(["Approve", "Decline"])
        buttons.filter(has_text="Approve").click()
        expect(sheet(phone).locator("p").nth(0)).to_have_text("Approve nightly.")
        expect(sheet(phone).locator("p").nth(1)).to_have_text(APPROVE_SHEET)
        sheet(phone).get_by_role("button", name="Confirm").click()
        expect(row(panel, NIGHTLY)).to_have_attribute("data-approval", "approved")
        assert stand_in.committed == [("/api/approve", {"id": NIGHTLY, "request": desk["request"],
                                                        "digest": desk["digest"]})], stand_in.committed
        assert set(seen) <= REACHED, seen
    finally:
        unmarked(base, gone=False)


#: Adds a timer, off, whose command line carries `sys.argv[2]` characters past ASCII: too
#: wide to pass through `seed`'s one argument.
_WIDE = """\
import sys
from moxi_services import store

name, wide = sys.argv[1], int(sys.argv[2])
store.write(lambda conn: store.insert(conn, name=name, form="written", kind="timer",
                                      by="test", argv=["/usr/bin/true", "\\u00e9" * wide],
                                      every="1h", platform=sys.platform))
"""


def _sent(block: list[str]) -> int:
    """A block's length as the page server sends it: its JSON, escapes included."""
    return len(json.dumps(block, separators=(",", ":")))


def test_a_block_just_under_the_cap_comes_whole_through_the_gateway(gw):
    shell, bridge, _ = gw
    cap = pagehandlers.BLOCK_MAX
    try:
        python(shell, _WIDE, "wide0", "1000")
        probe = get(shell, "api/row?id=services/wide0")["approve"]["block"]
        # Each added character past ASCII adds six to the JSON; the names are of one length.
        wide = 1000 + (cap - _sent(probe)) // 6
        python(shell, _WIDE, "wide1", str(wide))
        desk = get(shell, "api/row?id=services/wide1")["approve"]
        assert desk["why"] is None and cap - 6 < _sent(desk["block"]) <= cap, desk["why"]
        phone = bridge.pair(shell)
        status, headers, raw = phone.request("GET", "/m/services/api/row?id=services/wide1")
        assert status == 200, (status, headers)
        value = json.loads(raw) if isinstance(raw, bytes) else raw
        assert value["approve"] == desk
        assert value["row"]["argv"] is None, value["row"]
    finally:
        forget(shell, "wide0", "wide1")
