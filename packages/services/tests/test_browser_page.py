"""services' page and home block in a browser, through a real shell that starts services'
real page server over a fake supervisor (`browser_kit`): the contract check on both, the
block's count of rows by verdict, the page's kit frame (header, four tiles, toolbar with
find and kind switch, boxed table with column headers and chevron), the risen rows, a
running daemon's time, a timer's runs, a run that spends usage, the groups by project and
Moxi's, a failed daemon's state and log, a project's address, each address and what the
page writes back, the list's states (notices and empty state), the opened row's lines,
the acts on the closed row and in the foot as plain presses followed to their end (done,
did not hold, refused, a lost answer), a Moxi daemon's stop by hand, the in-place confirms
(a run that spends usage, Remove, slots' server's Stop and Restart over a fake slots API,
the guard's refusal asked anew, ui's shell), the 390 px card and column drops, the
clipped-text check across the four widths, and the render test. The panel that adds a
service is `test_browser_add.py`'s.
"""

from __future__ import annotations

import re
import sys
import time
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import expect

from browser_kit import MARKS, fake_site, get, moxi, seed, shown_clock, slots_said, stored, written

_copying = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
_times = pytest.importorskip("moxi_ui.testing.times", reason="ui is not installed")
check_clipped, copied, press, ready_copying = (_copying.check_clipped, _copying.copied,
                                               _copying.press, _copying.ready_copying)

pytestmark = MARKS

VERDICTS = ("ok", "warn", "fail", "off")
#: When `paused` was stopped by hand: now, so the stop is after the last boot and still
#: holds (a stop from before the boot is dropped, and a fixed time fails on any machine
#: booted since).
STOPPED = datetime.now(timezone.utc).replace(microsecond=0)
#: When `web` started, in seconds since the epoch: a minute ago, so it reads a time today.
WEB_SINCE = time.time() - 60
#: When `backup` ran, in seconds since the epoch: 15, 10 and 5 minutes ago, oldest first.
BACKUP_RAN = [time.time() - 60 * m for m in (15, 10, 5)]
NOT_ANSWERING = "Services' page server isn't answering"

#: The fake supervisor's units: his by row name, Moxi's by id, and the acts that fail.
UNITS = {"written": {
    "web": {"kind": "daemon", "enabled": True, "active": True, "since": WEB_SINCE, "pid": 4242},
    "sync-down": {"kind": "daemon", "enabled": True, "active": False},
    "paused": {"kind": "daemon", "enabled": True, "active": False},
    "spare": {"kind": "daemon", "enabled": False, "active": False},
    "backup": {"kind": "timer", "enabled": True,
               "runs": [{"at": f"{datetime.fromtimestamp(at, timezone.utc):%Y-%m-%dT%H:%M:%SZ}", "result": "ran",
                         "exit": 0, "seconds": 1.9} for at in BACKUP_RAN]},
    "agent-run": {"kind": "timer", "enabled": True},
    "stopme": {"kind": "daemon", "enabled": True, "active": True},
    "lostone": {"kind": "daemon", "enabled": False, "active": False},
    "startme": {"kind": "daemon", "enabled": True, "active": False},
    "nostart": {"kind": "daemon", "enabled": True, "active": False},
    "queue-worker": {"kind": "daemon", "enabled": True, "active": False, "failed": True},
    "dep-audit": {"kind": "timer", "enabled": True,
                  "runs": [{"at": "2026-11-08T18:00:00Z", "result": "ran", "exit": 1}]},
    "goner": {"kind": "daemon", "enabled": True, "active": False},
}, "modules": {
    # A Moxi daemon with no switch, running, for its Stop by hand.
    "cache/watch": {"kind": "daemon", "enabled": True, "active": True},
    # slots' server, whose stop ends what runs in the slots, and ui's shell, running.
    "slots/server": {"kind": "daemon", "enabled": True, "active": True},
    "ui/shell": {"kind": "daemon", "enabled": True, "active": True},
}, "fail": [["start", "nostart"]],
    # Their own checks would reach a tmux server and a shell's port.
    "health": {"slots/server": ["ok", "tmux answers"], "ui/shell": ["ok", "the shell answers"]},
    "slots": True}
#: slots' server and ui's shell.
SLOTS = "slots/server"
SHELL = "ui/shell"
#: Where `goner`, the row Remove takes, runs.
GONER_CWD = "/srv/goner"


@pytest.fixture(scope="module", params=["12-hour", "24-hour"])
def shell_clock(request) -> str:
    """The clock of the `ui_times` arrangement the module's shell serves. Each has a
    shell of its own, since the acts' tests change their rows for good."""
    return request.param


@pytest.fixture
def ui_times(request, shell_clock):
    """The arrangement for `shell_clock`, opening contexts as the ui kit's own does."""
    def open_context(shell, arrangement, **context_args):
        shell = shell if shell is not None else request.getfixturevalue("ui_shell")
        arrangement.apply(shell)
        return request.getfixturevalue("ui_contexts")(
            shell, **{**arrangement.context_args, **context_args})

    return _times.TimeArrangement(shell_clock, open_context)


@pytest.fixture(scope="module")
def units_base(tmp_path_factory, shell_clock) -> Path:
    """Where the fake supervisor's units and the fake slots API's answer are kept, one
    for each arrangement's shell."""
    return tmp_path_factory.mktemp("services-units")


@pytest.fixture(scope="module")
def ui_shell_options(units_base) -> dict:
    """services' page server acts on the fake supervisor holding `UNITS`, and reads a fake
    slots API."""
    return {"site": [str(fake_site(units_base, UNITS))]}


@pytest.fixture(scope="module")
def seeded(ui_shell) -> None:
    """The project `alpha`, and a row in each verdict: `web` running (ok, in alpha),
    `sync-down` on and not running (fail), `paused` stopped by hand (warn), `spare` off,
    `backup` a timer every 5 minutes (ok) and `agent-run` a timer whose runs launch a
    session; `elsewhere` was added on another system; `queue-worker` failed (in alpha) and
    `dep-audit` a timer whose last run exited 1. `stopme`, `lostone`, `startme`,
    `nostart` (whose start fails) and `goner` (which Remove takes) are the acts' own, so
    the tests run in any order."""
    root = Path(ui_shell.env["HOME"]) / "work" / "alpha"
    root.mkdir(parents=True)
    moxi(ui_shell, "projects", "add", "alpha", "--root", str(root))
    other = "darwin" if sys.platform != "darwin" else "linux"
    seed(ui_shell,
         written("web", project="alpha", doc="serves the docs"),
         written("sync-down"),
         written("paused", after={"stopped": f"{STOPPED:%Y-%m-%dT%H:%M:%SZ}"}),
         written("spare", enabled=False),
         written("backup", kind="timer", every="5m", argv=["/usr/bin/true"]),
         written("agent-run", kind="timer", every="1h", argv=["/usr/bin/true"],
                 launches_session=True, project="alpha"),
         written("elsewhere", platform=other),
         written("stopme"),
         written("lostone", enabled=False),
         written("startme", after={"stopped": f"{STOPPED:%Y-%m-%dT%H:%M:%SZ}"}),
         written("nostart", after={"stopped": f"{STOPPED:%Y-%m-%dT%H:%M:%SZ}"}),
         written("queue-worker", project="alpha"),
         written("dep-audit", kind="timer", every="1h", argv=["/usr/bin/false"]),
         written("goner", cwd=GONER_CWD))


def panel_of(page):
    page.goto("/m/services/")
    panel = page.locator("#moxi-panel > moxi-services-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    return panel


def row(panel, ident: str):
    """The row `ident`, with what its last act came to under it."""
    return panel.locator(f'.item[data-id="{ident}"]')


def ids(items) -> list[str]:
    return [item.get_attribute("data-id") for item in items.all()]


def list_part(panel):
    return panel.locator('section[data-part="list"]')


def expect_path(page, path: str) -> None:
    page.wait_for_function("path => location.pathname === path", arg=path)


def services(n: int) -> str:
    return "1 service" if n == 1 else f"{n} services"


def clock(at: float, arrangement) -> re.Pattern:
    """The words a time `at` (epoch seconds) of today reads on the page, in the root's zone
    and clock of the `ui_times` arrangement, as a pattern that also takes it a minute past
    midnight."""
    shown = shown_clock(at, arrangement.zone, arrangement.clock)
    return re.compile(rf"(yesterday )?{re.escape(shown)}")


@pytest.fixture
def ui_page(seeded, ui_browser, ui_shell, ui_times):
    """The shell's document in one of the two time arrangements, since every list this
    module draws has times in it; after the test, the services page's text holds no time
    the formatter didn't write under the root's clock. It asks for `ui_browser` so the
    session's browser starts before the test's home is fenced; `ui_times.context` alone
    would start it after."""
    page = ui_times.context(ui_shell).pages[0]
    yield page
    panel = page.locator("#moxi-panel > moxi-services-page")
    if panel.count():
        ui_times.check(panel)


def shown_without_the_topic(page) -> None:
    """From now on the shell's stream for services' topic `rows` is refused, so what a test
    gives `/api/rows` is what the page shows."""
    page.route(re.compile(r".*/m/ui/api/push\?topics=.*services\.rows.*"), lambda route: route.abort())


def as_rows(page, value: dict) -> None:
    page.route("**/m/services/api/rows", lambda route: route.fulfill(json=value))


def posts_to(page, path: str) -> list:
    """Every POST the page makes to services' `path`, as it is made."""
    found: list = []
    page.on("request", lambda request: found.append(request) if request.method == "POST"
            and request.url.endswith(f"/m/services/{path}") else None)
    return found


# --- the contract and the home block ------------------------------------------------------

def test_the_summary_keeps_the_contract_and_counts_the_rows_by_verdict(seeded, ui_shell, ui_page,
                                                                       ui_component_check):
    check = ui_component_check(ui_page, "services", "summary", keep=True)
    assert check.element == "moxi-services-summary"
    assert any(url.endswith("/m/services/api/rows") for url in check.requests), check.requests
    block = check.locator.locator(".summary")
    expect(block).to_have_attribute("data-state", "up")
    listed = get(ui_shell, "api/rows")
    assert listed["state"] == "up", listed
    want = {state: sum(1 for r in listed["rows"] if r["verdict"]["state"] == state) for state in VERDICTS}
    assert all(want[state] for state in VERDICTS), want
    for state in VERDICTS:
        expect(block.locator(f'li[data-verdict="{state}"]')).to_have_attribute("data-count", str(want[state]))
    expect(block).to_have_attribute("data-worst", "fail")


def test_the_page_keeps_the_contract(seeded, ui_page, ui_component_check):
    # The page draws in text tokens and no accent but a focus ring, so the check follows
    # the text token. A marked row's list reads launcher, and usage when a launch names
    # a session.
    check = ui_component_check(ui_page, "services", "page", keep=True, tokens=("text",),
                               allow=("launcher", "usage"))
    assert check.element == "moxi-services-page"
    expect(check.locator.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")


def test_the_blocks_link_on_the_modules_page_opens_the_page_which_it_then_marks(seeded, ui_page):
    ui_page.goto("/m/ui/modules/services/components")
    link = ui_page.locator("#moxi-panel moxi-ui-modules .blocks moxi-services-summary h2 a")
    expect(link).to_have_text("Services")
    press(link)
    expect(ui_page.locator('#moxi-panel > moxi-services-page section[data-part="list"]')).to_have_attribute(
        "data-state", "up")
    assert ui_page.evaluate("location.pathname") == "/m/services/"


# --- the frame, the header, tiles, toolbar, risen rows and groups --------------------------

def test_the_page_stands_in_the_kit_frame_with_header_tiles_toolbar_and_table(seeded, ui_shell, ui_page):
    panel = panel_of(ui_page)
    listed = get(ui_shell, "api/rows")["rows"]
    expect(panel.locator("section.moxi-page")).to_have_count(1)
    expect(panel.locator("header h1.moxi-title")).to_have_text("Services")
    expect(panel.locator("header").get_by_role("button", name="Add a service", exact=True)).to_have_count(1)
    summary = panel.locator('header [data-line="summary"]')
    expect(summary.locator('moxi-ui-mark[plain]')).to_have_attribute("state", "failed")
    expect(summary.locator('[data-line="count"]')).to_have_text(services(len(listed)))
    expect(summary.locator('[data-line="read"]')).to_contain_text("read ")
    # Four tiles under the header: Running, On schedule, Off, Down.
    tiles = panel.locator('[data-part="tiles"] .moxi-tile')
    expect(tiles).to_have_count(4)
    expect(tiles.locator(".moxi-label")).to_have_text(["Running", "On schedule", "Off", "Down"])
    total_tiled = sum(int(t) for t in tiles.locator('[data-line="tile-count"]').all_inner_texts())
    untold_el = summary.locator('[data-line="untold"]')
    untold = int(untold_el.inner_text().split()[0]) if untold_el.count() else 0
    assert total_tiled + untold == len(listed)
    # Found by role it is one table with its column headers and rows.
    expect(panel.get_by_role("table")).to_have_count(1)
    table = panel.get_by_role("table", name="Services")
    expect(table.get_by_role("columnheader")).to_have_text(
        ["Service", "What it does", "Kind", "State", "Act", "Open"])
    # Chevron opens the row in place and aria-expanded follows.
    web = row(panel, "services/web")
    chevron = web.get_by_role("button", name="Open web", exact=True)
    expect(chevron).to_have_attribute("aria-expanded", "false")
    press(chevron)
    expect(web).to_have_attribute("open", "")
    close = web.get_by_role("button", name="Close web", exact=True)
    expect(close).to_have_attribute("aria-expanded", "true")
    press(close)
    expect(web).not_to_have_attribute("open", "")


def test_the_toolbar_find_and_kind_control_narrow_the_rows_shown(seeded, ui_shell, ui_page):
    panel = panel_of(ui_page)
    listed = get(ui_shell, "api/rows")["rows"]
    expect(panel.locator(".item")).to_have_count(len(listed))
    # "/" puts the cursor in the find field.
    find = panel.locator('input[data-action="find"]')
    ui_page.keyboard.press("/")
    expect(find).to_be_focused()
    find.fill("queue-worker")
    expect(panel.locator(".item")).to_have_count(1)
    expect(row(panel, "services/queue-worker")).to_be_visible()
    # Tiles and header counts still count every row.
    expect(panel.locator('header [data-line="count"]')).to_have_text(services(len(listed)))
    find.fill("alpha")
    expect(row(panel, "services/web")).to_be_visible()
    expect(row(panel, "services/agent-run")).to_be_visible()
    find.fill("")
    expect(panel.locator(".item")).to_have_count(len(listed))
    # Segmented control All / Daemons / Timers.
    switch = panel.locator('[data-part="kind-filter"]')
    daemons = [r for r in listed if r["kind"] == "daemon"]
    timers = [r for r in listed if r["kind"] == "timer"]
    switch.get_by_role("radio", name=re.compile(r"^Timers")).click()
    expect(panel.locator(".item")).to_have_count(len(timers))
    switch.get_by_role("radio", name=re.compile(r"^Daemons")).click()
    expect(panel.locator(".item")).to_have_count(len(daemons))
    switch.get_by_role("radio", name=re.compile(r"^All")).click()
    expect(panel.locator(".item")).to_have_count(len(listed))


def test_the_rows_that_need_him_rise_first_worst_first(seeded, ui_shell, ui_page, ui_times):
    panel = panel_of(ui_page)
    listed = get(ui_shell, "api/rows")["rows"]
    first = panel.locator('[data-part="first"]')
    expect(panel.locator('header [data-line="count"]')).to_have_text(f"{len(listed)} services")
    expect(panel.locator("header").get_by_role("button", name="Add a service", exact=True)).to_have_count(1)

    # Every fail, the one that went down first first; then failed last runs oldest first;
    # then rows it can't tell. A missing time goes after the times; ties go by the name the
    # page shows (title, else name), case aside as the page's localeCompare has it, then id.
    def moment(at: str | None) -> tuple:
        return (1, 0.0) if not at else (0, datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp())

    def rank(r: dict) -> tuple | None:
        cause, state = r["verdict"]["cause"], r["verdict"]["state"]
        shown = r["title"] or r["name"]
        tie = (shown.casefold(), shown, r["id"])
        if state == "fail":
            return (0, moment(r.get("ended")), *tie)
        if cause == "last-run":
            return (1, moment((r.get("last_run") or {}).get("at")), *tie)
        if cause == "unknown":
            return (2, (0, 0.0), *tie)
        return None
    want = [r["id"] for r in sorted((r for r in listed if rank(r) is not None), key=rank)]
    assert {"services/queue-worker", "services/sync-down", "services/dep-audit"} <= set(want), want
    risen = first.locator(".item")
    expect(risen).to_have_count(len(want))
    assert ids(risen) == want

    # A fail reads heavy `down`, with its project key in What it does and its problem line in note.
    worker = first.locator('.item[data-id="services/queue-worker"]')
    expect(worker.locator('.c-state [data-line="fact"]')).to_have_text("down")
    expect(worker.locator('.c-state [data-line="fact"]')).to_have_class(re.compile(r"\bmoxi-need\b"))
    expect(worker.locator("moxi-ui-mark[plain]")).to_have_attribute("state", "failed")
    expect(worker.locator(".c-what")).to_have_text("alpha")
    expect(worker).to_have_attribute("note", "It failed and is not running.")
    expect(first.locator('.item[data-id="services/sync-down"]')).to_have_attribute(
        "note", "It is not running.")
    # A failed last run is in the text colour, not heavy.
    audit = first.locator('.item[data-id="services/dep-audit"]')
    # Its run, 2026-11-08T18:00Z, is 23:30 in the root's zone.
    ran = "11:30 PM" if ui_times.clock == "12-hour" else "23:30"
    day = "Nov 8" if datetime.now(ZoneInfo(ui_times.zone)).year == 2026 else "2026-11-08"
    expect(audit.locator('.c-state [data-line="fact"]')).to_have_text(f"last run failed at {day} {ran}")
    expect(audit.locator('.c-state [data-line="fact"]')).not_to_have_class(re.compile(r"\bmoxi-need\b"))
    expect(audit).to_have_attribute("note", "false exited with code 1.")
    # A row stopped by hand stays in its group.
    paused = panel.locator('[data-part="group"] .item[data-id="services/paused"]')
    expect(paused.locator('.c-state [data-line="fact"]')).to_have_text(
        re.compile(rf"^stopped by hand at {clock(STOPPED.timestamp(), ui_times).pattern}$"))
    ui_times.check(panel)


def test_the_groups_go_by_project_then_no_project_then_moxi(seeded, ui_shell, ui_page):
    panel = panel_of(ui_page)
    groups = panel.locator('[data-part="group"]')
    labels = groups.locator('[data-line="group"]').all_inner_texts()
    assert labels[:2] == ["alpha", "No project"] and labels[-1] == "Moxi", labels
    alpha = panel.locator('[data-part="group"][data-project="alpha"]')
    # queue-worker rose out of it.
    assert ids(alpha.locator(".item")) == ["services/agent-run", "services/web"]
    web = alpha.locator('.item[data-id="services/web"]')
    expect(web.locator('.c-service [data-line="name"]')).to_have_text("web")
    expect(web.locator("moxi-ui-mark[plain]")).to_have_attribute("state", "running")
    expect(web.locator(".c-what")).to_have_text("serves the docs")
    expect(web.locator(".c-kind")).to_have_text("daemon")
    expect(web.locator('.c-state [data-line="fact"]')).to_have_text(re.compile(r"^running since "))
    expect(web).not_to_have_attribute("note", re.compile(".*"))
    agent_run = alpha.locator('.item[data-id="services/agent-run"]')
    expect(agent_run.locator(".c-what")).to_have_text("true · spends usage")
    expect(agent_run.locator(".c-kind")).to_have_text("timer · every hour")
    loose = panel.locator('[data-part="group"][data-group="yours"]')
    expect(loose.locator('.item[data-id="services/backup"] .c-what')).to_have_text("true")
    expect(loose.locator('.item[data-id="services/backup"] .c-kind')).to_have_text("timer · every 5 minutes")
    expect(loose.locator('.item[data-id="services/spare"] .c-state [data-line="fact"]')).to_have_text("off")


def test_moxis_own_rows_are_one_group_by_module(seeded, ui_shell, ui_page):
    panel = panel_of(ui_page)
    listed = get(ui_shell, "api/rows")["rows"]
    risen = set(ids(panel.locator('[data-part="first"] .item')))
    mine = [r for r in listed if r["form"] == "module" and r["id"] not in risen]
    assert mine, listed
    moxi = panel.locator('[data-part="group"]').last
    expect(moxi).to_have_attribute("data-group", "moxi")
    expect(moxi.locator('[data-line="group"]')).to_have_text("Moxi")
    # By module then name, the rows switched off last.
    want = sorted(mine, key=lambda r: (r["verdict"]["cause"] == "switched-off",
                                       r["module"], r["title"] or r["name"]))
    assert ids(moxi.locator(".item")) == [r["id"] for r in want]
    for r in want:
        drawn = moxi.locator(f'.item[data-id="{r["id"]}"]')
        expect(drawn.locator('.c-service [data-line="name"]')).to_have_text(r["title"] or r["name"])
        expect(drawn.locator(".c-what")).to_have_text(re.compile(rf"^{re.escape(r['module'])}\b"))
    # No row of the operator's is in it; services' own timer is a module row, not theirs.
    his = {r["id"] for r in listed if r["form"] != "module"}
    assert his and not his & set(ids(moxi.locator(".item")))


def test_a_running_daemon_says_since_when(seeded, ui_page, ui_times):
    panel = panel_of(ui_page)
    web = row(panel, "services/web")
    since = clock(WEB_SINCE, ui_times)
    expect(web.locator('.c-state [data-line="fact"]')).to_have_text(re.compile(rf"^running since {since.pattern}$"))
    expect(web.locator('.c-state [data-line="fact"]')).not_to_have_class(re.compile(r"\bmoxi-need\b"))


# --- the opened row ----------------------------------------------------------------------

def opened(panel, ident: str, name: str):
    """Opens the row `ident` by its `Open` and gives its opened part."""
    item = row(panel, ident)
    press(item.get_by_role("button", name=f"Open {name}", exact=True))
    part = item.locator('[data-part="opened"]')
    expect(part).to_be_visible()
    return part


def label(part, name: str):
    return part.locator(f'[data-line="{name}"]')


def test_a_timer_says_when_it_last_ran_and_opened_lists_its_runs(seeded, ui_page, ui_times):
    panel = panel_of(ui_page)
    last = clock(BACKUP_RAN[-1], ui_times)
    expect(row(panel, "services/backup").locator('.c-state [data-line="fact"]')).to_have_text(
        re.compile(rf"^last ran {last.pattern}"))
    part = opened(panel, "services/backup", "backup")
    state = label(part, "State")
    expect(state.locator('[data-line="more"]').first).to_have_text("On schedule: every 5 minutes")
    expect(state.locator('[data-line="more"]').nth(1)).to_have_text(re.compile(r"^\d+ runs? today, none failed$"))
    runs = label(part, "Last runs").locator('[data-line="more"]')
    # Newest first, each `<time> ok · 1.9 s`.
    expect(runs).to_have_text([re.compile(rf"^{clock(at, ui_times).pattern} ok · 1\.9 s$") for at in reversed(BACKUP_RAN)])
    expect(label(part, "Command").locator('[data-line="mono"]')).to_have_text("/usr/bin/true")
    expect(label(part, "Command").locator('[data-line="dim"]')).to_have_text(" · on a schedule · on")
    expect_path(ui_page, "/m/services/row/backup")


def test_a_timer_whose_runs_launch_a_session_says_it_spends_usage(seeded, ui_page):
    panel = panel_of(ui_page)
    expect(row(panel, "services/agent-run").locator(".c-what")).to_have_text(re.compile(r"spends usage$"))
    part = opened(panel, "services/agent-run", "agent-run")
    expect(label(part, "Usage").locator('[data-line="text"]')).to_have_text(
        "Its runs launch agent sessions, so they spend usage")
    # A row whose runs launch nothing has no Usage line.
    part = opened(panel, "services/backup", "backup")
    expect(label(part, "Last runs")).to_have_count(1)
    expect(label(part, "Usage")).to_have_count(0)


def test_a_failed_daemon_opened_says_its_state_and_how_to_read_its_log(seeded, ui_shell, ui_page):
    ready_copying(ui_page.context)
    reads = []
    ui_page.on("request", lambda request: reads.append(request.url) if "/m/services/api/row?" in request.url else None)
    panel = panel_of(ui_page)
    part = opened(panel, "services/queue-worker", "queue-worker")
    one = get(ui_shell, "api/row?id=services/queue-worker")
    expect(label(part, "State").locator('[data-line="text"]')).to_have_text("It failed and is not running.")
    log = label(part, "Log")
    expect(log.locator('[data-line="mono"]')).to_have_text(one["log"])
    assert one["log"].startswith("journalctl --user -u "), one["log"]
    log.get_by_role("button", name=f"Copy {one['log']}").click()
    expect(log.get_by_role("button", name=f"Copy {one['log']}")).to_have_text("Copied")
    assert copied(ui_page) == one["log"]
    unit = label(part, "Unit")
    expect(unit.locator('[data-line="mono"]')).to_have_text(one["unit"])
    expect(unit.locator('[data-line="dim"]')).to_have_text(" · a command you added; Moxi wrote the unit")
    # Details are folded until asked for, and hold the row's id and its units.
    details = label(part, "Details")
    expect(details.locator('[data-line="more"]').first).not_to_be_visible()
    details.locator("summary").click()
    expect(details.locator('[data-line="more"]', has_text="services/queue-worker")).to_be_visible()
    for ident in one["units"]:
        expect(details.locator('[data-line="more"]', has_text=ident)).to_have_count(1)
    # Its own read is of this row; closing drops it.
    assert reads and all("queue-worker" in url for url in reads), reads
    row(panel, "services/queue-worker").get_by_role("button", name="Close queue-worker", exact=True).click()
    expect(part).to_have_count(0)


def test_a_moxi_row_opened_links_its_module_and_settings(seeded, ui_shell, ui_page):
    listed = get(ui_shell, "api/rows")["rows"]
    mod = next(r for r in listed if r["form"] == "module")
    panel = panel_of(ui_page)
    part = opened(panel, mod["id"], mod["title"] or mod["name"])
    expect(label(part, "State")).to_have_count(1)
    expect(label(part, "Command")).to_have_count(0)
    links = part.locator('[data-part="links"] a')
    expect(links.first).to_have_attribute("href", re.compile(rf"^/m/({mod['module']}/|ui/modules)$"))
    if mod["has_settings"]:
        expect(links.last).to_have_text(f"Settings › {mod['module']}")


def test_a_project_address_shows_its_rows_alone_until_show_all(seeded, ui_shell, ui_page):
    ui_page.goto("/m/services/project/alpha")
    panel = ui_page.locator("#moxi-panel > moxi-services-page")
    expect(list_part(panel)).to_have_attribute("data-state", "up")
    listed = get(ui_shell, "api/rows")["rows"]
    mine = [r["id"] for r in listed if r["form"] != "module" and r["project"] == "alpha"]
    filt = panel.locator('[data-part="filter"]')
    expect(filt).to_contain_text("Project")
    expect(filt.locator('[data-line="project"]')).to_have_text("alpha")
    expect(filt.locator('[data-line="shown"]')).to_have_text(f"{len(mine)} of {services(len(listed))}")
    expect(panel.locator('header [data-line="count"]')).to_have_text(services(len(mine)))
    expect(panel.locator(".item")).to_have_count(len(mine))
    assert sorted(ids(panel.locator(".item"))) == sorted(mine)
    # The failed row of alpha still rises; Moxi's rows and the other groups are not shown.
    expect(panel.locator('[data-part="first"] .item[data-id="services/queue-worker"]')).to_have_count(1)
    expect(panel.locator('[data-group="moxi"], [data-group="yours"]')).to_have_count(0)
    expect_path(ui_page, "/m/services/project/alpha")

    # The menu names the projects his rows carry.
    filt.locator('[data-action="pick"]').click()
    expect(filt.get_by_role("menuitem")).to_have_text(["alpha"])
    filt.get_by_role("menuitem", name="alpha").click()
    expect(filt.get_by_role("menuitem")).to_have_count(0)
    expect_path(ui_page, "/m/services/project/alpha")

    # A row opened in it keeps the filter in the address.
    row(panel, "services/web").get_by_role("button", name="Open web", exact=True).click()
    expect_path(ui_page, "/m/services/project/alpha/row/web")
    filt.get_by_role("button", name="Show all", exact=True).click()
    expect(filt).to_have_count(0)
    expect_path(ui_page, "/m/services/row/web")
    expect(panel.locator(".item")).to_have_count(len(listed))


# --- addresses ------------------------------------------------------------------------------

@pytest.mark.parametrize(("route", "opened", "path"), [
    ("", None, "/m/services/"),
    ("row/web", "services/web", "/m/services/row/web"),
    ("row/services/web", "services/web", "/m/services/row/web"),
    ("project/alpha/row/web", "services/web", "/m/services/project/alpha/row/web"),
    ("add", None, "/m/services/add"),
    ("adopt", None, "/m/services/adopt"),
])
def test_each_address_opens_what_it_names(seeded, ui_page, route, opened, path):
    ui_page.goto(f"/m/services/{route}")
    panel = ui_page.locator("#moxi-panel > moxi-services-page")
    expect(list_part(panel)).to_have_attribute("data-state", "up")
    if opened is None:
        expect(panel.locator("moxi-ui-row[open]")).to_have_count(0)
    else:
        item = row(panel, opened)
        expect(item).to_have_attribute("open", "")
        expect(panel.locator("moxi-ui-row[open]")).to_have_count(1)
        expect(item.get_by_role("button", name=f"Close {opened.split('/')[-1]}", exact=True)).to_have_attribute(
            "aria-expanded", "true")
        expect(item).to_be_in_viewport()
    expect_path(ui_page, path)
    expect(list_part(panel).locator('[data-line="unknown"]')).to_have_count(0)
    aside = panel.locator('moxi-services-panel [data-part="panel"]')
    if route == "add":
        expect(aside.get_by_role("radio", name="A command to run")).to_be_checked()
        expect(aside.get_by_label("Command", exact=True)).to_be_focused()
    elif route == "adopt":
        expect(aside.get_by_role("radio", name="A unit already on this computer")).to_be_checked()
        expect(aside.get_by_label("Unit", exact=True)).to_be_focused()
    else:
        expect(aside).to_have_count(0)


def test_a_moxi_rows_address_is_its_module_and_name(seeded, ui_shell, ui_page):
    ident = next(r["id"] for r in get(ui_shell, "api/rows")["rows"] if r["form"] == "module")
    ui_page.goto(f"/m/services/row/{ident}")
    panel = ui_page.locator("#moxi-panel > moxi-services-page")
    expect(row(panel, ident)).to_have_attribute("open", "")
    expect_path(ui_page, f"/m/services/row/{ident}")


@pytest.mark.parametrize("route", ["project/nope", "project/nope/row/web"])
def test_a_project_no_row_belongs_to_keeps_the_filter_and_says_no_service_belongs(seeded, ui_shell, ui_page, route):
    # services can't tell whether the project exists, so the page never says it doesn't.
    ui_page.goto(f"/m/services/{route}")
    panel = ui_page.locator("#moxi-panel > moxi-services-page")
    expect(list_part(panel)).to_have_attribute("data-state", "up")
    filt = panel.locator('[data-part="filter"]')
    expect(filt.locator('[data-line="project"]')).to_have_text("nope")
    listed = get(ui_shell, "api/rows")["rows"]
    expect(filt.locator('[data-line="shown"]')).to_have_text(f"0 of {services(len(listed))}")
    expect(list_part(panel).locator('moxi-ui-empty[data-line="no-service"]')).to_have_attribute(
        "line", "No service belongs to nope.")
    expect(list_part(panel)).not_to_contain_text("No project")
    expect(list_part(panel).locator('[data-line="unknown"]')).to_have_count(0)
    expect(panel.locator(".item")).to_have_count(0)
    expect_path(ui_page, "/m/services/project/nope")
    filt.get_by_role("button", name="Show all", exact=True).click()
    expect(list_part(panel).locator('[data-line="no-service"]')).to_have_count(0)
    expect(panel.locator(".item")).to_have_count(len(listed))
    expect_path(ui_page, "/m/services/")


@pytest.mark.parametrize(("route", "line"), [
    ("row/nosuch", "No service is named nosuch."),
    ("row/ui/nosuch", "No service is named ui/nosuch."),
    ("bogus/x", "This address names nothing on this page."),
])
def test_an_address_naming_nothing_here_opens_the_page_and_says_so(seeded, ui_page, route, line):
    ui_page.goto(f"/m/services/{route}")
    panel = ui_page.locator("#moxi-panel > moxi-services-page")
    expect(list_part(panel)).to_have_attribute("data-state", "up")
    said = list_part(panel).locator('[data-line="unknown"]')
    expect(said).to_have_text(line)
    expect(panel.locator("moxi-ui-row[open]")).to_have_count(0)
    expect(panel.locator('[data-part="filter"]')).to_have_count(0)
    expect_path(ui_page, "/m/services/")
    # Opening a row takes the line away.
    row(panel, "services/web").get_by_role("button", name="Open web", exact=True).click()
    expect(said).to_have_count(0)


def test_open_close_and_add_rewrite_the_address_and_back_leaves_the_page(seeded, ui_page):
    ui_page.goto("/m/ui/")
    ui_page.evaluate("""async () => (await import("/m/ui/client.js")).navigate("services", "")""")
    panel = ui_page.locator("#moxi-panel > moxi-services-page")
    expect(list_part(panel)).to_have_attribute("data-state", "up")
    entries = ui_page.evaluate("() => history.length")

    web = row(panel, "services/web")
    web.get_by_role("button", name="Open web", exact=True).click()
    expect(web).to_have_attribute("open", "")
    expect_path(ui_page, "/m/services/row/web")
    # One thing open at a time.
    row(panel, "services/spare").get_by_role("button", name="Open spare", exact=True).click()
    expect(panel.locator("moxi-ui-row[open]")).to_have_count(1)
    expect_path(ui_page, "/m/services/row/spare")
    row(panel, "services/spare").get_by_role("button", name="Close spare", exact=True).click()
    expect(panel.locator("moxi-ui-row[open]")).to_have_count(0)
    expect_path(ui_page, "/m/services/")
    # The row's own line opens it too.
    web.locator(".c-state").click()
    expect_path(ui_page, "/m/services/row/web")

    panel.get_by_role("button", name="Add a service", exact=True).click()
    expect(panel.locator("moxi-ui-row[open]")).to_have_count(0)
    expect_path(ui_page, "/m/services/add")
    aside = panel.locator('moxi-services-panel [data-part="panel"]')
    expect(aside.get_by_label("Command", exact=True)).to_be_focused()
    aside.get_by_role("radio", name="A unit already on this computer").click()
    expect_path(ui_page, "/m/services/adopt")
    aside.get_by_role("radio", name="A command to run").click()
    expect_path(ui_page, "/m/services/add")
    aside.get_by_role("button", name="Close", exact=True).click()
    expect(aside).to_have_count(0)
    expect_path(ui_page, "/m/services/")

    # No entry was added, so Back leaves the page.
    assert ui_page.evaluate("() => history.length") == entries
    ui_page.go_back()
    expect_path(ui_page, "/m/ui/")


def test_a_press_the_opened_rows_answer_moves_still_opens_its_row(seeded, ui_page):
    """An opened row draws its Log, Unit and foot once its own read answers, and the rows
    under it move down. A press that goes down on `Open` of a row below before the answer
    and comes up after it opens that row; a press dragged off the button opens nothing."""
    held: list = []
    ui_page.route(re.compile(r".*/m/services/api/row\?id=services%2Fweb$"), lambda route: held.append(route))
    panel = panel_of(ui_page)
    web = row(panel, "services/web")
    web.get_by_role("button", name="Open web", exact=True).click()
    expect(web.locator('[data-part="opened"] [data-line="State"]')).to_be_visible()
    for _ in range(HELD_MS // 50):
        if held:
            break
        ui_page.wait_for_timeout(50)
    assert held, "web's own read was not held"
    spare = row(panel, "services/spare")
    button = spare.get_by_role("button", name="Open spare", exact=True)
    button.scroll_into_view_if_needed()
    before = button.bounding_box()
    assert before is not None
    x, y = before["x"] + before["width"] / 2, before["y"] + before["height"] / 2

    ui_page.mouse.move(x, y)
    ui_page.mouse.down()
    ui_page.mouse.move(x, y - 40)
    ui_page.mouse.up()
    expect(web).to_have_attribute("open", "")
    expect(spare).not_to_have_attribute("open", "")

    ui_page.mouse.move(x, y)
    ui_page.mouse.down()
    for route in held:
        route.continue_()
    expect(web.locator('[data-part="foot"]')).to_be_visible()
    after = button.bounding_box()
    assert after is not None and after["y"] > y, (before, after)
    ui_page.mouse.up()
    expect(spare).to_have_attribute("open", "")
    expect(panel.locator("moxi-ui-row[open]")).to_have_count(1)
    expect_path(ui_page, "/m/services/row/spare")


# --- the list's states ----------------------------------------------------------------------

def test_the_first_read_shows_reading_until_it_answers(seeded, ui_page):
    held: list = []
    ui_page.route("**/m/services/api/rows", lambda route: held.append(route))
    ui_page.goto("/m/services/")
    panel = ui_page.locator("#moxi-panel > moxi-services-page")
    expect(list_part(panel)).to_have_attribute("data-state", "loading")
    reading = list_part(panel).locator('[data-line="loading"]')
    expect(reading).to_have_text("Reading…")
    expect(panel.locator("moxi-ui-row")).to_have_count(0)
    expect(panel.get_by_role("button", name="Add a service")).to_have_count(0)
    for route in held:
        route.continue_()
    ui_page.unroute("**/m/services/api/rows")
    expect(list_part(panel)).to_have_attribute("data-state", "up")
    expect(reading).to_have_count(0)


def test_a_page_server_that_isnt_answering_keeps_the_last_rows_dim_with_no_acts(seeded, ui_page):
    ui_page.goto("/m/services/row/web")
    panel = ui_page.locator("#moxi-panel > moxi-services-page")
    web = row(panel, "services/web")
    expect(web).to_have_attribute("open", "")
    drawn = panel.locator(".item").count()
    ui_page.route("**/m/services/api/rows", lambda route: route.abort())
    try:
        ui_page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
        expect(list_part(panel)).to_have_attribute("data-state", "down")
        notice = panel.locator('moxi-ui-notice[data-line="down"]')
        expect(notice).to_have_attribute("kind", "failure")
        expect(notice).to_have_attribute("summary", NOT_ANSWERING)
        expect(notice).to_have_attribute("cause", re.compile(r"^Last read .+\. It may have changed since\.$"))
        expect(panel.locator(".item")).to_have_count(drawn)
        expect(panel.locator(".grps.dim")).to_have_count(1)
        for gone in ('.c-act button', 'header [data-action="add"]',
                     "moxi-ui-row[open]", "moxi-ui-row[toggles]"):
            expect(panel.locator(gone)).to_have_count(0)
        dim = panel.evaluate("""page => {
          const style = getComputedStyle(page.shadowRoot.querySelector(".grps.dim"));
          return [style.getPropertyValue("--moxi-text").trim(), style.getPropertyValue("--moxi-text-dim").trim()];
        }""")
        assert dim[0] == dim[1] and dim[0] != "", dim
    finally:
        ui_page.unroute("**/m/services/api/rows")
    ui_page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
    expect(list_part(panel)).to_have_attribute("data-state", "up")
    expect(web).to_have_attribute("open", "")


def ink(line) -> tuple[str, str]:
    """A line's colour, `text` when it is `--moxi-text`, and its ground."""
    return tuple(line.evaluate("""el => {
      const probe = document.createElement("span");
      probe.style.color = "var(--moxi-text)";
      el.parentNode.append(probe);
      const text = getComputedStyle(probe).color;
      probe.remove();
      const style = getComputedStyle(el);
      return [style.color === text ? "text" : style.color, style.backgroundColor];
    }"""))


def test_a_store_that_cant_be_read_shows_its_sentence_and_no_rows(seeded, ui_page):
    shown_without_the_topic(ui_page)
    detail = "services' store is newer than this Moxi; fix: upgrade Moxi"
    as_rows(ui_page, {"state": "error", "detail": detail, "at": None, "rows": [], "problems": []})
    ui_page.goto("/m/services/")
    panel = ui_page.locator("#moxi-panel > moxi-services-page")
    expect(list_part(panel)).to_have_attribute("data-state", "error")
    notice = list_part(panel).locator('moxi-ui-notice[data-line="error"]')
    expect(notice).to_have_attribute("kind", "failure")
    expect(notice).to_have_attribute("summary", detail)
    expect(panel.locator("moxi-ui-row")).to_have_count(0)
    expect(panel.get_by_role("button", name="Add a service")).to_have_count(0)


def test_every_row_unknown_for_one_reason_says_the_supervisor_cant_be_read(seeded, ui_shell, ui_page):
    value = get(ui_shell, "api/rows")
    reason = "the supervisor didn't answer in time"
    for r in value["rows"]:
        r["verdict"] = {"state": "warn", "reason": reason, "fix": None, "unknown": True, "cause": "unknown"}
    shown_without_the_topic(ui_page)
    as_rows(ui_page, value)
    ui_page.goto("/m/services/")
    panel = ui_page.locator("#moxi-panel > moxi-services-page")
    expect(list_part(panel)).to_have_attribute("data-state", "unread")
    notice = panel.locator('moxi-ui-notice[data-line="unread"]')
    expect(notice).to_have_attribute("kind", "failure")
    expect(notice).to_have_attribute("summary", "Can't read the supervisor")
    expect(notice).to_have_attribute("cause", reason)
    # None rises: each stays in its group, dim.
    expect(panel.locator('[data-part="first"]')).to_have_count(0)
    expect(panel.locator('[data-part="group"] .item')).to_have_count(len(value["rows"]))
    expect(panel.locator(".grps.dim")).to_have_count(1)


def test_no_row_of_his_says_what_a_service_is(seeded, ui_shell, ui_page):
    value = get(ui_shell, "api/rows")
    # Moxi's rows only, running: the fake supervisor reads no module unit, and every row
    # unknown for one reason is a state of its own.
    value["rows"] = [r for r in value["rows"] if r["form"] == "module"]
    for r in value["rows"]:
        r["verdict"] = {"state": "ok", "reason": "running", "fix": None, "unknown": False, "cause": "running"}
    value["problems"] = [{"module": "notes", "reason": "its declarations failed: boom"}]
    shown_without_the_topic(ui_page)
    as_rows(ui_page, value)
    ui_page.goto("/m/services/")
    panel = ui_page.locator("#moxi-panel > moxi-services-page")
    expect(list_part(panel)).to_have_attribute("data-state", "up")
    summary = panel.locator('header [data-line="summary"]')
    expect(summary.locator('[data-line="sentence"]')).to_have_text("Nothing is down.")
    expect(summary.locator('[data-line="sentence-more"]')).to_have_text("You have added no services yet.")
    yours = panel.locator('[data-part="group"][data-group="yours"]')
    expect(yours.locator('[data-line="group"]')).to_have_text("Yours")
    empty = yours.locator('moxi-ui-empty[data-line="what"]')
    expect(empty).to_have_attribute("line", "You have added no services yet.")
    expect(empty).to_have_attribute(
        "detail",
        "A service is a command this computer keeps running, such as a dev server, or runs on a "
        "schedule, such as a nightly backup.")
    expect(yours.get_by_role("button", name="Add a service", exact=True)).to_have_count(1)
    expect(list_part(panel).locator('[data-line="module-problem"]')).to_have_text(
        "notes: its declarations failed: boom; its static daemons and timers are listed")


# --- confirmed acts -------------------------------------------------------------------------

#: A job key as the page mints one for `/api/act`.
JOB = re.compile(r"^[0-9a-f]{32}$")


def status_of(body: dict, state: str, lines: list | None = None) -> dict:
    """A job's status, as `/api/status` gives it, for the act `body` posted."""
    return {"job": body["job"], "act": body["act"], "id": body["id"], "state": state, "code": None,
            "lines": lines or [], "fix": None}


def test_the_closed_row_offers_one_act_and_the_foot_the_rest(seeded, ui_page):
    panel = panel_of(ui_page)

    def closed(ident: str):
        return row(panel, ident).locator('.c-act button[data-action]')

    expect(closed("services/sync-down")).to_have_text(["Start"])
    expect(closed("services/dep-audit")).to_have_text(["Run now"])
    expect(closed("services/web")).to_have_count(0)
    expect(closed("services/backup")).to_have_count(0)
    part = opened(panel, "services/web", "web")
    expect(part.locator('[data-part="foot"] button')).to_have_text(["Restart", "Stop", "Turn off", "Remove"])
    expect(part.locator('[data-line="stop-lasts"]')).to_have_text(
        "Stop lasts until the next login. Turn off keeps it off.")
    part = opened(panel, "services/backup", "backup")
    expect(part.locator('[data-part="foot"] button')).to_have_text(
        ["Run now", "Turn off", "Remove", "Run again", "Stop run"])
    expect(part.locator('[data-line="stop-lasts"]')).to_have_count(0)


def test_start_from_a_closed_row_reads_starting_then_running(seeded, ui_shell, ui_page):
    panel = panel_of(ui_page)
    posts = posts_to(ui_page, "api/act")
    item = row(panel, "services/startme")
    fact = item.locator('.c-state [data-line="fact"]')
    expect(fact).to_contain_text("stopped by hand")
    held: list = []

    def first_running(route) -> None:
        # The first read of the job says it runs, so the page shows it doing so.
        if not held:
            held.append(route.request.url)
            route.fulfill(json=status_of(posts[0].post_data_json, "running"))
        else:
            route.continue_()

    ui_page.route("**/m/services/api/status?job=*", first_running)
    try:
        item.get_by_role("button", name="Start startme", exact=True).click()
        expect(fact).to_have_text("starting")
        # Pressing the act button in a cell does not open the row.
        expect(item).not_to_have_attribute("open", "")
        # The row's fact says what is being done; the list draws no line of its own.
        expect(panel.get_by_text("An act is running.")).to_have_count(0)
        expect(panel.get_by_role("button", name="Open web", exact=True)).to_be_enabled()
        # The fake supervisor gives no start time, so the fact reads `running` alone.
        expect(fact).to_have_text(re.compile(r"^running"))
    finally:
        ui_page.unroute("**/m/services/api/status?job=*")
    assert len(posts) == 1, posts
    body = posts[0].post_data_json
    assert JOB.match(body.pop("job")) and body == {"act": "start", "id": "services/startme"}, body
    assert "idempotency-key" not in posts[0].headers
    expect(item.locator('[data-part="opened"]')).to_have_count(0)


def test_a_start_that_does_not_hold_keeps_the_row_open_with_its_lines(seeded, ui_page):
    panel = panel_of(ui_page)
    item = row(panel, "services/nostart")
    item.get_by_role("button", name="Start nostart", exact=True).click()
    part = item.locator('[data-part="opened"]')
    ended = part.locator('[data-line="ended"]')
    expect(ended.locator('[data-line="heavy"]')).to_have_text("Start did not hold.")
    expect(ended.locator('[data-line="job-line"]').first).to_contain_text("nostart")
    expect(ended.get_by_role("button", name="Start again nostart", exact=True)).to_be_visible()
    expect_path(ui_page, "/m/services/row/nostart")
    # Closing the row lets it go.
    item.get_by_role("button", name="Close nostart", exact=True).click()
    item.get_by_role("button", name="Open nostart", exact=True).click()
    expect(part.locator('[data-line="ended"]')).to_have_count(0)


#: How long a test waits for a route it holds to reach its handler.
HELD_MS = 10_000


def _failed_start_with_rows_held(ui_shell, ui_page, *, late_ms: int = 0):
    """Starts `nostart`, holding the list answer that makes its row rise. The handler that
    holds it runs after the request is announced, so this waits for it, inside Playwright
    calls so that it runs. `late_ms` makes the handler wait that long before it holds."""
    listed = get(ui_shell, "api/rows")
    before = deepcopy(listed)
    after = deepcopy(listed)
    before_rows = {found["id"]: found for found in before["rows"]}
    after_rows = {found["id"]: found for found in after["rows"]}
    state_fields = ("checked", "detail", "enabled", "ended", "exit", "last_run", "next_run",
                    "pid", "since", "state", "stopped", "streak", "verdict")
    for field in state_fields:
        before_rows["services/nostart"][field] = deepcopy(before_rows["services/paused"][field])
        after_rows["services/nostart"][field] = deepcopy(after_rows["services/sync-down"][field])

    held: list = []
    first = [True]
    holding = [True]

    def rows(route) -> None:
        if first[0]:
            first[0] = False
            route.fulfill(json=before)
        elif holding[0]:
            if late_ms:
                ui_page.wait_for_timeout(late_ms)
            if holding[0]:
                held.append(route)
            else:
                route.fulfill(json=after)
        else:
            route.fulfill(json=after)

    shown_without_the_topic(ui_page)
    ui_page.route("**/m/services/api/rows", rows)
    panel = panel_of(ui_page)
    item = row(panel, "services/nostart")
    with ui_page.expect_request("**/m/services/api/rows"):
        item.get_by_role("button", name="Start nostart", exact=True).click()
        expect(item.locator('[data-line="ended"] [data-line="heavy"]')).to_have_text("Start did not hold.")
    for _ in range(HELD_MS // 50):
        if held:
            break
        ui_page.wait_for_timeout(50)
    assert held, "the list answer was not held"
    expect(panel.locator('[data-group="yours"] .item[data-id="services/nostart"]')).to_have_count(1)

    def release() -> None:
        # A handler that runs while this fulfils, a late one included, answers by itself.
        holding[0] = False
        while held:
            held.pop(0).fulfill(json=after)

    return panel, item, release


@pytest.mark.parametrize("pressed", ["Close", "Start again"])
def test_a_press_that_straddles_the_list_answer_still_counts(seeded, ui_shell, ui_page, pressed):
    panel, item, release = _failed_start_with_rows_held(ui_shell, ui_page)
    button = item.get_by_role("button", name=f"{pressed} nostart", exact=True)
    button.focus()
    expect(button).to_be_focused()
    button.evaluate("element => { window.__servicesPressed = element; }")
    box = button.bounding_box()
    assert box is not None
    ui_page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    ui_page.mouse.down()

    release()
    expect(item).to_have_attribute("data-verdict", "fail")
    expect(panel.locator('[data-group="yours"] .item[data-id="services/nostart"]')).to_have_count(1)
    assert button.evaluate("element => element === window.__servicesPressed")
    expect(button).to_be_focused()

    if pressed == "Close":
        ui_page.mouse.up()
        expect(item.get_by_role("button", name="Open nostart", exact=True)).to_be_visible()
        expect(panel.locator('[data-part="first"] .item[data-id="services/nostart"]')).to_have_count(1)
    else:
        with ui_page.expect_request(lambda request: request.method == "POST"
                                    and request.url.endswith("/m/services/api/act")) as sent:
            ui_page.mouse.up()
        assert sent.value.post_data_json["act"] == "start"
        expect(item).to_have_attribute("data-open", "true")
        expect(panel.locator('[data-group="yours"] .item[data-id="services/nostart"]')).to_have_count(1)


def test_a_list_answer_held_by_a_late_handler_is_waited_for(seeded, ui_shell, ui_page):
    """The handler that holds the list answer runs a moment after the request is announced;
    the helper waits for it, so the row stays in its group until the release."""
    panel, item, release = _failed_start_with_rows_held(ui_shell, ui_page, late_ms=1500)
    release()
    expect(item).to_have_attribute("data-verdict", "fail")
    expect(panel.locator('[data-group="yours"] .item[data-id="services/nostart"]')).to_have_count(1)


def test_an_open_row_rises_only_after_it_closes(seeded, ui_shell, ui_page):
    panel, item, release = _failed_start_with_rows_held(ui_shell, ui_page)
    release()
    expect(item).to_have_attribute("data-verdict", "fail")
    expect(panel.locator('[data-group="yours"] .item[data-id="services/nostart"]')).to_have_count(1)
    # A route that names the row that is open already leaves it in its place.
    panel.evaluate("""async (page) => {
        page.route = "row/services/nostart";
        await page.updateComplete;
    }""")
    expect_path(ui_page, "/m/services/row/nostart")
    expect(panel.locator('[data-group="yours"] .item[data-id="services/nostart"]')).to_have_count(1)
    item.get_by_role("button", name="Close nostart", exact=True).click()
    expect(panel.locator('[data-part="first"] .item[data-id="services/nostart"]')).to_have_count(1)


def test_a_stop_from_the_foot_reads_stopped_by_hand(seeded, ui_shell, ui_page):
    panel = panel_of(ui_page)
    posts = posts_to(ui_page, "api/act")
    item = row(panel, "services/stopme")
    part = opened(panel, "services/stopme", "stopme")
    with ui_page.expect_response(lambda r: "/m/services/api/status?job=" in r.url
                                 and r.json().get("state") != "running") as ended:
        part.get_by_role("button", name="Stop stopme", exact=True).click()
    assert ended.value.json()["state"] == "done", ended.value.json()
    body = posts[0].post_data_json
    assert body["act"] == "stop" and body["id"] == "services/stopme" and JOB.match(body["job"]), body
    expect(item).to_have_attribute("data-verdict", "warn")
    # A fact in the text colour is the page's own, at line one's right.
    expect(item.locator('[data-line="fact"]')).to_contain_text("stopped by hand")
    expect(part.locator('[data-part="foot"] button').first).to_have_text("Start")
    status = get(ui_shell, f"api/status?job={body['job']}")
    assert (status["act"], status["id"], status["state"]) == ("stop", "services/stopme", "done"), status


def test_a_moxi_daemon_stopped_by_hand_reads_so_and_does_not_rise(seeded, ui_shell, ui_page):
    listed = {r["id"]: r for r in get(ui_shell, "api/rows")["rows"]}
    assert "cache/watch" in listed, sorted(listed)
    panel = panel_of(ui_page)
    item = row(panel, "cache/watch")
    part = opened(panel, "cache/watch",
                  listed["cache/watch"]["title"] or listed["cache/watch"]["name"])
    foot = part.locator('[data-part="foot"] button')
    expect(foot).to_have_text(["Restart", "Stop"])
    expect(part.locator('[data-line="stop-lasts"]')).to_have_count(0)
    foot.nth(1).click()
    # A fact in the text colour is the page's own, at line one's right.
    expect(item.locator('[data-line="fact"]')).to_contain_text("stopped by hand")
    expect(item).to_have_attribute("data-verdict", "warn")
    expect(item).to_have_attribute("data-cause", "stopped")
    expect(panel.locator('[data-part="first"] .item[data-id="cache/watch"]')).to_have_count(0)
    expect(panel.locator('[data-group="moxi"] .item[data-id="cache/watch"]')).to_have_count(1)
    now = {r["id"]: r for r in get(ui_shell, "api/rows")["rows"]}
    assert now["cache/watch"]["verdict"]["cause"] == "stopped", now["cache/watch"]


def test_run_again_and_stop_run_on_the_opened_timer(seeded, ui_page):
    panel = panel_of(ui_page)
    posts = posts_to(ui_page, "api/act")
    part = opened(panel, "services/backup", "backup")
    for name, act, extra in (("Run again", "run", {"restart": True}), ("Stop run", "stop", {})):
        with ui_page.expect_response(lambda r: "/m/services/api/status?job=" in r.url
                                     and r.json().get("state") != "running") as ended:
            part.get_by_role("button", name=f"{name} backup", exact=True).click()
        assert ended.value.json()["state"] == "done", ended.value.json()
        body = posts[-1].post_data_json
        assert JOB.match(body.pop("job")) and body == {"act": act, "id": "services/backup", **extra}, body
        expect(part.locator('[data-line="ended"]')).to_have_count(0)
    assert len({p.post_data_json["job"] for p in posts}) == 2


def test_an_act_the_job_refuses_says_not_done(seeded, ui_page):
    panel = panel_of(ui_page)
    posts = posts_to(ui_page, "api/act")
    ui_page.route("**/m/services/api/status?job=*", lambda route: route.fulfill(
        json=status_of(posts[-1].post_data_json, "refused", ["web: not now"])))
    try:
        part = opened(panel, "services/web", "web")
        part.get_by_role("button", name="Restart web", exact=True).click()
        ended = part.locator('[data-line="ended"]')
        expect(ended.locator('[data-line="heavy"]')).to_have_text("Not done.")
        expect(ended.locator('[data-line="job-line"]')).to_have_text(["web: not now"])
        expect(ended.get_by_role("button", name="Restart web", exact=True)).to_be_visible()
    finally:
        ui_page.unroute("**/m/services/api/status?job=*")


def test_a_lost_answer_says_the_act_may_have_been_done(seeded, ui_page):
    panel = panel_of(ui_page)

    def lost(route) -> None:
        route.fetch()               # the act is taken, and its answer never arrives
        route.fulfill(status=504, json={"error": "timeout"})

    ui_page.route("**/m/services/api/act", lost)
    try:
        part = opened(panel, "services/lostone", "lostone")
        part.get_by_role("button", name="Turn on lostone", exact=True).click()
        said = row(panel, "services/lostone").locator('[data-line="said"]')
        expect(said).to_have_attribute("data-tone", "warn")
        expect(said).to_have_text("Services' page server didn't answer; it may have been done.")
        # Told in the text colour, its left edge the plain border's, whatever its tone.
        assert ink(said) == ("text", "rgba(0, 0, 0, 0)")
        assert said.evaluate("""el => {
          const probe = document.createElement("span");
          probe.style.color = "var(--moxi-border-strong)";
          el.parentNode.append(probe);
          const edge = getComputedStyle(probe).color;
          probe.remove();
          return getComputedStyle(el).borderLeftColor === edge;
        }""")
    finally:
        ui_page.unroute("**/m/services/api/act")


# --- the in-place confirms ---------------------------------------------------------------

def confirm_of(part):
    return part.locator('[data-part="confirm"]')


def name_of(shell, ident: str) -> str:
    listed = {r["id"]: r for r in get(shell, "api/rows")["rows"]}[ident]
    return listed["title"] or listed["name"]


def done_after(page, press) -> dict:
    """Presses, and gives the status of the job the press started once it ends."""
    with page.expect_response(lambda r: "/m/services/api/status?job=" in r.url
                              and r.json().get("state") != "running") as ended:
        press()
    return ended.value.json()


def test_a_run_that_spends_usage_asks_in_place_then_runs(seeded, ui_page):
    panel = panel_of(ui_page)
    posts = posts_to(ui_page, "api/act")
    part = opened(panel, "services/agent-run", "agent-run")
    run = part.get_by_role("button", name="Run now · spends usage agent-run", exact=True)
    run.click()
    asked = confirm_of(part)
    expect(asked.locator('[data-line="ask"]')).to_have_text(
        "Run agent-run now? Its runs launch agent sessions, so this spends usage.")
    expect(asked).to_have_attribute("data-warn", "false")
    # No sheet: the step is in place.
    expect(ui_page.locator("moxi-ui-confirm")).to_have_count(0)
    asked.get_by_role("button", name="Cancel", exact=True).click()
    expect(asked).to_have_count(0)
    assert posts == []
    run.click()
    status = done_after(ui_page, lambda: confirm_of(part).get_by_role("button", name="Run now", exact=True).click())
    assert status["state"] == "done", status
    assert len(posts) == 1, posts
    body = posts[0].post_data_json
    assert JOB.match(body.pop("job")) and body == {"act": "run", "id": "services/agent-run"}, body
    expect(confirm_of(part)).to_have_count(0)


def test_remove_asks_in_place_with_what_goes_and_the_command_then_the_row_goes(seeded, ui_shell, ui_page):
    ready_copying(ui_page.context)
    panel = panel_of(ui_page)
    posts = posts_to(ui_page, "api/act")
    part = opened(panel, "services/goner", "goner")
    remove = part.get_by_role("button", name="Remove goner", exact=True)
    remove.click()
    asked = confirm_of(part)
    expect(asked.locator('[data-line="ask"]')).to_have_text("Remove goner?")
    expect(asked.locator('[data-line="Goes"] .f')).to_have_text("its entry and the unit Moxi wrote")
    expect(asked.locator('[data-line="Stays"] .f')).to_have_text(
        f"everything in {GONER_CWD}, its past lines in the system log")
    expect(asked.locator('[data-line="note"] .f')).to_have_text(
        "Moxi keeps no copy. To have it back, add it again with this command:")
    again = f"moxi services add goner --cwd {GONER_CWD} -- /usr/bin/python3 -m http.server"
    expect(asked.locator('[data-line="mono"]')).to_have_text(again)
    copy = asked.get_by_role("button", name=f"Copy {again}", exact=True)
    copy.click()
    expect(copy).to_have_text("Copied")
    assert copied(ui_page) == again
    asked.get_by_role("button", name="Keep it", exact=True).click()
    expect(asked).to_have_count(0)
    assert posts == []
    remove.click()
    status = done_after(ui_page, lambda: confirm_of(part).get_by_role("button", name="Remove", exact=True).click())
    assert status["state"] == "done", status
    expect(row(panel, "services/goner")).to_have_count(0)
    body = posts[0].post_data_json
    assert JOB.match(body.pop("job")) and body == {"act": "remove", "id": "services/goner"}, body
    assert "goner" not in stored(ui_shell)


#: Three sessions in slots 1, 3 and 4.
THREE = tuple({"number": n, "state": "occupied", "idle": False, "label": label}
              for n, label in ((1, "kestrel-web"), (3, "planner"), (4, "builder-1")))


def test_the_slots_servers_restart_with_nothing_in_use_goes_plain(seeded, units_base, ui_shell, ui_page):
    slots_said(units_base)
    name = name_of(ui_shell, SLOTS)
    panel = panel_of(ui_page)
    posts = posts_to(ui_page, "api/act")
    part = opened(panel, SLOTS, name)
    expect(label(part, "Needs it").locator('[data-line="text"]')).to_have_text("Nothing is running in its slots.")
    with ui_page.expect_request("**/m/services/api/ends?id=*"):
        status = done_after(ui_page, lambda: press(part.get_by_role("button", name=f"Restart {name}", exact=True)))
    assert status["state"] == "done", status
    expect(confirm_of(part)).to_have_count(0)
    body = posts[0].post_data_json
    assert JOB.match(body.pop("job")) and body == {"act": "restart", "id": SLOTS}, body
    expect(panel.locator("button[data-warn]")).to_have_count(0)


def drawn_in(page, token: str) -> str:
    """The colour a text in `token` renders as on `page`, in the theme it shows."""
    return page.evaluate("""t => { const s = document.createElement("span");
        s.style.color = `var(${t})`; document.body.append(s);
        const c = getComputedStyle(s).color; s.remove(); return c; }""", token)


def test_the_slots_servers_stop_with_sessions_asks_in_the_warning_colour(seeded, units_base, ui_shell, ui_page):
    slots_said(units_base, slots=(*THREE, {"number": 2, "state": "free", "idle": False}),
               jobs=({"name": "nightly", "running": True},))
    name = name_of(ui_shell, SLOTS)
    panel = panel_of(ui_page)
    posts = posts_to(ui_page, "api/act")
    part = opened(panel, SLOTS, name)
    part.get_by_role("button", name=f"Stop {name}", exact=True).click()
    asked = confirm_of(part)
    expect(asked.locator('[data-line="ask"]')).to_have_text("Stop the slots server and end 3 sessions?")
    expect(asked.locator('[data-line="Ends now"] .f')).to_have_text(
        "kestrel-web in slot 1, planner in slot 3, builder-1 in slot 4, 1 open slot, 1 job")
    expect(asked.locator('[data-line="Stops"] .f')).to_have_text("launching into a slot, until it is started again")
    expect(asked.locator('[data-line="Stays"] .f')).to_have_text("sessions outside the slots")
    expect(asked.locator('[data-line="note"] .f')).to_have_text(
        "A working session is cut off mid-turn. This cannot be taken back.")
    expect(asked).to_have_attribute("data-warn", "true")
    go = asked.get_by_role("button", name="Stop it and end 3 sessions", exact=True)
    expect(go).to_be_visible()
    # The warning colour is on its two acts only, and on the confirm's question.
    warned = panel.locator('button[data-warn="true"]')
    expect(warned).to_have_text(["Restart", "Stop"])
    danger, text = drawn_in(ui_page, "--moxi-danger"), drawn_in(ui_page, "--moxi-text")
    assert danger != text, (danger, text)
    colours = [el.evaluate("e => getComputedStyle(e).color") for el in
               (warned.first, warned.last, asked.locator('[data-line="ask"]'), go)]
    assert colours == [danger] * 4, (colours, danger)
    assert go.evaluate("e => getComputedStyle(e).borderTopColor") == danger
    expect(part.locator('[data-part="foot"] button.w')).to_have_text(["Restart", "Stop"])
    asked.get_by_role("button", name="Keep it running", exact=True).click()
    expect(asked).to_have_count(0)
    assert posts == []


def test_a_risen_slots_server_restart_from_the_closed_row_asks_then_goes_with_its_count(
        seeded, units_base, ui_shell, ui_page):
    slots_said(units_base, slots=THREE)
    listed = get(ui_shell, "api/rows")
    for found in listed["rows"]:
        if found["id"] == SLOTS:
            found["verdict"] = {**found["verdict"], "state": "fail", "cause": "health",
                                "reason": "tmux doesn't answer on its socket"}
    shown_without_the_topic(ui_page)
    as_rows(ui_page, listed)
    panel = panel_of(ui_page)
    posts = posts_to(ui_page, "api/act")
    item = panel.locator(f'[data-part="first"] .item[data-id="{SLOTS}"]')
    item.locator('.c-act button[data-action="restart"]').click()
    asked = confirm_of(item)
    expect(asked.locator('[data-line="ask"]')).to_have_text("Restart the slots server and end 3 sessions?")
    expect_path(ui_page, f"/m/services/row/{SLOTS}")
    status = done_after(ui_page, lambda: asked.get_by_role(
        "button", name="Restart it and end 3 sessions", exact=True).click())
    assert status["state"] == "done", status
    body = posts[0].post_data_json
    assert JOB.match(body.pop("job")) and body == {"act": "restart", "id": SLOTS, "ends": 3}, body


def test_the_guard_refusing_a_grown_count_shows_the_warning_anew(seeded, units_base, ui_shell, ui_page):
    slots_said(units_base, slots=THREE[:1])
    name = name_of(ui_shell, SLOTS)
    panel = panel_of(ui_page)
    posts = posts_to(ui_page, "api/act")
    part = opened(panel, SLOTS, name)
    part.get_by_role("button", name=f"Stop {name}", exact=True).click()
    asked = confirm_of(part)
    expect(asked.locator('[data-line="ask"]')).to_have_text("Stop the slots server and end 1 session?")
    # Two more sessions start before he confirms: the guard refuses, and he is asked anew.
    slots_said(units_base, slots=THREE)
    with ui_page.expect_response("**/m/services/api/act") as answer:
        asked.get_by_role("button", name="Stop it and end 1 session", exact=True).click()
    assert answer.value.status == 422, answer.value.json()
    assert posts[0].post_data_json["ends"] == 1
    expect(asked.locator('[data-line="ask"]')).to_have_text("Stop the slots server and end 3 sessions?")
    expect(asked.get_by_role("button", name="Stop it and end 3 sessions", exact=True)).to_be_visible()
    asked.get_by_role("button", name="Keep it running", exact=True).click()
    assert len(posts) == 1
    assert {r["id"]: r for r in get(ui_shell, "api/rows")["rows"]}[SLOTS]["state"] == "active"


def test_slots_that_cant_be_read_ask_with_the_unread_warning_and_send_its_marker(seeded, units_base, ui_shell,
                                                                                 ui_page):
    slots_said(units_base, ok=False, why="its tmux server didn't answer")
    name = name_of(ui_shell, SLOTS)
    panel = panel_of(ui_page)
    posts = posts_to(ui_page, "api/act")
    part = opened(panel, SLOTS, name)
    part.get_by_role("button", name=f"Restart {name}", exact=True).click()
    asked = confirm_of(part)
    expect(asked.locator('[data-line="ask"]')).to_have_text(
        "Moxi can't read the slots, so stopping it may end sessions in them.")
    expect(asked).to_have_attribute("data-warn", "true")
    expect(panel.locator('button[data-warn="true"]')).to_have_text(["Restart", "Stop"])
    status = done_after(ui_page, lambda: asked.get_by_role("button", name="Restart it anyway", exact=True).click())
    assert status["state"] == "done", status
    body = posts[0].post_data_json
    assert JOB.match(body.pop("job")) and body == {"act": "restart", "id": SLOTS, "ends_unread": True}, body


def test_ui_shells_stop_is_a_command_and_its_restart_reloads_the_page(seeded, ui_shell, ui_page):
    ready_copying(ui_page.context)
    name = name_of(ui_shell, SHELL)
    panel = panel_of(ui_page)
    part = opened(panel, SHELL, name)
    stop = label(part, "Stop")
    expect(stop.locator('[data-line="text"]')).to_have_text("Stopping it closes this page, so it is done at the terminal:")
    expect(stop.locator('[data-line="mono"]')).to_have_text("moxi services stop ui/shell")
    stop.get_by_role("button", name="Copy moxi services stop ui/shell", exact=True).click()
    assert copied(ui_page) == "moxi services stop ui/shell"
    foot = part.locator('[data-part="foot"]')
    expect(foot.locator("button")).to_have_text(["Restart"])
    expect(foot.locator('[data-line="shell-restart"]')).to_have_text("Restart reloads this page.")
    ui_page.evaluate("window.beforeTheRestart = true")
    with ui_page.expect_event("load"):
        status = done_after(ui_page, lambda: foot.get_by_role("button", name=f"Restart {name}", exact=True).click())
    assert status["state"] == "done", status
    assert ui_page.evaluate("window.beforeTheRestart") is None
    expect(ui_page.locator('#moxi-panel > moxi-services-page section[data-part="list"]')).to_have_attribute(
        "data-state", "up")


# --- width ----------------------------------------------------------------------------------

def test_the_page_and_the_block_fit_a_phone(seeded, ui_page, ui_width_check):
    ui_width_check(ui_page, module="services")
    expect(ui_page.locator("#moxi-panel > moxi-services-page section[data-part=\"list\"]")
           ).to_have_attribute("data-state", "up")
    ui_width_check(ui_page, module="services", name="summary")


#: Each list row's name that its row cuts: shown in less than its own width.
_CUT_NAMES = """() => {
  const host = document.querySelector('#moxi-panel > moxi-services-page');
  return [...host.shadowRoot.querySelectorAll('moxi-ui-row')].flatMap((row) => {
    const name = row.shadowRoot.querySelector('.name');
    return name !== null && name.scrollWidth > name.clientWidth + 1 ? [name.textContent.trim()] : [];
  });
}"""


@pytest.mark.parametrize("width", [1280, 400])
def test_the_list_an_opened_row_its_warning_and_the_panel_fit_the_width(seeded, units_base, ui_shell, ui_page,
                                                                         ui_width_check, width):
    slots_said(units_base, slots=THREE)
    ui_page.set_viewport_size({"width": width, "height": 800})
    panel = panel_of(ui_page)
    ui_width_check(ui_page, width=width)
    name = name_of(ui_shell, SLOTS)
    part = opened(panel, SLOTS, name)
    ui_width_check(ui_page, width=width)
    part.get_by_role("button", name=f"Stop {name}", exact=True).click()
    asked = confirm_of(part)
    expect(asked).to_have_attribute("data-warn", "true")
    ui_width_check(ui_page, width=width)
    asked.get_by_role("button", name="Keep it running", exact=True).click()
    expect(asked).to_have_count(0)
    panel.locator("header").get_by_role("button", name="Add a service", exact=True).click()
    expect(panel.locator('moxi-services-panel [data-part="panel"]')).to_be_visible()
    ui_width_check(ui_page, width=width)


def test_at_a_phones_width_a_row_is_a_card_with_its_labels_and_narrow_drops_columns(seeded, ui_page):
    # Under 960 px of box What it does drops first, then Kind under 800 px.
    ui_page.set_viewport_size({"width": 940, "height": 900})
    panel = panel_of(ui_page)
    web = row(panel, "services/web")
    expect(web.locator(".c-what")).to_be_hidden()
    expect(web.locator(".c-kind")).to_be_visible()
    ui_page.set_viewport_size({"width": 780, "height": 900})
    expect(web.locator(".c-what")).to_be_hidden()
    expect(web.locator(".c-kind")).to_be_hidden()
    # At 390 px, column headers hide and each row stacks into a card with data-label.
    ui_page.set_viewport_size({"width": 390, "height": 844})
    expect(panel.locator(".moxi-labels")).to_be_hidden()
    cells = [web.locator(cls) for cls in (".c-service", ".c-what", ".c-kind", ".c-state")]
    for cell in cells:
        expect(cell).to_be_visible()
    boxes = [cell.bounding_box() for cell in cells]
    assert all(b is not None for b in boxes)
    tops = [b["y"] for b in boxes]
    assert tops == sorted(tops) and len(set(tops)) == len(tops), tops
    lefts = {round(b["x"]) for b in boxes}
    assert len(lefts) == 1, lefts
    labels = [cell.evaluate("(el) => getComputedStyle(el, '::before').content") for cell in cells[1:]]
    assert labels == ['"What it does"', '"Kind"', '"State"'], labels
    assert ui_page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_no_text_is_cut_across_the_four_widths_with_long_names_and_an_open_row(seeded, ui_shell, ui_page):
    listed = deepcopy(get(ui_shell, "api/rows"))
    long_row = deepcopy(next(r for r in listed["rows"] if r["id"] == "services/web"))
    long_row["id"] = "services/very-long-service-name-for-clip-testing-across-widths"
    long_row["name"] = "very-long-service-name-for-clip-testing-across-widths"
    long_row["doc"] = "serves a long documentation tree from /srv/projects/documentation/published/html"
    long_row["verdict"] = {"state": "fail", "reason": "exited with status 1", "fix": None,
                           "unknown": False, "cause": "not-running"}
    long_row["state"] = "failed"
    listed["rows"].append(long_row)
    shown_without_the_topic(ui_page)
    as_rows(ui_page, listed)
    panel = panel_of(ui_page)
    read = check_clipped(ui_page)
    assert sorted({one["width"] for one in read}) == [390, 1280, 1440, 1920]
    ui_page.set_viewport_size({"width": 1280, "height": 900})
    opened(panel, "services/web", "web")
    check_clipped(ui_page)


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_rows_of_every_kind_and_state_cut_off_no_text(seeded, shell_clock, ui_shell, ui_page,
                                                      ui_render, pytestconfig):
    if shell_clock == "24-hour" and pytestconfig.getoption("--ui-shots"):
        pytest.skip("the 12-hour run shoots the Services page")
    listed = deepcopy(get(ui_shell, "api/rows"))
    unknown_row = deepcopy(next(r for r in listed["rows"] if r["id"] == "services/spare"))
    unknown_row["id"] = "services/mystery-worker"
    unknown_row["name"] = "mystery-worker"
    unknown_row["doc"] = "background worker whose unit state could not be read"
    unknown_row["verdict"] = {"state": "warn", "reason": "supervisor returned no state for unit",
                              "fix": None, "unknown": True, "cause": "unknown"}
    listed["rows"].append(unknown_row)
    shown_without_the_topic(ui_page)
    as_rows(ui_page, listed)
    panel_of(ui_page)
    ui_render(ui_page, module="services", fixed_text=True)
    ui_render(ui_page, module="services", route="row/web", fixed_text=True)


# --- themes -------------------------------------------------------------------------------

def test_state_colours_only_appear_on_marks_and_notices_and_slots_warning_uses_danger(
        seeded, units_base, ui_shell, ui_page):
    # With three sessions in the slots, read by a Stop the operator keeps from going, the
    # server's two acts are in the warning colour; tiles and chips take no state colour.
    slots_said(units_base, slots=THREE)
    panel = panel_of(ui_page)
    name = name_of(ui_shell, SLOTS)
    part = opened(panel, SLOTS, name)
    part.get_by_role("button", name=f"Stop {name}", exact=True).click()
    confirm_of(part).get_by_role("button", name="Keep it running", exact=True).click()
    expect(confirm_of(part)).to_have_count(0)
    expect(panel.locator('button[data-warn="true"]')).to_have_text(["Restart", "Stop"])
    for scheme in ("light", "dark"):
        ui_page.emulate_media(color_scheme=scheme)
        ui_page.wait_for_timeout(100)
        checked = ui_page.evaluate("""() => {
          const host = document.querySelector('#moxi-panel > moxi-services-page');
          const probe = (token) => {
            const span = document.createElement('span');
            span.style.color = `var(${token})`;
            host.shadowRoot.append(span);
            const colour = getComputedStyle(span).color;
            span.remove();
            return colour;
          };
          const states = [probe('--moxi-state-done'), probe('--moxi-state-yours'), probe('--moxi-state-failed')];
          const badTiles = [...host.shadowRoot.querySelectorAll('.moxi-tile, .moxi-chip')].filter((el) => {
            const st = getComputedStyle(el);
            return states.includes(st.color) || states.includes(st.backgroundColor) || states.includes(st.borderTopColor);
          }).length;
          return { badTiles, text: probe('--moxi-text'), bg: probe('--moxi-bg') };
        }""")
        assert checked["badTiles"] == 0, (scheme, checked)
