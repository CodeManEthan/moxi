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

import pytest
from playwright.sync_api import expect

from moxi_turns.results import Agent
from panel_kit import (MARKS, copied, full, group, harness, key_of, keys, launch, line, on,
                       open_panel, own_panel, row, rows, shown, small, started, time_pattern)

pytestmark = MARKS

__all__ = ["full", "own_panel", "small"]

SID = "aaaaaaaa-1111-4111-8111-111111111111"
SID2 = "bbbbbbbb-2222-4222-8222-222222222222"
SID3 = "cccccccc-3333-4333-8333-333333333333"
SID4 = "eeeeeeee-5555-4555-8555-555555555555"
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
    expect(group(root, "idle").locator('[data-line="label"]')).to_have_text("2 idle")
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
        expect(row(root, key_of(ep))).not_to_have_attribute("where", re.compile("."))
        expect(row(root, key_of(ep)).locator('[data-action="open"]')).to_have_text("Open")
    foot = root.locator('[data-part="foot"]')
    expect(foot.locator('[data-action="settings"]')).to_have_text("Settings › turns")
    reach = foot.locator('[data-line="reach"]')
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
    expect(group(root, "idle").locator('[data-line="label"]')).to_have_text("2 idle")
    # Found idle, with no turn seen to end and no ready: no since-time to give.
    for ep in (found, moving):
        expect(row(root, key_of(ep))).not_to_have_attribute("fact", re.compile("."))

    fake.start_turn()
    working = group(root, "working")
    expect(working.locator('[data-line="label"]')).to_have_text("1 working")
    expect(working.locator(f'moxi-ui-row[data-key="{key_of(moving)}"]')).to_have_attribute(
        "fact", re.compile(rf"^since {t}$"))
    expect(group(root, "idle").locator('[data-line="label"]')).to_have_text("1 idle")
    ui_times.check(root)

    fake.end_turn()
    expect(working).to_have_count(0)
    expect(group(root, "idle").locator('[data-line="label"]')).to_have_text("2 idle")
    # The turn ended while the panel was open: idle since it ended, and first, as the
    # latest change.
    expect(row(root, key_of(moving))).to_have_attribute("fact", re.compile(rf"^since {t}$"))
    expect(row(root, key_of(found))).not_to_have_attribute("fact", re.compile("."))
    assert keys(root) == [key_of(moving), key_of(found)]
    row(root, key_of(moving)).locator('[data-action="open"]').click()
    expect(line(root.locator('[data-part="opened"]'), "now")).to_have_text(
        re.compile(rf"^idle since {t} · turn 1$"))
    ui_times.check(root)


# --- the planner's busy subagent, and both its agents opened ----------------------------------

def test_the_planners_busy_subagent_is_on_line_two_and_both_agents_in_the_opened_row(
        panel, make_endpoint, ui_contexts, ui_times):
    agents = [Agent("a1", "subagent", "running", final=False, description="Check the plan"),
              Agent("a2", "subagent", "done", final=True, description="Read the tests")]
    planner, _ = make_endpoint(harness("/srv/work/planner", name="claude", entries=agents),
                               session_id=SID3)
    quiet, _ = make_endpoint(harness("/srv/work/quiet"), session_id=SID)
    data = panel.listed({key_of(planner), key_of(quiet)})
    page, root = open_panel(panel, ui_contexts, times=ui_times, launches=None if panel.is_small else [])
    busy = row(root, key_of(planner))
    expect(busy).to_have_attribute("lead", "1 subagent busy")
    expect(busy).to_have_attribute("rest", "Check the plan")
    expect(busy).not_to_have_attribute("tail", re.compile("."))
    # A row with no news is one line.
    expect(row(root, key_of(quiet))).not_to_have_attribute("lead", re.compile("."))

    busy.locator('[data-action="open"]').click()
    expect(busy.locator('[data-action="open"]')).to_have_text("Close")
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
    row(root, key_of(quiet)).locator('[data-action="open"]').click()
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
    linked_fake.start_turn()
    busy_fake.start_turn()
    page, root = open_panel(panel, ui_contexts, times=ui_times, launches=None if panel.is_small else [])
    problems = group(root, "problem")
    expect(problems.locator('[data-line="label"]')).to_have_text("2 problems")
    expect(problems.locator("moxi-ui-row")).to_have_count(2)
    expect(group(root, "idle").locator('[data-line="label"]')).to_have_text("1 idle")
    expect(group(root, "working").locator('[data-line="label"]')).to_have_text("1 working")
    # Problems first, then idle, then working.
    assert root.locator("section.grp").evaluate_all("(gs) => gs.map((g) => g.dataset.group)") == [
        "problem", "idle", "working"]
    trouble = row(root, key_of(linked))
    expect(trouble).to_have_attribute("lead", "Its link to Moxi has trouble")
    expect(trouble).to_have_attribute("lead-heavy", "")
    expect(trouble).to_have_attribute("rest", "the host is loading the thread")
    expect(trouble).to_have_attribute("rest-strong", "")
    # A problem row keeps its state on line one.
    expect(trouble).to_have_attribute("fact", re.compile(rf"^working since {time_pattern(ui_times.clock)}$"))
    unread_row = row(root, key_of(unread))
    expect(unread_row).to_have_attribute("lead", "Moxi can't read its live state")
    expect(unread_row).to_have_attribute("rest", "the session gave no answer Moxi could use")
    expect(unread_row).to_have_attribute("fact", "idle")
    # The box was not read either: no draft is told, so line three is empty.
    expect(unread_row).not_to_have_attribute("note", re.compile("."))

    unread_row.locator('[data-action="open"]').click()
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
    waiting_fake = harness("/srv/work/waiting")
    waiting_fake.can = frozenset({*waiting_fake.can, "interactions"})
    waiting, _ = make_endpoint(waiting_fake, session_id=SID2)
    waiting.interaction_opened({
        "interaction": "i1", "session_id": SID2, "kind": "permission",
        "title": "Run a command", "detail": {}, "turn_id": None,
        "opened_at": 1.0, "closed_at": None, "how": None, "by": None,
        "options": []})
    idle, _ = make_endpoint(harness("/srv/work/idle"), session_id=SID3)
    data = panel.listed({key_of(trouble), key_of(waiting), key_of(idle)})
    listed = {entry["key"]: entry for entry in data["sessions"]}
    assert listed[key_of(waiting)]["facts"]["interactions"] == 1
    _, root = open_panel(panel, ui_contexts, times=ui_times,
                         launches=None if panel.is_small else [])
    expect(root.locator("section.grp")).to_have_count(3)
    assert root.locator("section.grp").evaluate_all(
        "(gs) => gs.map((g) => g.dataset.group)") == ["problem", "waiting", "idle"]
    expect(group(root, "waiting").locator('[data-line="label"]')).to_have_text("1 waiting")
    expect(row(root, key_of(waiting))).to_have_count(1)


def test_a_session_that_does_not_answer_in_time_says_so(panel, make_endpoint, ui_contexts, ui_times):
    # The live part answers a second late, past its bound.
    late, _ = make_endpoint(harness("/srv/work/late", name="claude", live_delay_s=1.0,
                                    live_wait_s=0.2), session_id=SID)
    panel.listed({key_of(late)})
    _, root = open_panel(panel, ui_contexts, times=ui_times, launches=None if panel.is_small else [])
    late_row = row(root, key_of(late))
    expect(late_row).to_have_attribute("lead", "Moxi can't read its live state")
    expect(late_row).to_have_attribute("rest", "the session did not answer in time")
    expect(group(root, "problem").locator('[data-line="label"]')).to_have_text("1 problem")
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
    expect(group(root, "idle").locator('[data-line="label"]')).to_have_text("3 idle")
    expect(row(root, key_of(drafted))).to_have_attribute("lead", "draft not sent")
    # Neither a box not read nor an empty one is news: both rows are one line.
    for ep in (unread, empty):
        expect(row(root, key_of(ep))).not_to_have_attribute("lead", re.compile("."))
    ui_times.check(root)
    boxes = {drafted: "draft not sent",
             unread: "not known · it could not be read, so it may hold a draft",
             empty: "empty"}
    for ep, said in boxes.items():
        row(root, key_of(ep)).locator('[data-action="open"]').click()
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
        expect(row(root, key_of(named))).to_have_attribute("where", "slot 2 · kestrel-web")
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
    expect(row(root, key_of(found))).to_have_attribute(
        "fact", re.compile(rf"^since (?:yesterday )?{re.escape(shown(kept, ui_times))}$"))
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
    expect(row(root, key_of(slotted))).to_have_attribute("where", "slot 2 · kestrel-web")
    expect(row(root, key_of(termed))).to_have_attribute("name", "parser-fix")
    expect(row(root, key_of(termed))).to_have_attribute("where", "terminal · parser")
    expect(row(root, key_of(plain))).to_have_attribute("name", started("quiet", ui_times))
    expect(row(root, key_of(plain))).not_to_have_attribute("where", re.compile("."))
    ui_times.check(root)
