"""What launcher and cache say on usage's page in a browser, through a real shell that
starts usage's, launcher's and cache's real page servers, and what happens when either
read fails after a good answer and then answers again: a session a running launch holds
is named by the launch and counted under `Running now`; cache's word on a session says
when it goes cold. While either read fails only its own pieces are absent, nothing says
so, and the next good answer puts them back.

The transcripts are written and the index built in the shell's own environment. The
launches are rows of the shell's own launch log whose process is this test's own, so
launcher lists them as running while the tests run; cache's clock record is a file in its
runtime directory, written as its watcher writes one. No test changes what any of them
holds. The install without launcher or cache is in `test_browser_installs.py`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys

import pytest
from playwright.sync_api import expect

from test_browser_installs import put_clock

pytest.importorskip("moxi_launcher.api", reason="launcher is not installed")
pytest.importorskip("moxi_cache.api", reason="cache is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

MODEL = "claude-sonnet-4-5"
SLOT = "0190b000-0000-7000-8000-000000000301"
TERMINAL = "0190b000-0000-7000-8000-000000000302"
BY_HAND = "0190b000-0000-7000-8000-000000000303"
#: Three sessions of the last hours, dearest first: one launched in slot 4 at high effort,
#: one launched in a terminal with no effort set, one started by hand.
SESSIONS = [{"session": SLOT, "project_dir": "atlas-api", "hours_ago": 0.3, "requests": 12},
            {"session": TERMINAL, "project_dir": "kestrel-web", "hours_ago": 0.2, "requests": 6},
            {"session": BY_HAND, "project_dir": "harbor-infra", "hours_ago": 0.1, "requests": 3}]
LAUNCHES = [{"request_id": "r-slot", "session": SLOT, "target": "slot", "slot": "4",
             "cwd": "/work/atlas-api",
             "values": {"name": "builder-1", "model": "opus", "effort": "high"}},
            {"request_id": "r-terminal", "session": TERMINAL, "target": "terminal", "slot": None,
             "cwd": "/work/kestrel-web", "values": {"name": "planner", "model": "sonnet"}}]

#: Writes the sessions of the JSON list in argv[1] under the harness roots of the
#: environment it runs in, with model argv[2].
SEED = """
import json, sys, time
from pathlib import Path
from moxi_sessions import api as sessions
T = sessions.testing
now = time.time()
for spec in json.loads(sys.argv[1]):
    cwd = "/work/" + spec["project_dir"]
    start = now - spec["hours_ago"] * 3600
    t = T.ClaudeTranscript(Path(sessions.root("claude")), session_id=spec["session"],
                           project=cwd.replace("/", "-"), cwd=cwd, start=start)
    for m in range(spec["requests"]):
        t.user("Fix the failing test.")
        t.assistant("Done.", usage=T.usage(input_tokens=200, output=1000),
                    request_id=f"req_{spec['session'][-3:]}{m}", model=sys.argv[2])
    t.write()
"""

#: Writes the launches of the JSON list in argv[1] to the launch log of the environment it
#: runs in, each started by the process whose pid is argv[2], so each reads running while
#: that process lives.
LAUNCH = """
import json, sys
from moxi import proc
from moxi_launcher import store
me = proc.identity(int(sys.argv[2]))
conn = store.connect()
for spec in json.loads(sys.argv[1]):
    values = {"harness": "claude", "target": spec["target"], "cwd": spec["cwd"], **spec["values"]}
    store.insert(conn, request_id=spec["request_id"], by="ann", harness="claude",
                 target=spec["target"], cwd=spec["cwd"], values=values, argv=["claude"], env={},
                 posture="operator", session_id=spec["session"], slot=spec["slot"])
    store.set_state(conn, spec["request_id"], "started", pid=me.pid, pid_started=me.started)
conn.close()
"""



def run(shell, *argv: str) -> str:
    done = subprocess.run(list(argv), env=shell.env, capture_output=True, text=True,
                          timeout=120)
    if done.returncode != 0:
        raise AssertionError(f"{argv} failed ({done.returncode}):\n{done.stdout}{done.stderr}")
    return done.stdout


@pytest.fixture(scope="module")
def shell(ui_shells, ui_shell_options):
    shell = ui_shells(**ui_shell_options)
    run(shell, sys.executable, "-c", SEED, json.dumps(SESSIONS), MODEL)
    run(shell, sys.executable, "-m", "moxi", "usage", "index")
    run(shell, sys.executable, "-c", LAUNCH, json.dumps(LAUNCHES), str(os.getpid()))
    put_clock(shell, BY_HAND)
    return shell


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


def open_page(page, route: str = ""):
    page.goto(f"/m/usage/{route}")
    return page.locator("#moxi-panel > moxi-usage-page")


def fail(page, module: str, path: str) -> None:
    """Every read of `module`'s `path` from now on answers 500."""
    page.route(f"**/m/{module}/{path}", lambda route: route.fulfill(status=500, json={"error": "down"}))


def read_again(page, module: str, path: str, status: int) -> None:
    """Shows the page again, as a person coming back to its tab, and waits for the read of
    `module`'s `path` that this makes to answer `status`."""
    with page.expect_response(lambda answer: f"/m/{module}/{path}" in answer.url and answer.status == status):
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")


def row_link(panel, session: str):
    return panel.locator(f'[data-part=sessions-tab] tr[data-row="claude/{session}"]').get_by_role("link")


def running_chip(panel):
    return panel.locator("[data-part=sessions-tab] [data-part=chips]").get_by_role(
        "radio", name=re.compile(r"^Running now"))


def expect_no_line_of(panel) -> None:
    """No dim line names launcher's or cache's read. (The shell's sessions report no plan
    windows, so Claude's windows each have a line of their own.)"""
    expect(panel.locator("[data-part=lines]")).not_to_contain_text(
        re.compile(r"launch|cache|running|clock", re.IGNORECASE))


def expect_launches_shown(panel) -> None:
    expect(running_chip(panel)).to_have_accessible_name("Running now 2")
    expect(row_link(panel, SLOT)).to_have_text("builder-1")
    expect(row_link(panel, TERMINAL)).to_have_text("planner")
    expect(row_link(panel, BY_HAND)).to_have_text(re.compile(r"^harbor-infra · started "))


def expect_launches_absent(panel) -> None:
    expect(running_chip(panel)).to_have_count(0)
    expect(row_link(panel, SLOT)).to_have_text(re.compile(r"^atlas-api · started "))
    expect(row_link(panel, TERMINAL)).to_have_text(re.compile(r"^kestrel-web · started "))
    # Nothing says why: launcher's read is not one of the page's own.
    expect_no_line_of(panel)


def test_launchers_pieces_go_while_its_read_fails_and_come_back_with_the_next_answer(page):
    panel = open_page(page, "sessions")
    expect_launches_shown(panel)
    fail(page, "launcher", "api/running")
    read_again(page, "launcher", "api/running", 500)
    expect_launches_absent(panel)
    page.unroute_all(behavior="wait")
    read_again(page, "launcher", "api/running", 200)
    expect_launches_shown(panel)


def test_a_launched_sessions_tab_takes_the_launchs_name(page):
    panel = open_page(page, f"sessions/claude/{SLOT}")
    expect(panel.get_by_role("tab", name="builder-1")).to_have_attribute("aria-selected", "true")
    expect(panel.locator("[data-part=session-name]")).to_have_text("builder-1")


def test_with_launchers_first_read_failing_the_page_reads_as_without_it(page):
    fail(page, "launcher", "api/running")
    with page.expect_response("**/m/launcher/api/running"):
        panel = open_page(page, "sessions")
    expect(row_link(panel, BY_HAND)).to_be_visible()
    expect_launches_absent(panel)


def test_caches_word_goes_while_its_read_fails_and_comes_back_with_the_next_answer(page):
    panel = open_page(page, f"sessions/claude/{BY_HAND}")
    word = panel.locator("[data-part=session-tab] [data-part=cache]")
    expect(word).to_have_text(re.compile(r"^Warm, cold in \d+ m\. "))
    fail(page, "cache", "api/clocks")
    read_again(page, "cache", "api/clocks", 500)
    expect(word).to_have_count(0)
    expect(panel.locator("[data-part=session-tab] [data-part=session-cost]")).to_be_visible()
    expect_no_line_of(panel)
    page.unroute_all(behavior="wait")
    read_again(page, "cache", "api/clocks", 200)
    expect(word).to_have_text(re.compile(r"^Warm, cold in \d+ m\. "))


def test_with_caches_read_failing_a_row_has_no_cache_word_until_it_answers(page):
    # The launched rows may take launcher's own cache fact; the session started by hand
    # has only cache's.
    fail(page, "cache", "api/clocks")
    with page.expect_response("**/m/cache/api/clocks"):
        panel = open_page(page, "sessions")
    row = panel.locator(f'[data-part=sessions-tab] tr[data-row="claude/{BY_HAND}"]')
    expect(row).to_be_visible()
    expect(row.locator("td[data-col=cache]")).to_have_text(re.compile(r"^\s*$"))
    expect_no_line_of(panel)
    page.unroute_all(behavior="wait")
    panel.get_by_role("tab", name="Windows").click()
    panel.get_by_role("tab", name="Sessions").click()
    expect(row.locator("td[data-col=cache]")).to_have_text(re.compile(r"^warm for \d+ m more$"))
