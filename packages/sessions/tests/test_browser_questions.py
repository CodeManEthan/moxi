"""The five questions sessions' page is there to answer, each answered from the page the
way a person would, in a browser, through a real shell that starts sessions' real page
server:

1. What was I working in during the last hour?
2. Which session was it, and where did it stop?
3. Where is the one from last week?
4. How do I pick it up again?
5. Which session did I name X?

Each walk starts at the page's own address and reads only what the page shows. Each runs
twice: on a small install, which holds the core, ui and sessions and nothing else, and on
a full one, which holds every module of this environment but projects, whose `Project`
filter stands in `Folder`'s place (`test_browser_project_filter.py` walks it). The two
shells read the same
records, written with `moxi_sessions.testing` under each shell's own home, and a walk
keeps what the page showed at each step: the two installs must show the same, piece for
piece, but for the list's link to turns' page, which the full install shows on every step
of the list when it holds turns, and a session page's `Questions 0`, which it shows when it
holds launcher, comms and rounds; and the page must place no element that is not its own
or the kit's.

The records look like a few weeks of use: three folders; named and unnamed sessions;
sessions with a typed message and without; sessions a program started; subagents; a day
with more sessions than a day shows at first; sessions older than the days the list
opens with; and Codex and OpenCode sessions with the facts those harnesses record. Every
session is timed from the moment the test runs, a past day's at that day's noon in the zone
the shells' time setting names. The walks run in both of ui's time arrangements
(`ui_times`) and check the times the page draws.

What each harness's own pieces look like one by one is in the other browser files; these
are the walks through them.
"""

from __future__ import annotations

import re
import shutil
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

import pytest
import test_browser_list
from moxi import modules
from playwright.sync_api import expect

from moxi_sessions.testing import ClaudeTranscript, CodexRollout, OpenCodeDb, today_at
from test_browser_list import (ZONE, changed_at, clock_pattern, count_line, date_words, day_key, day_label, day_words,
                               env_of, filter_button, group, in_zone, keys, noon, open_list, row, sid, tid)
from test_browser_opened import open_row, opened

_ui_days = pytest.importorskip("moxi_ui.testing.days", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

PANEL = "#moxi-panel > moxi-sessions-page"
#: The modules a small install holds beside the core.
SMALL = ("sessions", "ui")

#: How many sessions the records hold, and how many of them are older than the seven days
#: the list opens with.
ALL = 29
EARLIER = 4
#: How many days back the days the list opens with are, and the days `Earlier` holds.
DAYS = (0, 1, 2, 3, 4, 5, 6)
OLDER_DAYS = (10, 12, 30)

# The sessions, by what the walks know them as.
TOOLTIPS, PARSER, SCRATCH, NIGHTLY = 1, 2, 3, 4
CHANGELOG, QUIET = 10, 11
YESTERDAY_PROGRAMS = (12, 13, 14)
RELEASE = 20
BUSY_DAY = tuple(range(20, 30))
OLDER, OLDEST, OLD_PROGRAM = 40, 41, 42
CODEX, CODEX_CHILD, CODEX_OLD = 1, 2, 3

TOOLTIPS_PROMPT = "Why does the tooltip flicker on hover?"
TOOLTIPS_REPLY = "Fixed: the hide timer is cleared when the pointer comes back."
PARSER_PROMPT = "Bump the parser and run the suite."
PARSER_REPLY = "Bumped; 212 tests pass."
SCRATCH_REPLY = "Sorted the three lists."
RELEASE_PROMPT = "Write the release notes for 0.4."
RELEASE_REPLY = "Drafted; two entries need a second look."
CODEX_REPLY = "Moved the two helpers and ran the checks."
OPENCODE_REPLY = "Renamed it in four files."

#: Words of the pieces today's records carry no fact for. None may show anywhere.
LEFT_OUT = re.compile(r"\b(running|working|busy|warm|cold|waiting|slot|held|turn \d|prompts|effort|Answer|"
                      r"Project|Comms|Cache|Cost|by hand)\b|\$")

#: The list's column labels, drawn whatever the records carry.
TABLE_WORDS = frozenset({"Session", "Folder", "State", "Last message", "Cache", "Harness", "Open"})
#: A stored session's state words, which say it is not running.
STORED_STATE = re.compile(r"^not running in Moxi(?: · \d+ subagents?)?$")

START_LINE = "This is the start of the session."

#: What the list's link to turns' page adds to a step: before the count, or alone where
#: no filter line is drawn.
TURNS_LINK = (["[a]", "Live sessions", "<moxi-ui-icon>"],)

#: What a page shows, top to bottom: each run of text, each control, each element with a
#: name of its own, and each row with the facts the list gave it. A slot shows what is
#: slotted into it, where the page put it.
SHOWN = """el => {
  const out = [];
  const walk = (node) => {
    if (node.nodeType === Node.TEXT_NODE) {
      const text = node.textContent.replace(/\\s+/g, " ").trim();
      if (text) out.push(text);
      return;
    }
    if (node.nodeType !== Node.ELEMENT_NODE || ["STYLE", "SCRIPT", "TEMPLATE"].includes(node.tagName)) return;
    const tag = node.tagName.toLowerCase();
    if (tag === "moxi-ui-row") {
      const facts = {};
      for (const name of node.getAttributeNames().sort()) {
        if (name !== "class" && name !== "style") facts[name] = node.getAttribute(name);
      }
      out.push("row " + JSON.stringify(facts));
      for (const child of node.childNodes) walk(child);
      return;
    }
    if (tag.includes("-")) out.push(`<${tag}>`);
    if (tag === "button" || tag === "a" || tag === "input") out.push(`[${tag}${node.placeholder ? " " + node.placeholder : ""}]`);
    if (tag === "slot") {
      const slotted = node.assignedNodes({ flatten: true });
      for (const child of (slotted.length ? slotted : node.childNodes)) walk(child);
      return;
    }
    for (const child of (node.shadowRoot ?? node).childNodes) walk(child);
  };
  walk(el);
  return out;
}"""


def without_turns_link(step: list[str]) -> list[str]:
    """`step` with the list's link to turns' page taken out, once; it must be there."""
    for link in TURNS_LINK:
        for at in range(len(step) - len(link) + 1):
            if step[at:at + len(link)] == link:
                return step[:at] + step[at + len(link):]
    raise AssertionError(f"no link to turns' page: {step}")


#: What the session page's `Questions 0` adds to a step, at the right of its first line,
#: where launcher, comms and rounds are installed.
QUESTIONS_BUTTON = ["[button]", "Questions", "0"]
#: The modules `Questions N` reads.
QUESTIONS_READ = ("launcher", "comms", "rounds")


def without_questions(step: list[str]) -> list[str]:
    """`step` with the session page's `Questions 0` taken out, once; it must be there."""
    for at in range(len(step) - len(QUESTIONS_BUTTON) + 1):
        if step[at:at + len(QUESTIONS_BUTTON)] == QUESTIONS_BUTTON:
            return step[:at] + step[at + len(QUESTIONS_BUTTON):]
    raise AssertionError(f"no Questions button: {step}")


def others() -> list[str]:
    """Every installed module a small install leaves out."""
    return [found.name for found in modules.scan() if found.name not in SMALL]


def day_word(at: float) -> str:
    """`today` or `yesterday`, as the page says the day of a moment of the last hour."""
    return "today" if shown_day(at) == shown_day(time.time()) else "yesterday"


def shown_day(at: float) -> str:
    """The day of a moment in the zone the shells' time setting names."""
    return datetime.fromtimestamp(at, ZoneInfo(ZONE)).date().isoformat()


def claude(root: Path, home: str, n: int, at: float, *, work_dir: str = "code/proj-a", name: str | None = None,
           typed: str | None = None, reply: str | None = "Done.", program: bool = False,
           subagents: tuple[tuple[str, str, str], ...] = (), took: float = 600) -> None:
    """A Claude Code session in `work_dir` under the home folder, last changed at `at`:
    started in a terminal or by a program, with a typed message only when `typed` gives
    one, and one subagent per `(kind, task, what it said last)`."""
    t = ClaudeTranscript(root, session_id=sid(n), cwd=f"{home}/{work_dir}",
                         project="-home-" + work_dir.replace("/", "-"), entrypoint="sdk-cli" if program else "cli",
                         start=at - took)
    if name is not None:
        t.title(name)
    t.title("a title the harness made", ai=True)
    if typed is not None:
        t.user(typed, origin="human")
    else:
        t.user("A message no person typed.")
    for k, (kind, task, said) in enumerate(subagents):
        sub = t.subagent(f"a0190b000000000{k + 1}", agent_type=kind, description=task)
        sub.user("look")
        sub.assistant(said)
    if reply is not None:
        t.assistant(reply)
    changed_at(t.write(), at)


def codex(root: Path, home: str, n: int, at: float, *, work_dir: str, reply: str, child: int | None = None) -> None:
    """A Codex thread last changed at `at`, with a thread it spawned when `child` names
    one."""
    rollout = CodexRollout(root, thread_id=tid(n), cwd=f"{home}/{work_dir}", start=at - 600)
    rollout.turn()
    rollout.user("Move the two helpers.")
    if child is not None:
        spawned = rollout.spawn(tid(child), "survey")
        spawned.turn()
        spawned.user("Survey the callers.")
        spawned.assistant("Four callers, all in one file.")
        changed_at(spawned.write(), at - 60)
    rollout.assistant(reply)
    rollout.turn_end()
    changed_at(rollout.write(), at)


def seed(env: dict[str, str], now: float) -> str:
    """Writes the records under the roots `env` names, timed from `now`. Returns the
    OpenCode session's id.

    * The last hour: a named session with a typed message, a reply and two subagents;
      an unnamed one with a typed message; one in which nobody typed; and one a program
      started two minutes ago, kept on today just after midnight.
    * Yesterday: two started in a terminal, three by a program, and a Codex thread that
      spawned another.
    * Two, four and five days back: a session or two each. Three days back: an OpenCode
      session.
    * Six days back: ten sessions, the oldest of them the named one the third walk looks
      for.
    * Older than the seven days the list opens with: ten, twelve and thirty days back,
      one of them Codex's, and one a program started.
    """
    home = env["HOME"]
    root = Path(env["CLAUDE_CONFIG_DIR"]) / "projects"
    claude(root, home, TOOLTIPS, now - 300, name="fix-tooltips", typed=TOOLTIPS_PROMPT, reply=TOOLTIPS_REPLY,
           took=2100, subagents=(("Explore", "Read the tooltip code", "The hide timer is never cleared."),
                                 ("general-purpose", "List the callers", "Found three callers.")))
    claude(root, home, PARSER, now - 1500, work_dir="code/proj-b", typed=PARSER_PROMPT, reply=PARSER_REPLY)
    claude(root, home, SCRATCH, now - 2700, work_dir="scratch", reply=SCRATCH_REPLY)
    claude(root, home, NIGHTLY, today_at(120, oldest_s=120, now=now, zone=ZONE), program=True, took=60)

    claude(root, home, CHANGELOG, noon(1).timestamp() + 1800, typed="Draft the changelog entry.")
    claude(root, home, QUIET, noon(1).timestamp(), work_dir="code/proj-b")
    for k, n in enumerate(YESTERDAY_PROGRAMS):
        claude(root, home, n, noon(1).timestamp() - 3600 * (k + 1), program=True, took=60)
    rollouts = Path(env["CODEX_HOME"]) / "sessions"
    codex(rollouts, home, CODEX, noon(1).timestamp() + 900, work_dir="code/proj-b", reply=CODEX_REPLY, child=CODEX_CHILD)

    claude(root, home, 15, noon(2).timestamp(), typed="Split the settings form.")
    claude(root, home, 16, noon(4).timestamp(), work_dir="scratch")
    claude(root, home, 17, noon(4).timestamp() + 1800, work_dir="code/proj-b", typed="Why is the build slow?")
    claude(root, home, 18, noon(5).timestamp(), typed="Add the missing index.")

    db = OpenCodeDb(Path(env["XDG_DATA_HOME"]) / "opencode", start=noon(3).timestamp() - 600)
    s = db.session(title="a title the harness made", work_dir=f"{home}/scratch")
    s.user("Rename the flag.")
    a = s.assistant()
    a.step(text=OPENCODE_REPLY, input_tokens=900, output=40)
    a.complete()
    db.write()

    claude(root, home, RELEASE, noon(6).timestamp(), work_dir="code/proj-b", name="release-notes",
           typed=RELEASE_PROMPT, reply=RELEASE_REPLY,
           subagents=(("Explore", "Read the merged changes", "Fourteen changes since 0.3."),))
    for k, n in enumerate(BUSY_DAY[1:], start=1):
        claude(root, home, n, noon(6).timestamp() + 600 * k, typed=f"Task {k}.")

    claude(root, home, OLDER, noon(10).timestamp(), work_dir="code/proj-b", typed="Try the new cache key.")
    codex(rollouts, home, CODEX_OLD, noon(12).timestamp(), work_dir="scratch", reply="Done.")
    claude(root, home, OLD_PROGRAM, noon(12).timestamp() - 3600, work_dir="code/proj-b", program=True, took=60)
    claude(root, home, OLDEST, noon(30).timestamp())
    return s.id


#: The day in `ZONE` the records were last written for, and the moment they were
#: timed from. Both are taken again when a midnight has passed since.
_SEEDED_DAY: list = []
_SEED_MOMENT: list = []


def seed_moment() -> float:
    """The moment the records now in both installs were timed from."""
    return _SEED_MOMENT[0]


def clear_records(env: dict[str, str]) -> None:
    """Take every seeded record out of the roots `env` names, for a fresh seed."""
    shutil.rmtree(Path(env["CLAUDE_CONFIG_DIR"]) / "projects", ignore_errors=True)
    shutil.rmtree(Path(env["CODEX_HOME"]) / "sessions", ignore_errors=True)
    data = Path(env["XDG_DATA_HOME"]) / "opencode"
    if data.exists():
        for path in data.glob("opencode.db*"):
            path.unlink()


@pytest.fixture(scope="module")
def moment() -> float:
    """The moment every record of both installs is timed from."""
    return time.time()


@pytest.fixture(scope="module")
def installs(ui_shells, tmp_path_factory, moment) -> dict:
    """The two shells, each over the same records under a home of its own: `small` leaves
    out every module but ui and sessions, `full` leaves out projects alone."""
    made = {}
    for name, leave_out in (("small", others()), ("full", ["projects"])):
        shell = ui_shells(leave_out=leave_out, **env_of(tmp_path_factory.mktemp(name)))
        # The days are cut in the zone the shell's time setting names, the one `noon` is in.
        in_zone(shell)
        shell.opencode = seed(shell.env, moment)
        made[name] = shell
    assert made["small"].opencode == made["full"].opencode
    _SEEDED_DAY[:] = [test_browser_list.DAYS.today()]
    _SEED_MOMENT[:] = [moment]
    return made


@pytest.fixture(autouse=True)
def records_on_page_day(installs, ui_days):
    """Keep the records and the page on one day: wait out a midnight that is close,
    and when the day is no longer the seeded one, take the shared anchor anew and
    write the records anew for it, so a day's name, its group and the counts all
    count from the day the page reads now."""
    type(ui_days)(zone=ZONE).wait_out_midnight()
    today = datetime.now(ZoneInfo(ZONE)).date()
    if _SEEDED_DAY and _SEEDED_DAY[0] == today:
        return
    test_browser_list.DAYS = _ui_days.Days(zone=ZONE)
    test_browser_list.DAYS.today()
    now = time.time()
    for shell in installs.values():
        clear_records(shell.env)
        shell.opencode = seed(shell.env, now)
    _SEEDED_DAY[:] = [today]
    _SEED_MOMENT[:] = [now]


@pytest.fixture
def on_both(installs, ui_contexts):
    """`on_both(walk, **context_args)` runs `walk(page, shell)` on the small install and
    on the full one, each in a context of its own. A walk returns what the page showed at
    each of its steps; the two must be the same but for the full install's link to turns'
    page and the session page's `Questions 0`, and hold no element that is not sessions'
    own or the kit's empty state, frame, icon, mark, row, segment and switch. Returns what
    was shown."""
    def run(walk, **context_args) -> list:
        seen = {}
        for name, shell in installs.items():
            page = ui_contexts(shell, **context_args).pages[0]
            try:
                seen[name] = walk(page, shell)
            except AssertionError as exc:
                exc.add_note(f"on the {name} install")
                raise
        full = seen["full"]
        for step in full:
            step[:] = [line for line in step
                       if line not in ("<moxi-sessions-waiting>", "<moxi-sessions-chat>")]
        scanned = {found.name for found in modules.scan()}
        if "turns" in scanned:
            full = [without_turns_link(step) if "<moxi-sessions-list>" in step else step for step in full]
        if set(QUESTIONS_READ) <= scanned:
            full = [without_questions(step) if "<moxi-sessions-thread>" in step else step for step in full]
        assert seen["small"] == full
        for step in seen["full"]:
            placed = {line for line in step if line.startswith("<")}
            assert placed <= {"<moxi-sessions-page>", "<moxi-sessions-list>", "<moxi-sessions-thread>",
                              "<moxi-ui-empty>", "<moxi-ui-frame>", "<moxi-ui-icon>", "<moxi-ui-mark>",
                              "<moxi-ui-row>", "<moxi-ui-segment>", "<moxi-ui-switch>"}, placed
            said = [line for line in step if not line.startswith("row ") and line not in TABLE_WORDS
                    and not STORED_STATE.match(line) and LEFT_OUT.search(line)]
            assert said == []
        return seen["full"]

    return run


def shown(page) -> list[str]:
    """What sessions' page shows now, top to bottom."""
    return page.locator(PANEL).evaluate(SHOWN)


def labels(view):
    return view.locator('section [data-line="label"]')


def label(days_ago: int) -> str:
    """A day's label in the list."""
    return ("Today", "Yesterday")[days_ago] if days_ago < 2 else day_label(days_ago)


def lines(det) -> list[str]:
    """The pieces an opened row shows, in order."""
    return det.locator(".r").evaluate_all("all => all.map((one) => one.dataset.line)")


def choose(view, key: str, name: str) -> None:
    """Pick `name` in the menu of the filter `key`."""
    filter_button(view, key).click()
    view.locator(f'[data-menu="{key}"]').get_by_role("menuitemradio", name=name).click()
    expect(view.locator(f'[data-menu="{key}"]')).to_have_count(0)


def clear(view) -> None:
    view.get_by_role("button", name="Clear").click()
    expect(count_line(view)).to_have_text(f"{ALL} sessions")


def test_the_small_install_holds_ui_and_sessions_and_the_full_one_all_but_projects(installs, ui_contexts):
    held = {}
    for name, shell in installs.items():
        page = ui_contexts(shell).pages[0]
        page.goto("/m/ui/modules")
        rows = page.locator("#moxi-panel moxi-ui-modules [data-group=installed] .item[data-module]")
        expect(rows.first).to_be_visible()
        # The core has a row of its own, which is no module of the scan.
        named = rows.evaluate_all("all => all.map((one) => one.dataset.module)")
        held[name] = sorted(set(named) - {"moxi"})
    assert held["small"] == sorted(SMALL)
    assert set(held["full"]) == {found.name for found in modules.scan()} - {"projects"}
    assert len(held["full"]) > len(held["small"])


def test_the_last_hours_work_is_under_active_recently_with_no_running_group_or_live_state(on_both, installs,
                                                                                         ui_times):
    for shell in installs.values():
        ui_times.apply(shell)
    clock = clock_pattern(ui_times)

    def walk(page, shell) -> list:
        view = open_list(page)
        expect(count_line(view)).to_have_text(f"{ALL} sessions")
        # The first group is the last hour's, newest first.
        expect(labels(view).first).to_have_text("Active recently")
        recent = group(view, "recent")
        assert keys(recent.locator("moxi-ui-row"), 3) == [f"claude/{sid(n)}" for n in (TOOLTIPS, PARSER, SCRATCH)]

        # A named session: its name, its folder, and what was typed last.
        named = row(view, "claude", sid(TOOLTIPS))
        expect(named.locator(".name")).to_have_text("fix-tooltips")
        expect(named.locator(".where")).to_have_text("proj-a")
        expect(named.locator(".c-state")).to_have_text(re.compile(r"^\s*not running in Moxi · 2 subagents\s*$"))
        expect(named.locator(".c-time")).to_have_text(re.compile(rf"^(?:yesterday )?{clock}$"))
        expect(named).to_have_attribute("said-by", "you")
        expect(named).to_have_attribute("rest", TOOLTIPS_PROMPT)
        # An unnamed one is told by its folder and when it started.
        unnamed = row(view, "claude", sid(PARSER))
        expect(unnamed.locator(".name")).to_have_text(
            re.compile(rf"^proj-b · started {day_word(seed_moment() - 2100)} {clock}$"))
        expect(unnamed).to_have_attribute("rest", PARSER_PROMPT)
        # One nobody typed in is its name alone: no reply stands in for a typed message.
        quiet = row(view, "claude", sid(SCRATCH))
        expect(quiet.locator(".name")).to_have_text(re.compile(r"^scratch · started "))
        expect(quiet).not_to_have_attribute("said-by", re.compile(""))
        expect(quiet.locator(".c-time")).to_be_empty()
        expect(view.get_by_text(SCRATCH_REPLY)).to_have_count(0)

        # What a program started in the last hour is not this group's: it is counted
        # under its own day.
        expect(row(view, "claude", sid(NIGHTLY))).to_have_count(0)
        today = group(view, shown_day(seed_moment()))
        expect(today.locator('[data-line="program"] span')).to_have_text("1 started by a program")

        # Nothing says what runs now: no group but the last hour's, the days and
        # `Earlier`, and no fact at a row's right end.
        named_groups = view.locator("section").evaluate_all("all => all.map((one) => one.dataset.group)")
        assert all(re.fullmatch(r"recent|earlier|\d{4}-\d\d-\d\d", key) for key in named_groups), named_groups
        expect(view.locator("moxi-ui-row[fact]")).to_have_count(0)
        expect(recent.locator("moxi-ui-row .c-state moxi-ui-mark")).to_have_count(3)
        for mark in recent.locator("moxi-ui-row .c-state moxi-ui-mark").all():
            expect(mark).to_have_attribute("state", "off")
        ui_times.check(view)
        return [shown(page)]

    on_both(walk, **ui_times.context_args)


def test_an_opened_row_says_which_session_it_was_and_where_it_stopped_without_the_open_turn(on_both, installs,
                                                                                           ui_times):
    for shell in installs.values():
        ui_times.apply(shell)
    clock = clock_pattern(ui_times)

    def walk(page, shell) -> list:
        view = open_list(page)
        # Two rows of the last hour, opened side by side to tell them apart.
        _, first = open_row(view, "claude", sid(TOOLTIPS))
        assert lines(first) == ["you", "reply", "subagents", "session", "resume"]
        expect(first.locator('[data-line="you"]')).to_have_text(
            re.compile(rf"^\s*You\s*(?:yesterday )?{clock}\s*" + re.escape(TOOLTIPS_PROMPT) + r"\s*$"))
        expect(first.locator('[data-line="reply"]')).to_have_text(
            re.compile(rf"^\s*Reply\s*(?:yesterday )?{clock}\s*" + re.escape(TOOLTIPS_REPLY) + r"\s*$"))
        subs = first.locator('[data-line="subagent"]')
        expect(subs).to_have_text([re.compile(r"List the callers.*general-purpose.*Found three callers\."),
                                   re.compile(r"Read the tooltip code.*Explore.*The hide timer is never cleared\.")])
        # The `Session` line is the harness, the model and the span, and no more.
        expect(first.locator('[data-line="session"]')).to_have_text(
            re.compile(r"^\s*Session\s*claude · [^·]+ · [^·]+ to [^·]+$"))

        _, second = open_row(view, "claude", sid(SCRATCH))
        assert lines(second) == ["reply", "session", "resume"]
        expect(second.locator('[data-line="reply"]')).to_contain_text(SCRATCH_REPLY)
        expect(view.locator("moxi-ui-row[open]")).to_have_count(2)
        ui_times.check(view)
        step_one = shown(page)

        # A Codex thread and an OpenCode session say where they stopped with what their
        # records carry: the reply, and the thread Codex spawned.
        _, thread = open_row(view, "codex", tid(CODEX))
        assert lines(thread) == ["reply", "subagents", "session", "resume"]
        expect(thread.locator('[data-line="reply"]')).to_contain_text(CODEX_REPLY)
        expect(thread.locator('[data-line="subagent"]')).to_have_text(re.compile(r"Four callers, all in one file\."))
        expect(thread.locator('[data-line="session"]')).to_have_text(re.compile(r"^\s*Session\s*codex · "))
        _, other = open_row(view, "opencode", shell.opencode)
        assert lines(other) == ["reply", "session", "resume"]
        expect(other.locator('[data-line="reply"]')).to_contain_text(OPENCODE_REPLY)
        expect(other.locator('[data-line="session"]')).to_have_text(re.compile(r"^\s*Session\s*opencode · "))

        # Each opened row ends with the same two acts, and none offers more.
        for det in (first, second, thread, other):
            expect(det.locator(".foot > *")).to_have_text(["Open", "Copy id"])
            expect(det.get_by_role("button")).to_have_text(["Copy", "Copy id"])
        ui_times.check(view)
        return [step_one, shown(page)]

    on_both(walk, **ui_times.context_args)


def eleven_fifty(times) -> str:
    """11:50 in the arrangement's clock: when a session set at noon was started."""
    return "11:50 AM" if times.clock == "12-hour" else "11:50"


def test_last_weeks_session_is_found_by_day_filter_and_id_but_not_by_a_project(on_both, installs, ui_times):
    for shell in installs.values():
        ui_times.apply(shell)

    def walk(page, shell) -> list:
        steps = []
        view = open_list(page)
        expect(count_line(view)).to_have_text(f"{ALL} sessions")

        # By day: the days run newest first under the last hour's group, then `Earlier`.
        expect(labels(view)).to_have_text(["Active recently", *map(label, DAYS), "Earlier"])
        # Six days back was a busy day: it shows its newest eight, and `Show` the rest,
        # where the named session is.
        day = group(view, day_key(6))
        target = row(view, "claude", sid(RELEASE))
        assert keys(day.locator("moxi-ui-row"), 8) == [f"claude/{sid(n)}" for n in reversed(BUSY_DAY[2:])]
        expect(day.locator('[data-line="more"] span')).to_have_text("2 more")
        day.locator('[data-line="more"]').get_by_role("button", name="Show").click()
        expect(day.locator("moxi-ui-row")).to_have_count(10)
        expect(target.locator(".name")).to_have_text("release-notes")
        expect(target.locator(".where")).to_have_text("proj-b")
        expect(target.locator(".c-state")).to_have_text(re.compile(r"^\s*not running in Moxi · 1 subagent\s*$"))
        expect(target).to_have_attribute("rest", RELEASE_PROMPT)
        steps.append(shown(page))

        # What programs started yesterday is one line under the day, opened and shut.
        yesterday = group(view, day_key(1))
        assert keys(yesterday.locator("moxi-ui-row"), 3) == [f"claude/{sid(CHANGELOG)}", f"codex/{tid(CODEX)}",
                                                             f"claude/{sid(QUIET)}"]
        line = yesterday.locator('[data-line="program"]')
        expect(line.locator("span")).to_have_text("3 started by a program")
        line.get_by_role("button", name="Show").click()
        assert keys(yesterday.locator("moxi-ui-row"), 6)[3:] == [f"claude/{sid(n)}" for n in YESTERDAY_PROGRAMS]
        steps.append(shown(page))
        line.get_by_role("button", name="Hide").click()
        expect(yesterday.locator("moxi-ui-row")).to_have_count(3)

        # Older than that: `Earlier` says how many and how far back, and brings its days.
        earlier = group(view, "earlier")
        expect(earlier.locator('[data-line="earlier"] span')).to_have_text(
            f"{EARLIER} sessions, back to {date_words(30)}")
        earlier.get_by_role("button", name="Show").click()
        expect(labels(view)).to_have_text(["Active recently", *map(label, DAYS + OLDER_DAYS)])
        expect(row(view, "codex", tid(CODEX_OLD)).locator(".name")).to_have_text(
            re.compile(rf"^scratch · started {re.escape(date_words(12))} "))
        ui_times.check(view)
        expect(group(view, day_key(12)).locator('[data-line="program"] span')).to_have_text("1 started by a program")
        steps.append(shown(page))

        # By filter, each saying how many of all it leaves.
        choose(view, "folder", "proj-b")
        expect(count_line(view)).to_have_text(f"7 of {ALL} sessions")
        expect(target).to_be_visible()
        steps.append(shown(page))
        choose(view, "harness", "Codex")
        expect(count_line(view)).to_have_text(f"1 of {ALL} sessions")
        assert keys(view.locator("moxi-ui-row"), 1) == [f"codex/{tid(CODEX)}"]
        clear(view)
        choose(view, "harness", "OpenCode")
        assert keys(view.locator("moxi-ui-row"), 1) == [f"opencode/{shell.opencode}"]
        expect(labels(view)).to_have_text([day_label(3)])
        clear(view)
        choose(view, "when", "Last 7 days")
        expect(count_line(view)).to_have_text(f"{ALL - EARLIER} of {ALL} sessions")
        expect(group(view, "earlier")).to_have_count(0)
        steps.append(shown(page))
        clear(view)
        # There are three filters; without projects the first is by folder.
        expect(view.locator("[data-filter]")).to_have_count(3)
        expect(view.locator('[data-part="filters"]')).to_have_text(
            re.compile(r"^\s*Folder\s*all.*Harness\s*all.*When\s*any time▾?\s*$", re.S))
        expect(view.locator('[data-part="summary"]')).to_have_text(f"{ALL} sessions")
        expect(view.locator('[data-part="acts"]').get_by_role("button", name="Upload")).to_be_visible()

        # By the find field: a folder's name, then an id; a session a program started
        # weeks ago is found by its id too.
        field = view.get_by_label("Find a session")
        expect(field).to_have_attribute("placeholder", "Find a session by its name, id or folder")
        field.fill("scratch")
        expect(count_line(view)).to_have_text(f"4 of {ALL} sessions")
        field.fill(sid(RELEASE))
        expect(count_line(view)).to_have_text(f"1 of {ALL} sessions")
        found = view.locator("moxi-ui-row")
        expect(found).to_have_attribute("data-key", f"claude/{sid(RELEASE)}")
        expect(found.locator(".name")).to_have_text("release-notes")
        expect(found).to_have_attribute("time", f"{day_words(6)} {eleven_fifty(ui_times)}")
        steps.append(shown(page))
        field.fill(sid(OLD_PROGRAM))
        expect(found).to_have_attribute("data-key", f"claude/{sid(OLD_PROGRAM)}")
        expect(found).to_have_attribute("name", re.compile(rf"^proj-b · started {re.escape(date_words(12))} "))
        ui_times.check(view)
        steps.append(shown(page))
        return steps

    on_both(walk, **ui_times.context_args)


def test_a_session_is_found_by_the_name_typed_for_it_and_never_by_what_was_said_in_it(on_both, installs, ui_times):
    for shell in installs.values():
        ui_times.apply(shell)

    def walk(page, shell) -> list:
        steps = []
        view = open_list(page)
        expect(count_line(view)).to_have_text(f"{ALL} sessions")
        field = view.get_by_label("Find a session")
        expect(field).to_have_attribute("placeholder", "Find a session by its name, id or folder")
        found = view.locator("moxi-ui-row")

        # Part of a name, in any case, finds the session named so, however old it is.
        field.fill("NOTES")
        expect(count_line(view)).to_have_text(f"1 of {ALL} sessions")
        expect(found).to_have_attribute("data-key", f"claude/{sid(RELEASE)}")
        expect(found.locator(".name")).to_have_text("release-notes")
        expect(found).to_have_attribute("time", f"{day_words(6)} {eleven_fifty(ui_times)}")
        ui_times.check(view)
        steps.append(shown(page))
        field.fill("fix-tool")
        expect(found).to_have_attribute("data-key", f"claude/{sid(TOOLTIPS)}")
        expect(found.locator(".name")).to_have_text("fix-tooltips")
        expect(count_line(view)).to_have_text(f"1 of {ALL} sessions")
        steps.append(shown(page))

        # What was typed or answered in a session is not looked through, nor a title the
        # harness made up for it.
        for words in ("release notes for", "tooltip flicker", "Bumped", "a title the harness"):
            field.fill(words)
            expect(count_line(view)).to_have_text(f"0 of {ALL} sessions")
            expect(view.locator('[data-line="empty"]')).to_have_text("No sessions match.")
        steps.append(shown(page))
        return steps

    on_both(walk, **ui_times.context_args)


def test_a_session_is_picked_up_by_its_copied_resume_command_or_read_in_full_with_no_resume_act(
        on_both, installs, ui_browser, ui_times):
    settled = pytest.importorskip("moxi_ui.testing.browser").settled
    clipboard = ui_browser.browser_type.name == "chromium"
    for shell in installs.values():
        ui_times.apply(shell)

    def walk(page, shell) -> list:
        steps = []
        view = open_list(page)
        home = "~"
        for harness, session, command, where in (
                ("claude", sid(TOOLTIPS), f"claude --resume {sid(TOOLTIPS)}", f"run it in {home}/code/proj-a"),
                ("codex", tid(CODEX), f"codex resume {tid(CODEX)}", None),
                ("opencode", shell.opencode, f"opencode --session {shell.opencode}", f"run it in {home}/scratch")):
            _, det = open_row(view, harness, session)
            resume = det.locator('[data-line="resume"]')
            expect(resume.locator("code")).to_have_text(command)
            expect(resume.locator('[data-line="where"]')).to_have_text([] if where is None else [where])
            copy = resume.get_by_role("button")
            expect(copy).to_have_text("Copy")
            if clipboard:
                copy.click()
                expect(copy).to_have_text("Copied")
                assert page.evaluate("navigator.clipboard.readText()") == command
                expect(copy).to_have_text("Copy")
        ui_times.check(view)
        steps.append(shown(page))

        # Or it is read in full first: the transcript, under the name the list gave it.
        det = opened(row(view, "claude", sid(TOOLTIPS)))
        det.get_by_role("link", name="Open", exact=True).click()
        expect(page).to_have_url(re.compile(rf"/m/sessions/claude/{sid(TOOLTIPS)}$"))
        panel = page.locator(PANEL)
        head = panel.locator('[data-part="head"]')
        expect(head.locator('[data-line="name"]')).to_have_text("fix-tooltips")
        expect(head.locator('[data-line="where"]')).to_have_text("proj-a")
        expect(head.locator('[data-line="session"]')).to_have_text(
            re.compile(rf"^claude · [^·]+ · started {day_word(seed_moment() - 2400)} {clock_pattern(ui_times)} · 1 prompt$"))
        window = panel.locator('[data-part="window"]')
        expect(window).to_contain_text(TOOLTIPS_PROMPT)
        expect(window).to_contain_text(TOOLTIPS_REPLY)
        expect(panel.locator('[data-part="subagents"]')).to_contain_text("Read the tooltip code")
        # The header's acts are the way back, `Refresh`, `Questions 0` where launcher,
        # comms and rounds are installed, `Details`, `Copy id`, the resume command's
        # `Copy`, and after the Activity line's chips `Levels` (open at the desk, so `Hide
        # levels`) and `Just the chat`.
        asks = page.evaluate("async (names) => { const { installed } = await import('/m/ui/client.js');"
                             " return names.every((name) => installed(name)); }", list(QUESTIONS_READ))
        expect(head.locator('[data-line="crumb"], [data-part="tools"]').get_by_role("button")).to_have_text(
            ["Refresh", *(["Questions 0"] if asks else []), "Details", "Copy id", "Copy"])
        expect(head.locator('[data-part="activity"] .end').get_by_role("button")).to_have_text(
            [re.compile(r"^(Hide levels|Levels)$"), "Just the chat"])
        # Where the turns reach the start, a full install, whose launcher launched none of
        # these, says the session was started by hand; the small one can't know.
        start = window.locator('[data-line="start"]')
        launcher = page.evaluate("async () => (await import('/m/ui/client.js')).installed('launcher')")
        expect(start).to_have_text(re.compile(r"^Started .* in proj-a, by hand$") if launcher else START_LINE)
        settled(page)
        expect(head.locator('[data-line="usage"]')).to_have_count(0)
        ui_times.check(panel)
        steps.append([line for line in shown(page) if line != START_LINE and not line.endswith(", by hand")])

        # And back, to the list from its top.
        head.get_by_role("link", name="Sessions").click()
        expect(page).to_have_url(re.compile(r"/m/sessions/$"))
        view = page.locator(f"{PANEL} moxi-sessions-list")
        expect(count_line(view)).to_have_text(f"{ALL} sessions")
        expect(view.locator("moxi-ui-row[open]")).to_have_count(0)
        ui_times.check(view)
        steps.append(shown(page))
        return steps

    seen = on_both(walk, **ui_times.context_args,
                   **({"permissions": ["clipboard-read", "clipboard-write"]} if clipboard else {}))
    for step in seen:
        assert not any(re.search(r"\bResume\b", line) and line != "Resume" for line in step)
        assert step.count("Resume") == sum(1 for line in step if line.startswith(("claude --resume ", "codex resume ",
                                                                                 "opencode --session ")))
