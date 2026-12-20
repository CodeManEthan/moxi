"""One session's page, in a browser, through a real shell that starts sessions' real page
server: the head names the session by the name comms bound to it, else by the list's
name; it says where the session runs, what it runs on and how many prompts a person typed
in it (left out where sessions counts none), with launcher's model, effort, where and
cache fact for a running launch and launcher's own state beside the name;
usage's cost and context; `Resume` only for a session no launch runs; a read that fails
leaves out only its own fact; and a small install, with ui and sessions only, reads no
other module and draws none of their facts. Each at desk width and at 390 px.

comms' `name-of`, launcher's `running` and usage's `session` are answered in the browser,
so each test sets what it needs; launcher's topic `running` is kept from replacing the
answer. Every other route is the page servers' own. The sessions are written with
`moxi_sessions.testing` and timed from the moment the test runs.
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

from test_browser_list import clock_pattern, env_of, in_zone, sid
from test_browser_running import running_topic
from test_browser_transcript import named

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

PANEL = "#moxi-panel > moxi-sessions-page"
#: The modules a small install holds beside the core.
SMALL = ("sessions", "ui")
#: A time as the page words one today: the hour and minute in the browser's locale.
T = r"\d{1,2}:\d\d(?: [AP]M)?"
DESK = {"width": 1280, "height": 900}
PHONE = 390
OTHERS = ("comms", "launcher", "usage", "cache", "rounds", "turns")


def has(name: str) -> bool:
    return any(found.name == name for found in modules.scan())


def iso_in(seconds: float) -> str:
    return datetime.fromtimestamp(time.time() + seconds, timezone.utc).isoformat()


def launch(session_id: str) -> dict:
    """A launch running `session_id` in slot 2 of atlas, warm for 20 minutes."""
    return {
        "request_id": "req-1", "harness": "claude", "session_id": session_id, "name": "builder-1",
        "identity": None, "where": {"target": "slot", "slot": "2", "project_key": "atlas", "folder": "/work/atlas"},
        "started_at": iso_in(-600), "model": "claude-model-y", "effort": "high",
        "cache": {"state": "warm", "until": iso_in(1200), "estimated": False},
        "waits": None, "covered": False, "coverable": None, "activity": None,
    }


class Stubs:
    """comms' `name-of`, launcher's `running` and usage's `session`, answered in the
    browser: `spans` what `name-of` lists (or `name_status`, a status it answers with
    instead), `sessions` what `running` lists, `usage` usage's answer (None: its route
    fails)."""

    def __init__(self, page: Any) -> None:
        self.spans: list[dict] = []
        self.name_status: int | None = None
        self.sessions: list[dict] = []
        self.usage: dict | None = None
        page.add_init_script(running_topic(None))
        page.route("**/m/comms/api/name-of?*", self._name_of)
        page.route("**/m/launcher/api/running", self._running)
        page.route("**/m/usage/api/session?*", self._usage)

    def _json(self, route: Any, body: dict) -> None:
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    def _name_of(self, route: Any) -> None:
        if self.name_status is not None:
            route.fulfill(status=self.name_status, content_type="text/plain", body="down")
            return
        self._json(route, {"state": "up", "detail": None, "spans": self.spans})

    def _running(self, route: Any) -> None:
        self._json(route, {"state": "up", "detail": None, "count": len(self.sessions), "sessions": self.sessions})

    def _usage(self, route: Any) -> None:
        if self.usage is None:
            route.fulfill(status=500, content_type="text/plain", body="down")
            return
        self._json(route, self.usage)


def seed(env: dict[str, str]) -> None:
    named(Path(env["CLAUDE_CONFIG_DIR"]) / "projects", env["HOME"], time.time() - 300)


@pytest.fixture(scope="module")
def full_shell(ui_shells, tmp_path_factory):
    shell = ui_shells(**env_of(tmp_path_factory.mktemp("full")))
    # Times are shown in the zone the shell's time setting names.
    in_zone(shell)
    seed(shell.env)
    return shell


@pytest.fixture(scope="module")
def small_shell(ui_shells, tmp_path_factory):
    shell = ui_shells(leave_out=[found.name for found in modules.scan() if found.name not in SMALL],
                      **env_of(tmp_path_factory.mktemp("small")))
    seed(shell.env)
    return shell


def open_page(page: Any, width: dict = DESK):
    page.set_viewport_size(width)
    page.goto(f"/m/sessions/claude/{sid(1)}")
    panel = page.locator(PANEL)
    expect(panel.locator('section[data-part="window"]')).to_have_attribute("data-state", "up")
    return panel


def head(panel):
    return panel.locator('[data-part="head"]')


def at_phone(page: Any, ui_width_check) -> None:
    ui_width_check(page, width=PHONE)


@pytest.mark.skipif(not (has("comms") and has("launcher")), reason="comms and launcher are not installed")
def test_a_running_bound_session_heads_with_its_name_where_and_launch(full_shell, ui_contexts, ui_times,
                                                                      ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    clock = clock_pattern(ui_times)
    stubs = Stubs(page)
    stubs.spans = [{"qualified": "builder-1@atlas", "from": time.time() - 600, "until": None},
                   {"qualified": "atlas-lead@atlas", "from": time.time() - 900, "until": time.time() - 600}]
    stubs.sessions = [launch(sid(1))]
    stubs.usage = {"total": {"cost": 4.125}, "context": {"tokens": 61200, "window": 200000}}
    panel = open_page(page)
    top = head(panel)
    expect(top.locator('[data-line="name"]')).to_have_text("builder-1@atlas")
    expect(top.locator('[data-line="where"]')).to_have_text("slot 2 · atlas")
    expect(top.locator('[data-line="session"]')).to_have_text(
        re.compile(rf"^claude · claude-model-y · effort high · started (?:today|yesterday) {clock} · 7 prompts$"))
    if has("usage"):
        expect(top.locator('[data-line="usage"]')).to_have_text(" · $4.13 · context 61,200 of 200,000 tokens")
    expect(top.locator('[data-line="cache"]')).to_have_text(re.compile(rf"^warm until (?:tomorrow )?{clock}$"))
    ui_times.check(top)
    expect(top.locator('[data-part="state"] moxi-launcher-state')).to_have_count(1)
    # A launch runs it, so there is nothing to resume.
    expect(top.locator('[data-line="resume"]')).to_have_count(0)
    expect(top.get_by_role("button", name="Copy id")).to_be_visible()
    at_phone(page, ui_width_check)
    expect(top.locator('[data-line="name"]')).to_have_text("builder-1@atlas")
    expect(top.locator('[data-line="session"]')).to_contain_text(" · 7 prompts")


@pytest.mark.skipif(not has("comms"), reason="comms is not installed")
def test_a_session_comms_never_bound_keeps_the_lists_name_and_offers_resume(full_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    Stubs(page)
    panel = open_page(page)
    top = head(panel)
    expect(top.locator('[data-line="name"]')).to_have_text("fix-tooltips")
    expect(top.locator('[data-line="where"]')).to_have_text("proj-a")
    expect(top.locator('[data-line="session"]')).to_have_text(
        re.compile(rf"^claude · claude-model-x · started (?:today|yesterday) {T} · 7 prompts$"))
    # usage's read failed, so its fact is left out, with no gap and no word.
    expect(top.locator('[data-line="usage"]')).to_have_count(0)
    expect(top.locator('[data-line="resume"]')).to_contain_text("claude --resume")
    expect(top.locator('[data-part="state"] > *')).to_have_count(0)
    at_phone(page, ui_width_check)
    expect(top.locator('[data-line="session"]')).to_contain_text(" · 7 prompts")
    ui_times.check(page)


def test_a_session_with_no_count_of_prompts_leaves_the_count_out(full_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    Stubs(page)

    def no_count(route: Any) -> None:
        answer = route.fetch()
        body = answer.json()
        body["prompts"] = None
        route.fulfill(response=answer, body=json.dumps(body))

    page.route("**/m/sessions/api/session?*", no_count)
    panel = open_page(page)
    top = head(panel)
    expect(top.locator('[data-line="session"]')).to_have_text(
        re.compile(rf"^claude · claude-model-x · started (?:today|yesterday) {T}$"))
    at_phone(page, ui_width_check)
    expect(top.locator('[data-line="session"]')).not_to_contain_text("prompt")
    ui_times.check(page)


@pytest.mark.skipif(not has("comms"), reason="comms is not installed")
def test_a_failed_name_read_drops_only_the_name(full_shell, ui_contexts, ui_times):
    page = ui_times.context(full_shell).pages[0]
    stubs = Stubs(page)
    stubs.name_status = 500
    panel = open_page(page)
    expect(head(panel).locator('[data-line="name"]')).to_have_text("fix-tooltips")
    expect(head(panel).locator('[data-line="session"]')).to_be_visible()
    expect(panel.locator('li.msg[data-role="user"]')).to_have_count(5)
    ui_times.check(page)


def test_a_small_install_reads_no_other_module_and_draws_none_of_their_facts(small_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(small_shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    panel = open_page(page)
    top = head(panel)
    expect(top.locator('[data-line="name"]')).to_have_text("fix-tooltips")
    expect(top.locator('[data-line="session"]')).to_have_text(
        re.compile(rf"^claude · claude-model-x · started (?:today|yesterday) {T} · 7 prompts$"))
    expect(top.locator('[data-line="usage"]')).to_have_count(0)
    expect(top.locator('[data-line="cache"]')).to_have_count(0)
    expect(top.locator('[data-part="state"] > *')).to_have_count(0)
    expect(top.locator('[data-line="resume"]')).to_be_visible()
    expect(top.locator('[data-line="resume-cost"]')).to_have_count(0)
    at_phone(page, ui_width_check)
    expect(top.locator('[data-line="session"]')).to_contain_text(" · 7 prompts")
    assert not [url for url in asked if any(f"/m/{name}/api/" in url for name in OTHERS)]
    ui_times.check(page)
