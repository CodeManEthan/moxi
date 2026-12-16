"""A session's background shells on its page, in a browser, through a real shell that
starts sessions' real page server: which shells the session ran, each start and end a
Background item among the records by time, one line on the end at `minimal` and a card
each at `shown`; whether any runs, an open shell reading running in the dock's strip only
while turns lists the session, and where the session offers `shells` (Codex) only while
turns' whole agent list names it; and what each printed, in the shell pane, its tail
stripped of the terminal's escapes, with turns' newer live tail for a running shell of a
session offering `shells` and a read every 2 s while the pane is open on it. A Codex
session that does not offer `shells` keeps sessions' tail and turns' shells are not read.
Without turns no shell runs and turns is not read; a small install, with ui
and sessions only, draws the shells and reads no other module; a failed shells read drops
only the shells. Each at desk width and at 390 px.

The shells are read from transcripts and rollouts written with `moxi_sessions.testing`, in
the shapes Claude Code and Codex write, timed from the moment the test runs. comms',
launcher's and usage's reads and turns' `sessions` and `shells` are answered in the
browser.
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
from moxi_sessions.testing import ClaudeTranscript, CodexRollout
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import expect

from test_browser_list import changed_at, env_of, sid, tid
from test_browser_thread import DESK, PANEL, PHONE, SMALL
from test_browser_thread_activity import open_thread
from test_browser_thread_live import Around, turns_session

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

CLAUDE = f"claude/{sid(21)}"
CODEX = f"codex/{tid(21)}"
TESTS_TASK = "b1tests00000000"
DOCS_TASK = "b2docs000000000"
PROCESS = "4242"
#: The test run's output as the program wrote it: colours, a title and a progress line
#: written over with carriage returns.
TESTS_OUTPUT = "\x1b]0;pytest\x07\x1b[1m== test session ==\x1b[0m\r\n10%\r50%\r100%\n\x1b[32m3 passed\x1b[0m in 0.1s\n"
#: The same output as the pane draws it.
TESTS_SHOWN = "== test session ==\n100%\n3 passed in 0.1s\n"
LEVELS = {"mail": "minimal", "foryou": "shown", "round": "shown", "hook": "minimal", "bg": "shown"}
#: When the Claude Code session's shells started and ended.
T: dict[str, float] = {}


def has(name: str) -> bool:
    return any(found.name == name for found in modules.scan())


def _stamp(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _start(t: ClaudeTranscript, task: str, output: Path, command: str, description: str) -> str:
    """A Bash call run in the background, as Claude Code writes its start."""
    call = t.request().tool_use("Bash", {"command": command, "description": description,
                                         "run_in_background": True})
    t.tool_result(call, [{"type": "text", "text": (
        f"Command running in background with ID: {task}. Output is being written to: {output}. "
        "You will be notified when it completes. To check interim output, use Read on that file path.")}],
        toolUseResult={"backgroundTaskId": task})
    return call


def seed(env: dict[str, str]) -> None:
    """A Claude Code session that runs its tests and serves its docs in the background: the
    tests finish with exit 0, the docs server never ends. A Codex thread whose command is
    still running when its call returns."""
    T.clear()
    home = Path(env["HOME"])
    tasks = home / "tmp" / "tasks"
    tasks.mkdir(parents=True, exist_ok=True)
    tests_out = tasks / f"{TESTS_TASK}.output"
    tests_out.write_bytes(TESTS_OUTPUT.encode("utf-8"))
    docs_out = tasks / f"{DOCS_TASK}.output"
    docs_out.write_bytes(b"Serving on port 8000\n")
    t = ClaudeTranscript(Path(env["CLAUDE_CONFIG_DIR"]) / "projects", session_id=sid(21),
                         cwd=f"{env['HOME']}/code/proj-s", project="-home-code-proj-s",
                         start=time.time() - 900, step=10)
    t.title("shells")
    t.user("Run the tests and serve the docs.", origin="human")
    T["tests"] = t.clock
    call = _start(t, TESTS_TASK, tests_out, "uv run pytest -q", "Run tests")
    T["docs"] = t.clock
    _start(t, DOCS_TASK, docs_out, "python -m http.server 8000", "Serve the docs")
    t.assistant("Both are running.")
    t.turn_duration()
    T["ended"] = t.clock
    t.add({"type": "queue-operation", "operation": "enqueue", "timestamp": _stamp(t.clock), "sessionId": sid(21),
           "content": ("<task-notification>\n"
                       f"<task-id>{TESTS_TASK}</task-id>\n<tool-use-id>{call}</tool-use-id>\n"
                       f"<output-file>{tests_out}</output-file>\n<status>completed</status>\n"
                       '<summary>Background command "Run tests" completed (exit code 0)</summary>\n'
                       "</task-notification>")})
    t.clock += 10
    t.user("Thanks.", origin="human")
    t.assistant("Done.")
    changed_at(t.write(), time.time() - 300)

    rollout = CodexRollout(Path(env["CODEX_HOME"]) / "sessions", thread_id=tid(21),
                           cwd=f"{env['HOME']}/code/proj-s", start=time.time() - 900)
    rollout.turn()
    rollout.user("Serve the docs.", kinds=["user.text"])
    run = rollout.tool_call("exec_command", {"cmd": "python -m http.server 8000", "workdir": "/work/docs"},
                            kind="function_call")
    rollout.tool_output(run, ("Chunk ID: c1\nWall time: 1.0000 seconds\n"
                              f"Process running with session ID {PROCESS}\n"
                              "Original token count: 4\nOutput:\nServing on port 8000\n"),
                        kind="function_call_output")
    rollout.assistant("It is serving.")
    rollout.turn_end()
    changed_at(rollout.write(), time.time() - 300)


@pytest.fixture(scope="module")
def full_shell(ui_shells, tmp_path_factory):
    shell = ui_shells(**env_of(tmp_path_factory.mktemp("full")))
    seed(shell.env)
    return shell


@pytest.fixture(scope="module")
def no_turns_shell(ui_shells, tmp_path_factory):
    shell = ui_shells(leave_out=["turns"], **env_of(tmp_path_factory.mktemp("no-turns")))
    seed(shell.env)
    return shell


@pytest.fixture(scope="module")
def small_shell(ui_shells, tmp_path_factory):
    shell = ui_shells(leave_out=[found.name for found in modules.scan() if found.name not in SMALL],
                      **env_of(tmp_path_factory.mktemp("small")))
    seed(shell.env)
    return shell


class Shells(Around):
    """`Around`, with turns' `shells`: `tails` what it lists. `asked` gathers each read of
    sessions' and turns' shells."""

    def __init__(self, page: Any) -> None:
        super().__init__(page)
        self.tails: list[dict] = []
        self.shells_asked: list[str] = []
        page.route("**/m/turns/api/shells?*", self._tails)
        page.on("request", lambda request: self.shells_asked.append(request.url)
                if "/api/shells?" in request.url else None)

    def _tails(self, route: Any) -> None:
        self._json(route, {"entries": self.tails, "complete": True})


def codex_session(*, names: list[str], complete: bool = True, offers_shells: bool = True) -> dict:
    """turns' session for the Codex thread, its agent list naming `names` as shells. It
    offers `shells`, as a Codex session that serves turns' `/api/shells` does, unless
    `offers_shells` is false."""
    session = turns_session(tid(21), agents=[])
    session.update({"key": "codex-a", "harness": "codex",
                    "capabilities": ["agents", "shells"] if offers_shells else ["agents"]})
    session["agents"] = {"entries": [{"id": one, "kind": "shell", "state": "running", "final": False,
                                      "description": None, "parent_id": None} for one in names],
                         "complete": complete}
    return session


def shown_levels(page: Any) -> None:
    """Background drawn as cards, as the browser keeps the levels."""
    page.add_init_script(f"localStorage.setItem('moxi-sessions-levels', {json.dumps(json.dumps(LEVELS))})")


def bg(thread: Any):
    return thread.locator('li[data-kind="bg"]')


def dock_shells(page: Any):
    return page.locator(PANEL).locator('[data-part="busy"] button.chip[data-action="shell"]')


def pane(page: Any):
    return page.locator(PANEL).locator('[slot="pane"] [data-part="shell"]')


def test_which_shells_the_session_ran_are_background_items_by_time(full_shell, ui_contexts, ui_width_check):
    page = ui_contexts(full_shell).pages[0]
    Shells(page)
    thread = open_thread(page, route=CLAUDE)
    # At minimal each shell is one line: on its end where it has one, else on its start.
    expect(bg(thread)).to_have_count(2)
    expect(page.locator(PANEL).locator('[data-part="activity"] .kchip[data-kind="bg"] .c')).to_have_text("2")
    expect(bg(thread).nth(0).locator(".mini")).to_contain_text("Shell · Serve the docs")
    expect(bg(thread).nth(1).locator(".mini")).to_contain_text("Shell · Run tests · exit 0")
    kinds = thread.locator(":scope > li").evaluate_all(
        "items => items.map(li => li.dataset.kind === 'message' ? li.dataset.role : li.dataset.kind)")
    # The docs' start comes after the ask and before the reply; the tests' end after the
    # reply and before the thanks.
    first, second = [n for n, kind in enumerate(kinds) if kind == "bg"]
    users = [n for n, kind in enumerate(kinds) if kind == "user"]
    replies = [n for n, kind in enumerate(kinds) if kind == "assistant"]
    assert users[0] < first < replies[0] < second < users[1]
    ui_width_check(page, width=PHONE)

    # At shown, each start and end is a card of its own, in time order.
    page = ui_contexts(full_shell).pages[0]
    Shells(page)
    shown_levels(page)
    thread = open_thread(page, route=CLAUDE)
    expect(bg(thread)).to_have_count(3)
    expect(page.locator(PANEL).locator('[data-part="activity"] .kchip[data-kind="bg"] .c')).to_have_text("3")
    heads = bg(thread).locator(".card-head .sum")
    expect(heads).to_have_text(["Shell started · Run tests", "Shell started · Serve the docs",
                                re.compile(r"^Shell finished · exit 0 · ran (?:\d+m )?\d+s$")])
    ui_width_check(page, width=PHONE)
    expect(heads.first).to_be_visible()


@pytest.mark.skipif(not has("turns"), reason="turns is not installed")
def test_an_open_shell_runs_in_the_dock_only_while_turns_lists_the_session(full_shell, ui_contexts, ui_width_check):
    page = ui_contexts(full_shell).pages[0]
    stubs = Shells(page)
    stubs.live = [turns_session(sid(21), agents=[])]
    open_thread(page, route=CLAUDE)
    chips = dock_shells(page)
    expect(chips).to_have_count(1)
    expect(chips.first).to_have_text(re.compile(r"shell\s*Serve the docs\s*running"))
    ui_width_check(page, width=PHONE)
    expect(chips.first).to_be_visible()

    # turns lists no session: the start stands alone and nothing runs.
    page = ui_contexts(full_shell).pages[0]
    Shells(page)
    thread = open_thread(page, route=CLAUDE)
    expect(bg(thread)).to_have_count(2)
    expect(dock_shells(page)).to_have_count(0)

    # Codex: running only while turns' whole list names the process.
    for names, complete, count in (([PROCESS], True, 1), ([PROCESS], False, 0), (["9999"], True, 0)):
        page = ui_contexts(full_shell).pages[0]
        stubs = Shells(page)
        stubs.live = [codex_session(names=names, complete=complete)]
        thread = open_thread(page, route=CODEX)
        expect(bg(thread)).to_have_count(1)
        expect(dock_shells(page)).to_have_count(count)
        # turns' own shell is never drawn beside sessions' as a second chip.
        expect(page.locator(PANEL).locator('[data-part="busy"] .chip[data-agent]')).to_have_count(0)
    ui_width_check(page, width=PHONE)


def test_the_shell_pane_shows_what_a_shell_printed(full_shell, ui_contexts, ui_width_check):
    page = ui_contexts(full_shell).pages[0]
    Shells(page)
    shown_levels(page)
    thread = open_thread(page, route=CLAUDE)
    card = bg(thread).nth(2)
    card.locator(".card-head").click()
    expect(card.locator("pre.box")).to_have_text("uv run pytest -q")
    card.get_by_role("button", name="Show its output").click()
    view = pane(page)
    expect(view.locator('[data-line="command"]')).to_have_text("uv run pytest -q")
    expect(view.locator('[data-line="description"]')).to_have_text("Run tests")
    expect(view.locator('[data-line="exit"]')).to_have_text("0")
    expect(view.locator('[data-line="state"]')).to_have_text("finished")
    expect(view.locator('[data-line="started"]')).to_have_count(1)
    expect(view.locator('[data-line="ended"]')).to_have_count(1)
    tail = view.locator('[data-part="tail"]')
    assert tail.evaluate("node => node.textContent") == TESTS_SHOWN
    assert tail.evaluate("node => getComputedStyle(node).fontFamily") != view.evaluate(
        "node => getComputedStyle(node).fontFamily")
    expect(view.locator('[data-line="cut"]')).to_have_count(0)
    view.get_by_role("button", name="Close").click()
    expect(pane(page)).to_have_count(0)

    # At 390 px the pane takes the whole screen, with a back link.
    page.set_viewport_size({"width": PHONE, "height": 844})
    card.get_by_role("button", name="Show its output").click()
    expect(pane(page).locator('[data-part="tail"]')).to_be_visible()
    frame = page.locator(PANEL).locator("moxi-ui-frame")
    side = frame.locator("aside.pane").bounding_box()
    assert side is not None and abs(side["width"] - (frame.bounding_box() or {"width": 0})["width"]) <= 1
    expect(page.locator(PANEL).locator('[data-part="head"]')).to_be_hidden()
    back = frame.locator('[data-part="back"]')
    expect(back).to_have_text(re.compile(r"^‹ "))
    ui_width_check(page, width=PHONE)
    back.click()
    expect(pane(page)).to_have_count(0)


@pytest.mark.skipif(not has("turns"), reason="turns is not installed")
def test_a_running_codex_shell_shows_turns_newer_tail_read_every_2_s(full_shell, ui_contexts, ui_width_check):
    page = ui_contexts(full_shell).pages[0]
    stubs = Shells(page)
    stubs.live = [codex_session(names=[PROCESS])]
    stubs.tails = [{"id": PROCESS, "tail": "GET /index.html 200\n\x1b[33mGET /a.css 304\x1b[0m\n", "tail_cut": True,
                    "tail_at": time.time()}]
    open_thread(page, route=CODEX)
    dock_shells(page).first.click()
    view = pane(page)
    expect(view.locator('[data-line="state"]')).to_have_text("running")
    expect(view.locator('[data-line="description"]')).to_have_count(0)
    expect(view.locator('[data-line="cwd"]')).to_have_text("/work/docs")
    expect(view.locator('[data-line="exit"]')).to_have_count(0)
    tail = view.locator('[data-part="tail"]')
    expect(tail).to_have_attribute("data-live", "true")
    assert tail.evaluate("node => node.textContent") == "GET /index.html 200\nGET /a.css 304\n"
    expect(view.locator('[data-line="cut"]')).to_have_text("last 4 KB")
    # While it is open, both routes are read again every 2 s.
    for _ in range(2):
        with page.expect_request(lambda request: "/m/sessions/api/shells?" in request.url, timeout=5_000):
            pass
    assert any("/m/turns/api/shells?" in url for url in stubs.shells_asked)
    # turns' tail older than sessions' is not shown.
    stubs.tails = [{"id": PROCESS, "tail": "stale\n", "tail_cut": True, "tail_at": 1.0}]
    expect(tail).to_have_attribute("data-live", "false", timeout=6_000)
    expect(tail).to_contain_text("Serving on port 8000")
    ui_width_check(page, width=PHONE)
    # Closed, the reads stop.
    view.get_by_role("button", name="Close").click()
    expect(pane(page)).to_have_count(0)
    with pytest.raises(PlaywrightTimeout):
        with page.expect_request(lambda request: "/api/shells?" in request.url, timeout=4_500):
            pass


@pytest.mark.skipif(not has("turns"), reason="turns is not installed")
def test_a_slow_shells_read_still_lands_in_the_open_pane(full_shell, ui_contexts, ui_width_check):
    page = ui_contexts(full_shell).pages[0]
    stubs = Shells(page)
    stubs.live = [codex_session(names=[PROCESS])]
    stubs.tails = [{"id": PROCESS, "tail": "before open\n", "tail_cut": False,
                    "tail_at": time.time()}]
    open_thread(page, route=CODEX)
    stubs.tails = [{"id": PROCESS, "tail": "initial output\n", "tail_cut": False,
                    "tail_at": time.time() + 1}]
    dock_shells(page).first.click()
    view = pane(page)
    tail = view.locator('[data-part="tail"]')
    # Wait for the pane-open read itself to finish before holding the next 2 s tick.
    expect(tail).to_have_text("initial output\n")

    # A sessions-plus-turns round trip slower than the 2 s read interval still lands.
    held_sessions: list[Any] = []
    held_turns: list[Any] = []
    holding = [True]

    def slow_sessions(route: Any) -> None:
        if holding[0]:
            held_sessions.append(route)
        else:
            route.fallback()

    def slow_turns(route: Any) -> None:
        if holding[0]:
            held_turns.append(route)
        else:
            route.fallback()

    page.route("**/m/sessions/api/shells?*", slow_sessions)
    page.route("**/m/turns/api/shells?*", slow_turns)
    try:
        with page.expect_request(lambda request: "/m/sessions/api/shells?" in request.url, timeout=5_000):
            pass
        page.wait_for_timeout(1_300)
        with page.expect_request(lambda request: "/m/turns/api/shells?" in request.url, timeout=5_000):
            held_sessions[0].fallback()
        page.wait_for_timeout(1_300)
        updated = {"id": PROCESS, "tail": "after slow read\n", "tail_cut": False, "tail_at": time.time() + 10}
        stubs.tails = [updated]
        held_turns[0].fulfill(status=200, content_type="application/json",
                              body=json.dumps({"entries": [updated], "complete": True}))
        expect(tail).to_have_text("after slow read\n", timeout=1_500)
        assert len(held_sessions) == 1
        assert len(held_turns) == 1
    finally:
        holding[0] = False
        for extra in held_sessions[1:] + held_turns[1:]:
            extra.fallback()
    ui_width_check(page, width=PHONE)


@pytest.mark.skipif(not has("turns"), reason="turns is not installed")
def test_a_codex_session_without_shells_keeps_sessions_tail_and_reads_no_live_tail(full_shell, ui_contexts,
                                                                                    ui_width_check):
    page = ui_contexts(full_shell).pages[0]
    stubs = Shells(page)
    # The agent list names the process, and turns would give a newer tail, but the session
    # does not offer `shells`: the capability decides, not the harness name.
    stubs.live = [codex_session(names=[PROCESS], offers_shells=False)]
    stubs.tails = [{"id": PROCESS, "tail": "live output\n", "tail_cut": False, "tail_at": time.time() + 60}]
    open_thread(page, route=CODEX)
    # Without `shells` every open shell of a session turns lists runs.
    chips = dock_shells(page)
    expect(chips).to_have_count(1)
    chips.first.click()
    view = pane(page)
    expect(view.locator('[data-line="state"]')).to_have_text("running")
    tail = view.locator('[data-part="tail"]')
    expect(tail).to_have_attribute("data-live", "false")
    expect(tail).to_contain_text("Serving on port 8000")
    # The open pane's next 2 s read goes to sessions alone.
    with page.expect_request(lambda request: "/m/sessions/api/shells?" in request.url, timeout=5_000):
        pass
    expect(tail).to_contain_text("Serving on port 8000")
    assert [url for url in stubs.shells_asked if "/m/turns/" in url] == []
    ui_width_check(page, width=PHONE)


def test_without_turns_no_shell_runs_and_turns_is_not_read(no_turns_shell, ui_contexts, ui_width_check):
    page = ui_contexts(no_turns_shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    shown_levels(page)
    thread = open_thread(page, route=CLAUDE)
    expect(bg(thread)).to_have_count(3)
    expect(dock_shells(page)).to_have_count(0)
    bg(thread).nth(1).locator(".card-head").click()
    bg(thread).nth(1).get_by_role("button", name="Show its output").click()
    view = pane(page)
    expect(view.locator('[data-line="command"]')).to_have_text("python -m http.server 8000")
    expect(view.locator('[data-part="tail"]')).to_contain_text("Serving on port 8000")
    # Open, with nothing to say it runs: no state, no end.
    expect(view.locator('[data-line="state"]')).to_have_count(0)
    expect(view.locator('[data-line="ended"]')).to_have_count(0)
    assert [url for url in asked if "/m/turns/" in url] == []
    ui_width_check(page, width=PHONE)


def test_a_small_install_draws_the_shells_and_reads_no_other_module(small_shell, ui_contexts, ui_width_check):
    page = ui_contexts(small_shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    thread = open_thread(page, route=CLAUDE)
    expect(bg(thread)).to_have_count(2)
    expect(bg(thread).nth(1).locator(".mini")).to_contain_text("Shell · Run tests · exit 0")
    others = [url for url in asked if "/m/" in url and not any(f"/m/{own}/" in url for own in SMALL)]
    assert others == []
    ui_width_check(page, width=PHONE)
    expect(bg(thread).first).to_be_visible()


def test_a_failed_shells_read_drops_only_the_shells(full_shell, ui_contexts, ui_width_check):
    page = ui_contexts(full_shell).pages[0]
    Shells(page)
    page.route("**/m/sessions/api/shells?*", lambda route: route.fulfill(status=500, content_type="text/plain",
                                                                          body="down"))
    thread = open_thread(page, route=CLAUDE)
    expect(thread.locator('li.msg[data-role="user"]')).to_have_count(2)
    expect(bg(thread)).to_have_count(0)
    expect(page.locator(PANEL).locator('[data-part="activity"] .kchip[data-kind="bg"] .c')).to_have_text("0")
    ui_width_check(page, width=PHONE)
    expect(thread.locator('li.msg[data-role="user"]').first).to_be_visible()


def through_the_gateway(page: Any) -> None:
    """Serves the page's document with `data-gateway="on"` on its root, as the gateway's
    shell document carries it, so the page reads it before any of its scripts run. The
    fetch carries the navigation's `Sec-Fetch-*` headers, which Playwright's own client
    leaves off in Chromium and the shell serves a document only to."""
    def serve(route: Any) -> None:
        if route.request.resource_type != "document":
            route.fallback()
            return
        response = route.fetch(headers={**route.request.all_headers(), "sec-fetch-mode": "navigate",
                                        "sec-fetch-dest": "document"})
        text = response.text()
        assert response.status == 200 and "<html " in text
        route.fulfill(response=response, body=text.replace("<html ", '<html data-gateway="on" ', 1))

    page.route(re.compile(r"/m/sessions/(claude|codex)/"), serve)


def test_on_the_phone_a_redacted_shell_reads_hidden_for_command_description_and_tail(
    full_shell, ui_contexts, ui_width_check,
):
    page = ui_contexts(full_shell, service_workers="block").pages[0]
    Shells(page)
    shown_levels(page)

    page.add_init_script(
        "if (navigator.serviceWorker) navigator.serviceWorker.register = () => Promise.resolve();")
    through_the_gateway(page)
    page.route(
        "**/m/sessions/api/shells?*",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({
                "entries": [{
                    "id": TESTS_TASK,
                    "agent": None,
                    "command": None,
                    "description": None,
                    "cwd": None,
                    "started_at": T["tests"],
                    "noted_at": T["tests"],
                    "status": "completed",
                    "ended_at": T["ended"],
                    "exit_code": 0,
                    "tail": None,
                    "tail_cut": False,
                    "tail_at": T["ended"],
                }],
                "complete": True,
            }),
        ),
    )
    thread = open_thread(page, route=CLAUDE)
    expect(page.locator("html")).to_have_attribute("data-gateway", "on")
    card = bg(thread).nth(1)
    card.locator(".card-head").click()
    expect(card.locator("pre.box")).to_have_text("(hidden)")
    card.get_by_role("button", name="Show its output").click()
    view = pane(page)
    expect(view.locator('[data-line="command"]')).to_have_text("(hidden)")
    expect(view.locator('[data-line="description"]')).to_have_text("(hidden)")
    expect(view.locator('[data-part="tail"]')).to_have_text("(hidden)")
    ui_width_check(page, width=PHONE)
