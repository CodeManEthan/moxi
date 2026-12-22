"""comms' `send` block in a browser, placed by another page through the shell with `to`, its
comms page server asking the rig's daemon: the contract check, a send end to end with its
receipt, the session's working line with turns, and the small install with no `Deliver`.
The Comms page draws its own box with the same element (`test_browser_page.py`).

The shell and its kit are `test_browser_page.py`'s: each test starts its own shell after its
rig, with the rig's roots in the shell's environment.
"""

from __future__ import annotations

import re
from typing import Any

import pytest
from playwright.sync_api import expect

import roster_kit
from conftest import cache_absent
from roster_kit import holding
from test_browser_page import (  # noqa: F401 -- a fixture, found by pytest by name
    SMALL, T, TurnsStub, bound, cold_shim, needs_turns, page_shell)
from test_reply_enforcement import PLANNER, P, last

from moxi_comms import machine_line

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.parametrize("backend", ["local"], indirect=True)]

#: A page the shell places with nothing of comms' on it, so every comms request is the box's.
HOST_PAGE = "/m/ui/modules"

#: Places comms' `send` block in a host of its own in the shell's panel.
_PLACE = """async (attrs) => {
  const client = await import("/m/ui/client.js");
  const host = document.createElement("div");
  host.id = "placed";
  document.getElementById("moxi-panel").append(host);
  const element = await client.place(host, "comms", "send", attrs);
  return element === null ? null : element.localName;
}"""


def placed(shell, ui_contexts, attrs: dict[str, str], turns: TurnsStub | None = None) -> tuple[Any, Any]:
    """A signed-in page on the shell with the block placed; the page and the block. It is
    placed once the shell has drawn its panel, which would put the host out of it."""
    settled = pytest.importorskip("moxi_ui.testing.browser").settled

    page = ui_contexts(shell).pages[0]
    if turns is not None:
        turns.attach(page)
    page.goto(HOST_PAGE)
    settled(page)
    assert page.evaluate(_PLACE, attrs) == "moxi-comms-send"
    return page, page.locator("#placed > moxi-comms-send")


def test_the_block_keeps_the_contract(page_shell, rig, ui_contexts, ui_component_check):
    rig.shim(**PLANNER)
    bound(rig, P)
    shell = page_shell()
    roster_kit.current(shell, holding([P]))
    # Placed on the page the shell opens with, whose own blocks have loaded by now: a page
    # opened anew loads the shell's blocks while the check counts the box's requests.
    page = ui_contexts(shell).pages[0]
    check = ui_component_check(page, "comms", "send", {"to": P}, tokens=("accent", "border-strong"))
    assert check.element == "moxi-comms-send"
    # It checks how a message would go as it is placed, and reads nothing but comms'.
    assert any(url.endswith("/m/comms/api/check") for url in check.requests), check.requests


def test_a_placed_box_sends_once_and_says_how_it_went(page_shell, rig, ui_contexts, ui_width_check):
    cold_shim(rig, PLANNER)
    bound(rig, P)
    shell = page_shell()
    page, block = placed(shell, ui_contexts, {"to": P})
    box = block.locator('[data-part="box"][data-to="planner"]')
    send_button = box.locator('[data-action="send"]')
    dry = block.locator('[data-line="dry"]')
    expect(dry).to_contain_text("Held until planner's next turn.")
    expect(send_button).to_be_disabled()
    expect(box.locator("textarea")).to_have_attribute("placeholder", "Message planner")
    box.locator("textarea").fill("The parser change is yours.")
    expect(send_button).to_be_enabled()
    expect(send_button).to_have_class("go")
    # The queue's first read after the send is refused (the page server's in-flight cap);
    # the block reads it again. The send itself goes once.
    reads, sends = [], []

    def refuse_first(route) -> None:
        reads.append(route.request.url)
        if len(reads) == 1:
            route.fulfill(status=503, body="")
        else:
            route.continue_()

    page.route("**/m/comms/api/queue?*", refuse_first)
    page.on("request", lambda request: sends.append(request.method)
            if request.url.endswith("/m/comms/api/send") else None)
    send_button.click()
    expect(dry.locator(".k")).to_have_text(re.compile(rf"^Sent {T}$"))
    # The queue read after the answer says how many now wait. The block offers no Take back,
    # so its receipt doesn't promise one.
    expect(dry.locator(".d")).to_have_text("1 message now waits for it.")
    assert len(reads) >= 2 and sends == ["POST"], (reads, sends)
    expect(box.locator("textarea")).to_have_value("")
    posted = machine_line.parse(last(rig).content)
    assert (posted.text, posted.recipients) == (
        'The parser change is yours.\n::words {"said": ["The parser change is yours."]}',
        ("planner",))
    assert [m.content for m in rig.record.history(rig.names_channel)].count(
        last(rig).content) == 1
    ui_width_check(page, width=390)


@needs_turns
def test_with_its_session_it_says_when_that_session_is_working(page_shell, rig, ui_contexts):
    planner = rig.shim(**PLANNER)
    bound(rig, P)
    shell = page_shell()
    turns = TurnsStub({planner.session_id: True})
    _, block = placed(shell, ui_contexts, {"to": P, "session": planner.session_id}, turns=turns)
    expect(block.locator('[data-line="dry"]')).to_contain_text(
        "Delivered. planner is working; it reads this when its turn ends.")
    assert turns.reads >= 1


def test_without_its_session_it_reads_nothing_of_turns(page_shell, rig, ui_contexts):
    planner = rig.shim(**PLANNER)
    bound(rig, P)
    shell = page_shell()
    turns = TurnsStub({planner.session_id: True})
    _, block = placed(shell, ui_contexts, {"to": P}, turns=turns)
    expect(block.locator('[data-line="dry"]')).to_contain_text(
        "Delivered. planner reads it at its next turn boundary.")
    assert turns.reads == 0


def test_on_the_small_install_it_offers_no_deliver(page_shell, rig, ui_contexts, monkeypatch):
    cache_absent(monkeypatch)
    rig.shim(**PLANNER)
    bound(rig, P)
    shell = page_shell(leave_out=SMALL)
    page, block = placed(shell, ui_contexts, {"to": P})
    box = block.locator('[data-part="box"][data-to="planner"]')
    expect(box.locator('[data-action="posture"]')).to_have_count(1)
    expect(block.locator('[data-line="dry"]')).to_contain_text("planner")
    expect(box.locator('[data-action="deliver"], [data-line="deliver"]')).to_have_count(0)
    page.set_viewport_size({"width": 390, "height": 800})
    assert page.evaluate("() => document.documentElement.scrollWidth "
                         "<= document.documentElement.clientWidth")
