"""The running sessions beside a session's page, and on the list, in a browser, through a
real shell that starts sessions' real page server: the `Running` column at the left at a
desk's width, launcher's launches in the list's order, each with where it runs, what turns
says is busy, the mail held for its name, its open questions, which never block it, and
launcher's own state; a row opening its session's page; the `Session` picker in the
column's place at 390 px; and the list's running rows with launcher's state and the held
mail, an opened row's `Open` reaching the session's page. A failed read of the launches
draws no column, and a small install, with ui and sessions only, draws none of it and
reads no other module. Each at desk width and at 390 px.

comms' `name-of`, `thread`, `mail-state`, `senders` and `roster`, rounds' `name`, turns'
`sessions`, launcher's `running` and usage's `session` are answered in the browser, and
the shell's push stream is kept from bringing turns' and comms' real topics. launcher's
state component is placed from its real page server. The sessions are written with
`moxi_sessions.testing`, timed from the moment the test runs.
"""

from __future__ import annotations

import re
import sys
import time
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from moxi import modules
from playwright.sync_api import expect

from test_browser_list import sid
from test_browser_thread import DESK, PANEL, PHONE, SMALL, launch
from test_browser_thread_activity import NAME, T
from test_browser_thread_live import Around, full_shell, small_shell, subagent, turns_session  # noqa: F401

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

OTHER = "kestrel@atlas"


def has(name: str) -> bool:
    return any(found.name == name for found in modules.scan())


class Switch(Around):
    """`Around`, with comms' names and roster per session: `names` the name bound to each
    session id now, `held` the mail waiting per name, and rounds' `name` answering
    `questions` open questions for each name. `running_status`, when set, is the status
    launcher's `running` answers with instead."""

    def __init__(self, page: Any) -> None:
        super().__init__(page)
        self.names: dict[str, str] = {}
        self.held: dict[str, int] = {}
        self.questions: dict[str, int] = {}
        self.running_status: int | None = None

    def _name_of(self, route: Any) -> None:
        session = parse_qs(urlparse(route.request.url).query).get("session", [""])[0]
        name = self.names.get(session)
        spans = [{"qualified": name, "from": T["ask"] - 60, "until": None}] if name else []
        self._json(route, {"state": "up", "detail": None, "spans": spans})

    def _roster(self, route: Any) -> None:
        rows = [{"qualified": name, "live": True, "session_id": session} for session, name in self.names.items()]
        waiting = [{"qualified": name, "count": n, "since": time.time() - 60} for name, n in self.held.items()]
        self._json(route, {"state": "up", "detail": None, "rows": rows, "waiting": waiting, "now": time.time(),
                           "today": ""})

    def _name(self, route: Any) -> None:
        name = parse_qs(urlparse(route.request.url).query).get("name", [""])[0]
        self.asked.append(route.request.url)
        questions = [{"holder": "atlas/tooltips", "id": f"Q{n + 1}", "text": "Which page?",
                      "at": "2026-11-08T07:41:00+00:00", "options": []} for n in range(self.questions.get(name, 0))]
        self._json(route, {"name": name, "since": "", "until": None, "state": "up", "detail": None, "rounds": [],
                           "older": 0, "events": [], "questions": questions})

    def _running(self, route: Any) -> None:
        if self.running_status is not None:
            route.fulfill(status=self.running_status, content_type="text/plain", body="down")
            return
        super()._running(route)


def two_running(stubs: Switch) -> None:
    """builder-1 runs the first session, working with a subagent busy, one message held and
    one question open; kestrel the second, idle, in slot 3."""
    now = time.time()
    first = launch(sid(1))
    first["activity"] = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 30)), "by": "agent", "text": "On it."}
    second = {**launch(sid(2)), "request_id": "req-2", "name": "kestrel",
              "where": {"target": "slot", "slot": "3", "project_key": "atlas", "folder": "/work/atlas"},
              "activity": {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 300)), "by": "agent",
                           "text": "Done."}}
    stubs.sessions = [second, first]
    stubs.names = {sid(1): NAME, sid(2): OTHER}
    stubs.spans = [{"qualified": NAME, "from": T["ask"] - 60, "until": None}]
    stubs.held = {NAME: 1}
    stubs.questions = {NAME: 1}
    idle = turns_session(sid(2), agents=[])
    idle["key"] = "claude-b"
    idle["facts"] = {**idle["facts"], "turn_open": False, "turn_started_at": None}
    stubs.live = [turns_session(sid(1), agents=[subagent("a1", "running", "Read the logs")]), idle]


def switcher(page: Any):
    return page.locator(PANEL).locator('nav[data-part="switcher"]')


def open_session(page: Any, session: str, width: dict = DESK):
    page.set_viewport_size(width)
    page.goto(f"/m/sessions/claude/{session}")
    panel = page.locator(PANEL)
    expect(panel.locator('section[data-part="window"]')).to_have_attribute("data-state", "up")
    return panel


@pytest.mark.skipif(not all(has(name) for name in ("launcher", "comms", "rounds", "turns")),
                    reason="launcher, comms, rounds and turns are not all installed")
def test_the_running_column_lists_each_launch_with_its_facts_and_opens_its_page(full_shell, ui_contexts, ui_times,
                                                                                ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Switch(page)
    two_running(stubs)
    panel = open_session(page, sid(1))
    nav = switcher(page)
    expect(nav).to_be_visible()
    expect(nav.locator("h2")).to_have_text("Running")
    rows = nav.locator("li")
    expect(rows).to_have_count(2)
    first, second = rows.nth(0), rows.nth(1)
    expect(first.locator(".nm")).to_have_text("builder-1 slot 2 · atlas")
    expect(first.locator('[data-line="busy"]')).to_have_text("working · 1 subagent busy · 1 held")
    expect(first.locator('[data-line="questions"]')).to_have_text("1 question · not blocking")
    expect(first.locator("a")).to_have_attribute("aria-current", "page")
    expect(second.locator(".nm")).to_have_text("kestrel slot 3 · atlas")
    expect(second.locator('[data-line="busy"]')).to_have_text("idle")
    expect(second.locator('[data-line="questions"]')).to_have_count(0)
    expect(second.locator("a")).not_to_have_attribute("aria-current", "page")
    # launcher's own state of each launch, placed in its row.
    expect(nav.locator('[data-part="row-state"] moxi-launcher-state')).to_have_count(2)
    expect(nav.get_by_role("link", name="Live sessions")).to_have_attribute("href", "/m/turns/")
    # The column sits at the left of the thread; the picker is not drawn at this width.
    left = nav.bounding_box()
    head = panel.locator('[data-part="head"]').bounding_box()
    assert left is not None and head is not None and left["x"] + left["width"] <= head["x"]
    expect(panel.locator('[data-part="picker"]')).to_be_hidden()
    # Each name and question is read for the session that holds it now.
    asked = [parse_qs(urlparse(url).query).get("name", [""])[0] for url in stubs.asked if "/rounds/api/name" in url]
    assert {NAME, OTHER} <= set(asked)

    second.get_by_role("link").click()
    expect(page).to_have_url(re.compile(rf"/m/sessions/claude/{sid(2)}$"))
    expect(panel.locator('[data-line="name"]')).to_have_text(OTHER)
    expect(switcher(page).locator("li").nth(1).locator("a")).to_have_attribute("aria-current", "page")
    expect(switcher(page).locator("li").nth(0).locator("a")).not_to_have_attribute("aria-current", "page")

    # At 390 px the picker stands in the column's place and opens the picked session.
    page.set_viewport_size({"width": PHONE, "height": 844})
    expect(switcher(page)).to_be_hidden()
    picker = panel.locator('[data-part="picker"]')
    expect(picker).to_be_visible()
    picker.get_by_text("Session: kestrel · slot 3 · atlas", exact=True).press("Enter")
    choices = picker.get_by_role("link")
    expect(choices).to_have_text(["builder-1 · slot 2 · atlas · question", "kestrel · slot 3 · atlas"])
    expect(choices.nth(1)).to_have_attribute("aria-current", "page")
    choices.first.press("Enter")
    expect(page).to_have_url(re.compile(rf"/m/sessions/claude/{sid(1)}$"))
    expect(choices.first).to_be_hidden()
    ui_width_check(page, width=PHONE)
    ui_times.check(page)


@pytest.mark.skipif(not has("launcher"), reason="launcher is not installed")
def test_a_session_no_launch_runs_keeps_its_own_name_in_the_picker_and_a_failed_read_draws_none(
        full_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Switch(page)
    stubs.sessions = [{**launch(sid(2)), "name": "kestrel"}]
    panel = open_session(page, sid(1), {"width": PHONE, "height": 844})
    picker = panel.locator('[data-part="picker"]')
    trigger = picker.locator("summary")
    expect(trigger).not_to_contain_text("kestrel")
    trigger.click()
    choices = picker.get_by_role("link")
    expect(choices).to_have_text(["kestrel · slot 2 · atlas"])
    expect(choices.first).not_to_have_attribute("aria-current", "page")
    trigger.press("Escape")
    ui_width_check(page, width=PHONE)
    page.set_viewport_size(DESK)
    expect(switcher(page).locator("li")).to_have_count(1)
    expect(switcher(page).locator("a[aria-current]")).to_have_count(0)

    stubs.running_status = 500
    panel.locator('[data-action="refresh"]').click()
    expect(switcher(page)).to_have_count(0)
    expect(panel.locator('[data-part="picker"]')).to_have_count(0)
    expect(panel.locator('section[data-part="window"]')).to_have_attribute("data-state", "up")
    ui_times.check(page)


@pytest.mark.skipif(not all(has(name) for name in ("launcher", "comms")), reason="launcher and comms are not installed")
def test_the_lists_running_rows_show_launchers_state_and_the_held_mail(full_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Switch(page)
    two_running(stubs)
    for width in (DESK, {"width": PHONE, "height": 844}):
        page.set_viewport_size(width)
        page.goto("/m/sessions/")
        group = page.locator(PANEL).locator('[data-group="running"]')
        expect(group.locator("moxi-ui-row")).to_have_count(2)
        builder = group.locator(f'moxi-ui-row[data-key="claude/{sid(1)}"]')
        kestrel = group.locator(f'moxi-ui-row[data-key="claude/{sid(2)}"]')
        expect(builder).to_have_attribute("note", "1 held")
        expect(kestrel).not_to_have_attribute("note", re.compile(".*"))
        expect(group.locator('[data-part="state"] moxi-launcher-state')).to_have_count(2)
        if width == DESK:
            builder.get_by_role("button", name=re.compile("^Open ")).click()
            link = builder.get_by_role("link", name="Open", exact=True)
            expect(link).to_have_attribute("href", f"/m/sessions/claude/{sid(1)}")
            link.click()
            expect(page).to_have_url(re.compile(rf"/m/sessions/claude/{sid(1)}$"))
            expect(switcher(page)).to_be_visible()
        else:
            ui_width_check(page, width=PHONE)
    ui_times.check(page)


def test_a_small_install_draws_no_running_column_and_reads_no_other_module(small_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(small_shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    for width in (DESK, {"width": PHONE, "height": 844}):
        panel = open_session(page, sid(1), width)
        expect(panel.locator('[data-part="head"]')).to_be_visible()
        expect(switcher(page)).to_have_count(0)
        expect(panel.locator('[data-part="picker"]')).to_have_count(0)
        assert page.locator(PANEL).locator("moxi-sessions-thread").evaluate("el => el.hasAttribute('data-switch')") is False
    page.goto("/m/sessions/")
    expect(page.locator(PANEL).locator('[data-part="groups"]')).to_be_visible()
    expect(page.locator(PANEL).locator('[data-group="running"]')).to_have_count(0)
    ui_width_check(page, width=PHONE)
    others = ("comms", "launcher", "rounds", "turns", "usage", "cache")
    assert not [url for url in asked if any(f"/m/{one}/" in url for one in others)]
    ui_times.check(page)
