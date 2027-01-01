"""comms' page in a browser, through a test shell whose comms page server reads the rig's
record and asks the rig's daemon: who can be messaged and in which session, when a
message to each would be read, which names need launching, who owes a reply, the thread
between two agents and whether comms is working, on the full install and on the small
one; and the acts: a send end to end with `Take back`, `Reply` with the ask quoted, and a
refused check with `Check again`. Then each address, `Earlier today` and `Before today`,
the empty state with launcher and without, the daemon's error, markup drawn as text, the
page at 1280 and 400 px in the light and the dark theme with colour from the text tokens
and the accent on Send alone, and what the small install leaves out.

Each test starts its own shell after its rig, with the rig's roots in the shell's
environment (`rig_env`), so the shell's comms page server opens the rig's `comms.db`, its
token store and its daemon's socket, all under the test's tmp. The first test proves the
page server reads the rig's record: a message the rig posted is on the page.

Launcher's `/api/running` is answered by a route stub in the browser (`LauncherStub`) in
launcher's declared shape, its entries joined to the rig's session ids; so is turns'
`/api/sessions` (`TurnsStub`), each session's facts read under a rig session id. The
small install leaves out every module but the core, ui and comms, and comms' seam finds no
cache.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import time
import urllib.parse
import uuid
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import expect

import roster_kit
import shim_drive
from conftest import assistant_line, cache_absent, write_transcript
from moxi import modules
from moxi import paths as moxi_paths
from moxi.store import transaction
from moxi_comms import machine_line, store
from moxi_comms.paths import daemon_socket
from moxi_dev.testing import PROC_WAIT_S
from roster_kit import holding, wait_for
from test_reply_enforcement import PLANNER, REVIEWER, P, R, indexed, last, reply, send

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.parametrize("backend", ["local"], indirect=True)]

_ACTIVE_TIMES: Any = None
_TIME_TARGETS: list[Any] = []
#: How near a midnight in the shell's zone a test waits out before it starts. The module's
#: timeout counts the fixtures' setup too, so the wait and the test both fit in it.
MIDNIGHT_MARGIN_S = 60.0


@pytest.fixture(autouse=True)
def _shown_times(ui_times, ui_contexts, ui_days):
    """Run every page drawing in both shown-time arrangements and reject raw times. A
    midnight near in the shell's zone is waited out first, by ui's own kit (the `ui_days`
    fixture's class): the page groups mail by its day there, and mail a test sends just
    before midnight reads `Before today` on a page drawn just after it."""
    global _ACTIVE_TIMES, _TIME_TARGETS
    type(ui_days)(zone=ui_times.zone, margin_s=MIDNIGHT_MARGIN_S).wait_out_midnight()
    _ACTIVE_TIMES = ui_times
    _TIME_TARGETS = []
    yield
    try:
        for target in _TIME_TARGETS:
            if target.count() > 0:
                ui_times.check(target=target)
    finally:
        _ACTIVE_TIMES = None
        _TIME_TARGETS = []

#: The modules the small install leaves out: every one but the core, ui and comms.
SMALL = ["launcher", "cache", "sessions", "usage", "turns", "projects"]
#: The variables of this process the shell's page servers need to work on the rig: comms'
#: roots and device, turns' roots, the Claude transcripts the cache clock reads, sends with
#: no expiry, and the keychain step that is never the user's own.
RIG_ENV = ("MOXI_COMMS_HOME", "MOXI_COMMS_DEVICE", "MOXI_COMMS_RUNTIME_DIR",
           "MOXI_COMMS_DELIVERY_EXPIRY", "MOXI_TURNS_RUNTIME_DIR", "MOXI_TURNS_CONFIG_HOME",
           "CLAUDE_CONFIG_DIR", "PYTHON_KEYRING_BACKEND")
BUILDER = dict(name="builder-1")
B = "builder-1"
#: A time as the page words one today: ui's hour and minute in the browser's locale.
T = r"\d{1,2}:\d\d(?: [AP]M)?"
#: A cold Claude session: its last request two hours ago, past the hour's lifetime.
COLD_AGE_S = 2 * 3600
#: How long a Claude session's cache stays warm after its last request.
WARM_S = 3600
PAGE = "/m/comms/"
needs_launcher = pytest.mark.skipif(importlib.util.find_spec("moxi_launcher") is None,
                                    reason="the launcher module is not installed here")
needs_turns = pytest.mark.skipif(importlib.util.find_spec("moxi_turns") is None,
                                 reason="the turns module is not installed here")
needs_connector = pytest.mark.skipif(not modules.load("connector", interface=1).ok,
                                     reason="the connector module is not installed here")
#: The name comms' tools in a chat app bind as, and comms' words for it.
APP = "claude-app"
CONNECTOR_WORDS = "a chat app, through the connector"


def rig_env() -> dict[str, str]:
    """The rig's roots, for the shell's environment. The daemon's socket must fit its
    directory, so the page server never falls back to the core's shared short path."""
    assert len(os.fsencode(daemon_socket())) < moxi_paths.SOCKET_MAX, daemon_socket()
    return {key: os.environ[key] for key in RIG_ENV}


@pytest.fixture
def page_shell(ui_shells, rig):
    """`page_shell(**options)`: a test shell over the rig, stopped when the test ends."""
    started = []

    def start(**options: Any) -> Any:
        shell = ui_shells(env=rig_env(), child_args=["--idle-s", "1"], **options)
        started.append(shell)
        return shell

    yield start
    for shell in started:
        shell.stop()


def bound(rig, *names: str) -> None:
    wait_for(lambda: all(n in rig.daemon.bindings and rig.daemon.bindings[n].session_id
                         for n in names), PROC_WAIT_S, what=f"{names} to bind")


def cold_shim(rig, who: dict) -> Any:
    """A shim whose session's cache went cold: its last request two hours ago."""
    session_id = str(uuid.uuid4())
    write_transcript(session_id, COLD_AGE_S)
    return rig.shim(**who, session_id=session_id)


#: The hour and minute in the shell's zone every session of `warm_today_shim` starts at
#: today: one digit for the hour in the 12-hour clock, so its start is as short as a start
#: of today can be written in either clock.
SHORT_START = (9, 5)


def warm_today_shim(rig, who: dict, zone: str) -> Any:
    """A shim whose session started today in `zone` at `SHORT_START`, whatever the time is
    now, and whose cache is warm until a time that is still today there. The start is the
    stamp of the transcript's first line, where sessions reads it; before `SHORT_START` it
    lies ahead of now, which the page words by its day alone (`started today` and the
    time), and which the cache clock passes over, as it reads the request and no prompt
    stamped after it. A request made now keeps the cache warm for an hour, so in the last
    hour of a day the request lies far enough back that the hour ends a second before
    midnight. Today is in this year, so the start is never written with its year."""
    now = time.time()
    today = datetime.fromtimestamp(now, ZoneInfo(zone))
    midnight = (today + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    hour, minute = SHORT_START
    started = today.replace(hour=hour, minute=minute, second=0, microsecond=0).timestamp()
    session_id = str(uuid.uuid4())
    asked = assistant_line(max(0.0, now + WARM_S + 1 - midnight.timestamp()), now=now)
    write_transcript(session_id, lines=[
        {"type": "user", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(started)),
         "message": {"role": "user", "content": "hello"}}, asked])
    return rig.shim(**who, session_id=session_id)


def iso_in(seconds: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + seconds))


def running_entry(request_id: str, session_id: str, name: str, *, slot_number: str, project: str,
                  waits: int = 0, covered: bool = False,
                  model: str | None = None, effort: str | None = None) -> dict:
    """One running launch in launcher's declared shape (`RUNNING_LAUNCH`), warm for 20
    minutes, waiting on `waits` agents, started with `model` and `effort`."""
    return {
        "request_id": request_id, "harness": "claude", "session_id": session_id, "name": name,
        "identity": None, "where": {"target": "slot", "slot": slot_number, "project_key": project,
                                    "folder": project},
        "started_at": iso_in(-3600), "model": model, "effort": effort,
        "cache": {"state": "warm", "until": iso_in(20 * 60), "estimated": False},
        "waits": {"kind": "agents", "count": waits} if waits else None,
        "covered": covered, "activity": None,
        "next_keep_alive_at": None,
    }


class LauncherStub:
    """Launcher's `running` route, answered in the browser: `sessions` is what `running`
    lists. Between `hold()` and `release()` a read of `running` waits unanswered."""

    def __init__(self, page: Any, sessions: list[dict]) -> None:
        self.sessions = sessions
        self.held: list[Any] | None = None
        page.route("**/m/launcher/api/running", self._running)

    def hold(self) -> None:
        """Answer no read of `running` until `release()`."""
        self.held = []

    def release(self) -> None:
        """Answer each read of `running` held since `hold()`, and every later one at once."""
        held, self.held = self.held or [], None
        for route in held:
            self._running(route)

    def _running(self, route: Any) -> None:
        if self.held is not None:
            self.held.append(route)
            return
        body = {"state": "up", "detail": None, "count": len(self.sessions), "sessions": self.sessions}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))


def turns_session(session_id: str, *, turn_open: bool) -> dict:
    """One session in turns' declared shape (`SESSION`), its facts read under `session_id`
    with a turn open or not."""
    return {
        "key": f"claude-{session_id[:8]}", "harness": "claude", "pid": 4242, "session_id": session_id,
        "cwd": None, "started": time.time() - 3600, "capabilities": ["agents"], "endpoint_version": "1",
        "mod_version": "1", "trouble": None,
        "facts": {"session_id": session_id, "turn_number": 3, "turn_open": turn_open,
                  "turn_started_at": time.time() - 60 if turn_open else None, "agents": 0, "draft": False,
                  "stale": False, "ready": None, "at": time.time()},
        "agents": None, "read_error": None, "ended_at": None, "has_box": False, "unread_since": None,
    }


class TurnsStub:
    """Turns' `sessions` route, answered in the browser once attached to a page: `open`
    maps each listed session id to whether its turn is open, and `reads` counts the reads."""

    def __init__(self, open_turns: dict[str, bool]) -> None:
        self.open = open_turns
        self.reads = 0

    def attach(self, page: Any) -> None:
        page.route("**/m/turns/api/sessions", self._sessions)

    def _sessions(self, route: Any) -> None:
        self.reads += 1
        body = {"listed": True, "detail": None, "home": "/home/someone", "reach": None,
                "sessions": [turns_session(sid, turn_open=is_open) for sid, is_open in self.open.items()]}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))


#: Keeps in `window.pushed` the name of each event the shell's push stream brings.
_PUSHED = """(() => {
  const pushed = window.pushed = [];
  const fetched = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const answer = await fetched(input, init);
    const url = typeof input === "string" ? input : input.url;
    if (!url.includes("/m/ui/api/push") || answer.body === null) return answer;
    const [kept, read] = answer.body.tee();
    (async () => {
      const reader = read.pipeThrough(new TextDecoderStream()).getReader();
      for (;;) {
        const { done, value } = await reader.read();
        if (done) return;
        for (const found of value.matchAll(/^event: ?(.+)$/gm)) pushed.push(found[1].trim());
      }
    })().catch(() => {});
    return new Response(kept, { status: answer.status, statusText: answer.statusText,
                                headers: answer.headers });
  };
})()"""


def open_page(shell, ui_contexts, launcher: list[dict] | None = None,
              turns: TurnsStub | None = None) -> tuple[Any, Any, Any]:
    """A signed-in page on the shell, once the shell's push stream has brought the modules;
    with `launcher`, the stub serves those launches, and with `turns` that stub serves
    turns' sessions. The page, its root and the launcher's stub.

    The shell places the page again on a modules event when the address differs from the
    one it placed, and the page writes its address as things open; the stream's first
    value of the modules would place a page a test had already acted on anew."""
    assert _ACTIVE_TIMES is not None
    page = _ACTIVE_TIMES.context(shell).pages[0]
    page.add_init_script(_PUSHED)
    stub = LauncherStub(page, launcher) if launcher is not None else None
    if turns is not None:
        turns.attach(page)
    page.goto(PAGE)
    page.wait_for_function("() => window.pushed.includes('ui.modules')")
    root = page.locator("#moxi-panel > moxi-comms-page")
    _TIME_TARGETS.append(root)
    return page, root, stub


def visit(page, route: str) -> Any:
    """The page at `route` after `/m/comms/`, placed anew, once the shell has its modules;
    its root."""
    page.goto(PAGE + route)
    page.wait_for_function("() => window.pushed.includes('ui.modules')")
    return page.locator("#moxi-panel > moxi-comms-page")


def no_standing_names() -> None:
    """Retire the rig's standing names, so the roster has no row."""
    conn = store.open_write()
    try:
        with transaction(conn):
            conn.execute("UPDATE identities SET status = 'retired'")
    finally:
        conn.close()


def agent(root, name: str) -> Any:
    return root.locator(f'moxi-ui-row[data-name="{name}"]')


def awaits(data: dict, qualified: str) -> list[str]:
    """The names a roster value says `qualified` waits on."""
    return next(row["awaiting"] for row in data["rows"] if row["qualified"] == qualified)


def ask_him(rig, by: str, text: str) -> Any:
    """`by`'s ask to the operator, one reply wanted, posted under its verified identity."""
    return rig.record.post_as_identity(by, rig.names_channel,
                                       machine_line.compose(["operator"], text, posture="once"))


def address(page) -> str:
    """The page's address after `/m/comms/`."""
    return urllib.parse.unquote(page.evaluate("() => location.pathname").removeprefix(PAGE))


# --- the durable expiry list ---------------------------------------------------------------


def seed_expiry_notices() -> None:
    """Two copies that expired undelivered: one queued to its owner, one its owner refused."""
    conn = store.open_write()
    try:
        with transaction(conn):
            conn.executemany(
                "INSERT INTO expiry_notices(message_id, expired_recipient, source_author, "
                "source_sent_at, expired_at, state, owner, attempted_at, delivery, reason) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [("101", P, R, "2027-01-14T08:00:00Z", "2027-01-15T08:00:00Z",
                  "queued", "fleet-lead", "2027-01-15T08:01:00Z", "unbound", None),
                 ("102", R, P, "2027-01-15T08:00:00Z", "2027-01-16T08:00:00Z",
                  "refused", "fleet-lead", "2027-01-16T08:01:00Z", None,
                  "credential missing")])
    finally:
        conn.close()


def test_expiry_notices_are_framed_by_kind_newest_first(page_shell, rig, ui_contexts):
    seed_expiry_notices()
    shell = page_shell()
    page, root, _ = open_page(shell, ui_contexts, [])
    expect(page).to_have_url(PAGE)
    notices = root.locator('[data-group="expiry-notices"] moxi-ui-notice')
    expect(notices).to_have_count(2)
    # The refused copy fails; the queued one waits on its owner. Each copy is a line of
    # its notice's folded detail.
    refused, queued = notices.first, notices.nth(1)
    expect(refused).to_have_attribute("kind", "failure")
    expect(refused).to_have_attribute("summary", "1 message copy expired and couldn't be handed to an owner")
    expect(refused.locator("li")).to_have_text(re.compile(
        rf"^{R} · message 102 · from {P} · refused · fleet-lead · Expired 2027-01-16 (?:1:30 PM|13:30)"
        r" · credential missing$"))
    expect(queued).to_have_attribute("kind", "waiting")
    expect(queued.locator("li")).to_have_text(re.compile(r" · queued · fleet-lead · unbound · Expired "))
    expect(refused.locator("li")).to_be_hidden()
    refused.get_by_role("button", name="Show the copy").click()
    expect(refused.locator("li")).to_be_visible()


#: The lines an element's text takes, a mark before it left out.
LINES = """(at) => {
  const words = document.createRange();
  words.selectNodeContents(at);
  const middles = [...words.getClientRects()].filter((box) => box.width > 0).map((box) => box.top + box.height / 2);
  return middles.sort((a, b) => a - b).filter((y, i) => i === 0 || y - middles[i - 1] > 10).length;
}"""
#: The lines of each of a row's shown cells that shows words, its acts left out.
CELL_LINES = """(row) => [...row.querySelectorAll(':scope > [role="cell"]:not(.c-acts)')]
  .filter((cell) => cell.checkVisibility() && cell.textContent.trim() !== "").map(%s)""" % LINES


# The Comms page's render test: with `--ui-shots` it shoots the page for the render judge.
@pytest.mark.render
@pytest.mark.timeout(300, method="thread")
def test_the_roster_is_one_table_with_marks_and_the_notices_are_framed(
        page_shell, rig, ui_contexts, ui_render, ui_times):
    seed_expiry_notices()
    # A time of another day carries its day, and such a cell may take two lines.
    warm_today_shim(rig, PLANNER, ui_times.zone)
    warm_today_shim(rig, REVIEWER, ui_times.zone)
    bound(rig, P, R)
    ask_him(rig, "critic", "Which branch?")
    send(rig, R, "The cursor commit is in.", "--posture", "none", who=PLANNER)
    shell = page_shell()
    roster_kit.current(shell, holding([P, R]))
    page, root, _ = open_page(shell, ui_contexts, [])
    expect(root.locator("h1")).to_have_text("Comms")
    expect(root.locator('[data-line="summary"]')).to_have_text("3 agents · 1 waiting on you · 2 in a session")
    # One table, by role: its column labels, then one row a name, a mark before each state.
    table = root.get_by_role("table", name="Agents")
    expect(table.get_by_role("columnheader")).to_have_text(["Name", "State", "Where", "Mail and cache", "Acts", "Open"])
    expect(table.locator("moxi-ui-row")).to_have_count(3)
    critic = agent(root, "critic")
    expect(critic).to_have_attribute("layout", "table")
    expect(critic.get_by_role("cell")).to_have_count(6)
    # The name that wants your reply waits on you: the diamond and heavier words.
    expect(critic.locator("moxi-ui-mark")).to_have_attribute("state", "yours")
    expect(critic.locator(".c-fact .moxi-need")).to_have_text("waiting for your reply")
    expect(critic.locator(".c-state")).to_have_text(re.compile(rf"^wrote to you {T}$"))
    expect(critic.locator(".c-acts button")).to_have_text(["Reply", "Message"])
    # Beside the last message's time a name with nothing waiting says no mail.
    expect(agent(root, R).locator(".c-state")).to_have_text(re.compile(rf"^no mail · last message {T}$"))
    # A name a session holds with nothing waiting is idle.
    expect(agent(root, R).locator("moxi-ui-mark")).to_have_attribute("state", "idle")
    # The chevron opens the row in place; its act stays a small button in its cell.
    chevron = critic.get_by_role("button", name="Open critic")
    expect(chevron).to_have_attribute("aria-expanded", "false")
    chevron.click()
    expect(critic.get_by_role("button", name="Close critic")).to_have_attribute("aria-expanded", "true")
    expect(critic.locator('[data-part="opened"]')).to_have_count(1)
    # Which kind of reply it wants is in the opened row's mail.
    critic.locator('[data-action="all-mail"]').click()
    expect(critic.locator(".tm .h")).to_have_text([re.compile(rf"^critic · {T} · wants one reply$")])
    critic.get_by_role("button", name="Close critic").click()
    expect(critic.locator('[data-part="opened"]')).to_have_count(0)
    expect(root.locator('[data-group="expiry-notices"] moxi-ui-notice')).to_have_count(2)
    # From 1024 px each row is one line, Where gone and shown; on a phone the foot keeps its
    # time whole.
    rows = table.locator("moxi-ui-row")
    page.set_viewport_size({"width": 1024, "height": 900})
    expect(agent(root, P).locator(".c-where")).to_be_hidden()
    assert [rows.nth(at).evaluate(CELL_LINES) for at in range(3)] == [[1, 1, 1], [1, 1, 1], [1, 1, 1]]
    page.set_viewport_size({"width": 1280, "height": 900})
    for name in (P, R):
        expect(agent(root, name).locator(".c-where")).to_contain_text("started")
    assert [rows.nth(at).evaluate(CELL_LINES) for at in range(3)] == [[1, 1, 1], [1, 1, 1, 1], [1, 1, 1, 1]]
    page.set_viewport_size({"width": 390, "height": 900})
    assert root.locator('[data-line="answering"]').evaluate(LINES) == 1
    page.set_viewport_size({"width": 1280, "height": 900})
    # No text or control cut off at 390 to 1920 px, the band hidden and shown; or, with
    # `--ui-shots`, the page shot for the judge.
    ui_render(page, module="comms", fixed_text=True)


#: A row's cells that carry a label and show something: each one's label, and what its
#: `::before` draws.
CELL_LABELS = """(row) => [...row.querySelectorAll(':scope > [role="cell"][data-label]')]
  .filter((cell) => cell.checkVisibility() && cell.textContent.trim() !== "")
  .map((cell) => [cell.dataset.label, getComputedStyle(cell, "::before").content])"""


def test_the_roster_drops_where_under_960_px_and_is_a_card_at_390_px(page_shell, rig, ui_contexts):
    rig.shim(**PLANNER)
    rig.shim(**REVIEWER)
    bound(rig, P, R)
    ask_him(rig, "critic", "Which branch?")
    shell = page_shell()
    roster_kit.current(shell, holding([P, R]))
    page, root, _ = open_page(shell, ui_contexts, [])
    page.set_viewport_size({"width": 1920, "height": 1080})
    table = root.get_by_role("table", name="Agents")
    labels = table.locator(".moxi-labels")
    where_label = labels.locator(".c-where")
    critic = agent(root, "critic")
    expect(critic.locator(".c-fact .moxi-need")).to_have_text("waiting for your reply")
    expect(where_label).to_be_visible()
    assert {content for _, content in critic.evaluate(CELL_LABELS)} == {"none"}
    # The table's box is narrower than 960 px: Where goes from the labels and every row.
    page.set_viewport_size({"width": 900, "height": 900})
    expect(where_label).to_be_hidden()
    expect(labels).to_be_visible()
    for one in table.locator("moxi-ui-row").all():
        expect(one.locator(".c-where")).to_be_hidden()
    # At 390 px the column labels go; each cell that shows something says its own label first.
    page.set_viewport_size({"width": 390, "height": 844})
    expect(labels).to_be_hidden()
    expect(critic.locator(".c-state")).to_have_css("grid-column-start", "1")
    shown = critic.evaluate(CELL_LABELS)
    assert [label for label, _ in shown] == ["State", "Mail and cache"], shown
    assert all(content == f'"{label}"' for label, content in shown), shown
    # Stacked: the state under the name, its acts under the state.
    name, state, acts = critic.evaluate(
        """(row) => [".c-name", ".c-state", ".c-acts"].map((selector) => {
            const cell = row.querySelector(selector);
            return cell?.getClientRects().length ? cell.getBoundingClientRect().toJSON() : null;
        })"""
    )
    assert name is not None and state is not None and acts is not None
    assert state["y"] >= name["y"] + name["height"] - 1, (name, state)
    assert acts["y"] >= state["y"] + state["height"] - 1, (state, acts)
    expect(critic.get_by_role("button", name="Reply")).to_be_visible()


# --- M1: who can I message, and in which session ------------------------------------------------

@needs_launcher
def test_who_can_be_messaged_and_in_which_session(page_shell, rig, ui_contexts):
    planner = rig.shim(**PLANNER)
    reviewer = rig.shim(**REVIEWER)
    bound(rig, P, R)
    send(rig, R, "The cursor commit is in.", "--posture", "none", who=PLANNER)
    shell = page_shell()
    roster_kit.current(shell, holding([P, R]))
    page, root, _ = open_page(shell, ui_contexts, [
        running_entry("r-planner", planner.session_id, "planner's session", slot_number="3", project="atlas-api"),
        running_entry("r-reviewer", reviewer.session_id, "review pass", slot_number="4", project="kestrel-web"),
    ])
    # The page server reads the rig's record: the message the rig posted is today's.
    today = root.locator('[data-group="today"] moxi-ui-row')
    expect(today).to_have_count(1)
    expect(today.first).to_have_attribute("lead", "The cursor commit is in.")
    expect(today.first).to_have_attribute("name", re.compile(r"planner"))

    expect(root.locator('[data-group="agents"] [data-line="label"]')).to_have_text("2 agents")
    expect(agent(root, P)).to_have_attribute("where", "slot 3 · atlas-api")
    expect(agent(root, R)).to_have_attribute("where", "slot 4 · kestrel-web")
    expect(agent(root, R)).to_have_attribute("fact", re.compile(r"^warm until \S+"))

    agent(root, R).locator('[data-action="message"]').click()
    opened = root.locator('[data-part="opened"][data-to="reviewer"]')
    expect(opened.locator('[data-line="session"]')).to_contain_text("review pass · claude")
    link = opened.locator('[data-line="session"] a[data-action="sessions"]')
    expect(link).to_have_attribute("href", f"/m/sessions/claude/{reviewer.session_id}")
    expect(opened.locator('[data-part="box"] textarea')).to_be_focused()


# --- M2: if I message one now, when does it read it -----------------------------------------------

def test_when_a_message_would_be_read_held_for_a_cold_cache_live_for_a_warm_one(
        page_shell, rig, ui_contexts):
    cold_shim(rig, PLANNER)
    rig.shim(**REVIEWER)
    bound(rig, P, R)
    shell = page_shell()
    roster_kit.current(shell, holding([P, R]))
    _, root, _ = open_page(shell, ui_contexts, [])
    expect(agent(root, P)).to_have_attribute("fact", "cold")
    agent(root, R).locator('[data-action="message"]').click()
    expect(root.locator('[data-line="dry"]')).to_contain_text(
        "Delivered. reviewer reads it at its next turn boundary.")
    press_past_box(root, agent(root, P).locator('[data-action="message"]'))
    expect(root.locator('[data-part="box"][data-to="planner"]')).to_have_count(1)
    expect(root.locator('[data-line="dry"]')).to_contain_text("Held until planner's next turn.")
    expect(root.locator('[data-part="box"] [data-line="deliver"]')).to_have_text("at its next turn")


def test_on_the_small_install_a_message_is_delivered_unchecked(page_shell, rig, ui_contexts,
                                                               monkeypatch):
    cache_absent(monkeypatch)
    cold_shim(rig, PLANNER)
    rig.shim(**REVIEWER)
    bound(rig, P, R)
    shell = page_shell(leave_out=SMALL)
    roster_kit.current(shell, holding([P, R]))
    _, root, _ = open_page(shell, ui_contexts)
    # No cache: no fact, no where, and no Deliver.
    for name in (P, R):
        expect(agent(root, name)).not_to_have_attribute("fact", re.compile(r"."))
        expect(agent(root, name)).not_to_have_attribute("where", re.compile(r"."))
    agent(root, P).locator('[data-action="message"]').click()
    # With no cache to read, comms delivers it now but can't say the cache is warm.
    expect(root.locator('[data-line="dry"]')).to_contain_text(
        "Delivered, unchecked: comms can't read planner's cache, so this may wake it from a "
        "cold cache.")
    expect(root.locator('[data-part="box"] [data-action="deliver"]')).to_have_count(0)
    expect(root.locator('[data-part="box"] [data-line="deliver"]')).to_have_count(0)


def settled(opened) -> None:
    """Wait until the drawn opened row's `Session` line, where one comes, has its words: it
    reads `Reading…` while the reads that fill it are out, and a click before they answer
    races their redraw."""
    expect(opened.locator('[data-line="session"]').filter(has_text="Reading…")).to_have_count(0)


def press_past_box(root, target) -> None:
    """Click `target`, a control below the box that has just opened, once that box shows
    its check's line and the page has settled (`press`). The check is a POST, which the
    page's reading mark doesn't count, and its line, drawn when the answer comes, moves
    every row below the box: a click aimed before it comes can land on another row. ui's
    test kit (`moxi_ui.testing.browser`) gives the press."""
    press = pytest.importorskip("moxi_ui.testing.browser").press

    expect(root.locator('[data-part="opened"] [data-line="dry"]')).to_have_count(1)
    press(target)


@needs_turns
def test_the_dry_run_says_a_recipient_is_working_while_its_turn_is_open(page_shell, rig, ui_contexts):
    planner = rig.shim(**PLANNER)
    reviewer = rig.shim(**REVIEWER)
    bound(rig, P, R)
    shell = page_shell()
    roster_kit.current(shell, holding([P, R]))
    turns = TurnsStub({planner.session_id: True, reviewer.session_id: False})
    _, root, _ = open_page(shell, ui_contexts, turns=turns)
    dry = root.locator('[data-line="dry"]')
    agent(root, P).locator('[data-action="message"]').click()
    expect(root.locator('[data-part="box"][data-to="planner"]')).to_have_count(1)
    expect(dry).to_contain_text("Delivered. planner is working; it reads this when its turn ends.")
    # Its turn ends: the next check reads turns again and the line says so.
    turns.open[planner.session_id] = False
    settled(root.locator('[data-part="opened"][data-to="planner"]'))
    root.locator('[data-part="box"] [data-action="posture"]').click()
    root.locator('[data-part="box"] [data-choice="once"]').click()
    expect(dry).to_contain_text("Delivered. planner reads it at its next turn boundary.")
    # A session whose turn is closed: nothing of it.
    press_past_box(root, agent(root, R).locator('[data-action="message"]'))
    expect(root.locator('[data-part="box"][data-to="reviewer"]')).to_have_count(1)
    expect(dry).to_contain_text("Delivered. reviewer reads it at its next turn boundary.")
    expect(dry).not_to_contain_text("working")


def test_without_turns_the_dry_run_says_nothing_of_a_turn(page_shell, rig, ui_contexts):
    planner = rig.shim(**PLANNER)
    bound(rig, P)
    shell = page_shell(leave_out=["turns"])
    roster_kit.current(shell, holding([P]))
    turns = TurnsStub({planner.session_id: True})
    _, root, _ = open_page(shell, ui_contexts, turns=turns)
    agent(root, P).locator('[data-action="message"]').click()
    dry = root.locator('[data-line="dry"]')
    expect(dry).to_contain_text("Delivered. planner reads it at its next turn boundary.")
    expect(dry).not_to_contain_text("working")
    assert turns.reads == 0


# --- M3: which names need launching -------------------------------------------------------------

def test_which_names_need_launching_one_row_per_name_with_its_address_line(
        page_shell, rig, ui_contexts):
    rig.shim(**PLANNER)
    bound(rig, P)
    send(rig, "builder-2", "Pick up the parser.", "--posture", "none", who=PLANNER)
    send(rig, "builder-2@kestrel-web", "And the web build.", "--posture", "none", who=PLANNER)
    shell = page_shell()
    roster_kit.current(shell, holding([P]))
    _, root, _ = open_page(shell, ui_contexts, [])
    rows = root.locator('[data-group="agents"] moxi-ui-row')
    # The name that needs launching comes first, one row for both its addresses.
    expect(rows).to_have_count(2)
    expect(rows.first).to_have_attribute("data-name", "builder-2")
    builder = agent(root, "builder-2")
    expect(builder).to_have_attribute("fact", "2 messages waiting")
    expect(builder).to_have_attribute("lead", "not running")
    # Home names both addresses in full, so each has its own line, the lead's too.
    expect(builder).to_have_attribute("note", re.compile(
        r"^builder-2 · 1 message since .+, from planner; builder-2@kestrel-web · 1 message since .+, from planner$"))
    builder.locator('[data-action="message"]').click()
    opened = root.locator('[data-part="opened"]')
    expect(opened.locator('[data-action="address"]')).to_have_text(["builder-2", "builder-2@kestrel-web"])
    expect(opened.locator('[data-line="waiting"]')).to_contain_text("Pick up the parser.")


@needs_launcher
def test_launch_on_a_name_with_mail_and_no_session_opens_the_box(page_shell, rig, ui_contexts):
    rig.shim(**PLANNER)
    bound(rig, P)
    send(rig, "builder-2", "Pick up the parser.", "--posture", "none", who=PLANNER)
    shell = page_shell()
    roster_kit.current(shell, holding([P]))
    page, root, _ = open_page(shell, ui_contexts, [])
    row = agent(root, "builder-2")
    expect(row).to_have_attribute("lead", "not running")
    link = row.get_by_role("link", name="Launch", exact=True)
    expect(link).to_have_attribute("href", "/m/ui/box/name/builder-2")
    expect(row.locator('[data-action="message"]')).to_have_count(1)
    expect(agent(root, P).locator('[data-action="launch"]')).to_have_count(0)
    launches: list[str] = []
    page.on("request", lambda request: launches.append(request.url)
            if request.method == "POST" and request.url.endswith("/m/launcher/api/launch") else None)
    assert _ACTIVE_TIMES is not None
    _ACTIVE_TIMES.check(target=root)
    link.click()
    expect(page).to_have_url("/m/ui/box/name/builder-2")
    expect(page.locator("#moxi-pages-button")).to_contain_text("Home")
    piece = page.locator("moxi-launcher-prompt")
    expect(piece.locator("[data-box=name]")).to_be_visible()
    piece.locator(".go:not([disabled])").wait_for()
    # A slot target says `Launch …`; the terminal target says `Copy command`. Either is the
    # box ready on this name, and neither has launched.
    expect(piece.locator(".go")).to_have_text(re.compile(r"^(Launch|Copy command)"))
    expect(piece.locator("[data-line=seat]")).to_have_count(0)
    piece.get_by_role("button", name=re.compile(r"^Options")).click()
    panel = piece.get_by_role("complementary", name="Options")
    panel.get_by_role("textbox", name="Find an option").fill("identity")
    expect(panel.locator('[data-row="identity"] [data-control="identity"]')).to_have_value("builder-2")
    panel.get_by_role("button", name="Close").click()
    with page.expect_request(lambda request: request.url.endswith("/m/launcher/api/preview")) as posted:
        piece.locator(".go").click()
    body = json.loads(posted.value.post_data)
    assert body["values"]["identity"] == "builder-2", body
    assert "seat" not in body and "project_preset" not in body, body
    assert launches == []


def test_without_launcher_a_name_with_mail_draws_no_launch(page_shell, rig, ui_contexts, monkeypatch):
    cache_absent(monkeypatch)
    rig.shim(**PLANNER)
    bound(rig, P)
    send(rig, "builder-2", "Pick up the parser.", "--posture", "none", who=PLANNER)
    shell = page_shell(leave_out=SMALL)
    roster_kit.current(shell, holding([P]))
    _, root, _ = open_page(shell, ui_contexts)
    row = agent(root, "builder-2")
    expect(row).to_have_attribute("lead", "not running")
    expect(row.locator('[data-action="launch"]')).to_have_count(0)
    expect(row.locator("[data-action]")).to_have_count(1)
    expect(row.locator('[data-action="message"]')).to_have_text("Message")
    expect(root.locator("moxi-launcher-prompt")).to_have_count(0)


# --- the loud row, through the stub ---------------------------------------------------------

@needs_launcher
def test_a_loud_row_is_a_plain_warning_with_message_alone(page_shell, rig, ui_contexts):
    planner = rig.shim(**PLANNER)
    bound(rig, P)
    shell = page_shell()
    roster_kit.current(shell, holding([P]))
    loud = running_entry("r-planner", planner.session_id, "planner's session", slot_number="3",
                         project="atlas-api", waits=2)
    page, root, _ = open_page(shell, ui_contexts, [loud])
    row = agent(root, P)
    expect(row).to_have_attribute("fact", re.compile(r"^goes cold at \S+"))
    expect(row).to_have_attribute("fact-heavy", "")
    expect(row).to_have_attribute("lead", "waiting on 2 agents")
    expect(row).not_to_have_attribute("note", re.compile(r"Not kept warm"))
    acts = row.locator(".c-acts > *")
    expect(acts).to_have_count(1)
    expect(acts).to_have_attribute("data-action", "message")
    expect(row.locator('[data-action="keep-warm"]')).to_have_count(0)
    expect(row.get_by_role("button", name="Keep warm")).to_have_count(0)
    # A read of `running` again changes nothing.
    roster_kit.show_tab(page)
    expect(row).to_have_attribute("lead", "waiting on 2 agents")
    expect(row.locator(".c-acts > *")).to_have_count(1)


# --- M4: who owes a reply, to him and between agents -----------------------------------------

def test_who_owes_a_reply_to_him_and_between_agents(page_shell, rig, ui_contexts):
    rig.shim(**PLANNER)
    rig.shim(**REVIEWER)
    bound(rig, P, R)
    # critic asked him and its session ended; planner asked reviewer.
    ask_him(rig, "critic", "Which branch takes the fix?")
    indexed(rig, send(rig, R, "Is the cursor fix safe to ship?", "--posture", "once", who=PLANNER).id)
    shell = page_shell()
    roster_kit.current(shell, lambda data: holding([P, R])(data) and awaits(data, P) == [R])
    page, root, _ = open_page(shell, ui_contexts, [])
    rows = root.locator('[data-group="agents"] moxi-ui-row')
    # A message waiting for his reply comes first, on a row of its own though no session holds it.
    expect(rows).to_have_count(3)
    expect(rows.first).to_have_attribute("data-name", "critic")
    critic = agent(root, "critic")
    expect(critic).to_have_attribute("fact", "waiting for your reply")
    expect(critic).to_have_attribute("lead", re.compile(rf"^wrote to you {T}$"))
    expect(critic.locator("button.do")).to_have_text(["Reply", "Message"])
    # Between agents: the asker's row says whom it waits on, and its opened row the thread.
    planner = agent(root, P)
    expect(planner).to_have_attribute("lead", re.compile(rf"^waiting on reviewer's reply since {T}$"))
    planner.locator('[data-action="message"]').click()
    waits = root.locator('[data-part="opened"][data-to="planner"] [data-line="waits:reviewer"]')
    expect(waits).to_contain_text(re.compile(rf"Waits onreviewer · for one reply to its {T} message"))
    settled(root.locator('[data-part="opened"][data-to="planner"]'))
    waits.locator('[data-action="thread"]').click()
    header = root.locator('[data-part="thread"] [data-line="thread-header"]')
    expect(header).to_have_text("planner and reviewer · 1 message today · reviewer owes one reply")
    assert address(page) == "thread/planner/reviewer"


# --- M5: the thread between planner and builder-1 ----------------------------------------------

def test_the_thread_between_planner_and_builder_1_opens_in_place(page_shell, rig, ui_contexts):
    rig.shim(**PLANNER)
    rig.shim(**BUILDER)
    bound(rig, P, B)
    first = send(rig, B, "Take the parser change.", "--posture", "once", who=PLANNER)
    indexed(rig, first.id)
    indexed(rig, reply(rig, first.id, "On it; the cursor tests first.", who=BUILDER).id)
    indexed(rig, send(rig, B, "And the web build after?", "--posture", "once", who=PLANNER).id)
    shell = page_shell()
    roster_kit.current(shell, lambda data: holding([P, B])(data) and awaits(data, P) == [B])
    page, root, _ = open_page(shell, ui_contexts, [])
    today = root.locator('[data-group="today"] moxi-ui-row')
    expect(today).to_have_count(3)
    expect(today.first).to_have_attribute("lead", "And the web build after?")
    today.first.locator('[data-action="open-thread"]').click()
    # It opens under the newest message between the two, the pair in name order.
    thread = today.first.locator('[data-part="thread"]')
    expect(thread.locator('[data-line="thread-header"]')).to_have_text(
        "builder-1 and planner · 3 messages today · builder-1 owes one reply")
    assert address(page) == "thread/builder-1/planner"
    expect(thread.locator(".tm .h")).to_have_text([
        re.compile(rf"^planner · {T} · wants one reply"),
        re.compile(rf"^builder-1 · {T} · replies · wants no reply"),
        re.compile(rf"^planner · {T} · wants one reply"),
    ])
    expect(thread.locator(".tm p.msg")).to_have_text([
        "Take the parser change.", "On it; the cursor tests first.", "And the web build after?"])
    expect(thread.locator('[data-action="show-earlier"]')).to_have_count(0)
    expect(thread.locator(".foot button")).to_have_text(
        ["Message builder-1", "Message planner", "Copy the last message's id"])
    thread.locator('[data-action="message-side"][data-address="builder-1"]').click()
    expect(root.locator('[data-part="box"][data-to="builder-1"] textarea')).to_be_focused()
    assert address(page) == "agent/builder-1"


# --- Who is claude-app ----------------------------------------------------------------------------

#: A `sitecustomize.py` that keeps the connector's package from being imported in every
#: process started with its directory on the path, so the connector reads as not installed
#: in the shell's page servers while this process still runs its binding.
_NO_CONNECTOR = '''import sys


class _LeftOut:
    def find_spec(self, name, path=None, target=None):
        if name.partition(".")[0] == "moxi_connector":
            raise ModuleNotFoundError(f"{name} is left out", name=name)
        return None


sys.meta_path.insert(0, _LeftOut())
'''


@pytest.fixture
def app_link(rig):
    """comms' tools in a chat app bound as `claude-app` on the rig's daemon, as the
    connector binds them."""
    from moxi_comms.connector.link import Link

    link = Link(APP, backoff=lambda: iter(lambda: 0.05, None), held_retry=0.2)
    link.start()
    wait_for(lambda: link.bound and APP in rig.daemon.bindings,
             PROC_WAIT_S, what=f"{APP} to bind")
    yield link
    link.stop()


def app_bound(via: str | None):
    """A `published` check: up, with `claude-app` and planner live and `claude-app`'s
    `via` as given."""
    def check(data: dict) -> bool:
        rows = {row["qualified"]: row for row in data["rows"]} if data["state"] == "up" else {}
        return (APP in rows and rows[APP]["live"] and rows[APP]["via"] == via
                and P in rows and bool(rows[P]["session_id"]))
    return check


@needs_connector
def test_who_is_claude_app_the_connectors_name_says_what_it_is(
        page_shell, rig, ui_contexts, app_link):
    rig.shim(**PLANNER)
    bound(rig, P)
    shell = page_shell()
    roster_kit.current(shell, app_bound(CONNECTOR_WORDS))
    _, root, _ = open_page(shell, ui_contexts)
    expect(agent(root, APP)).to_have_attribute("where", CONNECTOR_WORDS)
    expect(agent(root, APP)).to_contain_text(CONNECTOR_WORDS)
    # Every other name keeps its own where. Launcher gives the planner none, so with sessions
    # installed its where is sessions' read of its transcript, once that answers: when it
    # started, in the browser's zone, and its harness. Without sessions it has none.
    expect(agent(root, P)).to_have_attribute("name", P)
    if importlib.util.find_spec("moxi_sessions") is not None:
        expect(agent(root, P)).to_have_attribute("where", re.compile(rf"^started .*{T} · claude$"))
    else:
        assert agent(root, P).get_attribute("where") is None
    expect(agent(root, P)).not_to_contain_text(CONNECTOR_WORDS)


@needs_connector
def test_without_the_connector_its_name_shows_no_words_and_no_gap(
        page_shell, rig, ui_contexts, app_link, tmp_path):
    rig.shim(**PLANNER)
    bound(rig, P)
    site = tmp_path / "no-connector"
    site.mkdir()
    (site / "sitecustomize.py").write_text(_NO_CONNECTOR)
    shell = page_shell(site=[str(site)], leave_out=["connector"])
    roster_kit.current(shell, app_bound(None))
    _, root, _ = open_page(shell, ui_contexts)
    expect(agent(root, APP)).to_have_attribute("name", APP)
    assert agent(root, APP).get_attribute("where") is None
    expect(agent(root, APP)).not_to_contain_text("connector")
    expect(agent(root, APP)).not_to_contain_text(CONNECTOR_WORDS)


# --- M6: is comms working, with the daemon stopped mid-page ----------------------------------

def test_with_the_daemon_stopped_the_page_says_so_and_the_messages_still_read(
        page_shell, rig, ui_contexts):
    rig.shim(**PLANNER)
    bound(rig, P)
    send(rig, "builder-2", "Pick up the parser.", "--posture", "none", who=PLANNER)
    shell = page_shell()
    roster_kit.current(shell, holding([P]))
    page, root, _ = open_page(shell, ui_contexts, [])
    expect(root.locator('[data-line="answering"]')).to_have_text(
        re.compile(rf"^Comms is answering · read {T}"))
    expect(agent(root, P).locator('[data-action="message"]')).to_have_count(1)
    rig.daemon.stop()
    down = root.locator('[data-part="down"]')
    expect(down.locator('[data-line="down"]')).to_have_text("The comms daemon isn't answering")
    expect(down).to_contain_text("moxi doctor comms")
    expect(down.locator('[data-action="copy-doctor"]')).to_have_count(1)
    expect(root.locator('[data-line="last-read"]')).to_have_text(
        re.compile(rf"^Last read {T}\. It may have changed since\.$"))
    # The last rows stay, dim, with no acts and no box; the messages stay with no Open.
    expect(root.locator('[data-part="agents"]')).to_have_class(re.compile(r"\bstale\b"))
    expect(agent(root, P)).to_have_count(1)
    expect(root.locator('[data-part="agents"] button.do')).to_have_count(0)
    expect(root.locator('[data-part="box"]')).to_have_count(0)
    expect(root.locator('[data-part="messages"] [data-action="open-thread"]')).to_have_count(0)
    # The message reads need no daemon: a message the record gains shows on the next read.
    rig.post_as("reviewer", ["planner"], "Read while the daemon is down.")
    roster_kit.show_tab(page)
    expect(root.locator('[data-group="today"] moxi-ui-row').first).to_have_attribute(
        "lead", "Read while the daemon is down.")


# --- Send, Take back, Reply and Check again -------------------------------------------------

def test_a_send_end_to_end_then_take_back(page_shell, rig, ui_contexts):
    cold_shim(rig, PLANNER)
    bound(rig, P)
    shell = page_shell()
    roster_kit.current(shell, holding([P]))
    page, root, _ = open_page(shell, ui_contexts, [])
    agent(root, P).locator('[data-action="message"]').click()
    box = root.locator('[data-part="box"][data-to="planner"]')
    send_button = box.locator('[data-action="send"]')
    expect(root.locator('[data-line="dry"]')).to_contain_text("Held until planner's next turn.")
    # An outline until the box has text and the check answered that it would send.
    expect(send_button).to_be_disabled()
    box.locator("textarea").fill("The parser change is yours.")
    expect(send_button).to_be_enabled()
    expect(send_button).to_have_class("go")
    send_button.click()
    dry = root.locator('[data-line="dry"]')
    expect(dry.locator(".k")).to_have_text(re.compile(rf"^Sent {T}$"))
    expect(dry).to_contain_text("Held until planner's next turn. Its cache went cold at")
    expect(dry.locator(".d")).to_have_text(
        "1 message now waits for it. You can take a message back until planner has read it.")
    expect(box.locator("textarea")).to_have_value("")
    # Posted as him, to planner.
    posted = last(rig)
    assert machine_line.parse(posted.content).text == (
        'The parser change is yours.\n::words {"said": ["The parser change is yours."]}')
    assert machine_line.parse(posted.content).recipients == ("planner",)
    held = root.locator('[data-line="held"]')
    expect(held).to_contain_text(re.compile(rf"{T} from you · The parser change is yours\."))
    today = root.locator('[data-group="today"] moxi-ui-row').first
    expect(today).to_have_attribute("name", "you")
    expect(today).to_have_attribute("where", "to planner · not read yet, held until its next turn")
    held.locator('[data-action="take-back"]').click()
    expect(root.locator('[data-line="taken"]')).to_contain_text("Taken back.")
    expect(held).to_have_count(0)
    expect(today).to_have_attribute("where", "to planner · taken back")


def test_reply_answers_the_address_that_asked_with_the_ask_quoted(page_shell, rig, ui_contexts):
    rig.shim(**PLANNER)
    bound(rig, P)
    # The asker is planner@proj-b, not the row's lead, the bound planner.
    asked = ask_him(rig, "planner@proj-b", "Ship the cursor fix tonight?")
    shell = page_shell()
    roster_kit.current(shell, holding([P]))
    page, root, _ = open_page(shell, ui_contexts, [])
    row = agent(root, P)
    expect(row).to_have_attribute("fact", "waiting for your reply")
    row.locator('[data-action="reply"]').click()
    assert address(page) == f"reply/{asked.id}"
    box = root.locator('[data-part="box"][data-to="planner@proj-b"]')
    expect(box.locator('[data-line="quote"] .ql')).to_have_text(
        re.compile(rf"^Answering planner's {T} message:$"))
    expect(box.locator('[data-line="quote"] .msg')).to_have_text("Ship the cursor fix tonight?")
    expect(box.locator('[data-action="posture"]')).to_have_text(re.compile(r"^no reply"))
    expect(box.locator("textarea")).to_be_focused()
    box.locator("textarea").fill("Yes, tonight.")
    box.locator('[data-action="send"]').click()
    expect(root.locator('[data-line="dry"] .k')).to_have_text(re.compile(r"^Sent "))
    posted = machine_line.parse(last(rig).content)
    assert (posted.recipients, posted.reply_to, posted.posture) == (
        ("planner@proj-b",), str(asked.id), "none")
    # Answered: the row's case goes, and the address says the row alone.
    expect(row).not_to_have_attribute("fact", "waiting for your reply")
    expect(box.locator('[data-line="quote"]')).to_have_count(0)
    assert address(page) == "agent/planner@proj-b"


def test_a_reply_to_an_asker_with_no_session_keeps_its_sent_line(page_shell, rig, ui_contexts):
    rig.shim(**PLANNER)
    bound(rig, P)
    asked = ask_him(rig, "critic", "Is the review done?")
    shell = page_shell()
    roster_kit.current(shell, holding([P]))
    page, root, _ = open_page(shell, ui_contexts, [])
    row = agent(root, "critic")
    expect(row).to_have_attribute("fact", "waiting for your reply")
    row.locator('[data-action="reply"]').click()
    assert address(page) == f"reply/{asked.id}"
    box = root.locator('[data-part="box"][data-to="critic"]')
    box.locator("textarea").fill("Done; two notes on the parser.")
    box.locator('[data-action="send"]').click()
    dry = root.locator('[data-line="dry"]')
    expect(dry.locator(".k")).to_have_text(re.compile(rf"^Sent {T}$"))
    assert machine_line.parse(last(rig).content).reply_to == str(asked.id)
    # The ask is answered and the reply waits for critic: whatever each read brings first,
    # the row stays open with the box that sent and its answer.
    expect(row).to_have_attribute("fact", "1 message waiting")
    expect(row).to_have_attribute("open", "")
    expect(dry.locator(".k")).to_have_text(re.compile(rf"^Sent {T}$"))
    expect(dry).to_contain_text("critic isn't running")
    assert address(page) == "agent/critic"
    expect(root.locator('[data-line="foot-address"]')).to_have_count(0)


def test_a_cache_comms_cannot_read_refuses_the_check_until_check_again(
        page_shell, rig, ui_contexts):
    # A session that has had a turn but has no transcript: comms can't tell whether a
    # message would wake it cold.
    session_id = str(uuid.uuid4())
    reviewer = rig.shim(**REVIEWER, session_id=session_id)
    bound(rig, R)
    shim_drive.turn_started(reviewer)
    shim_drive.turn_ended(reviewer)
    wait_for(lambda: rig.daemon.bindings[R].turned,
             PROC_WAIT_S, what="reviewer's turn to reach the daemon")
    shell = page_shell()
    roster_kit.current(shell, holding([R]))
    _, root, _ = open_page(shell, ui_contexts, [])
    agent(root, R).locator('[data-action="message"]').click()
    dry = root.locator('[data-line="dry"]')
    expect(dry.locator("b")).to_have_text("Refused: nothing would be sent.")
    expect(dry).to_contain_text("Comms can't read reviewer's cache right now, so it can't tell "
                                "whether this would wake it cold. Check again in a moment.")
    box = root.locator('[data-part="box"][data-to="reviewer"]')
    box.locator("textarea").fill("Is the cursor fix safe?")
    expect(box.locator('[data-action="send"]')).to_be_disabled()
    write_transcript(session_id, 0)
    dry.locator('[data-action="check-again"]').click()
    expect(dry).to_contain_text("Delivered. reviewer reads it at its next turn boundary.")
    expect(dry.locator('[data-action="check-again"]')).to_have_count(0)
    expect(box.locator('[data-action="send"]')).to_be_enabled()


# --- The addresses ------------------------------------------------------------------------------

def test_each_address_opens_its_piece_and_writing_one_adds_no_history(page_shell, rig, ui_contexts):
    rig.shim(**PLANNER)
    rig.shim(**REVIEWER)
    bound(rig, P, R)
    asked = ask_him(rig, "critic", "Which branch takes the fix?")
    between = send(rig, R, "Is the cursor fix safe to ship?", "--posture", "once", who=PLANNER)
    shell = page_shell()
    roster_kit.current(shell, holding([P, R]))
    page, root, _ = open_page(shell, ui_contexts, [])
    expect(agent(root, R)).to_have_count(1)
    expect(root.locator('[data-part="opened"]')).to_have_count(0)
    # Opening and closing writes the address in place: Back still leaves the page.
    entries = page.evaluate("history.length")
    agent(root, R).locator('[data-action="message"]').click()
    assert address(page) == "agent/reviewer"
    agent(root, R).get_by_role("button", name=f"Close {R}").click()
    assert address(page) == ""
    root.locator('[data-action="show-others"]').click()
    assert address(page) == "others"
    assert page.evaluate("history.length") == entries

    root = visit(page, "agent/reviewer")
    expect(root.locator('[data-part="opened"][data-to="reviewer"] [data-part="box"]')).to_have_count(1)
    root = visit(page, f"reply/{asked.id}")
    expect(root.locator('[data-part="box"][data-to="critic"] [data-line="quote"] .msg')).to_have_text(
        "Which branch takes the fix?")
    root = visit(page, "thread/planner/reviewer")
    expect(root.locator('[data-line="thread-header"]')).to_have_text(
        re.compile(r"^planner and reviewer · 1 message today"))
    root = visit(page, "mail/planner")
    expect(agent(root, P).locator('[data-line="thread-header"]')).to_have_text(
        re.compile(r"^All mail with planner · 1 message today"))
    root = visit(page, "others")
    expect(root.locator('[data-group="others"] moxi-ui-row')).to_have_count(3)
    expect(root.locator('[data-group="others"] moxi-ui-row').first).to_have_attribute("name", "herald")
    # A name the page doesn't know, a message no longer owed, and no view at all.
    root = visit(page, "agent/nobody")
    expect(root.locator('[data-line="foot-address"]')).to_have_text("nobody isn't on this page.")
    expect(root.locator('[data-part="opened"]')).to_have_count(0)
    root = visit(page, f"reply/{between.id}")
    expect(root.locator('[data-line="foot-address"]')).to_have_text(
        "That message no longer waits for your reply.")
    expect(root.locator('[data-part="box"][data-to="planner"] [data-line="quote"]')).to_have_count(0)
    expect(root.locator('[data-part="box"][data-to="planner"]')).to_have_count(1)
    root = visit(page, "nowhere/at-all")
    expect(root.locator('[data-line="foot-address"]')).to_have_text("There is no such view here.")


# --- Earlier today, Before today -------------------------------------------------------------

def test_earlier_today_and_before_today_add_their_messages(page_shell, rig, ui_contexts):
    rig.shim(**PLANNER)
    bound(rig, P)
    now = rig.clock.t
    rig.clock.t = now - 86400
    for n in range(2):
        rig.post_as("reviewer", [P], f"Yesterday's note {n}.")
    rig.clock.t = now
    for n in range(14):
        rig.post_as("reviewer", [P], f"Today's note {n}.")
    shell = page_shell()
    roster_kit.current(shell, holding([P]))
    _, root, _ = open_page(shell, ui_contexts, [])
    today = root.locator('[data-group="today"] moxi-ui-row')
    expect(today).to_have_count(12)
    expect(today.first).to_have_attribute("lead", "Today's note 13.")
    earlier = root.locator('[data-group="earlier-today"]')
    expect(earlier.locator('[data-line="more"] span')).to_have_text("2 more messages")
    earlier.locator("button").click()
    expect(today).to_have_count(14)
    expect(today.last).to_have_attribute("lead", "Today's note 0.")
    expect(root.locator('[data-group="earlier-today"]')).to_have_count(0)
    before = root.locator('[data-group="before"]')
    expect(before.locator(".gk")).to_have_text("Before today")
    # The page writes a day of another year than its own with the year.
    expect(before.locator('[data-line="before"] span')).to_have_text(
        re.compile(r"^2 messages, back to \w{3} (?:\w{3} \d{1,2}|\d{4}-\d{2}-\d{2})$"))
    before.locator("button").click()
    yesterday = root.locator('[data-part="messages"] section.grp').nth(1)
    expect(yesterday.locator(".gk")).to_have_text("Yesterday")
    expect(yesterday.locator("moxi-ui-row")).to_have_count(2)
    expect(yesterday.locator("moxi-ui-row").first).to_have_attribute("lead", "Yesterday's note 1.")
    expect(root.locator('[data-group="before"]')).to_have_count(0)


# --- The states --------------------------------------------------------------------------------

@needs_launcher
def test_the_empty_state_offers_a_launch_from_home_with_launcher(page_shell, rig, ui_contexts):
    no_standing_names()
    shell = page_shell()
    roster_kit.current(shell, holding([], standing=[]))
    _, root, _ = open_page(shell, ui_contexts, [])
    expect(root.locator('[data-line="empty"]')).to_have_text("No agents yet.")
    empty = root.locator('[data-part="empty"]')
    expect(empty).to_contain_text("An agent is a name that one session holds at a time")
    expect(empty.locator('[data-action="launch-home"]')).to_have_text("Launch one from Home")
    expect(empty.locator('[data-action="launch-home"]')).to_have_attribute("href", "/m/ui/")
    expect(empty.locator("code")).to_have_count(0)
    expect(root.locator('[data-part="agents"]')).to_have_count(0)


def test_the_empty_state_gives_the_command_without_launcher(page_shell, rig, ui_contexts,
                                                            monkeypatch):
    cache_absent(monkeypatch)
    no_standing_names()
    shell = page_shell(leave_out=SMALL)
    roster_kit.current(shell, holding([], standing=[]))
    _, root, _ = open_page(shell, ui_contexts)
    expect(root.locator('[data-line="empty"]')).to_have_text("No agents yet.")
    empty = root.locator('[data-part="empty"]')
    expect(empty.locator("code")).to_have_text("moxi comms claude --name NAME")
    expect(empty.locator('[data-action="copy-command"]')).to_have_text("Copy")
    expect(empty.locator('[data-action="launch-home"]')).to_have_count(0)


def test_an_error_from_the_daemon_takes_the_first_row_with_a_fixed_line(
        page_shell, rig, ui_contexts, monkeypatch):
    def fails(frame):
        raise OSError("/x/y can't be read")

    rig.shim(**PLANNER)
    bound(rig, P)
    monkeypatch.setattr(rig.daemon, "_agents_query", fails)
    shell = page_shell()
    roster_kit.current(shell, lambda data: data["state"] == "error")
    _, root, _ = open_page(shell, ui_contexts, [])
    down = root.locator('[data-part="down"] [data-line="down"]')
    expect(down).to_have_text(re.compile(r"\S"))
    expect(down).not_to_contain_text("/x/y")
    expect(root.locator('[data-part="box"]')).to_have_count(0)
    expect(root.locator('[data-line="answering"]')).to_have_text("")


# --- Markup as text ------------------------------------------------------------------------------

#: A message whose text is markup: the page draws it as text, everywhere it shows.
MARKUP = '<img src="x" onerror="window.markupRan = 1"><b>bold</b> & <script>window.markupRan = 2</script>'
#: Whether any element of these tags is under the page, in any shadow tree.
_TAGS_UNDER = """(names) => {
  const panel = document.querySelector("#moxi-panel > moxi-comms-page");
  const found = [];
  const walk = (root) => { for (const node of root.querySelectorAll("*")) {
    if (names.includes(node.localName)) found.push(node.localName);
    if (node.shadowRoot) walk(node.shadowRoot);
  } };
  walk(panel.shadowRoot);
  return found;
}"""


def test_markup_in_a_message_is_drawn_as_text(page_shell, rig, ui_contexts):
    rig.shim(**PLANNER)
    bound(rig, P)
    ask_him(rig, "critic", MARKUP)
    send(rig, "builder-2", MARKUP, "--posture", "none", who=PLANNER)
    shell = page_shell()
    roster_kit.current(shell, holding([P]))
    page, root, _ = open_page(shell, ui_contexts, [])
    today = root.locator('[data-group="today"] moxi-ui-row')
    expect(today).to_have_count(2)
    expect(today.first).to_have_attribute("lead", MARKUP)
    expect(today.first.locator("css=.lead, .said").first).to_contain_text("<img")
    # The ask quoted in the box, the queue of a name no session holds, and the thread.
    agent(root, "critic").locator('[data-action="reply"]').click()
    expect(root.locator('[data-line="quote"] .msg')).to_have_text(MARKUP)
    press_past_box(root, agent(root, "builder-2").locator('[data-action="message"]'))
    expect(root.locator('[data-line="waiting"] .msg')).to_contain_text(MARKUP)
    today.first.locator('[data-action="open-thread"]').click()
    expect(root.locator('[data-part="thread"] .tm p.msg')).to_have_text([MARKUP])
    # The summary line's counts are the page's own `<b>`s; no other is drawn.
    assert page.evaluate(_TAGS_UNDER, ["img", "b", "script"]) == ["b"] * root.locator(".moxi-summary b").count()
    assert page.evaluate("() => window.markupRan") is None


# --- Widths, themes and colour ---------------------------------------------------------------

#: The tokens a piece of the page may take a colour from: the text tokens and the neutral
#: border and background ones; and the accent, on Send alone (with the colour set on it).
ALLOWED = {"text", "text-dim", "text-faint", "border", "border-strong", "bg", "bg-raised",
           "bg-sunken", "bg-hover"}
#: For each colour token the shell's style sheets define, the nodes under the page whose
#: colours change when that token alone changes on the page's element, and in which
#: property. The walk goes into every shadow tree under the page. Focus is taken off
#: first, and the outline's colour is left out: a focus ring takes the accent on every
#: element.
REACHED = """async () => {
  const panel = document.querySelector("#moxi-panel > moxi-comms-page");
  // Each node with whether it is a status mark or in one: the one place a state may show
  // its colour.
  function* tree(root, mark = false) {
    for (const node of root.querySelectorAll("*")) {
      const inMark = mark || node.localName === "moxi-ui-mark";
      yield [node, inMark];
      if (node.shadowRoot) yield* tree(node.shadowRoot, inMark);
    }
  }
  let focused = document.activeElement;
  while (focused?.shadowRoot?.activeElement) focused = focused.shadowRoot.activeElement;
  focused?.blur?.();
  const placed = [[panel, false], ...tree(panel.shadowRoot), ...tree(panel)];
  const nodes = placed.map(([node]) => node);
  const marked = new Set(placed.filter(([, inMark]) => inMark).map(([node]) => node));
  const props = ["color", "background-color", "background-image", "border-top-color",
                 "border-right-color", "border-bottom-color", "border-left-color",
                 "text-decoration-color", "box-shadow", "fill", "stroke", "stop-color"];
  const frames = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  const colours = () => nodes.map((node) => {
    const style = getComputedStyle(node);
    return props.map((name) => style.getPropertyValue(name));
  });
  const names = new Set();
  for (const sheet of document.styleSheets) {
    let rules;
    try { rules = sheet.cssRules; } catch { continue; }
    for (const rule of rules) {
      if (!rule.style) continue;
      for (const name of rule.style) if (name.startsWith("--moxi-")) names.add(name.slice(7));
    }
  }
  const what = (node) => (marked.has(node) ? "mark " : "") + node.localName + (node.dataset?.action ? `[${node.dataset.action}]` : "")
    + (node.className && typeof node.className === "string" ? `.${node.className.split(" ").join(".")}` : "");
  await frames();
  const before = colours();
  const reached = {};
  for (const token of [...names].sort()) {
    // Sizes, not colours: a size set to a colour moves the row under the pointer.
    if (/^(font|radius|gap|space|page-width|control-height|row-height|strip-width)/.test(token)) continue;
    panel.style.setProperty(`--moxi-${token}`, "rgb(1, 2, 3)");
    await frames();
    const after = colours();
    panel.style.removeProperty(`--moxi-${token}`);
    const changed = [];
    after.forEach((seen, n) => seen.forEach((value, i) => {
      if (value !== before[n][i]) changed.push(`${what(nodes[n])} ${props[i]}`);
    }));
    if (changed.length) reached[token] = [...new Set(changed)];
  }
  await frames();
  return {reached, text: getComputedStyle(panel).color};
}"""


#: At a width where a row keeps each line to one, the elements under the page that reach
#: past the viewport's right edge and are not inside a box that cuts them with an
#: ellipsis (the row's own cut), and the document's horizontal scroll.
PAST_THE_EDGE = """() => {
  const edge = document.documentElement.clientWidth;
  const panel = document.querySelector("#moxi-panel > moxi-comms-page");
  const up = (node) => node.parentElement ?? node.getRootNode().host ?? null;
  const cut = (node) => {
    for (let at = up(node); at !== null; at = up(at)) {
      const style = getComputedStyle(at);
      if (style.textOverflow === "ellipsis" && style.overflowX !== "visible")
        return at.getBoundingClientRect().right <= edge + 0.5;
    }
    return false;
  };
  const past = [];
  const walk = (root) => { for (const node of root.querySelectorAll("*")) {
    const box = node.getBoundingClientRect();
    if (box.width > 0 && box.right > edge + 0.5 && !cut(node)) past.push(`${node.localName}.${node.className}`);
    if (node.shadowRoot) walk(node.shadowRoot);
  } };
  walk(panel.shadowRoot);
  return {past, scroll: document.documentElement.scrollWidth - edge};
}"""


def test_the_page_fits_both_widths_in_both_themes_and_only_send_takes_the_accent(
        page_shell, rig, ui_contexts, ui_width_check):
    cold_shim(rig, PLANNER)
    rig.shim(**REVIEWER)
    bound(rig, P, R)
    ask_him(rig, "critic", "Which branch takes the fix? " * 12)
    send(rig, "builder-2@kestrel-web", "A long brief for the parser change. " * 10, "--posture", "none",
         who=PLANNER)
    shell = page_shell()
    roster_kit.current(shell, holding([P, R]))
    page, root, _ = open_page(shell, ui_contexts, [])
    # With sessions installed it knows both sessions, so each row's where comes when its read
    # answers, and the row draws its lines anew; the colours are read once both have come.
    if importlib.util.find_spec("moxi_sessions") is not None:
        for name in (P, R):
            expect(agent(root, name)).to_have_attribute("where", re.compile(r" · claude$"))
    agent(root, R).locator('[data-action="message"]').click()
    box = root.locator('[data-part="box"][data-to="reviewer"]')
    box.locator("textarea").fill("Is the cursor fix safe to ship?")
    expect(box.locator('[data-action="send"]')).to_have_class("go")
    expect(root.get_by_role("heading", level=1)).to_have_text("Comms")
    texts = set()
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        seen = page.evaluate(f"({REACHED})()")
        texts.add(seen["text"])
        reached = seen["reached"]
        # A state's colour shows on a status mark alone.
        states = {token for token in reached if token.startswith("state-")}
        for token in states:
            assert all(where.startswith("mark ") for where in reached[token]), (scheme, token, reached[token])
        refused = {token: where for token, where in reached.items()
                   if token not in ALLOWED | states | {"accent", "on-accent"}}
        assert not refused, f"{scheme}: colour from {refused}"
        for token in ("accent", "on-accent"):
            assert reached.get(token) and all(where.startswith("button[send].go ")
                                              for where in reached[token]), (scheme, reached.get(token))
        assert {"text", "text-dim"} <= set(reached), (scheme, reached)
        # At 1280 a line is cut by the row's ellipsis; at 400 line two wraps, and nothing
        # may pass the edge.
        page.set_viewport_size({"width": 1280, "height": 800})
        assert page.evaluate(PAST_THE_EDGE) == {"past": [], "scroll": 0}, scheme
        ui_width_check(page, width=400)
    assert len(texts) == 2, f"the text colour is the same in both themes: {texts}"


# --- Steer ---------------------------------------------------------------------------------

def steerable(rig, who: dict, *, takes_steer: bool | None) -> Any:
    """A shim whose adapter tells comms the launch lets every sender steer and, when given,
    whether its session takes a message mid-turn."""
    shim = rig.shim(**who, start=False, steered_by="anyone")
    shim.takes_steer = takes_steer
    shim.start()
    return shim


def test_steer_appears_after_the_check_sends_once_and_says_what_it_did(page_shell, rig, ui_contexts):
    steerable(rig, PLANNER, takes_steer=True)
    steerable(rig, REVIEWER, takes_steer=False)
    bound(rig, P, R)
    shell = page_shell()
    roster_kit.current(shell, holding([P, R]))
    _, root, _ = open_page(shell, ui_contexts, [])
    agent(root, P).locator('[data-action="message"]').click()
    box = root.locator('[data-part="box"][data-to="planner"]')
    steer, send_button = box.locator('[data-action="steer"]'), box.locator('[data-action="send"]')
    dry = root.locator('[data-line="dry"]')
    expect(dry).to_contain_text("Delivered. planner reads it at its next turn boundary.")
    # The check said planner can be steered: Steer stands left of Send, an outline, and
    # waits for text as Send does.
    expect(steer).to_have_count(1)
    expect(steer).to_have_text("Steer")
    expect(steer).to_have_accessible_name("Steer: hand it in during the running turn")
    expect(steer).to_be_disabled()
    box.locator("textarea").fill("Stop before the migration.")
    expect(steer).to_be_enabled()
    expect(send_button).to_have_class("go")
    expect(steer).not_to_have_class(re.compile(r"\bgo\b"))
    assert steer.bounding_box()["x"] < send_button.bounding_box()["x"]
    before = len(rig.record.history(rig.names_channel))
    steer.click()
    expect(dry.locator(".k")).to_have_text(re.compile(rf"^Sent {T}$"))
    expect(dry).to_contain_text("Delivered. planner can read it between two steps of its turn.")
    expect(box.locator("textarea")).to_have_value("")
    assert len(rig.record.history(rig.names_channel)) == before + 1
    posted = machine_line.parse(last(rig).content)
    assert posted.recipients == ("planner",) and posted.interrupt
    # A session that takes no message mid-turn gets Send alone.
    press_past_box(root, agent(root, R).locator('[data-action="message"]'))
    box = root.locator('[data-part="box"][data-to="reviewer"]')
    expect(box).to_have_count(1)
    expect(dry).to_contain_text("Delivered. reviewer reads it at its next turn boundary.")
    box.locator("textarea").fill("The parser change is yours.")
    expect(box.locator('[data-action="send"]')).to_be_enabled()
    expect(box.locator('[data-action="steer"]')).to_have_count(0)
    box.locator('[data-action="send"]').click()
    expect(box.locator("textarea")).to_have_value("")
    expect(dry.locator(".k")).to_have_text(re.compile(rf"^Sent {T}$"))
    expect(dry).to_contain_text("Delivered. reviewer reads it at its next turn boundary.")
    sent = machine_line.parse(last(rig).content)
    assert sent.recipients == ("reviewer",) and not sent.interrupt


@needs_turns
def test_while_its_turn_is_open_the_check_says_what_steer_does(page_shell, rig, ui_contexts):
    planner = steerable(rig, PLANNER, takes_steer=True)
    bound(rig, P)
    shell = page_shell()
    roster_kit.current(shell, holding([P]))
    turns = TurnsStub({planner.session_id: True})
    _, root, _ = open_page(shell, ui_contexts, turns=turns)
    agent(root, P).locator('[data-action="message"]').click()
    expect(root.locator('[data-line="dry"]')).to_contain_text(
        "Delivered. planner is working; it reads this when its turn ends. Steer hands it in "
        "between two steps.")


def test_steer_and_send_keep_one_line_in_a_narrow_window_and_tab_reaches_steer_then_send(
        page_shell, rig, ui_contexts):
    steerable(rig, PLANNER, takes_steer=True)
    bound(rig, P)
    shell = page_shell()
    roster_kit.current(shell, holding([P]))
    page, root, _ = open_page(shell, ui_contexts, [])
    page.set_viewport_size({"width": 390, "height": 844})
    agent(root, P).locator('[data-action="message"]').click()
    box = root.locator('[data-part="box"][data-to="planner"]')
    steer, send_button = box.locator('[data-action="steer"]'), box.locator('[data-action="send"]')
    box.locator("textarea").fill("Stop before the migration.")
    expect(steer).to_be_enabled()
    expect(send_button).to_be_enabled()
    a, b = steer.bounding_box(), send_button.bounding_box()
    assert abs(a["y"] - b["y"]) < 1 and a["x"] + a["width"] <= b["x"], (a, b)
    assert b["x"] + b["width"] <= 390, b
    # From the last control before them, the keyboard reaches Steer, then Send, by the
    # key that walks every control on this engine and system.
    tab = pytest.importorskip("moxi_ui.testing.browser").tab
    box.locator(".cl button").last.focus()
    tab(page)
    expect(steer).to_be_focused()
    tab(page)
    expect(send_button).to_be_focused()


# --- The small install -----------------------------------------------------------------------

def test_on_the_small_install_mail_reads_not_read_yet_with_no_session_cache_or_links(
        page_shell, rig, ui_contexts, monkeypatch):
    cache_absent(monkeypatch)
    rig.shim(**PLANNER)
    bound(rig, P)
    send(rig, "builder-2", "Pick up the parser.", "--posture", "none", who=PLANNER)
    send(rig, P, "The cursor commit is in.", "--posture", "none", who=REVIEWER)
    shell = page_shell(leave_out=SMALL)
    roster_kit.current(shell, holding([P]))
    _, root, _ = open_page(shell, ui_contexts)
    today = root.locator('[data-group="today"] moxi-ui-row')
    expect(today.first).to_have_attribute("where", re.compile(r"^to planner · not read yet$"))
    expect(today.nth(1)).to_have_attribute("where", "to builder-2 · not read yet, builder-2 isn't running")
    agent(root, P).locator('[data-action="message"]').click()
    opened = root.locator('[data-part="opened"][data-to="planner"]')
    expect(opened.locator('[data-part="box"]')).to_have_count(1)
    for line in ("session", "cache"):
        expect(opened.locator(f'[data-line="{line}"]')).to_have_count(0)
    expect(opened.locator('[data-action="sessions"], [data-action="cache"]')).to_have_count(0)
    expect(opened.locator('[data-line="dry"]')).to_contain_text("If sent now")
    press_past_box(root, opened.locator('[data-action="details"]'))
    expect(opened.locator('[data-line="address"]').last).to_contain_text("planner")
    expect(opened.locator('[data-action="sessions"], [data-action="cache"]')).to_have_count(0)
