"""The live ACP chat and waiting list on sessions' page, through turns' declared routes.

On a paired phone the page that names no session says, in the list's place, that no agent
waits once turns has answered so, and that the read failed when it did; before an answer,
with a request open, at a session's address and at the desk it says neither. Most of it is
shown on a desk shell whose document is served as the gateway serves it; the page through
a real gateway (`PhoneBridge`), on this install and on one of ui and sessions alone, fits
360 and 400 px and violates none of the gateway's policy.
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
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import expect

from test_browser_list import env_of, sid
from test_browser_transcript import seed

pytestmark = [
    pytest.mark.browser,
    pytest.mark.timeout(180, method="thread"),
    pytest.mark.skipif(not sys.platform.startswith("linux"),
                       reason="sessions' page is checked in a browser on Linux"),
]

PANEL = "#moxi-panel > moxi-sessions-page"
SESSION = sid(1)
#: The acts turns' routes take by POST, each of which `TurnsRoutes` records.
_ACTS = re.compile(r".*/m/turns/api/(answer|cancel|interrupt|next|options/set|release|send)$")

_DROP_TURNS = r"""(() => {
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
          if (!/^event: ?turns\.(chat|interactions|sessions)\s*$/m.test(block)) {
            out.enqueue(encoder.encode(`${block}\n\n`));
          }
        }
      },
    }));
    return new Response(body, { status: answer.status, statusText: answer.statusText, headers: answer.headers });
  };
})()"""


def interaction(kind: str, key: str) -> dict:
    return {
        "interaction": key,
        "session_id": SESSION,
        "agent_id": None,
        "kind": kind,
        "title": "Run the checks" if kind == "permission" else "Release details",
        "detail": {
            "title": "Shell" if kind == "permission" else "Tell the agent",
            "kind": "execute" if kind == "permission" else None,
            "locations": [{"path": "/work/orbit"}] if kind == "permission" else [],
            "rawInput": '{"command":"pytest"}' if kind == "permission" else None,
        },
        "options": [
            {"option": "once", "name": "Allow once", "kind": "allow_once"},
            {"option": "always", "name": "Always allow", "kind": "allow_always"},
        ] if kind == "permission" else [],
        "schema": None if kind == "permission" else json.dumps({
            "type": "object",
            "required": ["summary", "count"],
            "properties": {
                "summary": {"type": "string", "title": "Summary"},
                "count": {"type": "number", "title": "Count"},
                "ready": {"type": "boolean", "title": "Ready"},
                "colour": {"type": "string", "title": "Colour", "enum": ["blue", "green"]},
            },
        }),
        "turn_id": "turn-2",
        "opened_at": 20.0 if kind == "permission" else 30.0,
        "closed_at": None,
        "how": None,
        "by": None,
    }


def chat_item(key: str, at: float, *, kind: str = "message", role: str | None = None,
              text: str | None = None, state: str | None = None,
              ask: dict | None = None, content: str | None = None,
              plan: str | None = None, title: str | None = None,
              status: str | None = None, collapsed: bool | None = None) -> dict:
    return {
        "id": key,
        "cursor": int(at),
        "kind": kind,
        "at": at,
        "role": role,
        "text": text,
        "state": state,
        "reason": None,
        "by": None,
        "session_id": SESSION,
        "agent_id": None,
        "turn_id": "turn-2",
        "delivery": state if kind == "delivery" else None,
        "event": None,
        "title": title,
        "tool_kind": None,
        "status": status,
        "input": None,
        "content": content,
        "locations": [],
        "plan": plan,
        "interaction": ask,
        "collapsed": collapsed,
    }


def live_row() -> dict:
    now = time.time()
    return {
        "key": "codex-live",
        "harness": "claude",
        "pid": 4242,
        "session_id": SESSION,
        "cwd": "/work/orbit",
        "started": now - 600,
        "capabilities": ["cancel", "chat", "options", "steer", "turn-end"],
        "endpoint_version": "1",
        "mod_version": "1",
        "transport": "acp",
        "trouble": None,
        "facts": {
            "session_id": SESSION,
            "turn_number": 2,
            "turn_open": True,
            "turn_started_at": now - 60,
            "agents": 0,
            "draft": False,
            "stale": False,
            "ready": None,
            "at": now,
            "ended_at": None,
            "live_error": None,
            "interactions": 2,
        },
        "agents": {"entries": [], "complete": True},
        "read_error": None,
        "ended_at": None,
        "has_box": False,
        "unread_since": None,
        "typed_name": None,
    }


class TurnsRoutes:
    def __init__(self, page: Any, *, refuse: bool = False, self_started: bool = True,
                 capabilities: list[str] | None = None, items: list[dict] | None = None,
                 status_taken: bool = True, push_script: str = "") -> None:
        self.permission = interaction("permission", "permission-1")
        self.question = interaction("question", "question-1")
        self.posts: list[tuple[str, dict]] = []
        self.refuse = refuse
        self.self_started = self_started
        self.capabilities = capabilities
        self.items = items
        self.status_taken = status_taken
        #: What answers the read of the open requests in place of the one permission.
        self.waiting: Any = None
        page.add_init_script(f"{_DROP_TURNS};{push_script}")
        page.route("**/m/turns/api/interactions", self._interactions)
        page.route("**/m/turns/api/sessions", self._sessions)
        page.route("**/m/turns/api/chat?*", self._chat)
        page.route("**/m/turns/api/options?*", self._options)
        page.route("**/m/turns/api/answer-status?*", self._status)
        page.route(_ACTS, self._act)

    def _status(self, route: Any) -> None:
        route.fulfill(json={"taken": self.status_taken})

    def _interactions(self, route: Any) -> None:
        if self.waiting is not None:
            self.waiting(route)
            return
        route.fulfill(json={"interactions": [self.permission]})

    def _sessions(self, route: Any) -> None:
        row = live_row()
        if self.capabilities is not None:
            row = {**row, "capabilities": self.capabilities}
        route.fulfill(json={
            "now": time.time(),
            "listed": True,
            "harness_names": {"claude": "Claude Code"},
            "detail": None,
            "home": "/home/you",
            "reach": None,
            "sessions": [row],
        })

    def _chat(self, route: Any) -> None:
        route.fulfill(json={
            "session": SESSION,
            "cursor": 40,
            "turn_self_started": self.self_started,
            "items": self.items if self.items is not None else [
                chat_item("reply", 10, role="assistant", text="I need two answers."),
                chat_item("delivery", 15, kind="delivery", text="Check the release", state="queued"),
                chat_item("permission", 20, kind="interaction", ask=self.permission),
                chat_item("question", 30, kind="interaction", ask=self.question),
            ],
        })

    def _options(self, route: Any) -> None:
        route.fulfill(json={"options": [json.dumps({
            "id": "model",
            "name": "Model",
            "category": "model",
            "currentValue": "fast",
            "options": [{"value": "fast", "name": "Fast"}, {"value": "deep", "name": "Deep"}],
        })]})

    def _act(self, route: Any) -> None:
        path = route.request.url.split("/m/turns/api/", 1)[1].split("?", 1)[0]
        self.posts.append((path, route.request.post_data_json))
        if self.refuse:
            if path in ("answer", "release", "options/set"):
                route.fulfill(json={"taken": False})
            elif path == "cancel":
                route.fulfill(json={"result": "refused"})
            else:
                route.fulfill(json={"delivery": None, "state": "failed"})
            return
        if path in ("answer", "release", "options/set"):
            route.fulfill(json={"taken": True})
        elif path == "cancel":
            route.fulfill(json={"result": "sent"})
        else:
            route.fulfill(json={"delivery": f"delivery-{len(self.posts)}", "state": "queued"})


@pytest.fixture(scope="module")
def full_shell(ui_shells, tmp_path_factory):
    root = tmp_path_factory.mktemp("acp-full")
    shell = ui_shells(**env_of(root))
    seed(shell.env)
    return shell


@pytest.fixture(scope="module")
def small_shell(ui_shells, tmp_path_factory):
    root = tmp_path_factory.mktemp("acp-small")
    leave_out = [found.name for found in modules.scan() if found.name not in ("sessions", "ui")]
    shell = ui_shells(leave_out=leave_out, **env_of(root))
    seed(shell.env)
    return shell


@pytest.fixture
def on_page() -> list:
    """What a test does to the first page of each context opened after it adds to this list,
    those `ui_render` opens for its shots included."""
    return []


@pytest.fixture
def ui_contexts(ui_contexts, on_page):
    """ui's `ui_contexts`, with `on_page` done to each context's first page. A service worker
    would answer in place of a page's routes, so such a context has none."""
    def open_context(*args: Any, **kwargs: Any) -> Any:
        if not on_page:
            return ui_contexts(*args, **kwargs)
        context = ui_contexts(*args, **{"service_workers": "block", **kwargs})
        for act in on_page:
            act(context.pages[0])
        return context

    return open_context


def open_session(page: Any):
    page.goto(f"/m/sessions/claude/{SESSION}")
    panel = page.locator(PANEL)
    expect(panel.locator('section[data-part="window"]')).to_have_attribute("data-state", "up")
    return panel


def open_phone_session(page: Any):
    page.goto(f"/m/sessions/claude/{SESSION}")
    panel = page.locator(PANEL)
    expect(panel.locator("moxi-sessions-waiting").get_by_role(
        "heading", name="Waiting on you")).to_be_visible()
    return panel


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_live_chat_waiting_interactions_options_and_acts(full_shell, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    turns = TurnsRoutes(page)
    panel = open_session(page)

    waiting = panel.locator("moxi-sessions-waiting")
    expect(waiting.get_by_role("heading", name="Waiting on you")).to_be_visible()
    expect(waiting.get_by_role("link", name=SESSION)).to_be_visible()
    expect(waiting.get_by_role("button", name="Allow once")).to_be_visible()
    expect(waiting.get_by_role("button", name="Always allow")).to_be_visible()

    chat = panel.locator("moxi-sessions-chat")
    expect(chat.get_by_role("heading", name="Live chat")).to_be_visible()
    expect(chat.get_by_text("I need two answers.")).to_be_visible()
    expect(chat.locator('[data-kind="delivery"]')).to_contain_text("queued")
    inline_permission = chat.get_by_label("Shell")
    expect(inline_permission.get_by_role("button", name="Allow once")).to_be_visible()
    expect(inline_permission.get_by_role("button", name="Always allow")).to_be_visible()

    question = chat.get_by_label("Tell the agent")
    question.get_by_label("Summary").fill("Ready to ship")
    question.get_by_label("Count").fill("3")
    question.get_by_label("Ready").check()
    question.get_by_label("Colour").select_option(label="green")
    question.get_by_role("button", name="Answer", exact=True).click()

    chat.get_by_label("Model").select_option(label="Deep")
    composer = chat.locator("form.composer")
    for label, value in (("Send", "steer this"), ("Next turn", "after this"),
                         ("Interrupt", "stop and do this")):
        composer.get_by_label("Message").fill(value)
        composer.get_by_role("button", name=label, exact=True).click()
    composer.get_by_role("button", name="Cancel", exact=True).click()
    with page.expect_response("**/m/turns/api/release"):
        composer.get_by_role("button", name="Release", exact=True).click()

    expect(composer).to_contain_text("Release only ends Moxi's wait; it does not stop the agent's work.")
    assert [path for path, _ in turns.posts] == [
        "answer", "options/set", "send", "next", "interrupt", "cancel", "release",
    ]
    answer = next(body for path, body in turns.posts if path == "answer")
    assert json.loads(answer["content"]) == {
        "summary": "Ready to ship", "count": 3, "ready": True, "colour": "green",
    }
    release = next(body for path, body in turns.posts if path == "release")
    assert release == {"session": SESSION, "turn_id": "turn-2"}


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_text_typed_while_a_message_is_being_sent_is_kept(full_shell, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    TurnsRoutes(page)
    composer = open_session(page).locator("moxi-sessions-chat form.composer")
    message = composer.get_by_label("Message")
    send = composer.get_by_role("button", name="Send", exact=True)

    def typed_meanwhile(route: Any) -> None:
        message.fill("the next one")
        route.fulfill(json={"delivery": "delivery-1", "state": "queued"})

    page.route("**/m/turns/api/send", typed_meanwhile, times=1)
    message.fill("the first one")
    send.click()
    expect(send).to_be_enabled()
    expect(message).to_have_value("the next one")
    send.click()
    expect(message).to_have_value("")


def test_without_turns_there_is_no_waiting_list_or_live_chat(small_shell, ui_contexts):
    page = ui_contexts(small_shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    panel = open_session(page)
    expect(panel.locator("moxi-sessions-waiting")).to_have_count(0)
    expect(panel.get_by_role("heading", name="Waiting on you")).to_have_count(0)
    expect(panel.locator("moxi-sessions-chat")).to_have_count(0)
    assert not any("/m/turns/" in url for url in asked)


#: The documents a test has the shell serve as its gateway does: the page that names no
#: session, a session's page, and the landing page `ui_render` opens the panel from.
_DOCUMENTS = re.compile(r"/m/(sessions/(claude/|(\?.*)?$)|ui/blank$)")


def through_gateway_without_acts(page: Any) -> None:
    def serve(route: Any) -> None:
        if route.request.resource_type != "document":
            route.fallback()
            return
        response = route.fetch(headers={**route.request.all_headers(), "sec-fetch-mode": "navigate",
                                        "sec-fetch-dest": "document"})
        text = response.text()
        assert response.status == 200 and "<html " in text
        route.fulfill(response=response, body=text.replace(
            "<html ", '<html data-gateway="on" data-gateway-acts="off" ', 1))

    page.route(_DOCUMENTS, serve)


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_phone_without_mounted_acts_shows_requests_but_no_answers(full_shell, ui_contexts):
    page = ui_contexts(full_shell, service_workers="block", viewport={"width": 390, "height": 844}).pages[0]
    page.add_init_script("if (navigator.serviceWorker) navigator.serviceWorker.register = () => Promise.resolve();")
    through_gateway_without_acts(page)
    TurnsRoutes(page)
    panel = open_phone_session(page)
    expect(panel.get_by_text("Requests can be shown here, but you can answer them only at the desk.").first).to_be_visible()
    expect(panel.get_by_role("button", name="Allow once")).to_have_count(0)
    expect(panel.get_by_role("button", name="Always allow")).to_have_count(0)
    expect(panel.get_by_role("button", name="Answer", exact=True)).to_have_count(0)
    expect(panel.get_by_role("button", name="Send", exact=True)).to_have_count(0)


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_a_permission_option_press_sends_that_option(full_shell, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    turns = TurnsRoutes(page)
    panel = open_session(page)
    with page.expect_response("**/m/turns/api/answer"):
        panel.locator("moxi-sessions-waiting").get_by_role("button", name="Always allow").click()
    expect(panel.locator("moxi-sessions-waiting")).to_contain_text("Waiting on you")
    assert turns.posts == [("answer", {"session": SESSION, "interaction": "permission-1",
                                       "option": "always"})]


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_a_live_session_without_chat_draws_no_live_chat(full_shell, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    TurnsRoutes(page, capabilities=["deliver", "steer"], items=[])
    panel = open_session(page)
    expect(panel.locator("moxi-sessions-waiting").get_by_role(
        "heading", name="Waiting on you")).to_be_visible()
    expect(panel.get_by_role("heading", name="Live chat")).to_have_count(0)
    expect(panel.get_by_text("No live chat yet.")).to_have_count(0)


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_thoughts_stay_collapsed_and_plans_and_diffs_read_as_parts(full_shell, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    TurnsRoutes(page, items=[
        chat_item("thought", 10, kind="thought", text="weighing it", collapsed=True),
        chat_item("plan", 20, kind="plan", title="Plan",
                  plan=json.dumps([{"content": "Write the fix", "status": "pending"}])),
        chat_item("tool", 30, kind="tool", title="Edit", status="completed",
                  content=json.dumps([{"type": "diff", "path": "a.py",
                                       "oldText": "old line", "newText": "new line"}])),
    ])
    panel = open_session(page)
    chat = panel.locator("moxi-sessions-chat")
    details = chat.locator("details")
    expect(details).to_have_count(1)
    assert details.evaluate("one => one.open") is False
    expect(chat.get_by_text("Write the fix")).to_be_visible()
    expect(chat.get_by_text("a.py")).to_be_visible()
    expect(chat.get_by_text("new line")).to_be_visible()
    expect(chat.get_by_text('[{"type": "diff"', exact=False)).to_have_count(0)


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_refused_acts_and_a_refused_picker_are_shown_and_undone(full_shell, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    TurnsRoutes(page, refuse=True)
    panel = open_session(page)
    chat = panel.locator("moxi-sessions-chat")
    note = chat.get_by_text("The agent started work on its own, and Moxi can't see that work end.")
    expect(note).to_be_visible()
    expect(note).to_have_css("padding", "8px 12px")
    composer = chat.locator("form.composer")
    composer.get_by_label("Message").fill("steer this")
    composer.get_by_role("button", name="Send", exact=True).click()
    expect(chat.get_by_text(
        "That message was not steered. Use Next turn to send it again.")).to_be_visible()
    expect(composer.get_by_label("Message")).to_have_value("steer this")
    composer.get_by_role("button", name="Cancel", exact=True).click()
    expect(chat.get_by_text("The turn was not cancelled.")).to_be_visible()
    composer.get_by_role("button", name="Release", exact=True).click()
    expect(chat.get_by_text("The wait was not released.")).to_be_visible()
    picker = chat.get_by_label("Model")
    picker.select_option(label="Deep")
    expect(chat.get_by_text("Model was not changed.")).to_be_visible()
    expect(picker).to_have_value(json.dumps("fast"))


def through_gateway_with_acts(page: Any, turns: TurnsRoutes) -> None:
    def serve(route: Any) -> None:
        if route.request.resource_type != "document":
            route.fallback()
            return
        response = route.fetch(headers={**route.request.all_headers(), "sec-fetch-mode": "navigate",
                                        "sec-fetch-dest": "document"})
        text = response.text()
        assert response.status == 200 and "<html " in text
        route.fulfill(response=response, body=text.replace(
            "<html ", '<html data-gateway="on" data-gateway-acts="on" ', 1))

    page.route(_DOCUMENTS, serve)

    def prepare(route: Any) -> None:
        turns.posts.append(("answer-phone", route.request.post_data_json["body"]))
        route.fulfill(json={"act": "a1", "body": route.request.post_data_json["body"]})

    def commit(route: Any) -> None:
        route.fulfill(status=202, json={"outcome": "accepted",
                                        "status": "/api/answer-status?job=a1"})

    page.route("**/gw/act/prepare", prepare)
    page.route("**/gw/act/commit", commit)


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_the_confirmed_phone_answer_reads_its_status_back(full_shell, ui_contexts):
    page = ui_contexts(full_shell, service_workers="block", viewport={"width": 390, "height": 844}).pages[0]
    page.add_init_script("if (navigator.serviceWorker) navigator.serviceWorker.register = () => Promise.resolve();")
    turns = TurnsRoutes(page, status_taken=False)
    through_gateway_with_acts(page, turns)
    panel = open_phone_session(page)
    waiting = panel.locator("moxi-sessions-waiting")
    waiting.get_by_role("button", name="Allow once").click()
    page.locator("moxi-ui-confirm dialog").get_by_role("button", name="Confirm").click()
    expect(waiting.get_by_text("The answer was not taken.")).to_be_visible()
    assert turns.posts[0][0] == "answer-phone"
    assert turns.posts[0][1]["option"] == "once"


SECRET = "made-up-secret"
HIDDEN = "What it would run is hidden here. You can read it at the desk."
OUTPUT_HIDDEN = "Any output is hidden here. You can read it at the desk."
LEFT = "Some answers can be chosen only at the desk."


def option(key: str, name: str | None, kind: str) -> dict:
    return {"option": key, "name": name, "kind": kind}


def as_sent(ask: dict) -> dict:
    """A permission as turns sends it through the gateway: the agent's own words are null."""
    return {**ask, "title": "Run a command",
            "detail": {**ask["detail"], "title": None, "rawInput": None,
                       "locations": [{"path": None}]},
            "options": [{**one, "name": None} for one in ask["options"]]}


def as_sent_before(ask: dict) -> dict:
    """The same permission from a turns that hides only the raw input."""
    return {**ask, "detail": {**ask["detail"], "rawInput": None}}


NO_WORKER = "if (navigator.serviceWorker) navigator.serviceWorker.register = () => Promise.resolve();"


def secret_permission() -> dict:
    """A permission whose own words hold a secret wherever an agent may put them."""
    named = {**interaction("permission", "permission-1"), "title": SECRET}
    named["detail"] = {**named["detail"], "title": SECRET}
    named["options"] = [
        option("once", f"Allow {SECRET}", "allow_once"), option("no", "No", "reject_once"),
        option("a", f"Always {SECRET}", "allow_always"),
        option("odd", "Odd", "allow_some")]
    return named


def phone_tool(key: str, at: float, status: str | None, *, kind: str = "edit",
               before: bool = False) -> dict:
    """A tool row as turns sends it through the gateway; with `before`, from a turns that
    hides only the raw input."""
    content = json.dumps([{"type": "content", "content": {"type": "text", "text": SECRET}},
                          {"type": "diff", "newText": SECRET}]) if before else None
    return {**chat_item(key, at, kind="tool", title=SECRET if before else None, status=status,
                        content=content), "tool_kind": kind, "whole_content": None}


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
@pytest.mark.parametrize("sent", [as_sent, as_sent_before])
def test_the_phone_draws_a_permission_and_a_tool_row_by_kind(full_shell, ui_contexts, sent):
    page = ui_contexts(full_shell, service_workers="block", viewport={"width": 390, "height": 844}).pages[0]
    page.add_init_script(NO_WORKER)
    statuses = ["completed", "failed", "in_progress", "unknown", "pending", None]
    turns = TurnsRoutes(page, items=[
        *(phone_tool(f"tool-{at}", at, status, before=sent is as_sent_before)
          for at, status in enumerate(statuses, 10)),
        chat_item("reply", 20, role="agent", text="Both files are written."),
        chat_item("question", 30, kind="interaction", ask=interaction("question", "question-1"))])
    turns.permission = sent(secret_permission())
    through_gateway_with_acts(page, turns)
    panel = open_phone_session(page)
    waiting = panel.locator("moxi-sessions-waiting")
    expect(waiting.get_by_role("heading", name="Run a command")).to_be_visible()
    expect(waiting.get_by_text(HIDDEN)).to_be_visible()
    expect(waiting.get_by_text(LEFT)).to_be_visible()
    expect(waiting.locator(".answers button")).to_have_text(["Allow once", "Reject once"])
    chat = panel.locator("moxi-sessions-chat")
    expect(chat.locator('[data-kind="tool"]')).to_have_text(
        [f"Edit {OUTPUT_HIDDEN} {status}" for status in statuses[:4]] + ["Edit pending", "Edit"])
    expect(chat.get_by_text("Both files are written.")).to_be_visible()
    expect(chat.get_by_label("Tell the agent").get_by_label("Summary")).to_be_visible()
    expect(chat.get_by_text(HIDDEN)).to_have_count(0)
    expect(panel.get_by_text(SECRET)).to_have_count(0)
    waiting.get_by_role("button", name="Reject once").click()
    sheet = page.locator("moxi-ui-confirm dialog")
    expect(sheet).to_contain_text("Answer “Run a command” with “Reject once”.")
    expect(sheet).to_contain_text(HIDDEN)
    sheet.get_by_role("button", name="Confirm").click()
    expect(sheet).to_be_hidden()
    assert [body["option"] for _, body in turns.posts] == ["no"]


@pytest.mark.render
@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_the_phones_live_chat_cuts_off_no_text(full_shell, ui_contexts, ui_render, on_page):
    def as_phone(page: Any) -> None:
        page.add_init_script(NO_WORKER)
        turns = TurnsRoutes(page, items=[
            chat_item("ask", 10, role="user", text="Check the release and write its notes."),
            phone_tool("ran", 11, "completed", kind="execute"),
            phone_tool("broke", 12, "failed", kind="search"),
            phone_tool("waits", 13, "pending"),
            chat_item("reply", 20, role="agent", text="The checks pass; one search failed.")])
        turns.permission = as_sent(secret_permission())
        through_gateway_with_acts(page, turns)

    on_page.append(as_phone)
    page = ui_contexts(full_shell, viewport={"width": 390, "height": 844}).pages[0]
    panel = open_phone_session(page)
    expect(panel.locator("moxi-sessions-chat").get_by_text(OUTPUT_HIDDEN)).to_have_count(2)
    ui_render(page, module="sessions", route=f"claude/{SESSION}", fixed_text=True)


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_the_desk_draws_an_edit_from_the_whole_content(full_shell, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    said = {"type": "content", "content": {"type": "text", "text": "done"}}
    TurnsRoutes(page, items=[{
        **chat_item("tool", 10, kind="tool", title="Edit a.py", status="completed",
                    content=json.dumps([said])),
        "whole_content": json.dumps([{"type": "diff", "path": "a.py", "newText": "new line"}, said])}])
    panel = open_session(page)
    row = panel.locator('moxi-sessions-chat [data-kind="tool"]')
    expect(row).to_have_text(re.compile(r"Edit a\.py\s*a\.py\s*new line\s*done\s*completed"))
    expect(panel.locator("moxi-sessions-waiting")).to_contain_text("Shell")
    expect(panel.get_by_text(HIDDEN)).to_have_count(0)


def limited_question() -> dict:
    ask = interaction("question", "question-1")
    ask["schema"] = json.dumps({
        "type": "object",
        "required": ["name"],
        "properties": {
            "name": {"type": "string", "title": "Name"},
            "code": {"type": "string", "title": "Code", "maxLength": 10,
                     "pattern": "[0-9]+"},
        },
    })
    return ask


#: Notes each press and submit that reaches the page, with what it reached and where, in
#: `window.moxiPresses`, so a press that posts nothing can be told from one that never
#: reached the page.
_NOTE_PRESSES = r"""(() => {
  window.moxiPresses = [];
  for (const type of ["pointerdown", "mousedown", "mouseup", "click", "submit"]) {
    addEventListener(type, (event) => {
      const at = event.composedPath()[0];
      const name = at instanceof Element
        ? at.localName + (at.getAttribute("name") ? `[name=${at.getAttribute("name")}]` : "")
        : String(at);
      const point = "clientX" in event ? ` at ${event.clientX},${event.clientY}` : "";
      window.moxiPresses.push(`${type} on ${name}${point}`);
    }, { capture: true });
  }
})()"""

#: The question's state, as one line: its fields' values, whether Answer is drawn and
#: enabled, the focused element, the chat's status line and the presses noted.
_QUESTION_STATE = r"""(article) => {
  let focused = document.activeElement;
  while (focused && focused.shadowRoot && focused.shadowRoot.activeElement) {
    focused = focused.shadowRoot.activeElement;
  }
  const named = (one) => one === null ? "nothing"
    : one.localName + (one.getAttribute("name") ? `[name=${one.getAttribute("name")}]` : "");
  const fields = Object.fromEntries(
    [...article.querySelectorAll("input, select")].map((one) => [one.name, one.value]));
  const answer = article.querySelector('button[value="accept"]');
  const status = article.getRootNode().querySelector('[role="status"]');
  return `fields ${JSON.stringify(fields)}; `
    + `Answer ${answer === null ? "not drawn" : answer.disabled ? "disabled" : "enabled"}; `
    + `focus on ${named(focused)}; `
    + `status ${status === null ? "none" : JSON.stringify(status.textContent)}; `
    + `presses that reached the page: ${(window.moxiPresses || []).join(", ") || "none"}`;
}"""


def open_limited_question(page: Any) -> tuple[Any, TurnsRoutes]:
    turns = TurnsRoutes(page, items=[
        chat_item("reply", 10, role="assistant", text="I need two answers."),
        chat_item("question", 30, kind="interaction", ask=limited_question()),
    ])
    page.add_init_script(_NOTE_PRESSES)
    panel = open_session(page)
    return panel.locator("moxi-sessions-chat").get_by_label("Tell the agent"), turns


def wait_posts(turns: TurnsRoutes, question: Any) -> list:
    """The acts posted after a press in `question`. When none is yet, waits up to 5 s for
    an act's request to finish. Playwright runs the route that records a post only inside
    one of its own calls, so a request sent after the press's click returned is recorded
    during this wait, and never during a sleep. None in that time fails, with the
    question's state and the presses that reached the page."""
    if not turns.posts:
        try:
            question.page.wait_for_event(
                "requestfinished", predicate=lambda request: _ACTS.match(request.url),
                timeout=5000)
        except PlaywrightTimeoutError:
            pass
    assert turns.posts, f"nothing was posted: {question.evaluate(_QUESTION_STATE)}"
    return turns.posts


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_decline_sends_with_an_empty_required_and_an_over_limit_field(full_shell, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    question, turns = open_limited_question(page)
    question.get_by_label("Code").fill("abc12345678")
    expect(question.get_by_label("Code")).to_have_value("abc12345678")
    question.get_by_role("button", name="Decline", exact=True).click()
    assert wait_posts(turns, question) == [("answer", {"session": SESSION,
                                                       "interaction": "question-1",
                                                       "action": "decline"})]


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_cancel_request_sends_with_an_empty_required_and_an_over_limit_field(
        full_shell, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    question, turns = open_limited_question(page)
    question.get_by_label("Code").fill("abc12345678")
    expect(question.get_by_label("Code")).to_have_value("abc12345678")
    question.get_by_role("button", name="Cancel request", exact=True).click()
    assert wait_posts(turns, question) == [("answer", {"session": SESSION,
                                                       "interaction": "question-1",
                                                       "action": "cancel"})]


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_a_value_matching_the_pattern_in_its_middle_is_answered(full_shell, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    question, turns = open_limited_question(page)
    question.get_by_label("Name").fill("Ada")
    question.get_by_label("Code").fill("abc123")
    question.get_by_role("button", name="Answer", exact=True).click()
    posts = wait_posts(turns, question)
    assert len(posts) == 1 and posts[0][0] == "answer"
    assert json.loads(posts[0][1]["content"]) == {"name": "Ada", "code": "abc123"}


#: The line a phone's page shows in the waiting list's place, and its two sentences.
LINE = '[data-line="waiting"]'
SESSIONS_LINE = "Sessions opens at the desk, on the computer's Moxi page."
DESK = "#moxi-panel > .moxi-desk"
NO_ASKS = "No agent is waiting on you."
ASKS_UNREAD = "Can't read what is waiting on you right now."
HAS_TURNS = pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                               reason="turns is not installed")


def no_request(route: Any) -> None:
    route.fulfill(json={"interactions": []})


def phone_page(shell: Any, ui_contexts: Any, *, acts: bool = False, waiting: Any = no_request,
               push_script: str = "") -> tuple:
    """A page of `shell` served as the gateway serves it, with the phone's acts mounted or
    not, and its stand-in for turns, whose read of the open requests `waiting` answers."""
    page = ui_contexts(shell, service_workers="block", viewport={"width": 390, "height": 844}).pages[0]
    page.add_init_script(NO_WORKER)
    turns = TurnsRoutes(page, push_script=push_script)
    turns.waiting = waiting
    if acts:
        through_gateway_with_acts(page, turns)
    else:
        through_gateway_without_acts(page)
    return page, turns


def open_phone_list(page: Any):
    page.goto("/m/sessions/")
    panel = page.locator(PANEL)
    expect(panel).to_be_attached()
    assert page.evaluate("async () => (await import('/m/ui/client.js')).gateway()") is True
    return panel


@HAS_TURNS
@pytest.mark.parametrize("acts", [False, True], ids=["acts-off", "acts-on"])
def test_the_phone_says_no_agent_waits_once_turns_answers_and_nothing_before(
        full_shell, ui_contexts, acts):
    held: list = []
    page, _ = phone_page(full_shell, ui_contexts, acts=acts, waiting=held.append)
    panel = open_phone_list(page)
    deadline = time.monotonic() + 30
    while not held:
        assert time.monotonic() < deadline, "the page did not read turns' open requests"
        page.wait_for_timeout(50)
    expect(panel.locator(LINE)).to_have_count(0)
    expect(panel).not_to_contain_text(NO_ASKS)
    expect(panel).not_to_contain_text(ASKS_UNREAD)
    no_request(held[0])
    expect(panel.locator(LINE)).to_have_text(NO_ASKS)
    expect(panel.locator(LINE)).to_be_visible()
    expect(panel.get_by_role("heading", name="Waiting on you")).to_have_count(0)
    # Only the line stands there: the desk's list and its reads stay at the desk.
    expect(panel.locator("moxi-sessions-list")).to_have_count(0)


@HAS_TURNS
@pytest.mark.parametrize("failed", [lambda route: route.fulfill(status=503, json={"error": "down"}),
                                    lambda route: route.fulfill(json={"interactions": "none"}),
                                    lambda route: route.abort()],
                         ids=["refused", "misshapen", "unreached"])
def test_the_phone_says_it_cannot_read_what_waits_when_turns_read_fails(
        full_shell, ui_contexts, failed):
    page, _ = phone_page(full_shell, ui_contexts, waiting=failed)
    panel = open_phone_list(page)
    expect(panel.locator(LINE)).to_have_text(ASKS_UNREAD)
    expect(panel.locator(LINE)).to_have_css("font-weight", "600")
    expect(panel).not_to_contain_text(NO_ASKS)
    expect(panel.get_by_role("heading", name="Waiting on you")).to_have_count(0)


@HAS_TURNS
def test_the_phone_replaces_the_no_agent_line_when_a_later_read_fails(full_shell, ui_contexts):
    page, turns = phone_page(full_shell, ui_contexts, push_script=f"({_SEND_INTERACTIONS})(null);")
    panel = open_phone_list(page)
    line = panel.locator(LINE)
    expect(line).to_have_text(NO_ASKS)
    expect(line).to_have_css("font-weight", "400")

    turns.waiting = lambda route: route.fulfill(status=503, json={"error": "down"})
    with page.expect_response("**/m/turns/api/interactions") as reread:
        page.evaluate("() => window.sendTurnsInteractions({interactions: null})")
    assert reread.value.status == 503
    expect(page.locator("#moxi-panel[data-reading]")).to_have_count(0)
    expect(line).to_have_text(ASKS_UNREAD)

    page.evaluate("() => window.sendTurnsInteractions([])")
    expect(line).to_have_text(NO_ASKS)
    expect(line).to_have_css("font-weight", "400")


@HAS_TURNS
def test_the_phone_with_a_request_open_draws_the_list_and_no_line(full_shell, ui_contexts):
    page, _ = phone_page(full_shell, ui_contexts, waiting=None)
    panel = open_phone_list(page)
    expect(panel.locator("moxi-sessions-waiting").get_by_role(
        "heading", name="Waiting on you")).to_be_visible()
    expect(panel.locator(LINE)).to_have_count(0)
    expect(panel).not_to_contain_text(NO_ASKS)


@HAS_TURNS
def test_a_sessions_own_address_on_the_phone_draws_its_chat_and_no_line(full_shell, ui_contexts):
    page, _ = phone_page(full_shell, ui_contexts)
    with page.expect_response("**/m/turns/api/interactions"):
        page.goto(f"/m/sessions/claude/{SESSION}")
    panel = page.locator(PANEL)
    expect(panel.locator("moxi-sessions-chat")).to_contain_text("I need two answers.")
    expect(panel.locator(LINE)).to_have_count(0)
    expect(panel).not_to_contain_text(NO_ASKS)


@HAS_TURNS
def test_the_desk_says_nothing_where_no_request_is_open(full_shell, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    turns = TurnsRoutes(page)
    turns.waiting = no_request
    with page.expect_response("**/m/turns/api/interactions"):
        page.goto("/m/sessions/")
    panel = page.locator(PANEL)
    expect(panel.locator("moxi-sessions-list")).to_be_visible()
    expect(panel.locator(LINE)).to_have_count(0)
    expect(panel).not_to_contain_text(NO_ASKS)
    expect(panel.get_by_role("heading", name="Waiting on you")).to_have_count(0)


def test_a_phone_without_turns_shows_the_desk_line_and_no_waiting_line(small_shell, ui_contexts):
    page = ui_contexts(small_shell, service_workers="block", viewport={"width": 390, "height": 844}).pages[0]
    page.add_init_script(NO_WORKER)
    through_gateway_without_acts(page)
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    page.goto("/m/sessions/")
    desk = page.locator(DESK)
    expect(desk.locator("[data-line=desk]")).to_have_text(SESSIONS_LINE)
    expect(desk.get_by_role("link", name="Home", exact=True)).to_be_visible()
    expect(page.locator(PANEL)).to_have_count(0)
    expect(page.locator(LINE)).to_have_count(0)
    assert not any("/m/turns/" in url for url in asked)


@pytest.mark.render
@HAS_TURNS
def test_the_phones_page_with_no_request_open_cuts_off_no_text(full_shell, ui_contexts, ui_render, on_page):
    def as_phone(page: Any) -> None:
        page.add_init_script(NO_WORKER)
        turns = TurnsRoutes(page)
        turns.waiting = no_request
        through_gateway_without_acts(page)

    on_page.append(as_phone)
    page = ui_contexts(full_shell, viewport={"width": 390, "height": 844}).pages[0]
    panel = open_phone_list(page)
    expect(panel.locator(LINE)).to_have_text(NO_ASKS)
    # The list's own render test shoots `sessions`; this state is shot under its own name.
    ui_render(page, module="sessions", route="#phone-no-request", fixed_text=True)
    expect(page.locator(PANEL).locator(LINE)).to_have_text(NO_ASKS)


# -- through a real gateway -------------------------------------------------------------

def _gateway(tmp_path_factory, name: str, *, only: tuple[str, ...] | None = None):
    """A gateway-mode shell and the bridge to it, over this install or over the modules
    `only` names. `gateway_shell` leaves out the tunnel module alone, so a smaller shell is
    made unstarted and told the rest; one that lost its picked port to another program is
    made again on another."""
    _phone = pytest.importorskip("moxi_ui.testing.phone", reason="ui is not installed")
    left = [] if only is None else [found.name for found in modules.scan() if found.name not in only]
    for attempt in range(_phone.PORT_TRIES):
        root = tmp_path_factory.mktemp(name)
        if only is None:
            shell = _phone.gateway_shell(root, [], env=env_of(root)["env"])
            break
        shell = _phone.gateway_shell(root, [], env=env_of(root)["env"], start=False)
        shell.leave_out = tuple(dict.fromkeys([*shell.leave_out, *left]))
        shell.start()
        try:
            _phone.wait_hold(shell, shell.gateway_port)
            break
        except AssertionError:
            shell.stop()
            if attempt == _phone.PORT_TRIES - 1:
                raise
    try:
        bridge = _phone.PhoneBridge(shell.home, shell.gateway_port).start()
    except BaseException:
        shell.stop()
        raise
    return _phone, shell, bridge


@pytest.fixture(scope="module")
def full_gw(tmp_path_factory):
    _phone, shell, bridge = _gateway(tmp_path_factory, "waiting-gw")
    try:
        yield _phone, shell, bridge
    finally:
        bridge.stop()
        shell.stop()


@pytest.fixture(scope="module")
def small_gw(tmp_path_factory):
    _phone, shell, bridge = _gateway(tmp_path_factory, "waiting-small-gw", only=("sessions", "ui"))
    try:
        yield _phone, shell, bridge
    finally:
        bridge.stop()
        shell.stop()


@pytest.fixture
def paired(ui_browser):
    """Pairs a phone with a gateway's shell: its page, with workers blocked so that the
    shell's document comes from the network, where a test may serve it with the acts on,
    and the list every error the page logs from then on is added to. Chromium is launched
    per bridge, since its SPKI flag is a launch argument."""
    browsers: list = []

    def pair(gw: tuple) -> tuple:
        _phone, shell, bridge = gw
        browser = bridge.launch(ui_browser.browser_type)
        browsers.append(browser)
        context = browser.new_context(**_phone.PhoneBridge.context_args(
            ui_browser.browser_type.name, ignore_https_errors=True), service_workers="block")
        page = _phone.pair_page(context, shell, worker=False)
        seen: list[str] = []
        page.on("console", lambda msg: seen.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: seen.append(str(err)))
        return page, seen

    yield pair
    for browser in browsers:
        browser.close()


def policy_errors(seen: list[str]) -> list[str]:
    """The logged errors that name a policy the gateway serves the page under."""
    return [e for e in seen if "policy" in e.lower() or "trusted" in e.lower()]


def acts_on(page: Any, origin: str) -> None:
    """Serves the shell's document at sessions' own address with the phone's acts on, as
    the gateway does on its socket endpoint. The fetch carries the mark the gateway's
    worker puts on a navigation it sends on, since Playwright's own client sends no
    `Sec-Fetch-*` headers."""
    def serve(route: Any) -> None:
        response = route.fetch(headers={**route.request.headers, "x-moxi-navigation": "1"})
        text = re.sub(r' data-gateway-reason="[^"]*"', "", response.text())
        route.fulfill(response=response, body=text.replace('data-gateway-acts="off"', 'data-gateway-acts="on"'))

    page.route(re.compile(re.escape(origin) + r"/m/sessions/(\?.*)?$"), serve)


@HAS_TURNS
@pytest.mark.parametrize("width", [360, 400])
def test_through_the_gateway_the_phone_says_no_agent_waits_and_fits_with_the_acts_off_and_on(
        full_gw, paired, ui_width_check, width):
    origin = full_gw[0].ORIGIN
    page, seen = paired(full_gw)
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(f"{origin}/m/sessions/")
    panel = page.locator(PANEL)
    expect(page.locator("html")).to_have_attribute("data-gateway-acts", "off")
    expect(panel.locator(LINE)).to_have_text(NO_ASKS)
    expect(panel.locator(LINE)).to_be_visible()
    ui_width_check(page, width=width)
    acts_on(page, origin)
    page.goto(f"{origin}/m/sessions/")
    expect(page.locator("html")).to_have_attribute("data-gateway-acts", "on")
    expect(panel.locator(LINE)).to_have_text(NO_ASKS)
    ui_width_check(page, width=width)
    assert policy_errors(seen) == [], seen


@pytest.mark.parametrize("width", [360, 400])
def test_through_the_gateway_a_phone_without_turns_shows_the_desk_line_and_fits(
        small_gw, paired, ui_width_check, width):
    origin = small_gw[0].ORIGIN
    page, seen = paired(small_gw)
    page.set_viewport_size({"width": width, "height": 800})
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    page.goto(f"{origin}/m/sessions/")
    desk = page.locator(DESK)
    expect(desk.locator("[data-line=desk]")).to_have_text(SESSIONS_LINE)
    expect(desk.get_by_role("link", name="Home", exact=True)).to_be_visible()
    expect(page.locator(PANEL)).to_have_count(0)
    expect(page.locator(LINE)).to_have_count(0)
    ui_width_check(page, width=width)
    assert not any("/m/turns/" in url for url in asked)
    assert policy_errors(seen) == [], seen


def test_the_phone_reaches_sessions_page_and_its_one_read_but_no_desk_read(
        tmp_path_factory):
    _phone = pytest.importorskip("moxi_ui.testing.phone", reason="ui is not installed")
    root = tmp_path_factory.mktemp("acp-gw")
    shell = _phone.gateway_shell(root, [], env=env_of(root)["env"])
    bridge = _phone.PhoneBridge(shell.home, shell.gateway_port).start()
    try:
        phone = bridge.pair(shell)
        status, _, _data = phone.request("GET", "/m/sessions/page.js")
        assert status == 200, status
        status, _, data = phone.request("GET", "/m/sessions/api/phone")
        assert status == 200 and set(data) == {"shape"}, (status, data)
        for path in ("/m/sessions/api/list", "/m/sessions/api/session",
                     "/m/sessions/api/window"):
            status, _, _data = phone.request("GET", path)
            assert status == 404, (path, status)
    finally:
        bridge.stop()
        shell.stop()


SUBAGENT = "agent-7"
TITLE = "Check the links"

#: Adds each value given to `window.sendTurnsSessions` to the shell's push stream as an
#: event of turns' topic `sessions`, and the newest one again at the start of each stream
#: that asks for the topic, so the page gets the list of agents the test names, when it
#: names it. It wraps the fetch `_DROP_TURNS` already wraps, so the real topic stays out.
_SEND_SESSIONS = r"""(value) => {
  const fetched = window.fetch.bind(window);
  const encoder = new TextEncoder();
  const streams = new Set();
  let newest = value;
  const block = (one) => encoder.encode(`event: turns.sessions\ndata: ${JSON.stringify(one)}\n\n`);
  window.sendTurnsSessions = (one) => {
    newest = one;
    for (const out of [...streams]) {
      try { out.enqueue(block(one)); } catch { streams.delete(out); }
    }
  };
  window.fetch = async (input, init) => {
    const answer = await fetched(input, init);
    const url = decodeURIComponent(typeof input === "string" ? input : input.url);
    if (!url.includes("/m/ui/api/push") || !url.includes("turns.sessions") || answer.body === null) return answer;
    let own = null;
    const body = answer.body.pipeThrough(new TransformStream({
      start(out) {
        own = out;
        streams.add(out);
        if (newest !== null) out.enqueue(block(newest));
      },
      flush() { streams.delete(own); },
    }));
    return new Response(body, { status: answer.status, statusText: answer.statusText, headers: answer.headers });
  };
}"""

_SEND_INTERACTIONS = _SEND_SESSIONS.replace("turns.sessions", "turns.interactions").replace(
    "sendTurnsSessions", "sendTurnsInteractions")


def agent_entry(agent_id: str, description: str | None) -> dict:
    """One entry of a session's list of agents, in turns' declared shape."""
    return {"id": agent_id, "kind": "subagent", "state": "running", "final": None,
            "description": description, "parent_id": None}


def sessions_value(entries: list[dict]) -> dict:
    """The value of turns' `/api/sessions` and of its topic, with the one live row holding
    `entries` as its list of agents."""
    return {"now": time.time(), "listed": True, "harness_names": {"claude": "Claude Code"},
            "detail": None, "home": "/home/you", "reach": None,
            "sessions": [{**live_row(), "agents": {"entries": entries, "complete": True}}]}


def from_agent(row: dict, agent_id: str = SUBAGENT) -> dict:
    """A chat item or interaction as a subagent's; an interaction item carries the id only
    on its interaction, as turns' host gives it."""
    if isinstance(row.get("interaction"), dict):
        return {**row, "interaction": {**row["interaction"], "agent_id": agent_id}}
    return {**row, "agent_id": agent_id}


def sub_permission(key: str = "permission-sub", title: str = "Fetch") -> dict:
    ask = from_agent(interaction("permission", key))
    return {**ask, "detail": {**ask["detail"], "title": title}}


class AgentRoutes(TurnsRoutes):
    """turns' routes with a list of agents on the live row and the open requests given."""

    def __init__(self, page: Any, *, entries: list[dict], asks: list[dict] | None = None,
                 items: list[dict] | None = None) -> None:
        super().__init__(page, items=items)
        self.entries = entries
        self.asks = asks

    def _interactions(self, route: Any) -> None:
        route.fulfill(json={"interactions": self.asks if self.asks is not None else [self.permission]})

    def _sessions(self, route: Any) -> None:
        route.fulfill(json=sessions_value(self.entries))


def subagent_items() -> list[dict]:
    """A subagent's message, thought, plan, tool call and retry line."""
    return [from_agent(row) for row in (
        chat_item("sub-message", 10, role="agent", text="Two links are broken."),
        chat_item("sub-thought", 11, kind="thought", text="weighing it", collapsed=True),
        chat_item("sub-plan", 12, kind="plan", title="Plan",
                  plan=json.dumps([{"content": "Open each link", "status": "pending"}])),
        chat_item("sub-tool", 13, kind="tool", title="Shell", status="completed", content="ok"),
        {**chat_item("sub-retry", 14, kind="moxi", text="Retrying (attempt 2)", state="retrying"),
         "event": "retry"},
    )]


def expect_labels(chat: Any, name: str) -> None:
    expect(chat.locator('[data-kind="message"] p.dim')).to_have_text(f"agent · {name}")
    expect(chat.locator('[data-kind="thought"] summary')).to_have_text(f"thought · {name}")
    expect(chat.locator('[data-kind="plan"] > p.dim')).to_have_text(f"Plan · {name}")
    expect(chat.locator('[data-kind="tool"] > p.dim')).to_have_text(f"Shell · {name}")
    expect(chat.locator('[data-kind="moxi"] > p.dim')).to_have_text(f"moxi · {name}")


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
@pytest.mark.parametrize(("entries", "name"), [
    ([agent_entry(SUBAGENT, TITLE)], TITLE),
    ([agent_entry(SUBAGENT, None), agent_entry("agent-8", "Another")], SUBAGENT),
    ([agent_entry("agent-8", "Another")], SUBAGENT),
], ids=["title", "no-title", "not-listed"])
def test_a_subagent_s_items_show_its_title_or_its_id(full_shell, ui_contexts, entries, name):
    page = ui_contexts(full_shell).pages[0]
    AgentRoutes(page, entries=entries, items=subagent_items())
    expect_labels(open_session(page).locator("moxi-sessions-chat"), name)


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
@pytest.mark.parametrize(("description", "name"), [(TITLE, TITLE), (None, SUBAGENT)],
                         ids=["title", "no-title"])
def test_a_subagent_s_request_shows_its_name_in_the_chat_and_beside_the_link(
        full_shell, ui_contexts, description, name):
    page = ui_contexts(full_shell).pages[0]
    ask = from_agent(interaction("permission", "permission-1"))
    turns = AgentRoutes(page, entries=[agent_entry(SUBAGENT, description)], asks=[ask],
                        items=[chat_item("permission", 20, kind="interaction", ask=ask)])
    panel = open_session(page)

    chat = panel.locator("moxi-sessions-chat")
    inline = chat.get_by_role("article", name=f"Shell · {name}", exact=True)
    expect(inline.get_by_role("heading", level=3)).to_have_text(f"Shell · {name}")
    expect(inline.get_by_role("button", name="Allow once")).to_be_visible()

    waiting = panel.locator("moxi-sessions-waiting")
    expect(waiting.locator("p.who")).to_have_text(f"{SESSION} · {name}")
    expect(waiting.locator("p.who").get_by_role("link", name=SESSION, exact=True)).to_be_visible()
    expect(waiting.locator("article")).to_have_attribute("aria-label", "Shell")
    expect(waiting.get_by_role("heading", level=3)).to_have_text("Shell")

    with page.expect_response("**/m/turns/api/answer"):
        waiting.get_by_role("button", name="Allow once").click()
    assert turns.posts == [("answer", {"session": SESSION, "interaction": "permission-1",
                                       "option": "once"})]


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_a_waiting_request_stays_answerable_when_two_harnesses_share_its_session_id(full_shell, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    ask = sub_permission()
    entries = [agent_entry(SUBAGENT, TITLE)]
    turns = AgentRoutes(page, entries=entries, asks=[ask],
                        items=[chat_item("permission", 20, kind="interaction", ask=ask)])
    page.add_init_script(f"({_SEND_SESSIONS})(null)")
    panel = open_session(page)
    who = panel.locator("moxi-sessions-waiting p.who")
    link = who.get_by_role("link", name=SESSION, exact=True)
    expect(link).to_have_attribute("href", f"/m/sessions/claude/{SESSION}")
    expect(who).to_have_text(f"{SESSION} · {TITLE}")
    chat = panel.locator("moxi-sessions-chat")
    expect(chat.get_by_role("article", name=f"Fetch · {TITLE}")).to_be_visible()

    value = sessions_value(entries)
    owner = value["sessions"][0]
    other = {**owner, "key": "grok-live", "harness": "grok",
             "facts": {**owner["facts"], "interactions": 0},
             "agents": {"entries": [agent_entry(SUBAGENT, "Grok agent")], "complete": True}}
    value["sessions"].insert(0, other)
    page.evaluate("value => window.sendTurnsSessions(value)", value)

    expect(link).to_have_count(0, timeout=5000)
    expect(who).to_have_text(f"{SESSION} · {SUBAGENT}")
    expect(chat.get_by_role("article", name=f"Fetch · {SUBAGENT}")).to_be_visible()
    card = panel.locator("moxi-sessions-waiting").get_by_role("article", name="Fetch")
    with page.expect_response("**/m/turns/api/answer"):
        card.get_by_role("button", name="Allow once").click()
    assert turns.posts == [("answer", {"session": SESSION, "interaction": ask["interaction"],
                                       "option": "once"})]


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_a_request_from_a_subagent_s_own_session_is_named_from_the_row_that_holds_it(
        full_shell, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    ask = {**from_agent(interaction("permission", "permission-1"), "child-1"), "session_id": "child-1"}
    AgentRoutes(page, entries=[agent_entry("child-1", TITLE)], asks=[ask], items=[])
    waiting = open_session(page).locator("moxi-sessions-waiting")
    expect(waiting.locator("p.who")).to_have_text(f"child-1 · {TITLE}")
    expect(waiting.locator("p.who").get_by_role("link")).to_have_count(0)


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_a_list_of_agents_that_arrives_later_turns_the_id_into_the_title(full_shell, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    AgentRoutes(page, entries=[], items=[from_agent(chat_item("sub-message", 10, role="agent", text="Two links are broken."))])
    page.add_init_script(f"({_SEND_SESSIONS})(null)")
    chat = open_session(page).locator("moxi-sessions-chat")
    label = chat.locator('[data-kind="message"] p.dim')
    expect(label).to_have_text(f"agent · {SUBAGENT}")
    page.evaluate("(value) => window.sendTurnsSessions(value)", sessions_value([agent_entry(SUBAGENT, TITLE)]))
    expect(label).to_have_text(f"agent · {TITLE}")
    page.evaluate("(value) => window.sendTurnsSessions(value)", sessions_value([agent_entry(SUBAGENT, "Fix the links")]))
    expect(label).to_have_text("agent · Fix the links")
    page.evaluate("(value) => window.sendTurnsSessions(value)", sessions_value([]))
    expect(label).to_have_text(f"agent · {SUBAGENT}")


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_the_phone_shows_a_subagent_by_its_id(full_shell, ui_contexts):
    page = ui_contexts(full_shell, service_workers="block", viewport={"width": 390, "height": 844}).pages[0]
    page.add_init_script("if (navigator.serviceWorker) navigator.serviceWorker.register = () => Promise.resolve();")
    through_gateway_without_acts(page)
    ask = from_agent(interaction("permission", "permission-1"))
    AgentRoutes(page, entries=[agent_entry(SUBAGENT, TITLE)], asks=[ask], items=[
        from_agent(chat_item("sub-message", 10, role="agent", text="Two links are broken.")),
        chat_item("permission", 20, kind="interaction", ask=ask),
    ])
    # The phone reads no `/api/sessions`: the list comes through the topic, its titles
    # redacted.
    page.add_init_script(f"({_SEND_SESSIONS})({json.dumps(sessions_value([agent_entry(SUBAGENT, None)]))})")
    panel = open_phone_session(page)
    chat = panel.locator("moxi-sessions-chat")
    expect(chat.locator('[data-kind="message"] p.dim')).to_have_text(f"agent · {SUBAGENT}")
    expect(chat.get_by_role("article", name=f"Run a command · {SUBAGENT}", exact=True)).to_be_visible()
    waiting = panel.locator("moxi-sessions-waiting")
    expect(waiting.locator("p.who")).to_have_text(f"{SESSION} · {SUBAGENT}")
    expect(waiting.locator("p.who").get_by_role("link", name=SESSION, exact=True)).to_be_visible()
    expect(panel.get_by_text(TITLE)).to_have_count(0)


#: Finds the shadow root of the first element `name` in the document, through every
#: shadow root on the way.
_ROOT_OF = r"""(name) => {
  const walk = (node) => {
    const found = node.querySelector(name);
    if (found !== null) return found.shadowRoot;
    for (const one of node.querySelectorAll("*")) {
      const inner = one.shadowRoot === null ? null : walk(one.shadowRoot);
      if (inner !== null) return inner;
    }
    return null;
  };
  return walk(document);
}"""

#: Each element the chat and the waiting list draw for an item or request, as markup with
#: lit's comment markers left out, and as text.
_DRAWN = r"""() => {
  const root = """ + _ROOT_OF + r""";
  const plain = (one) => ({ html: one.outerHTML.replace(/<!--[\s\S]*?-->/g, ""), text: one.innerText });
  return {
    chat: [...root("moxi-sessions-chat").querySelectorAll("ol.chat > *")].map(plain),
    waiting: [...root("moxi-sessions-waiting").querySelectorAll("ol > li")].map(plain),
  };
}"""


def main_items(ask: dict) -> list[dict]:
    """The main agent's message, thought, plan, tool call, delivery and request."""
    return [
        chat_item("reply", 10, role="agent", text="I need two answers."),
        chat_item("thought", 20, kind="thought", text="weighing it", collapsed=True),
        chat_item("plan", 30, kind="plan", title="Plan",
                  plan=json.dumps([{"content": "Write the fix", "status": "pending"}])),
        chat_item("tool", 40, kind="tool", title="Edit", status="completed", content="done"),
        chat_item("delivery", 50, kind="delivery", text="Check the release", state="queued"),
        chat_item("permission", 60, kind="interaction", ask=ask),
    ]


def drawn(page: Any) -> dict:
    """What `_DRAWN` gives on `page`."""
    return page.evaluate(f"({_DRAWN})()")


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_the_main_agent_s_items_are_drawn_the_same_beside_a_subagent(full_shell, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    main_ask = interaction("permission", "permission-1")
    turns = AgentRoutes(page, entries=[agent_entry(SUBAGENT, TITLE)], asks=[main_ask],
                        items=main_items(main_ask))
    panel = open_session(page)
    chat = panel.locator("moxi-sessions-chat")
    expect(chat.locator("ol.chat > li")).to_have_count(5)
    expect(chat.get_by_role("article", name="Shell", exact=True)).to_be_visible()
    expect(panel.locator("moxi-sessions-waiting").locator("p.who")).to_have_text(SESSION)
    alone = drawn(page)

    ask = sub_permission()
    turns.asks = [main_ask, ask]
    turns.items = sorted(main_items(main_ask) + [
        from_agent(chat_item("sub-message", 15, role="agent", text="Two links are broken.")),
        from_agent(chat_item("sub-tool", 45, kind="tool", title="Edit", status="completed", content="done")),
        chat_item("permission-sub", 65, kind="interaction", ask=ask),
    ], key=lambda row: row["at"])
    panel = open_session(page)
    chat = panel.locator("moxi-sessions-chat")
    expect(chat.locator('[data-kind="message"] p.dim').nth(1)).to_have_text(f"agent · {TITLE}")
    expect(chat.get_by_role("article", name=f"Fetch · {TITLE}", exact=True)).to_be_visible()
    expect(panel.locator("moxi-sessions-waiting").locator("p.who").nth(1)).to_have_text(f"{SESSION} · {TITLE}")
    beside = drawn(page)

    def main_only(rows: list[dict]) -> list[dict]:
        return [row for row in rows if TITLE not in row["text"]]

    assert len(main_only(beside["chat"])) == len(alone["chat"]) == 6
    assert main_only(beside["chat"]) == alone["chat"]
    assert main_only(beside["waiting"]) == alone["waiting"]
    assert all('class="agent"' not in row["html"] for row in alone["chat"] + alone["waiting"])


@pytest.mark.skipif(not any(found.name == "turns" for found in modules.scan()),
                    reason="turns is not installed")
def test_a_title_is_shown_as_text_and_a_long_one_wraps_at_390_px(full_shell, ui_contexts):
    page = ui_contexts(full_shell, viewport={"width": 390, "height": 844}).pages[0]
    ask = from_agent(interaction("permission", "permission-1"), "agent-long")
    long_title = "L" * 200
    AgentRoutes(page, entries=[agent_entry(SUBAGENT, "<b>bold</b> links"), agent_entry("agent-long", long_title)],
                asks=[ask], items=[
                    from_agent(chat_item("sub-message", 10, role="agent", text="Two links are broken.")),
                    from_agent(chat_item("long-message", 15, role="agent", text="A long one."), "agent-long"),
                    chat_item("permission", 20, kind="interaction", ask=ask),
                ])
    panel = open_session(page)
    chat = panel.locator("moxi-sessions-chat")
    labels = chat.locator('[data-kind="message"] p.dim')
    expect(labels.first).to_have_text("agent · <b>bold</b> links")
    expect(chat.locator("b")).to_have_count(0)
    expect(labels.nth(1)).to_have_text(f"agent · {long_title}")
    expect(chat.get_by_role("article", name=f"Shell · {long_title}", exact=True)).to_be_visible()
    expect(panel.locator("moxi-sessions-waiting").locator("p.who")).to_have_text(f"{SESSION} · {long_title}")
    widths = page.evaluate(r"""() => {
      const root = """ + _ROOT_OF + r""";
      const wide = (one) => one.scrollWidth > one.clientWidth;
      const chat = root("moxi-sessions-chat");
      const waiting = root("moxi-sessions-waiting");
      return { document: wide(document.scrollingElement), chat: wide(chat.querySelector("ol.chat")),
               items: [...chat.querySelectorAll("ol.chat > *")].some(wide),
               waiting: [...waiting.querySelectorAll("li, p.who")].some(wide) };
    }""")
    assert widths == {"document": False, "chat": False, "items": False, "waiting": False}
