"""The list of sessions on sessions' page, in a browser, through a real shell that starts
sessions' real page server: the groups and their count lines; a row's six cells, with or
without a typed message, and its chevron, by click and from the keyboard; a day's `Show`
for the rows past its first eight; the line for the sessions a program started, shown, hidden and absent;
`Earlier`; each filter and `Clear`; the find field by folder and by id; a list read again
when its tab is shown; the line for compressed Codex sessions; the empty and the
filtered-empty state; the line for a harness whose sessions could not be read; a route
the page has no view for; the 360 px width check, and the toolbar wrapped at 360 px with
each filter whole; the page's column and each group's framed table; each row's cells on
one line from 1280 px up.

Three shells, each over roots of its own written with `moxi_sessions.testing`: one with
sessions of every kind, one with none, and one whose Codex root cannot be listed. The first
leaves projects out, so its filter line shows `Folder`; `test_browser_project_filter.py`
checks `Project` in its place. Every
session is timed from the moment the test runs; a past day's sessions are set at that
day's noon in the zone the shell's time setting names, so no test depends on the hour it
runs at. The tests that read a time or a day's words run in both of ui's time
arrangements (`ui_times`), the browser's own zone and clock set opposite to the shell's.
"""

from __future__ import annotations

import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import expect

from moxi_sessions.testing import ClaudeTranscript, CodexRollout, OpenCodeDb

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

LIST = "#moxi-panel > moxi-sessions-page moxi-sessions-list"
#: How many sessions the seeded roots hold, and how many of them are Claude Code's.
ALL = 26
CLAUDE = 24
PROMPT = "Run the suite and report every diff."


def sid(n: int) -> str:
    return f"0190b000-0000-7000-8000-{n:012x}"


def tid(n: int) -> str:
    return f"0190c000-0000-7000-8000-{n:012x}"


_days = pytest.importorskip("moxi_ui.testing.days", reason="ui is not installed")
_times = pytest.importorskip("moxi_ui.testing.times", reason="ui is not installed")
#: The zone every shell's time setting names here, the one ui's time arrangements set.
ZONE = _times.ZONE
#: Today and the days before it in that zone.
DAYS = _days.Days(zone=ZONE)
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def noon(days_ago: int) -> datetime:
    """Noon of the day `days_ago` days before today, in the shell's zone."""
    return DAYS.noon(days_ago)


def day_key(days_ago: int) -> str:
    return DAYS.key(days_ago)


def date_words(days_ago: int) -> str:
    """A day as the page words a date: `Nov 6`, or `2025-11-06` in another year."""
    day = DAYS.day(days_ago)
    return f"{MONTHS[day.month - 1]} {day.day}" if day.year == DAYS.today().year else day.isoformat()


def day_words(days_ago: int) -> str:
    """A day as the page words one in a sentence: today, yesterday, a weekday in the past
    week, else its date."""
    if -1 <= days_ago <= 1:
        return {-1: "tomorrow", 0: "today", 1: "yesterday"}[days_ago]
    return WEEKDAYS[DAYS.day(days_ago).weekday()] if abs(days_ago) <= 6 else date_words(days_ago)


def day_label(days_ago: int) -> str:
    return f"{WEEKDAYS[DAYS.day(days_ago).weekday()]} {date_words(days_ago)}"


def clock_words(times, hour: int, minute: int) -> str:
    """A time of day in the arrangement's clock."""
    if times.clock == "12-hour":
        return f"{hour % 12 or 12}:{minute:02d} {'AM' if hour < 12 else 'PM'}"
    return f"{hour:02d}:{minute:02d}"


def clock_pattern(times) -> str:
    """A pattern for a time of day in the arrangement's clock, and in no other."""
    return r"\d{1,2}:\d\d [AP]M" if times.clock == "12-hour" else r"\d\d:\d\d"


def days_since(moment: datetime) -> int:
    """How many days before today `moment`, in the shell's zone, fell. Today is read now,
    as the page reads it, since midnight may have passed since `DAYS` was anchored."""
    return (datetime.now(ZoneInfo(ZONE)).date() - moment.date()).days


def near_words(at: float, times) -> str:
    """A moment of the past week as the page words one beside today, in the shell's zone
    and the arrangement's clock: `today 6:45 PM`, `yesterday 23:10`."""
    moment = datetime.fromtimestamp(at, ZoneInfo(ZONE))
    return f"{day_words(days_since(moment))} {clock_words(times, moment.hour, moment.minute)}"


def noon_words(times) -> str:
    """Noon in the arrangement's clock."""
    return clock_words(times, 12, 0)


def changed_at(path: Path, at: float) -> None:
    stamp = int(at * 1_000_000_000)
    os.utime(path, ns=(stamp, stamp))


def claude(root: Path, n: int, at: float, *, program: bool = False, typed: str | None = None,
           work_dir: str = "proj-a", name: str | None = None, subagents: int = 0) -> None:
    """A Claude Code session last changed at `at`: started in a terminal, or by a program;
    with a typed message only when `typed` gives one."""
    t = ClaudeTranscript(root, session_id=sid(n), cwd=f"/work/{work_dir}", project=f"-work-{work_dir}",
                         entrypoint="sdk-cli" if program else "cli", start=at - 600)
    if name is not None:
        t.title(name)
    if typed is not None:
        t.user(typed, origin="human")
    else:
        t.user("A message no person typed.")
    for k in range(subagents):
        sub = t.subagent(f"a0190b000000000{k + 1}", description=f"look at part {k + 1}")
        sub.user("look")
        sub.assistant("looked")
    t.assistant("Done.")
    changed_at(t.write(), at)


def env_of(base: Path) -> dict:
    return {"env": {"CLAUDE_CONFIG_DIR": str(base / "claude-home"), "CODEX_HOME": str(base / "codex-home")}}


def seed(env: dict[str, str]) -> None:
    """Sessions of every kind the list meets:

    * two changed in the last hour: one named, with a typed message and two subagents;
      one with no typed message;
    * two days back: ten started in a terminal and three by a program;
    * three days back: two started by a program and none in a terminal;
    * four days back a Codex session, and a compressed rollout beside it; five days back
      an OpenCode session; six, seven and eight days back one Claude Code session each;
    * older than those seven days: one a day from nine to eleven days back, and one forty
      days back.
    """
    root = Path(env["CLAUDE_CONFIG_DIR"]) / "projects"
    now = time.time()
    claude(root, 1, now - 600, typed=PROMPT, name="fix-tooltips", subagents=2)
    claude(root, 2, now - 1200, work_dir="proj-b")
    for k in range(10):
        claude(root, 10 + k, noon(2).timestamp() + 60 * k, typed=f"Task {k}.")
    for k in range(3):
        claude(root, 20 + k, noon(2).timestamp() - 60 * (k + 1), program=True)
    for k in range(2):
        claude(root, 30 + k, noon(3).timestamp() + k, program=True)
    for k, days in enumerate((6, 7, 8, 9, 10, 11, 40)):
        claude(root, 40 + k, noon(days).timestamp())

    rollout = CodexRollout(Path(env["CODEX_HOME"]) / "sessions", thread_id=tid(1), cwd="/work/proj-b",
                           start=noon(4).timestamp() - 600)
    rollout.turn()
    rollout.user("Do the thing.")
    rollout.assistant("Done.")
    changed_at(rollout.write(), noon(4).timestamp())
    rollout.path.with_name(f"rollout-2026-10-30T10-00-00-{tid(2)}.jsonl.zst").write_bytes(b"not read")

    db = OpenCodeDb(Path(env["XDG_DATA_HOME"]) / "opencode")
    db.session(title="a title the harness made", work_dir="/work/proj-c", at=noon(5).timestamp())
    db.write()


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory) -> dict:
    return {**env_of(tmp_path_factory.mktemp("harnesses")), "leave_out": ["projects"]}


def in_zone(shell) -> None:
    """Set `shell`'s time setting to `ZONE`, so its page server cuts days and shows times
    there: the days `DAYS` gives are the page's."""
    _times.TimeArrangement("24-hour").apply(shell)


@pytest.fixture(scope="module")
def seeded(ui_shell) -> None:
    in_zone(ui_shell)
    seed(ui_shell.env)


def times_page(times, shell):
    """A page signed in on `shell` in the arrangement `times`."""
    return times.context(shell).pages[0]


@pytest.fixture(scope="module")
def bare_shell(ui_shells, tmp_path_factory):
    """A shell on a machine with no session: the harnesses' roots do not exist."""
    return ui_shells(**env_of(tmp_path_factory.mktemp("no-harness")))


@pytest.fixture(scope="module")
def broken_shell(ui_shells, tmp_path_factory):
    """A shell with one Claude Code session and a Codex root that cannot be listed."""
    shell = ui_shells(**env_of(tmp_path_factory.mktemp("broken")))
    claude(Path(shell.env["CLAUDE_CONFIG_DIR"]) / "projects", 1, time.time() - 600, typed=PROMPT)
    codex = Path(shell.env["CODEX_HOME"])
    codex.mkdir(parents=True)
    (codex / "sessions").write_text("not a folder")
    return shell


def open_list(page, route: str = ""):
    page.goto(f"/m/sessions/{route}")
    return page.locator(LIST)


def group(view, key: str):
    return view.locator(f'section[data-group="{key}"]')


def row(view, harness: str, session: str):
    return view.locator(f'moxi-ui-row[data-key="{harness}/{session}"]')


def keys(rows, count: int) -> list[str]:
    """The sessions `rows` are of, in order, once there are `count` of them."""
    expect(rows).to_have_count(count)
    return rows.evaluate_all("rows => rows.map((row) => row.dataset.key)")


def count_line(view):
    return view.locator('[data-line="count"]')


#: A filter button's classes once its filter is set.
SET = re.compile(r"(?:^|\s)set(?:\s|$)")


def filter_button(view, key: str):
    return view.locator(f'[data-filter="{key}"] > button')


def test_the_page_keeps_the_contract_and_has_its_title_over_the_counts(seeded, ui_contexts, ui_times, ui_component_check):
    check = ui_component_check(ui_times.context().pages[0], "sessions", "page", keep=True, allow=("launcher", "turns", "cache", "comms"))
    assert check.element == "moxi-sessions-page"
    view = check.locator.locator("moxi-sessions-list")
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    expect(view.get_by_role("heading", level=1)).to_have_text("Sessions")
    summary = view.locator('[data-part="summary"]')
    expect(summary).to_contain_text(f"{ALL} sessions")
    expect(summary.locator("b").last).to_have_text(str(ALL))
    ui_times.check(check.locator)


def test_the_page_is_one_centred_column_with_each_group_a_framed_table(seeded, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    page.set_viewport_size({"width": 1920, "height": 900})
    view = open_list(page)
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    column = view.locator(".moxi-page")
    box = column.bounding_box()
    assert 1100 <= box["width"] <= 1300, box
    panel = page.locator("#moxi-panel").bounding_box()
    assert abs((box["x"] - panel["x"]) - (panel["x"] + panel["width"] - box["x"] - box["width"])) <= 2, (box, panel)
    recent = group(view, "recent")
    expect(recent.get_by_role("heading", level=2)).to_have_text("Active recently")
    table = recent.get_by_role("table", name="Active recently")
    expect(table.get_by_role("columnheader")).to_have_text(
        ["Session", "Folder", "State", "Last message", "Cache", "Harness", "Open"])
    expect(table.locator("moxi-ui-row")).to_have_count(2)
    edge = recent.locator(".moxi-box").evaluate("box => getComputedStyle(box).borderTopStyle")
    assert edge == "solid"
    ui_times.check(page)


def test_the_groups_are_active_recently_then_the_days_then_earlier(seeded, ui_shell, ui_contexts, ui_times):
    view = open_list(times_page(ui_times, ui_shell))
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    labels = ["Active recently"] + [day_label(n) for n in range(2, 9)] + ["Earlier"]
    expect(view.locator('section [data-line="label"]')).to_have_text(labels)
    expect(view.locator("section")).to_have_count(9)
    assert keys(group(view, "recent").locator("moxi-ui-row"), 2) == [f"claude/{sid(1)}", f"claude/{sid(2)}"]
    expect(group(view, day_key(4)).locator("moxi-ui-row")).to_have_attribute(
        "name", re.compile(rf"^proj-b · started {re.escape(day_words(4))} "))
    expect(group(view, day_key(5)).locator("moxi-ui-row")).to_have_attribute(
        "name", f"proj-c · started {day_words(5)} {noon_words(ui_times)}")
    expect(group(view, day_key(7)).locator("moxi-ui-row")).to_have_attribute(
        "name", f"proj-a · started {day_words(7)} {clock_words(ui_times, 11, 50)}")
    expect(view.locator("moxi-ui-row[open]")).to_have_count(0)
    ui_times.check(view)


def cells(row_):
    return row_.get_by_role("cell")


def test_a_row_is_one_line_of_six_cells_whether_or_not_it_has_a_typed_message(seeded, ui_shell, ui_contexts, ui_times):
    page = times_page(ui_times, ui_shell)
    page.set_viewport_size({"width": 1440, "height": 900})
    view = open_list(page)
    two = row(view, "claude", sid(1))
    expect(two.locator('[slot="cell"]')).to_have_count(6)
    expect(two.locator(".name")).to_have_text("fix-tooltips")
    expect(two.locator(".where")).to_have_text("proj-a")
    state = two.locator(".c-state")
    expect(state.locator("moxi-ui-mark")).to_have_attribute("state", "off")
    expect(state).to_have_text(re.compile(r"^\s*not running in Moxi · 2 subagents\s*$"))
    expect(two.locator(".c-time")).to_have_text(re.compile(r"^(?:yesterday )?\d"))
    expect(two.locator(".c-harness")).to_have_text("Claude Code")
    # The typed message is the opened row's, not the line's.
    expect(two.locator('[slot="cell"]').filter(has_text=PROMPT)).to_have_count(0)
    expect(two).to_have_attribute("said-by", "you")
    expect(two).to_have_attribute("time", re.compile(r"^(?:yesterday )?\d"))
    expect(two.get_by_role("button", name="Open fix-tooltips")).to_be_visible()

    one = row(view, "claude", sid(2))
    expect(one.locator(".name")).to_have_text(re.compile(r"^proj-b · started (?:today|yesterday) "))
    expect(one.locator(".c-state")).to_have_text(re.compile(r"^\s*not running in Moxi\s*$"))
    for empty in (".where", ".c-time", ".c-cache"):
        expect(one.locator(empty)).to_be_empty()
    expect(one.locator('[slot="acts"]')).to_have_count(0)
    for absent in ("where", "lead", "time", "said-by", "rest", "fact"):
        expect(one).not_to_have_attribute(absent, re.compile(""))
    # One line at the kit's row height; just after midnight its name says yesterday and may take two.
    assert one.evaluate_all(WRAPPED_ROWS) == []
    if "yesterday" not in one.locator(".name").inner_text():
        assert one.bounding_box()["height"] <= 41
    ui_times.check(view)


#: Each session row whose cells' words take more than one line: a cell's words are one
#: line while their box is less than one and a half lines high. A cell whose time is
#: yesterday's may take two, since the day makes it longer: just after midnight that is a
#: session of the last hour. So may a cell that holds a day written with its year, as one
#: of last year is in January's first days. For each row with more, its key
#: and, for each of its cells, its class, its width, the width its words would take on one
#: line and how high they stand.
WRAPPED_ROWS = """(rows) => rows.map((row) => {
  const cells = [...row.querySelectorAll(':scope > [slot="cell"]')].map((cell) => {
    const range = document.createRange();
    range.selectNodeContents(cell);
    const style = getComputedStyle(cell);
    const line = parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.2;
    const high = range.getBoundingClientRect().height;
    const was = cell.style.whiteSpace;
    cell.style.whiteSpace = 'nowrap';
    const words = Math.ceil(range.getBoundingClientRect().width);
    cell.style.whiteSpace = was;
    const most = /yesterday|[0-9]{4}-[0-9]{2}-[0-9]{2}/.test(cell.textContent) ? 2 : 1;
    return { wrapped: high >= line * (most + 0.5),
             says: `${cell.className}: ${Math.round(cell.getBoundingClientRect().width)} px, words ${words} px, `
               + `${Math.round(high)} px high` };
  });
  return { key: row.dataset.key, wrapped: cells.some((cell) => cell.wrapped), cells: cells.map((cell) => cell.says) };
}).filter((row) => row.wrapped).map(({ key, cells }) => ({ key, cells }))"""


def test_each_row_keeps_its_facts_on_one_line_from_1280_px_up(seeded, ui_shell, ui_contexts, ui_times):
    page = times_page(ui_times, ui_shell)
    view = open_list(page)
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    # The rows past a day's first eight and the program's rows too.
    group(view, day_key(2)).locator('[data-line="program"]').get_by_role("button", name="Show").click()
    expect(group(view, day_key(2)).locator("moxi-ui-row")).to_have_count(11)
    rows = view.locator("moxi-ui-row")
    for width in (1280, 1440, 1920):
        page.set_viewport_size({"width": width, "height": 900})
        expect(row(view, "claude", sid(1)).locator(".c-state")).to_have_text(
            re.compile(r"^\s*not running in Moxi · 2 subagents\s*$"))
        wrapped = rows.evaluate_all(WRAPPED_ROWS)
        assert wrapped == [], f"at {width} px these rows take more than one line: {wrapped}"
    ui_times.check(view)


def test_the_open_act_opens_and_closes_a_row_in_place(seeded, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    view = open_list(page)
    two = row(view, "claude", sid(1))
    chevron = two.get_by_role("button", name="Open fix-tooltips")
    expect(chevron).to_have_attribute("aria-expanded", "false")
    chevron.click()
    expect(two).to_have_attribute("open", "")
    close = two.get_by_role("button", name="Close fix-tooltips")
    expect(close).to_have_attribute("aria-expanded", "true")
    expect(two.locator('[data-part="opened"]')).to_be_visible()
    close.click()
    expect(two).not_to_have_attribute("open", "")
    expect(two.locator('[data-part="opened"]')).to_have_count(0)
    # A click anywhere on the line opens it too.
    two.locator(".c-state").click()
    expect(two).to_have_attribute("open", "")
    expect(view.locator("moxi-ui-row[open]")).to_have_count(1)
    ui_times.check(page)


def test_a_row_opens_from_the_keyboard_by_its_chevron(seeded, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    view = open_list(page)
    one = row(view, "claude", sid(2))
    line = one.get_by_role("button", name=re.compile(r"^(?:Open|Close) proj-b · started (?:today|yesterday) "))
    expect(line).to_have_attribute("aria-expanded", "false")
    # Tab from the row before reaches this row's chevron, its one control.
    row(view, "claude", sid(1)).get_by_role("button", name="Open fix-tooltips").focus()
    page.keyboard.press("Tab")
    expect(line).to_be_focused()
    ring = line.evaluate("line => { const s = getComputedStyle(line); return [line.matches(':focus-visible'),"
                         " s.outlineStyle, s.outlineWidth]; }")
    assert ring == [True, "solid", "2px"]
    page.keyboard.press("Enter")
    expect(one).to_have_attribute("open", "")
    expect(line).to_have_attribute("aria-expanded", "true")
    expect(line).to_be_focused()
    page.keyboard.press("Enter")
    expect(one).not_to_have_attribute("open", "")
    expect(line).to_have_attribute("aria-expanded", "false")
    page.keyboard.press("Space")
    expect(one).to_have_attribute("open", "")
    expect(line).to_have_attribute("aria-expanded", "true")
    page.keyboard.press("Space")
    expect(line).to_have_attribute("aria-expanded", "false")
    ui_times.check(page)


def test_a_day_shows_its_first_eight_rows_and_show_adds_the_rest(seeded, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    view = open_list(page)
    day = group(view, day_key(2))
    more = day.locator('[data-line="more"]')
    assert keys(day.locator("moxi-ui-row"), 8) == [f"claude/{sid(n)}" for n in range(19, 11, -1)]
    expect(more.locator("span")).to_have_text("2 more")
    more.get_by_role("button", name="Show").click()
    assert keys(day.locator("moxi-ui-row"), 10) == [f"claude/{sid(n)}" for n in range(19, 9, -1)]
    expect(more).to_have_count(0)
    ui_times.check(page)


def test_the_program_line_shows_and_hides_its_rows_and_is_absent_without_any(seeded, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    view = open_list(page)
    day = group(view, day_key(2))
    line = day.locator('[data-line="program"]')
    expect(line.locator("span")).to_have_text("3 started by a program")
    show = line.get_by_role("button", name="Show")
    expect(show).to_have_attribute("aria-expanded", "false")
    show.click()
    expect(line.get_by_role("button", name="Hide")).to_have_attribute("aria-expanded", "true")
    assert keys(day.locator("moxi-ui-row"), 11)[8:] == [f"claude/{sid(n)}" for n in (20, 21, 22)]
    program = row(view, "claude", sid(20))
    expect(program).not_to_have_attribute("said-by", re.compile(""))
    expect(program.locator(".c-state")).to_have_text(re.compile(r"^\s*not running in Moxi\s*$"))
    # The rows a program started are no part of the day's own count.
    expect(day.locator('[data-line="more"] span')).to_have_text("2 more")
    line.get_by_role("button", name="Hide").click()
    expect(day.locator("moxi-ui-row")).to_have_count(8)
    expect(line.get_by_role("button", name="Show")).to_be_visible()

    only = group(view, day_key(3))
    expect(only.locator('[data-line="label"]')).to_have_text(day_label(3))
    expect(only.locator('[data-line="program"] span')).to_have_text("2 started by a program")
    expect(only.locator("moxi-ui-row")).to_have_count(0)
    for days in (4, 5, 6):
        expect(group(view, day_key(days)).locator('[data-line="program"]')).to_have_count(0)
    expect(group(view, "recent").locator('[data-line="program"]')).to_have_count(0)
    ui_times.check(page)


def test_earlier_says_how_many_and_how_far_back_and_show_brings_its_days(seeded, ui_shell, ui_contexts, ui_times):
    view = open_list(times_page(ui_times, ui_shell))
    earlier = group(view, "earlier")
    expect(earlier.locator('[data-line="earlier"] span')).to_have_text(f"4 sessions, back to {date_words(40)}")
    expect(earlier.locator("moxi-ui-row")).to_have_count(0)
    earlier.get_by_role("button", name="Show").click()
    labels = ["Active recently"] + [day_label(n) for n in (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 40)]
    expect(view.locator('section [data-line="label"]')).to_have_text(labels)
    expect(group(view, "earlier")).to_have_count(0)
    expect(group(view, day_key(40)).locator("moxi-ui-row")).to_have_attribute("data-key", f"claude/{sid(46)}")
    ui_times.check(view)


def test_the_harness_filter_lists_the_harnesses_with_sessions_and_narrows_the_list(seeded, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    view = open_list(page)
    button = filter_button(view, "harness")
    expect(button).to_have_text(re.compile("^all"))
    button.click()
    expect(button).to_have_attribute("aria-expanded", "true")
    menu = view.locator('[data-menu="harness"]')
    expect(menu.get_by_role("menuitemradio")).to_have_text([
        re.compile("All harnesses"), re.compile(rf"Claude Code\s*{CLAUDE}"), re.compile(r"Codex\s*1"),
        re.compile(r"OpenCode\s*1")])
    expect(menu.get_by_role("menuitemradio", name="All harnesses")).to_have_attribute("aria-checked", "true")
    menu.get_by_role("menuitemradio", name="Codex").click()
    expect(menu).to_have_count(0)
    expect(count_line(view)).to_have_text(f"1 of {ALL} sessions")
    expect(button).to_have_text(re.compile("^Codex"))
    expect(button).to_have_class(SET)
    assert keys(view.locator("moxi-ui-row"), 1) == [f"codex/{tid(1)}"]
    expect(view.locator('section [data-line="label"]')).to_have_text([day_label(4)])
    view.get_by_role("button", name="Clear").click()
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    expect(view.get_by_role("button", name="Clear")).to_have_count(0)
    expect(button).not_to_have_class(SET)
    ui_times.check(page)


def test_the_when_filter_takes_today_and_a_range_of_days(seeded, ui_shell, ui_contexts, ui_times):
    page = times_page(ui_times, ui_shell)
    view = open_list(page)
    button = filter_button(view, "when")
    expect(button).to_have_text(re.compile("^any time"))
    button.click()
    menu = view.locator('[data-menu="when"]')
    expect(menu.get_by_role("menuitemradio")).to_have_text([
        re.compile("Any time"), re.compile("Today"), re.compile("Last 7 days"), re.compile("Last 30 days")])
    menu.get_by_role("menuitemradio", name="Last 30 days").click()
    expect(count_line(view)).to_have_text(f"{ALL - 1} of {ALL} sessions")
    expect(button).to_have_text(re.compile("^last 30 days"))

    button.click()
    menu.get_by_label("From").fill(day_key(5))
    menu.get_by_label("To").fill(day_key(4))
    expect(button).to_have_text(re.compile(rf"^{re.escape(date_words(5))} to {re.escape(date_words(4))}"))
    expect(count_line(view)).to_have_text(f"2 of {ALL} sessions")
    assert sorted(keys(view.locator("moxi-ui-row"), 2))[0] == f"codex/{tid(1)}"
    ui_times.check(view)
    page.keyboard.press("Escape")
    expect(menu).to_have_count(0)

    button.click()
    menu.get_by_role("menuitemradio", name="Any time").click()
    expect(count_line(view)).to_have_text(f"{ALL} sessions")


def test_the_dir_filter_lists_the_dirs_narrows_them_and_narrows_the_list(seeded, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    view = open_list(page)
    button = filter_button(view, "folder")
    button.click()
    menu = view.locator('[data-menu="folder"]')
    items = menu.get_by_role("menuitemradio")
    expect(items).to_have_text([re.compile("All folders"), re.compile(r"proj-a\s*/work"), re.compile(r"proj-b\s*/work"),
                                re.compile(r"proj-c\s*/work")])
    menu.get_by_label("Narrow the folders").fill("j-C")
    expect(items).to_have_text([re.compile("All folders"), re.compile("proj-c")])
    menu.get_by_label("Narrow the folders").fill("nowhere")
    expect(menu.locator('[data-line="folders"]')).to_have_text("No folder matches.")
    menu.get_by_label("Narrow the folders").fill("")
    menu.get_by_role("menuitemradio", name="proj-b").click()
    expect(count_line(view)).to_have_text(f"2 of {ALL} sessions")
    expect(button).to_have_text(re.compile("^proj-b"))
    assert keys(view.locator("moxi-ui-row"), 2) == [f"claude/{sid(2)}", f"codex/{tid(1)}"]
    # A press outside an open menu closes it.
    button.click()
    expect(menu).to_be_visible()
    count_line(view).click()
    expect(menu).to_have_count(0)
    ui_times.check(page)


def test_the_find_field_finds_by_dir_and_by_id_a_program_session_too(seeded, ui_shell, ui_contexts, ui_times):
    page = times_page(ui_times, ui_shell)
    view = open_list(page)
    field = view.get_by_label("Find a session")
    expect(field).to_have_attribute("placeholder", "Find a session by its name, id or folder")
    field.fill("p")
    page.wait_for_timeout(400)
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    field.fill("ROJ-C")
    expect(count_line(view)).to_have_text(f"1 of {ALL} sessions")
    expect(view.locator("section")).to_have_count(1)
    expect(view.locator('section [data-line="label"]')).to_have_count(0)
    found = view.locator("moxi-ui-row")
    expect(found).to_have_attribute("data-key", re.compile("^opencode/"))
    expect(found).to_have_attribute("name", f"proj-c · started {day_words(5)} {noon_words(ui_times)}")
    ui_times.check(view)

    field.fill(sid(20))
    expect(found).to_have_attribute("data-key", f"claude/{sid(20)}")
    expect(count_line(view)).to_have_text(f"1 of {ALL} sessions")
    view.locator('[data-action="clear-find"]').click()
    expect(field).to_have_value("")
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    expect(view.locator("section")).to_have_count(9)


def test_a_find_or_filter_that_leaves_nothing_out_is_counted_as_the_whole_list(seeded, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    view = open_list(page)
    # Every seeded session ran in a folder whose name holds "proj".
    view.get_by_label("Find a session").fill("proj")
    expect(view.locator('section [data-line="label"]')).to_have_count(0)
    expect(view.locator("section")).to_have_count(1)
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    filter_button(view, "harness").click()
    view.locator('[data-menu="harness"]').get_by_role("menuitemradio", name="Claude Code").click()
    expect(count_line(view)).to_have_text(f"{CLAUDE} of {ALL} sessions")
    ui_times.check(page)


def test_a_find_that_matches_nothing_says_no_sessions_match(seeded, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    view = open_list(page)
    view.get_by_label("Find a session").fill("zzzz")
    expect(view.locator('[data-line="empty"]')).to_have_text("No sessions match.")
    expect(count_line(view)).to_have_text(f"0 of {ALL} sessions")
    expect(view.locator("moxi-ui-row")).to_have_count(0)
    expect(view.get_by_label("Find a session")).to_be_visible()
    expect(filter_button(view, "harness")).to_be_visible()
    ui_times.check(page)


def test_compressed_codex_sessions_get_one_line_at_the_foot(seeded, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    view = open_list(page)
    expect(view.locator('[data-line="unlisted"]')).to_have_text("1 Codex session is compressed and not listed.")
    expect(view.locator('[data-line="unread"]')).to_have_count(0)
    below = view.evaluate("""list => {
      const line = list.shadowRoot.querySelector('[data-line="unlisted"]');
      const groups = list.shadowRoot.querySelector('[data-part="groups"]');
      return line.getBoundingClientRect().top >= groups.getBoundingClientRect().bottom;
    }""")
    assert below
    ui_times.check(page)


def test_the_list_is_read_again_when_its_tab_is_shown(seeded, ui_contexts, ui_times, ui_shell):
    page = ui_times.context(ui_shell).pages[0]
    view = open_list(page)
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    open_row = row(view, "claude", sid(2))
    open_row.get_by_role("button", name=re.compile("^Open ")).click()
    expect(open_row).to_have_attribute("open", "")
    root = Path(ui_shell.env["CLAUDE_CONFIG_DIR"]) / "projects"
    path = root / "-work-proj-a" / f"{sid(99)}.jsonl"
    try:
        claude(root, 99, time.time() - 5, typed="A new one.")
        # The page server reuses a listing for two seconds.
        page.wait_for_timeout(2100)
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(count_line(view)).to_have_text(f"{ALL + 1} sessions")
        assert keys(group(view, "recent").locator("moxi-ui-row"), 3)[0] == f"claude/{sid(99)}"
        expect(open_row).to_have_attribute("open", "")
        ui_times.check(view)
    finally:
        path.unlink(missing_ok=True)
        time.sleep(2.1)


def test_a_route_the_page_has_no_view_for_says_so_over_the_list(seeded, ui_contexts, ui_times):
    page = ui_times.context().pages[0]
    view = open_list(page, "nowhere")
    expect(view.locator('[data-line="unknown"]')).to_contain_text("There is no such view here.")
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    ui_times.check(page)


def test_the_list_fits_a_phone(seeded, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context().pages[0]
    ui_width_check(page, module="sessions")
    view = page.locator(LIST)
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    ui_width_check(page)
    group(view, day_key(2)).locator('[data-line="program"]').get_by_role("button", name="Show").click()
    expect(group(view, day_key(2)).locator("moxi-ui-row")).to_have_count(11)
    row(view, "claude", sid(1)).get_by_role("button", name="Open").click()
    ui_width_check(page)
    for key in ("folder", "harness", "when"):
        filter_button(view, key).click()
        expect(view.locator(f'[data-menu="{key}"]')).to_be_visible()
        if key == "folder":
            expect(view.locator('[data-menu="folder"]').get_by_role("menuitemradio")).to_have_count(4)
        ui_width_check(page)
    filter_button(view, "when").click()
    filter_button(view, "harness").click()
    view.locator('[data-menu="harness"]').get_by_role("menuitemradio", name="Claude Code").click()
    expect(count_line(view)).to_have_text(f"{CLAUDE} of {ALL} sessions")
    ui_width_check(page)
    ui_times.check(page)


#: Each filter as it is drawn, `[top, right, label's middle, button's middle]`.
FILTER_BOXES = """(filters) => [...filters.querySelectorAll(':scope > .f')].map((filter) => {
  const box = filter.getBoundingClientRect();
  const middle = (piece) => { const at = piece.getBoundingClientRect(); return at.top + at.height / 2; };
  return [box.top, box.right, middle(filter.querySelector('.k')), middle(filter.querySelector('button'))]; })"""


def test_the_toolbar_wraps_at_a_phone_width_and_keeps_each_filter_whole(seeded, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context().pages[0]
    ui_width_check(page, module="sessions")
    view = page.locator(LIST)
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    for setting in ("none", "Codex"):
        if setting != "none":
            filter_button(view, "harness").click()
            view.locator('[data-menu="harness"]').get_by_role("menuitemradio", name=setting).click()
            expect(view.get_by_role("button", name="Clear")).to_be_visible()
        width = page.viewport_size["width"]
        boxes = view.locator('[data-part="filters"]').evaluate(FILTER_BOXES)
        assert len(boxes) == 3, boxes
        assert len({round(top) for top, _, _, _ in boxes}) > 1, boxes
        for _, right, label, button in boxes:
            assert right <= width and abs(label - button) < 8, boxes
    ui_width_check(page)
    ui_times.check(page)


def test_a_machine_with_no_session_says_so_and_draws_no_field_or_filter(bare_shell, ui_contexts):
    page = ui_contexts(bare_shell).pages[0]
    view = open_list(page)
    empty = view.locator('[data-line="empty"]')
    expect(empty).to_have_attribute("line", "No sessions yet.")
    expect(empty).to_have_attribute("icon", "session")
    expect(empty).to_have_attribute(
        "detail", "Moxi lists every Claude Code, Codex, OpenCode and Grok Build session on this machine, whether it was "
        "started here or in a terminal. It looked and found none.")
    expect(view.get_by_text("No sessions yet.")).to_be_visible()
    expect(view.get_by_role("heading", level=1)).to_have_text("Sessions")
    for absent in ('[data-part="find"]', '[data-part="filters"]', '[data-line="count"]', "section", "moxi-ui-row",
                   '[data-line="unread"]', '[data-line="unlisted"]'):
        expect(view.locator(absent)).to_have_count(0)
    launcher = page.evaluate("async () => (await import('/m/ui/client.js')).installed('launcher')")
    home = view.get_by_role("link", name="Start one from Home")
    expect(home).to_have_count(1 if launcher else 0)
    # The header keeps its acts with no list under it: turns' page is linked there.
    turns = page.evaluate("async () => (await import('/m/ui/client.js')).installed('turns')")
    link = view.locator('[data-part="acts"] a[data-action="turns"]')
    expect(link).to_have_count(1 if turns else 0)
    if turns:
        expect(link).to_have_text("Live sessions")
        expect(link).to_have_attribute("href", "/m/turns/")


def test_a_harness_whose_sessions_cannot_be_read_gets_a_line_under_the_list(broken_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(broken_shell).pages[0]
    view = open_list(page)
    expect(count_line(view)).to_have_text("1 session")
    expect(view.locator("moxi-ui-row")).to_have_count(1)
    line = view.locator('[data-line="unread"]')
    expect(line).to_contain_text("Moxi couldn't read Codex's sessions: ")
    expect(line.locator('[data-line="reason"]')).not_to_be_empty()
    expect(view.locator('[data-line="empty"]')).to_have_count(0)
    ui_width_check(page)
    ui_times.check(page)


# The Sessions page's render test: every text and control whole at three desk widths and a
# phone's, with the shell's band of pages hidden and shown; or, with `--ui-shots`, the page
# shot at the run's widths for the render judge.
@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_the_list_cuts_off_no_text_at_any_width(seeded, ui_shell, ui_contexts, ui_render):
    page = ui_contexts(ui_shell, viewport={"width": 1280, "height": 900}).pages[0]
    view = open_list(page)
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    expect(view.locator("section")).to_have_count(9)
    ui_render(page, module="sessions", fixed_text=True)
