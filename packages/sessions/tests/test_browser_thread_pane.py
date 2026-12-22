"""A session's reading pane, in a browser, through a real shell that starts sessions' real
page server: a busy subagent in the dock, a Background card and the Subagents list each
open the subagent's transcript in the pane, 540 px beside the thread at the desk and the
whole screen with a back link at 390 px, at the subagent's own address, which opens the
parent's page with the pane on it; Escape, the back link and `Close` close it and give the
session's address back. `Questions N` at the right of the head line opens the one answer
place, rounds' answers for each running session that has a question open, grouped by
session; a question that arrives in another session raises a toast whose `Show` opens it.
A small install, with ui and sessions only, opens a subagent in the pane and has no
`Questions`. Each at desk width and at 390 px.

comms' `name-of`, `thread`, `mail-state`, `senders` and `roster`, rounds' `name`, turns'
`sessions`, launcher's `running` and usage's `session` are answered in the browser, and
the shell's push stream is kept from bringing turns' and comms' real topics. rounds' own
blocks are placed from its real page server. The sessions are written with
`moxi_sessions.testing`, timed from the moment the test runs.
"""

from __future__ import annotations

import re
import sys
from typing import Any

import pytest
from moxi import modules
from playwright.sync_api import expect

from test_browser_list import sid
from test_browser_switcher import OTHER, Switch, two_running
from test_browser_thread import DESK, PANEL, PHONE
from test_browser_thread_activity import NAME, bound
from test_browser_thread_live import Around, full_shell, small_shell, subagent, turns_session  # noqa: F401

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

#: The subagent the seeded session started.
AGENT = "a0190b0000000009"
HEADING = f"Subagent {AGENT} of Claude Code session {sid(1)}"


def has(name: str) -> bool:
    return any(found.name == name for found in modules.scan())


def frame(page: Any):
    return page.locator(PANEL).locator("moxi-ui-frame")


def pane(page: Any):
    return page.locator(PANEL).locator('[slot="pane"]')


def side(page: Any):
    """The frame's own pane, which holds the page's."""
    return frame(page).locator("aside.pane")


def opened(page: Any, width: dict = DESK, route: str = f"claude/{sid(1)}"):
    page.set_viewport_size(width)
    page.goto(f"/m/sessions/{route}")
    panel = page.locator(PANEL)
    expect(panel.locator('[data-part="head"] [data-line="crumb"]')).to_have_count(1)
    return panel


def box(locator: Any) -> dict:
    found = locator.bounding_box()
    assert found is not None
    return found


@pytest.mark.skipif(not (has("comms") and has("rounds") and has("turns") and has("launcher")),
                    reason="comms, rounds, turns and launcher are not all installed")
def test_a_busy_subagent_opens_its_transcript_in_the_pane_beside_the_thread(full_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Switch(page)
    two_running(stubs)
    stubs.live[0] = turns_session(sid(1), agents=[subagent(AGENT, "running", "Read the deploy logs"),
                                                  subagent("a2", "running", "Not one sessions lists")])
    panel = opened(page)
    busy = panel.locator('[data-part="dock"] [data-part="busy"] .chip')
    expect(busy).to_have_count(2)
    # Only a subagent sessions lists opens; the other stays words.
    chip = panel.locator('[data-part="busy"] button.chip')
    expect(chip).to_have_count(1)
    expect(panel.locator('[data-part="busy"] span.chip')).to_contain_text("Not one sessions lists")
    expect(frame(page)).not_to_have_attribute("open", "")
    chip.click()

    expect(frame(page)).to_have_attribute("open", "")
    expect(page).to_have_url(re.compile(rf"/m/sessions/claude/{sid(1)}/{AGENT}$"))
    view = pane(page).locator("moxi-sessions-pane")
    expect(view.locator("h2")).to_have_text(HEADING)
    expect(view.locator('section[data-part="window"]')).to_have_attribute("data-state", "up")
    expect(view.locator("li.msg")).to_have_count(2)
    # The pane is 540 px; the thread takes the rest of the page's column, with the picker in
    # the running column's place.
    width = box(side(page))["width"]
    assert abs(width - 540) <= 1, width
    thread = box(panel.locator('[data-part="head"]'))
    assert thread["width"] >= 540, thread
    assert thread["x"] + thread["width"] <= box(side(page))["x"]
    expect(panel.locator('nav[data-part="switcher"]')).to_be_hidden()
    expect(panel.locator('[data-part="picker"]')).to_be_visible()

    # Escape closes it, gives the session's address back and the focus to the chip.
    page.keyboard.press("Escape")
    expect(frame(page)).not_to_have_attribute("open", "")
    expect(pane(page)).to_have_count(0)
    expect(page).to_have_url(re.compile(rf"/m/sessions/claude/{sid(1)}$"))
    expect(chip).to_be_focused()
    expect(panel.locator('nav[data-part="switcher"]')).to_be_visible()

    # A Background card's link opens the same pane.
    head = panel.locator('[data-part="head"]')
    head.get_by_role("button", name=re.compile(r"^Background: ")).click()
    head.locator('.lvrow[data-kind="bg"] moxi-ui-segment[value="shown"]').click()
    card = panel.locator('ol.thread li[data-kind="bg"]').first
    card.locator(".card-head").click()
    card.get_by_role("link", name="Open its transcript").click()
    expect(page).to_have_url(re.compile(rf"/m/sessions/claude/{sid(1)}/{AGENT}$"))
    expect(view.locator("h2")).to_have_text(HEADING)
    view.get_by_role("button", name="Close").click()
    expect(pane(page)).to_have_count(0)
    expect(page).to_have_url(re.compile(rf"/m/sessions/claude/{sid(1)}$"))

    # At 390 px the pane takes the whole screen, with a back link named for the session.
    page.set_viewport_size({"width": PHONE, "height": 844})
    panel.locator('[data-part="busy"] button.chip').click()
    expect(view.locator("h2")).to_have_text(HEADING)
    assert abs(box(side(page))["width"] - box(frame(page))["width"]) <= 1
    expect(panel.locator('[data-part="head"]')).to_be_hidden()
    back = frame(page).locator('[data-part="back"]')
    expect(back).to_have_text(f"‹ {NAME}")
    ui_width_check(page, width=PHONE)
    back.click()
    expect(pane(page)).to_have_count(0)
    expect(panel.locator('[data-part="head"]')).to_be_visible()
    expect(page).to_have_url(re.compile(rf"/m/sessions/claude/{sid(1)}$"))
    ui_times.check(page)


@pytest.mark.skipif(not has("comms"), reason="comms is not installed")
def test_a_subagents_address_opens_its_parents_page_with_the_pane_on_it(full_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Around(page)
    bound(stubs)
    panel = opened(page, route=f"claude/{sid(1)}/{AGENT}")
    # The parent's page, under the name comms bound to it, with the pane open.
    expect(panel.locator('[data-line="name"]')).to_have_text(NAME)
    expect(panel.locator('ol.thread[data-part="records"]')).to_be_visible()
    expect(frame(page)).to_have_attribute("open", "")
    view = pane(page).locator("moxi-sessions-pane")
    expect(view.locator("h2")).to_have_text(HEADING)
    # Its button for the parent closes the pane, since the parent is the page behind it.
    view.get_by_role("button", name="Open the parent session").click()
    expect(pane(page)).to_have_count(0)
    expect(page).to_have_url(re.compile(rf"/m/sessions/claude/{sid(1)}$"))
    # The Subagents list opens it again.
    panel.locator('section[data-part="subagents"]').get_by_role("button", name="Explore").click()
    expect(view.locator("h2")).to_have_text(HEADING)
    expect(page).to_have_url(re.compile(rf"/m/sessions/claude/{sid(1)}/{AGENT}$"))

    opened(page, {"width": PHONE, "height": 844}, f"claude/{sid(1)}/{AGENT}")
    expect(view.locator("h2")).to_have_text(HEADING)
    expect(panel.locator('[data-part="head"]')).to_be_hidden()
    ui_width_check(page, width=PHONE)
    page.keyboard.press("Escape")
    expect(panel.locator('[data-part="head"]')).to_be_visible()
    expect(page).to_have_url(re.compile(rf"/m/sessions/claude/{sid(1)}$"))
    ui_times.check(page)


@pytest.mark.skipif(not all(has(name) for name in ("launcher", "comms", "rounds")),
                    reason="launcher, comms and rounds are not all installed")
def test_questions_opens_the_one_answer_place_grouped_by_session(full_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Switch(page)
    two_running(stubs)
    stubs.questions = {NAME: 1, OTHER: 2}
    panel = opened(page)
    crumb = panel.locator('[data-line="crumb"]')
    button = crumb.get_by_role("button", name="Questions, 3 open")
    expect(button).to_have_text("Questions 3")
    # It stands at the right of the head line, after Refresh.
    assert box(button)["x"] > box(crumb.locator('[data-action="refresh"]'))["x"]
    button.click()

    expect(frame(page)).to_have_attribute("open", "")
    place = pane(page).locator('[data-part="questions"]')
    expect(place.locator("h2")).to_have_text("Questions from every session")
    expect(place.locator('[data-line="questions"]')).to_have_text(
        "3 open. Pick answers, then send each session's together. No session waits on them.")
    groups = place.locator("section.qgroup")
    expect(groups).to_have_count(2)
    # The running group's order: builder-1 acted last.
    expect(groups.nth(0).locator(".nm")).to_have_text("builder-1")
    expect(groups.nth(1).locator(".nm")).to_have_text("kestrel")
    expect(groups.nth(0).get_by_role("link", name="Open its thread")).to_have_count(0)
    expect(groups.nth(0).locator("moxi-rounds-answers")).to_have_attribute("name", NAME)
    expect(groups.nth(1).locator("moxi-rounds-answers")).to_have_attribute("name", OTHER)
    expect(groups.nth(1).locator("moxi-rounds-answers")).to_have_attribute("since", re.compile(r"^\d{4}-\d\d-\d\dT"))
    expect(button).to_have_attribute("aria-expanded", "true")
    # The address stays the session's.
    expect(page).to_have_url(re.compile(rf"/m/sessions/claude/{sid(1)}$"))
    place.get_by_role("button", name="Close").click()
    expect(pane(page)).to_have_count(0)
    expect(button).to_be_focused()

    # A group's link opens that session's thread.
    button.click()
    groups.nth(1).get_by_role("link", name="Open its thread").click()
    expect(page).to_have_url(re.compile(rf"/m/sessions/claude/{sid(2)}$"))
    expect(panel.locator('[data-line="name"]')).to_have_text(OTHER)
    expect(pane(page)).to_have_count(0)

    page.set_viewport_size({"width": PHONE, "height": 844})
    panel.locator('[data-line="crumb"]').get_by_role("button", name="Questions, 3 open").click()
    expect(place.locator("section.qgroup")).to_have_count(2)
    expect(panel.locator('[data-part="head"]')).to_be_hidden()
    ui_width_check(page, width=PHONE)
    ui_times.check(page)


@pytest.mark.skipif(not all(has(name) for name in ("launcher", "comms", "rounds")),
                    reason="launcher, comms and rounds are not all installed")
def test_a_question_arriving_in_another_session_raises_a_toast_whose_show_opens_the_answers(
        full_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Switch(page)
    two_running(stubs)
    stubs.questions = {NAME: 1, OTHER: 1}
    panel = opened(page)
    crumb = panel.locator('[data-line="crumb"]')
    expect(crumb.get_by_role("button", name="Questions, 2 open")).to_be_visible()
    toasts = page.locator("moxi-ui-toasts .toast")
    expect(toasts).to_have_count(0)

    # One more in the other session and one more in this one: only the other's is said.
    stubs.questions = {NAME: 2, OTHER: 2}
    crumb.locator('[data-action="refresh"]').click()
    expect(crumb.get_by_role("button", name="Questions, 4 open")).to_be_visible()
    expect(toasts).to_have_count(1)
    expect(toasts.first).to_contain_text("kestrel asks a question, Q2")
    toasts.first.get_by_role("button", name="Show").click()
    expect(toasts).to_have_count(0)
    expect(pane(page).locator('[data-part="questions"] section.qgroup')).to_have_count(2)
    expect(frame(page)).to_have_attribute("open", "")

    # At 390 px too. The shell's page band settles hidden after its width media query
    # changes; until then its key handler owns Escape.
    page.set_viewport_size({"width": PHONE, "height": 844})
    expect(page.locator("#moxi-pages")).to_be_hidden()
    page.keyboard.press("Escape")
    expect(pane(page)).to_have_count(0)
    stubs.questions = {NAME: 2, OTHER: 3}
    panel.locator('[data-line="crumb"] [data-action="refresh"]').click()
    expect(toasts).to_have_count(1)
    expect(toasts.first).to_contain_text("kestrel asks a question, Q3")
    ui_width_check(page, width=PHONE)
    toasts.first.get_by_role("button", name="Show").click()
    expect(pane(page).locator('[data-part="questions"]')).to_be_visible()
    ui_times.check(page)


def test_a_small_install_opens_a_subagent_in_the_pane_and_has_no_questions(small_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(small_shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    for width in (DESK, {"width": PHONE, "height": 844}):
        panel = opened(page, width)
        expect(panel.locator('[data-action="questions"]')).to_have_count(0)
        panel.locator('section[data-part="subagents"]').get_by_role("button", name="Explore").click()
        view = pane(page).locator("moxi-sessions-pane")
        expect(view.locator("h2")).to_have_text(HEADING)
        expect(page).to_have_url(re.compile(rf"/m/sessions/claude/{sid(1)}/{AGENT}$"))
        if width == DESK:
            assert abs(box(side(page))["width"] - 540) <= 1
        else:
            expect(panel.locator('[data-part="head"]')).to_be_hidden()
            ui_width_check(page, width=PHONE)
        view.get_by_role("button", name="Close").click()
        expect(pane(page)).to_have_count(0)
    others = [url for url in asked if re.search(r"/m/(comms|launcher|usage|cache|rounds|turns)/", url)]
    assert others == []
    ui_times.check(page)
