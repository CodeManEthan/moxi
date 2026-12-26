"""Home's Sessions row on the phone, through a gateway-mode test shell reached by
`PhoneBridge`: the row the phone sees, opened with no click, with the count beside its
label, each session's where on its second line and no act, time or message; the names Home
is given for those sessions, which are the ones the row draws; the one launcher route the
phone reaches, which carries no message text; Home reading that route again every 30 s
while the page is shown, and when it is shown again; and Home's Launches and Queue rows,
which show nothing on the phone.

The shell runs the fake turns in turns' place and reads the real cache and sessions over
transcripts the tests write; its launches are slot launches whose process is this test's
own, as in `test_browser_home_running.py`. The first test opens no desk page and no stream,
so the phone's own reads start the page server's feed and its joiner.
"""

from __future__ import annotations

import sys
import uuid

import pytest
from moxi import harnesses
from moxi_dev.testing import wait_for
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import queue_store, store

pytest.importorskip("moxi_cache.api", reason="cache is not installed")
pytest.importorskip("moxi_sessions.api", reason="sessions is not installed")
# ui is the launcher's optional module: its test kit is taken only where it is installed.
WAIT_MS = pytest.importorskip("moxi_ui.testing", reason="ui is not installed").WAIT_MS
_phone = pytest.importorskip("moxi_ui.testing.phone", reason="ui is not installed")
PhoneBridge, gateway_shell, pair_page = _phone.PhoneBridge, _phone.gateway_shell, _phone.pair_page

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="a launch's process is read through the process table")]

ROUTE = "/api/running"
RUNNING = "/m/launcher" + ROUTE
ANSWER = "The login form is fixed."
#: Seconds within which the phone's first reads carry what a joiner pass read.
PASS_MS = 30_000
#: How often the phone's row reads the route again while it is shown (`running.ts`).
POLL_MS = 30_000
#: What reads the route on the phone's Home, each at that same pace: the row, and the
#: component that gives Home the launches' names (`launch-names.ts`).
READERS = 2


@pytest.fixture(scope="module")
def gw(tmp_path_factory):
    """A gateway-mode shell with the fake turns, the bridge to it, and the fake."""
    turns = kit.FakeTurns(tmp_path_factory.mktemp("fake-turns"))
    options = turns.options()
    shell = gateway_shell(tmp_path_factory.mktemp("gw"), options["site"], env=options["env"])
    bridge = PhoneBridge(shell.home, shell.gateway_port).start()
    try:
        yield shell, bridge, turns
    finally:
        bridge.stop()
        shell.stop()


@pytest.fixture
def phones(ui_browser):
    """`phones(bridge, **context_args)`: a fresh phone context through `bridge`, with any
    other context options given (a time arrangement's zone and locale); closed at the test's
    end. Chromium is launched per bridge, since its SPKI flag is a launch argument."""
    opened: list = []

    def open_phone(bridge: PhoneBridge, **context_args):
        browser = bridge.launch(ui_browser.browser_type)
        opened.append(browser)
        context = browser.new_context(**PhoneBridge.context_args(ui_browser.browser_type.name),
                                      **context_args)
        context.set_default_timeout(WAIT_MS)
        return context

    try:
        yield open_phone
    finally:
        for browser in opened:
            browser.close()


@pytest.fixture
def seeded(gw, tmp_path):
    """`seeded(name, waits=False, covered=False)`: a live launch with a transcript, as
    `test_browser_home_running.Launches.seed` makes one; every one is ended when the test
    ends, and the fake's script cleared."""
    shell, _, turns = gw
    ids: list[str] = []
    sessions: dict[str, dict] = {}

    def seed(name: str, *, waits: bool = False, covered: bool = False) -> str:
        request_id = f"{name}-{uuid.uuid4().hex[:8]}"
        config = tmp_path / request_id
        sid = kit.seed(shell, request_id, live=True, claimed=True, config_dir=config,
                       values={"name": name, **({"keep_warm": "on"} if covered else {})})
        kit.transcript(config, sid, answered=ANSWER)
        if covered:
            kit.timed(shell, sid)
        if waits:
            sessions[sid] = kit.waiting()
            turns.script(sessions=sessions)
        ids.append(request_id)
        return request_id

    try:
        yield seed
    finally:
        turns.script()
        kit.end(shell, *ids)


def _home(page):
    return page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")


def _entry(page):
    return _home(page).locator(".entry[data-row='launcher.running']")


def _session(page, request_id: str):
    return _entry(page).locator(f"moxi-launcher-running moxi-ui-row[data-request='{request_id}']")


def _cold_at(shell, request_id: str) -> str:
    """When the session of `request_id` goes cold, as the desk's running route says it once
    a joiner pass has read it."""
    desk = kit.session(shell)
    found: list = []

    def read() -> bool:
        found[:] = [entry for entry in desk.get(RUNNING)[1]["sessions"]
                    if entry["request_id"] == request_id and (entry.get("cache") or {}).get("until")]
        return bool(found)

    wait_for(read, PASS_MS / 1000, interval=0.2, what=f"the cache's until for {request_id}")
    return found[0]["cache"]["until"]


def test_the_phone_alone_shows_the_row_open_with_the_count_by_its_label_and_where_on_line_two(
        gw, phones, seeded, ui_times):
    shell, bridge, _ = gw
    ui_times.apply(shell)
    loud = seeded("planner", waits=True)
    kept = seeded("reviewer", waits=True, covered=True)
    page = pair_page(phones(bridge, **ui_times.context_args), shell)

    line = _entry(page).locator(".row")
    expect(line.locator(".label")).to_have_text("Sessions")
    expect(line.locator(".time")).to_have_text("2 running")
    expect(line.locator(".fact")).to_have_text("")
    # Open with no click, and nothing to close it with.
    expect(line).to_have_count(1)
    expect(_entry(page).get_by_role("button")).to_have_count(0)

    # The phone's reads alone start the feed and its joiner: the loud session is the third
    # case, heavy, and the covered one says only that it is kept warm. A read can land while
    # the joiner's pass for these launches runs, and then the page has the pass's facts at
    # its next read, a poll after that read. The pass has ended by the time the desk has the
    # cache's until, so the page's wait for the fact runs a poll and its own wait from then.
    row = _session(page, loud)
    cold = kit.clock_text(_cold_at(shell, loud), ui_times)
    expect(row.locator(".fact.strong")).to_have_text(f"goes cold at {cold}, est.",
                                                     timeout=POLL_MS + WAIT_MS)
    expect(row.locator(".lead.strong")).to_have_text("waiting on 1 subagent")
    expect(row.locator(".name")).to_have_text("planner")
    expect(row.locator(".rest")).to_have_text("opus · slot 3 · page")
    # Each session is led by its harness's mark, named as the gateway sends the harness.
    shown = harnesses.display_name("claude", env=shell.env)
    expect(_entry(page).get_by_role("img", name=f"{shown} · opus")).to_have_count(2)
    other = _session(page, kept)
    expect(other.locator(".fact")).to_have_text("kept warm", timeout=PASS_MS)
    expect(other.locator(".strong")).to_have_count(0)
    expect(other.locator(".rest")).to_have_text("opus · slot 3 · page")
    # The loud one comes first.
    rows = _entry(page).locator("moxi-ui-row")
    assert rows.evaluate_all("rows => rows.map((row) => row.dataset.request)") == [loud, kept]

    # No act, no time and no message.
    for found in (row, other):
        expect(found.locator("[slot='acts']")).to_have_count(0)
        expect(found.locator(".time")).to_have_count(0)
        expect(found.locator(".where")).to_have_count(0)
        expect(found.locator(".you")).to_have_count(0)
    expect(_entry(page).get_by_role("link", name="Open")).to_have_count(0)
    expect(page.get_by_text(ANSWER)).to_have_count(0)
    expect(_entry(page).get_by_role("link", name="All sessions (2)")).to_be_visible()
    ui_times.check(_entry(page))


def test_the_running_route_answers_the_phone_without_the_message_and_the_stream_does_not(
        gw, seeded):
    shell, bridge, _ = gw
    request_id = seeded("planner")
    desk = kit.session(shell)
    found: list = []

    def said() -> bool:
        found[:] = [desk.get(RUNNING)]
        return any(entry["request_id"] == request_id and entry["activity"]
                   for entry in found[0][1]["sessions"])

    wait_for(said, PASS_MS / 1000, interval=0.2, what=lambda: f"the desk's answer; last {found}")
    phone = bridge.pair(shell)
    status, data = phone.get(RUNNING)
    assert status == 200, (status, data)
    (entry,) = [entry for entry in data["sessions"] if entry["request_id"] == request_id]
    assert entry["activity"]["text"] is None and entry["activity"]["by"] == "agent"
    assert entry["activity"]["at"] and entry["name"] == "planner"
    assert entry["has_recorded_name"] is True
    assert entry["harness_name"] == harnesses.display_name("claude", env=shell.env)
    assert entry["where"] == {"target": "slot", "slot": "3", "project_key": None,
                              "folder": "page"}
    assert entry["cache"]["state"] == "warm" and entry["started_at"]
    (on_desk,) = [e for e in found[0][1]["sessions"] if e["request_id"] == request_id]
    assert on_desk["activity"]["text"] == ANSWER

    status, _ = phone.get("/m/launcher/api/events?topics=running")
    assert status in (403, 404), status
    # The shell holds the topic's value for the desk; the phone's push stream opens, and
    # what it gets for the launcher is that the topic is not the phone's, never a value.
    kit.published(shell, "running", lambda data: data["count"] >= 1)
    with phone.stream("/m/ui/api/push?topics=launcher.running") as events:
        assert events.status == 200, events.status
        assert events.until(lambda name, data: True) == (
            "moxi.state", {"module": "launcher", "state": "down",
                           "detail": "not exported: running"})


#: Counts each fetch of the launcher's running route and records when it started.
_COUNT_READS = """(() => {
  const real = window.fetch;
  window.__runningReads = 0;
  window.__lastRunningReadMs = 0;
  window.fetch = function (target, init) {
    if (String(target).endsWith("/m/launcher/api/running")) {
      window.__runningReads += 1;
      window.__lastRunningReadMs = performance.now();
    }
    return real.call(this, target, init);
  };
})()"""


def _reads(page) -> int:
    return page.evaluate("() => window.__runningReads")


def _reach(page, reads: int) -> None:
    """Wait until the page has made `reads` fetches of the route: a component asked while
    its last read is still out makes the next once that one is in."""
    wait_for(lambda: _reads(page) == reads, WAIT_MS / 1000, interval=0.05,
             what=lambda: f"{reads} reads of the route; made {_reads(page)}")


def _seen(page, *, visible: bool) -> None:
    """The document reads as shown or hidden, and says so as a browser does."""
    page.evaluate("""(visible) => {
      Object.defineProperty(document, "visibilityState",
                            {configurable: true, get: () => (visible ? "visible" : "hidden")});
      document.dispatchEvent(new Event("visibilitychange"));
    }""", visible)


def test_on_the_phone_home_has_the_names_the_row_draws_and_no_others(gw, phones, seeded):
    shell, bridge, _ = gw
    request_id = seeded("planner")
    seeded("20261201-1614-hd-draft")
    with kit.launch_log(shell) as conn:
        store.set_title(conn, request_id, "Review release notes")
    page = pair_page(phones(bridge), shell)
    row = _entry(page).locator("moxi-launcher-running")
    expect(row.locator("moxi-ui-row")).to_have_count(2)

    def names() -> list[str]:
        return sorted(row.evaluate("(el) => Object.values(el.facts ?? {}).map((fact) => fact.name)"))

    wait_for(lambda: len(names()) == 2, WAIT_MS / 1000, interval=0.1,
             what=lambda: f"the names Home was given; last {names()}")
    drawn = row.locator("moxi-ui-row").evaluate_all("rows => rows.map((one) => one.getAttribute('name'))")
    assert names() == sorted(drawn) == ["Review release notes", "hd-draft"]


@pytest.mark.parametrize("first", ["row", "facts"])
def test_the_phone_row_keeps_its_launch_name_when_a_resume_reaches_one_reader_first(gw, phones, first):
    shell, bridge, _ = gw
    context = phones(bridge)
    kit.split_running(context, "running")
    page = pair_page(context, shell)
    running = _entry(page).locator("moxi-launcher-running")
    kit.expect_handed_name(running, "planner")
    expect(_session(page, "planner").locator(".name")).to_have_text("planner")

    _seen(page, visible=False)
    page.evaluate("first => window.runningSnapshots[first] = 'reviewer'", first)
    _seen(page, visible=True)
    row, fact = ("reviewer", "planner") if first == "row" else ("planner", "reviewer")
    kit.expect_handed_name(running, fact)
    expect(_session(page, row).locator(".name")).to_have_text(row)


def test_on_the_phone_home_reads_again_every_30_s_while_shown_and_when_shown_again(
        gw, phones, seeded):
    shell, bridge, _ = gw
    seeded("planner")
    context = phones(bridge)
    context.clock.install()
    context.add_init_script(script=_COUNT_READS)
    page = pair_page(context, shell)
    expect(_entry(page).locator(".row .time")).to_have_text("1 running")
    # The count comes from the row's read. Wait for the facts reader to supply the name
    # too, then let the read count settle: Home can reconnect the row during startup.
    running = _entry(page).locator("moxi-launcher-running")
    page.wait_for_function("el => Object.values(el.facts ?? {}).some(f => f.name === 'planner')",
                           arg=running.element_handle(), timeout=WAIT_MS)
    first = page.wait_for_function("""(readers) =>
      window.__runningReads >= readers && performance.now() - window.__lastRunningReadMs >= 500
        ? window.__runningReads : false
    """, arg=READERS, timeout=WAIT_MS).json_value()

    # The timers run as the clock moves on: one read each 30 s after they were placed, none
    # before. The clock also runs on its own, a little since then.
    page.clock.fast_forward("00:25")
    assert _reads(page) == first
    page.clock.fast_forward("00:06")
    _reach(page, first + READERS)

    # Hidden, the page reads nothing however long it waits.
    _seen(page, visible=False)
    page.clock.fast_forward("02:00")
    assert _reads(page) == first + READERS

    # Shown again, it reads at once, and every 30 s from then on.
    _seen(page, visible=True)
    _reach(page, first + 2 * READERS)
    page.clock.fast_forward("00:30")
    _reach(page, first + 3 * READERS)


def test_the_phone_shows_no_launches_row_and_never_asks_for_the_launch_log(gw, phones, seeded):
    shell, bridge, _ = gw
    seeded("planner")
    context = phones(bridge)
    asked: list[str] = []
    context.on("request", lambda request: asked.append(request.url))
    page = pair_page(context, shell)
    expect(_entry(page).locator(".row .time")).to_have_text("1 running")
    # The Launches row is placed on the phone's Home too, and reports nothing there: the
    # launch log is a route the gateway doesn't reach.
    launches = _home(page).locator(".entry[data-row='launcher.launches']")
    expect(launches).to_be_attached()
    expect(launches).to_be_hidden()
    expect(launches.locator(".row")).to_have_count(0)
    assert not [url for url in asked if "/api/launches" in url or "/api/state" in url or "/api/sessions" in url], asked


#: Keeps in the page what Home's Queue row reports, in order.
_KEEP_QUEUE_REPORTS = """(() => {
  window.__queueReports = [];
  window.addEventListener("moxi-home-row", (event) => {
    if (event.composedPath()[0].localName === "moxi-launcher-queue-row") {
      window.__queueReports.push(event.detail);
    }
  }, true);
})()"""


def test_the_phone_shows_no_queue_row_and_never_asks_for_the_queue(gw, phones, seeded, tmp_path):
    shell, bridge, _ = gw
    seeded("planner")
    with kit.launch_log(shell) as conn:
        job = queue_store.add(
            conn, job_id=f"phone-{uuid.uuid4().hex[:8]}", by="ann", work="build",
            harness="claude", chain="c-phone", notify="lead", cwd=str(tmp_path),
            brief="Waits while the phone looks.",
            settings={"harness": ["claude"], "cwd": str(tmp_path)},
        )
    # The queue has a job the desk's row would count.
    status, queue = kit.session(shell).get("/m/launcher/api/queue")
    assert status == 200, (status, queue)
    assert job.job_id in [entry["job_id"] for entry in queue["jobs"]], queue

    context = phones(bridge)
    context.add_init_script(script=_KEEP_QUEUE_REPORTS)
    asked: list[str] = []
    context.on("request", lambda request: asked.append(request.url))
    page = pair_page(context, shell)
    expect(_entry(page).locator(".row .time")).to_have_text("1 running")
    # The Queue row is placed on the phone's Home too, and says there that it has nothing
    # to show: the queue is a route the gateway doesn't reach.
    row = _home(page).locator(".entry[data-row='launcher.queue-row']")
    expect(row.locator("moxi-launcher-queue-row")).to_be_attached()
    page.wait_for_function("() => window.__queueReports.length > 0")
    expect(row).to_be_hidden()
    expect(row.locator(".row")).to_have_count(0)
    reports = page.evaluate("() => window.__queueReports")
    assert all(report is None for report in reports), reports
    assert not [url for url in asked if "/api/queue" in url], asked
