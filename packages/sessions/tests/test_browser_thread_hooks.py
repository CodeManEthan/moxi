"""An OpenCode session's hook refusals on its page, in a browser, through a real shell that
starts sessions' and turns' real page servers: OpenCode's store marks no refusal, so the
page reads what turns' plugin kept for the session from turns' `/api/hooks` and draws each
as a Hooks item after its call, or by its time where the call isn't read; `Earlier turns`
and `Refresh` read again; a child session's page reads its own; a read that fails draws
none and leaves the rest; and an install without turns reads and draws none. Each at desk
width and at 390 px.

The session is written with `moxi_sessions.testing`, and the records turns keeps are
written where turns' page server reads them, both timed from the moment the test runs.
comms' `name-of`, launcher's `running` and usage's `session` are answered in the browser.
"""

from __future__ import annotations

import importlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from moxi import modules
from moxi_sessions.testing import OpenCodeDb
from playwright.sync_api import expect

from test_browser_list import env_of
from test_browser_thread import DESK, PANEL, PHONE, SMALL, Stubs

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

#: The seeded sessions' ids, by shell (`full`, `small`) and what they are.
IDS: dict[str, dict[str, str]] = {}
#: What the seeded refusals said, by the call they refused.
REASONS: dict[str, str] = {}
#: A refusal longer than turns keeps: its first 8,000 characters, and its whole size.
LONG = "Writing under /etc is refused. " * 400
LONG_BYTES = len(LONG.encode())


def has(name: str) -> bool:
    return any(found.name == name for found in modules.scan())


def refusal(session_id: str, call_id: str, at: float, text: str, *, agent_id: str | None = None,
            text_bytes: int | None = None) -> dict:
    """One record as turns' OpenCode plugin writes it."""
    return {"at": at, "harness": "opencode", "session_id": session_id, "agent_id": agent_id,
            "event": "tool.execute.before", "tool": "bash", "tool_use_id": call_id, "outcome": "refused",
            "text": text, "text_bytes": len(text.encode()) if text_bytes is None else text_bytes}


def keep(env: dict[str, str], records: list[dict]) -> None:
    """Appends `records` where turns' page server reads its kept hook results."""
    assert modules.load("turns").ok
    hookresults = importlib.import_module("moxi_turns.hookresults")
    for one in records:
        path = hookresults.record_path("opencode", one["session_id"], env)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(one) + "\n")


def seed(env: dict[str, str], *, kept: bool) -> dict[str, str]:
    """An OpenCode session of seven turns, each a prompt, a `bash` call and a reply, more
    than the page reads at first. The guards refused turn 1's and turn 6's calls (turn 6's
    reason longer than turns keeps) and turn 7's; turn 7 also met a refusal of a call the
    store doesn't hold, between its prompt and its reply. A child session was refused once.
    With `kept`, turns holds each refusal. Gives the two sessions' ids."""
    db = OpenCodeDb(Path(env["XDG_DATA_HOME"]) / "opencode", start=time.time() - 3600, step=10)
    parent = db.session(title="fix-the-deploy", work_dir="/work/proj-a")
    ids = {"parent": parent.id}
    records: list[dict] = []
    for n in range(1, 8):
        parent.user(f"Step {n}.")
        if n == 7:
            records.append(refusal(parent.id, "call_gone", db.clock / 1000 - 5, "A call the store lost."))
        reply = parent.assistant()
        call = f"call_{n}"
        if n in (1, 6, 7):
            reason = LONG if n == 6 else f"Refused step {n}: rm -rf is not allowed."
            REASONS[call] = reason
            reply.tool("bash", {"command": "rm -rf /"}, status="error", error=reason, call_id=call)
            text = reason[:8000]
            records.append(refusal(parent.id, call, db.clock / 1000 - 5, text, text_bytes=len(reason.encode())))
        else:
            reply.tool("bash", {"command": "ls"}, output="a.txt", call_id=call)
        reply.text(f"Done {n}.")
        reply.complete()
    child = parent.child(title="survey")
    ids["child"] = child.id
    child.user("Survey it.")
    reply = child.assistant()
    reply.tool("bash", {"command": "curl evil"}, status="error", error="No network.", call_id="call_child")
    records.append(refusal(child.id, "call_child", db.clock / 1000 - 5, "No network.", agent_id=child.id))
    reply.text("Surveyed.")
    reply.complete()
    db.write()
    if kept:
        keep(env, records)
    return ids


@pytest.fixture(scope="module")
def full_shell(ui_shells, tmp_path_factory):
    shell = ui_shells(**env_of(tmp_path_factory.mktemp("full")))
    IDS["full"] = seed(shell.env, kept=True)
    return shell


@pytest.fixture(scope="module")
def small_shell(ui_shells, tmp_path_factory):
    shell = ui_shells(leave_out=[found.name for found in modules.scan() if found.name not in SMALL],
                      **env_of(tmp_path_factory.mktemp("small")))
    IDS["small"] = seed(shell.env, kept=False)
    return shell


def watch(page: Any) -> list[str]:
    """Every request the page makes of turns' hook results, as it is made."""
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url) if "/m/turns/api/hooks" in request.url else None)
    return asked


def since_of(url: str) -> float:
    return float(parse_qs(urlparse(url).query)["since"][0])


def open_session(page: Any, session: str, width: dict = DESK):
    page.set_viewport_size(width)
    page.goto(f"/m/sessions/opencode/{session}")
    panel = page.locator(PANEL)
    expect(panel.locator('section[data-part="window"]')).to_have_attribute("data-state", "up")
    thread = panel.locator('ol.thread[data-part="records"]')
    expect(thread).to_be_visible()
    return thread


def hooks_of(thread):
    return thread.locator(':scope > li[data-kind="hook"]')


def before(item) -> str:
    """What the item before `item` in the thread is: a message's role, else its kind."""
    return item.evaluate("li => { const prev = li.previousElementSibling; "
                         "return prev.dataset.kind === 'message' ? prev.dataset.role : prev.dataset.kind; }")


def hooks_chip(page: Any):
    return page.locator(PANEL).locator('[data-part="activity"] .kchip[data-kind="hook"]')


@pytest.mark.skipif(not has("turns"), reason="turns is not installed")
def test_an_opencode_sessions_refusals_are_hooks_items_on_their_calls_and_open_to_what_they_said(
        full_shell, ui_contexts, ui_width_check):
    page = ui_contexts(full_shell).pages[0]
    Stubs(page)
    asked = watch(page)
    thread = open_session(page, IDS["full"]["parent"])
    hooks = hooks_of(thread)
    # Turns 3 to 7 are read: turn 6's refusal, and turn 7's two.
    expect(hooks).to_have_count(3)
    expect(hooks_chip(page).locator(".c")).to_have_text("3")
    lines = hooks.locator(".mini")
    expect(lines).to_have_text([re.compile(r"^Hook\s*tool\.execute\.before refused bash\s*\S+")] * 3)
    # Each refusal follows its call's folded line; the one whose call the store lost
    # stands by its time, between turn 7's prompt and its call.
    on_call, lost, last = hooks.nth(0), hooks.nth(1), hooks.nth(2)
    assert before(on_call) == "tools" and before(last) == "tools"
    assert before(lost) == "user"
    expect(lost).to_have_attribute("data-key", re.compile(r"^kept:call_gone:"))
    # Read since the oldest turn read, for this session.
    assert asked and all("harness=opencode" in url and f"session_id={IDS['full']['parent']}" in url and "since=" in url
                         for url in asked)
    # Shown, each opens to its event, tool and the reason turns kept; a cut one says so.
    page.locator(PANEL).get_by_role("radiogroup", name="Hooks level").get_by_role("radio", name="Shown").click()
    cards = thread.locator(':scope > li[data-kind="hook"][data-level="shown"]')
    expect(cards).to_have_count(3)
    first = cards.nth(0)
    first.locator(".card-head").click()
    body = first.locator(".card-body")
    expect(body.locator("dl")).to_have_text(re.compile(r"Event\s*tool\.execute\.before\s*Tool\s*bash"))
    expect(body.locator("p.dim")).to_have_text(
        f"Exact text · cut at 8,000 characters of {LONG_BYTES / 1024:.1f} KB")
    expect(body.locator("pre.box")).to_have_text(LONG[:8000])
    last_card = cards.nth(2)
    last_card.locator(".card-head").click()
    expect(last_card.locator(".card-body p.dim")).to_have_text(
        f"Exact text · {len(REASONS['call_7'].encode())} B")
    expect(last_card.locator(".card-body pre.box")).to_have_text(REASONS["call_7"])
    ui_width_check(page, width=PHONE)
    expect(last_card.locator(".card-body pre.box")).to_be_visible()


@pytest.mark.skipif(not has("turns"), reason="turns is not installed")
def test_earlier_turns_and_refresh_read_turns_records_again(full_shell, ui_contexts, ui_width_check):
    page = ui_contexts(full_shell).pages[0]
    Stubs(page)
    asked = watch(page)
    thread = open_session(page, IDS["full"]["parent"])
    hooks = hooks_of(thread)
    expect(hooks).to_have_count(3)
    first = min(since_of(url) for url in asked)
    # Earlier reads back to turn 1, wider than the first read, and brings in its refusal.
    with page.expect_request(lambda request: "/m/turns/api/hooks" in request.url) as wider:
        page.locator(PANEL).get_by_role("button", name="Earlier turns").click()
    assert since_of(wider.value.url) < first
    expect(hooks).to_have_count(4)
    expect(hooks.first).to_have_attribute("data-key", re.compile(r"^kept:call_1:"))
    assert before(hooks.first) == "tools"
    # A refusal turns keeps after the page opened is drawn on the next read.
    later = time.time() - 1
    keep(full_shell.env, [refusal(IDS["full"]["parent"], "call_late", later, "Refused late.")])
    page.locator(PANEL).get_by_role("button", name="Refresh", exact=True).click()
    expect(hooks).to_have_count(5)
    expect(hooks.last).to_have_attribute("data-key", re.compile(r"^kept:call_late:"))
    expect(hooks_chip(page).locator(".c")).to_have_text("5")
    ui_width_check(page, width=PHONE)
    expect(hooks.last).to_be_visible()


@pytest.mark.skipif(not has("turns"), reason="turns is not installed")
def test_a_child_sessions_page_reads_and_draws_its_own_refusal(full_shell, ui_contexts, ui_width_check):
    page = ui_contexts(full_shell).pages[0]
    Stubs(page)
    asked = watch(page)
    page.set_viewport_size(DESK)
    page.goto(f"/m/sessions/opencode/{IDS['full']['child']}")
    panel = page.locator(PANEL)
    expect(panel.locator('section[data-part="window"]')).to_have_attribute("data-state", "up")
    # The list doesn't hold a child session, so its page draws its records as they are,
    # with its own refusal after the call it refused.
    records = panel.locator('ol[data-part="records"]')
    hook = records.locator(':scope > li[data-kind="hook"]')
    expect(hook).to_have_count(1)
    expect(hook).to_have_attribute("data-key", re.compile(r"^kept:call_child:"))
    expect(hook.locator(".mini")).to_have_text(re.compile(r"^Hook\s*tool\.execute\.before refused bash"))
    assert before(hook) == "tool_result"
    assert asked and all(f"session_id={IDS['full']['child']}" in url for url in asked)
    ui_width_check(page, width=PHONE)
    expect(hook).to_be_visible()


@pytest.mark.skipif(not has("turns"), reason="turns is not installed")
def test_a_failed_read_of_turns_draws_no_hooks_and_leaves_the_thread(full_shell, ui_contexts, ui_width_check):
    page = ui_contexts(full_shell).pages[0]
    Stubs(page)
    page.route("**/m/turns/api/hooks?*", lambda route: route.fulfill(status=500, content_type="text/plain", body="down"))
    with page.expect_response(lambda answer: "/m/turns/api/hooks" in answer.url):
        thread = open_session(page, IDS["full"]["parent"])
    expect(thread.locator(':scope > li[data-kind="message"]').filter(has_text="Step 7.")).to_have_count(1)
    expect(hooks_of(thread)).to_have_count(0)
    expect(hooks_chip(page).locator(".c")).to_have_text("0")
    ui_width_check(page, width=PHONE)
    expect(hooks_of(thread)).to_have_count(0)


def test_an_install_without_turns_reads_and_draws_no_kept_refusals(small_shell, ui_contexts, ui_width_check):
    page = ui_contexts(small_shell).pages[0]
    asked = watch(page)
    thread = open_session(page, IDS["small"]["parent"])
    expect(thread.locator(':scope > li[data-kind="message"]').filter(has_text="Step 7.")).to_have_count(1)
    expect(hooks_of(thread)).to_have_count(0)
    expect(hooks_chip(page).locator(".c")).to_have_text("0")
    assert asked == []
    ui_width_check(page, width=PHONE)
    expect(hooks_of(thread)).to_have_count(0)
