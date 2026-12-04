"""The modules view in a browser: a late page servers list moves nothing already drawn.

The test shell serves `ui` and the `fixture` module (tests/conftest.py)."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

from moxi_ui.testing.browser import READING_MARK

pytestmark = [pytest.mark.browser, pytest.mark.timeout(60, method="thread")]

# Holds back every `ui.servers` event the push stream brings, keeping the last one, until
# `releaseServers()` passes it on. Once `frozen` is set, it also drops every other topic's
# event, so between the test's two looks no value but the servers list reaches the page.
_HOLD_SERVERS = """(() => {
  const held = window.heldServers = { on: true, frozen: false, frame: null, streams: [] };
  const encoder = new TextEncoder();
  const fetched = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const answer = await fetched(input, init);
    const url = typeof input === "string" ? input : input.url;
    if (!url.includes("/m/ui/api/push") || answer.body === null) return answer;
    const reader = answer.body.pipeThrough(new TextDecoderStream()).getReader();
    let rest = "";
    const body = new ReadableStream({
      start(controller) { held.streams.push(controller); },
      async pull(controller) {
        for (;;) {
          const { done, value } = await reader.read();
          if (done) { controller.close(); return; }
          rest += value;
          const frames = rest.split("\\n\\n");
          rest = frames.pop();
          let pass = "";
          for (const frame of frames) {
            const servers = /^event: ui\\.servers$/m.test(frame);
            if (held.on && servers) held.frame = frame;
            else if (!held.frozen || servers) pass += `${frame}\\n\\n`;
          }
          if (pass) { controller.enqueue(encoder.encode(pass)); return; }
        }
      },
      cancel(reason) { return reader.cancel(reason); },
    });
    return new Response(body, { status: answer.status, statusText: answer.statusText,
                                headers: answer.headers });
  };
  window.releaseServers = () => {
    held.on = false;
    for (const controller of [...held.streams].reverse()) {
      try {
        controller.enqueue(encoder.encode(`${held.frame}\\n\\n`));
        return true;
      } catch {
        // A stream the shell's page closed takes nothing more; try the one before it.
      }
    }
    return false;
  };
})()"""

# The page box of every block, card, heading, line, link and button on the modules view,
# through each placed block's shadow root, leaving out the page servers block; whether every
# block has drawn its own data (no card still on its `Reading…` line, and no read out by the
# page root's mark); and whether those boxes have held still for half a second.
_BOXES = """(() => {
  const boxes = window.modulesBoxes = () => {
    const out = [];
    const walk = (root) => {
      for (const el of root.querySelectorAll("*")) {
        if (el.closest("[data-block='ui.servers']")) continue;
        if (el.matches("section, .card, h1, h2, h3, p, a, button, li")) {
          const box = el.getBoundingClientRect();
          out.push([`${el.tagName.toLowerCase()} ${el.textContent.trim().slice(0, 40)}`,
                    box.x + scrollX, box.y + scrollY, box.width, box.height]);
        }
        if (el.shadowRoot) walk(el.shadowRoot);
      }
    };
    const view = document.querySelector("#moxi-panel > moxi-ui-page");
    if (view?.shadowRoot) walk(view.shadowRoot);
    return out;
  };
  window.modulesDrawn = () => {
    const view = document.querySelector("#moxi-panel > moxi-ui-page");
    return view?.shadowRoot?.querySelector("[data-line='reading']") === null
      && !document.getElementById("moxi-panel").hasAttribute("%s");
  };
  let last = "", since = 0;
  window.modulesStill = () => {
    const now = JSON.stringify(boxes().map((box) => box.slice(1)));
    if (now !== last) [last, since] = [now, performance.now()];
    return performance.now() - since > 500;
  };
})()""" % READING_MARK


def _moved(before, after):
    """The boxes in `after` not where `before` had them, to half a pixel."""
    assert len(after) == len(before), (before, after)
    return [(old, new) for old, new in zip(before, after)
            if max(abs(a - b) for a, b in zip(old[1:], new[1:])) > 0.5]


@pytest.mark.parametrize("width", [1280, 360], ids=["desk", "phone"])
def test_a_late_servers_list_moves_nothing_already_drawn_on_the_modules_view(ui_page, width):
    ui_page.set_viewport_size({"width": width, "height": 800})
    ui_page.add_init_script(_HOLD_SERVERS)
    ui_page.add_init_script(_BOXES)
    ui_page.goto("/m/ui/modules")
    view = ui_page.locator("#moxi-panel > moxi-ui-page")
    servers = view.locator("[data-block='ui.servers'] moxi-ui-servers")
    expect(servers).to_have_text("Waiting for the shell…")
    expect(view.locator("moxi-fixture-block").get_by_test_id("count")).to_have_text(
        re.compile(r"^Count: \d+$"))
    expect(view.locator(".list .card[data-module='fixture']")).to_be_visible()
    # The fixture block's read starts its page server, so the held value comes to list it.
    ui_page.wait_for_function(
        """() => (window.heldServers.frame ?? "").includes('"fixture"')""")
    # Every other block draws its own data as it comes; the servers list is the one late.
    # Holding still alone is no sign a block is done: under load a block's script, read or a
    # topic's first value can take longer than any stillness, so wait for all of them. The
    # page counts a topic's first value as a read for at most 5 s, so the held servers list
    # makes this wait about that long. A topic's value can still come later than that (usage's
    # limits are gathered with a live Codex pull that may take as long again), and a block
    # redraws for it on its own; so the push stream drops every value but the servers list
    # from the first look to the last.
    ui_page.wait_for_function("() => [window.modulesDrawn(), window.modulesStill()].every(Boolean)",
                              polling="raf")
    before = ui_page.evaluate("() => { window.heldServers.frozen = true; return window.modulesBoxes(); }")
    assert ui_page.evaluate("() => window.releaseServers()")
    expect(servers.locator("li[data-module='fixture']")).to_be_visible()
    ui_page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    assert _moved(before, ui_page.evaluate("() => window.modulesBoxes()")) == []
