"""The group of older sessions at the foot of the Sessions list, through the page server
and the shell. The states of its folders are hard to seed with a walk, so `/api/archived`
answers from a stand-in, with made-up folders and sessions; the real route stands where a
test says so.

Opening one goes through the real page server: a made-up folder kept for older sessions
is set up for the shell, and its session is read from there, in place and on its own
page. A folder that doesn't answer, a server that knows no key for older sessions, and
shells that couldn't all be read are stand-ins of the route that answers them."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect

from moxi_sessions.testing import ClaudeTranscript
from test_browser_list import claude, env_of, group, open_list, row, sid
from test_browser_opened import open_row
from test_browser_typed import typed_shell  # noqa: F401 -- the shell with prompt matches, as a fixture

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]

ARCHIVED = re.compile(r"/m/sessions/api/archived(\?|$)")
ONE = "/mnt/backup/claude-projects"
TWO = "E:\\codex-sessions-kept-from-the-old-laptop-before-it-was-wiped"
LONG = "/srv/storage/kept-sessions/" + "a-very-long-folder-name-without-any-spaces-" * 3 + "end"
DAY_S = 86_400


def older_row(n: int, at: float, **over) -> dict:
    return {
        "harness": "claude", "session": f"0190d000-0000-7000-8000-{n:012d}", "path": f"{ONE}/p/{n}.jsonl",
        "changed": at, "size": 100, "subagents": 0, "folder": "/work/atlas", "started": at - 600,
        "by_program": None, "name": None, "model": None, "activity": None, "prompt": None, "recent": False,
        "held_in": "archive", "is_cloud": False, "link": None, "gaps": [], "not_downloaded": False,
        "project": None, **over,
    }


def kept(root: str, harness: str = "claude", **over) -> dict:
    return {"root": root, "harness": harness, "state": "ready", "reason": None, "read": 0,
            "at": time.time() - DAY_S, "unreadable": 0, **over}


def answer(places: list[dict], *, count: int = 2, rows: list[dict] | None = None, program: int = 0,
           compressed: int = 0, before: str | None = None) -> dict:
    now = time.time()
    if rows is None:
        rows = [older_row(n, now - (40 + n) * DAY_S, name="tooltips for the chart" if n == 1 else None)
                for n in range(1, min(count, 30) + 1)]
    return {"count": count, "oldest": now - 200 * DAY_S if count else None, "rows": rows, "before": before,
            "compressed": compressed, "program": {"count": program}, "folders": places}


def _answers() -> dict[str, dict | None]:
    counted = kept(ONE, count=2)
    return {
        "closed-one": answer([counted]),
        "closed-two": answer([kept(ONE, count=1), kept(TWO, "codex", count=1)]),
        "open-one": answer([counted]),
        "open-two": answer([kept(ONE, count=1), kept(TWO, "codex", count=1)]),
        "open-more": answer([kept(ONE, count=39)], count=31, program=8, before="p1",
                            rows=[older_row(n, time.time() - (40 + n) * DAY_S, not_downloaded=n == 2,
                                            subagents=2 if n == 3 else 0) for n in range(1, 31)]),
        "reading": answer([kept(ONE, state="reading", at=None, read=2400, count=0)], count=0, rows=[]),
        "offline-read": answer([kept(ONE, state="offline", reason="no answer", count=2)]),
        "offline-never": answer([kept(ONE, count=2), kept(TWO, "codex", state="offline", at=None, count=0)]),
        "parts": answer([kept(ONE, unreadable=3, count=2)], compressed=12),
        "empty": answer([kept(ONE, count=0)], count=0, rows=[]),
        "program-only": answer([kept(ONE, count=8)], count=0, rows=[], program=8),
        "long": answer([kept(LONG, count=1), kept(TWO, "codex", count=1)]),
        "none": answer([], count=0, rows=[]),
        "no-route": None,
    }


ANSWERS = _answers()
ROUTES = {case: f"#older-{case}" for case in ANSWERS}
TYPED_LINE = "Check the checkout notes from the spring sprint."
#: The finds: matches in the list, in the prompts and in the group; and in the group alone.
FINDS = {"find-all": "?find=checkout#older-find-all", "find-older": "?find=quartz#older-find-older"}
OTHER = {
    "find-all": answer([kept(ONE, count=2)], rows=[
        older_row(1, time.time() - 41 * DAY_S, name="checkout of the old shop"),
        older_row(2, time.time() - 42 * DAY_S, typed={"at": time.time() - 42 * DAY_S, "text": TYPED_LINE})]),
    "find-older": answer([kept(ONE, count=1)], count=1, rows=[older_row(3, time.time() - 43 * DAY_S, name="quartz clock")]),
    "deep": answer([kept(ONE, count=70)], count=70, before="p1"),
}


@pytest.fixture(scope="module")
def older_shell(ui_shells, tmp_path_factory):
    shell = ui_shells(**env_of(tmp_path_factory.mktemp("older-sessions")))
    root = Path(shell.env["CLAUDE_CONFIG_DIR"]) / "projects"
    claude(root, 1, time.time() - 600, name="Checkout layout", work_dir="storefront")
    claude(root, 2, time.time() - 1200, name="Copy review", work_dir="editor")
    return shell


@pytest.fixture(scope="module")
def empty_shell(ui_shells, tmp_path_factory):
    """A machine with no live session."""
    return ui_shells(**env_of(tmp_path_factory.mktemp("older-no-live")))


def stand_in(page, case: str, asked: list[str] | None = None) -> None:
    def fulfil(route):
        if asked is not None:
            asked.append(route.request.url)
        value = {**ANSWERS, **OTHER}[case]
        if value is None:
            route.fulfill(status=404, json={"detail": "Not Found"})
            return
        if "kind=program" in route.request.url:
            value = {**value, "rows": [older_row(90 + n, time.time() - (50 + n) * DAY_S, by_program=True)
                                       for n in range(3)], "before": None}
        elif "before=p1" in route.request.url and case == "deep":
            value = {**value, "rows": [older_row(100 + n, time.time() - (80 + n) * DAY_S) for n in range(30)],
                     "before": "p2"}
        elif "before=" in route.request.url:
            value = {**value, "rows": [older_row(70, time.time() - 300 * DAY_S)], "before": None}
        route.fulfill(status=200, json=value)

    page.route(ARCHIVED, fulfil)


@pytest.fixture
def case() -> str | None:
    """No stand-in: the real route answers."""
    return None


@pytest.fixture
def ui_contexts(ui_contexts, case):
    """Apply the same stand-in to the fresh contexts used for pictures."""
    def seeded(*args, **kwargs):
        context = ui_contexts(*args, **kwargs)
        if case is not None and (case == "no-live" or case in ANSWERS or case in OTHER):
            stand_in(context.pages[0], "closed-one" if case == "no-live" else case)
        elif case is not None:
            kept_stand_in(context.pages[0], args[0], case)
        return context

    return seeded


def page_words(view) -> str:
    """The page's own words: the list's text without the folders' paths."""
    text = view.inner_text()
    for path in (ONE, TWO, LONG):
        text = text.replace(path, "")
    return text


@pytest.mark.render
@pytest.mark.parametrize("case", ROUTES)
@pytest.mark.parametrize("width", [1280, 390])
def test_the_older_group_at_the_foot_of_the_list(older_shell, ui_contexts, ui_render, case, width):
    page = ui_contexts(older_shell, viewport={"width": width, "height": 900}).pages[0]
    with page.expect_response(ARCHIVED):
        view = open_list(page, ROUTES[case])
    expect(row(view, "claude", sid(1))).to_be_visible()
    older = group(view, "archived")
    if case in ("none", "no-route"):
        expect(older).to_have_count(0)
        expect(view.get_by_text("Older sessions", exact=False)).to_have_count(0)
        return
    heading = older.locator('[data-line="label"]')
    show = older.locator('[data-action="older"]')
    if case in ("closed-one", "open-one", "offline-read", "parts", "program-only", "offline-never"):
        # A folder that holds none of the group's sessions is not named.
        expect(heading).to_have_text(f"Older sessions, kept in {ONE}")
    elif case in ("closed-two", "open-two", "long"):
        expect(heading).to_have_text("Older sessions, kept in 2 other folders")
    lines = {
        "reading": "Reading the folder, 2,400 files so far",
        "offline-read": re.compile(rf"^{re.escape(ONE)} isn't answering; its sessions are listed as they were on "),
        "offline-never": f"{TWO} isn't answering, so its sessions can't be listed yet",
        "empty": "No sessions beyond the ones in the list above",
    }
    if case in lines:
        expect(older.locator('[data-line^="older-"]').first).to_have_text(lines[case])
    if case == "parts":
        expect(older.locator('[data-line="older-unread"]')).to_have_text(f"Moxi couldn't read 3 parts of {ONE}")
        expect(older.locator('[data-line="older-compressed"]')).to_have_text(
            "12 Codex sessions there are compressed and not listed")
    if case == "closed-two":
        expect(older.locator('[data-line="older"]')).to_contain_text(f"in {ONE} and {TWO}")
    if case == "program-only":
        expect(older.locator('[data-line="older"]')).to_have_text(re.compile(r"^8 started by a program"))
        expect(older.get_by_text(re.compile(r"\b0 sessions"))).to_have_count(0)
    if case.startswith("open"):
        show.click()
        expect(show).to_have_count(0)
        expect(older.locator("moxi-ui-row").first).to_be_visible()
        if case == "open-two":
            expect(older.locator('[data-line="group-note"]')).to_have_text(f"in {ONE} and {TWO}")
        if case == "open-more":
            rows = older.locator("moxi-ui-row")
            expect(rows).to_have_count(30)
            second = rows.nth(1).locator(".c-state")
            expect(second).to_have_text(re.compile(r"not running in Moxi · not downloaded"))
            expect(rows.nth(2).locator(".c-state")).to_have_text(re.compile(r"· 2 subagents"))
            expect(rows.first.locator(".c-time")).not_to_be_empty()
            expect(older.locator('[data-line="more"]')).to_contain_text("1 more")
            older.locator('[data-action="more"]').click()
            expect(rows).to_have_count(31)
            older.locator('[data-action="program"]').click()
            expect(rows).to_have_count(34)
    if case == "long":
        page.wait_for_function("() => document.documentElement.scrollWidth <= innerWidth")
    for text in (page_words(view),):
        assert not re.search(r"archiv", text, re.IGNORECASE), text
    ui_render(page, module="sessions", route=ROUTES[case])


def test_the_group_is_asked_after_the_list_and_none_is_drawn_with_nothing_set_up(older_shell, ui_contexts):
    page = ui_contexts(older_shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url) if "/m/sessions/api/" in request.url else None)
    with page.expect_response(ARCHIVED) as reply:
        view = open_list(page)
    # The real route: no folder is set up, so it names none and no group is drawn.
    assert reply.value.status == 200, reply.value.text()
    assert reply.value.json()["folders"] == []
    assert "archived=1" in reply.value.url
    expect(row(view, "claude", sid(1))).to_be_visible()
    expect(group(view, "archived")).to_have_count(0)
    lists = [n for n, url in enumerate(asked) if "/api/list" in url]
    older = [n for n, url in enumerate(asked) if "/api/archived" in url]
    assert lists and older and lists[0] < older[0]


def chip_place(view, key: str) -> dict:
    """Where a group's count chip stands against its heading's words: the words' last line
    box and the chip's box."""
    head = group(view, key).locator(".moxi-section-head")
    expect(head.locator('[data-line="group-count"]')).to_be_visible()
    return head.evaluate("""(head) => {
      const label = head.querySelector('h2'), chip = head.querySelector('[data-line="group-count"]');
      const range = document.createRange();
      range.selectNodeContents(label);
      const lines = [...range.getClientRects()].filter((box) => box.width > 0);
      const last = lines[lines.length - 1], box = chip.getBoundingClientRect();
      return {lastTop: last.top, lastBottom: last.bottom, lastRight: last.right, top: box.top,
              bottom: box.bottom, left: box.left, right: box.right, width: head.clientWidth,
              headLeft: head.getBoundingClientRect().left};
    }""")


@pytest.mark.parametrize("case", ["open-two", "closed-one", "long"])
def test_the_count_of_the_older_group_follows_its_heading_at_390(older_shell, ui_contexts, case):
    page = ui_contexts(older_shell, viewport={"width": 390, "height": 900}).pages[0]
    view = open_list(page, ROUTES[case])
    expect(group(view, "archived").locator('[data-line="label"]')).to_contain_text("Older sessions")
    for key in ("recent", "archived"):
        place = chip_place(view, key)
        # On the line of the heading's last words, after them, inside the column.
        assert place["top"] < place["lastBottom"] and place["bottom"] > place["lastTop"], (key, place)
        assert place["left"] >= place["lastRight"], (key, place)
        assert place["right"] <= place["headLeft"] + place["width"] + 0.5, (key, place)


@pytest.mark.render
@pytest.mark.parametrize("case", ["no-live"])
def test_no_live_session_but_older_ones(empty_shell, ui_contexts, ui_render, case):
    page = ui_contexts(empty_shell, viewport={"width": 1280, "height": 900}).pages[0]
    view = open_list(page, "#older-no-live")
    older = group(view, "archived")
    expect(older.locator('[data-line="label"]')).to_have_text(f"Older sessions, kept in {ONE}")
    expect(view.get_by_role("textbox", name="Find a session")).to_be_visible()
    expect(view.get_by_text("No sessions yet.", exact=True)).to_have_count(0)
    ui_render(page, module="sessions", route="#older-no-live")


def test_no_live_session_and_no_older_ones_keeps_the_empty_state(empty_shell, ui_contexts):
    page = ui_contexts(empty_shell).pages[0]
    stand_in(page, "none")
    with page.expect_response(ARCHIVED):
        view = open_list(page)
    expect(view.locator('[data-line="empty"]')).to_be_visible()
    expect(group(view, "archived")).to_have_count(0)


@pytest.mark.render
@pytest.mark.parametrize("case", FINDS)
def test_a_find_looks_through_the_older_sessions_too(typed_shell, ui_contexts, ui_render, case):  # noqa: F811 -- the fixture
    page = ui_contexts(typed_shell, viewport={"width": 1280, "height": 900}).pages[0]
    events: list[str] = []
    page.on("request", lambda request: events.append(f"ask {request.url}") if "/api/" in request.url else None)
    page.on("response", lambda response: events.append(f"answer {response.url}") if "/api/" in response.url else None)
    view = open_list(page, FINDS[case])
    older = group(view, "archived")
    expect(older.locator('[data-line="label"]')).to_have_text(f"Older sessions, kept in {ONE}")
    # A find opens the group without a press.
    expect(older.locator('[data-action="older"]')).to_have_count(0)
    if case == "find-all":
        expect(view.get_by_role("table", name="Sessions found", exact=True)).to_be_visible()
        expect(view.get_by_role("table", name="In your prompts", exact=True)).to_be_visible()
        expect(older.locator("moxi-ui-row")).to_have_count(2)
        expect(older.get_by_text(f"You typed: {TYPED_LINE}", exact=True)).to_be_visible()
        expect(older.locator("b").first).to_have_text("checkout")
    else:
        expect(older.locator("moxi-ui-row")).to_have_count(1)
        expect(view.get_by_text("No sessions match.", exact=True)).to_have_count(0)
    # The group's first ask waits for the list's first answer, find in the address or not.
    first_list = next(n for n, line in enumerate(events) if line.startswith("answer") and "/api/list" in line)
    first_older = next(n for n, line in enumerate(events) if line.startswith("ask") and "/api/archived" in line)
    assert first_list < first_older, events
    assert "typed=1" in events[first_older]
    assert not re.search(r"archiv", page_words(view), re.IGNORECASE)
    ui_render(page, module="sessions", route=FINDS[case])


@pytest.mark.parametrize("case", ["deep"])
def test_the_address_holds_how_far_the_group_was_opened(older_shell, ui_contexts, case):
    page = ui_contexts(older_shell, viewport={"width": 1280, "height": 900}).pages[0]
    view = open_list(page, "?more=archived:2")
    older = group(view, "archived")
    expect(older.locator("moxi-ui-row")).to_have_count(60)
    expect(older.locator('[data-line="more"]')).to_contain_text("10 more")
    older.locator('[data-action="more"]').click()
    expect(page).to_have_url(re.compile(r"\?more=archived:3$"))


@pytest.mark.parametrize("case", ["closed-one"])
def test_a_later_read_of_the_list_keeps_the_group_open(older_shell, ui_contexts, case):
    page = ui_contexts(older_shell, viewport={"width": 1280, "height": 900}).pages[0]
    view = open_list(page)
    older = group(view, "archived")
    older.locator('[data-action="older"]').click()
    expect(older.locator("moxi-ui-row")).to_have_count(2)
    expect(page).to_have_url(re.compile(r"\?more=archived:1$"))
    with page.expect_response(ARCHIVED):
        # The tab shown again reads the list, and the group after it.
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(older.locator("moxi-ui-row")).to_have_count(2)
    expect(older.locator('[data-action="older"]')).to_have_count(0)


# -- opening one ----------------------------------------------------------------------------

#: The older session, kept only in the folder set up for older sessions, and its subagent.
KEPT_SID = "0190d000-0000-7000-8000-00000000a001"
KEPT_AGENT = "a0190d0000000001"
KEPT_NAME = "chart tooltips from the spring"
PANEL = "#moxi-panel > moxi-sessions-page"
SESSION_READS = re.compile(r"/m/sessions/api/(window|subagents|session|shells)\?")
PAST = "**/m/launcher/api/sessions?session=*"
#: What a folder that doesn't answer makes the page server say.
AWAY = f"{ONE} isn't answering. The session is kept there; try again when it is back."
KEPT_ROUTES = {case: f"claude/{KEPT_SID}#older-{case}" for case in ("kept", "shells-unread", "away")}
#: The group opened, with the older session's row; the address keeps no row opened in place.
OPENED_ROUTE = "?more=archived:1#older-opened-row"


def kept_session(root: Path, at: float) -> None:
    """The older session: a named Claude Code session of twelve turns, with a subagent."""
    t = ClaudeTranscript(root, session_id=KEPT_SID, cwd="/work/atlas", project="-work-atlas", start=at - 3600)
    t.title(KEPT_NAME)
    for n in range(12):
        t.user(f"older turn {n}", origin="human")
        t.assistant(f"older reply {n}")
    # No description: its words would run past the row at 390 px in a wide face.
    sub = t.subagent(KEPT_AGENT, agent_type="Explore", description=None)
    sub.user("look")
    sub.assistant("looked at it")
    t.write()


@pytest.fixture(scope="module")
def kept_shell(ui_shells, tmp_path_factory):
    """Two live sessions, and one older session in a folder set up for older sessions."""
    base = tmp_path_factory.mktemp("older-kept")
    kept_dir = base / "old-claude-projects"
    config = base / "config-home"
    (config / "sessions").mkdir(parents=True)
    (config / "sessions" / "config.toml").write_text(f"[claude]\narchives = [{json.dumps(str(kept_dir))}]\n",
                                                   encoding="utf-8")
    options = env_of(base)
    options["env"]["MOXI_SESSIONS_CONFIG_HOME"] = str(config)
    shell = ui_shells(**options)
    root = Path(shell.env["CLAUDE_CONFIG_DIR"]) / "projects"
    claude(root, 1, time.time() - 600, name="Checkout layout", work_dir="storefront")
    claude(root, 2, time.time() - 1200, name="Copy review", work_dir="editor")
    kept_session(kept_dir, time.time() - 50 * DAY_S)
    shell.kept_dir = str(kept_dir)
    return shell


def kept_group(shell) -> dict:
    """The group's answer, standing in for the walk: the older session alone."""
    at = time.time() - 50 * DAY_S
    one = older_row(1, at, session=KEPT_SID, name=KEPT_NAME, path=f"{shell.kept_dir}/-work-atlas/{KEPT_SID}.jsonl",
                    subagents=1)
    return answer([kept(shell.kept_dir, count=1)], count=1, rows=[one])


def kept_words(shell) -> str:
    return f"Kept in {shell.kept_dir}. It can't be resumed from there."


def reads_of(page) -> list[str]:
    """The reads of one session the page makes from here on."""
    reads: list[str] = []
    page.on("request", lambda request: reads.append(request.url) if SESSION_READS.search(request.url) else None)
    return reads


def resumable(page, session: str = KEPT_SID) -> None:
    """launcher's answer, where launcher is installed: it could resume the session."""
    entry = {"request_id": "r-1", "created_at": "2026-11-08T09:00:00+00:00", "harness": "claude",
             "target": "slot", "slot": "3", "cwd": "/work/atlas", "project_key": None, "actor": "ann",
             "identity": None, "state": "started", "session_id": session, "live": False, "resumable": True,
             "why": None, "hint": None, "unread": None, "held_by": None, "resume_of": None,
             "relaunch_of": None, "parked": None}
    page.route(PAST, lambda route: route.fulfill(json={"state": "up", "detail": None, "sessions": [entry]}))


def own_words(view, shell) -> str:
    return page_words(view).replace(shell.kept_dir, "")


@pytest.mark.render
@pytest.mark.parametrize("case", ["opened-row"])
@pytest.mark.parametrize("width", [1280, 720])
def test_a_row_of_the_group_opens_in_place_with_where_it_is_kept(kept_shell, ui_contexts, ui_render, case, width):
    page = ui_contexts(kept_shell, viewport={"width": width, "height": 900}).pages[0]
    reads = reads_of(page)
    view = open_list(page, OPENED_ROUTE)
    older = group(view, "archived")
    one, det = open_row(older, "claude", KEPT_SID)
    expect(det.locator('[data-line="kept"]')).to_have_text(kept_words(kept_shell))
    expect(det.locator('[data-line="session"]')).to_contain_text("claude")
    expect(det.locator('[data-line="reply"]')).to_contain_text("older reply 11")
    # No Resume and no command, whatever launcher says.
    expect(det.locator(".foot > *")).to_have_text(["Open", "Copy id"])
    expect(det.locator('[data-line="resume"]')).to_have_count(0)
    assert reads and all("archived=1" in url for url in reads if KEPT_SID in url), reads
    assert not re.search(r"archiv", own_words(view, kept_shell), re.IGNORECASE)
    page.wait_for_function("() => document.documentElement.scrollWidth <= innerWidth")
    ui_render(page, module="sessions", route=OPENED_ROUTE)


def test_the_open_link_of_a_row_of_the_group_finds_the_session_on_its_page(kept_shell, ui_contexts):
    page = ui_contexts(kept_shell, viewport={"width": 1280, "height": 900}).pages[0]
    page.route(ARCHIVED, lambda route: route.fulfill(json=kept_group(kept_shell)))
    view = open_list(page)
    older = group(view, "archived")
    older.locator('[data-action="older"]').click()
    _, det = open_row(older, "claude", KEPT_SID)
    det.get_by_role("link", name="Open", exact=True).click()
    expect(page.locator(PANEL).locator('[data-part="head"] [data-line="kept"]')).to_have_text(kept_words(kept_shell))


def open_kept(page, route: str | None = None):
    page.goto(f"/m/sessions/{route if route is not None else f'claude/{KEPT_SID}'}")
    return page.locator(PANEL)


def kept_stand_in(page, shell, case: str) -> None:
    """A render case's stand-ins, also in the fresh contexts its pictures are taken in."""
    resumable(page)
    if case == "opened-row":
        page.route(ARCHIVED, lambda route: route.fulfill(json=kept_group(shell)))
    elif case == "shells-unread":
        shells_stand_in(page, 200)
    elif case == "away":
        window_stand_in(page, {"status": 422, "json": {"detail": AWAY}})


@pytest.mark.render
@pytest.mark.parametrize("case", ["kept"])
@pytest.mark.parametrize("width", [1280, 720])
def test_the_page_of_an_older_session_says_where_it_is_kept_and_offers_no_resume(kept_shell, ui_contexts, ui_render,
                                                                                 case, width):
    page = ui_contexts(kept_shell, viewport={"width": width, "height": 900}).pages[0]
    reads = reads_of(page)
    panel = open_kept(page, KEPT_ROUTES[case])
    head = panel.locator('[data-part="head"]')
    expect(head.locator('[data-line="name"]')).to_have_text(KEPT_NAME)
    expect(head.locator('[data-line="kept"]')).to_have_text(kept_words(kept_shell))
    expect(panel.locator('li.msg[data-role="user"] [data-line="text"]').last).to_have_text("older turn 11")
    expect(panel.locator('section[data-part="subagents"]')).to_have_attribute("data-state", "listed")
    # No Resume, no command and no message box, whatever launcher says.
    expect(head.get_by_role("link", name="Resume", exact=True)).to_have_count(0)
    expect(head.locator('[data-line="resume"]')).to_have_count(0)
    expect(panel.locator("moxi-sessions-chat")).to_have_count(0)
    expect(head.locator('[data-line="shells-unread"]')).to_have_count(0)
    # The first read of the turns asks as always, and once more with the key; every read
    # after the one that answered carries it.
    windows = [url for url in reads if "/api/window" in url]
    assert "archived=1" not in windows[0] and "archived=1" in windows[1], windows
    later = reads[reads.index(windows[1]) + 1:]
    assert later and all("archived=1" in url for url in later if "/api/session?" in url or "/api/shells" in url), later
    for kind in ("subagents", "session", "shells"):
        assert any(f"/api/{kind}?" in url and "archived=1" in url for url in reads), (kind, reads)
    assert not re.search(r"archiv", own_words(panel, kept_shell), re.IGNORECASE)
    page.wait_for_function("() => document.documentElement.scrollWidth <= innerWidth")
    # Earlier turns, Refresh and a subagent in the pane carry the key too.
    del reads[:]
    panel.get_by_role("button", name="Earlier turns").click()
    expect(panel.locator('li.msg[data-role="user"] [data-line="text"]').first).not_to_have_text("older turn 7")
    head.get_by_role("button", name="Refresh", exact=True).click()
    panel.locator('section[data-part="subagents"] [data-action="subagent"]').first.click()
    pane = panel.locator("moxi-sessions-pane")
    expect(pane.locator('li.msg[data-role="assistant"] [data-line="text"]').last).to_have_text("looked at it")
    assert reads and all("archived=1" in url for url in reads), reads
    assert any(KEPT_AGENT in url for url in reads), reads
    ui_render(page, module="sessions", route=KEPT_ROUTES[case])


@pytest.mark.parametrize("width", [1280, 720])
def test_a_subagents_address_under_an_older_session_opens_its_pane(kept_shell, ui_contexts, width):
    page = ui_contexts(kept_shell, viewport={"width": width, "height": 900}).pages[0]
    panel = open_kept(page, f"claude/{KEPT_SID}/{KEPT_AGENT}")
    expect(panel.locator('[data-part="head"] [data-line="kept"]')).to_have_text(kept_words(kept_shell))
    pane = panel.locator("moxi-sessions-pane")
    expect(pane.locator('li.msg[data-role="assistant"] [data-line="text"]').last).to_have_text("looked at it")


def shells_stand_in(page, status: int) -> None:
    def fulfil(route):
        if "archived=1" not in route.request.url:
            route.fallback()
        elif status == 200:
            route.fulfill(json={"entries": [], "complete": False})
        else:
            route.fulfill(status=status, json={"detail": AWAY})

    page.route(re.compile(r"/m/sessions/api/shells\?"), fulfil)


@pytest.mark.render
@pytest.mark.parametrize("case", ["shells-unread"])
@pytest.mark.parametrize("width", [1280, 720])
@pytest.mark.parametrize("status", [200, 422])
def test_an_older_session_whose_shells_could_not_all_be_read_says_so(kept_shell, ui_contexts, ui_render, case, width,
                                                                       status):
    page = ui_contexts(kept_shell, viewport={"width": width, "height": 900}).pages[0]
    if status != 200:
        page.unroute(re.compile(r"/m/sessions/api/shells\?"))
        shells_stand_in(page, status)
    panel = open_kept(page, KEPT_ROUTES[case])
    head = panel.locator('[data-part="head"]')
    expect(head.locator('[data-line="kept"]')).to_have_text(kept_words(kept_shell))
    expect(head.locator('[data-line="shells-unread"]')).to_have_text(
        "Moxi couldn't read all of this session's background shells.")
    if status == 200:
        ui_render(page, module="sessions", route=KEPT_ROUTES[case])


def window_stand_in(page, older: dict) -> None:
    """The turns' read of the older session: as the real route without the key, and
    `older` with it."""
    def fulfil(route):
        if "archived=1" in route.request.url and KEPT_SID in route.request.url:
            route.fulfill(**older)
        else:
            route.fallback()

    page.route(re.compile(r"/m/sessions/api/(window|session)\?"), fulfil)


@pytest.mark.render
@pytest.mark.parametrize("case", ["away"])
@pytest.mark.parametrize("width", [1280, 720])
def test_the_page_says_so_when_where_it_is_kept_is_not_answering(kept_shell, ui_contexts, ui_render, case, width):
    page = ui_contexts(kept_shell, viewport={"width": width, "height": 900}).pages[0]
    panel = open_kept(page, KEPT_ROUTES[case])
    expect(panel.locator('section[data-part="window"] [data-line="refused"]')).to_contain_text(AWAY)
    # A refusal is no knowledge that the session is an older one: the page draws it as it
    # draws any other, as launcher says, and names no folder it is kept in.
    expect(panel.locator('[data-line="kept"]')).to_have_count(0)
    expect(panel.locator('[data-action="box"]')).to_have_count(1)
    page.wait_for_function("() => document.documentElement.scrollWidth <= innerWidth")
    ui_render(page, module="sessions", route=KEPT_ROUTES[case])


#: What a refusal of the live lookup says that the page never shows but in its status line:
#: the roots it looked in and what each said.
RAW = re.compile(r"was found \(|: miss\b|list holds no")
SUBAGENTS = re.compile(r"/m/sessions/api/subagents\?")


@pytest.mark.parametrize("case", ["away"])
@pytest.mark.parametrize("route", ["session", "subagent"])
def test_a_refused_older_session_shows_no_subagents_box(kept_shell, ui_contexts, case, route):
    page = ui_contexts(kept_shell, viewport={"width": 1280, "height": 900}).pages[0]
    with page.expect_response(SUBAGENTS) as listed:
        panel = open_kept(page, KEPT_ROUTES[case] if route == "session"
                          else f"claude/{KEPT_SID}/{KEPT_AGENT}#older-{case}")
    assert listed.value.status == 422
    expect(panel.locator('section[data-part="window"] [data-line="refused"]').first).to_contain_text(AWAY)
    subagents = page.locator('section[data-part="subagents"]')
    expect(subagents).to_have_count(0)
    words = panel.inner_text()
    assert not RAW.search(words), words
    assert kept_shell.env["CLAUDE_CONFIG_DIR"] not in words, words
    # Refresh asks again, and the box stays away while the refusal stands.
    with page.expect_response(SUBAGENTS):
        panel.locator('[data-part="head"]').get_by_role("button", name="Refresh", exact=True).click()
    expect(panel.locator('section[data-part="window"] [data-line="refused"]').first).to_contain_text(AWAY)
    expect(subagents).to_have_count(0)


def test_an_older_server_that_knows_no_such_key_keeps_the_first_refusal(kept_shell, ui_contexts):
    page = ui_contexts(kept_shell, viewport={"width": 1280, "height": 900}).pages[0]
    window_stand_in(page, {"status": 400, "json": {"detail": "unknown key: archived"}})
    panel = open_kept(page)
    line = panel.locator('section[data-part="window"] [data-line="refused"]')
    expect(line).to_contain_text(f"no claude session {KEPT_SID} was found")
    expect(line).not_to_contain_text("unknown key")
    expect(panel.locator('[data-line="kept"]')).to_have_count(0)


def test_the_window_block_never_asks_for_an_older_session(kept_shell, ui_contexts, ui_component_check):
    page = ui_contexts(kept_shell, viewport={"width": 1280, "height": 900}).pages[0]
    reads = reads_of(page)
    block = ui_component_check(page, "sessions", "window", {"harness": "claude", "session": KEPT_SID},
                               keep=True).locator
    view = block.locator('section[data-part="window"]')
    # The block asks for its state, and a session no live folder holds is missing.
    expect(view).to_have_attribute("data-state", "missing")
    block.get_by_role("button", name="Refresh", exact=True).click()
    expect(view).to_have_attribute("data-state", "missing")
    assert reads and not any("archived=1" in url for url in reads), reads



def test_the_window_block_placed_for_older_sessions_opens_one_on_the_sessions_page(kept_shell, ui_contexts,
                                                                                   ui_component_check):
    page = ui_contexts(kept_shell, viewport={"width": 1280, "height": 900}).pages[0]
    resumable(page)
    block = ui_component_check(page, "sessions", "window",
                               {"harness": "claude", "session": KEPT_SID, "archived": "true"}, keep=True).locator
    view = block.locator('section[data-part="window"]')
    expect(view).to_have_attribute("data-state", "up")
    expect(block.locator('li.msg[data-role="user"] [data-line="text"]').last).to_have_text("older turn 11")
    # The answer came from a folder kept for older sessions, so the link says so.
    link = block.get_by_role("link", name="Open in Sessions", exact=True)
    expect(link).to_have_attribute("href", f"/m/sessions/claude/{KEPT_SID}?archived=1")
    link.click()
    expect(page).to_have_url(re.compile(re.escape(f"/m/sessions/claude/{KEPT_SID}?archived=1") + "$"))
    panel = page.locator(PANEL)
    head = panel.locator('[data-part="head"]')
    expect(head.locator('[data-line="kept"]')).to_have_text(kept_words(kept_shell))
    expect(panel.locator('li.msg[data-role="user"] [data-line="text"]').last).to_have_text("older turn 11")
    # No Resume, no command and no message box, whatever launcher says.
    expect(head.get_by_role("link", name="Resume", exact=True)).to_have_count(0)
    expect(head.locator('[data-line="resume"]')).to_have_count(0)
    expect(panel.locator("moxi-sessions-chat")).to_have_count(0)
    assert not re.search(r"archiv", own_words(panel, kept_shell), re.IGNORECASE)

#: A session just started, whose transcript isn't written yet; one for each folder's case.
NEW_SESSIONS = {"answering": 41, "away": 42}
WINDOW_READS = re.compile(r"/m/sessions/api/window\?")


def window_reads(reads: list[str]) -> list[str]:
    return [url for url in reads if WINDOW_READS.search(url)]


@pytest.mark.parametrize("place", NEW_SESSIONS)
def test_a_session_with_no_transcript_yet_keeps_its_resume_link_and_message_box(kept_shell, ui_contexts, place):
    page = ui_contexts(kept_shell, viewport={"width": 1280, "height": 900}).pages[0]
    n = NEW_SESSIONS[place]
    session = sid(n)
    resumable(page, session)
    if place == "away":
        away = f"no claude session {session} was found. {ONE} isn't answering, so Moxi couldn't look there."

        def fulfil(route):
            if "archived=1" in route.request.url:
                route.fulfill(status=422, json={"detail": away})
            else:
                route.fallback()

        page.route(re.compile(r"/m/sessions/api/(window|session|subagents|shells)\?"), fulfil)
    reads = reads_of(page)
    with page.expect_response(lambda reply: WINDOW_READS.search(reply.url) is not None and "archived=1" in reply.url):
        panel = open_kept(page, f"claude/{session}")
    head = panel.locator('[data-part="head"]')
    window = panel.locator('section[data-part="window"]')
    expect(window).to_have_attribute("data-state", "refused")
    if place == "away":
        expect(window.locator('[data-line="refused"]')).to_contain_text("isn't answering")
    # Two asks at the opening: as always, and once more with the key.
    expect(head.locator('[data-action="box"]')).to_have_text("Resume")
    windows = window_reads(reads)
    assert len(windows) == 2, windows
    assert "archived=1" not in windows[0] and "archived=1" in windows[1], windows
    # Refused with the key too, it is no older session: the box and turns' message box stay.
    expect(panel.locator("moxi-sessions-chat")).to_have_count(1)
    expect(head.locator('[data-line="kept"]')).to_have_count(0)
    # A read on the timer, or the tab shown again, asks as always and never once more.
    with page.expect_response(WINDOW_READS):
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(head.locator('[data-action="box"]')).to_have_count(1)
    expect(panel.locator("moxi-sessions-chat")).to_have_count(1)
    windows = window_reads(reads)
    assert len(windows) == 3 and "archived=1" not in windows[2], windows
    # Its transcript written, Refresh reads its turns as always, and asks no more with the key.
    claude(Path(kept_shell.env["CLAUDE_CONFIG_DIR"]) / "projects", n, time.time(), name="just started",
           work_dir="atlas")
    head.get_by_role("button", name="Refresh", exact=True).click()
    expect(window).to_have_attribute("data-state", "up")
    expect(head.locator('[data-action="box"]')).to_have_count(1)
    expect(panel.locator("moxi-sessions-chat")).to_have_count(1)
    assert all("archived=1" not in url for url in window_reads(reads)[2:]), window_reads(reads)


def held_after_first(page, case: str, asked: list[str]) -> None:
    """The group's first answer for each query, and every later ask held by the page server."""
    answered: set[str] = set()

    def fulfil(route):
        url = route.request.url
        asked.append(url)
        if url in answered:
            return
        answered.add(url)
        value = ANSWERS[case]
        if value is None:
            route.fulfill(status=404, json={"detail": "Not Found"})
        else:
            route.fulfill(status=200, json=value)

    page.route(ARCHIVED, fulfil)


@pytest.mark.parametrize("case", ["none", "no-route", "empty"])
def test_the_empty_state_stays_while_a_later_ask_of_the_group_is_held(empty_shell, ui_contexts, case):
    page = ui_contexts(empty_shell).pages[0]
    asked: list[str] = []
    held_after_first(page, case, asked)
    view = open_list(page)
    empty = view.locator('[data-line="empty"]')
    expect(empty).to_contain_text("No sessions yet.")
    with page.expect_request(ARCHIVED) as later:
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    assert later.value.url == asked[0], asked
    expect(empty).to_contain_text("No sessions yet.")
    expect(group(view, "archived")).to_have_count(0)


@pytest.mark.parametrize("case", ["empty"])
def test_no_sessions_match_stays_while_a_later_ask_of_the_group_is_held(older_shell, ui_contexts, case):
    page = ui_contexts(older_shell).pages[0]
    asked: list[str] = []
    held_after_first(page, case, asked)
    view = open_list(page, "?find=nothing-has-this-word")
    empty = view.locator('[data-line="empty"]')
    expect(empty).to_contain_text("No sessions match.")
    with page.expect_request(ARCHIVED) as later:
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    assert later.value.url == asked[-1] and "find=" in later.value.url, asked
    expect(empty).to_contain_text("No sessions match.")


@pytest.mark.parametrize("case", ["deep"])
def test_a_later_read_keeps_sixty_rows_of_the_group_and_its_opened_row(kept_shell, ui_contexts, case):
    page = ui_contexts(kept_shell, viewport={"width": 1280, "height": 900}).pages[0]
    at = time.time() - 50 * DAY_S
    first = [older_row(1, at, session=KEPT_SID, name=KEPT_NAME,
                       path=f"{kept_shell.kept_dir}/-work-atlas/{KEPT_SID}.jsonl", subagents=1),
             *(older_row(n, at - n * DAY_S) for n in range(2, 31))]
    deep = answer([kept(kept_shell.kept_dir, count=70)], count=70, rows=first, before="p1")
    firsts: list[str] = []

    def fulfil(route):
        if "before=p1" in route.request.url:
            rows = [older_row(100 + n, at - (80 + n) * DAY_S) for n in range(30)]
            route.fulfill(json={**deep, "rows": rows, "before": "p2"})
            return
        firsts.append(route.request.url)
        if len(firsts) == 1:
            route.fulfill(json=deep)
            return
        # The later read finds the opened session's copy changed since.
        route.fulfill(json={**deep, "rows": [{**first[0], "changed": at + 60}, *first[1:]]})

    page.route(ARCHIVED, fulfil)
    view = open_list(page, "?more=archived:2")
    older = group(view, "archived")
    expect(older.locator("moxi-ui-row")).to_have_count(60)
    one, det = open_row(older, "claude", KEPT_SID)
    expect(det.locator('[data-line="reply"]')).to_contain_text("older reply 11")
    reread = page.expect_request(lambda request: "/m/sessions/api/session?" in request.url
                                 and KEPT_SID in request.url and "archived=1" in request.url)
    with reread, page.expect_response(ARCHIVED):
        # The 30 s read: the tab shown again reads the list, and the group after it.
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(older.locator("moxi-ui-row")).to_have_count(60)
    expect(one).to_have_attribute("open", "")
    expect(det.locator('[data-line="kept"]')).to_have_text(kept_words(kept_shell))
    expect(det.locator('[data-line="reply"]')).to_contain_text("older reply 11")
    expect(page).to_have_url(re.compile(r"\?more=archived:2$"))
