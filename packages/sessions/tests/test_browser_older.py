"""The group of older sessions at the foot of the Sessions list, through the page server
and the shell. The states of its folders are hard to seed with a walk, so `/api/archived`
answers from a stand-in, with made-up folders and sessions; the real route stands where a
test says so."""

from __future__ import annotations

import re
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect

from test_browser_list import claude, env_of, group, open_list, row, sid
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
        if case is not None:
            stand_in(context.pages[0], "closed-one" if case == "no-live" else case)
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
