"""The sessions running in Home's tool boxes, in a browser, through a real shell that starts
the launcher's real page server: no line with nothing running and a launch bringing one with
its box's count, a line per session newest first, where a session's name goes (where the
phone's Sessions row's `Open` goes), each session's latest message and its time, the three
cases with their words and their order, facts by a session's claim, and a session that
loses its cover turning loud. The tool boxes report no need of their own: a session
waiting on a subagent with its cache uncovered says so on its line and raises nothing.

The shell runs the fake turns in turns' place and reads the real cache and sessions over
transcripts the tests write. Each launch is a slot launch whose process is this test's own
and whose claim names it; no slots answers, and the boxes never ask slots. A launch the
fake turns lists as waiting on a subagent waits; one it does not list is ordinary. The
shell also holds `peer`, a module of the tests' own whose one Home row needs nothing, and a
facts component about sessions that reports what a test sends it, which Home hands to the
tool boxes. Each test ends its launches and waits until none runs.

At the desk's width and at 390 px, the full install has no Launcher page and no band entry
for it, and each thing that page did is on Home or the launcher's Components on the Modules
page: the box with its Options, the launch log with a past session's Resume, the tool boxes
and the sessions block. The last tests start a small install, whose shell lists neither
sessions, cache, turns nor comms, and whose page servers can't import them, and an install
without sessions that keeps turns: without sessions a session's name opens the launch's row
in Home's Launches list, read by its id when it is older than the list's first page. The
phone's Sessions row is in `test_browser_phone_running.py`.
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

#: Home's Sessions row, which the desk places and draws no line for.
ROW = "launcher.running"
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


def _tools(page):
    return _home(page).locator("moxi-launcher-tools")


def _lines(page, harness: str = "claude"):
    return _tools(page).locator(f"section.box[data-tool='{harness}'] ul.lines > li")


def _session(page, request_id: str):
    return _tools(page).locator(f"li[data-request='{request_id}']")


def _launch(page, request_id: str):
    """A launch's row in Home's Launches list."""
    return _home(page).locator(f"moxi-launcher-launches li[data-request='{request_id}']")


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


def _opened(page):
    """Home opened, once the tool boxes stand and the page has settled (`press`)."""
    page.goto("/m/ui/")
    expect(_tools(page).locator("section[aria-label='Sessions']")).to_be_visible()
    return _tools(page)


def _order(page, harness: str = "claude") -> list[str]:
    return _lines(page, harness).evaluate_all("rows => rows.map((row) => row.dataset.request)")


# --- the lines -----------------------------------------------------------------------------

def test_with_nothing_running_there_is_no_line_and_a_launch_brings_one_with_its_count(
        ui_page, ui_shell, launches):
    ui_page.goto("/m/ui/")
    expect(_tools(ui_page).locator("section[aria-label='Sessions']")).to_be_visible()
    expect(_tools(ui_page).locator("ul.lines > li")).to_have_count(0)
    # The Sessions row is the phone's: on the desk Home places it and draws no line.
    expect(_home(ui_page).locator(f".entry[data-row='{ROW}'] .row:visible")).to_have_count(0)
    request_id, _ = launches.seed("planner", said=False)
    expect(_lines(ui_page)).to_have_count(1)
    box = _tools(ui_page).locator("section.box[data-tool='claude']")
    expect(box.locator("[data-line='sub']")).to_have_text("1 running")
    expect(_session(ui_page, request_id).locator(".n > :first-child")).to_have_text("planner")
    expect(_session(ui_page, request_id).locator(".s")).to_have_text("running")
    expect(_session(ui_page, request_id).locator(".s.heavy")).to_have_count(0)


def test_five_sessions_draw_five_lines_newest_first_each_name_a_link_and_nothing_else(
        ui_page, ui_shell, launches):
    ids = [launches.seed(name, said=False)[0]
           for name in ("planner", "reviewer", "curator", "coder", "critic")]
    _joined(ui_shell, ids[-1])
    tools = _opened(ui_page)
    expect(_lines(ui_page)).to_have_count(5)
    assert _order(ui_page) == ids[::-1]
    expect(tools.locator("section.box[data-tool='claude'] [data-line='sub']")).to_have_text("5 running")
    # Each line's name is its one link and Rename its one button; the lines themselves do
    # not open.
    expect(_lines(ui_page).locator(".n a")).to_have_count(5)
    expect(_lines(ui_page).get_by_role("link")).to_have_count(5)
    expect(_lines(ui_page).get_by_role("button")).to_have_count(5)
    expect(_lines(ui_page).get_by_role("button", name=re.compile(r"^Rename "))).to_have_count(5)


def test_a_sessions_name_goes_to_its_transcript(ui_page, ui_shell, launches):
    request_id, sid = launches.seed("planner")
    _joined(ui_shell, request_id)
    _opened(ui_page)
    link = _session(ui_page, request_id).locator(".n a")
    expect(link).to_have_attribute("href", f"/m/sessions/claude/{sid}")
    press(link)
    expect(ui_page).to_have_url(re.compile(f"/m/sessions/claude/{sid}$"))


def test_each_session_shows_its_latest_message_and_the_time_since_or_a_stand_in(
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
    expect(row.locator(".w .x60")).to_have_text(ANSWER)
    expect(row.locator(".w")).to_have_attribute("title", ANSWER)
    expect(row.locator(".t")).to_have_text(re.compile(r"^(now|\d+m ago)$"))
    expect(row.locator(".t")).to_have_attribute("title", re.compile(r"^last message "))
    other = _session(ui_page, quiet)
    expect(other.locator(".w")).to_have_count(0)
    expect(other.locator(".t")).to_have_text("—")
    expect(other.locator(".t")).to_have_attribute("title", "No message read yet")
    ui_times.check(_tools(ui_page))


def test_each_box_is_led_by_its_harness_mark_and_a_line_by_its_name(
        ui_page, ui_shell, launches):
    from moxi import harnesses

    stamped, _ = launches.seed("20261201-1614-hd-draft", said=False)
    _joined(ui_shell, stamped)
    _opened(ui_page)
    shown = harnesses.display_name("claude", env=ui_shell.env)
    box = _tools(ui_page).locator("section.box[data-tool='claude']")
    expect(box.locator("h2")).to_have_text(shown)
    expect(box.locator(".head moxi-ui-harness")).to_have_text("Cl")
    # The name loses the date and time it leads with; the tooltip keeps the whole launch.
    row = _session(ui_page, stamped)
    expect(row.locator(".n > :first-child")).to_have_text("hd-draft")
    expect(row.locator(".n a")).to_have_attribute("title", re.compile(r"20261201-1614-hd-draft"))


# --- the three cases ---------------------------------------------------------------------

def test_the_three_cases_read_in_their_order_and_the_uncovered_one_says_when_it_goes_cold(
        ui_shell, ui_times, ui_browser, launches):
    ui_page = ui_times.context(ui_shell).pages[0]
    reports = """window.toolsReports = [];
window.addEventListener("moxi-home-row", (event) => {
  if (event.composedPath()[0].localName === "moxi-launcher-tools") window.toolsReports.push(event.detail);
}, true);"""
    ui_page.add_init_script(reports)
    ordinary, _ = launches.seed("planner", ago_s=60)
    covered, covered_sid = launches.seed("reviewer", ago_s=120, waits=True, covered=True)
    loud, _ = launches.seed("curator", ago_s=180, waits=True)
    _joined(ui_shell, covered, covered=True)
    _joined(ui_shell, loud, waits={"kind": "subagents", "count": 1}, covered=False)
    _joined(ui_shell, ordinary, waits=None)

    _opened(ui_page)
    expect(_lines(ui_page)).to_have_count(3)
    # The waiting one first, then the one that goes cold, then the ordinary one.
    wait_for(lambda: _order(ui_page) == [covered, loud, ordinary], WAIT_S, interval=0.05,
             what=lambda: f"the lines in order; seen {_order(ui_page)}")

    row = _session(ui_page, loud)
    expect(row.locator(".s.heavy")).to_have_text(re.compile(f"^goes cold {HOUR}$"))
    expect(row.locator(".s")).to_have_attribute("title", re.compile(r"^waiting on 1 subagent(, est\.)?$"))
    expect(row.locator(".w .x60")).to_have_text(ANSWER)

    row = _session(ui_page, covered)
    expect(row.locator(".s.heavy")).to_have_text("waiting")
    expect(row.locator(".s")).to_have_attribute("title", "waiting on 1 subagent, kept warm")

    row = _session(ui_page, ordinary)
    expect(row.locator(".s")).to_have_text("running")
    expect(row.locator(".s.heavy")).to_have_count(0)
    # The boxes report no need: the line says it.
    report = ui_page.evaluate("window.toolsReports[window.toolsReports.length - 1]")
    assert report["needs"] == 0 and report["parts"] == [], report

    # A draft typed into the covered session's box: keep-warm would not nudge it, so the
    # next pass reads it uncovered and it turns loud.
    launches.drafted(covered_sid)
    row = _session(ui_page, covered)
    expect(row.locator(".s.heavy")).to_have_text(re.compile(f"^goes cold {HOUR}$"), timeout=PASS_MS)
    ui_times.check(_tools(ui_page))


def test_facts_by_claim_name_and_mark_a_session_and_the_uncovered_one_keeps_its_own_state(
        ui_page, ui_shell, launches):
    ordinary, _ = launches.seed("planner", ago_s=60)
    loud, _ = launches.seed("curator", ago_s=180, waits=True)
    plain = _joined(ui_shell, ordinary, waits=None)
    entry = _joined(ui_shell, loud, waits={"kind": "subagents", "count": 1}, covered=False)
    _opened(ui_page)
    expect(_lines(ui_page)).to_have_count(2)
    claim = f"{plain['harness']}/{plain['session_id']}"
    # A fact keyed by the launch id is no fact: facts are by the session's claim.
    _facts(ui_page, [{"key": ordinary, "name": "not this"}])
    expect(_session(ui_page, ordinary).locator(".n > :first-child")).to_have_text("planner")
    _facts(ui_page, [{"key": claim, "name": "typed planner", "mark": "working", "words": "in a turn"},
                     {"key": f"{entry['harness']}/{entry['session_id']}", "name": "not the loud one",
                      "mark": "idle"}])
    row = _session(ui_page, ordinary)
    expect(row.locator(".n > :first-child")).to_have_text("typed planner")
    expect(row.locator(".s")).to_have_text("in a turn")
    expect(row.locator(".t")).to_have_text("now")
    # The uncovered session takes the typed name but keeps its own state.
    loud_row = _session(ui_page, loud)
    expect(loud_row.locator(".n > :first-child")).to_have_text("not the loud one")
    expect(loud_row.locator(".s.heavy")).to_have_text(re.compile(r"^goes cold"))
    # The one that goes cold stays above the one in a turn.
    wait_for(lambda: _order(ui_page) == [loud, ordinary], WAIT_S,
             interval=0.05, what=lambda: f"the lines; seen {_order(ui_page)}")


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
    expect(launch.get_by_role("link", name="Resume")).to_have_attribute(
        "href", f"/m/ui/box/resume/{past_sid}")
    if size["width"] < 400:
        ui_width_check(page, width=size["width"], height=size["height"])
    # Running sessions: Home's tool boxes, where a session's name goes to the Sessions page.
    _opened(page)
    press(_session(page, request_id).locator(".n a"))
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
        _opened(page)
        expect(_tools(page).locator("section.box[data-tool='claude'] [data-line='sub']")).to_have_text(
            "1 running")
        row = _session(page, request_id)
        expect(row.locator(".n > :first-child")).to_have_text("planner")
        expect(row.locator(".t")).to_have_text("—")
        expect(row.locator(".s")).to_have_text("running")
        expect(row.locator(".w")).to_have_count(0)
        expect(row.locator(".c")).to_have_text("")
        # Without sessions a session's name opens the launch's row in Home's Launches list.
        press(row.locator(".n a"))
        expect(page).to_have_url(re.compile(f"/m/ui/#launch-{request_id}$"))
        launch = _launch(page, request_id)
        expect(launch).to_have_attribute("data-open", "true")
        expect(launch.locator("moxi-launcher-state span.state")).to_have_attribute("data-state", "up")
        expect(launch).to_be_in_viewport()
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
        _opened(page)
        expect(_home(page).locator("moxi-launcher-launches li")).to_have_count(5)
        expect(_launch(page, request_id)).to_have_count(0)
        press(_session(page, request_id).locator(".n a"))
        expect(page).to_have_url(re.compile(f"/m/ui/#launch-{request_id}$"))
        # The list reads it by its id and shows it opened, under the newest.
        launch = _launch(page, request_id)
        expect(launch).to_have_attribute("data-open", "true")
        expect(launch.locator("[data-field='request']")).to_have_text(f"launch {request_id}")
        expect(launch).to_be_in_viewport()
    finally:
        seeded.close()
