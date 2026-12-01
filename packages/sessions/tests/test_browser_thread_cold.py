"""What resuming a cold session costs, on its page, in a browser, through a real shell
that starts sessions' real page server: beside `Resume`, while cache says the session is
cold, usage's own figure (`context.resume`), with the price it used as its hover; nothing
while the cache is warm, while usage could not price it or its read fails; and on an
install without usage, or without cache, nothing, and no read of the missing module. Each
at desk width and at 390 px.

usage's `session` and launcher's `running` are answered in the browser as
`test_browser_thread.py` does, and cache's `clocks` as `test_browser_cache.py` does, so
each test sets the facts it needs. Every other route is the page servers' own.
"""

from __future__ import annotations

import re
import sys
from typing import Any

import pytest
from moxi import modules
from playwright.sync_api import expect

from test_browser_cache import CacheStub, record
from test_browser_list import clock_pattern, env_of, in_zone, sid
from test_browser_thread import PHONE, Stubs, head, open_page, seed

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

#: usage's figure for a cold resume, as its `/api/session` sends it on the context.
RESUME = {"dollars": 3.254, "write": "1h", "model": "claude-model-x", "reason": None}
COST = "cold, about $3.25 to resume"
HOVER = "The context written again at the 1-hour cache-write price of claude-model-x"


def has(name: str) -> bool:
    return any(found.name == name for found in modules.scan())


def usage_answer(resume: dict | None = RESUME) -> dict:
    """usage's `/api/session` answer for the session, its context carrying `resume`."""
    context: dict[str, Any] = {"tokens": 404000, "window": 1000000}
    if resume is not None:
        context["resume"] = resume
    return {"total": {"cost": 4.125}, "context": context}


@pytest.fixture(scope="module", params=["full", "no-usage", "no-cache"])
def shell(request, ui_shells, tmp_path_factory):
    """A full install, one without usage, and one without cache."""
    leave_out = {"full": [], "no-usage": ["usage"], "no-cache": ["cache"]}[request.param]
    made = ui_shells(leave_out=leave_out, **env_of(tmp_path_factory.mktemp(request.param)))
    # Times are shown in the zone the shell's time setting names.
    in_zone(made)
    seed(made.env)
    return made


def opened(shell, ui_times, *, cold: bool, resume: dict | None = RESUME, usage_fails: bool = False):
    """The session's page with no launch running it, in `ui_times`' arrangement, cache's
    clock cold or warm and usage sending `resume` (its read failing with `usage_fails`): the
    page, its head and every address the page asked for."""
    page = ui_times.context(shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    stubs = Stubs(page)
    stubs.usage = None if usage_fails else usage_answer(resume)
    CacheStub(page, [record(sid(1), cold_in=-300 if cold else 20 * 60)])
    panel = open_page(page)
    top = head(panel)
    expect(top.locator('[data-line="resume"]')).to_contain_text("claude --resume")
    return page, top, asked


def full_only(shell) -> None:
    if shell.leave_out or not (has("usage") and has("cache")):
        pytest.skip("needs usage and cache")


def test_a_cold_session_says_what_resuming_costs_beside_resume(shell, ui_contexts, ui_times, ui_width_check):
    full_only(shell)
    page, top, _ = opened(shell, ui_times, cold=True)
    cost = top.locator('[data-line="resume"] [data-line="resume-cost"]')
    expect(cost).to_have_text(COST)
    expect(cost).to_have_attribute("title", HOVER)
    expect(top.locator('[data-line="cache"]')).to_contain_text(re.compile(rf"cold since .*{clock_pattern(ui_times)}"))
    ui_times.check(top)
    ui_width_check(page, width=PHONE)
    expect(cost).to_be_visible()


@pytest.mark.parametrize("case", ["warm", "unpriced", "usage-fails", "no-figure"])
def test_no_cost_shows_while_warm_or_where_usage_gives_no_figure(shell, ui_contexts, ui_times, ui_width_check, case):
    full_only(shell)
    cold = case != "warm"
    resume = ({**RESUME, "dollars": None, "reason": "the model table does not know claude-model-x"}
              if case == "unpriced" else None if case == "no-figure" else RESUME)
    page, top, _ = opened(shell, ui_times, cold=cold, resume=resume, usage_fails=case == "usage-fails")
    said = "cold since" if cold else "warm until"
    expect(top.locator('[data-line="cache"]')).to_contain_text(re.compile(rf"{said} .*{clock_pattern(ui_times)}"))
    ui_times.check(top)
    expect(top.locator('[data-line="resume-cost"]')).to_have_count(0)
    ui_width_check(page, width=PHONE)
    expect(top.locator('[data-line="resume-cost"]')).to_have_count(0)


def test_without_usage_or_cache_the_cost_is_absent_and_unread(shell, ui_contexts, ui_times, ui_width_check):
    if not shell.leave_out:
        pytest.skip("a full install shows the cost")
    gone = shell.leave_out[0]
    page, top, asked = opened(shell, ui_times, cold=True)
    if gone == "cache":
        # usage's cost still stands on the Session line; nothing says the cache is cold.
        expect(top.locator('[data-line="usage"]')).to_contain_text("$4.13")
        expect(top.locator('[data-line="cache"]')).to_have_count(0)
    else:
        expect(top.locator('[data-line="cache"]')).to_contain_text(re.compile(rf"cold since .*{clock_pattern(ui_times)}"))
        expect(top.locator('[data-line="usage"]')).to_have_count(0)
    ui_times.check(top)
    expect(top.locator('[data-line="resume-cost"]')).to_have_count(0)
    ui_width_check(page, width=PHONE)
    expect(top.locator('[data-line="resume-cost"]')).to_have_count(0)
    assert not [url for url in asked if f"/m/{gone}/api/" in url]
