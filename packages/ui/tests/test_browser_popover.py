"""`<moxi-ui-popover>` and `<moxi-ui-switch>` in a browser: the popover under its anchor,
over it near the window's foot, beside it when neither has room, inside the window's width,
following a scroll, its name, width and colours, and the close it asks for on Escape and on
a press outside; the switch's chosen segment, its radios, the change a click, a key or an
arrow sends, its one tab stop, and a switch turned off.

The parts are put in the shell's panel by the test: the elements are the client's, so no
module's page is needed to draw one."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect
from moxi_ui.testing.browser import tab

pytestmark = [pytest.mark.browser, pytest.mark.timeout(90, method="thread")]

#: Puts an anchor button in the panel at `top` px from the window's top, a popover of
#: `height` px hanging from it, and a far button to press outside; records each close.
_JS_POPOVER = """([top, height, width]) => {
  window.closes = [];
  const box = document.createElement("div");
  box.id = "box";
  const anchor = document.createElement("button");
  anchor.id = "anchor";
  anchor.textContent = "Open";
  anchor.style.position = "fixed";
  anchor.style.top = `${top}px`;
  anchor.style.left = "400px";
  const far = document.createElement("button");
  far.id = "far";
  far.textContent = "Elsewhere";
  far.style.position = "fixed";
  far.style.bottom = "10px";
  far.style.right = "10px";
  const pop = document.createElement("moxi-ui-popover");
  pop.id = "pop";
  pop.setAttribute("label", "Open a tab");
  if (width) pop.style.setProperty("--moxi-popover-width", `${width}px`);
  const body = document.createElement("div");
  body.style.height = `${height}px`;
  const inside = document.createElement("button");
  inside.textContent = "Inside";
  body.append(inside);
  pop.append(body);
  pop.addEventListener("moxi-popover-close", (event) => window.closes.push(event.detail.reason));
  box.append(anchor, far, pop);
  document.getElementById("moxi-panel").replaceChildren(box);
  pop.anchor = anchor;
}"""

#: Puts a switch of `values` with `value` chosen in the panel; records each change, and
#: sets the switch's value from it, as a page does.
_JS_SWITCH = """([values, value, disabled]) => {
  window.changes = [];
  const sw = document.createElement("moxi-ui-switch");
  sw.id = "sw";
  sw.setAttribute("label", "Chart shows");
  if (value !== null) sw.setAttribute("value", value);
  if (disabled) sw.setAttribute("disabled", "");
  for (const one of values) {
    const segment = document.createElement("moxi-ui-segment");
    segment.setAttribute("value", one.toLowerCase());
    segment.append(one);
    sw.append(segment);
  }
  sw.addEventListener("moxi-switch-change", (event) => {
    window.changes.push(event.detail.value);
    sw.setAttribute("value", event.detail.value);
  });
  const before = document.createElement("button");
  before.textContent = "Before";
  document.getElementById("moxi-panel").replaceChildren(before, sw);
}"""


#: What has the focus, as a failure names it: `#` and its id, else its tag.
_FOCUSED = """() => {
  const node = document.activeElement;
  if (node === null) return "nothing";
  return node.id ? `#${node.id}` : node.tagName.toLowerCase();
}"""


def _box(locator) -> dict:
    return locator.evaluate("(node) => { const r = node.getBoundingClientRect();"
                            " return {x: r.x, y: r.y, width: r.width, height: r.height}; }")


def _style(locator, prop: str) -> str:
    return locator.evaluate("(node, prop) => getComputedStyle(node).getPropertyValue(prop)", prop)


def _token(page, name: str) -> str:
    return page.evaluate("""(name) => {
      const probe = document.createElement("span");
      probe.style.color = `var(--moxi-${name})`;
      document.body.append(probe);
      const colour = getComputedStyle(probe).color;
      probe.remove();
      return colour;
    }""", name)


def _placed(page, side: str, want: float) -> None:
    """Waits until the popover's `side` (`top` or `left`) is at `want`, to within a pixel."""
    page.wait_for_function(
        "([side, want]) => Math.abs(document.getElementById('pop').getBoundingClientRect()[side] - want) < 1",
        arg=[side, want], timeout=5_000)


def _popover(page, *, top: int, height: int = 120, width: int | None = None):
    page.set_viewport_size({"width": 1000, "height": 700})
    page.evaluate(_JS_POPOVER, [top, height, width])
    return page.get_by_role("dialog", name="Open a tab")


def test_a_popover_opens_under_its_anchor_named_and_in_the_themes_colours(ui_page):
    errors: list[str] = []
    ui_page.on("pageerror", lambda err: errors.append(str(err)))
    pop = _popover(ui_page, top=100)
    expect(pop).to_be_visible()
    anchor = _box(ui_page.locator("#anchor"))
    _placed(ui_page, "top", anchor["y"] + anchor["height"] + 6)
    box = _box(pop)
    assert box["width"] == 460
    assert abs(box["x"] + box["width"] / 2 - (anchor["x"] + anchor["width"] / 2)) < 1
    assert _style(pop, "background-color") == _token(ui_page, "bg-raised")
    assert _style(pop, "border-top-color") == _token(ui_page, "border-strong")
    assert errors == []


def test_a_popover_near_the_foot_opens_over_its_anchor_else_beside_it(ui_page):
    pop = _popover(ui_page, top=600, height=200)
    anchor = _box(ui_page.locator("#anchor"))
    _placed(ui_page, "top", anchor["y"] - 6 - _box(pop)["height"])
    # Too tall for either side: beside the anchor, on its right.
    pop = _popover(ui_page, top=300, height=500)
    anchor = _box(ui_page.locator("#anchor"))
    _placed(ui_page, "left", anchor["x"] + anchor["width"] + 6)


def test_a_popover_keeps_inside_the_window_and_takes_the_width_it_is_given(ui_page):
    pop = _popover(ui_page, top=100, width=560)
    ui_page.locator("#anchor").evaluate("(node) => { node.style.left = '960px'; }")
    pop.evaluate("(node) => node.place()")
    _placed(ui_page, "left", 1000 - 560 - 6)
    assert _box(pop)["width"] == 560


def test_a_popover_follows_its_anchor_and_hides_with_none(ui_page):
    pop = _popover(ui_page, top=100)
    _placed(ui_page, "top", 100 + _box(ui_page.locator("#anchor"))["height"] + 6)
    # The window's size changing places it again.
    ui_page.locator("#anchor").evaluate("(node) => { node.style.top = '200px'; }")
    ui_page.set_viewport_size({"width": 900, "height": 700})
    _placed(ui_page, "top", 200 + _box(ui_page.locator("#anchor"))["height"] + 6)
    pop.evaluate("(node) => { node.anchor = null; }")
    _placed(ui_page, "top", -9999)


def _press_far_then_escape(page) -> list[str]:
    """Put the focus on `#far` by the keys a keyboard user presses, press `#far` and then
    Escape; return what has the focus after the press and after Escape."""
    page.locator("#anchor").focus()
    tab(page)
    expect(page.locator("#far")).to_be_focused()
    page.locator("#far").click()
    pressed = page.evaluate(_FOCUSED)
    page.keyboard.press("Escape")
    return [pressed, page.evaluate(_FOCUSED)]


def test_escape_and_a_press_outside_ask_to_close_and_the_page_decides(ui_page):
    # The anchor sits below the band of pages, which lies under the top line at this width
    # and would take a press on it.
    pop = _popover(ui_page, top=240)
    expect(pop).to_be_visible()
    # A press inside it, or on its anchor, is no close.
    pop.get_by_role("button", name="Inside").click()
    ui_page.locator("#anchor").click()
    assert ui_page.evaluate("() => window.closes") == []
    shown = _press_far_then_escape(ui_page)
    assert ui_page.evaluate("() => window.closes") == ["outside", "escape"]
    # It stays until the page removes it.
    expect(pop).to_be_visible()
    ui_page.evaluate("() => document.getElementById('pop').remove()")
    ui_page.keyboard.press("Escape")
    assert ui_page.evaluate("() => window.closes") == ["outside", "escape"]
    # It moves no focus: the same press and Escape with no popover shown leave the focus
    # where they left it with one. A press focuses a button in some engines and not in
    # others (WebKit on macOS), so the engine's own press is read, not assumed.
    gone = _press_far_then_escape(ui_page)
    assert ui_page.evaluate("() => window.closes") == ["outside", "escape"]
    assert shown == gone, (
        f"the popover moved the focus: after the press on #far and after Escape it was on "
        f"{shown}, where the same press and Escape with no popover leave it on {gone}")


def test_a_switch_is_a_radio_group_with_its_choice_outlined_in_the_accent(ui_page):
    errors: list[str] = []
    ui_page.on("pageerror", lambda err: errors.append(str(err)))
    ui_page.evaluate(_JS_SWITCH, [["Cost", "Tokens"], "cost", False])
    group = ui_page.get_by_role("radiogroup", name="Chart shows")
    radios = group.get_by_role("radio")
    expect(radios).to_have_text(["Cost", "Tokens"])
    expect(group.get_by_role("radio", name="Cost")).to_be_checked()
    expect(group.get_by_role("radio", name="Tokens")).not_to_be_checked()
    cost = ui_page.locator("moxi-ui-segment[value=cost]")
    tokens = ui_page.locator("moxi-ui-segment[value=tokens]")
    assert _style(cost, "border-top-color") == _token(ui_page, "accent")
    assert _style(cost, "color") == _token(ui_page, "text")
    assert _style(tokens, "color") == _token(ui_page, "text-dim")
    assert _style(tokens, "border-top-color") == "rgba(0, 0, 0, 0)"
    # A click on the chosen one sends nothing; on the other, its value.
    cost.click()
    tokens.click()
    assert ui_page.evaluate("() => window.changes") == ["tokens"]
    expect(group.get_by_role("radio", name="Tokens")).to_be_checked()
    assert errors == []


def test_a_switch_is_one_tab_stop_and_its_keys_step_the_choice(ui_page):
    ui_page.evaluate(_JS_SWITCH, [["Recent", "Day", "Window"], "day", False])
    ui_page.get_by_role("button", name="Before").focus()
    tab(ui_page)
    day = ui_page.get_by_role("radio", name="Day")
    expect(day).to_be_focused()
    ui_page.keyboard.press("ArrowRight")
    expect(ui_page.get_by_role("radio", name="Window")).to_be_focused()
    expect(ui_page.get_by_role("radio", name="Window")).to_be_checked()
    ui_page.keyboard.press("ArrowRight")
    expect(ui_page.get_by_role("radio", name="Recent")).to_be_checked()
    ui_page.keyboard.press("End")
    ui_page.keyboard.press("ArrowUp")
    expect(day).to_be_checked()
    assert ui_page.evaluate("() => window.changes") == ["window", "recent", "window", "day"]
    # One tab stop: Shift+Tab leaves the group.
    tab(ui_page, back=True)
    expect(ui_page.get_by_role("button", name="Before")).to_be_focused()


def test_a_switch_with_no_choice_stops_on_its_first_and_space_picks(ui_page):
    ui_page.evaluate(_JS_SWITCH, [["Kind", "Model", "Project"], None, False])
    expect(ui_page.get_by_role("radio", checked=True)).to_have_count(0)
    ui_page.get_by_role("button", name="Before").focus()
    tab(ui_page)
    expect(ui_page.get_by_role("radio", name="Kind")).to_be_focused()
    ui_page.keyboard.press("Space")
    expect(ui_page.get_by_role("radio", name="Kind")).to_be_checked()
    assert ui_page.evaluate("() => window.changes") == ["kind"]


def test_a_switch_turned_off_sends_nothing(ui_page):
    ui_page.evaluate(_JS_SWITCH, [["On", "Off"], "on", True])
    off = ui_page.get_by_role("radio", name="Off")
    expect(off).to_be_disabled()
    off.dispatch_event("click")
    assert ui_page.evaluate("() => window.changes") == []
    expect(ui_page.get_by_role("radio", name="On")).to_be_checked()
