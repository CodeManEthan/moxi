"""A session's page around its thread, in a browser, through a real shell that starts
sessions' real page server: the Activity line, a chip per kind with its count and level,
the `Levels` row, a switch per kind with `Show only` and `Hide only`, open at first at the
desk and closed at 390 px, and `Just the chat`, whose levels the browser keeps for every
session; `Now`, turns' turn with the open questions, which never block it, `Round` and
the foot while a turn is open; `Mail from`, who mailed the name, what it sent and the
mail held for it, where a name opens its latest message, reading `Earlier` to it; `Earlier`
keeping a card folded by hand and tinting nothing it brings in; and the
dock at the desk, rounds' answers folded at first on a narrow screen, the busy agents and
comms' message box only while the session holds its name. A small install, with ui and
sessions only, draws the Activity line of its own kinds and nothing of the others. Each
at desk width and at 390 px.

comms' `name-of`, `thread`, `mail-state`, `senders` and `roster`, rounds' `name`, turns'
`sessions`, launcher's `running` and usage's `session` are answered in the browser, and
the shell's push stream is kept from bringing turns' and comms' real topics. rounds' and
comms' own blocks are placed from their real page servers. The sessions are written with
`moxi_sessions.testing`, timed from the moment the test runs.
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from moxi import modules
from moxi_sessions.testing import ClaudeTranscript
from playwright.sync_api import expect

from test_browser_list import changed_at, clock_pattern, env_of, in_zone, sid
from test_browser_thread import DESK, PANEL, PHONE, SMALL
from test_browser_thread_activity import NAME, T, Activity, bound, iso, message, open_thread
from test_browser_thread_activity import seed as seed_one

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

#: The times of the long session's prompts, oldest first.
LONG: list[float] = []

#: Drops each event of the topics it is given from the shell's push stream, so the page
#: knows only what the stubbed routes answer.
_DROP = r"""(events) => {
  const fetched = window.fetch.bind(window);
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
          const event = (/^event: ?(\S+)\s*$/m.exec(block) || [])[1];
          if (!events.includes(event)) out.enqueue(encoder.encode(`${block}\n\n`));
        }
      },
    }));
    return new Response(body, { status: answer.status, statusText: answer.statusText, headers: answer.headers });
  };
}"""


def has(name: str) -> bool:
    return any(found.name == name for found in modules.scan())


def seed_long(env: dict[str, str]) -> None:
    """A second session of eight turns, more than the page reads at first."""
    LONG.clear()
    root = Path(env["CLAUDE_CONFIG_DIR"]) / "projects"
    t = ClaudeTranscript(root, session_id=sid(2), cwd=f"{env['HOME']}/code/proj-b", project="-home-code-proj-b",
                         start=time.time() - 1800, step=20)
    t.title("long-run")
    for n in range(8):
        LONG.append(t.clock)
        t.user(f"Step {n + 1}.", origin="human")
        t.assistant(f"Did step {n + 1}.")
        t.turn_duration()
    changed_at(t.write(), time.time() - 600)


class Around(Activity):
    """`Activity`, with comms' `senders` and `roster` and turns' `sessions`: `senders` and
    `sent` what `senders` counts (`senders_status`, when set, the status it answers with
    instead), `waiting` the mail the roster says waits for the name, `live` what turns
    lists. turns' and comms' topics are dropped from the push stream."""

    def __init__(self, page: Any) -> None:
        super().__init__(page)
        self.senders: list[dict] = []
        self.sent = 0
        self.senders_status: int | None = None
        self.waiting = 0
        self.live: list[dict] = []
        page.add_init_script(f"({_DROP})({json.dumps(['turns.sessions', 'comms.roster'])})")
        page.route("**/m/comms/api/senders?*", self._senders)
        page.route("**/m/comms/api/roster", self._roster)
        page.route("**/m/turns/api/sessions", self._live)

    def _senders(self, route: Any) -> None:
        if self.senders_status is not None:
            route.fulfill(status=self.senders_status, content_type="text/plain", body="down")
            return
        self._json(route, {"state": "up", "detail": None, "senders": self.senders, "sent": self.sent})

    def _roster(self, route: Any) -> None:
        rows = [{"qualified": span["qualified"], "live": True, "session_id": sid(1)}
                for span in self.spans if span["until"] is None]
        waiting = [{"qualified": NAME, "count": self.waiting, "since": time.time() - 60}] if self.waiting else []
        self._json(route, {"state": "up", "detail": None, "rows": rows, "waiting": waiting, "now": time.time(),
                           "today": ""})

    def _live(self, route: Any) -> None:
        self._json(route, {"now": time.time(), "listed": True, "detail": None, "home": "/home/you", "reach": None,
                           "sessions": self.live})


def turns_session(session_id: str, *, agents: list[dict]) -> dict:
    """One session in turns' shape, on turn 2 since five minutes ago."""
    now = time.time()
    return {
        "key": "claude-a", "harness": "claude", "pid": 4242, "session_id": session_id, "cwd": "/work/proj-a",
        "started": now - 3600, "capabilities": ["agents"], "endpoint_version": "1.0", "mod_version": "1.0",
        "trouble": None,
        "facts": {"session_id": session_id, "turn_number": 2, "turn_open": True, "turn_started_at": now - 300,
                  "agents": len(agents), "draft": False, "stale": False, "ready": None, "at": now, "ended_at": None,
                  "live_error": None},
        "agents": {"entries": agents, "complete": True}, "read_error": None, "ended_at": None,
        "has_box": True, "unread_since": None, "typed_name": None,
    }


def subagent(agent_id: str, state: str, description: str) -> dict:
    return {"id": agent_id, "kind": "subagent", "state": state, "final": None, "description": description,
            "parent_id": None}


@pytest.fixture(scope="module")
def full_shell(ui_shells, tmp_path_factory):
    shell = ui_shells(**env_of(tmp_path_factory.mktemp("full")))
    # Times are shown in the zone the shell's time setting names.
    in_zone(shell)
    seed_one(shell.env)
    seed_long(shell.env)
    return shell


@pytest.fixture(scope="module")
def small_shell(ui_shells, tmp_path_factory):
    shell = ui_shells(leave_out=[found.name for found in modules.scan() if found.name not in SMALL],
                      **env_of(tmp_path_factory.mktemp("small")))
    in_zone(shell)
    seed_one(shell.env)
    return shell


def head(page: Any):
    return page.locator(PANEL).locator('[data-part="head"]')


def chips(page: Any) -> list[str]:
    return head(page).locator('[data-part="activity"] .kchip').evaluate_all(
        "chips => chips.map(chip => [...chip.querySelectorAll('.lbl, .c, .lv')].map(part => part.textContent).join(' '))")


@pytest.mark.skipif(not (has("comms") and has("rounds")), reason="comms and rounds are not installed")
def test_the_activity_line_counts_each_kind_and_just_the_chat_hides_them_for_every_session(full_shell, ui_contexts, ui_times,
                                                                                           ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Around(page)
    bound(stubs)
    thread = open_thread(page)
    expect(thread.locator('li[data-kind="round"]')).to_have_count(1)
    expect(head(page).locator('[data-part="activity"] .kchip')).to_have_count(5)
    assert chips(page) == ["Agent mail 1 minimal", "For you 1", "Rounds 1", "Hooks 2 minimal", "Background 1 minimal"]
    # Each chip's name is in its kind's colour.
    colour, want = head(page).locator('.kchip[data-kind="foryou"] .lbl').evaluate("""node => {
        const probe = document.createElement('span');
        probe.style.color = 'var(--moxi-kind-3)';
        node.append(probe);
        const want = getComputedStyle(probe).color;
        probe.remove();
        return [getComputedStyle(node).color, want];
    }""")
    assert colour == want

    head(page).get_by_role("button", name="Just the chat").click()
    for kind in ("mail", "foryou", "round", "hook", "bg"):
        expect(thread.locator(f'li[data-kind="{kind}"]')).to_have_count(0)
    # Your messages, the replies and the question stay.
    expect(thread.locator('li[data-kind="yours"]')).to_have_count(1)
    expect(thread.locator('li[data-kind="question"]')).to_have_count(1)
    expect(thread.locator('li.msg[data-role="assistant"]')).to_have_count(2)
    assert chips(page)[0] == "Agent mail 1 hidden"

    # The browser keeps the levels, for this session and every other.
    page.goto(f"/m/sessions/claude/{sid(2)}")
    other = page.locator(PANEL).locator('ol.thread[data-part="records"]')
    expect(other).to_be_visible()
    expect(head(page).get_by_role("button", name="Show everything")).to_be_visible()
    page.goto(f"/m/sessions/claude/{sid(1)}")
    thread = open_thread(page)
    expect(head(page).get_by_role("button", name="Show everything")).to_be_visible()
    expect(thread.locator('li[data-kind="hook"]')).to_have_count(0)
    head(page).get_by_role("button", name="Show everything").click()
    expect(thread.locator('li[data-kind="hook"][data-level="shown"]')).to_have_count(2)
    expect(thread.locator('li[data-kind="mail"] .card')).to_have_count(1)
    ui_times.check(page.locator(PANEL))
    ui_width_check(page, width=PHONE)
    expect(head(page).get_by_role("button", name="Just the chat")).to_be_visible()


def levels(page: Any):
    return head(page).locator('[data-part="levels"]')


@pytest.mark.skipif(not (has("comms") and has("rounds")), reason="comms and rounds are not installed")
def test_the_levels_row_sets_each_kind_and_shows_or_hides_one_alone(full_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Around(page)
    bound(stubs)
    thread = open_thread(page)
    expect(thread.locator('li[data-kind="round"]')).to_have_count(1)
    # At the desk the row starts open: a switch per kind at its level.
    rows = levels(page).locator(".lvrow")
    expect(rows).to_have_count(5)
    assert rows.evaluate_all("rows => rows.map(row => row.dataset.kind)") == ["mail", "foryou", "round", "hook", "bg"]
    for kind, name, level in (("mail", "Agent mail", "minimal"), ("foryou", "For you", "shown"),
                              ("hook", "Hooks", "minimal")):
        switch = levels(page).get_by_role("radiogroup", name=f"{name} level")
        expect(switch).to_have_attribute("value", level)
        expect(switch.get_by_role("radio", name=level.capitalize())).to_have_attribute("aria-checked", "true")
    expect(levels(page)).to_contain_text("Minimal is one line per event.")
    expect(head(page).get_by_role("button", name="Hide levels")).to_have_attribute("aria-expanded", "true")

    # A switch sets one kind's level, kept in the browser.
    levels(page).get_by_role("radiogroup", name="Hooks level").get_by_role("radio", name="Shown").click()
    expect(thread.locator('li[data-kind="hook"][data-level="shown"]')).to_have_count(2)
    expect(levels(page).get_by_role("radiogroup", name="Hooks level")).to_have_attribute("value", "shown")
    assert chips(page)[3] == "Hooks 2"
    assert json.loads(page.evaluate("localStorage.getItem('moxi-sessions-levels')"))["hook"] == "shown"

    # Show only: that kind at its level, the rest hidden.
    levels(page).get_by_role("button", name="Show only Rounds").click()
    expect(thread.locator('li[data-kind="round"]')).to_have_count(1)
    for kind in ("mail", "foryou", "hook", "bg"):
        expect(thread.locator(f'li[data-kind="{kind}"]')).to_have_count(0)
    assert chips(page) == ["Agent mail 1 hidden", "For you 1 hidden", "Rounds 1", "Hooks 2 hidden",
                           "Background 1 hidden"]
    # The chat and the question stay.
    expect(thread.locator('li[data-kind="yours"]')).to_have_count(1)
    expect(thread.locator('li[data-kind="question"]')).to_have_count(1)

    # Hide only: that kind hidden, the hidden ones shown.
    levels(page).get_by_role("button", name="Hide only Rounds").click()
    expect(thread.locator('li[data-kind="round"]')).to_have_count(0)
    for kind in ("mail", "foryou", "hook", "bg"):
        expect(thread.locator(f'li[data-kind="{kind}"][data-level="shown"]')).not_to_have_count(0)
    assert chips(page) == ["Agent mail 1", "For you 1", "Rounds 1 hidden", "Hooks 2", "Background 1"]

    # A chip moves the focus to its kind's level; `Hide levels` closes the row.
    head(page).locator('.kchip[data-kind="mail"]').click()
    expect(levels(page).get_by_role("radiogroup", name="Agent mail level").get_by_role("radio", name="Shown")
           ).to_be_focused()
    head(page).get_by_role("button", name="Hide levels").click()
    expect(levels(page)).to_have_count(0)
    expect(head(page).get_by_role("button", name="Levels", exact=True)).to_have_attribute("aria-expanded", "false")

    # At 390 px the row starts closed, and a chip opens it at its kind.
    narrow = ui_times.context(full_shell).pages[0]
    stubs = Around(narrow)
    bound(stubs)
    open_thread(narrow, {"width": PHONE, "height": 844})
    expect(head(narrow).locator('[data-part="activity"] .kchip')).to_have_count(5)
    expect(levels(narrow)).to_have_count(0)
    head(narrow).locator('.kchip[data-kind="hook"]').click()
    expect(levels(narrow).locator(".lvrow")).to_have_count(5)
    expect(levels(narrow).get_by_role("radiogroup", name="Hooks level").get_by_role("radio", name="Minimal")
           ).to_be_focused()
    ui_times.check(narrow.locator(PANEL))
    ui_width_check(narrow, width=PHONE)


@pytest.mark.skipif(not (has("comms") and has("rounds") and has("turns")), reason="comms, rounds and turns are not installed")
def test_now_says_the_turn_and_the_open_question_that_does_not_block_it(full_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Around(page)
    bound(stubs)
    stubs.named["rounds"] = [{"round": "atlas/tooltips", "project": "atlas", "leads": False, "stages": ["B1"],
                              "step": {"step": "build", "stage": "B1", "state": "waiting"}, "ended": None}]
    stubs.live = [turns_session(sid(1), agents=[])]
    open_thread(page)
    top = head(page)
    # The turn opened minutes ago: just after midnight that was yesterday.
    expect(top.locator('[data-line="now"]')).to_have_text(re.compile(
        rf"^working on turn 2 since (?:yesterday )?{clock_pattern(ui_times)} · 1 question open, not blocking$"))
    expect(top.locator('[data-line="round"]')).to_have_text("atlas/tooltips B1 · build, waiting")
    expect(page.locator(PANEL).locator('[data-line="working"]')).to_have_text(f"{NAME} is working…")
    # rounds' read of the name covers its whole span, whatever the records reach.
    asked = [url for url in stubs.asked if "/m/rounds/api/name?" in url]
    assert asked and all("since=" in url and "until=" not in url for url in asked)
    ui_times.check(page.locator(PANEL))
    ui_width_check(page, width=PHONE)
    expect(top.locator('[data-line="now"]')).to_be_visible()


@pytest.mark.skipif(not has("comms"), reason="comms is not installed")
def test_mail_from_counts_who_mailed_the_name_and_a_name_reads_earlier_to_its_latest_message(full_shell, ui_contexts, ui_times,
                                                                                            ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    page.add_init_script("localStorage.setItem('moxi-sessions-levels', JSON.stringify({ mail: 'hidden' }))")
    stubs = Around(page)
    stubs.spans = [{"qualified": NAME, "from": LONG[0] - 60, "until": None}]
    stubs.messages = [message(11, LONG[0] + 5, "lead@atlas", [NAME], "From the start of the session.")]
    stubs.senders = [{"qualified": "lead@atlas", "count": 2, "at": LONG[0] + 5},
                     {"qualified": "ops@atlas", "count": 1, "at": LONG[0] + 2}]
    stubs.sent = 3
    stubs.waiting = 1
    page.set_viewport_size(DESK)
    page.goto(f"/m/sessions/claude/{sid(2)}")
    thread = page.locator(PANEL).locator('ol.thread[data-part="records"]')
    expect(thread).to_be_visible()
    strip = head(page).locator('[data-line="senders"]')
    expect(strip).to_have_text(re.compile(r"^lead@atlas 2\s*ops@atlas 1 · sent 3 · 1 held$"))
    # The message is older than the records read at first, and mail is hidden.
    expect(thread.locator("li").filter(has_text="Step 1.")).to_have_count(0)
    strip.get_by_role("button", name="lead@atlas, 2. Go to the latest").click()
    latest = thread.locator('li[data-author="lead@atlas"]')
    expect(latest).to_have_count(1)
    expect(latest).to_have_attribute("data-level", "minimal")
    expect(latest).to_be_in_viewport()
    expect(thread.locator("li").filter(has_text="Step 1.")).not_to_have_count(0)
    assert chips(page)[0].startswith("Agent mail 1 minimal")
    ui_times.check(page.locator(PANEL))
    ui_width_check(page, width=PHONE)
    expect(strip).to_be_visible()


@pytest.mark.skipif(not (has("comms") and has("rounds")), reason="comms and rounds are not installed")
def test_earlier_keeps_a_cards_fold_and_tints_none_of_what_it_brings_in(full_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Around(page)
    stubs.spans = [{"qualified": NAME, "from": LONG[0] - 60, "until": None}]
    stubs.messages = [message(21, LONG[1] + 5, "lead@atlas", [NAME], "Before the first records read.")]
    stubs.named = {"events": [
        {"round": "atlas/tooltips", "stage": "B1", "step": "build", "n": 1, "at": iso(LONG[1] + 6), "words": "commissioned"},
        {"round": "atlas/tooltips", "stage": "B1", "step": "check", "n": 2, "at": iso(LONG[6] + 6),
         "words": "check running"}], "questions": []}
    page.set_viewport_size(DESK)
    page.goto(f"/m/sessions/claude/{sid(2)}")
    thread = page.locator(PANEL).locator('ol.thread[data-part="records"]')
    rounds = thread.locator('li[data-kind="round"]')
    expect(rounds).to_have_count(1)
    # Every item drawn tinted as new from here on, by its key.
    thread.evaluate("""list => {
        window.tinted = [];
        const note = () => list.querySelectorAll(':scope > li.fresh').forEach(li => window.tinted.push(li.dataset.key));
        new MutationObserver(note).observe(list, { subtree: true, childList: true, attributes: true,
                                                   attributeFilter: ['class'] });
    }""")
    # The newest card of the round starts open; fold it by hand.
    newest = rounds.first.locator(".card-head")
    expect(newest).to_have_attribute("aria-expanded", "true")
    newest.click()
    expect(newest).to_have_attribute("aria-expanded", "false")
    page.locator(PANEL).get_by_role("button", name="Earlier turns").click()
    expect(rounds).to_have_count(2)
    expect(thread.locator('li[data-kind="mail"]')).to_have_count(1)
    # The card folded by hand stays folded, and what Earlier brought in is not new.
    expect(rounds.nth(1).locator(".card-head")).to_have_attribute("aria-expanded", "false")
    expect(rounds.nth(0).locator(".card-head")).to_have_attribute("aria-expanded", "false")
    brought = {"mail:21", rounds.nth(0).get_attribute("data-key")}
    assert brought.isdisjoint(page.evaluate("window.tinted"))
    ui_times.check(page.locator(PANEL))
    ui_width_check(page, width=PHONE)
    expect(rounds.nth(1).locator(".card-head")).to_have_attribute("aria-expanded", "false")


@pytest.mark.skipif(not (has("comms") and has("rounds")), reason="comms and rounds are not installed")
def test_mail_and_rounds_there_at_their_first_read_are_not_new_and_what_a_later_read_adds_is(full_shell, ui_contexts, ui_times,
                                                                                             ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Around(page)
    bound(stubs)
    # comms' mail and rounds' read are held back until the thread has drawn its records.
    held: list[Any] = []
    let_through = [False]

    def hold(route: Any) -> None:
        if let_through[0]:
            route.fallback()
        else:
            held.append(route)

    page.route("**/m/comms/api/thread?*", hold)
    page.route("**/m/rounds/api/name?*", hold)
    thread = open_thread(page)
    expect(thread.locator("li").first).to_be_visible()
    expect(thread.locator('li[data-kind="mail"], li[data-kind="round"]')).to_have_count(0)
    # Every item drawn tinted as new from here on, by its key.
    thread.evaluate("""list => {
        window.tinted = [];
        const note = () => list.querySelectorAll(':scope > li.fresh').forEach(li => window.tinted.push(li.dataset.key));
        new MutationObserver(note).observe(list, { subtree: true, childList: true, attributes: true,
                                                   attributeFilter: ['class'] });
    }""")
    let_through[0] = True
    for route in held:
        route.fallback()
    expect(thread.locator('li[data-kind="mail"]')).to_have_count(1)
    expect(thread.locator('li[data-kind="foryou"]')).to_have_count(1)
    expect(thread.locator('li[data-kind="round"]')).to_have_count(1)
    assert page.evaluate("window.tinted") == []
    # A message and a round event the next read brings are new.
    stubs.messages.append(message(5, T["refused"] + 7, "lead@atlas", [NAME], "One more thing."))
    stubs.named["events"].append({"round": "atlas/tooltips", "stage": "B1", "step": "check", "n": 4,
                                  "at": iso(T["refused"] + 8), "words": "check running"})
    head(page).get_by_role("button", name="Refresh", exact=True).click()
    expect(thread.locator('li[data-key="mail:5"]')).to_have_count(1)
    added = thread.locator('li[data-kind="round"]').filter(has_text="check running")
    expect(added).to_have_count(1)
    page.wait_for_function("keys => keys.every(key => window.tinted.includes(key))",
                           arg=["mail:5", added.get_attribute("data-key")])
    assert set(page.evaluate("window.tinted")) == {"mail:5", added.get_attribute("data-key")}
    ui_times.check(page.locator(PANEL))
    ui_width_check(page, width=PHONE)


@pytest.mark.skipif(not (has("comms") and has("rounds") and has("turns")), reason="comms, rounds and turns are not installed")
def test_the_dock_holds_the_answers_the_busy_agents_and_the_message_box_while_bound(full_shell, ui_contexts, ui_times,
                                                                                    ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Around(page)
    bound(stubs)
    stubs.live = [turns_session(sid(1), agents=[subagent("a1", "running", "Read the deploy logs"),
                                                subagent("a2", "done", "Finished work")])]
    open_thread(page)
    dock = page.locator(PANEL).locator('[data-part="dock"]')
    answers = dock.locator("moxi-rounds-answers")
    expect(answers).to_have_count(1)
    expect(answers).to_have_attribute("name", NAME)
    expect(answers).to_have_attribute("since", re.compile(r"^\d{4}-\d\d-\d\dT"))
    expect(dock.locator('[data-part="answers"] .lead')).to_have_text("Answer its questions")
    expect(dock.locator('[data-part="answers"] .ah .d')).to_have_text("1 open")
    expect(dock.locator('[data-part="answers"] .ab')).to_be_visible()
    busy = dock.locator('[data-part="busy"] .chip')
    expect(busy).to_have_count(1)
    expect(busy).to_contain_text("Read the deploy logs")
    send = dock.locator("moxi-comms-send")
    expect(send).to_have_count(1)
    expect(send).to_have_attribute("to", NAME)
    expect(send).to_have_attribute("session", sid(1))
    # On a narrow screen the answers start folded.
    page.set_viewport_size({"width": PHONE, "height": 800})
    page.reload()
    dock = page.locator(PANEL).locator('[data-part="dock"]')
    expect(dock.locator("moxi-comms-send")).to_have_count(1)
    expect(dock.locator('[data-part="answers"] .ab')).to_be_hidden()
    dock.get_by_role("button", name="Unfold").click()
    expect(dock.locator('[data-part="answers"] .ab')).to_be_visible()
    ui_times.check(page.locator(PANEL))
    ui_width_check(page, width=PHONE)


@pytest.mark.skipif(not (has("comms") and has("rounds")), reason="comms and rounds are not installed")
def test_an_ended_name_keeps_its_answers_with_no_message_box_held_mail_or_round(full_shell, ui_contexts, ui_times,
                                                                                ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Around(page)
    bound(stubs)
    stubs.spans = [{"qualified": NAME, "from": T["ask"] - 60, "until": T["end"] + 30}]
    stubs.named["rounds"] = [{"round": "atlas/tooltips", "project": "atlas", "leads": False, "stages": ["B1"],
                              "step": {"step": "build", "stage": "B1", "state": "waiting"}, "ended": None}]
    stubs.waiting = 2
    stubs.senders_status = 500
    thread = open_thread(page)
    expect(thread.locator('li[data-kind="question"]')).to_have_count(1)
    dock = page.locator(PANEL).locator('[data-part="dock"]')
    expect(dock.locator("moxi-rounds-answers")).to_have_attribute("until", re.compile(r"^\d{4}-\d\d-\d\dT"))
    expect(dock.locator("moxi-comms-send")).to_have_count(0)
    top = head(page)
    # The senders' read failed, and the mail waiting is for whoever holds the name now.
    expect(top.locator('[data-line="senders"]')).to_have_count(0)
    expect(top.locator('[data-line="round"]')).to_have_count(0)
    expect(top.locator('[data-line="now"]')).to_have_text(re.compile(r"1 question open, not blocking$"))
    ui_times.check(page.locator(PANEL))
    ui_width_check(page, width=PHONE)


def test_a_small_install_has_the_activity_line_of_its_own_kinds_and_none_of_the_rest(small_shell, ui_contexts, ui_times,
                                                                                     ui_width_check):
    page = ui_times.context(small_shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    open_thread(page)
    expect(head(page).locator('[data-part="activity"] .kchip')).to_have_count(2)
    assert chips(page) == ["Hooks 2 minimal", "Background 1 minimal"]
    top = head(page)
    for line in ("now", "round", "senders"):
        expect(top.locator(f'[data-line="{line}"]')).to_have_count(0)
    expect(page.locator(PANEL).locator('[data-part="dock"]')).to_have_count(0)
    expect(page.locator(PANEL).locator('[data-line="working"]')).to_have_count(0)
    others = [url for url in asked if "/m/" in url and not any(f"/m/{own}/" in url for own in SMALL)]
    assert others == []
    # The levels row holds the same two kinds, and shows or hides one alone.
    expect(levels(page).locator(".lvrow")).to_have_count(2)
    levels(page).get_by_role("button", name="Show only Hooks").click()
    expect(page.locator(PANEL).locator('li[data-kind="bg"]')).to_have_count(0)
    expect(page.locator(PANEL).locator('li[data-kind="hook"]')).to_have_count(2)
    assert chips(page) == ["Hooks 2 minimal", "Background 1 hidden"]
    ui_times.check(page.locator(PANEL))
    ui_width_check(page, width=PHONE)
    expect(top.locator('[data-part="activity"]')).to_be_visible()
    # Opened at 390 px, the row starts closed.
    narrow = ui_times.context(small_shell).pages[0]
    open_thread(narrow, {"width": PHONE, "height": 844})
    expect(head(narrow).locator('[data-part="activity"] .kchip')).to_have_count(2)
    expect(levels(narrow)).to_have_count(0)
    head(narrow).locator('.kchip[data-kind="bg"]').click()
    expect(levels(narrow).locator(".lvrow")).to_have_count(2)
    ui_times.check(narrow.locator(PANEL))
    ui_width_check(narrow, width=PHONE)
