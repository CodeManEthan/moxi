"""`<moxi-ui-harness>` in a browser: the mark's letters, its colour and tint from the theme,
its name and tooltip to assistive tech, its sizes, a list drawn side by side, and a
theme's own colour for one harness.

The marks are put in the shell's panel by the test: the element is the client's, so no
module's page is needed to draw one."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.timeout(90, method="thread")]

_JS_PLACE = """(parts) => {
  const box = document.createElement("div");
  for (const [id, attrs] of parts) {
    const node = document.createElement("moxi-ui-harness");
    node.id = id;
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    const line = document.createElement("div");
    line.append(node);
    box.append(line);
  }
  document.getElementById("moxi-panel").replaceChildren(box);
}"""

_JS_COLOUR = """(css) => {
  const probe = document.createElement("span");
  probe.style.color = css;
  document.body.append(probe);
  const colour = getComputedStyle(probe).color;
  probe.remove();
  return colour;
}"""


def _place(page, parts):
    """Puts each `(id, attributes)` mark in the panel, one a line."""
    page.evaluate(_JS_PLACE, [list(part) for part in parts])


def _colour(page, css: str) -> str:
    """`css` as the browser computes a colour, on the panel's document."""
    return page.evaluate(_JS_COLOUR, css)


def _style(locator, prop: str) -> str:
    return locator.evaluate("(node, prop) => getComputedStyle(node).getPropertyValue(prop)", prop)


def _size(locator) -> tuple[float, float]:
    box = locator.bounding_box()
    assert box is not None
    return box["width"], box["height"]


def test_a_shipped_harness_draws_its_letters_in_its_kind_colour_on_a_tint(ui_page):
    errors: list[str] = []
    ui_page.on("pageerror", lambda err: errors.append(str(err)))
    _place(ui_page, [("c", {"name": "claude", "label": "Claude Code", "model": "opus"}),
                     ("x", {"name": "codex", "label": "Codex"})])
    mark = ui_page.get_by_role("img", name="Claude Code · opus")
    expect(mark).to_have_attribute("title", "Claude Code · opus")
    expect(mark).to_have_text("Cl")
    square = ui_page.locator("#c .m")
    assert _size(square) == (20, 20)
    assert _style(square, "color") == _colour(ui_page, "var(--moxi-kind-4)")
    assert _style(square, "background-color") == _colour(
        ui_page, "color-mix(in srgb, var(--moxi-kind-4) 10%, var(--moxi-bg-raised))")
    codex = ui_page.get_by_role("img", name="Codex", exact=True)
    expect(codex).to_have_text("Cx")
    assert _style(ui_page.locator("#x .m"), "color") == _colour(ui_page, "var(--moxi-kind-1)")
    assert errors == []


def test_any_other_name_is_neutral_and_named_by_itself_without_a_label(ui_page):
    _place(ui_page, [("o", {"name": "opencode", "model": "big-model"}),
                     ("cmd", {"name": "command"}),
                     ("any", {"name": "any", "label": "any harness"}),
                     ("none", {})])
    other = ui_page.get_by_role("img", name="opencode · big-model")
    expect(other).to_have_text("Op")
    assert _style(ui_page.locator("#o .m"), "color") == _colour(ui_page, "var(--moxi-text-dim)")
    expect(ui_page.get_by_role("img", name="command", exact=True)).to_have_text(">_")
    expect(ui_page.get_by_role("img", name="any harness")).to_have_text("*")
    # A mark with no name draws nothing and is nothing to assistive tech.
    none = ui_page.locator("#none")
    expect(none.locator(".h")).to_be_hidden()
    assert none.locator(".h").get_attribute("role") is None


def test_a_list_draws_a_mark_for_each_under_one_name(ui_page):
    _place(ui_page, [("pair", {"name": "claude,codex", "label": "Claude Code or Codex"})])
    pair = ui_page.get_by_role("img", name="Claude Code or Codex")
    expect(pair.locator(".m")).to_have_count(2)
    expect(pair).to_have_text("ClCx")
    first, second = (ui_page.locator("#pair .m").nth(i).bounding_box() for i in range(2))
    assert first is not None and second is not None
    assert second["x"] > first["x"] + first["width"]
    assert abs(second["y"] - first["y"]) < 0.5


def test_a_mark_takes_its_size_and_follows_its_attributes(ui_page):
    _place(ui_page, [("m", {"name": "grok", "label": "Grok Build"})])
    host = ui_page.locator("#m")
    for size, side in (("small", 16), ("large", 28), ("xlarge", 36), ("huge", 20)):
        host.evaluate("(node, size) => node.setAttribute('size', size)", size)
        assert _size(host.locator(".m")) == (side, side), size
    host.evaluate("(node) => { node.setAttribute('name', 'muse'); node.setAttribute('label', 'Muse');"
                  " node.setAttribute('model', 'm-2'); }")
    expect(ui_page.get_by_role("img", name="Muse · m-2")).to_have_text("Mu")
    assert _style(host.locator(".m"), "color") == _colour(ui_page, "var(--moxi-kind-3)")


def test_a_theme_gives_one_harness_its_own_colour_in_one_property(ui_page):
    _place(ui_page, [("c", {"name": "claude"}), ("g", {"name": "grok"})])
    ui_page.evaluate("() => document.documentElement.style.setProperty('--moxi-harness-claude', 'var(--moxi-kind-2)')")
    assert _style(ui_page.locator("#c .m"), "color") == _colour(ui_page, "var(--moxi-kind-2)")
    assert _style(ui_page.locator("#g .m"), "color") == _colour(ui_page, "var(--moxi-kind-2)")
    ui_page.evaluate("() => document.documentElement.style.removeProperty('--moxi-harness-claude')")
    assert _style(ui_page.locator("#c .m"), "color") == _colour(ui_page, "var(--moxi-kind-4)")
