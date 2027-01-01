"""The Sessions list and transcript with synthetic uploads in the Chat store."""

from __future__ import annotations

import re
import sys
from datetime import datetime, timezone
from urllib.parse import quote

import pytest
from playwright.sync_api import expect

from moxi_sessions import chat, source
from test_browser_list import open_list, row

pytestmark = [pytest.mark.browser, pytest.mark.render,
              pytest.mark.timeout(600, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux")]

APP = "seed-notes"
TITLED = f"{APP}:seed-trays"
UNTITLED = f"{APP}:plant-label"
TITLE = "Sorting seed trays for the spring seedling exchange"
LIST_ROUTE = "?harness=chat#uploaded-chats"
CHAT_ROUTE = "chat/" + quote(TITLED, safe="")
PROMPT = "Which tray needs the cooler shelf?"
REPLY = "Put the fern tray on the cooler shelf."
THOUGHT = "Check which tray holds the ferns."


@pytest.fixture(scope="module")
def chat_shell(ui_shell):
    store = source.upload_root("chat", ui_shell.env) / APP
    store.mkdir(parents=True)
    at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    def message(message_id, role, *blocks):
        return dict(type="message", id=message_id, role=role, at=at, blocks=list(blocks))

    for session_id, title, messages in (
        ("seed-trays", TITLE, (
            message("question", "user",
                    dict(type="text", text=PROMPT),
                    dict(type="attachment", name="shelf-notes.txt", text="The lower shelf is cooler."),
                    dict(type="file", name="tray-map.pdf")),
            message("reply", "assistant",
                    dict(type="thinking", text=THOUGHT),
                    dict(type="tool_use", name="check_tray", id="call", input={"tray": "fern"}),
                    dict(type="tool_result", tool_use_id="call", text="Fern tray"),
                    dict(type="text", text=REPLY)),
        )),
        ("plant-label", None, (
            message("question", "user", dict(type="text", text="Label this tray.")),
        )),
    ):
        header = dict(app=APP, id=session_id, title=title, created_at=at,
                      updated_at=at, read_by="fixture")
        (store / f"{session_id}.jsonl").write_bytes(b"".join(chat.lines(header, messages)))
    return ui_shell


@pytest.fixture
def ui_contexts(ui_contexts):
    """Expand the transcript's tool fold in each fresh screenshot context."""
    def open_context(*args, **kwargs):
        context = ui_contexts(*args, **kwargs)
        context.pages[0].add_init_script("""(() => {
            const deadline = performance.now() + 10000;
            function openTools() {
                if (location.pathname.startsWith("/m/sessions/chat/")) {
                    const panel = document.querySelector("#moxi-panel > moxi-sessions-page");
                    const thread = panel?.shadowRoot?.querySelector("moxi-sessions-thread");
                    const fold = thread?.shadowRoot?.querySelector('[data-kind="tools"] > button');
                    if (fold) {
                        if (fold.getAttribute("aria-expanded") === "false") fold.click();
                        return;
                    }
                }
                if (performance.now() < deadline) requestAnimationFrame(openTools);
            }
            requestAnimationFrame(openTools);
        })()""")
        return context

    return open_context


def test_uploaded_chats_show_the_title_app_and_filter(chat_shell, ui_contexts, ui_render):
    page = ui_contexts(chat_shell, viewport={"width": 390, "height": 844}).pages[0]
    view = open_list(page)
    view.get_by_role("button", name="Harness: all").click()
    view.get_by_role("menuitemradio", name=re.compile(r"^Chat\b")).click()
    expect(view.get_by_role("button", name="Harness: Chat")).to_be_visible()
    expect(view.locator("moxi-ui-row")).to_have_count(2)
    for session, title in ((TITLED, TITLE), (UNTITLED, "Chat session")):
        chat_row = row(view, "chat", session)
        expect(chat_row.locator(".name")).to_have_text(title)
        app = chat_row.get_by_text(f"{APP} · uploaded", exact=True)
        expect(app).to_be_visible()
    ui_render(page, module="sessions", route=LIST_ROUTE, fixed_text=True)


def test_an_opened_chat_shows_both_messages_and_their_blocks(chat_shell, ui_contexts, ui_render):
    page = ui_contexts(chat_shell).pages[0]
    view = open_list(page)
    chat_row = row(view, "chat", TITLED)
    chat_row.get_by_role("button", name=f"Open {TITLE}").click()
    chat_row.get_by_role("link", name="Open", exact=True).click()
    thread = page.locator("moxi-sessions-thread")
    user = thread.locator('li[data-kind="message"][data-role="user"]')
    for text in (PROMPT, "[attachment shelf-notes.txt]", "The lower shelf is cooler.",
                 "[file tray-map.pdf]"):
        expect(user).to_contain_text(text)
    assistant = thread.locator('li[data-kind="message"][data-role="assistant"][data-reasoning="false"]')
    expect(assistant.get_by_text(REPLY, exact=True)).to_be_visible()
    fold = thread.get_by_role("button", name="1 tool call", exact=True)
    expect(fold).to_have_attribute("aria-expanded", "true")
    expect(thread.get_by_text(THOUGHT, exact=True)).to_be_visible()
    expect(thread.get_by_text(re.compile(r"^check_tray\("))).to_be_visible()
    expect(thread.get_by_text("Result: 9 B", exact=True)).to_be_visible()
    ui_render(page, module="sessions", route=CHAT_ROUTE, fixed_text=True)
