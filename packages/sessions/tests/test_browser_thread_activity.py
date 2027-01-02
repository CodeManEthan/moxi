"""A session's thread, in a browser, through a real shell that starts sessions' real page
server: the session's own records, your messages and the agent's replies with the tool
calls between them folded; hooks, comms' mail and rounds' events and questions for the
name comms bound to it, and its subagents' starts, each set by time among the records
and drawn at its kind's level, a card bordered all round in its kind's colour; a session
comms never bound has no mail, rounds or questions; a read that fails drops only its own
items and its own chips; and a small install, with ui and sessions only, reads no other module. Each at
desk width and at 390 px.

comms' `name-of`, `thread` and `mail-state`, rounds' `name`, launcher's `running` and
usage's `session` are answered in the browser. rounds' own blocks are placed from its
real page server. The session is written with `moxi_sessions.testing`, timed from the
moment the test runs.
"""

from __future__ import annotations

import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from moxi import modules
from moxi_sessions.testing import ClaudeTranscript, CodexRollout
from playwright.sync_api import expect

from test_browser_list import ZONE, changed_at, clock_words, env_of, in_zone, sid, tid
from test_browser_thread import DESK, PANEL, PHONE, SMALL, Stubs

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]
linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"),
                                reason="Windows and macOS runs of the surrounding activity tests are owed")

NAME = "builder-1@atlas"
#: The times of the seeded records the stubs place their items among, by what they are,
#: and when the seeded session started.
T: dict[str, float] = {}


def has(name: str) -> bool:
    return any(found.name == name for found in modules.scan())


def iso(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).isoformat()


def seed(env: dict[str, str], *, session: str = sid(1)) -> None:
    """A session that opens with two start hooks, asks, reads and edits with two tool
    calls, is refused by a Stop hook, starts a subagent and is thanked.

    Every seed in a test process writes the records at the first seed's times, so `T`
    holds for each shell, whichever was seeded last."""
    root = Path(env["CLAUDE_CONFIG_DIR"]) / "projects"
    start = T.setdefault("start", time.time() - 900)
    t = ClaudeTranscript(root, session_id=session, cwd=f"{env['HOME']}/code/proj-a", project="-home-code-proj-a",
                         start=start, step=10)
    t.title("fix-tooltips")
    t.hook_added("Rules of the house.", "Your name is builder-1.", event="SessionStart")
    T["ask"] = t.clock
    t.user("Fix the tooltip.", origin="human")
    T["reply"] = t.clock
    reply = t.assistant("Looking at the tooltip.")
    reply.tool_use("Read", {"file_path": "/work/a.ts"})
    reply.tool_use("Edit", {"file_path": "/work/a.ts"})
    T["refused"] = t.clock
    t.hook_blocked("Run the tests before you stop.")
    sub = t.subagent("a0190b0000000009", agent_type="Explore", description="Read the deploy logs")
    T["subagent"] = t.clock
    t.clock += 5
    sub.user("look")
    sub.assistant("looked")
    T["thanks"] = t.clock
    t.user("Thanks.", origin="human")
    t.assistant("Done.")
    t.turn_duration()
    T["end"] = t.clock
    changed_at(t.write(), time.time() - 300)


def seed_codex(env: dict[str, str]) -> None:
    """A Codex thread whose two opening hooks are written after its first turn starts, so
    their records carry that turn's id, as Codex writes them."""
    rollout = CodexRollout(Path(env["CODEX_HOME"]) / "sessions", thread_id=tid(1),
                           cwd=f"{env['HOME']}/code/proj-a", start=time.time() - 900)
    rollout.turn()
    rollout.user("Rules of the house.", role="developer", kinds=["hooks.additional_context"])
    rollout.user("Fix the tooltip.", kinds=["user.text"])
    rollout.user("Your name is builder-1.", role="developer", kinds=["hooks.additional_context"])
    rollout.reasoning()
    rollout.assistant("Looking at the tooltip.")
    rollout.turn_end()
    changed_at(rollout.write(), time.time() - 300)


class Activity(Stubs):
    """`Stubs`, with comms' `thread` and `mail-state` and rounds' `name`: `messages` what
    the thread lists, `operators` the operator's names, `named` rounds' answer;
    `thread_status` and `name_read_status`, when set, the status the thread and rounds'
    name answer with instead. `asked` holds each path asked of comms' thread and rounds'
    name."""

    def __init__(self, page: Any) -> None:
        super().__init__(page)
        self.messages: list[dict] = []
        self.operators = ["operator", "you@desk"]
        self.named: dict = {"events": [], "questions": []}
        self.thread_status: int | None = None
        self.name_read_status: int | None = None
        self.asked: list[str] = []
        page.route("**/m/comms/api/thread?*", self._thread)
        page.route("**/m/comms/api/mail-state", self._mail_state)
        page.route("**/m/rounds/api/name?*", self._name)

    def _thread(self, route: Any) -> None:
        self.asked.append(route.request.url)
        if self.thread_status is not None:
            route.fulfill(status=self.thread_status, content_type="text/plain", body="down")
            return
        self._json(route, {"state": "up", "detail": None, "today": "", "messages": self.messages,
                           "count_today": len(self.messages), "earlier": None, "changed": None})

    def _mail_state(self, route: Any) -> None:
        self._json(route, {"state": "up", "detail": None, "today": "", "queued": [], "owed": [], "asks": [],
                           "last": [], "operator_names": self.operators})

    def _name(self, route: Any) -> None:
        self.asked.append(route.request.url)
        if self.name_read_status is not None:
            route.fulfill(status=self.name_read_status, content_type="text/plain", body="down")
            return
        self._json(route, {"name": NAME, "since": "", "until": None, "state": "up", "detail": None,
                           "rounds": [], "older": 0, **self.named})


def message(n: int, at: float, author: str, to: list[str], text: str, **over: Any) -> dict:
    return {"message_id": str(n), "at": at, "author": author, "author_tier": "agent", "to": to, "posture": None,
            "reply_to": None, "text": text, "withdrawn": False, "rows": [], **over}


def bound(stubs: Activity) -> None:
    """The name bound to the session since before it started, with one message of each
    kind and one round event and question among its records."""
    stubs.spans = [{"qualified": NAME, "from": T["ask"] - 60, "until": None}]
    stubs.messages = [
        message(1, T["ask"] - 120, "lead@atlas", [NAME], "Before the records: not shown."),
        message(2, T["ask"] + 5, "lead@atlas", [NAME], "Please fix the tooltip."),
        message(3, T["reply"] + 5, NAME, ["operator"], "Which tooltip do you mean?"),
        message(4, T["refused"] + 5, "you@desk", [NAME], "The one on Home.", author_tier="operator",
                rows=[{"qualified": NAME, "state": "waiting", "held": False, "takeable": True}]),
    ]
    stubs.named = {
        "events": [{"round": "atlas/tooltips", "stage": "B1", "step": "build", "n": 3, "at": iso(T["reply"] + 6),
                    "words": "commissioned"}],
        "questions": [{"holder": "atlas/tooltips", "id": "Q1", "text": "Which page?", "at": iso(T["refused"] + 6),
                       "options": []}],
    }


def words_mail(page: Any) -> None:
    stubs = Activity(page)
    stubs.spans = [{"qualified": NAME, "from": T["ask"] - 60, "until": None}]
    stubs.messages = [
        message(1, T["ask"] + 5, "you@desk", [NAME], "I have a question about the order.",
                author_tier="operator", said=["Yes, B first."], asked="Which lands first, A or B?"),
        message(2, T["reply"] + 5, "lead@atlas", [NAME], "B first.", said=None, asked=None),
        message(3, T["refused"] + 5, NAME, ["operator"], "", said=["Please send the draft."], asked=None),
        message(4, T["thanks"] - 1, "lead@atlas", [NAME], "The draft is ready.", said=None, asked=None),
    ]
    page.add_init_script("""localStorage.setItem("moxi-sessions-levels",
                                                '{"mail":"shown","hook":"hidden","bg":"hidden"}')""")


@pytest.fixture
def open_mail_in_shots() -> list:
    return []


@pytest.fixture
def ui_contexts(ui_contexts, open_mail_in_shots):
    """Set up mail in each of the fresh contexts the render fixture opens."""
    def open_context(*args, **kwargs):
        if open_mail_in_shots:
            kwargs = {"service_workers": "block", **kwargs}
        context = ui_contexts(*args, **kwargs)
        for prepare in open_mail_in_shots:
            prepare(context.pages[0])
        return context

    return open_context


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
    in_zone(shell)
    seed(shell.env)
    seed_codex(shell.env)
    return shell


def open_thread(page: Any, width: dict = DESK, route: str = f"claude/{sid(1)}"):
    page.set_viewport_size(width)
    page.goto(f"/m/sessions/{route}")
    panel = page.locator(PANEL)
    expect(panel.locator('section[data-part="window"]')).to_have_attribute("data-state", "up")
    thread = panel.locator('ol.thread[data-part="records"]')
    expect(thread).to_be_visible()
    return thread


def activity_chips(page: Any):
    """The Activity line's chips."""
    return page.locator(PANEL).locator('[data-part="activity"] .row1')


def order(thread) -> list[str]:
    return thread.locator(":scope > li").evaluate_all(
        "items => items.map(li => li.dataset.kind === 'message' ? li.dataset.role : li.dataset.kind)")


def colour_of(locator, token: str) -> tuple[str, str]:
    """The border colour of `locator` and the colour `token` resolves to inside it."""
    return locator.evaluate("""(node, token) => {
        const probe = document.createElement('span');
        probe.style.color = `var(${token})`;
        node.append(probe);
        const want = getComputedStyle(probe).color;
        probe.remove();
        return [getComputedStyle(node).borderTopColor, want];
    }""", token)


@linux_only
@pytest.mark.skipif(not (has("comms") and has("rounds")), reason="comms and rounds are not installed")
def test_the_thread_sets_mail_rounds_hooks_and_background_among_the_records_by_time(full_shell, ui_contexts, ui_times,
                                                                                     ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Activity(page)
    bound(stubs)
    thread = open_thread(page)
    expect(thread.locator('li[data-kind="foryou"]')).to_have_count(1)
    expect(thread.locator('li[data-kind="round"]')).to_have_count(1)
    # The start hooks first, then the record of the session's title, folded.
    assert order(thread) == ["hook", "tools", "user", "mail", "assistant", "foryou", "round", "tools", "hook", "yours",
                             "question", "bg", "user", "assistant", "tools"]

    # Hooks at their level, one line: the start hooks first, then the Stop hook's refusal.
    hooks = thread.locator('li[data-kind="hook"]')
    expect(hooks.first.locator(".mini")).to_contain_text(
        "Before turn 1, hooks gave the agent 2 injections · ")
    expect(hooks.nth(1).locator(".mini")).to_contain_text("Stop refused")
    # Agent mail as one line; the message from before the records is not shown.
    expect(thread.locator('li[data-kind="mail"] .mini')).to_contain_text("lead@atlas messaged builder-1@atlas")
    # Its time, in the shell's zone and clock.
    mailed = datetime.fromtimestamp(T["ask"] + 5, ZoneInfo(ZONE))
    expect(thread.locator('li[data-kind="mail"] .mini .t')).to_have_text(
        clock_words(ui_times, mailed.hour, mailed.minute))
    expect(thread).not_to_contain_text("Before the records")
    # For you as a card, bordered all round in its kind's colour, that opens to the message.
    foryou = thread.locator('li[data-kind="foryou"] .card')
    expect(foryou.locator(".card-head")).to_contain_text("builder-1@atlas wrote to you: Which tooltip do you mean?")
    border, want = colour_of(foryou, "--moxi-kind-3")
    assert border == want
    foryou.locator(".card-head").click()
    expect(foryou.locator(".card-body")).to_contain_text("Which tooltip do you mean?")
    # Yours, with how it was delivered.
    expect(thread.locator('li[data-kind="yours"] [data-line="delivery"]')).to_have_text("waiting")
    # The newest card of a round is open, holding rounds' own picture of it.
    rounds = thread.locator('li[data-kind="round"] .card')
    expect(rounds.locator(".card-head")).to_contain_text("atlas/tooltips B1 · commissioned")
    expect(rounds.locator("moxi-rounds-round")).to_have_count(1)
    # A question is rounds' answers block, placed for that question and the name, so its
    # answers go to the name, as the dock's do.
    asked = thread.locator('li[data-kind="question"] moxi-rounds-answers')
    expect(asked).to_have_count(1)
    expect(asked).to_have_attribute("question", "atlas/tooltips/Q1")
    expect(asked).to_have_attribute("name", NAME)
    expect(asked.locator('[data-line="goes"]')).to_have_text(re.compile(rf"^Answers go to {re.escape(NAME)}\b"))
    # The subagent's start, as one line.
    expect(thread.locator('li[data-kind="bg"] .mini')).to_contain_text("Subagent started · Explore · Read the deploy logs")
    # The tool calls fold under the reply, and open to their lines.
    fold = thread.locator('li[data-kind="tools"]').nth(1)
    expect(fold.get_by_role("button")).to_have_text("2 tool calls")
    expect(fold.locator('li[data-kind="tool_call"]').first).to_be_hidden()
    fold.get_by_role("button").click()
    expect(fold.locator('li[data-kind="tool_call"]')).to_have_count(2)
    expect(fold.locator('li[data-kind="tool_call"]').first).to_be_visible()
    # The replies are drawn under the session's name.
    expect(thread.locator('li.msg[data-role="assistant"] .who').first).to_contain_text(NAME)
    ui_times.check(page.locator(PANEL))
    ui_width_check(page, width=PHONE)
    expect(thread.locator('li[data-kind="foryou"] .card')).to_be_visible()


@pytest.mark.skipif(not has("comms"), reason="comms is not installed")
def test_mail_shows_quotes_questions_and_plain_text(full_shell, ui_contexts, ui_clip_check):
    page = ui_contexts(full_shell, service_workers="block").pages[0]
    words_mail(page)
    thread = open_thread(page)

    for row_key, label, body in [
        ("mail:2", "Agent mail", "B first."),
        ("mail:3", f'{NAME} wrote to you: Quotes you: "Please send the draft."', 'Quotes you: "Please send the draft."'),
        ("mail:4", "Agent mail", "The draft is ready."),
    ]:
        row = thread.locator(f'li[data-key="{row_key}"]')
        row.get_by_role("button", name=re.compile(re.escape(label))).click(timeout=5_000)
        expect(row.locator(".card-body .text")).to_have_text(body, use_inner_text=True)

    own = thread.locator('li[data-kind="yours"] [data-line="text"]')
    own_text = 'I have a question about the order.\nYour words: "Yes, B first." Asked: "Which lands first, A or B?"'
    expect(own).to_have_text(re.compile(rf"^{re.escape(own_text)}$"))
    expect(page.locator(PANEL)).not_to_contain_text("::words")
    ui_clip_check(page, widths=(PHONE, DESK["width"]), ellipsis_share=0)


@pytest.mark.render
@pytest.mark.skipif(not has("comms"), reason="comms is not installed")
def test_render_thread_with_mail(ui_shells, tmp_path, ui_contexts, ui_render, open_mail_in_shots):
    def prepare(page):
        words_mail(page)
        # The render fixture navigates to the thread in each new screenshot context.
        page.add_init_script("""(() => {
            const deadline = performance.now() + 10000;
            function openCards() {
                const panel = document.querySelector('#moxi-panel > moxi-sessions-page');
                const thread = panel?.shadowRoot?.querySelector('moxi-sessions-thread');
                const buttons = thread?.shadowRoot?.querySelectorAll(
                    '[data-kind="mail"] .card-head, [data-kind="foryou"] .card-head');
                if (buttons?.length === 3) {
                    for (const button of buttons) {
                        if (button.getAttribute("aria-expanded") === "false") button.click();
                    }
                } else if (performance.now() < deadline) {
                    requestAnimationFrame(openCards);
                }
            }
            requestAnimationFrame(openCards);
        })()""")

    open_mail_in_shots.append(prepare)
    session = sid(0xA11)
    route = f"claude/{session}"
    shell = ui_shells(**env_of(tmp_path))
    in_zone(shell)
    seed(shell.env, session=session)
    page = ui_contexts(shell, service_workers="block").pages[0]
    thread = open_thread(page, route=route)
    expect(thread.locator('li[data-kind="mail"] .card-body')).to_have_count(2)
    expect(thread.locator('li[data-kind="foryou"] .card-body')).to_have_count(1)
    ui_render(page, module="sessions", route=route, fixed_text=True)


@linux_only
@pytest.mark.skipif(not (has("comms") and has("rounds")), reason="comms and rounds are not installed")
def test_a_session_comms_never_bound_has_no_mail_rounds_or_questions(full_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Activity(page)
    bound(stubs)
    stubs.spans = []
    thread = open_thread(page)
    expect(thread.locator('li[data-kind="bg"]')).to_have_count(1)
    expect(thread.locator('li[data-kind="hook"]')).to_have_count(2)
    for kind in ("mail", "foryou", "yours", "round", "question"):
        expect(thread.locator(f'li[data-kind="{kind}"]')).to_have_count(0)
    assert stubs.asked == []
    ui_times.check(page.locator(PANEL))
    ui_width_check(page, width=PHONE)


@linux_only
@pytest.mark.skipif(not (has("comms") and has("rounds")), reason="comms and rounds are not installed")
def test_a_failed_mail_read_drops_only_the_mail(full_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Activity(page)
    bound(stubs)
    stubs.thread_status = 500
    thread = open_thread(page)
    expect(thread.locator('li[data-kind="round"]')).to_have_count(1)
    expect(thread.locator('li[data-kind="question"]')).to_have_count(1)
    for kind in ("mail", "foryou", "yours"):
        expect(thread.locator(f'li[data-kind="{kind}"]')).to_have_count(0)
    # The mail was never read, so its chips are left out, not counted as none.
    chips = activity_chips(page)
    expect(chips.locator('[data-kind="round"] .c')).to_have_text("1")
    for kind in ("mail", "foryou"):
        expect(chips.locator(f'[data-kind="{kind}"]')).to_have_count(0)
    expect(page.locator(PANEL).locator('[data-part="levels"] .lvrow[data-kind="mail"]')).to_have_count(0)
    ui_times.check(page.locator(PANEL))
    ui_width_check(page, width=PHONE)
    expect(chips.locator('[data-kind="mail"]')).to_have_count(0)


@linux_only
@pytest.mark.skipif(not (has("comms") and has("rounds")), reason="comms and rounds are not installed")
def test_a_failed_rounds_read_drops_only_the_rounds(full_shell, ui_contexts, ui_times, ui_width_check):
    page = ui_times.context(full_shell).pages[0]
    stubs = Activity(page)
    bound(stubs)
    stubs.name_read_status = 500
    thread = open_thread(page)
    expect(thread.locator('li[data-kind="foryou"]')).to_have_count(1)
    for kind in ("round", "question"):
        expect(thread.locator(f'li[data-kind="{kind}"]')).to_have_count(0)
    # rounds was never read, so its chip is left out, not counted as none.
    chips = activity_chips(page)
    expect(chips.locator('[data-kind="foryou"] .c')).to_have_text("1")
    expect(chips.locator('[data-kind="round"]')).to_have_count(0)
    expect(page.locator(PANEL).locator('[data-part="levels"] .lvrow[data-kind="round"]')).to_have_count(0)
    ui_times.check(page.locator(PANEL))
    ui_width_check(page, width=PHONE)
    expect(chips.locator('[data-kind="round"]')).to_have_count(0)


@linux_only
def test_a_small_install_draws_the_sessions_own_thread_and_reads_no_other_module(small_shell, ui_contexts, ui_times,
                                                                                ui_width_check):
    page = ui_times.context(small_shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    thread = open_thread(page)
    expect(thread.locator('li[data-kind="bg"]')).to_have_count(1)
    assert order(thread) == ["hook", "tools", "user", "assistant", "tools", "hook", "bg", "user", "assistant", "tools"]
    others = [url for url in asked if "/m/" in url and not any(f"/m/{own}/" in url for own in SMALL)]
    assert others == []
    ui_times.check(page.locator(PANEL))
    ui_width_check(page, width=PHONE)
    expect(thread.locator('li[data-kind="hook"]').first).to_be_visible()


@linux_only
def test_each_kinds_mark_is_drawn_in_its_kinds_colour(small_shell, ui_contexts, ui_times):
    page = ui_times.context(small_shell).pages[0]
    thread = open_thread(page)
    hook = thread.locator('li[data-kind="hook"] .mk').first
    colour, want = hook.evaluate("""node => {
        const probe = document.createElement('span');
        probe.style.color = 'var(--moxi-kind-2)';
        node.append(probe);
        const want = getComputedStyle(probe).color;
        probe.remove();
        return [getComputedStyle(node).backgroundColor, want];
    }""")
    assert colour == want
    ui_times.check(page.locator(PANEL))


@linux_only
def test_a_codex_threads_opening_hooks_are_drawn_once_in_the_start_item(small_shell, ui_contexts, ui_times):
    page = ui_times.context(small_shell).pages[0]
    thread = open_thread(page, route=f"codex/{tid(1)}")
    expect(thread.locator('li.msg[data-role="user"]')).to_have_count(1)
    hooks = thread.locator('li[data-kind="hook"]')
    expect(hooks).to_have_count(1)
    expect(hooks.first.locator(".mini")).to_contain_text(
        "Before turn 1, hooks gave the agent 2 injections · ")
    ui_times.check(page.locator(PANEL))
