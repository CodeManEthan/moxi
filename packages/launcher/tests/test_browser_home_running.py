"""Home's Sessions row in a browser, through a real shell that starts the launcher's real
page server: no row with nothing running, the count, the list opened in place with at most
four sessions and the link to all of them, where `Open` and that link go, each session's
latest message, the three cases with their words and their order, a waiting session whose
cache nothing keeps warm raising the row above rows that need nothing, and a session that
loses its cover turning loud.

The shell runs the fake turns in turns' place and reads the real cache and sessions over
transcripts the tests write. Each launch is a slot launch whose process is this test's own
and whose claim names it; no slots answers, and the row never asks slots. A launch the
fake turns lists as waiting on a subagent waits; one it does not list is ordinary. The
shell also holds `peer`, a module of the tests' own whose one Home row needs nothing and is
ordered above the Sessions row, and a facts component about sessions that reports what a
test sends it, which Home hands to the row. Each test ends its launches and waits until
none runs. One test sends facts and sets `needs-drawn` on the row, as Home will.

At the desk's width and at 390 px, the full install has no Launcher page and no band entry
for it, and each thing that page did is on Home or the launcher's Components on the Modules
page: the box with its Options, the launch log with a past session's Resume, the Sessions
row and the sessions block. The last tests start a small install, whose shell lists neither
sessions, cache, turns nor comms, and whose page servers can't import them, and an install
without sessions that keeps turns: without sessions `Open` opens the launch's row in Home's
Launches list, read by its id when it is older than the list's first page, and `All sessions`
goes to turns' Live sessions, or without turns to Home's Launches list.
"""

from __future__ import annotations

import re
import subprocess
import sys
import uuid

import pytest
from moxi_dev.testing import wait_for
from playwright.sync_api import expect

import launcher_page_kit as kit

pytest.importorskip("moxi_cache.api", reason="cache is not installed")
pytest.importorskip("moxi_sessions.api", reason="sessions is not installed")
WAIT_S = pytest.importorskip("moxi_ui.testing", reason="ui is not installed").WAIT_S
press = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").press

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="a launch's process is read through the process table")]

ROW, PEER, HEALTH = "launcher.running", "peer.row", "ui.health"
#: Home's Launches row, last of its rows, which a seeded launch puts there.
LAUNCHES = "launcher.launches"
#: The rows in sight, top first, once every row has reported and none needs the user.
SETTLED = (PEER, ROW, HEALTH, LAUNCHES)
RUNNING = "/m/launcher/api/running"
#: The rows one page of the launch log holds.
LIST_PAGE = 50
#: What the seeded transcript's agent said last.
ANSWER = "The login form is fixed."
#: A time of day as a browser's locale writes it.
HOUR = r"\d{1,2}[:.]\d{2}(\s?[AaPp][Mm])?"
#: Seconds within which a joiner pass reads a change in a session (`JOIN_EVERY` and a pass).
PASS_MS = 30_000
#: The desk and a phone's width.
SIZES = {"1280": {"width": 1280, "height": 800}, "390": {"width": 390, "height": 844}}


@pytest.fixture(scope="module")
def turns(tmp_path_factory):
    return kit.FakeTurns(tmp_path_factory.mktemp("fake-turns"))


@pytest.fixture(scope="module")
def ui_shell_options(turns, tmp_path_factory):
    peer = kit.install_peer(tmp_path_factory.mktemp("peer-site"))
    options = turns.options()
    return {**options, "site": [*options["site"], str(peer)]}


class Launches:
    """The launches one test seeds in a shell, ended when the test ends."""

    def __init__(self, shell, turns, root):
        self.shell, self.turns, self.root = shell, turns, root
        self.ids: list[str] = []
        self.sessions: dict[str, dict] = {}

    def seed(self, name: str, *, said: bool = True, ago_s: float = 60.0,
             waits: bool = False, covered: bool = False) -> tuple[str, str]:
        """A live launch named `name`: with a transcript whose last message was `ago_s`
        seconds ago when `said`; waiting on one subagent when `waits`; with keep-warm on
        and the cache watcher timing it when `covered`. Returns its request and session
        ids."""
        request_id = f"{name}-{uuid.uuid4().hex[:8]}"
        config = self.root / request_id
        values = {"name": name, **({"keep_warm": "on"} if covered else {})}
        sid = kit.seed(self.shell, request_id, live=True, claimed=True, config_dir=config,
                       values=values)
        if said:
            kit.transcript(config, sid, ago_s=ago_s, answered=ANSWER)
        if covered:
            kit.timed(self.shell, sid, ago_s=ago_s)
        if waits:
            self.sessions[sid] = kit.waiting()
            self.turns.script(sessions=self.sessions)
        self.ids.append(request_id)
        return request_id, sid

    def drafted(self, sid: str) -> None:
        """The waiting session `sid` has a draft in its prompt box from now on."""
        self.sessions[sid] = kit.waiting(draft=True)
        self.turns.script(sessions=self.sessions)

    def close(self) -> None:
        self.turns.script()
        kit.end(self.shell, *self.ids)
        kit.published(self.shell, "running", lambda data: data["count"] == 0)


@pytest.fixture
def launches(ui_shell, turns, tmp_path):
    seeded = Launches(ui_shell, turns, tmp_path)
    try:
        yield seeded
    finally:
        seeded.close()


def _home(page):
    return page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")


def _entry(page, key: str = ROW):
    return _home(page).locator(f".entry[data-row='{key}']")


def _line(page, key: str = ROW):
    return _entry(page, key).locator(".row")


def _component(page):
    return _entry(page).locator("moxi-launcher-running")


def _session(page, request_id: str):
    return _component(page).locator(f"moxi-ui-row[data-request='{request_id}']")


def _launch(page, request_id: str):
    """A launch's row in Home's Launches list."""
    return _home(page).locator(f"moxi-launcher-launches li[data-request='{request_id}']")


def _shown(page) -> list[str]:
    """The rows in sight, top first."""
    return _home(page).locator(".entry").evaluate_all(
        """entries => entries.filter((entry) => entry.getBoundingClientRect().height > 0)
             .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top)
             .map((entry) => entry.dataset.row)""")


def _expect_order(page, keys: list[str]) -> None:
    wait_for(lambda: _shown(page) == keys, WAIT_S, interval=0.05,
             what=lambda: f"the rows {keys}; seen {_shown(page)}")


def _joined(shell, request_id: str, **want) -> dict:
    """The running entry of `request_id` once each key of `want` holds its value."""
    def matches(data: dict) -> bool:
        return any(entry["request_id"] == request_id
                   and all(entry.get(k) == v for k, v in want.items())
                   for entry in data["sessions"])

    data = kit.published(shell, "running", matches)
    return next(entry for entry in data["sessions"] if entry["request_id"] == request_id)


def _facts(page, facts: list[dict]) -> None:
    """peer's facts component reports `facts` to Home, which hands them to the row."""
    page.evaluate("facts => window.dispatchEvent(new CustomEvent('peer-facts', {detail: {facts}}))", facts)


def _opened(page, rows: tuple[str, ...] = SETTLED):
    """Home opened, with the Sessions row's list opened in place, once `rows` are the rows
    in sight and the page has settled (`press`). Home moves a row's entry when its first
    report comes, and its other parts still move the rows while their first reads are out,
    after the rows stand in order; a browser sends a click whose press and release straddle
    such a move to the rows' list, not the row."""
    page.goto("/m/ui/")
    _expect_order(page, list(rows))
    press(_line(page))
    expect(_line(page)).to_have_attribute("aria-expanded", "true")
    return _component(page)


# --- the row and the list ------------------------------------------------------------------

def test_with_nothing_running_there_is_no_row_and_a_launch_brings_it_with_its_count(
        ui_page, ui_shell, launches):
    ui_page.goto("/m/ui/")
    expect(_line(ui_page, HEALTH)).to_be_visible()
    expect(_component(ui_page)).to_be_attached()
    expect(_entry(ui_page)).to_be_hidden()
    launches.seed("planner", said=False)
    expect(_line(ui_page)).to_be_visible()
    expect(_line(ui_page).locator(".label")).to_have_text("Sessions")
    expect(_line(ui_page).locator(".fact")).to_have_text("1 running")
    expect(_line(ui_page).locator(".fact .heavy")).to_have_count(0)


def test_opened_the_list_shows_four_sessions_newest_first_then_all_sessions_with_the_count(
        ui_page, ui_shell, launches):
    ids = [launches.seed(name, said=False)[0]
           for name in ("planner", "reviewer", "curator", "coder", "critic")]
    _joined(ui_shell, ids[-1])
    component = _opened(ui_page)
    expect(_line(ui_page).locator(".fact")).to_have_text("5 running")
    expect(_line(ui_page).locator(".time")).to_have_text("Hide")
    rows = component.locator("moxi-ui-row")
    expect(rows).to_have_count(4)
    assert rows.evaluate_all("rows => rows.map((row) => row.dataset.request)") == ids[:0:-1]
    expect(component.get_by_role("link", name="All sessions (5)")).to_be_visible()
    # Each session offers `Open` and nothing else; the rows themselves do not open.
    expect(component.get_by_role("link", name="Open")).to_have_count(4)
    expect(component.get_by_role("link")).to_have_count(5)
    expect(component.get_by_role("button")).to_have_count(0)
    for row in rows.all():
        assert row.get_attribute("toggles") is None and row.get_attribute("open") is None


def test_open_goes_to_the_sessions_transcript_and_all_sessions_to_its_list(
        ui_page, ui_shell, launches):
    request_id, sid = launches.seed("planner")
    _joined(ui_shell, request_id)
    _opened(ui_page)
    press(_session(ui_page, request_id).get_by_role("link", name="Open"))
    expect(ui_page).to_have_url(re.compile(f"/m/sessions/claude/{sid}$"))
    press(_opened(ui_page).get_by_role("link", name="All sessions (1)"))
    expect(ui_page).to_have_url(re.compile(r"/m/sessions/$"))


def test_each_session_shows_its_latest_message_and_its_time_or_when_it_was_launched(
        ui_shell, ui_times, ui_browser, launches):
    ui_page = ui_times.context(ui_shell).pages[0]
    said, _ = launches.seed("planner")
    quiet, _ = launches.seed("reviewer", said=False)
    # One wait for both: a value with the first session's activity may come before the
    # second session is counted.
    kit.published(ui_shell, "running", lambda data: data["count"] == 2 and any(
        entry["request_id"] == said and entry["activity"] for entry in data["sessions"]))
    _opened(ui_page)
    row = _session(ui_page, said)
    expect(row.locator(".rest")).to_have_text(ANSWER)
    expect(row.locator(".time")).to_have_text(re.compile(f"^{HOUR}$"))
    expect(row.locator(".you")).to_have_count(0)
    expect(row.locator(".fact")).to_have_text(re.compile(f"^warm until {HOUR}, est\\.$"))
    other = _session(ui_page, quiet)
    expect(other.locator(".rest")).to_have_text("launched")
    expect(other.locator(".time")).to_have_text(re.compile(f"^{HOUR}$"))
    expect(other.locator(".fact")).to_have_count(0)
    ui_times.check(_component(ui_page))


def test_each_session_is_led_by_its_harness_mark_with_its_model_and_its_name(
        ui_page, ui_shell, launches):
    from moxi import harnesses

    stamped, _ = launches.seed("20261201-1614-hd-draft", said=False)
    _joined(ui_shell, stamped)
    _opened(ui_page)
    row = _session(ui_page, stamped)
    shown = harnesses.display_name("claude", env=ui_shell.env)
    mark = _component(ui_page).get_by_role("img", name=f"{shown} · opus")
    expect(mark).to_have_text("Cl")
    # The mark leads the row, at its first line.
    mark_box, name_box = mark.bounding_box(), row.locator(".name").bounding_box()
    assert mark_box is not None and name_box is not None
    assert mark_box["x"] + mark_box["width"] <= name_box["x"]
    assert abs((mark_box["y"] + mark_box["height"] / 2) - (name_box["y"] + name_box["height"] / 2)) < 3
    # The name loses the date and time it leads with; the tooltip keeps the whole launch.
    expect(row.locator(".name")).to_have_text("hd-draft")
    expect(row).to_have_attribute("title", f"20261201-1614-hd-draft · launch {stamped}")
    expect(row.locator(".where")).to_have_text(re.compile(r"^opus · slot 3 · "))


# --- the three cases ---------------------------------------------------------------------

def test_the_three_cases_read_in_their_order_and_the_uncovered_one_raises_the_row(
        ui_shell, ui_times, ui_browser, launches):
    ui_page = ui_times.context(ui_shell).pages[0]
    ordinary, _ = launches.seed("planner", ago_s=60)
    covered, covered_sid = launches.seed("reviewer", ago_s=120, waits=True, covered=True)
    loud, _ = launches.seed("curator", ago_s=180, waits=True)
    _joined(ui_shell, covered, covered=True)
    _joined(ui_shell, loud, waits={"kind": "subagents", "count": 1}, covered=False)
    _joined(ui_shell, ordinary, waits=None)

    ui_page.goto("/m/ui/")
    # Closed, the row leads with the loud session, heavy, and the count goes to the right
    # end; the row rises above the rows that need nothing.
    expect(_line(ui_page).locator(".fact .heavy")).to_have_text(
        re.compile(f"^curator goes cold at {HOUR}$"))
    expect(_line(ui_page).locator(".time")).to_have_text("3 running")
    _expect_order(ui_page, [ROW, PEER, HEALTH, LAUNCHES])

    component = _opened(ui_page, (ROW, PEER, HEALTH, LAUNCHES))
    # Opened, the fact is the count alone.
    expect(_line(ui_page).locator(".fact")).to_have_text("3 running")
    expect(_line(ui_page).locator(".fact .heavy")).to_have_count(0)
    rows = component.locator("moxi-ui-row")
    expect(rows).to_have_count(3)
    assert rows.evaluate_all("rows => rows.map((row) => row.dataset.request)") == [
        loud, ordinary, covered]

    row = _session(ui_page, loud)
    expect(row.locator(".fact.strong")).to_have_text(
        re.compile(f"^goes cold at {HOUR}, est\\.$"))
    expect(row.locator(".lead.strong")).to_have_text("waiting on 1 subagent")
    expect(row.locator(".rest")).to_have_text(ANSWER)

    row = _session(ui_page, ordinary)
    expect(row.locator(".fact")).to_have_text(re.compile(f"^warm until {HOUR}, est\\.$"))
    expect(row.locator(".strong")).to_have_count(0)
    expect(row.locator(".lead")).to_have_count(0)

    row = _session(ui_page, covered)
    expect(row.locator(".fact")).to_have_text("kept warm while 1 subagent runs")
    expect(row.locator(".strong")).to_have_count(0)
    expect(row.locator(".lead")).to_have_count(0)

    # A draft typed into the covered session's box: keep-warm would not nudge it, so the
    # next pass reads it uncovered and it turns loud.
    launches.drafted(covered_sid)
    row = _session(ui_page, covered)
    expect(row.locator(".fact.strong")).to_have_text(
        re.compile(f"^goes cold at {HOUR}, est\\.$"), timeout=PASS_MS)
    expect(row.locator(".lead.strong")).to_have_text("waiting on 1 subagent")


def test_facts_by_claim_name_and_mark_a_session_and_needs_drawn_leaves_the_uncovered_out(
        ui_page, ui_shell, launches):
    ordinary, _ = launches.seed("planner", ago_s=60)
    loud, _ = launches.seed("curator", ago_s=180, waits=True)
    plain = _joined(ui_shell, ordinary, waits=None)
    entry = _joined(ui_shell, loud, waits={"kind": "subagents", "count": 1}, covered=False)
    component = _opened(ui_page, (ROW, PEER, HEALTH, LAUNCHES))
    expect(component.locator("moxi-ui-row")).to_have_count(2)
    # Each report the component sends from now on, kept on the page.
    component.evaluate("""el => { window.reports = [];
        el.addEventListener('moxi-home-row', (event) => window.reports.push(event.detail)); }""")
    claim = f"{plain['harness']}/{plain['session_id']}"
    # A fact keyed by the launch id is no fact: facts are by the session's claim.
    _facts(ui_page, [{"key": ordinary, "name": "not this"}])
    expect(_session(ui_page, ordinary).locator(".name")).to_have_text("planner")
    _facts(ui_page, [{"key": claim, "name": "typed planner", "mark": "working", "words": "in a turn"},
                     {"key": f"{entry['harness']}/{entry['session_id']}", "name": "not the loud one",
                      "mark": "idle"}])
    row = _session(ui_page, ordinary)
    expect(row.locator(".name")).to_have_text("typed planner")
    expect(row.locator(".lead")).to_have_text("in a turn")
    mark = component.locator("moxi-ui-rail[data-mark='working'] moxi-ui-mark")
    expect(mark).to_have_attribute("label", "in a turn")
    expect(mark).to_have_attribute("state", "owed")
    # The uncovered session takes the typed name but keeps its own state: no mark.
    expect(_session(ui_page, loud).locator(".name")).to_have_text("not the loud one")
    expect(component.locator("moxi-ui-rail")).to_have_count(1)
    expect(_line(ui_page).locator(".fact")).to_have_text("2 running · 1 working")
    report = ui_page.evaluate("window.reports[window.reports.length - 1]")
    assert [item["key"] for item in report["items"]] == [loud]
    assert report["items"][0]["title"] == "not the loud one"
    assert report["figures"] == [{"label": entry["harness_name"], "value": 2, "harness": entry["harness"],
                                  "harness_label": entry["harness_name"]}]
    # With needs-drawn, Home draws the uncovered session: the list and the line leave it
    # out and say so, and the report still sends it.
    component.evaluate("el => el.setAttribute('needs-drawn', '')")
    expect(_session(ui_page, loud)).to_have_count(0)
    expect(component.locator("moxi-ui-row")).to_have_count(1)
    expect(_line(ui_page).locator(".fact")).to_have_text("2 running · 1 working · 1 in Needs you above")
    report = ui_page.evaluate("window.reports[window.reports.length - 1]")
    assert [item["key"] for item in report["items"]] == [loud]
    component.evaluate("el => el.removeAttribute('needs-drawn')")
    expect(_session(ui_page, loud)).to_have_count(1)


def test_home_sorts_by_need_before_order_a_waiting_session_rises_above_a_row_ordered_first(
        ui_page, ui_shell, launches):
    request_id, sid = launches.seed("planner")
    _joined(ui_shell, request_id, waits=None)
    ui_page.goto("/m/ui/")
    expect(_line(ui_page).locator(".fact")).to_have_text("1 running")
    expect(_line(ui_page, PEER).locator(".fact")).to_have_text("quiet")
    # Neither needs anything: peer's row is ordered first.
    _expect_order(ui_page, [PEER, ROW, HEALTH, LAUNCHES])
    # The session waits on a subagent while its cache is warm and nothing keeps it warm:
    # the row needs the user and rises above peer's.
    launches.sessions[sid] = kit.waiting()
    launches.turns.script(sessions=launches.sessions)
    expect(_line(ui_page).locator(".fact .heavy")).to_have_text(
        re.compile(f"^planner goes cold at {HOUR}$"), timeout=PASS_MS)
    _expect_order(ui_page, [ROW, PEER, HEALTH, LAUNCHES])


# --- nothing of the Launcher page missing ----------------------------------------------------

@pytest.mark.parametrize("size", SIZES.values(), ids=SIZES.keys())
def test_the_launcher_has_no_page_and_each_part_is_on_home_or_its_modules_row(
        ui_shell, ui_contexts, ui_width_check, launches, size):
    request_id, sid = launches.seed("planner")
    _joined(ui_shell, request_id)
    past_sid = str(uuid.uuid4())
    past = f"past-{uuid.uuid4().hex[:8]}"
    kit.seed(ui_shell, past, session_id=past_sid)
    page = ui_contexts(ui_shell, viewport=size).pages[0]
    # No page: the launcher's own address says so, and the band has no entry for it.
    page.goto("/m/launcher/")
    expect(page.locator("body")).to_contain_text("launcher has no panel")
    page.locator("#moxi-pages-button").click()
    band = page.locator("#moxi-pages")
    expect(band.locator("a[data-module=sessions]")).to_have_count(1)
    expect(band.locator("a[data-module=launcher]")).to_have_count(0)
    # Launch: Home's box, with its Options.
    piece = kit.open_home(page)
    expect(piece.locator("textarea")).to_be_visible()
    expect(piece.get_by_role("button", name="Options")).to_be_visible()
    # The launch log, with a past session's Resume into Home's box.
    launch = _launch(page, past)
    expect(launch).to_be_visible()
    press(launch.locator("button.line"))
    expect(launch.get_by_role("link", name="Resume")).to_have_attribute(
        "href", f"/m/ui/box/resume/{past_sid}")
    if size["width"] < 400:
        ui_width_check(page, width=size["width"], height=size["height"])
    # Running sessions: Home's Sessions row, whose Open goes to the Sessions page.
    _opened(page)
    press(_session(page, request_id).get_by_role("link", name="Open"))
    expect(page).to_have_url(re.compile(f"/m/sessions/claude/{sid}$"))
    # ... and the sessions block under the launcher's Components, with each one's state.
    page.goto("/m/ui/modules/launcher/components")
    block = page.locator(
        "#moxi-panel moxi-ui-modules .item[data-module=launcher] "
        ".blocks section[data-block='launcher.sessions'] moxi-launcher-sessions")
    expect(block.locator(f'li[data-session="{sid}"]')).to_be_visible()
    expect(block.locator("h2 a")).to_have_count(0)


# --- a small install -----------------------------------------------------------------------

SMALL = ("sessions", "cache", "turns", "comms")
_AVAILABLE = "import sys; from moxi import modules; print(*map(modules.available, sys.argv[1:]))"


@pytest.fixture(scope="module")
def small_shell(ui_shells, tmp_path_factory):
    """A shell that lists none of `SMALL`, whose page servers can't import them either."""
    hidden = kit.left_out(tmp_path_factory.mktemp("left-out"), *SMALL)
    return ui_shells(site=[str(hidden)], leave_out=list(SMALL))


@pytest.mark.parametrize("size", SIZES.values(), ids=SIZES.keys())
def test_without_sessions_cache_turns_or_comms_a_session_shows_when_it_was_launched(
        small_shell, ui_contexts, tmp_path, size):
    # A process the shell starts finds none of them.
    found = subprocess.run([sys.executable, "-c", _AVAILABLE, *SMALL], env=small_shell.env,
                           capture_output=True, text=True, timeout=30)
    assert found.stdout.split() == ["False"] * len(SMALL), (found.stdout, found.stderr)
    turns = kit.FakeTurns(tmp_path / "unused")
    small = Launches(small_shell, turns, tmp_path)
    try:
        # Everything the full install would read is there: a transcript, keep-warm on and
        # a clock record.
        request_id, _ = small.seed("planner", covered=True)
        # The feed's first read of the route waits for the joiner's first pass.
        status, data = kit.session(small_shell).get(RUNNING)
        assert status == 200 and data["count"] == 1, (status, data)
        entry = data["sessions"][0]
        assert (entry["cache"], entry["waits"], entry["covered"], entry["activity"]) == (
            None, None, False, None)

        page = ui_contexts(small_shell, viewport=size).pages[0]
        # This shell has no peer.
        shown = (ROW, HEALTH, LAUNCHES)
        component = _opened(page, shown)
        expect(_line(page).locator(".fact")).to_have_text("1 running")
        row = _session(page, request_id)
        expect(row.locator(".name")).to_have_text("planner")
        expect(row.locator(".where")).to_have_text("opus · slot 3 · page")
        expect(row.locator(".time")).to_have_text(re.compile(f"^{HOUR}$"))
        expect(row.locator(".rest")).to_have_text("launched")
        expect(row.locator(".fact")).to_have_count(0)
        expect(row.locator(".lead")).to_have_count(0)
        # Without sessions `Open` opens the launch's row in Home's Launches list, and
        # without turns either `All sessions` goes to that list.
        press(component.get_by_role("link", name="Open"))
        expect(page).to_have_url(re.compile(f"/m/ui/#launch-{request_id}$"))
        launch = _launch(page, request_id)
        expect(launch).to_have_attribute("data-open", "true")
        expect(launch.locator("moxi-launcher-state span.state")).to_have_attribute("data-state", "up")
        expect(launch).to_be_in_viewport()
        all_sessions = _opened(page, shown).get_by_role("link", name="All sessions (1)")
        expect(all_sessions).to_have_attribute("href", "/m/ui/#launches")
        press(all_sessions)
        expect(page).to_have_url(re.compile(r"/m/ui/#launches$"))
        expect(page.locator("moxi-launcher-launches .head")).to_be_in_viewport()
        expect(page.locator("#moxi-pages-button")).to_contain_text("Home")
    finally:
        small.close()


# --- an install without sessions, with turns -------------------------------------------------

@pytest.fixture(scope="module")
def no_sessions_shell(ui_shells, turns, tmp_path_factory):
    """A shell that lists no sessions, whose page servers can't import it, with turns."""
    hidden = kit.left_out(tmp_path_factory.mktemp("no-sessions"), "sessions")
    options = turns.options()
    return ui_shells(**{**options, "site": [*options["site"], str(hidden)]},
                     leave_out=["sessions"])


@pytest.mark.parametrize("size", SIZES.values(), ids=SIZES.keys())
def test_without_sessions_open_reads_a_launch_off_the_lists_first_page_and_all_goes_to_turns(
        no_sessions_shell, ui_contexts, turns, tmp_path, size):
    seeded = Launches(no_sessions_shell, turns, tmp_path)
    try:
        request_id, _ = seeded.seed("planner")
        # A full page of newer launches, so the running one is not on the list's first.
        for n in range(LIST_PAGE):
            kit.seed(no_sessions_shell, f"newer-{n}-{uuid.uuid4().hex[:8]}")
        page = ui_contexts(no_sessions_shell, viewport=size).pages[0]
        # This shell has no peer.
        shown = (ROW, HEALTH, LAUNCHES)
        component = _opened(page, shown)
        expect(_home(page).locator("moxi-launcher-launches li")).to_have_count(5)
        expect(_launch(page, request_id)).to_have_count(0)
        press(component.get_by_role("link", name="Open"))
        expect(page).to_have_url(re.compile(f"/m/ui/#launch-{request_id}$"))
        # The list reads it by its id and shows it opened, under the newest.
        launch = _launch(page, request_id)
        expect(launch).to_have_attribute("data-open", "true")
        expect(launch.locator("[data-field='request']")).to_have_text(f"launch {request_id}")
        expect(launch).to_be_in_viewport()
        all_sessions = _opened(page, shown).get_by_role("link", name="All sessions (1)")
        expect(all_sessions).to_have_attribute("href", "/m/turns/")
        press(all_sessions)
        expect(page).to_have_url(re.compile(r"/m/turns/$"))
    finally:
        seeded.close()
