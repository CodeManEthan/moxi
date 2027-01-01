"""Home's Launches section in a browser, through a real shell that starts the launcher's real
page server: the contract check on the component; the section last on Home's desk, with no
line of Home's, under its own full-width heading with today's count, `the newest that
ended`, and `All launches` and `Past sessions` at its right; each launch's time, name,
preset, harness, model, effort and state word, a failed one's reason in the error colour;
an opened launch's where, folder, request id, reason and, for a live one, its state cell
going red; the address that opens a launch, on Home's first read and as Home stands, one
older than the rows read among them, and a running one, which the list of ended launches
shows only so; `All launches` reading older pages in place, and keeping a row a new launch
pushes off the newest page; `Resume` at the end of an ended launch's line, open or not, and
`Run again` after it on an ended launch the reader may run again, which opens the box on
that launch and posts nothing; the section at 1280 and 390 px, with both links at 1440 and
1920 too; and a small install, with no sessions, projects, comms or slots, at both widths.

Every test seeds launches of its own in the shell's one launch log and looks only at
those, so a test never counts on the log being empty. The phone, through the gateway, is
in `test_browser_phone_running.py`.
"""

from __future__ import annotations

import re
import subprocess
import sys
import uuid
from datetime import datetime, time as day_time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from moxi import harnesses
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import store
Days = pytest.importorskip("moxi_ui.testing.days", reason="ui is not installed").Days

pytest.importorskip("moxi_ui.testing", reason="ui is not installed")
#: Clicks once no read that decides the page's layout is out: Home's parts move its rows
#: while their first reads are out, and a click that straddles a move misses its target.
press = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").press

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="a launch's process is read through the process table")]

ROW = "launcher.launches"
#: A time of day as a browser's locale writes it.
HOUR = r"\d{1,2}[:.]\d{2}(\s?[AaPp][Mm])?"
#: The rows one page of the launch log holds.
PAGE = 50
#: How far apart two edges that touch may read: a browser reports a box's edges as floats
#: (Firefox's in its own layout units), so a box that starts where another ends can read a
#: hair before that end.
EDGE_PX = 0.5


def _id(name: str) -> str:
    return f"{name}-{uuid.uuid4().hex[:8]}"


def _stamp(at: datetime) -> str:
    return at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def seed(shell, name: str, *, state: str = "started", live: bool = False, reason: str | None = None,
         at: datetime | None = None, again: bool = False, **more) -> str:
    """A launch named `name` from the project preset `kestrel` on opus at high effort: one
    that started, live or ended, as `kit.seed` makes it, or one left `spawning` or
    `failed` with `reason`, written at `at`. With `again` the shell's own actor made it and
    it recorded its sources, so the reader may run it again unless it is of a kind that
    can't. Returns its request id."""
    request_id = _id(name)
    values = {"name": name, "effort": "high"}
    if again:
        more = {"by": kit.actor(shell), **more}
        values = {**values, "sources": {"harness": "request"}, **more.pop("values", {})}
    if state == "started":
        kit.seed(shell, request_id, live=live, values=values, cwd="/work/kestrel", **more)
        with kit.launch_log(shell) as conn:
            conn.execute("UPDATE launches SET preset_kind = 'project', preset_name = 'kestrel' "
                         "WHERE request_id = ?", (request_id,))
            if at is not None:
                stamp = _stamp(at)
                conn.execute("UPDATE launches SET created_at = ?, updated_at = ? "
                             "WHERE request_id = ?", (stamp, stamp, request_id))
        return request_id
    with kit.launch_log(shell) as conn:
        store.insert(conn, request_id=request_id, by=more.get("by", "ann"), harness="claude", target="slot",
                     slot="3", cwd="/work/kestrel", values={"model": "opus", **values},
                     argv=["claude"], env={}, posture="operator", session_id=str(uuid.uuid4()),
                     preset_kind="project", preset_name="kestrel",
                     at=None if at is None else _stamp(at))
        if state == "failed":
            store.set_state(conn, request_id, "failed", reason=reason)
    return request_id


def _live(request_id: str):
    """A `sessions` check: `request_id`'s launch is live."""
    return lambda data: any(row["request_id"] == request_id for row in data["sessions"])


@pytest.fixture
def ended(ui_shell):
    """The live launches a test seeds, ended when it ends."""
    ids: list[str] = []
    yield ids
    kit.end(ui_shell, *ids)


def _home(page):
    return page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")


def _component(page):
    """The Launches section, last on the desk."""
    return _home(page).locator("[data-section='log'] moxi-launcher-launches")


def _launch(page, request_id: str):
    return _component(page).locator(f"li[data-request='{request_id}']")


def _sections(page) -> list[str]:
    """Home's desk sections in sight, top first."""
    return _home(page).locator("[data-section]").evaluate_all(
        """found => found.filter((section) => section.getBoundingClientRect().height > 0)
             .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top)
             .map((section) => section.dataset.section)""")


# --- the contract ---------------------------------------------------------------------------

def test_the_launches_row_keeps_the_contract_and_shows_a_failure_in_the_error_colour(
        ui_shell, ui_page, ui_component_check):
    failed = seed(ui_shell, "contract", state="failed", reason="slots refused the slot")
    check = ui_component_check(ui_page, "launcher", "launches", {},
                               tokens=("text-dim", "error"), keep=True)
    assert check.element == "moxi-launcher-launches"
    assert any(url.endswith("/m/launcher/api/launches") for url in check.requests), check.requests
    row = check.locator.locator(f"li[data-request='{failed}']")
    expect(row.locator("[data-field='state']")).to_have_text("failed")
    reason = row.locator("[data-field='reason']")
    expect(reason).to_have_text("slots refused the slot")
    kit.assert_colour(reason, "error")
    kit.assert_colour(row.locator("[data-field='state']"), "error")


# --- the row and its launches ---------------------------------------------------------------

def test_the_section_is_last_under_its_own_heading_and_counts_today(
        ui_shell, ui_times, ui_browser, ended):
    ui_page = ui_times.context(ui_shell).pages[0]
    kit.wait_for_day(ui_times.zone)
    seed(ui_shell, "counted")
    ui_page.goto("/m/ui/")
    heading = _component(ui_page).get_by_role("heading")
    expect(heading).to_have_text(re.compile(r"^Launches\s*\d+\+? today, the newest that ended$"))
    expect(heading.locator("[data-line='count']")).to_have_text(
        re.compile(r"^\d+\+? today, the newest that ended$"))
    # Bare: Home draws no line, and the list shows under the heading.
    expect(_home(ui_page).locator(f".entry[data-row='{ROW}'] .row:visible")).to_have_count(0)
    first = _component(ui_page).locator("li").first
    expect(first).to_be_visible()
    # The heading and the rows take the full width the tool boxes take.
    tools = _home(ui_page).locator("moxi-launcher-tools").bounding_box()
    for box in (_component(ui_page).locator(".head").bounding_box(), first.bounding_box()):
        assert box["x"] <= tools["x"] + 2 and box["x"] + box["width"] >= tools["x"] + tools["width"] - 2, (box, tools)
    shown = _sections(ui_page)
    assert shown[-1] == "log" and "tools" in shown, shown


def test_each_launch_shows_its_time_name_how_and_state_word(ui_shell, ui_times, ui_browser, ended):
    ui_page = ui_times.context(ui_shell).pages[0]
    kit.wait_for_day(ui_times.zone)
    running = seed(ui_shell, "kestrel-lead", live=True, identity="kestrel-lead")
    ended.append(running)
    gone = seed(ui_shell, "kestrel-helper")
    failed = seed(ui_shell, "kestrel-worker-1", state="failed", reason="occupied")
    stale = seed(ui_shell, "kestrel-worker-2", state="spawning",
                 at=datetime.now(timezone.utc) - timedelta(hours=2))
    kit.published(ui_shell, "sessions", _live(running))
    # The list shows launches that ended; its address shows the running one.
    ui_page.goto(f"/m/ui/#launch-{running}")
    row = _launch(ui_page, running)
    expect(row.locator(".time")).to_have_text(re.compile(f"^{HOUR}$"))
    ui_times.check(_component(ui_page))
    expect(row.locator(".name")).to_have_text("kestrel-lead")
    shown = harnesses.display_name("claude", env=ui_shell.env)
    expect(row.locator(".how")).to_have_text(f"project preset kestrel · {shown} · opus · high")
    # The row is led by the harness's mark, after its time and before its name.
    mark = row.get_by_role("img", name=f"{shown} · opus")
    expect(mark).to_have_text("Cl")
    time_box, mark_box, name_box = (found.bounding_box() for found in (
        row.locator(".time"), mark, row.locator(".name")))
    assert time_box["x"] + time_box["width"] <= mark_box["x"] + EDGE_PX, (time_box, mark_box)
    assert mark_box["x"] + mark_box["width"] <= name_box["x"] + EDGE_PX, (mark_box, name_box)
    expect(row.locator("[data-field='state']")).to_have_text("running")
    expect(_launch(ui_page, gone).locator("[data-field='state']")).to_have_text("ended")
    expect(_launch(ui_page, failed).locator("[data-field='state']")).to_have_text("failed")
    expect(_launch(ui_page, failed).locator("[data-field='reason']")).to_have_text("occupied")
    # The stale one is two hours old, which may be older than the newest five: its
    # address shows it.
    ui_page.goto(f"/m/ui/#launch-{stale}")
    expect(_launch(ui_page, stale).locator("[data-field='state']")).to_have_text("spawning (stale)")


def test_a_live_launch_never_reads_ended_while_the_live_states_are_out_or_failed(
        ui_shell, ui_page, ended):
    running = seed(ui_shell, "slow-states", live=True)
    ended.append(running)
    held, failing = [], []

    def hold(route):
        # Held unanswered at first; once `failing`, each read of them fails.
        if failing:
            route.fulfill(status=500, body="{}")
        else:
            held.append(route)

    ui_page.route("**/m/launcher/api/state*", hold)
    ui_page.goto(f"/m/ui/#launch-{running}")
    state = _launch(ui_page, running).locator("[data-field='state']")
    # The live launches' states have not answered: the row's own run says running.
    expect(state).to_have_text("running")
    assert held, "the page read no /api/state"
    # A failed read of them leaves it so.
    failing.append(True)
    for route in held:
        route.fulfill(status=500, body="{}")
    expect(state).to_have_text("running")
    # Once they answer, it still reads running.
    ui_page.unroute("**/m/launcher/api/state*")
    ui_page.reload()
    expect(_launch(ui_page, running).locator("[data-field='state']")).to_have_text("running")


def test_a_command_launch_reads_running_while_it_runs_and_ended_after(ui_shell, ui_page, ended):
    command = seed(ui_shell, "make-check", live=True, harness="command", target="headless")
    ended.append(command)
    ui_page.goto(f"/m/ui/#launch-{command}")
    state = _launch(ui_page, command).locator("[data-field='state']")
    expect(state).to_have_text("running")
    kit.end(ui_shell, command)
    expect(state).to_have_text("ended")


def test_a_launchs_time_is_the_settings_exactly(ui_shell, ui_times, ui_browser, ended):
    ui_page = ui_times.context(ui_shell).pages[0]
    days = Days(zone=ui_times.zone)
    at = datetime.combine(days.today(), day_time(19, 12), tzinfo=ZoneInfo(ui_times.zone))
    fixed = seed(ui_shell, "fixed-at", state="spawning", at=at)
    with kit.launch_log(ui_shell) as conn:
        store.set_state(conn, fixed, "started")
    # Past 19:12 in that zone, the other tests' launches may push it out of the newest
    # five: its address shows it.
    ui_page.goto(f"/m/ui/#launch-{fixed}")
    row = _launch(ui_page, fixed)
    expect(row.locator(".time")).to_have_text(
        "7:12 PM" if ui_times.clock == "12-hour" else "19:12")
    ui_times.check(_component(ui_page))


def test_an_opened_launch_shows_where_it_ran_its_id_and_its_state_cell_going_red(
        ui_shell, ui_page, ended):
    running = seed(ui_shell, "opened", live=True, identity="kestrel-lead")
    ended.append(running)
    kit.published(ui_shell, "sessions", _live(running))
    # The list shows launches that ended; its address shows the running one, opened.
    ui_page.goto(f"/m/ui/#launch-{running}")
    row = _launch(ui_page, running)
    line = row.locator("button.line")
    expect(line).to_have_attribute("aria-expanded", "true")
    press(line)
    expect(line).to_have_attribute("aria-expanded", "false")
    expect(row.locator("[data-field='cwd']")).to_have_count(0)
    press(line)
    expect(line).to_have_attribute("aria-expanded", "true")
    expect(row.locator("[data-field='where']")).to_have_text("slot 3 · kestrel-lead")
    expect(row.locator("[data-field='cwd']")).to_have_text("/work/kestrel")
    expect(row.locator("[data-field='request']")).to_have_text(f"launch {running}")
    chip = row.locator("moxi-launcher-state span.state")
    expect(chip).to_have_attribute("data-red", "false")
    kit.failed_run(ui_shell, running)
    expect(chip).to_have_attribute("data-red", "true")
    expect(chip).to_have_text("failed")
    kit.assert_colour(chip, "error")
    press(line)
    expect(row.locator("[data-field='cwd']")).to_have_count(0)


# --- addresses ------------------------------------------------------------------------------

def test_an_address_opens_its_launch_on_the_first_read_and_as_home_stands(ui_shell, ui_page):
    first = seed(ui_shell, "addressed")
    ui_page.goto(f"/m/ui/#launch-{first}")
    row = _launch(ui_page, first)
    expect(row).to_have_attribute("data-open", "true")
    expect(row.locator("[data-field='request']")).to_have_text(f"launch {first}")
    # Home as it stands: a launch that arrives by push, then a new address that names it.
    second = seed(ui_shell, "addressed-later")
    expect(_launch(ui_page, second)).to_be_visible()
    ui_page.evaluate("(hash) => { location.hash = hash; }", f"#launch-{second}")
    expect(_launch(ui_page, second)).to_have_attribute("data-open", "true")
    expect(_launch(ui_page, second).locator("button.line")).to_be_focused()


def test_an_address_older_than_the_rows_read_is_read_by_its_id_and_all_launches_reads_older_pages(
        ui_shell, ui_page):
    old = seed(ui_shell, "long-ago", state="spawning",
               at=datetime.now(timezone.utc) - timedelta(days=400))
    newer = [seed(ui_shell, f"newer-{n}") for n in range(PAGE)]
    ui_page.goto(f"/m/ui/#launch-{old}")
    row = _launch(ui_page, old)
    expect(row).to_have_attribute("data-open", "true")
    expect(row.locator("[data-field='request']")).to_have_text(f"launch {old}")
    # A date, with its year, in place of a time of day.
    expect(row.locator(".time")).not_to_have_text(re.compile(f"^{HOUR}$"))
    # The newest five, then the addressed one.
    expect(_component(ui_page).locator("li")).to_have_count(6)
    # An address that names no launch says so.
    ui_page.evaluate("() => { location.hash = '#launch-no-such-launch'; }")
    expect(_component(ui_page).locator("[data-line='missing']")).to_have_text(
        "No launch no-such-launch is in the launch log yet.")
    # All launches shows every launch read and reads the next page in place.
    ui_page.goto("/m/ui/")
    head = _component(ui_page).locator(".head")
    button = head.get_by_role("button", name="All launches")
    expect(head).to_be_visible()
    expect(button).to_be_visible()
    expect(head.get_by_role("link", name="Past sessions")).to_be_visible()
    # Read all three boxes together because sections above Launches can still move them.
    heading, at, past = head.evaluate(
        """head => [
            head,
            head.querySelector('button[data-act="all"]'),
            head.querySelector('a[data-act="past"]'),
        ].map(element => element.getBoundingClientRect().toJSON())"""
    )
    assert heading["y"] <= at["y"] <= heading["y"] + heading["height"], (at, heading)
    assert at["x"] + at["width"] <= past["x"], (at, past)
    assert past["x"] + past["width"] >= heading["x"] + heading["width"] - 4, (past, heading)
    expect(_launch(ui_page, newer[0])).to_have_count(0)
    reading = _component(ui_page).locator("button[data-act='all']:disabled")
    for _ in range(10):
        press(button)
        expect(reading).to_have_count(0)
        if _launch(ui_page, old).count():
            break
    expect(_launch(ui_page, newer[0])).to_be_visible()
    expect(_launch(ui_page, old).locator("[data-field='state']")).to_have_text("spawning (stale)")
    # A launch made now pushes the newest page's oldest row off it; that row stays listed.
    shown = _component(ui_page).locator("li").evaluate_all("rows => rows.map((row) => row.dataset.request)")
    arrived = seed(ui_shell, "arrived")
    expect(_launch(ui_page, arrived)).to_be_visible()
    expect(_component(ui_page).locator("li")).to_have_count(len(shown) + 1)
    for request_id in shown:
        expect(_launch(ui_page, request_id)).to_have_count(1)


# --- widths ---------------------------------------------------------------------------------

@pytest.mark.parametrize("width", [1280, 390])
def test_the_row_fits_the_desk_and_a_narrow_window(ui_shell, ui_page, ui_width_check, width):
    long = seed(ui_shell, "a-launch-with-a-rather-long-name-indeed", state="failed",
                reason="slots refused the slot: " + "a very long reason " * 8)
    ui_page.set_viewport_size({"width": width, "height": 900})
    ui_page.goto(f"/m/ui/#launch-{long}")
    row = _launch(ui_page, long)
    expect(row).to_have_attribute("data-open", "true")
    ui_width_check(ui_page, width=width)


#: Each shown launch: whether its time's text ends before its name's text starts, and the
#: time. The text's own extent, not its cell's: a cell too narrow for its text keeps its
#: width and lets the text run past it.
_CLEAR = """rows => rows.map((row) => {
  const extent = (node) => { const range = document.createRange(); range.selectNodeContents(node);
                             return range.getBoundingClientRect(); };
  const time = row.querySelector('.time');
  return [extent(time).right <= extent(row.querySelector('.name')).left, time.textContent];
})"""


@pytest.mark.parametrize("width", [1280, 390])
def test_the_time_never_runs_into_the_name_in_either_clock_or_with_a_date(
        ui_shell, ui_times, ui_browser, width):
    kit.wait_for_day(ui_times.zone)
    today = seed(ui_shell, "kestrel-lead")
    dated = seed(ui_shell, "kestrel-worker-2", state="spawning",
                 at=datetime.now(timezone.utc) - timedelta(days=400))
    page = ui_times.context(ui_shell).pages[0]
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"/m/ui/#launch-{dated}")
    expect(_launch(page, today)).to_be_visible()
    expect(_launch(page, dated).locator(".time")).to_have_text(re.compile(r"\d{4}"))
    if ui_times.clock == "12-hour":
        expect(_launch(page, today).locator(".time")).to_have_text(re.compile(r"[AP]M$"))
    else:
        expect(_launch(page, today).locator(".time")).to_have_text(re.compile(r"^\d{2}:\d{2}$"))
    clear = _component(page).locator("li").evaluate_all(_CLEAR)
    assert clear and all(ok for ok, _ in clear), clear


# --- a small install ------------------------------------------------------------------------

SMALL = ("sessions", "cache", "turns", "comms", "projects", "slots")
_AVAILABLE = "import sys; from moxi import modules; print(*map(modules.available, sys.argv[1:]))"


@pytest.fixture(scope="module")
def small_shell(ui_shells, tmp_path_factory):
    """A shell that lists none of `SMALL`, whose page servers can't import them either."""
    hidden = kit.left_out(tmp_path_factory.mktemp("left-out"), *SMALL)
    return ui_shells(site=[str(hidden)], leave_out=list(SMALL))


@pytest.mark.parametrize("width", [1280, 390])
def test_a_small_install_shows_the_row_with_each_launch_and_its_live_state(small_shell, ui_contexts,
                                                                          ui_width_check, width):
    found = subprocess.run([sys.executable, "-c", _AVAILABLE, *SMALL], env=small_shell.env,
                           capture_output=True, text=True, timeout=30)
    assert found.stdout.split() == ["False"] * len(SMALL), (found.stdout, found.stderr)
    running = seed(small_shell, "small-live", live=True)
    failed = seed(small_shell, "small-failed", state="failed", reason="occupied")
    try:
        kit.published(small_shell, "sessions", _live(running))
        page = ui_contexts(small_shell).pages[0]
        page.set_viewport_size({"width": width, "height": 900})
        page.goto(f"/m/ui/#launch-{running}")
        expect(_component(page).get_by_role("heading")).to_have_text(re.compile(r"^Launches"))
        row = _launch(page, running)
        expect(row.locator("[data-field='state']")).to_have_text("running")
        expect(row.locator("moxi-launcher-state span.state")).to_have_attribute("data-red", "false")
        expect(_launch(page, failed).locator("[data-field='reason']")).to_have_text("occupied")
        assert _sections(page)[-1] == "log"
        ui_width_check(page, width=width)
    finally:
        kit.end(small_shell, running)


# --- Resume ---------------------------------------------------------------------------------

def _launch_count(shell) -> int:
    with kit.launch_log(shell) as conn:
        return conn.execute("SELECT COUNT(*) FROM launches").fetchone()[0]


def _resume_posts(page) -> list[str]:
    sent: list[str] = []

    def see(request) -> None:
        if request.method == "POST" and request.url.endswith("/m/launcher/api/resume"):
            sent.append(request.post_data or "")

    page.on("request", see)
    return sent


def _expect_resume_after_request(row, sid: str) -> None:
    # One stale live-session push can briefly redraw a newly ended row as running: one
    # retrying assertion, after that redraw, on the link at the end of the line.
    link = row.locator("button.line + .act [data-act='resume']")
    expect(link).to_be_visible()
    expect(link).to_have_attribute("href", f"/m/ui/box/resume/{sid}")


@pytest.mark.parametrize("width", [1280, 390])
def test_resume_on_an_ended_row_opens_the_box_without_launching(ui_shell, ui_page, ui_width_check,
                                                                ended, width):
    sid = str(uuid.uuid4())
    held_sid = str(uuid.uuid4())
    running = seed(ui_shell, "res-live", live=True)
    ended.append(running)
    failed = seed(ui_shell, "res-failed", state="failed", reason="occupied")
    headless = seed(ui_shell, "res-headless", target="headless")
    older_held = seed(ui_shell, "res-older", session_id=held_sid)
    newer_holder = seed(ui_shell, "res-holder", session_id=held_sid, resume_of=older_held)
    resumable = seed(ui_shell, "res-ended", session_id=sid)
    kit.published(ui_shell, "sessions", _live(running))
    sent = _resume_posts(ui_page)
    ui_page.set_viewport_size({"width": width, "height": 900})
    ui_page.goto("/m/ui/")

    # The closed line ends in Resume, a small button 26 px high; opened, it keeps it.
    row = _launch(ui_page, resumable)
    expect(row).to_be_visible()
    _expect_resume_after_request(row, sid)
    assert round(row.get_by_role("link", name="Resume").bounding_box()["height"]) == 26
    press(row.locator("button.line"))
    expect(row).to_have_attribute("data-open", "true")
    _expect_resume_after_request(row, sid)
    ui_width_check(ui_page, width=width)

    # Non-resumable rows show no Resume when opened.
    for req in (running, failed, headless, older_held):
        ui_page.evaluate("(hash) => { location.hash = hash; }", f"#launch-{req}")
        other = _launch(ui_page, req)
        expect(other).to_have_attribute("data-open", "true")
        expect(other.get_by_role("link", name="Resume")).to_have_count(0)
    # The newer resume holding that session is resumable.
    ui_page.evaluate("(hash) => { location.hash = hash; }", f"#launch-{newer_holder}")
    _expect_resume_after_request(_launch(ui_page, newer_holder), held_sid)

    # Pressing Resume opens Home's box in resume state with no /api/resume post and no new row.
    _expect_resume_after_request(row, sid)
    before_rows = _launch_count(ui_shell)
    press(row.get_by_role("link", name="Resume"))
    expect(ui_page).to_have_url(re.compile(rf"/m/ui/box/resume/{re.escape(sid)}$"))
    box = kit.home_prompt(ui_page)
    expect(box.locator("[data-box='resume']")).to_be_visible()
    expect(box.locator(".go")).to_be_enabled()
    assert sent == []
    assert _launch_count(ui_shell) == before_rows


def test_addressed_and_older_page_launches_join_sessions_for_resume(ui_shell, ui_page):
    old_sid = str(uuid.uuid4())
    old = seed(ui_shell, "old-resumable", session_id=old_sid,
               at=datetime.now(timezone.utc) - timedelta(days=400))
    for n in range(PAGE):
        seed(ui_shell, f"page-fill-{n}")
    sent = _resume_posts(ui_page)

    # Addressed off the first page: read via /api/sessions?request=.
    ui_page.goto(f"/m/ui/#launch-{old}")
    row = _launch(ui_page, old)
    expect(row).to_have_attribute("data-open", "true")
    _expect_resume_after_request(row, old_sid)

    # Cross-page join via All launches: /api/sessions?before= matches /api/launches?before=.
    sessions_before: list[str] = []
    launches_before: list[str] = []

    def track(request) -> None:
        if "/m/launcher/api/sessions?before=" in request.url:
            sessions_before.append(request.url.split("?", 1)[1])
        elif "/m/launcher/api/launches?before=" in request.url:
            launches_before.append(request.url.split("?", 1)[1])

    ui_page.on("request", track)
    ui_page.goto("/m/ui/")
    button = _component(ui_page).get_by_role("button", name="All launches")
    reading = _component(ui_page).locator("button[data-act='all']:disabled")
    for _ in range(10):
        press(button)
        expect(reading).to_have_count(0)
        if _launch(ui_page, old).count():
            break
    assert sessions_before and set(launches_before) <= set(sessions_before), (launches_before, sessions_before)
    older_row = _launch(ui_page, old)
    _expect_resume_after_request(older_row, old_sid)
    before_rows = _launch_count(ui_shell)
    press(older_row.get_by_role("link", name="Resume"))
    expect(ui_page).to_have_url(re.compile(rf"/m/ui/box/resume/{re.escape(old_sid)}$"))
    expect(kit.home_prompt(ui_page).locator("[data-box='resume']")).to_be_visible()
    assert sent == [] and _launch_count(ui_shell) == before_rows


def test_resume_updates_when_a_launch_ends_or_is_resumed_and_hides_on_failed_read(
        ui_shell, ui_page, ended):
    sid = str(uuid.uuid4())
    running = seed(ui_shell, "will-end", live=True, session_id=sid)
    ended.append(running)
    kit.published(ui_shell, "sessions", _live(running))
    ui_page.goto(f"/m/ui/#launch-{running}")
    row = _launch(ui_page, running)
    expect(row.locator("[data-field='state']")).to_have_text("running")
    expect(row.get_by_role("link", name="Resume")).to_have_count(0)

    # Ending the process turns the row from running to ended and re-reads /api/sessions.
    kit.end(ui_shell, running)
    expect(row.locator("[data-field='state']")).to_have_text("ended")
    _expect_resume_after_request(row, sid)

    # A new launch resuming the same session makes the earlier launch held_by and drops its Resume.
    resumed = seed(ui_shell, "resumed-it", session_id=sid, resume_of=running)
    expect(_launch(ui_page, resumed)).to_be_visible()
    expect(row.get_by_role("link", name="Resume")).to_have_count(0)

    # A failed /api/sessions read draws no Resume and no error line.
    ui_page.route("**/m/launcher/api/sessions*", lambda route: route.fulfill(status=500, body="{}"))
    ui_page.goto(f"/m/ui/#launch-{resumed}")
    newer_row = _launch(ui_page, resumed)
    expect(newer_row).to_have_attribute("data-open", "true")
    expect(newer_row.get_by_role("link", name="Resume")).to_have_count(0)
    expect(_component(ui_page).locator("[data-line='error']")).to_have_count(0)


@pytest.mark.parametrize("width", [1280, 390])
def test_a_small_install_resumes_an_ended_launch_from_home(small_shell, ui_contexts,
                                                           ui_width_check, width):
    sid = str(uuid.uuid4())
    ended_req = seed(small_shell, "small-ended", session_id=sid)
    headless = seed(small_shell, "small-headless", target="headless")
    page = ui_contexts(small_shell).pages[0]
    sent = _resume_posts(page)
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"/m/ui/#launch-{ended_req}")
    row = _launch(page, ended_req)
    expect(row).to_have_attribute("data-open", "true")
    _expect_resume_after_request(row, sid)
    ui_width_check(page, width=width)

    # Headless cannot be resumed on a small install either.
    headless_row = _launch(page, headless)
    press(headless_row.locator("button.line"))
    expect(headless_row).to_have_attribute("data-open", "true")
    expect(headless_row.get_by_role("link", name="Resume")).to_have_count(0)

    before_rows = _launch_count(small_shell)
    press(row.get_by_role("link", name="Resume"))
    expect(page).to_have_url(re.compile(rf"/m/ui/box/resume/{re.escape(sid)}$"))
    box = kit.home_prompt(page)
    expect(box.locator("[data-box='resume']")).to_be_visible()
    expect(box.locator(".go")).to_be_enabled()
    assert sent == [] and _launch_count(small_shell) == before_rows


# --- Run again ------------------------------------------------------------------------------

def _all_posts(page) -> list[str]:
    sent: list[str] = []
    page.on("request", lambda request: sent.append(request.url) if request.method == "POST" else None)
    return sent


def _again_rows(shell, long: str = "") -> dict[str, str]:
    """An ended launch with both links, one with Run again alone (headless, so no Resume),
    one with Resume alone (another user's), and ones with neither: a failed, a relaunched
    and a scratch launch, older than the three, which are the newest the list shows. Returns
    each kind's request id."""
    failed = seed(shell, "again-failed", state="failed", reason="occupied", again=True)
    relaunched = seed(shell, "again-relaunched", again=True)
    scratch = seed(shell, "again-scratch", again=True, values={"scratch": True})
    resume = seed(shell, "again-resume-only")
    alone = seed(shell, "again-alone", again=True, target="headless")
    both = seed(shell, long or "again-both", again=True)
    with kit.launch_log(shell) as conn:
        conn.execute("UPDATE launches SET relaunch_of = ? WHERE request_id = ?", (resume, relaunched))
    return {"both": both, "alone": alone, "resume": resume, "failed": failed,
            "relaunched": relaunched, "scratch": scratch}


def _acts(row) -> list[str]:
    return row.locator("button.line + .act [data-act]").evaluate_all(
        "found => found.map((act) => act.dataset.act)")


def test_run_again_stands_after_resume_on_an_ended_launch_that_can_run_again(ui_shell, ui_page):
    ids = _again_rows(ui_shell)
    ui_page.goto("/m/ui/#launches")
    both = _launch(ui_page, ids["both"])
    link = both.get_by_role("link", name="Run again again-both")
    expect(link).to_have_attribute("href", f"/m/ui/box/again/{ids['both']}")
    expect(link).to_have_text("Run again")
    expect(link).to_have_attribute("data-act", "again")
    expect(both.locator("[data-act='resume']")).to_be_visible()
    assert _acts(both) == ["resume", "again"]
    expect(_launch(ui_page, ids["alone"]).get_by_role("link", name="Run again again-alone")).to_be_visible()
    assert _acts(_launch(ui_page, ids["alone"])) == ["again"]
    resume_only = _launch(ui_page, ids["resume"])
    expect(resume_only.locator("[data-act='resume']")).to_be_visible()
    assert _acts(resume_only) == ["resume"]
    for kind in ("failed", "relaunched", "scratch"):
        ui_page.evaluate("(hash) => { location.hash = hash; }", f"#launch-{ids[kind]}")
        row = _launch(ui_page, ids[kind])
        expect(row).to_have_attribute("data-open", "true")
        expect(row.locator("[data-act='again']")).to_have_count(0)
    # Opened, the row keeps both, in that order.
    press(both.locator("button.line"))
    expect(both).to_have_attribute("data-open", "true")
    expect(both.locator("[data-act='resume']")).to_be_visible()
    assert _acts(both) == ["resume", "again"]


def test_a_press_on_run_again_opens_the_box_on_that_launch_and_posts_nothing(ui_shell, ui_times,
                                                                           ui_browser):
    at = datetime(2020, 11, 24, 17, 12, tzinfo=ZoneInfo(ui_times.zone))
    request_id = seed(ui_shell, "again-both", at=at, again=True)
    page = ui_times.context(ui_shell).pages[0]
    sent = _all_posts(page)
    page.goto(f"/m/ui/#launch-{request_id}")
    before = _launch_count(ui_shell)
    row = _launch(page, request_id)
    clock = "5:12 PM" if ui_times.clock == "12-hour" else "17:12"
    when = f"2020-11-24, {clock}"
    expect(row.locator(".time")).to_have_attribute("title", when)
    suffix = f"again-both, launched {when}"
    expect(row.get_by_role("link", name=f"Resume {suffix}", exact=True)).to_have_text("Resume")
    link = row.get_by_role("link", name=f"Run again {suffix}", exact=True)
    expect(link).to_have_text("Run again")
    press(link)
    expect(page).to_have_url(re.compile(rf"/m/ui/box/again/{re.escape(request_id)}$"))
    expect(kit.home_prompt(page).locator("[data-box='again']")).to_be_visible()
    assert sent == []
    assert _launch_count(ui_shell) == before


@pytest.mark.parametrize("width", [390, 1280, 1440, 1920])
def test_both_links_and_a_long_name_fit_at_every_width(ui_shell, ui_page, ui_width_check, width):
    long = "n" * 120
    ids = _again_rows(ui_shell, long)
    ui_page.set_viewport_size({"width": width, "height": 900})
    ui_page.goto("/m/ui/#launches")
    row = _launch(ui_page, ids["both"])
    expect(row.locator("[data-act='again']")).to_be_visible()
    expect(row.locator("[data-act='resume']")).to_be_visible()
    if width == 390:
        alone = _launch(ui_page, ids["alone"])
        expect(alone.locator(".name")).to_have_text("again-alone")
        expect(alone.get_by_role("link", name="Run again again-alone")).to_be_visible()
        for launch, link_count in ((row, 2), (alone, 1)):
            name_box = launch.locator(".name").bounding_box()
            assert name_box["width"] >= 140, f"name column: {name_box['width']} px, expected at least 140 px"
            how_box = launch.locator(".how").bounding_box()
            links = launch.locator(".act a")
            expect(links).to_have_count(link_count)
            first = links.first.bounding_box()
            assert abs(first["x"] - name_box["x"]) <= EDGE_PX, (first, name_box)
            assert first["y"] >= max(name_box["y"] + name_box["height"],
                                     how_box["y"] + how_box["height"]) - EDGE_PX, (first, name_box, how_box)
            if link_count == 2:
                again = links.nth(1).bounding_box()
                assert abs(again["y"] - first["y"]) <= EDGE_PX, (first, again)
                assert again["x"] >= first["x"] + first["width"] - EDGE_PX, (first, again)
    # The pin shows while the row holds the focus.
    row.locator("[data-act='again']").focus()
    if width > 720:
        expect(row.locator("moxi-ui-pin").get_by_role("button", name=f"Pin {long}", exact=True)).to_be_visible()
    # Every act on the row can be pressed: in sight, and the top element at its middle.
    acts = row.locator("button.line + .act > *")
    shown = [index for index in range(acts.count()) if acts.nth(index).is_visible()]
    assert len(shown) == (3 if width > 720 else 2), shown
    for index in shown:
        act = acts.nth(index)
        assert act.evaluate("""act => {
          const box = act.getBoundingClientRect();
          let top = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
          while (top && top.shadowRoot) {
            const inner = top.shadowRoot.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
            if (!inner || inner === top) break;
            top = inner;
          }
          return box.width > 0 && (act === top || act.contains(top) || act.shadowRoot?.contains(top));
        }"""), act.evaluate("act => act.outerHTML")
    # The name is all there, broken where it must be, and no word is cut.
    name = row.locator(".name")
    expect(name).to_have_text(long)
    ui_width_check(ui_page, width=width)


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_the_section_with_each_mix_of_resume_and_run_again_renders_whole(ui_shell, ui_contexts, ui_render):
    _again_rows(ui_shell, "a-launch-whose-name-runs-long-" + "n" * 60)
    page = ui_contexts(ui_shell).pages[0]
    page.goto("/m/ui/#launches")
    expect(_component(page).locator("[data-act='again']").first).to_be_visible()
    ui_render(page, module="ui", route="#launches", fixed_text=True)
