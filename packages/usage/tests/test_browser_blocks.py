"""usage's two blocks in a browser, through a real shell that starts usage's real page
server over a small index: the limits block and the cost block keep the component
contract, and the cost block says how old the index is. The page's own browser tests are
`test_browser_frame.py` and the files beside it.

The transcripts are written, and the index built with `python -m moxi usage index`, in
the shell's own environment, so they sit under the shell's home where its page servers
read them.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

import pytest
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

MODEL = "claude-sonnet-4-5"
#: Two sessions in two projects; the first has a subagent.
FIRST = "0190b000-0000-7000-8000-0000000000e1"
SECOND = "0190b000-0000-7000-8000-0000000000e2"
AGENT = "a0190b00000000e1"
SESSIONS = [
    {"session": FIRST, "project": "alpha", "hours_ago": 2, "agent": AGENT},
    {"session": SECOND, "project": "beta", "hours_ago": 30, "agent": None},
]

#: Writes Claude transcripts under the harness root of the environment it runs in: each
#: entry of the JSON list in argv[1] is one session of three requests, with an optional
#: subagent of two.
SEED = """
import json, sys, time
from pathlib import Path
from moxi_sessions import api as sessions
T = sessions.testing
now = time.time()
for n, spec in enumerate(json.loads(sys.argv[1])):
    t = T.ClaudeTranscript(Path(sessions.root("claude")), session_id=spec["session"],
                           project="-work-" + spec["project"],
                           cwd="/work/" + spec["project"],
                           start=now - spec["hours_ago"] * 3600)
    for m in range(3):
        t.user("Fix the failing test.")
        t.assistant("Done.", usage=T.usage(input_tokens=200, output=1000 + m * 500),
                    request_id=f"req_{spec['session'][-2:]}{m}", model=sys.argv[2])
    if spec["agent"]:
        child = t.subagent(spec["agent"])
        for m in range(2):
            child.user("Look into it.")
            child.assistant("Found it.", usage=T.usage(input_tokens=100, output=400),
                            request_id=f"req_{spec['agent'][-4:]}{m}", model=sys.argv[2])
    t.write()
"""

def run(shell, *argv: str) -> str:
    done = subprocess.run(list(argv), env=shell.env, capture_output=True, text=True,
                          timeout=120)
    if done.returncode != 0:
        raise AssertionError(f"{argv} failed ({done.returncode}):\n{done.stdout}{done.stderr}")
    return done.stdout


def seed(shell, *sessions: dict) -> None:
    run(shell, sys.executable, "-c", SEED, json.dumps(list(sessions)), MODEL)


def build_index(shell) -> None:
    run(shell, sys.executable, "-m", "moxi", "usage", "index")


@pytest.fixture(scope="module")
def indexed(ui_shell):
    """The module's shell, its index built over the two sessions."""
    seed(ui_shell, *SESSIONS)
    build_index(ui_shell)
    return ui_shell


# --- the contract --------------------------------------------------------------------------

def test_the_limits_block_keeps_the_contract(indexed, ui_page, ui_component_check):
    check = ui_component_check(ui_page, "usage", "limits", tokens=("accent", "warn"))
    assert check.element == "moxi-usage-limits"
    assert any("/m/usage/api/limits" in url for url in check.requests), check.requests


def test_the_cost_block_keeps_the_contract_and_says_how_old_the_index_is(
        indexed, ui_page, ui_component_check):
    check = ui_component_check(ui_page, "usage", "cost", keep=True)
    assert check.element == "moxi-usage-cost"
    assert any("/m/usage/api/cost" in url for url in check.requests), check.requests
    age = check.locator.locator("[data-age]")
    expect(age).to_have_attribute("data-age", "fresh")
    expect(age).to_have_text(re.compile(r"^as of "))
