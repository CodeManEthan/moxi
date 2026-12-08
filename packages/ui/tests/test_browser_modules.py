"""The modules view in a browser: a late page servers list moves nothing already drawn.

The test shell serves `ui` and the `fixture` module (tests/conftest.py)."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

from moxi_ui.testing.browser import READING_MARK

pytestmark = [pytest.mark.browser, pytest.mark.timeout(60, method="thread")]

# Holds back every `ui.servers` event the push stream brings, keeping the last one, until
# `releaseServers()` passes it on; counts the reads still out (`reads`, every fetch but the
# push stream's, till its answer comes); and, once `holdOthers()` is called, holds back
# every other event too, so no block redraws on news of its own while the test watches
# what the servers list moves.
_HOLD_SERVERS = """(() => {
  const held = window.heldServers = { on: true, frame: null, streams: [], reads: 0,
                                      others: false, kept: [] };
  const encoder = new TextEncoder();
  const fetched = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input.url;
    const push = url.includes("/m/ui/api/push");
    if (!push) held.reads += 1;
    let answer;
    try {
      answer = await fetched(input, init);
    } finally {
      if (!push) held.reads -= 1;
    }
    if (!push || answer.body === null) return answer;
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
            if (held.on && /^event: ui\\.servers$/m.test(frame)) held.frame = frame;
            else if (held.others) held.kept.push(frame);
            else pass += `${frame}\\n\\n`;
          }
          if (pass) { controller.enqueue(encoder.encode(pass)); return; }
        }
      },
      cancel(reason) { return reader.cancel(reason); },
    });
    return new Response(body, { status: answer.status, statusText: answer.statusText,
                                headers: answer.headers });
  };
  window.holdOthers = () => { held.others = true; };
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
# through each placed block's shadow root, leaving out the page servers block; and whether
# every block has its answer and those boxes have held still for half a second. A block
# still waiting on a read has it out (`heldServers.reads`), or shows a card's `Reading…`
# line (`data-line=reading`), a part marked `data-state=loading`, or a line of its own
# that reads `Reading…` or `Reading the …`: one that later swaps in its answer would move
# boxes the servers list never touched. A block still being placed leaves its card's host
# empty, and the cards after it aren't drawn yet: the view places them one at a time, each
# once the one before is placed. The card's `Reading…` line doesn't show it, as a card in a
# row of taller ones has height and drops the line, and a script import isn't a fetch; the
# page root's `data-reading` mark counts every placing and every read the blocks send.
# `modulesDrawn` says, too, that no card is still on its `Reading…` line and the page
# root has no read out.
_BOXES = """(() => {
  const walk = (visit) => {
    const go = (root) => {
      for (const el of root.querySelectorAll("*")) {
        if (el.closest("[data-block='ui.servers']")) continue;
        visit(el);
        if (el.shadowRoot) go(el.shadowRoot);
      }
    };
    const view = document.querySelector("#moxi-panel > moxi-ui-page");
    if (view?.shadowRoot) go(view.shadowRoot);
  };
  const boxes = window.modulesBoxes = () => {
    const out = [];
    walk((el) => {
      if (el.matches("section, .card, h1, h2, h3, p, a, button, li")) {
        const box = el.getBoundingClientRect();
        out.push([`${el.tagName.toLowerCase()} ${el.textContent.trim().slice(0, 40)}`,
                  box.x + scrollX, box.y + scrollY, box.width, box.height]);
      }
    });
    return out;
  };
  const loading = window.modulesLoading = () => {
    const out = [];
    const reads = window.heldServers?.reads ?? 0;
    if (reads) out.push(`${reads} read(s) out`);
    const root = document.getElementById("moxi-panel") ?? document.documentElement;
    const marked = root.getAttribute("data-reading");
    if (marked) out.push(`page root reading ${marked}`);
    walk((el) => {
      const own = el.children.length === 0 ? el.textContent.trim() : "";
      if (el.matches("section.card[data-block] > div:empty")) {
        out.push(`${el.parentElement.dataset.block} not placed`);
      } else if (el.matches("[data-line='reading'], [data-state='loading'], [aria-busy='true']")
          || /^Reading\\b.*…$/.test(own)) {
        out.push(`${el.tagName.toLowerCase()} ${el.textContent.trim().slice(0, 40)}`);
      }
    });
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
    if (now !== last || loading().length) [last, since] = [now, performance.now()];
    return performance.now() - since > 500;
  };
})()""" % READING_MARK


def _moved(before, after):
    """The boxes in `after` not where `before` had them, to half a pixel."""
    labels = lambda boxes: [box[0] for box in boxes]  # noqa: E731
    gone = [one for one in labels(before) if one not in labels(after)]
    added = [one for one in labels(after) if one not in labels(before)]
    assert len(after) == len(before), {"gone": gone, "added": added}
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
    # makes this wait about that long. Once all have it, news that would redraw a block on
    # its own (usage's index pass ending, a late limits value, say) is held back, and the
    # boxes are read once whatever was already on its way has drawn.
    ui_page.wait_for_function("() => [window.modulesDrawn(), window.modulesStill()].every(Boolean)",
                              polling="raf")
    ui_page.evaluate("() => window.holdOthers()")
    ui_page.wait_for_function("() => window.modulesStill()", polling="raf")
    assert ui_page.evaluate("() => window.modulesLoading()") == []
    before = ui_page.evaluate("() => window.modulesBoxes()")
    assert ui_page.evaluate("() => window.releaseServers()")
    expect(servers.locator("li[data-module='fixture']")).to_be_visible()
    ui_page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    assert _moved(before, ui_page.evaluate("() => window.modulesBoxes()")) == []
