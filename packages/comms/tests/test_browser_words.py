"""A send and a relay in the Comms page, at phone and desktop widths."""

import re

import pytest
from playwright.sync_api import expect

import roster_kit
from moxi_comms import machine_line, words
from roster_kit import holding
from test_browser_page import (  # noqa: F401 -- fixtures, found by pytest by name
    P, PLANNER, R, T, _shown_times, agent, ask_him, bound, cold_shim, open_page, page_shell, visit)
from test_page_messages import set_row
from test_reply_enforcement import last

pytestmark = [pytest.mark.browser, pytest.mark.timeout(300, method="thread"),
              pytest.mark.parametrize("backend", ["local"], indirect=True)]


@pytest.mark.render
@pytest.mark.parametrize("width", [390, 1280])
def test_words_in_unread_messages_thread_and_reply(
        page_shell, rig, ui_contexts, ui_render, ui_times, width):
    cold_shim(rig, PLANNER)
    bound(rig, P)
    carried = words.compose(words.Words(("B.",), "A or B?"))
    body = "Order."
    stored = f"{body}\n{carried}"
    relay = rig.record.post_as_identity(
        R, rig.names_channel, machine_line.compose([P], stored, posture="none"))
    shell = page_shell()
    roster_kit.current(shell, holding([P]))
    page, root, _ = open_page(shell, ui_contexts, [])
    page.set_viewport_size({"width": width, "height": 900})
    message = agent(root, P).get_by_role("button", name="Message", exact=True)
    expect(message).to_be_visible()
    page.set_default_timeout(5000)
    message.click()
    box = root.locator('[data-part="box"][data-to="planner"]')
    text = "Start with B."
    box.locator("textarea").fill(text)
    send = box.get_by_role("button", name="Send", exact=True)
    expect(send).to_be_enabled()
    send.click()
    expect(root.locator('[data-line="dry"] .k')).to_have_text(re.compile(rf"^Sent {T}$"))
    sent = last(rig)
    held = agent(root, P).locator('[data-line="held"] .msg')
    expect(held).to_have_count(2)
    # Move both messages to the unread state as when a session takes a digest.
    set_row(relay.id, P, state="in_digest", digested_once=1)
    set_row(sent.id, P, state="in_digest", digested_once=1)

    root = visit(page, f"agent/{P}")
    phrased = 'Quotes you: "B." Asked: "A or B?"'
    unread = agent(root, P).locator('[data-line="unread"]')
    expect(unread.locator(".msg")).to_have_text([
        re.compile(rf"^{T} from reviewer · {re.escape(body)}\s+{re.escape(phrased)}$"),
        re.compile(rf"^{T} from you · {re.escape(text)}$"),
    ])
    today = root.locator('[data-group="today"]')
    expect(today.locator(f'moxi-ui-row[data-message="{sent.id}"]')).to_have_attribute("lead", text)
    expect(today.locator(f'moxi-ui-row[data-message="{relay.id}"]')).to_have_attribute(
        "lead", f"{body} {phrased}")
    expect(root.get_by_text("::words", exact=False)).to_have_count(0)
    # The render fixture covers both widths, with one picture set per route.
    renders = width == 1280 and ui_times.clock == "12-hour"
    if renders:
        ui_render(page, module="comms", route=f"agent/{P}", fixed_text=True)

    agent(root, P).get_by_role("button", name=f"All mail with {P}").click()
    thread = agent(root, P).locator('[data-part="thread"]')
    expect(thread.locator(f'.tm[data-message="{sent.id}"] .msg')).to_have_text(text)
    expect(thread.locator(f'.tm[data-message="{relay.id}"] .msg')).to_have_text(
        f"{body}\n{phrased}")
    expect(root.get_by_text("::words", exact=False)).to_have_count(0)
    if renders:
        ui_render(page, module="comms", route=f"mail/{P}", fixed_text=True)

    ask_him(rig, R, stored)
    reply = agent(root, R).get_by_role("button", name="Reply", exact=True)
    expect(reply).to_be_visible()
    reply.click()
    quote = root.locator('[data-line="quote"] .msg')
    expect(quote).to_have_text(f"{body}\n{phrased}")
    expect(root.get_by_text("::words", exact=False)).to_have_count(0)
