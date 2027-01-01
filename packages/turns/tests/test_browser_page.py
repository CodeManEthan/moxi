"""turns' panel in a browser, through a real shell that starts turns' real page server, on
the full install and on the small one: the contract check, the 360 px width check, and
the panel's questions: which sessions are running, by folder and start time; which is
idle and which working, each since when; the planner's busy subagent on its row, with both
its agents in the opened row; a session in trouble and one whose live part did not read,
both problems that keep their state, with the groups in their order, and one that did not
answer in time, with that reason; a draft not sent, an empty box and a box not read; the
name typed in Claude Code first, and a session found idle since its last turn's end; and
the reach line, which asks for the install and then, in the same page, says the sessions
show. Then a launch from launcher naming its row and where it runs.

The shells, the stand-in `claude` and the helpers are `panel_kit`'s.
"""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import expect

from moxi_turns import claude_leg as leg
from moxi_turns.results import Agent
from panel_kit import (MARKS, TEST_S, address, cell, chevron, claude_ask, claude_asker, copied, count, full, group,
                       harness, key_of, keys, launch, line, on, open_panel, own_panel, row, rows, shown, small,
                       started, time_pattern)

pytestmark = MARKS

__all__ = ["full", "own_panel", "small"]

SID = "aaaaaaaa-1111-4111-8111-111111111111"
SID2 = "bbbbbbbb-2222-4222-8222-222222222222"
SID3 = "cccccccc-3333-4333-8333-333333333333"
SID4 = "eeeeeeee-5555-4555-8555-555555555555"
SID5 = "ffffffff-6666-4666-8666-666666666666"
#: The reach line for `start` with launcher left out.
START_SMALL = ("Interactive Claude Code sessions show here from their start. Codex, OpenCode and Pi "
               "sessions started by hand don't.")


@pytest.fixture(params=["full", "small"])
def panel(request, full, small, turns_env, monkeypatch):
    """Each install's shell in turn, with this process's turns runtime root set to it.
    Both shells are the module's, started before the test's own fence."""
    return on(full if request.param == "full" else small, monkeypatch)


@pytest.fixture
def full_panel(full, turns_env, monkeypatch):
    return on(full, monkeypatch)


def day_word(times, at: float) -> str:
    """The pattern of the day's word before a time the page gives as `since`, for a
    moment seeded at `at` (epoch seconds) or just after it: none, or `yesterday ` too when
    midnight in `times`' zone comes within the test's bound after `at`, so that the page
    may be drawn on the next day."""
    zone = ZoneInfo(times.zone)
    days = {datetime.fromtimestamp(t, zone).date() for t in (at, at + TEST_S)}
    return "(?:yesterday )?" if len(days) > 1 else ""


# --- the contract and the phone's width -------------------------------------------------------

def test_the_page_keeps_the_contract(full_panel, make_endpoint, ui_contexts, ui_times, ui_component_check):
    ep, _ = make_endpoint(harness(), session_id=SID)
    full_panel.listed({key_of(ep)})
    page = ui_times.context(full_panel.shell).pages[0]
    # With launcher installed the page reads launcher's running launches.
    check = ui_component_check(page, "turns", "page", allow=("launcher",), keep=True)
    assert check.element == "moxi-turns-page"
    assert any("/m/turns/api/sessions" in url for url in check.requests), check.requests
    expect(rows(check.locator)).to_have_count(1)
    ui_times.check(check.locator)


def test_the_page_fits_a_phone(full_panel, make_endpoint, ui_contexts, ui_times, ui_width_check):
    long = "a-very-long-description-with-no-spaces-" * 6
    deep = harness("/srv/" + "deep/" * 40 + "project", trouble="t" * 200,
                   entries=[Agent("a" * 80, "subagent", "running", final=False, description=long)])
    one, _ = make_endpoint(deep, session_id="b" * 120)
    two, _ = make_endpoint(harness(), session_id=SID)
    full_panel.listed({key_of(one), key_of(two)})
    page = ui_times.context(full_panel.shell).pages[0]
    ui_width_check(page, module="turns")
    root = page.locator("#moxi-panel > moxi-turns-page")
    expect(rows(root)).to_have_count(2)
    ui_width_check(page)
    ui_times.check(root)


# --- which sessions are running, by folder and start time -------------------------------------

def test_which_sessions_are_running_named_by_cwd_and_start_time(panel, make_endpoint, ui_contexts, ui_times):
    older, _ = make_endpoint(harness("/srv/work/parser"), session_id=SID)
    newer, _ = make_endpoint(harness("/srv/work/kestrel-web/"), session_id=SID2)
    data = panel.listed({key_of(older), key_of(newer)}, reach="start")
    # The page server read the reach through the stand-in, never a real `claude`.
    assert "plugin list --json" in panel.stub.calls()
    assert data["reach"]["claude"] == "start"
    page, root = open_panel(panel, ui_contexts, times=ui_times, launches=None if panel.is_small else [])
    expect(root.locator("div[data-state]")).to_have_attribute("data-state", "up")
    expect(count(root, "idle")).to_have_text("2")
    expect(root.locator('[data-line="summary"]')).to_have_text("2 idle")
    # No since-time for either: the newest start first.
    expect(rows(root)).to_have_count(2)
    assert keys(root) == [key_of(newer), key_of(older)]
    # Each start in the shell's zone and clock, not the browser's.
    start = {entry["key"]: entry["started"] for entry in data["sessions"]}
    expect(row(root, key_of(newer))).to_have_attribute(
        "name", started("kestrel-web", ui_times, start[key_of(newer)]))
    expect(row(root, key_of(older))).to_have_attribute(
        "name", started("parser", ui_times, start[key_of(older)]))
    for ep in (older, newer):
        expect(cell(row(root, key_of(ep)), "where")).to_have_text("")
        expect(chevron(row(root, key_of(ep)))).to_have_attribute("aria-label", re.compile(r"^Open "))
    expect(root.locator('[data-part="header"] [data-action="settings"]')).to_have_text("Settings › turns")
    reach = root.locator('[data-part="foot"] [data-line="reach"]')
    if panel.is_small:
        expect(reach).to_have_text(START_SMALL)
    else:
        expect(reach).to_contain_text("Interactive Claude Code sessions show here from their start, "
                                      "and ")
    expect(reach.locator("button")).to_have_count(0)
    ui_times.check(root)


# --- which is idle and since when, which is working and since when ----------------------------

def test_which_is_idle_and_which_working_each_since_when(panel, make_endpoint, ui_contexts, ui_times):
    t = time_pattern(ui_times.clock)
    found, _ = make_endpoint(harness("/srv/work/found-idle"), session_id=SID)
    moving, fake = make_endpoint(harness("/srv/work/moving"), session_id=SID2)
    panel.listed({key_of(found), key_of(moving)})
    page, root = open_panel(panel, ui_contexts, times=ui_times, launches=None if panel.is_small else [])
    expect(count(root, "idle")).to_have_text("2")
    # Found idle, with no turn seen to end and no ready: no since-time to give.
    for ep in (found, moving):
        expect(cell(row(root, key_of(ep)), "state")).to_have_text("idle")
        expect(row(root, key_of(ep)).locator("moxi-ui-mark")).to_have_attribute("state", "idle")

    day = day_word(ui_times, time.time())
    fake.start_turn()
    working = group(root, "working")
    expect(count(root, "working")).to_have_text("1")
    moving_row = working.locator(f'moxi-ui-row[data-key="{key_of(moving)}"]')
    expect(cell(moving_row, "state")).to_have_text(re.compile(rf"^working since {day}{t}$"))
    expect(moving_row.locator("moxi-ui-mark")).to_have_attribute("state", "running")
    expect(count(root, "idle")).to_have_text("1")
    expect(root.locator('[data-line="summary"]')).to_have_text("1 idle · 1 working")
    ui_times.check(root)

    day = day_word(ui_times, time.time())
    fake.end_turn()
    expect(working).to_have_count(0)
    expect(count(root, "idle")).to_have_text("2")
    # The turn ended while the panel was open: idle since it ended, and first, as the
    # latest change.
    expect(cell(row(root, key_of(moving)), "state")).to_have_text(re.compile(rf"^idle since {day}{t}$"))
    expect(cell(row(root, key_of(found)), "state")).to_have_text("idle")
    assert keys(root) == [key_of(moving), key_of(found)]
    chevron(row(root, key_of(moving))).click()
    expect(line(root.locator('[data-part="opened"]'), "now")).to_have_text(
        re.compile(rf"^idle since {day}{t} · turn 1$"))
    ui_times.check(root)


# --- the planner's busy subagent, and both its agents opened ----------------------------------

def test_the_planners_busy_subagent_is_its_news_and_both_agents_in_the_opened_row(
        panel, make_endpoint, ui_contexts, ui_times):
    agents = [Agent("a1", "subagent", "running", final=False, description="Check the plan"),
              Agent("a2", "subagent", "done", final=True, description="Read the tests")]
    planner, _ = make_endpoint(harness("/srv/work/planner", name="claude", entries=agents),
                               session_id=SID3)
    quiet, _ = make_endpoint(harness("/srv/work/quiet"), session_id=SID)
    data = panel.listed({key_of(planner), key_of(quiet)})
    page, root = open_panel(panel, ui_contexts, times=ui_times, launches=None if panel.is_small else [])
    busy = row(root, key_of(planner))
    expect(cell(busy, "news")).to_have_text("1 subagent busy")
    # The agent's own description, its free text, is not on the closed row.
    expect(busy).not_to_contain_text("Check the plan")
    expect(cell(busy, "harness")).to_have_text("Claude Code")
    expect(cell(row(root, key_of(quiet)), "news")).to_have_text("")

    chevron(busy).click()
    expect(chevron(busy)).to_have_attribute("aria-expanded", "true")
    expect(chevron(busy)).to_have_attribute("aria-label", re.compile(r"^Close "))
    opened = busy.locator('[data-part="opened"]')
    entries = opened.locator("[data-agent]")
    expect(entries).to_have_count(2)
    expect(entries).to_have_text(["Check the plan · subagent · running",
                                  "Read the tests · subagent · done"])
    expect(entries.nth(0).locator("[data-busy]")).to_have_attribute("data-busy", "true")
    expect(entries.nth(1).locator("[data-busy]")).to_have_attribute("data-busy", "false")
    expect(opened.locator('[data-line="not-known"]')).to_have_count(0)
    expect(opened.locator('[data-line="prompt-box"] .k')).to_have_text("Prompt box")
    expect(line(opened, "prompt-box")).to_have_text("empty")
    # The start in the shell's zone and clock, not the browser's.
    start = next(entry["started"] for entry in data["sessions"] if entry["key"] == key_of(planner))
    expect(line(opened, "session")).to_have_text(re.compile(
        rf"^Claude Code · started (?:today|yesterday) {re.escape(shown(start, ui_times))} · /srv/work/planner$"))
    ui_times.check(root)
    expect(line(opened, "details")).to_have_text(re.compile(r"^pid \d+ · turns \S+$"))
    # The other row has no box and no agent: no prompt box line and no agents line when it
    # opens.
    chevron(row(root, key_of(quiet))).click()
    expect(busy.locator('[data-part="opened"]')).to_have_count(0)
    expect(row(root, key_of(quiet)).locator('[data-line="session"]')).to_have_count(1)
    expect(row(root, key_of(quiet)).locator('[data-line="prompt-box"]')).to_have_count(0)
    expect(row(root, key_of(quiet)).locator('[data-line="agents"]')).to_have_count(0)


# --- what is wrong, and what it still holds ---------------------------------------------------

def test_a_trouble_row_and_an_unread_one_are_problems_that_keep_their_state(
        panel, make_endpoint, ui_contexts, ui_times):
    linked, linked_fake = make_endpoint(
        harness("/srv/work/linked", trouble="the host is loading the thread"), session_id=SID)
    # The live part throws, and the agent list the session gives is not whole.
    unread, _ = make_endpoint(harness("/srv/work/unread", name="claude", live_fails=True,
                                      agents_complete=False), session_id=SID2)
    well, _ = make_endpoint(harness("/srv/work/well"), session_id=SID3)
    busy, busy_fake = make_endpoint(harness("/srv/work/busy"), session_id=SID4)
    panel.listed({key_of(linked), key_of(unread), key_of(well), key_of(busy)})
    day = day_word(ui_times, time.time())
    linked_fake.start_turn()
    busy_fake.start_turn()
    page, root = open_panel(panel, ui_contexts, times=ui_times, launches=None if panel.is_small else [])
    problems = group(root, "problem")
    expect(count(root, "problem")).to_have_text("2")
    expect(problems.locator("moxi-ui-row")).to_have_count(2)
    expect(count(root, "idle")).to_have_text("1")
    expect(count(root, "working")).to_have_text("1")
    expect(root.locator('[data-line="summary"]')).to_have_text("2 problems · 1 idle · 1 working")
    # Problems first, then idle, then working.
    assert root.locator(".grp").evaluate_all("(gs) => gs.map((g) => g.dataset.group)") == [
        "problem", "idle", "working"]
    trouble = row(root, key_of(linked))
    expect(trouble).to_have_attribute("note", "Its link to Moxi has trouble · the host is loading the thread")
    # A problem row keeps its state, with the failed mark.
    expect(cell(trouble, "state")).to_have_text(
        re.compile(rf"^working since {day}{time_pattern(ui_times.clock)}$"))
    expect(trouble.locator("moxi-ui-mark")).to_have_attribute("state", "failed")
    unread_row = row(root, key_of(unread))
    expect(unread_row).to_have_attribute(
        "note", "Moxi can't read its live state · the session gave no answer Moxi could use")
    expect(cell(unread_row, "state")).to_have_text("idle")
    # The box was not read either: no draft is told, so it has no news.
    expect(cell(unread_row, "news")).to_have_text("")

    chevron(unread_row).click()
    opened = unread_row.locator('[data-part="opened"]')
    expect(line(opened, "now")).to_have_text("idle")
    expect(opened.locator('[data-line="not-known"]')).to_have_text(
        "not known · the list could not be read whole, so some may still run")
    expect(line(opened, "prompt-box")).to_have_text(
        "not known · it could not be read, so it may hold a draft")
    # With its seconds, and its day before it past midnight.
    expect(line(opened, "details")).to_have_text(re.compile(
        rf" · can't read since (?:yesterday )?{time_pattern(ui_times.clock, seconds=True)}$"))
    ui_times.check(root)


def test_a_session_with_an_open_interaction_waits_between_problem_and_idle(
        panel, make_endpoint, ui_contexts, ui_times):
    trouble, _ = make_endpoint(harness("/srv/work/trouble", trouble="the host is loading"),
                               session_id=SID)
    waiting, _ = make_endpoint(waiting_harness("/srv/work/waiting"), session_id=SID2)
    waiting.interaction_opened({
        "interaction": "i1", "session_id": SID2, "kind": "permission",
        "title": "Run a command", "detail": {}, "turn_id": None,
        "opened_at": 1.0, "closed_at": None, "how": None, "by": None,
        "options": ALLOW_ONCE})
    idle, _ = make_endpoint(harness("/srv/work/idle"), session_id=SID3)
    data = panel.listed({key_of(trouble), key_of(waiting), key_of(idle)})
    listed = {entry["key"]: entry for entry in data["sessions"]}
    assert listed[key_of(waiting)]["facts"]["interactions"] == 1
    _, root = open_panel(panel, ui_contexts, times=ui_times,
                         launches=None if panel.is_small else [])
    expect(root.locator(".grp")).to_have_count(3)
    assert root.locator(".grp").evaluate_all(
        "(gs) => gs.map((g) => g.dataset.group)") == ["problem", "waiting", "idle"]
    expect(count(root, "waiting")).to_have_text("1")
    expect(root.locator('[data-line="summary"]')).to_have_text("1 problem · 1 waiting · 1 idle")
    waits = row(root, key_of(waiting))
    expect(waits).to_have_count(1)
    # The amber diamond, and its words at 600.
    expect(waits.locator("moxi-ui-mark")).to_have_attribute("state", "yours")
    # Its time is the request's own, and its news leads with what it asks.
    expect(cell(waits, "state")).to_have_text(re.compile(r"^waiting since .+$"))
    expect(cell(waits, "state").locator(".moxi-need")).to_have_css("font-weight", "600")
    expect(cell(waits, "news")).to_have_text("asks: Run a command")


def test_a_session_that_does_not_answer_in_time_says_so(panel, make_endpoint, ui_contexts, ui_times):
    # The live part answers a second late, past its bound.
    late, _ = make_endpoint(harness("/srv/work/late", name="claude", live_delay_s=1.0,
                                    live_wait_s=0.2), session_id=SID)
    panel.listed({key_of(late)})
    _, root = open_panel(panel, ui_contexts, times=ui_times, launches=None if panel.is_small else [])
    late_row = row(root, key_of(late))
    expect(late_row).to_have_attribute("note", "Moxi can't read its live state · the session did not answer in time")
    expect(count(root, "problem")).to_have_text("1")
    expect(late_row).to_have_attribute("name", started("late", ui_times))
    ui_times.check(root)


# --- the prompt box: a draft, an empty box, a box not read ------------------------------------

def test_a_draft_not_sent_is_news_and_a_box_not_read_is_not(panel, make_endpoint, ui_contexts, ui_times):
    drafted, _ = make_endpoint(harness("/srv/work/drafted", name="claude", draft=True),
                               session_id=SID)
    # The box read throws while the agent list reads: the box is not known.
    unread, _ = make_endpoint(harness("/srv/work/unread-box", name="claude", box_fails=True),
                              session_id=SID2)
    empty, _ = make_endpoint(harness("/srv/work/empty-box", name="claude"), session_id=SID3)
    data = panel.listed({key_of(drafted), key_of(unread), key_of(empty)})
    drafts = {entry["key"]: entry["facts"]["draft"] for entry in data["sessions"]}
    assert drafts == {key_of(drafted): True, key_of(unread): None, key_of(empty): False}
    _, root = open_panel(panel, ui_contexts, times=ui_times, launches=None if panel.is_small else [])
    expect(count(root, "idle")).to_have_text("3")
    expect(cell(row(root, key_of(drafted)), "news")).to_have_text("draft not sent")
    # Neither a box not read nor an empty one is news.
    for ep in (unread, empty):
        expect(cell(row(root, key_of(ep)), "news")).to_have_text("")
    ui_times.check(root)
    boxes = {drafted: "draft not sent",
             unread: "not known · it could not be read, so it may hold a draft",
             empty: "empty"}
    for ep, said in boxes.items():
        chevron(row(root, key_of(ep))).click()
        expect(line(row(root, key_of(ep)).locator('[data-part="opened"]'), "prompt-box")).to_have_text(said)


# --- the name typed in the harness, and the end of a turn the page did not see ---------------

@pytest.fixture
def records(panel):
    """`records(pid, session_id, name, source=...)`: Claude Code's record of process `pid`
    in the shell's Claude Code folder (`Panel.name_session`), removed when the test ends,
    since the module's shells outlive it."""
    written: list[int] = []

    def write(pid: int, session_id: str, name: str, *, source: str | None = "user") -> None:
        panel.name_session(pid, session_id, name, source=source)
        written.append(pid)

    yield write
    for pid in written:
        (panel.claude_dir / "sessions" / f"{pid}.json").unlink(missing_ok=True)


def test_the_name_typed_in_claude_code_names_its_row(panel, records, make_endpoint, ui_contexts, ui_times):
    named, named_fake = make_endpoint(harness("/srv/work/kestrel-web", name="claude"),
                                      session_id=SID)
    # The same process's record names another session id: not this one's name.
    other, _ = make_endpoint(harness("/srv/work/parser", name="claude"), session_id=SID2)
    # The session is listed and read before its name is typed. It is idle, so no event tells
    # of the name: the next scan reads it, and the page redraws when it comes.
    panel.listed({key_of(named), key_of(other)})
    records(named_fake.pid, SID, "billing-export")
    launches = None if panel.is_small else [launch(SID, "kestrel-builder")]
    _, root = open_panel(panel, ui_contexts, times=ui_times, launches=launches)
    # The typed name comes first, before a launch's; the launch still says where it runs.
    expect(row(root, key_of(named))).to_have_attribute("name", "billing-export")
    if not panel.is_small:
        expect(cell(row(root, key_of(named)), "where")).to_have_text("slot 2 · kestrel-web")
    expect(row(root, key_of(other))).to_have_attribute("name", started("parser", ui_times))

    # A name Claude Code made from the folder is not one typed: at the next read, the row
    # goes back to its launch's name, or its folder's.
    records(named_fake.pid, SID, "kestrel-web", source="derived")
    named_fake.start_turn()
    expect(row(root, key_of(named))).to_have_attribute(
        "name", started("kestrel-web", ui_times) if panel.is_small else "kestrel-builder")
    ui_times.check(root)


def test_a_session_found_idle_is_idle_since_its_last_turn_ended(panel, make_endpoint, ui_contexts, ui_times):
    found, fake = make_endpoint(harness("/srv/work/found-idle"), session_id=SID)
    # The turn ends before the page server lists the session, so it never sees the end.
    fake.start_turn()
    fake.end_turn()
    kept = found.ledger.ended_at
    assert kept is not None
    data = panel.listed({key_of(found)})
    listed = next(entry for entry in data["sessions"] if entry["key"] == key_of(found))
    # The endpoint's kept end, not a time the page server stamped.
    assert listed["facts"]["ended_at"] == kept
    assert listed["ended_at"] == kept
    _, root = open_panel(panel, ui_contexts, times=ui_times, launches=None if panel.is_small else [])
    # The end in the shell's zone and clock, not the browser's.
    expect(cell(row(root, key_of(found)), "state")).to_have_text(
        re.compile(rf"^idle since (?:yesterday )?{re.escape(shown(kept, ui_times))}$"))
    ui_times.check(root)


# --- the reach line, before and after an install ----------------------------------------------

def test_the_reach_line_asks_for_the_install_then_reads_start_with_no_reload(
        own_panel, make_endpoint, ui_contexts, ui_times):
    panel = own_panel("setup", small=True)
    ep, _ = make_endpoint(harness(), session_id=SID)
    panel.listed({key_of(ep)}, reach="setup")
    page, root = open_panel(panel, ui_contexts, times=ui_times, copying=True)
    reach = root.locator('[data-part="foot"] [data-line="reach"]')
    expect(reach).to_have_text(re.compile(
        r"^Interactive Claude Code sessions can't show here yet: run moxi install turns ?Copy\. "
        r"Codex, OpenCode and Pi sessions started by hand don't\.$"))
    expect(reach.locator("code")).to_have_text("moxi install turns")
    copy = reach.locator('[data-action="copy-command"]')
    copy.click()
    expect(copy).to_have_text("Copied")
    assert copied(page) == "moxi install turns"
    page.evaluate("() => { window.sameDocument = true; }")

    # As an install does: the runner listed first, then `endpoint.json` written. The page
    # server sees the file change at its next scan and reads the reach again, within the
    # read's bound.
    panel.stub.runner_listed()
    panel.write_endpoint_file()
    expect(reach).to_have_text(START_SMALL, timeout=20_000)
    expect(reach.locator("button")).to_have_count(0)
    assert page.evaluate("() => window.sameDocument") is True
    ui_times.check(root)


# --- launcher's names --------------------------------------------------------------------------

def test_a_launch_names_its_row_and_where_it_runs(full_panel, make_endpoint, ui_contexts, ui_times):
    slotted, _ = make_endpoint(harness("/srv/work/kestrel-web"), session_id=SID)
    termed, _ = make_endpoint(harness("/srv/work/parser"), session_id=SID2)
    plain, _ = make_endpoint(harness("/srv/work/quiet"), session_id=SID3)
    full_panel.listed({key_of(slotted), key_of(termed), key_of(plain)})
    launches = [launch(SID, "kestrel-builder"),
                launch(SID2, "parser-fix", target="terminal", slot=None, project=None, segment="parser"),
                launch("dddddddd-4444-4444-8444-444444444444", "gone-one"),
                launch(None, "no-id")]
    _, root = open_panel(full_panel, ui_contexts, times=ui_times, launches=launches)
    expect(rows(root)).to_have_count(3)
    expect(row(root, key_of(slotted))).to_have_attribute("name", "kestrel-builder")
    expect(cell(row(root, key_of(slotted)), "where")).to_have_text("slot 2 · kestrel-web")
    expect(row(root, key_of(termed))).to_have_attribute("name", "parser-fix")
    expect(cell(row(root, key_of(termed)), "where")).to_have_text("terminal · parser")
    expect(row(root, key_of(plain))).to_have_attribute("name", started("quiet", ui_times))
    expect(cell(row(root, key_of(plain)), "where")).to_have_text("")
    # The opened row says where the launch runs too, for a table too narrow for the cell.
    chevron(row(root, key_of(termed))).click()
    expect(line(row(root, key_of(termed)).locator('[data-part="opened"]'), "where")).to_have_text(
        "terminal · parser")
    ui_times.check(root)


# --- the kit's frame, the one table, the chevron, the card -------------------------------------

#: The page's column: its class and its width, and the header's distance to what follows.
FRAME = """(page) => {
  const column = page.shadowRoot.querySelector(".moxi-page");
  const header = page.shadowRoot.querySelector(".moxi-header");
  const next = header.nextElementSibling;
  return { column: column !== null, width: getComputedStyle(column).maxWidth,
           gap: Math.round(next.getBoundingClientRect().top - header.getBoundingClientRect().bottom) };
}"""


#: A permission's one option: an interaction Moxi can answer, which a row counts.
ALLOW_ONCE = [{"optionId": "once", "name": "Allow once", "kind": "allow_once"}]


def waiting_harness(cwd: str):
    """A stand-in harness that keeps and answers interactions, so one opened makes its row
    wait."""
    fake = harness(cwd, answer_interaction=lambda interaction, answer, by: False)
    fake.can = frozenset({*fake.can, "interactions"})
    return fake


def ask(ep, session_id: str) -> None:
    """Opens a permission question on `ep`'s session, opened two minutes ago, which then
    waits on the person."""
    ep.interaction_opened({
        "interaction": "i1", "session_id": session_id, "kind": "permission",
        "title": "Execute `git push origin main`",
        "detail": {"kind": "execute", "title": "git push origin main"}, "turn_id": None,
        "opened_at": datetime.now(UTC).timestamp() - 120, "closed_at": None, "how": None, "by": None,
        "options": ALLOW_ONCE})


def test_the_page_stands_in_the_kits_frame_as_one_table_whose_chevron_opens_a_row(
        full_panel, make_endpoint, ui_contexts, ui_times):
    planner, _ = make_endpoint(harness("/srv/work/planner", name="claude"), session_id=SID)
    quiet, _ = make_endpoint(harness("/srv/work/quiet"), session_id=SID2)
    full_panel.listed({key_of(planner), key_of(quiet)})
    page, root = open_panel(full_panel, ui_contexts, times=ui_times, launches=[launch(SID, "kestrel-builder")],
                            viewport={"width": 1440, "height": 900})
    expect(rows(root)).to_have_count(2)
    frame = root.evaluate(FRAME)
    assert frame == {"column": True, "width": "1200px", "gap": 24}, frame
    # The title is the page's one heading; the summary counts the groups.
    expect(root.get_by_role("heading")).to_have_count(1)
    expect(root.get_by_role("heading", level=1)).to_have_text("Live sessions")
    expect(root.locator('[data-line="summary"]')).to_have_text("2 idle")
    expect(root.locator('[data-line="summary"] b')).to_have_text(["2"])
    # One table, found by its role and name, with its column labels.
    expect(root.get_by_role("table")).to_have_count(1)
    table = root.get_by_role("table", name="Live sessions")
    expect(table.get_by_role("columnheader")).to_have_text(["Session", "Where", "State", "News", "Harness", "Open"])
    # Each row: its five cells, one an empty one, and one control.
    for key in (key_of(planner), key_of(quiet)):
        expect(row(root, key).locator('[slot="cell"][role="cell"]')).to_have_count(5)
        expect(row(root, key).get_by_role("button")).to_have_count(1)
    expect(cell(row(root, key_of(quiet)), "where")).to_have_text("")
    expect(cell(row(root, key_of(planner)), "where")).to_have_text("slot 2 · kestrel-web")
    # One line per row, at this width and at 1280 px.
    for width in (1440, 1280):
        page.set_viewport_size({"width": width, "height": 900})
        heights = rows(root).evaluate_all("(rows) => rows.map((r) => r.getBoundingClientRect().height)")
        assert all(height <= 41 for height in heights), (width, heights)

    planned = row(root, key_of(planner))
    named = planned.get_attribute("name")
    expect(chevron(planned)).to_have_attribute("aria-label", f"Open {named}")
    expect(chevron(planned)).to_have_attribute("aria-expanded", "false")
    depth = page.evaluate("() => history.length")
    chevron(planned).click()
    expect(chevron(planned)).to_have_attribute("aria-label", f"Close {named}")
    expect(chevron(planned)).to_have_attribute("aria-expanded", "true")
    # In place: the opened lines are the row's own, under its line.
    expect(planned.locator('[data-part="opened"]')).to_have_count(1)
    expect(line(planned.locator('[data-part="opened"]'), "where")).to_have_text("slot 2 · kestrel-web")
    assert address(page) == f"session/{key_of(planner)}"
    chevron(planned).click()
    expect(planned.locator('[data-part="opened"]')).to_have_count(0)
    expect(chevron(planned)).to_have_attribute("aria-expanded", "false")
    assert address(page) == ""
    assert page.evaluate("() => history.length") == depth
    ui_times.check(root)


#: Each row's cells at a phone's width: each cell's left edge, top, whether it shows, and
#: the label `kitStyles` prints before it; and the width of the label row.
CARD = """(page) => {
  const labels = page.shadowRoot.querySelector(".moxi-labels");
  return { labels: getComputedStyle(labels).display,
           rows: [...page.shadowRoot.querySelectorAll("moxi-ui-row[data-key]")].map((row) =>
             [...row.querySelectorAll('[slot="cell"]')].map((cell) => {
               const box = cell.getBoundingClientRect();
               return { col: cell.dataset.col, left: Math.round(box.left), top: Math.round(box.top),
                        shown: getComputedStyle(cell).display !== "none" && box.height > 0,
                        label: getComputedStyle(cell, "::before").content, text: cell.textContent };
             })) };
}"""


def test_at_a_phones_width_a_row_is_a_stacked_card_with_every_fact(
        full_panel, make_endpoint, ui_contexts, ui_times, ui_width_check):
    agents = [Agent("a1", "subagent", "running", final=False, description="Check the plan")]
    busy, _ = make_endpoint(harness("/srv/work/planner", name="claude", entries=agents), session_id=SID)
    full_panel.listed({key_of(busy)})
    page, root = open_panel(full_panel, ui_contexts, times=ui_times, launches=[launch(SID, "kestrel-builder")],
                            viewport={"width": 390, "height": 844})
    expect(cell(row(root, key_of(busy)), "where")).to_have_text("slot 2 · kestrel-web")
    card = root.evaluate(CARD)
    assert card["labels"] == "none", card
    [cells] = card["rows"]
    by = {one["col"]: one for one in cells}
    # Every fact of the row is shown, one under the other at one left edge.
    assert all(one["shown"] for one in cells), cells
    assert len({one["left"] for one in cells}) == 1, cells
    tops = [one["top"] for one in cells]
    assert tops == sorted(tops) and len(set(tops)) == len(tops), cells
    assert by["session"]["text"] == "kestrel-builder"
    assert by["state"]["text"] == "idle"
    assert by["news"]["text"] == "1 subagent busy"
    assert by["harness"]["text"] == "Claude Code"
    # A value that says nothing alone carries its column's label.
    assert by["where"]["label"] == '"Where"', by["where"]
    assert by["harness"]["label"] == '"Harness"', by["harness"]
    assert by["state"]["label"] == "none", by["state"]
    ui_width_check(page, width=390)
    ui_times.check(root)


def test_no_text_is_cut_with_long_names_long_places_a_problem_line_and_a_row_open(
        full_panel, make_endpoint, ui_contexts, ui_times, ui_clip_check):
    long = "kestrel-web-with-a-rather-long-folder-name-that-runs-on-" * 3
    agents = [Agent("a1", "subagent", "running", final=False, description="Check the plan " * 12),
              Agent("a2", "shell", "running", final=False)]
    busy, fake = make_endpoint(harness(f"/srv/work/{long}", name="claude", entries=agents, draft=True),
                               session_id=SID)
    trouble, _ = make_endpoint(harness("/srv/work/parser", trouble="the host is loading the thread " * 6),
                               session_id=SID2)
    full_panel.listed({key_of(busy), key_of(trouble)})
    fake.start_turn()
    launches = [launch(SID, "a-launch-name-that-goes-on-" * 4, project="atlas-" * 12, segment="segment-" * 10),
                launch(SID2, "parser-fix", target="terminal", slot=None, project=None, segment="p" * 90)]
    page, root = open_panel(full_panel, ui_contexts, times=ui_times, route=f"session/{key_of(busy)}",
                            launches=launches)
    expect(row(root, key_of(busy)).locator('[data-part="opened"]')).to_have_count(1)
    expect(row(root, key_of(trouble))).to_have_attribute("note", re.compile(r"^Its link to Moxi has trouble · "))
    expect(cell(row(root, key_of(busy)), "news")).to_have_text("1 subagent busy · 1 shell running · draft not sent")
    ui_clip_check(page)
    ui_times.check(root)


#: How many lines the text of an element stands on.
_LINES = """(node) => {
  const range = document.createRange();
  range.selectNodeContents(node);
  return new Set([...range.getClientRects()].map((box) => Math.round(box.bottom))).size;
}"""


def _zone_at_ten() -> str:
    """A fixed zone whose clock reads ten o'clock now: `Etc/GMT-N` is N hours east of UTC,
    and the zones go from 14 hours east to 12 west."""
    east = (10 - datetime.now(UTC).hour) % 24
    east = east - 24 if east > 14 else east
    return f"Etc/GMT{-east:+d}"


def test_a_name_with_its_start_stands_on_one_line_and_a_time_never_breaks(
        full_panel, make_endpoint, ui_contexts, ui_times):
    # Every start has a two-digit hour, the widest, at any time of day: the shell's clock
    # reads ten o'clock, and at most eleven when the test ends.
    ui_times.zone = _zone_at_ten()
    segments = {SID: "parser", SID2: "billing-export", SID3: "kestrel-web", SID4: "quiet"}
    made = {make_endpoint(harness(f"/srv/work/{segment}"), session_id=sid)[0]: segment
            for sid, segment in segments.items()}
    full_panel.listed({key_of(ep) for ep in made})
    page, root = open_panel(full_panel, ui_contexts, times=ui_times, viewport={"width": 1280, "height": 900})
    for ep, segment in made.items():
        name = cell(row(root, key_of(ep)), "session")
        expect(name).to_have_text(started(segment, ui_times))
        assert re.search(r" 1[0-2]:\d\d", name.inner_text()), name.inner_text()
        assert name.evaluate(_LINES) == 1, segment
    # Where a name has to wrap, its time still stands on one line.
    page.set_viewport_size({"width": 780, "height": 900})
    whole = root.locator(".c-session .time")
    expect(whole).to_have_count(len(made) if ui_times.clock == "12-hour" else 0)
    assert all(time.evaluate(_LINES) == 1 for time in whole.all())


# The Live sessions page's render test: a row in every group and a problem line, on a
# shell of its own. Two sessions wait: an ACP one with one request, and a Claude Code one
# with two asks, which says it has several requests.
@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_a_row_in_every_group_cuts_off_no_text_at_any_width(own_panel, make_endpoint, ui_contexts,
                                                            ui_render):
    panel = own_panel("start", small=True)
    trouble, _ = make_endpoint(harness("/srv/work/parser", trouble="the host is loading the thread"),
                               session_id=SID)
    asking, _ = make_endpoint(waiting_harness("/srv/work/billing-export"), session_id=SID2)
    ask(asking, SID2)
    agents = [Agent("a1", "subagent", "running", final=False, description="Check the plan")]
    working, fake = make_endpoint(harness("/srv/work/kestrel-web", name="claude", entries=agents),
                                  session_id=SID3)
    idle, _ = make_endpoint(harness("/srv/work/quiet"), session_id=SID4)
    with claude_asker(SID5) as (claude, runner):
        now = time.time()
        runner.report(leg.R_ASKS, asks=[claude_ask("L-1", "git push origin main", now - 90),
                                        claude_ask("L-2", "npm publish --tag next", now - 30)])
        panel.listed({key_of(trouble), key_of(asking), key_of(working), key_of(idle), key_of(claude)})
        fake.start_turn()
        page, root = open_panel(panel, ui_contexts, viewport={"width": 1280, "height": 900})
        expect(root.locator(".grp")).to_have_count(4)
        expect(root.locator('[data-line="summary"]')).to_have_text("1 problem · 2 waiting · 1 idle · 1 working")
        expect(cell(row(root, key_of(claude)), "news")).to_have_text("has several requests")
        ui_render(page, module="turns", fixed_text=True)
