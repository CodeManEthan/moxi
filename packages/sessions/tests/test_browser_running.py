"""The launches running now on sessions' page, in a browser, through a real shell that
starts sessions' real page server: the running group first, its rows named and placed as
Home words them, the session it holds drawn nowhere else, a row opened in place; no group
when nothing runs, and a failed read's line; a filter keeping the launches its list holds,
and no group under the find field; a waiting session nothing keeps warm drawn as a plain
warning with its chevron and the pin; the line at a transcript's start that says a Claude Code session
was started by hand, from its head and launcher's one answer, and a Codex session's plain
start line; a small install, with ui and sessions only, which draws none of it and
leaves no gap; and the clipped-text check over the Running table, with launcher's state
in a launch's Harness cell, opened rows that name the model the cell leaves out, and a
launch with no session id, each running row's cells on one line from 1280 px up.

Launcher's `running` route is answered in the browser (`LauncherStub`), so each test sets
the launches it needs, and the shell's push stream is kept from bringing the real
launcher's topic `running`; one test instead puts a launch in each of the topic's events
and leaves the route unanswered, so the group comes from the topic alone. Every other route
is the page servers' own. The sessions are written with `moxi_sessions.testing` and timed
from the moment the test runs.
"""

from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from moxi import modules
from playwright.sync_api import expect

from moxi_sessions.testing import CodexRollout
from test_browser_list import (WRAPPED_ROWS, changed_at, claude, clock_pattern, count_line, env_of,
                               filter_button, group, in_zone, keys, open_list, sid, tid)

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed"),
              pytest.mark.skipif(not any(found.name == "launcher" for found in modules.scan()),
                                 reason="moxi-launcher is not installed")]

PROMPT = "Run the suite and report every diff."
PANEL = "#moxi-panel > moxi-sessions-page"
#: A time as the page words one today: the hour and minute in the browser's locale.
T = r"\d{1,2}:\d\d(?: [AP]M)?"
START_LINE = "This is the start of the session."
#: The modules a small install holds beside the core.
SMALL = ("sessions", "ui")


def iso_in(seconds: float) -> str:
    """A moment `seconds` from now, as launcher writes one."""
    return datetime.fromtimestamp(time.time() + seconds, timezone.utc).isoformat()


def launch(request_id: str, session_id: str | None, name: str, *, harness: str = "claude", slot: str = "3",
           project: str = "atlas-api", waits: int = 0, covered: bool = False,
           said: str | None = "Done. I changed three files.", model: str | None = None) -> dict:
    """One running launch in launcher's declared shape, warm for 20 minutes, waiting on
    `waits` agents, its latest message `said` by the agent a minute ago, run on `model`
    where one is given."""
    return {
        "request_id": request_id, "harness": harness, "session_id": session_id, "name": name, "identity": None,
        "where": {"target": "slot", "slot": slot, "project_key": project, "folder": project},
        "started_at": iso_in(-3600),
        "cache": {"state": "warm", "until": iso_in(20 * 60), "estimated": False},
        "waits": {"kind": "agents", "count": waits} if waits else None,
        "covered": covered,
        "activity": {"at": iso_in(-60), "by": "agent", "text": said} if said is not None else None,
        **({"model": model} if model is not None else {}),
    }


#: Rewrites each event of launcher's topic `running` in the shell's push stream, whose value
#: is the real launcher's: called with null it drops the event, so the page knows only what
#: the stubbed route answers; called with a value it puts that value in the event's place.
#: `window.runningEvents` counts the events it met.
_RUNNING_TOPIC = r"""(value) => {
  const fetched = window.fetch.bind(window);
  window.runningEvents = 0;
  window.fetch = async (input, init) => {
    const answer = await fetched(input, init);
    const url = typeof input === "string" ? input : input.url;
    if (!url.includes("/m/ui/api/push") || answer.body === null) return answer;
    const decoder = new TextDecoder();
    const encoder = new TextEncoder();
    let held = "";
    const body = answer.body.pipeThrough(new TransformStream({
      transform(chunk, out) {
        held += decoder.decode(chunk, { stream: true });
        const blocks = held.split("\n\n");
        held = blocks.pop();
        for (const block of blocks) {
          if (!/^event: ?launcher\.running\s*$/m.test(block)) {
            out.enqueue(encoder.encode(`${block}\n\n`));
            continue;
          }
          window.runningEvents += 1;
          if (value !== null) out.enqueue(encoder.encode(`event: launcher.running\ndata: ${JSON.stringify(value)}\n\n`));
        }
      },
    }));
    return new Response(body, { status: answer.status, statusText: answer.statusText, headers: answer.headers });
  };
}"""


def running_topic(value: dict | None) -> str:
    """The init script that puts `value` in place of each event of the topic `running`,
    or drops each one when `value` is None."""
    return f"({_RUNNING_TOPIC})({json.dumps(value)})"


class LauncherStub:
    """Launcher's `running` route, answered in the browser: `sessions` is what `running`
    lists, and `status`, when set, the status it answers with instead of a value."""

    def __init__(self, page: Any, sessions: list[dict]) -> None:
        self.sessions = sessions
        self.status: int | None = None
        page.add_init_script(running_topic(None))
        page.route("**/m/launcher/api/running", self._running)

    def _running(self, route: Any) -> None:
        if self.status is not None:
            route.fulfill(status=self.status, content_type="text/plain", body="down")
            return
        body = {"state": "up", "detail": None, "count": len(self.sessions), "sessions": self.sessions}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))


@pytest.fixture(scope="module")
def full_shell(ui_shells, tmp_path_factory):
    """A shell with every installed module, over the sessions `seed` writes."""
    shell = ui_shells(**env_of(tmp_path_factory.mktemp("full")))
    # Times are shown in the zone the shell's time setting names.
    in_zone(shell)
    seed(shell.env)
    return shell


def seed(env: dict[str, str]) -> None:
    """Two Claude Code sessions and a Codex one, all of the last hour."""
    root = Path(env["CLAUDE_CONFIG_DIR"]) / "projects"
    now = time.time()
    claude(root, 1, now - 600, typed=PROMPT, name="fix-tooltips")
    claude(root, 2, now - 1200, typed="Look at the cursor.", work_dir="proj-b")
    rollout = CodexRollout(Path(env["CODEX_HOME"]) / "sessions", thread_id=tid(1), cwd="/work/proj-c", start=now - 2400)
    rollout.turn()
    rollout.user("Do the thing.")
    rollout.assistant("Done.")
    changed_at(rollout.write(), now - 1800)


def open_with(shell, ui_contexts, sessions: list[dict], route: str = "",
              times=None) -> tuple[Any, Any, LauncherStub]:
    """A signed-in page on `shell` whose launcher runs `sessions`, in the time arrangement
    `times` when one is given: the page, the list and the stub."""
    page = ui_contexts(shell).pages[0] if times is None else times.context(shell).pages[0]
    stub = LauncherStub(page, sessions)
    return page, open_list(page, route), stub


def running(view):
    return view.locator('section[data-group="running"]')


def launched_row(view, request_id: str):
    return running(view).locator(f'moxi-ui-row[data-request="{request_id}"]')


def test_a_loud_row_is_a_plain_warning_with_its_chevron_and_pin(full_shell, ui_contexts, ui_times):
    _, view, _ = open_with(full_shell, ui_contexts, [
        launch("r-1", sid(1), "builder-1", waits=2)], times=ui_times)
    row = launched_row(view, "r-1")
    # Loud: the heavy fact and lead, no note.
    expect(row).to_have_attribute("fact", re.compile(rf"^goes cold at {T}$"))
    expect(row).to_have_attribute("fact-heavy", "")
    expect(row).to_have_attribute("lead", "waiting on 2 agents")
    expect(row).not_to_have_attribute("note", re.compile(""))
    # The chevron and the pin are the row's two buttons. Launcher's state sits in the Harness cell.
    expect(row.get_by_role("button")).to_have_count(2)
    expect(row.get_by_role("button", name="Open")).to_have_count(1)
    expect(row.locator("moxi-ui-pin").get_by_role("button")).to_have_count(1)
    expect(row.locator('.c-harness > [data-part="state"] moxi-launcher-state')).to_have_count(1)
    expect(row.locator('.c-state moxi-ui-mark')).to_have_attribute("state", "running")
    expect(row.locator('.c-state .words')).to_have_text("waiting on 2 agents")
    expect(row.locator('.c-state .words')).to_have_class(re.compile(r"(?:^|\s)moxi-need(?:\s|$)"))
    expect(row.locator('.c-cache .moxi-need')).to_have_text(re.compile(rf"^goes cold at {T}$"))
    expect(row.get_by_role("button", name="Keep warm")).to_have_count(0)
    expect(row.locator('[data-action="keep-warm"]')).to_have_count(0)
    row.get_by_role("button", name="Open").click()
    expect(row).to_have_attribute("open", "")
    row.get_by_role("button", name="Close").click()
    expect(row).not_to_have_attribute("open", re.compile(""))
    ui_times.check(view)


def state_reads(page) -> list[str]:
    """The address of each read of launcher's `/api/state` the page makes from now on."""
    reads: list[str] = []
    page.on("request", lambda request: reads.append(request.url) if "/m/launcher/api/state" in request.url else None)
    return reads


def start_line(page, route: str):
    """The start line of `route`'s transcript, once the page has launcher's answer."""
    with page.expect_response(lambda response: "/m/launcher/api/state" in response.url):
        page.goto(f"/m/sessions/{route}")
    line = page.locator(PANEL).locator('[data-line="start"]')
    expect(line).to_be_visible()
    return line


def test_a_session_started_by_hand_says_so_at_its_start_from_one_read_of_launcher(full_shell, ui_contexts,
                                                                                     ui_times):
    page = ui_times.context(full_shell).pages[0]
    reads = state_reads(page)
    # The real launcher, whose log holds no launch, refuses the session as not launched.
    line = start_line(page, f"claude/{sid(2)}")
    expect(line).to_have_text(re.compile(rf"^Started (?:today|yesterday) {clock_pattern(ui_times)} in proj-b, by hand$"))
    ui_times.check(line)
    assert len(reads) == 1 and reads[0].endswith(f"/m/launcher/api/state?session={sid(2)}"), reads
    # Refresh reads the turns again, not launcher.
    page.locator(PANEL).locator('[data-action="refresh"]').click()
    expect(line).to_contain_text("by hand")
    assert len(reads) == 1, reads


def test_a_session_a_launch_holds_keeps_the_plain_start_line(full_shell, ui_contexts, ui_times):
    page = ui_times.context(full_shell).pages[0]
    held = {"state": "up", "detail": None, "refused": None,
            "sessions": [{"session_id": sid(1), "request_id": "r-1", "harness": "claude"}]}
    page.route("**/m/launcher/api/state?*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(held)))
    expect(start_line(page, f"claude/{sid(1)}")).to_have_text(START_LINE)
    # A read that fails says nothing either.
    page.unroute("**/m/launcher/api/state?*")
    page.route("**/m/launcher/api/state?*", lambda route: route.fulfill(status=502, body="down"))
    expect(start_line(page, f"claude/{sid(2)}")).to_have_text(START_LINE)
    ui_times.check(page)


def test_a_codex_session_launcher_refuses_keeps_the_plain_start_line(full_shell, ui_contexts, ui_times):
    page = ui_times.context(full_shell).pages[0]
    reads = state_reads(page)
    # The real launcher, whose log holds no launch, refuses every id as not launched; a
    # Codex record says nothing of who started it, so the page doesn't ask.
    page.goto(f"/m/sessions/codex/{tid(1)}")
    line = page.locator(PANEL).locator('[data-line="start"]')
    expect(line).to_have_text(START_LINE)
    assert reads == [], reads
    ui_times.check(page)


@pytest.fixture(scope="module")
def small_shell(ui_shells, tmp_path_factory):
    """A shell with ui and sessions only, over the same two sessions."""
    shell = ui_shells(leave_out=[found.name for found in modules.scan() if found.name not in SMALL],
                      **env_of(tmp_path_factory.mktemp("small")))
    seed(shell.env)
    return shell


def labels(view):
    return view.locator('section [data-line="label"]')


def test_the_running_group_comes_first_and_holds_its_sessions_alone(full_shell, ui_contexts, ui_times):
    _, view, _ = open_with(full_shell, ui_contexts, [
        launch("r-1", sid(1), "builder-1", waits=2),
        launch("r-9", None, "planner", slot="4", project="kestrel-web", said=None)], times=ui_times)
    expect(labels(view)).to_have_text(["Running", "Active recently"])
    rows = running(view).locator("moxi-ui-row")
    expect(rows).to_have_count(2)
    # The uncovered waiting launch leads, named and placed as Home words it.
    first = rows.first
    expect(first).to_have_attribute("data-request", "r-1")
    expect(first).to_have_attribute("data-key", f"claude/{sid(1)}")
    expect(first).to_have_attribute("name", "builder-1")
    expect(first).to_have_attribute("where", "slot 3 · atlas-api")
    expect(first).to_have_attribute("fact", re.compile(rf"^goes cold at {T}$"))
    expect(first).to_have_attribute("fact-heavy", "")
    expect(first).to_have_attribute("lead", "waiting on 2 agents")
    expect(first).to_have_attribute("rest", "Done. I changed three files.")
    # A launch with no session yet: `launched`, and nothing to open.
    second = rows.nth(1)
    expect(second).to_have_attribute("where", "slot 4 · kestrel-web")
    expect(second).to_have_attribute("rest", "launched")
    expect(second.locator(".c-state .words")).to_have_text("launched")
    expect(second.get_by_role("button")).to_have_count(0)
    expect(second).not_to_have_attribute("toggles", re.compile(""))
    # The group's head: its count and what it holds.
    head = running(view).locator(".moxi-section-head")
    expect(head.locator('[data-line="group-count"]')).to_have_text("2")
    expect(head.locator('[data-line="group-note"]')).to_have_text("launched by Moxi")
    expect(view.locator('[data-part="summary"] [data-line="running"]')).to_have_text("2 running")
    # The running session is not drawn again under Active recently.
    assert keys(group(view, "recent").locator("moxi-ui-row"), 2) == [f"claude/{sid(2)}", f"codex/{tid(1)}"]
    # A running row opens in place, as the list's rows do.
    first.get_by_role("button", name="Open").click()
    expect(first).to_have_attribute("open", "")
    expect(first.get_by_role("button", name="Close")).to_be_visible()
    ui_times.check(view)


#: Those of a row's cells, or its labels, whose words take more than one line, by their classes.
WRAPPED_CELLS = """(cells) => cells.filter((cell) => {
  const words = document.createRange();
  words.selectNodeContents(cell);
  const style = getComputedStyle(cell);
  const line = parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.2;
  return words.getBoundingClientRect().height >= line * 1.5;
}).map((cell) => cell.className)"""


def kept_warm(request_id: str, session_id: str) -> dict:
    """Launcher's state of the live launch `request_id`, as its `/api/state` sends it: kept
    warm, and nothing wrong."""
    return {"session_id": session_id, "request_id": request_id, "relaunch": None, "recycle": None,
            "keep_warm": {"on": True, "holds": [], "nudges": 0, "last": None, "window": None},
            "red": False, "since": None, "why": None, "word": None, "run_id": None, "unreadable": None}


def test_the_running_table_and_an_opened_row_cut_off_no_text_at_any_width(full_shell, ui_contexts, ui_times,
                                                                           ui_clip_check):
    """The clipped-text check over the Running table: a launch whose Harness cell holds
    launcher's state and, in a box 1200 px wide, its model, opened; a launch whose session
    can't be read, opened; and a launch with no session id, which can't open. From 1280 px
    up the launches keep their facts, and the table its labels, on one line, the message
    aside, and the model stands in the opened rows instead."""
    page, view, _ = open_with(full_shell, ui_contexts, [
        launch("r-1", sid(1), "builder-1", waits=2, model="claude-opus-5-5"),
        launch("r-3", sid(9), "reviewer", slot="2", model="claude-sonnet-5-6"),
        launch("r-9", None, "planner", slot="4", project="kestrel-web",
               said="Read the brief and planned the slices before the build starts.")], times=ui_times)
    # Launcher's state as it is for a live launch: the shell's own launcher holds none.
    state = {"state": "up", "detail": None, "sessions": [kept_warm("r-1", sid(1)), kept_warm("r-3", sid(9))],
             "refused": None}
    page.route("**/m/launcher/api/state*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(state)))
    view = open_list(page)
    first, unread = launched_row(view, "r-1"), launched_row(view, "r-3")
    expect(first.locator(".c-harness")).to_have_text(re.compile(r"^\s*Claude Code · claude-opus-5-5\s*warm\s*$"))
    expect(launched_row(view, "r-9").locator(".c-state .more")).to_have_text(
        "Read the brief and planned the slices before the build starts.")
    # The model the session's own read gives, and where the read fails, the launch's.
    for row, model in ((first, "claude-model-x"), (unread, "claude-sonnet-5-6")):
        row.get_by_role("button", name="Open").click()
        expect(row).to_have_attribute("open", "")
        expect(row.locator('[data-part="opened"] [data-line="session"]')).to_contain_text(f"claude · {model}")
    # No session of that id is on disk, so its read finds none.
    expect(unread.locator('[data-part="opened"] [role="status"]')).to_contain_text("Moxi couldn't read the session")

    def one_line(width: int) -> None:
        # Each row but the launch with no session id, whose own message follows its state.
        wrapped = view.locator('moxi-ui-row:not([data-request="r-9"])').evaluate_all(WRAPPED_ROWS)
        assert wrapped == [], f"at {width} px these rows take more than one line: {wrapped}"
        # That launch's row too, but for the State cell its message stands in.
        cells = launched_row(view, "r-9").locator('[slot="cell"]:not(.c-state)')
        expect(cells).to_have_count(5)
        assert cells.evaluate_all(WRAPPED_CELLS) == [], f"at {width} px"
        labels = view.locator(".s-running .moxi-labels").get_by_role("columnheader")
        expect(labels.filter(has_text="Last message")).to_have_count(1)
        assert labels.evaluate_all(WRAPPED_CELLS) == [], f"labels at {width} px"

    for width in (1280, 1440, 1920):
        page.set_viewport_size({"width": width, "height": 900})
        expect(first.locator(".c-harness")).to_be_visible()
        expect(first.locator(".c-harness .model")).to_be_hidden()
        expect(first.locator('[data-part="opened"] [data-line="session"]')).to_be_visible()
        one_line(width)
    # A box 1200 px wide and more has the room: the model is back in the Harness cell.
    # The page keeps the box under that, so the test widens the box alone.
    box = running(view).locator(".moxi-box")
    box.evaluate("(box) => { box.style.width = '1240px'; }")
    assert box.evaluate("(box) => box.clientWidth") >= 1200
    expect(first.locator(".c-harness .model")).to_be_visible()
    one_line(1920)
    box.evaluate("(box) => { box.style.width = ''; }")
    expect(first.locator(".c-harness .model")).to_be_hidden()
    ui_clip_check(page)
    expect(first).to_have_attribute("open", "")
    ui_times.check(view)


def test_a_value_of_launchers_topic_alone_draws_the_group(full_shell, ui_contexts, ui_times):
    page = ui_times.context(full_shell).pages[0]
    value = {"state": "up", "detail": None, "count": 1,
             "sessions": [launch("r-t", sid(1), "from-topic", waits=2)]}
    page.add_init_script(running_topic(value))
    # The route is never answered, so only the topic can bring the launch.
    held: list[Any] = []
    page.route("**/m/launcher/api/running", lambda route: held.append(route))
    view = open_list(page)
    row = launched_row(view, "r-t")
    expect(row).to_have_attribute("name", "from-topic", timeout=30_000)
    expect(labels(view).first).to_have_text("Running")
    expect(row.get_by_role("button", name="Open")).to_be_enabled()
    expect(row.get_by_role("button", name="Keep warm")).to_have_count(0)
    assert page.evaluate("() => window.runningEvents") >= 1
    assert len(held) >= 1
    ui_times.check(page)


def test_nothing_running_draws_no_group_and_a_failed_read_says_why(full_shell, ui_contexts, ui_times):
    page, view, stub = open_with(full_shell, ui_contexts, [], times=ui_times)
    expect(labels(view)).to_have_text(["Active recently"])
    expect(running(view)).to_have_count(0)
    expect(view.get_by_text("Nothing is running")).to_have_count(0)
    assert keys(group(view, "recent").locator("moxi-ui-row"), 3) == [
        f"claude/{sid(1)}", f"claude/{sid(2)}", f"codex/{tid(1)}"]

    stub.status = 502
    failed = open_list(page)
    expect(labels(failed)).to_have_text(["Running", "Active recently"])
    line = running(failed).locator('[data-line="running-unread"]')
    expect(line).to_contain_text("Moxi couldn't read the running sessions: ")
    expect(line.locator('[data-line="reason"]')).to_have_text("launcher's page server answered 502")
    ui_times.check(view)


def test_a_filter_keeps_the_launches_its_list_holds_and_find_draws_no_group(full_shell, ui_contexts, ui_times):
    _, view, _ = open_with(full_shell, ui_contexts, [
        launch("r-1", sid(1), "builder-1"), launch("r-c", tid(1), "codex-run", harness="codex", slot="5")], times=ui_times)
    expect(labels(view)).to_have_text(["Running", "Active recently"])
    button = filter_button(view, "harness")
    button.click()
    view.locator('[data-menu="harness"]').get_by_role("menuitemradio", name="Claude Code").click()
    expect(button).to_have_class(re.compile(r"(?:^|\s)set(?:\s|$)"))
    expect(labels(view)).to_have_text(["Running", "Active recently"])
    # The button is set at once and the filtered list comes after it. An expectation of one
    # row's attribute fails at once while two rows match, so the count is waited for first.
    kept = running(view).locator("moxi-ui-row")
    expect(kept).to_have_count(1)
    expect(kept).to_have_attribute("data-request", "r-1")
    view.get_by_role("button", name="Clear").click()
    expect(labels(view)).to_have_text(["Running", "Active recently"])

    # The find field's results replace every group, the running one too, and keep its session.
    view.get_by_label("Find a session").fill(sid(1))
    expect(count_line(view)).to_have_text("1 of 3 sessions")
    expect(running(view)).to_have_count(0)
    expect(view.locator("moxi-ui-row")).to_have_attribute("data-key", f"claude/{sid(1)}")
    ui_times.check(view)


def test_a_small_install_draws_no_running_group_and_no_gap(small_shell, ui_contexts, ui_times):
    page = ui_times.context(small_shell).pages[0]
    assert page.evaluate("async () => (await import('/m/ui/client.js')).installed('launcher')") is False
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url) if "/m/launcher/" in request.url else None)
    view = open_list(page)
    expect(labels(view)).to_have_text(["Active recently"])
    expect(running(view)).to_have_count(0)
    expect(view.get_by_role("heading", name="Running")).to_have_count(0)
    expect(view.locator('[data-part="summary"] [data-line="running"]')).to_have_count(0)
    assert keys(group(view, "recent").locator("moxi-ui-row"), 3) == [
        f"claude/{sid(1)}", f"claude/{sid(2)}", f"codex/{tid(1)}"]
    # No launcher: no pin, and the list does not read launcher.
    expect(view.locator("moxi-ui-pin")).to_have_count(0)
    assert asked == [], asked
    # Active recently is the groups' first element: nothing stands above it.
    groups = view.locator('[data-part="groups"]')
    assert groups.evaluate("(element) => element.firstElementChild.dataset.group") == "recent"
    # A transcript asks launcher nothing and keeps the plain start line.
    reads = state_reads(page)
    page.goto(f"/m/sessions/claude/{sid(2)}")
    expect(page.locator(PANEL).locator('[data-line="start"]')).to_have_text(START_LINE)
    assert reads == []
    ui_times.check(page)
