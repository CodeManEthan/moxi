"""Open requests on the Sessions list, running column and picker."""

import json
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import expect

from test_browser_acp import (
    _DROP_TURNS,
    _SEND_SESSIONS,
    TurnsRoutes,
    interaction,
    open_phone_session,
    through_gateway_without_acts,
)
from test_browser_list import sid
from test_browser_switcher import Switch, full_shell, has, open_session, switcher, two_running  # noqa: F401
from test_browser_thread import DESK, PANEL

pytestmark = [
    pytest.mark.browser,
    pytest.mark.timeout(180, method="thread"),
    pytest.mark.skipif(not all(has(name) for name in ("launcher", "turns")), reason="needs launcher and turns"),
]

settled = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").settled
_SEND_INTERACTIONS = _SEND_SESSIONS.replace("turns.sessions", "turns.interactions").replace(
    "sendTurnsSessions", "sendTurnsInteractions")
_LONG = "p" * 80
_PHONE = {"width": 390, "height": 844}
_COMMAND = 'echo "<img src=x>"\n' + "x" * 7950 + "\nprintf done"
_RENDER_COMMAND = ("git diff --stat -- packages/server/src/routes.ts packages/server/src/queries.ts "
                   "packages/server/src/streams.ts packages/server/tests/routes.test.ts "
                   "packages/server/tests/queries.test.ts packages/server/tests/streams.test.ts")


def request_for(key, title, at, session=sid(2)):
    ask = interaction("permission", key)
    return {**ask, "session_id": session, "title": "Run a command", "opened_at": at,
            "detail": {**ask["detail"], "title": title}}


class Requests(Switch):
    def __init__(self, page, requests):
        super().__init__(page)
        two_running(self)
        self.page = page
        self.requests = requests
        self.status = 200
        self.held_reads = []
        self.hold_reads = False
        page.add_init_script(f"{_DROP_TURNS};({_SEND_INTERACTIONS})(null);")
        page.route("**/m/turns/api/interactions", self._interactions)
        page.route("**/m/turns/api/answer", self._answer)

    def _interactions(self, route):
        snapshot = {"interactions": self.requests or []}
        if self.hold_reads:
            self.held_reads.append((route, snapshot))
        else:
            route.fulfill(status=self.status, json=snapshot)

    def _answer(self, route):
        key = route.request.post_data_json["interaction"]
        self.requests = [one for one in self.requests if one["interaction"] != key]
        route.fulfill(json={"taken": True})

    def publish(self):
        self.page.evaluate("value => window.sendTurnsInteractions(value)", self.requests)


def window_request(key, title, at, *, command):
    ask = request_for(key, title, at)
    return {**ask, "session_key": "claude-b", "options": [],
            "detail": {**ask["detail"], "rawInput": command}}


class WindowRequests(Requests):
    def __init__(self, page, request):
        acp = {**request_for("acp", "Run the tests", request["opened_at"] + 1, session=sid(1)),
               "session_key": "claude-a"}
        super().__init__(page, [acp])
        self.live[0]["asks"] = ["acp"]
        self.live[1]["asks"] = [request["interaction"]]
        self.window = request
        self.asks_status = 200
        self.hold_asks = False
        self.held_asks = []
        page.add_init_script(f"({_SEND_SESSIONS})(null);")
        page.route("**/m/turns/api/asks", self._asks)

    def _asks(self, route):
        snapshot = {"asks": [*self.requests, *([self.window] if self.window else [])]}
        if self.hold_asks:
            self.held_asks.append((route, snapshot))
        else:
            route.fulfill(status=self.asks_status, json=snapshot)

    def publish_window(self, request):
        self.window = request
        self.live[1]["asks"] = [] if request is None else [request["interaction"]]
        self.publish_sessions()

    def publish_sessions(self):
        self.page.evaluate("value => window.sendTurnsSessions({listed: true, sessions: value})", self.live)


#: Gives each topic of `values` its value as the first event of every push stream that asks
#: for it. The stand-ins drop these topics from the shell's stream, and the kit's page root
#: counts a subscription as a read out until its first value comes.
_FIRST_VALUES = r"""(values) => {
  const fetched = window.fetch.bind(window);
  const encoder = new TextEncoder();
  window.fetch = async (input, init) => {
    const answer = await fetched(input, init);
    const url = new URL(typeof input === "string" ? input : input.url, location.href);
    if (url.pathname !== "/m/ui/api/push" || answer.body === null) return answer;
    const asked = (url.searchParams.get("topics") ?? "").split(",");
    const body = answer.body.pipeThrough(new TransformStream({
      start(out) {
        for (const topic of asked) {
          if (Object.hasOwn(values, topic)) {
            out.enqueue(encoder.encode(`event: ${topic}\ndata: ${JSON.stringify(values[topic])}\n\n`));
          }
        }
      },
    }));
    return new Response(body, { status: answer.status, statusText: answer.statusText, headers: answer.headers });
  };
}"""


class _Kept:
    """A route in place of Playwright's, keeping the JSON a stand-in answers with."""

    def __init__(self):
        self.value = None

    def fulfill(self, **answer):
        self.value = answer["json"] if "json" in answer else json.loads(answer["body"])


def _answer_of(stub_route):
    kept = _Kept()
    stub_route(kept)
    return kept.value


def first_values(stubs):
    """The init script that gives the topics `stubs` drop their first value: what the
    stand-ins' routes answer, so the page draws what it drew from its reads."""
    values = {
        "comms.roster": _answer_of(stubs._roster),
        "launcher.running": _answer_of(stubs._running),
        "turns.chat": [],
        "turns.interactions": _answer_of(stubs._interactions),
        "turns.sessions": _answer_of(stubs._live),
    }
    return f"({_FIRST_VALUES})({json.dumps(values)})"


def running(page):
    return page.locator(PANEL).locator('[data-group="running"] moxi-ui-row')


def picker(page):
    return page.locator(PANEL).locator('[data-part="picker"]')


def clock(at, ui_times):
    moment = datetime.fromtimestamp(at, ZoneInfo(ui_times.zone))
    if ui_times.clock == "24-hour":
        return moment.strftime("%H:%M")
    return f"{moment.hour % 12 or 12}:{moment.minute:02} {'AM' if moment.hour < 12 else 'PM'}"


@pytest.mark.parametrize("stale_open", [False, True], ids=["after-open", "after-close"])
def test_topic_wins_over_a_held_initial_interactions_read(full_shell, ui_contexts, ui_times, stale_open):
    page = ui_times.context(full_shell, viewport=DESK).pages[0]
    ask = request_for("p1", "Verify the release", int(time.time()) - 61)
    stubs = Requests(page, [ask] if stale_open else [])
    stubs.hold_reads = True
    with page.expect_request("**/m/turns/api/interactions"):
        page.goto("/m/sessions/")
    waiting = page.locator(PANEL).locator("moxi-sessions-waiting")
    card = waiting.get_by_role("article", name="Verify the release")
    expect(running(page).first).to_have_attribute("name", "builder-1")
    stubs.requests = [ask]
    stubs.publish()
    expect(card).to_be_visible()
    expect(running(page).first).to_have_attribute("name", "kestrel")
    if stale_open:
        stubs.requests = []
        stubs.publish()
        expect(card).to_have_count(0)
        expect(running(page).first).to_have_attribute("name", "builder-1")

    stubs.hold_reads = False
    for route, snapshot in stubs.held_reads:
        route.fulfill(json=snapshot)
    expect(page.locator("#moxi-panel[data-reading]")).to_have_count(0)
    if stale_open:
        expect(card).to_have_count(0)
    else:
        expect(card).to_be_visible()
    expect(running(page).first).to_have_attribute("name", "builder-1" if stale_open else "kestrel")
    assert len(stubs.held_reads) == 1


def test_the_open_picker_marks_an_unselected_waiting_session(full_shell, ui_contexts, ui_times):
    page = ui_times.context(full_shell, viewport=_PHONE).pages[0]
    opened = int(time.time()) - 61
    Requests(page, [request_for("p1", "Verify the release", opened)])
    open_session(page, sid(1), _PHONE)
    pick = picker(page)
    trigger = pick.get_by_text(re.compile(r"^Session.*builder-1"))
    trigger.press("Enter", timeout=5000)
    option = pick.get_by_role("link", name=re.compile("^kestrel"))
    expect(option).to_be_visible()
    expect(option).not_to_have_attribute("aria-current", "page")
    expect(option.locator('moxi-ui-mark[state="yours"]')).to_be_visible()
    expect(option.get_by_text("waiting on you")).to_have_css("font-weight", "600")
    expect(option.get_by_text(f"asks: Verify the release · since {clock(opened, ui_times)}")).to_be_visible()
    option.press("Escape")
    expect(option).to_be_hidden()
    expect(trigger).to_be_focused()


def test_an_open_request_leads_the_list_column_and_picker_until_answered(full_shell, ui_contexts, ui_times):
    page = ui_times.context(full_shell, viewport=DESK).pages[0]
    opened = int(time.time()) - 61
    ask = request_for("p1", "Verify the release", opened)
    stubs = Requests(page, [])
    asks_reads = []
    page.on("request", lambda request: asks_reads.append(request.url)
            if request.url.endswith("/m/turns/api/asks") else None)
    page.route("**/m/turns/api/asks", lambda route: route.fulfill(status=404))
    page.goto("/m/sessions/")
    rows = running(page)
    expect(rows.first).to_have_attribute("name", "builder-1")
    stubs.requests = [ask]
    stubs.publish()
    expect(rows.first).to_have_attribute("name", "kestrel")
    expect(rows.first.locator('moxi-ui-mark[state="yours"]')).to_be_visible()
    when = clock(opened, ui_times)
    detail = f"asks: Verify the release · since {when}"
    expect(rows.first.get_by_text(re.compile(rf"^asks: Verify the release · since (?:yesterday )?{when}$"))).to_be_visible()

    open_session(page, sid(2))
    column = switcher(page).get_by_role("listitem")
    expect(column.first.get_by_text(detail)).to_be_visible()
    expect(column.first.locator('moxi-ui-mark[state="yours"]')).to_be_visible()
    page.set_viewport_size(_PHONE)
    pick = picker(page)
    trigger = pick.get_by_text(re.compile(r"^Session.*kestrel"))
    expect(pick.locator(':scope > [data-line="ask"]').get_by_text(detail, exact=True)).to_be_visible()
    trigger.click()
    choices = pick.get_by_role("link")
    expect(choices.first).to_have_attribute("aria-current", "page")
    expect(choices.first.get_by_text(detail, exact=True)).to_be_visible()
    trigger.press("Escape")

    waiting = page.locator(PANEL).locator("moxi-sessions-waiting")
    with page.expect_response("**/m/turns/api/answer"):
        waiting.get_by_role("button", name="Allow once").click()
    assert stubs.requests == []
    stubs.publish()
    expect(waiting.get_by_role("heading", name="Waiting on you")).to_have_count(0)
    expect(pick.get_by_text(detail, exact=True)).to_have_count(0)
    trigger.click()
    expect(choices.first).to_contain_text("builder-1")
    expect(choices.nth(1)).to_have_attribute("aria-current", "page")
    expect(switcher(page).locator('moxi-ui-mark[state="yours"]')).to_have_count(0)
    ui_times.check(page)
    page.goto("/m/sessions/")
    expect(rows.first).to_have_attribute("name", "builder-1")
    expect(rows.locator('moxi-ui-mark[state="yours"]')).to_have_count(0)
    assert not asks_reads


def test_a_window_request_is_replaced_and_then_cleared_across_sessions_views(full_shell, ui_contexts, ui_width_check):
    page = ui_contexts(full_shell, viewport=DESK).pages[0]
    opened = int(time.time()) - 61
    first = window_request("first", "Inspect the release", opened, command=_COMMAND)
    second = window_request("second", "Publish the notes", opened + 5, command="git status")
    stubs = WindowRequests(page, first)
    page.goto("/m/sessions/")
    waiting = page.get_by_role("region", name="Waiting on you")
    card = waiting.get_by_role("article", name="Inspect the release")
    expect(running(page).first.get_by_text(re.compile("^asks: Inspect the release"))).to_be_visible()
    expect(card.locator("pre")).to_have_js_property("textContent", _COMMAND)
    expect(card.locator("img")).to_have_count(0)
    expect(card.get_by_text("Answer it in its window · slot 3 · atlas", exact=True)).to_be_visible()
    expect(card.get_by_role("button")).to_have_count(0)
    expect(waiting.get_by_role("article", name="Run the tests").get_by_role("button", name="Allow once")).to_be_visible()
    ui_width_check(page, width=_PHONE["width"])

    open_session(page, sid(2))
    column = switcher(page).get_by_role("listitem")
    expect(column.first.get_by_text(re.compile("^asks: Inspect the release"))).to_be_visible()
    expect(card.locator("pre")).to_have_js_property("textContent", _COMMAND)
    expect(page.locator("#moxi-panel[data-reading]")).to_have_count(0)

    stubs.hold_asks = True
    with page.expect_request("**/m/turns/api/asks"):
        stubs.publish_window(second)
    kestrel = column.filter(has_text="kestrel")
    expect(kestrel.locator('[data-line="ask"]')).to_have_text("waiting on you")
    expect(card).to_have_count(0)
    replacement = waiting.get_by_role("article", name="Publish the notes")
    expect(replacement).to_have_count(0)
    route, snapshot = stubs.held_asks.pop()
    route.fulfill(json=snapshot)
    expect(replacement.locator("pre")).to_have_text("git status")
    expect(kestrel.get_by_text(re.compile("^asks: Publish the notes"))).to_be_visible()

    stubs.hold_asks = False
    page.get_by_role("link", name="Sessions", exact=True).last.click()
    expect(running(page).get_by_text(re.compile("^asks: Publish the notes"))).to_be_visible()
    third = window_request("third", "Check the status", opened + 10, command="git diff")
    stubs.hold_asks = True
    with page.expect_request("**/m/turns/api/asks"):
        stubs.publish_window(third)
    expect(replacement).to_have_count(0)
    stubs.publish_window(None)
    expect(running(page).filter(has_text="kestrel").get_by_text("waiting on you")).to_have_count(0)
    route, snapshot = stubs.held_asks.pop()
    stubs.hold_asks = False
    route.fulfill(json=snapshot)
    expect(page.locator("#moxi-panel[data-reading]")).to_have_count(0)
    expect(waiting.get_by_role("article", name="Check the status")).to_have_count(0)
    expect(waiting.get_by_role("article", name="Run the tests").get_by_role("button", name="Allow once")).to_be_visible()


@pytest.mark.parametrize("status", [404, 503])
@pytest.mark.parametrize("kind", ["permission", "question"])
def test_listed_acp_controls_survive_a_failed_asks_read(full_shell, ui_contexts, kind, status):
    page = ui_contexts(full_shell, viewport=DESK).pages[0]
    opened = int(time.time()) - 61
    stubs = WindowRequests(page, window_request("first", "Inspect the release", opened, command="git status"))
    acp = {**interaction(kind, "acp"), "session_id": sid(1), "session_key": "claude-a"}
    stubs.requests = [acp]
    stubs.asks_status = status
    with page.expect_response("**/m/turns/api/asks") as failed:
        page.goto("/m/sessions/")
    assert failed.value.status == status
    waiting = page.get_by_role("region", name="Waiting on you")
    card = waiting.get_by_role("article", name=acp["detail"]["title"])
    control = card.get_by_role("button", name="Allow once") if kind == "permission" else card.get_by_label("Summary")
    expect(control).to_be_visible()
    expect(waiting.get_by_role("article", name="Inspect the release")).to_have_count(0)

    for ids in (["replacement"], []):
        stubs.live[0]["asks"] = ids
        stubs.publish_sessions()
        expect(control).to_have_count(0)
        if ids:
            stubs.live[0]["asks"] = ["acp"]
            stubs.publish_sessions()
            expect(control).to_be_visible()


def test_a_still_listed_ask_keeps_its_waiting_mark_when_details_fail(full_shell, ui_contexts):
    page = ui_contexts(full_shell, viewport=DESK).pages[0]
    now = int(time.time())
    page.clock.set_fixed_time(now)
    stubs = WindowRequests(page, window_request("first", "Inspect the release", now - 10, command="git status"))
    page.goto("/m/sessions/")
    row = running(page).filter(has_text="kestrel")
    mark = row.locator('moxi-ui-mark[state="yours"]')
    card = page.get_by_role("article", name="Inspect the release")
    expect(mark).to_be_visible()
    expect(card).to_be_visible()

    page.clock.set_fixed_time(now + 0.2)
    stubs.asks_status = 503
    stubs.live[1]["asks"].append("second")
    with page.expect_response("**/m/turns/api/asks") as failed:
        stubs.publish_sessions()
    assert failed.value.status == 503
    expect(card).to_have_count(0)
    expect(mark).to_be_visible()
    expect(row.get_by_text("asks: Inspect the release", exact=False)).to_have_count(0)


def test_asks_with_the_same_harness_and_session_id_have_no_row_link_or_place(full_shell, ui_contexts):
    page = ui_contexts(full_shell, viewport=DESK).pages[0]
    opened = int(time.time()) - 61
    first = window_request("first", "Inspect the release", opened, command="git status")
    second = window_request("first", "Publish the notes", opened + 1, command="git diff")
    stubs = WindowRequests(page, first)
    stubs.live.append({**stubs.live[1], "key": "other-endpoint"})
    stubs.requests.append({**second, "session_key": "other-endpoint"})
    page.goto("/m/sessions/")
    waiting = page.get_by_role("region", name="Waiting on you")
    for title, command in (("Inspect the release", "git status"), ("Publish the notes", "git diff")):
        card = waiting.get_by_role("article", name=title)
        expect(card.locator("pre")).to_have_text(command)
        expect(card.get_by_text("Answer it in its window", exact=True)).to_be_visible()
    expect(waiting.get_by_role("link", name=sid(2), exact=True)).to_have_count(0)
    expect(running(page).filter(has_text="kestrel").locator('moxi-ui-mark[state="yours"]')).to_have_count(0)


@pytest.mark.parametrize("thread", [False, True], ids=["list", "thread"])
def test_the_desk_uses_one_sessions_read_after_an_unreadable_topic(full_shell, ui_contexts, thread):
    page = ui_contexts(full_shell, viewport=DESK).pages[0]
    opened = int(time.time()) - 61
    first = window_request("first", "Inspect the release", opened, command="git status")
    stubs = WindowRequests(page, first)
    stubs.live[0]["asks"] = []
    # A thread with a comms name places the send block, which makes its own Turns read.
    stubs.names.clear()
    reads = []
    page.on("request", lambda request: reads.append(request.url)
            if request.url.endswith("/m/turns/api/sessions") else None)
    if thread:
        open_session(page, sid(2))
        rows = switcher(page).get_by_role("listitem")
    else:
        page.goto("/m/sessions/")
        rows = running(page)
    row = rows.filter(has_text="kestrel")
    busy = rows.filter(has_text="builder-1").get_by_text("1 subagent busy", exact=False)
    expect(row.get_by_text("asks: Inspect the release", exact=False)).to_be_visible()
    expect(busy).to_be_visible()
    expect(page.locator("#moxi-panel[data-reading]")).to_have_count(0)
    assert len(reads) == 1

    stubs.window = window_request("second", "Publish the notes", opened + 1, command="git diff")
    stubs.live[1]["asks"] = ["second"]
    stubs.live[0]["facts"]["turn_open"] = False
    stubs.live[0]["agents"]["entries"] = []
    page.evaluate("() => window.sendTurnsSessions({sessions: null})")
    expect(row.get_by_text("asks: Publish the notes", exact=False)).to_be_visible()
    expect(page.get_by_role("article", name="Publish the notes")).to_be_visible()
    expect(busy).to_have_count(0)
    assert len(reads) == 2


def test_the_phone_never_reads_window_requests(full_shell, ui_contexts):
    page = ui_contexts(full_shell, service_workers="block", viewport=_PHONE).pages[0]
    page.add_init_script("if (navigator.serviceWorker) navigator.serviceWorker.register = () => Promise.resolve();")
    through_gateway_without_acts(page)
    TurnsRoutes(page)
    asks_reads = []
    page.on("request", lambda request: asks_reads.append(request.url)
            if request.url.endswith("/m/turns/api/asks") else None)
    page.add_init_script(f'({_SEND_SESSIONS})({{listed: true, sessions: [{{'
                         f'key: "claude-a", harness: "claude", session_id: "{sid(1)}", capabilities: [], '
                         'asks: ["window-1"]}]});')
    panel = open_phone_session(page)
    expect(panel.get_by_role("region", name="Waiting on you").get_by_role("article", name="Run a command")).to_be_visible()
    expect(page.locator("#moxi-panel[data-reading]")).to_have_count(0)
    expect(panel.get_by_text("Answer it in its window")).to_have_count(0)
    assert not asks_reads


def test_the_section_shows_young_requests_at_once_and_the_row_waits(full_shell, ui_contexts, ui_times):
    page = ui_times.context(full_shell, viewport=DESK).pages[0]
    opened = int(time.time())
    page.clock.set_fixed_time(opened)
    stubs = Requests(page, [request_for("p1", "Release the lock", opened)])
    page.goto("/m/sessions/")
    waiting = page.locator(PANEL).locator("moxi-sessions-waiting")
    expect(waiting.get_by_role("button", name="Allow once")).to_be_visible()
    expect(running(page).first).to_have_attribute("name", "builder-1")
    expect(running(page).locator('moxi-ui-mark[state="yours"]')).to_have_count(0)
    page.clock.set_fixed_time(opened + 1)
    expect(running(page).first).to_have_attribute("name", "kestrel")
    stubs.requests = []
    stubs.publish()
    expect(running(page).first).to_have_attribute("name", "builder-1")


def test_a_missing_interactions_read_leaves_the_count(full_shell, ui_contexts, ui_times):
    page = ui_times.context(full_shell, viewport=DESK).pages[0]
    stubs = Requests(page, None)
    stubs.status = 404
    stubs.live[1]["facts"]["interactions"] = 1
    page.goto("/m/sessions/")
    row = running(page).first
    expect(row).to_have_attribute("name", "kestrel")
    expect(row.locator('[data-label="State"]')).to_have_text("waiting on you")
    open_session(page, sid(2))
    expect(switcher(page).get_by_role("listitem").first.locator('[data-line="ask"]')).to_have_text("waiting on you")
    page.set_viewport_size(_PHONE)
    pick = picker(page)
    pick.get_by_text(re.compile(r"^Session.*kestrel")).click()
    choice = pick.get_by_role("link").first
    expect(choice).to_contain_text("kestrel · slot 3 · atlas")
    expect(choice.locator('[data-line="ask"]')).to_have_text("waiting on you")


@pytest.fixture
def ui_contexts(ui_contexts, request):
    """Also seed the fresh contexts that take the render test's screenshots, with a first
    value for each topic their stand-ins drop."""
    ask_case = getattr(request.node, "callspec", None)
    ask_case = None if ask_case is None else ask_case.params.get("ask_case")
    if ask_case is None:
        return ui_contexts
    at = int(time.time()) - 61

    def seeded(*args, **kwargs):
        context = ui_contexts(*args, **kwargs)
        if ask_case in {"window", "window-no-launch"}:
            command = _RENDER_COMMAND if ask_case == "window" else "git status"
            stubs = WindowRequests(context.pages[0], window_request("p1", "Inspect the release", at, command=command))
            if ask_case == "window-no-launch":
                stubs.sessions = [one for one in stubs.sessions if one["session_id"] != sid(2)]
        else:
            asks = [request_for("p1", _LONG if ask_case == "long" else "Verify the release", at)]
            if ask_case == "several":
                asks += [request_for("p2", "Publish the notes", at + 3)]
            stubs = Requests(context.pages[0], asks)
        context.pages[0].add_init_script(first_values(stubs))
        return context

    return seeded


@pytest.mark.render
@pytest.mark.parametrize("ask_case", ["one", "several", "long"])
def test_waiting_rows_fit_the_list_column_and_picker(full_shell, ui_contexts, ui_render, ui_width_check, ask_case):
    page = ui_contexts(full_shell, viewport=DESK).pages[0]
    page.goto("/m/sessions/")
    words = {"one": "asks: Verify the release", "several": "has several requests", "long": f"asks: {_LONG}"}[ask_case]
    expect(running(page).first.get_by_text(re.compile(re.escape(words)))).to_be_visible()
    ui_render(page, module="sessions", route=f"#requests-{ask_case}")
    open_session(page, sid(2))
    expect(switcher(page).get_by_text(re.compile(re.escape(words)))).to_be_visible()
    ui_render(page, module="sessions", route=f"claude/{sid(2)}#requests-{ask_case}")
    page.set_viewport_size(_PHONE)
    pick = picker(page)
    pick.get_by_text(re.compile(r"^Session.*kestrel")).click()
    expect(pick.get_by_role("link", name=re.compile("^kestrel")).get_by_text(re.compile(re.escape(words)))).to_be_visible()
    ui_width_check(page, width=_PHONE["width"])


@pytest.mark.render
@pytest.mark.parametrize("ask_case", ["window", "window-no-launch"])
def test_window_requests_fit_the_list_and_session_page(full_shell, ui_contexts, ui_render, ui_width_check, ask_case):
    page = ui_contexts(full_shell, viewport=DESK).pages[0]
    page.goto("/m/sessions/")
    waiting = page.get_by_role("region", name="Waiting on you")
    card = waiting.get_by_role("article", name="Inspect the release")
    place = " · slot 3 · atlas" if ask_case == "window" else ""
    expect(card.get_by_text(f"Answer it in its window{place}", exact=True)).to_be_visible()
    expect(waiting.get_by_role("button", name="Allow once")).to_be_visible()
    ui_render(page, module="sessions", route=f"#{ask_case}")
    open_session(page, sid(2))
    expect(card.get_by_text(f"Answer it in its window{place}", exact=True)).to_be_visible()
    ui_render(page, module="sessions", route=f"claude/{sid(2)}#{ask_case}")
    ui_width_check(page, width=_PHONE["width"])


@pytest.mark.parametrize("ask_case", ["one", "several", "long", "window", "window-no-launch"])
def test_the_shot_pages_settle_well_before_a_first_value_would_time_out(full_shell, ui_contexts, ask_case):
    # The kit gives a subscription 5,000 ms to bring its first value before the page root
    # lets it go; each topic a stand-in drops has its first value at once.
    page = ui_contexts(full_shell, viewport=DESK).pages[0]
    page.goto("/m/sessions/")
    expect(running(page).first).to_be_visible()
    settled(page, wait_ms=2_500)
    open_session(page, sid(2))
    settled(page, wait_ms=2_500)
