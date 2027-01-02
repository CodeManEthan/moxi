"""Each session's own restart-point marks on usage's page in a browser, through a real shell
that starts usage's, launcher's and cache's real page servers: the 1x, 1.5x and 2x ticks
and `past 2×` on Sessions' context bar, told in words with no warning colour, the marks and `passed 2×` on a session tab's curve
with the ended-at sentence under it, Compare's marks and its sentence, and Overview's
needs-a-look row for the running sessions past their 2x mark, with `cold` and the resume
cost where cache says cold and `Compare them`. Without cache the row has no cold words; while
launcher's read fails it is absent, and the next good answer puts it back. A session with no
marks draws none of them anywhere. The render test looks at the tab of the session past its 2x
mark and cold.

The sessions are Claude Code sessions of steadily growing context, written and indexed in
the shell's own environment, so usage works their marks out from their own calls:

* `builder-1` and `planner`, launched and running, are past their 2x mark; cache says
  `builder-1` went cold and `planner` is warm.
* `scout`, launched and running, has passed no mark.
* the session in `harbor-infra` that no launch holds is past its 1.5x mark, not its 2x.
* `drifter`, launched and running, grows as `builder-1` does but on a model with no cache-read
  price, so it has no restart point and no marks; cache says it went cold.

The launches are rows of the shell's own launch log whose process is this test's own, so
launcher lists them as running while the tests run; cache's clock records are files in its
runtime directory, written as its watcher writes them. No test changes what any of them
holds.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time

import pytest
from playwright.sync_api import expect

from tab_shells import build_index, cut_text, run

_browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
pytest.importorskip("moxi_launcher.api", reason="launcher is not installed")
pytest.importorskip("moxi_cache.api", reason="cache is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

MODEL = "claude-sonnet-4-5"
COLD = "0190e000-0000-7000-8000-000000000401"
WARM = "0190e000-0000-7000-8000-000000000402"
SHORT = "0190e000-0000-7000-8000-000000000403"
MID = "0190e000-0000-7000-8000-000000000404"
FLAT = "0190e000-0000-7000-8000-000000000405"
#: A model the shipped model table knows, with its context window and input price, but with
#: no cache-read price, so a session on it has a context bar and no restart point.
NO_READ_PRICE = "ai21.jamba-1-5-large-v1:0"
#: Each session's calls: `requests` of them 20 s apart, the cache read growing by `step` a
#: call, the last `end_s` before `seeded_at`, written for an hour where `hour` holds and
#: else for 5 minutes, on `model` where it is given. Which of them is warm is cache's clock
#: records' word (`put_clock`), taken from the real clock.
SESSIONS = [{"session": COLD, "project_dir": "atlas-api", "requests": 60, "step": 2000, "end_s": 2400,
             "hour": False},
            {"session": WARM, "project_dir": "kestrel-web", "requests": 55, "step": 2000, "end_s": 30,
             "hour": True},
            {"session": SHORT, "project_dir": "otter-docs", "requests": 6, "step": 2000, "end_s": 30,
             "hour": True},
            {"session": MID, "project_dir": "harbor-infra", "requests": 30, "step": 4000, "end_s": 2400,
             "hour": False},
            {"session": FLAT, "project_dir": "wren-cli", "requests": 60, "step": 2000, "end_s": 2400,
             "hour": False, "model": NO_READ_PRICE}]
LAUNCHES = [{"request_id": "r-cold", "session": COLD, "name": "builder-1"},
            {"request_id": "r-warm", "session": WARM, "name": "planner"},
            {"request_id": "r-short", "session": SHORT, "name": "scout"},
            {"request_id": "r-flat", "session": FLAT, "name": "drifter"}]

#: Writes the sessions of the JSON list in argv[1] under the harness roots of the
#: environment it runs in, with model argv[2] where a session names none, each call's time
#: counted back from argv[3] (seconds since the epoch).
SEED = """
import json, sys
from pathlib import Path
from moxi_sessions import api as sessions
T = sessions.testing
now = float(sys.argv[3])
for spec in json.loads(sys.argv[1]):
    cwd = "/work/" + spec["project_dir"]
    start = now - spec["end_s"] - 20.0 * spec["requests"]
    t = T.ClaudeTranscript(Path(sessions.root("claude")), session_id=spec["session"],
                           project=cwd.replace("/", "-"), cwd=cwd, start=start, step=10.0)
    for m in range(spec["requests"]):
        write = 10000 if m == 0 else 2000
        t.user("Fix the failing test.")
        t.assistant("Done.", usage=T.usage(input_tokens=200, cache_read=10000 + spec["step"] * m,
                                           cache_write=write, cache_write_1h=write if spec["hour"] else 0,
                                           output=1000),
                    request_id=f"req_{spec['session'][-3:]}{m}", model=spec.get("model", sys.argv[2]))
    t.write()
"""

#: Writes the launches of the JSON list in argv[1] to the launch log of the environment it
#: runs in, each in a terminal and started by the process whose pid is argv[2], so each
#: reads running while that process lives.
LAUNCH = """
import json, sys
from moxi import proc
from moxi_launcher import store
me = proc.identity(int(sys.argv[2]))
conn = store.connect()
for spec in json.loads(sys.argv[1]):
    values = {"harness": "claude", "target": "terminal", "cwd": "/work", "name": spec["name"]}
    store.insert(conn, request_id=spec["request_id"], by="ann", harness="claude",
                 target="terminal", cwd="/work", values=values, argv=["claude"], env={},
                 posture="operator", session_id=spec["session"], slot=None)
    store.set_state(conn, spec["request_id"], "started", pid=me.pid, pid_started=me.started)
conn.close()
"""

#: The resume cost a cold session's row words.
MONEY = r"\$\d[\d,]*\.\d\d"
TOKENS = r"\d+(?:\.\d)?k"


def put_clock(shell, session: str, *, cold: bool) -> None:
    """Writes cache's clock record of a Claude session as cache's watcher does: cold since
    an hour ago, or warm for most of an hour more."""
    now = time.time()
    last = now - 7200 if cold else now - 60
    record = {"v": 1, "session": session, "harness": "claude", "pid": 4242,
              "kind": "cold" if cold else "warm", "last_request": last, "ttl": 3600,
              "read_at": now, "seen_at": now, "code": None, "warn_before": 900,
              "stale_after": 3600}
    records_dir = shell.runtime_dir("cache") / "clock"
    records_dir.mkdir(parents=True, exist_ok=True)
    tmp = records_dir / f"{session}.tmp"
    tmp.write_text(json.dumps(record))
    os.replace(tmp, records_dir / f"{session}.json")


def seed(shell, *, clocks: bool, at: float):
    run(shell, sys.executable, "-c", SEED, json.dumps(SESSIONS), MODEL, str(at))
    build_index(shell)
    run(shell, sys.executable, "-c", LAUNCH, json.dumps(LAUNCHES), str(os.getpid()))
    if clocks:
        put_clock(shell, COLD, cold=True)
        put_clock(shell, WARM, cold=False)
        put_clock(shell, SHORT, cold=False)
        put_clock(shell, FLAT, cold=True)
    return shell


@pytest.fixture(scope="module")
def seeded_at() -> float:
    """The time the sessions are seeded from, and the render test's shots fix the page's
    clock at: the start of the half hour the module runs in. A session's curve labels the
    whole hours its calls span, away from its ends; `builder-1`'s calls, from an hour to
    40 minutes before this time, span none of them away from their ends whether it falls
    on the hour or the half hour, so its curve draws alike in every run in a zone a whole
    number of half hours from UTC. The warm
    sessions' last calls stay within about half an hour of the real clock, so usage reads
    their hour's cache writes as still warm."""
    return float(int(time.time()) // 1800 * 1800)


@pytest.fixture(scope="module")
def shell(ui_shells, seeded_at):
    return seed(ui_shells(), clocks=True, at=seeded_at)


@pytest.fixture(scope="module")
def no_cache(ui_shells, seeded_at):
    return seed(ui_shells(leave_out=["cache"]), clocks=False, at=seeded_at)


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


def open_page(page, route: str = ""):
    page.goto(f"/m/usage/{route}")
    panel = page.locator("#moxi-panel > moxi-usage-page")
    expect(panel.get_by_role("tablist", name="Usage views")).to_be_visible()
    return panel


def past_row(panel):
    return panel.locator("[data-group=looks] [data-look=past]")


def read_again(page, module: str, path: str, status: int) -> None:
    """Shows the page again, as a person coming back to its tab, and waits for the read of
    `module`'s `path` that this makes to answer `status`."""
    with page.expect_response(lambda answer: f"/m/{module}/{path}" in answer.url and answer.status == status):
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")


# --- Overview's needs-a-look row ---------------------------------------------------------------

def test_the_running_sessions_past_their_2x_mark_rise_first_with_cold_and_the_resume_cost(page):
    panel = open_page(page)
    row = past_row(panel)
    expect(row.locator("b")).to_have_text("builder-1 and planner")
    expect(row).to_have_text(re.compile(
        rf"^builder-1 and planner are running past their 2× restart mark; builder-1 went cold\. "
        rf"Resuming it costs {MONEY}\.Compare them$"))
    expect(panel.locator("[data-group=looks] p").first).to_have_attribute("data-look", "past")
    # scout runs but has passed no mark; the session past only 1.5x is not running
    expect(row).not_to_contain_text("scout")
    # drifter runs cold and as large as builder-1, but has no marks, so it is past none
    expect(row).not_to_contain_text("drifter")


def test_compare_them_opens_the_two_side_by_side_with_their_marks(page):
    panel = open_page(page)
    link = past_row(panel).get_by_role("link", name="Compare them")
    expect(link).to_have_attribute("href", f"/m/usage/compare/claude/{COLD}/claude/{WARM}")
    link.click()
    expect(page).to_have_url(re.compile(rf"/m/usage/compare/claude/{COLD}/claude/{WARM}$"))
    cmp = panel.locator("[data-part=compare]")
    expect(cmp.locator("[data-part=one-scale] [data-part=marks]")).to_have_text(
        "Both are past their 2× restart mark.")
    for side in ("a", "b"):
        chart = cmp.locator(f"[data-side={side}] svg")
        expect(chart.locator("g[data-mark]")).to_have_count(3)
        expect(chart.locator("[data-part=crossing] text")).to_have_text("passed 2×")


def test_the_row_goes_while_launchers_read_fails_and_comes_back_with_the_next_answer(page):
    panel = open_page(page)
    expect(past_row(panel)).to_be_visible()
    page.route("**/m/launcher/api/running", lambda route: route.fulfill(status=500, json={"error": "down"}))
    read_again(page, "launcher", "api/running", 500)
    expect(past_row(panel)).to_have_count(0)
    page.unroute_all(behavior="wait")
    read_again(page, "launcher", "api/running", 200)
    expect(past_row(panel).locator("b")).to_have_text("builder-1 and planner")


def test_without_cache_the_row_has_no_cold_words_and_no_resume_cost(no_cache, ui_contexts):
    page = ui_contexts(no_cache).pages[0]
    panel = open_page(page)
    row = past_row(panel)
    expect(row).to_have_text("builder-1 and planner are running past their 2× restart mark.Compare them")


# --- Sessions --------------------------------------------------------------------------------

def test_sessions_tick_each_mark_on_the_context_bar_and_name_the_highest_passed(page):
    panel = open_page(page, "sessions")
    tab = panel.locator("[data-part=sessions-tab]")

    def context(session: str):
        return tab.locator(f'tr[data-row="claude/{session}"] td[data-col=context]')

    past = context(COLD)
    expect(past.locator("moxi-ui-meter")).to_have_attribute("tick", re.compile(r"^\d+ \d+ \d+$"))
    expect(past.locator("moxi-ui-meter")).not_to_have_attribute("tone", re.compile(r"."))
    expect(past.locator("[data-part=past]")).to_have_text("past 2×")
    expect(past.locator("[data-part=past]")).to_have_class(re.compile(r"\bmoxi-need\b"))
    mid = context(MID)
    expect(mid.locator("[data-part=past]")).to_have_text("past 1.5×")
    expect(mid.locator("[data-part=past]")).not_to_have_class(re.compile(r"\bmoxi-need\b"))
    expect(mid.locator("moxi-ui-meter")).not_to_have_attribute("tone", re.compile(r"."))
    short = context(SHORT)
    expect(short.locator("moxi-ui-meter")).to_have_attribute("tick", re.compile(r"^\d+ \d+ \d+$"))
    expect(short.locator("[data-part=past]")).to_have_count(0)


# --- a session's tab and Compare ---------------------------------------------------------------

def test_a_sessions_curve_draws_its_marks_and_where_it_passed_the_highest(page):
    panel = open_page(page, f"sessions/claude/{COLD}")
    tab = panel.locator("[data-part=session-tab]")
    chart = tab.locator("svg:has(g[data-mark])")
    expect(chart.locator("g[data-mark]")).to_have_count(3)
    expect(chart.locator("g[data-mark='1x'] text")).to_have_text(re.compile(rf"^1× {TOKENS}$"))
    expect(chart.locator("g[data-mark='1.5x'] text")).to_have_text(re.compile(rf"^1\.5× {TOKENS}$"))
    expect(chart.locator("g[data-mark='2x'] text")).to_have_text(re.compile(rf"^2× mark {TOKENS}$"))
    expect(chart.locator("[data-part=crossing] text")).to_have_text("passed 2×")
    ended = tab.locator("[data-part=ended]")
    expect(ended).to_have_text(re.compile(
        rf"^Ended at {TOKENS} of 200k: \d+\.\d× the restart point \({TOKENS} for this session\)\. "
        r"Past the 2× mark: a call's read cost is over twice the least it can be\.$"))
    # Past the 2× mark the line needs the person: the problem icon and heavier words.
    expect(ended.locator("span.moxi-need")).to_have_text(re.compile(r"^Ended at "))
    expect(ended.locator("moxi-ui-icon[name=problem]")).to_have_count(1)


def test_a_session_past_only_its_15x_mark_says_so_with_no_warning(page):
    panel = open_page(page, f"sessions/claude/{MID}")
    tab = panel.locator("[data-part=session-tab]")
    expect(tab.locator("[data-part=crossing] text")).to_have_text("passed 1.5×")
    ended = tab.locator("[data-part=ended]")
    expect(ended).to_have_text(re.compile(
        rf"^Ended at {TOKENS} of 200k: \d+\.\d× the restart point \({TOKENS} for this session\)\.$"))
    expect(ended.locator(".moxi-need, moxi-ui-icon")).to_have_count(0)


def test_compares_sentence_names_the_one_session_past_its_2x_mark(page):
    panel = open_page(page, f"compare/claude/{COLD}/claude/{MID}")
    cmp = panel.locator("[data-part=compare]")
    expect(cmp.locator("[data-part=one-scale] [data-part=marks]")).to_have_text(
        "builder-1 is past its 2× restart mark and cold.")
    expect(cmp.locator("[data-side=b] [data-part=crossing] text")).to_have_text("passed 1.5×")


# --- a session with no marks -------------------------------------------------------------------

def test_a_session_with_no_marks_draws_none_on_sessions(page):
    panel = open_page(page, "sessions")
    tab = panel.locator("[data-part=sessions-tab]")
    marked = tab.locator(f'tr[data-row="claude/{COLD}"] td[data-col=context]')
    expect(marked.locator("moxi-ui-meter .tick")).to_have_count(3)
    flat = tab.locator(f'tr[data-row="claude/{FLAT}"] td[data-col=context]')
    expect(flat.locator("moxi-ui-meter")).to_be_visible()
    expect(flat.locator("moxi-ui-meter")).not_to_have_attribute("tick", re.compile(r"."))
    expect(flat.locator("moxi-ui-meter .tick")).to_have_count(0)
    expect(flat.locator("[data-part=past]")).to_have_count(0)
    expect(flat.locator("moxi-ui-meter")).not_to_have_attribute("tone", "warn")


def test_a_session_with_no_marks_draws_no_mark_line_crossing_or_ended_sentence(page):
    panel = open_page(page, f"sessions/claude/{FLAT}")
    tab = panel.locator("[data-part=session-tab]")
    # its curve is drawn, with nothing on it from marks
    expect(tab.locator("svg").first).to_be_visible()
    expect(tab.locator("g[data-mark]")).to_have_count(0)
    expect(tab.locator("[data-part=crossing]")).to_have_count(0)
    expect(tab.locator("[data-part=ended]")).to_have_count(0)


# --- the render test -------------------------------------------------------------------------

@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_a_session_past_its_2x_mark_and_cold_cuts_off_no_text_at_any_width(shell, ui_contexts, ui_render,
                                                                            pytestconfig, seeded_at):
    """The tab of `builder-1`, past its 2x mark and cold: with `--ui-shots` its shots; else
    the clipped-text check at each width with the band of pages shown and hidden, which
    finds nothing cut but what lies past the shown edge of a box that scrolls by design."""
    route = f"sessions/claude/{COLD}"
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]
    tab = open_page(page, route).locator("[data-part=session-tab]")
    expect(tab.locator("[data-part=ended] span.moxi-need")).to_be_visible()
    expect(tab.locator("[data-part=cache]")).to_have_text(re.compile(r"^Cold since "))
    if pytestconfig.getoption("--ui-shots"):
        ui_render(page, module="usage", route=route, fixed_text=True, clock_at=seeded_at)
        return
    read = _browser.read_clipped(page, module="usage", route=route)
    assert len(read) == 16
    assert cut_text(read) == []
