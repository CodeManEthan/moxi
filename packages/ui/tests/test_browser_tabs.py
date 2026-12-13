"""`<moxi-ui-tabs>` in a browser: the tabs and their names, the close button of a closable
tab, the gap before the closable ones, the `moxi-tab-select` and `moxi-tab-close` events
for a click and for the keys, the one tab stop, the arrow keys with Home and End, where the
focus goes once a tab is closed, the end and action slots, scrolling when the tabs don't
fit and the fade on an edge with tabs past it, and the accent on the selected tab only.

The strips are put in the shell's panel by the test: the element is the client's, so no
module's page is needed to draw one."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect
from moxi_ui.testing.browser import tab

pytestmark = [pytest.mark.browser, pytest.mark.timeout(90, method="thread")]

_JS_STRIP = """([attrs, tabs, slots, width]) => {
  const box = document.createElement("div");
  box.id = "box";
  if (width) box.style.width = `${width}px`;
  const before = document.createElement("button");
  before.type = "button";
  before.textContent = "Before";
  const strip = document.createElement("moxi-ui-tabs");
  strip.id = "s";
  for (const [name, value] of Object.entries(attrs)) strip.setAttribute(name, value);
  tabs.forEach(([tabAttrs, text], i) => {
    const tab = document.createElement("moxi-ui-tab");
    tab.id = `t-${i}`;
    for (const [name, value] of Object.entries(tabAttrs)) tab.setAttribute(name, value);
    tab.append(text);
    strip.append(tab);
  });
  for (const [slot, tag, text] of slots) {
    const node = document.createElement(tag);
    if (slot) node.slot = slot;
    if (tag === "button") node.type = "button";
    node.textContent = text;
    strip.append(node);
  }
  window.__tabs = [];
  box.addEventListener("moxi-tab-select", (event) => {
    window.__tabs.push(["select", event.target.id, event.detail, event.bubbles, event.composed]);
  });
  box.addEventListener("moxi-tab-close", (event) => {
    window.__tabs.push(["close", event.target.id, event.detail, event.bubbles, event.composed]);
  });
  box.append(before, strip);
  document.getElementById("moxi-panel").replaceChildren(box);
}"""

LEDGER = [
    ({"key": "overview", "selected": ""}, "Overview"),
    ({"key": "windows"}, "Windows"),
    ({"key": "sessions"}, "Sessions"),
    ({"key": "prices", "label": "Prices, one model has no price"}, "Prices ●"),
    ({"key": "s:6557", "closable": ""}, "billing-export"),
    ({"key": "s:9588", "closable": ""}, "ui-lead"),
]


def _place(page, tabs, attrs=None, slots=(), width=None):
    """Puts a strip in the panel: each tab `(attributes, text)`, tab `i` with the id `t-i`;
    each slotted child `(slot, tag, text)`. A button `Before` comes just before it."""
    page.evaluate(_JS_STRIP, [attrs or {}, [list(tab) for tab in tabs], [list(s) for s in slots], width])


def _events(page) -> list:
    return page.evaluate("() => window.__tabs")


def _focused(page):
    """The id of the tab whose tab holds the focus, or None."""
    return page.evaluate("""() => {
      const tab = document.activeElement;
      const inner = tab?.shadowRoot?.activeElement;
      return inner && inner.getAttribute("role") === "tab" ? tab.id : null;
    }""")


def _style(locator, prop: str, pseudo: str | None = None) -> str:
    return locator.evaluate("(node, [prop, pseudo]) => getComputedStyle(node, pseudo).getPropertyValue(prop)",
                            [prop, pseudo])


def _token(page, name: str) -> str:
    return page.evaluate("""(name) => {
      const probe = document.createElement("span");
      probe.style.color = `var(--moxi-${name})`;
      document.body.append(probe);
      const colour = getComputedStyle(probe).color;
      probe.remove();
      return colour;
    }""", name)


def _box(locator) -> dict:
    return locator.evaluate("(node) => { const r = node.getBoundingClientRect();"
                            " return {x: r.x, y: r.y, width: r.width, height: r.height}; }")


def _scroller(page):
    return page.locator("#s").locator(".list")


def _shows(page, tab_id: str) -> bool:
    """Whether the tab shows whole inside the strip's scrolling part."""
    view, tab = _box(_scroller(page)), _box(page.locator(f"#{tab_id}"))
    return tab["x"] >= view["x"] - 0.5 and tab["x"] + tab["width"] <= view["x"] + view["width"] + 0.5


def test_tabs_are_named_selected_and_closable_as_their_attributes_say(ui_page):
    errors: list[str] = []
    ui_page.on("pageerror", lambda err: errors.append(str(err)))
    _place(ui_page, LEDGER + [({"key": "gone", "hidden": ""}, "Hidden")],
           attrs={"label": "Usage views"}, slots=[("", "span", "not a tab")])
    expect(ui_page.get_by_role("tablist", name="Usage views")).to_be_visible()
    tabs = ui_page.get_by_role("tab")
    expect(tabs).to_have_count(6)
    expect(ui_page.get_by_role("tab", name="Overview")).to_have_attribute("aria-selected", "true")
    expect(ui_page.get_by_role("tab", name="Windows")).to_have_attribute("aria-selected", "false")
    # A label names the tab in place of its text; the text is still what shows.
    expect(ui_page.get_by_role("tab", name="Prices, one model has no price")).to_be_visible()
    assert ui_page.locator("#t-3").evaluate("(node) => node.textContent") == "Prices ●"
    # Only a closable tab has a close button, named for it.
    expect(ui_page.locator("#s").get_by_role("button")).to_have_count(2)
    expect(ui_page.get_by_role("button", name="Close billing-export")).to_be_visible()
    expect(ui_page.get_by_role("button", name="Close ui-lead")).to_be_visible()
    # A gap before the first closable tab only.
    expect(ui_page.locator("#t-4").locator(".cell")).to_have_class(re.compile(r"\bgap\b"))
    expect(ui_page.locator("#t-5").locator(".cell")).not_to_have_class(re.compile(r"\bgap\b"))
    expect(ui_page.locator("#t-0").locator(".cell")).not_to_have_class(re.compile(r"\bgap\b"))
    # A child that is no tab and has no slot is not drawn.
    expect(ui_page.get_by_text("not a tab")).to_be_hidden()
    # A changed text renames the close button; text stays text.
    ui_page.locator("#t-4").evaluate("(node) => { node.textContent = '<b>renamed</b>'; }")
    expect(ui_page.get_by_role("button", name="Close <b>renamed</b>")).to_be_visible()
    # Selected moves with the attribute.
    ui_page.locator("#t-0").evaluate("(node) => node.removeAttribute('selected')")
    ui_page.locator("#t-2").evaluate("(node) => node.setAttribute('selected', '')")
    expect(ui_page.get_by_role("tab", name="Sessions")).to_have_attribute("aria-selected", "true")
    expect(ui_page.get_by_role("tab", name="Overview")).to_have_attribute("aria-selected", "false")
    assert errors == []


def test_a_click_selects_and_a_close_button_closes_each_sent_once_from_the_strip(ui_page):
    _place(ui_page, LEDGER + [({"closable": ""}, "no key")])
    ui_page.get_by_role("tab", name="Windows").click()
    assert _events(ui_page) == [["select", "s", {"key": "windows"}, True, True]]
    ui_page.get_by_role("button", name="Close ui-lead").click()
    assert _events(ui_page)[1:] == [["close", "s", {"key": "s:9588"}, True, True]]
    ui_page.get_by_role("tab", name="no key").click()
    assert _events(ui_page)[2:] == [["select", "s", {"key": None}, True, True]]
    # The strip changes nothing itself: the page selects and removes.
    expect(ui_page.get_by_role("tab", name="Overview")).to_have_attribute("aria-selected", "true")
    expect(ui_page.get_by_role("tab", name="ui-lead")).to_have_count(1)


def test_the_strip_is_one_tab_stop_at_the_selected_tab(ui_page):
    tabs = [(dict(attrs), text) for attrs, text in LEDGER]
    del tabs[0][0]["selected"]
    tabs[2][0]["selected"] = ""
    _place(ui_page, tabs, slots=[("action", "button", "+ Open…")])
    ui_page.get_by_role("button", name="Before").focus()
    tab(ui_page)
    assert _focused(ui_page) == "t-2"
    # The next stop is past the tabs, the strip's own slotted button.
    tab(ui_page)
    expect(ui_page.get_by_role("button", name="+ Open…")).to_be_focused()
    tab(ui_page, back=True)
    assert _focused(ui_page) == "t-2"
    # With none selected, the first tab is the stop.
    ui_page.locator("#t-2").evaluate("(node) => node.removeAttribute('selected')")
    ui_page.get_by_role("button", name="Before").focus()
    tab(ui_page)
    assert _focused(ui_page) == "t-0"


def test_hiding_or_showing_a_tab_moves_the_tab_stop_the_arrows_and_the_gap(ui_page):
    _place(ui_page, LEDGER)

    def hide(tab_id: str, *, hidden: bool) -> None:
        ui_page.locator(f"#{tab_id}").evaluate("(node, hidden) => { node.hidden = hidden; }", hidden)

    # The selected tab hidden: the first tab still drawn is the stop, and the arrows pass it by.
    hide("t-0", hidden=True)
    expect(ui_page.get_by_role("tab")).to_have_count(5)
    ui_page.get_by_role("button", name="Before").focus()
    tab(ui_page)
    assert _focused(ui_page) == "t-1"
    ui_page.keyboard.press("ArrowLeft")
    assert _focused(ui_page) == "t-5"
    ui_page.keyboard.press("Home")
    assert _focused(ui_page) == "t-1"
    # A tab that isn't selected, hidden: the arrows pass it by too.
    hide("t-2", hidden=True)
    ui_page.keyboard.press("ArrowRight")
    assert _focused(ui_page) == "t-3"
    # Shown again, the selected tab is the stop once more.
    hide("t-0", hidden=False)
    hide("t-2", hidden=False)
    ui_page.get_by_role("button", name="Before").focus()
    tab(ui_page)
    assert _focused(ui_page) == "t-0"
    ui_page.keyboard.press("ArrowRight")
    ui_page.keyboard.press("ArrowRight")
    assert _focused(ui_page) == "t-2"
    # The first closable tab hidden: the gap goes before the next one, and comes back with it.
    gap = re.compile(r"\bgap\b")
    hide("t-4", hidden=True)
    expect(ui_page.locator("#t-5").locator(".cell")).to_have_class(gap)
    hide("t-4", hidden=False)
    expect(ui_page.locator("#t-4").locator(".cell")).to_have_class(gap)
    expect(ui_page.locator("#t-5").locator(".cell")).not_to_have_class(gap)
    assert _events(ui_page) == []


def test_the_arrows_home_and_end_move_the_focus_and_select_nothing(ui_page):
    _place(ui_page, LEDGER)
    ui_page.get_by_role("tab", name="Overview").focus()
    ui_page.keyboard.press("ArrowRight")
    assert _focused(ui_page) == "t-1"
    ui_page.keyboard.press("End")
    assert _focused(ui_page) == "t-5"
    ui_page.keyboard.press("ArrowRight")
    assert _focused(ui_page) == "t-0"
    ui_page.keyboard.press("ArrowLeft")
    assert _focused(ui_page) == "t-5"
    ui_page.keyboard.press("Home")
    assert _focused(ui_page) == "t-0"
    ui_page.keyboard.press("Shift+ArrowRight")
    assert _focused(ui_page) == "t-0"
    assert _events(ui_page) == []
    expect(ui_page.get_by_role("tab", name="Overview")).to_have_attribute("aria-selected", "true")


def test_enter_or_space_selects_and_delete_closes_a_closable_tab(ui_page):
    _place(ui_page, LEDGER)
    ui_page.get_by_role("tab", name="Windows").focus()
    ui_page.keyboard.press("Enter")
    ui_page.keyboard.press("Space")
    assert _events(ui_page) == [["select", "s", {"key": "windows"}, True, True]] * 2
    # Held down sends once; with a modifier, nothing; Delete on a fixed tab, nothing.
    ui_page.keyboard.down("Enter")
    ui_page.keyboard.down("Enter")
    ui_page.keyboard.up("Enter")
    ui_page.keyboard.press("Control+Enter")
    ui_page.keyboard.press("Delete")
    assert len(_events(ui_page)) == 3
    ui_page.keyboard.press("End")
    ui_page.keyboard.press("Delete")
    assert _events(ui_page)[3:] == [["close", "s", {"key": "s:9588"}, True, True]]
    # Space doesn't scroll the page.
    assert ui_page.evaluate("() => window.scrollY") == 0


def test_once_a_closed_tab_is_gone_the_focus_goes_to_the_tab_in_its_place(ui_page):
    _place(ui_page, LEDGER + [({"key": "s:51f0", "closable": ""}, "rounds-lead")])
    # The page carries out each close it hears.
    ui_page.evaluate("""() => document.getElementById("box").addEventListener("moxi-tab-close", (event) => {
      [...event.target.children].find((tab) => tab.getAttribute("key") === event.detail.key).remove();
    })""")
    ui_page.get_by_role("tab", name="ui-lead").focus()
    ui_page.keyboard.press("Delete")
    expect(ui_page.get_by_role("tab", name="ui-lead")).to_have_count(0)
    assert _focused(ui_page) == "t-6"
    # The last one closed: the focus goes to the new last.
    ui_page.keyboard.press("Delete")
    expect(ui_page.get_by_role("tab")).to_have_count(5)
    assert _focused(ui_page) == "t-4"
    # By its button too.
    ui_page.get_by_role("button", name="Close billing-export").click()
    expect(ui_page.get_by_role("tab")).to_have_count(4)
    assert _focused(ui_page) == "t-3"
    # A close the page doesn't carry out moves nothing.
    ui_page.evaluate("() => { window.__tabs = []; }")
    ui_page.get_by_role("tab", name="Windows").focus()
    ui_page.locator("#t-1").evaluate("(node) => node.setAttribute('closable', '')")
    ui_page.evaluate("""() => document.getElementById("box").addEventListener("moxi-tab-close",
      (event) => event.stopImmediatePropagation(), { capture: true })""")
    ui_page.keyboard.press("Delete")
    assert _focused(ui_page) == "t-1"


def test_tabs_that_dont_fit_scroll_and_the_action_and_end_slots_stay_in_view(ui_page):
    many = [({"key": f"k{i}", "selected": ""} if i == 0 else {"key": f"k{i}"}, f"View {i}") for i in range(14)]
    _place(ui_page, many, width=420,
           slots=[("action", "button", "+ Open…"), ("end", "span", "Claude 38% left")])
    strip, end = _box(ui_page.locator("#s")), _box(ui_page.get_by_text("Claude 38% left"))
    assert strip["width"] == 420
    # The end slot shows whole at the strip's right end.
    assert end["x"] + end["width"] <= strip["x"] + strip["width"] + 0.5
    assert end["x"] > strip["x"] + strip["width"] / 2
    assert _scroller(ui_page).evaluate("(node) => node.scrollWidth > node.clientWidth")
    assert _shows(ui_page, "t-0")
    assert not _shows(ui_page, "t-13")
    # The edge with tabs out of sight fades.
    expect(_scroller(ui_page)).to_have_class(re.compile(r"^(?=.*\bmore-after\b)(?!.*\bmore-before\b)"))
    # End moves the focus to the last tab and scrolls it into view.
    ui_page.get_by_role("tab", name="View 0").focus()
    ui_page.keyboard.press("End")
    assert _focused(ui_page) == "t-13"
    assert _shows(ui_page, "t-13")
    expect(_scroller(ui_page)).to_have_class(re.compile(r"^(?=.*\bmore-before\b)(?!.*\bmore-after\b)"))
    assert "linear-gradient" in _style(_scroller(ui_page), "mask-image")
    ui_page.keyboard.press("Home")
    assert _shows(ui_page, "t-0")
    assert _scroller(ui_page).evaluate("(node) => node.scrollLeft") == 0
    # A tab selected by the page is scrolled into view.
    ui_page.locator("#t-0").evaluate("(node) => node.removeAttribute('selected')")
    ui_page.locator("#t-10").evaluate("(node) => node.setAttribute('selected', '')")
    assert _shows(ui_page, "t-10")
    expect(_scroller(ui_page)).to_have_class(re.compile(r"^(?=.*\bmore-before\b)(?=.*\bmore-after\b)"))
    # The action slot stays in view just after the tabs, whatever their scroll.
    action, view = _box(ui_page.get_by_role("button", name="+ Open…")), _box(_scroller(ui_page))
    assert view["x"] + view["width"] <= action["x"] < end["x"]
    # A wheel turned over the tabs scrolls them sideways.
    at = _scroller(ui_page).evaluate("(node) => node.scrollLeft")
    _scroller(ui_page).hover()
    ui_page.mouse.wheel(0, 200)
    ui_page.wait_for_function("(at) => document.getElementById('s').shadowRoot"
                              ".querySelector('.list').scrollLeft > at", arg=at)


def test_the_end_edge_doesnt_fade_on_whole_pixel_readings_with_the_last_tab_in_view(ui_page):
    many = [({"key": f"k{i}", "selected": ""} if i == 0 else {"key": f"k{i}"}, f"View {i}") for i in range(14)]
    _place(ui_page, many, width=420)
    ui_page.get_by_role("tab", name="View 0").focus()
    ui_page.keyboard.press("End")
    assert _shows(ui_page, "t-13")
    # With the last tab scrolled flush to the end, the list reads as WebKit gives it, in
    # whole pixels: 791 + 230 falls 1 short of 1022 by rounding alone, and nothing is past
    # the end edge.
    _scroller(ui_page).evaluate("""(list) => {
      for (const [name, value] of [["scrollLeft", 791], ["clientWidth", 230], ["scrollWidth", 1022]]) {
        Object.defineProperty(list, name, { configurable: true, get: () => value, set: () => {} });
      }
      list.dispatchEvent(new Event("scroll"));
    }""")
    expect(_scroller(ui_page)).to_have_class(re.compile(r"^(?=.*\bmore-before\b)(?!.*\bmore-after\b)"))


def test_a_closable_tab_is_cut_at_its_widest_and_shrinks_to_its_narrowest(ui_page):
    long = "a session with a very long name that would never fit in one tab"
    _place(ui_page, [({"key": "a", "selected": ""}, "Overview"), ({"key": "b", "closable": ""}, long)])
    tab = ui_page.locator("#t-1")
    assert _box(tab)["width"] == 220
    label = tab.locator(".lbl")
    assert _style(label, "text-overflow") == "ellipsis"
    assert label.evaluate("(node) => node.scrollWidth > node.clientWidth")
    expect(ui_page.get_by_role("tab", name=long)).to_be_visible()
    # Pressed for room, closable tabs shrink to 96 px before the strip scrolls.
    _place(ui_page, [({"key": "a"}, "Overview")] + [({"key": f"c{i}", "closable": ""}, long) for i in range(3)],
           width=500)
    widths = [_box(ui_page.locator(f"#t-{i}"))["width"] for i in range(1, 4)]
    assert all(width < 220 for width in widths), widths
    assert all(width >= 96 for width in widths), widths


def test_the_selected_tab_alone_takes_the_accent(ui_page):
    _place(ui_page, LEDGER)
    accent, text, dim = _token(ui_page, "accent"), _token(ui_page, "text"), _token(ui_page, "text-dim")
    selected = ui_page.locator("#t-0")
    assert _style(selected.locator(".cell"), "background-color", "::after") == accent
    assert _style(selected.locator(".tab"), "color") == text
    assert _style(selected.locator(".tab"), "font-weight") == "600"
    for i in range(1, 6):
        other = ui_page.locator(f"#t-{i}")
        assert _style(other.locator(".cell"), "content", "::after") == "none"
        assert _style(other.locator(".tab"), "color") == dim
        assert accent not in _style(other.locator(".tab"), "box-shadow")
    # Focus is the accent's too.
    ui_page.get_by_role("tab", name="Windows").focus()
    ui_page.keyboard.press("ArrowRight")
    assert accent in _style(ui_page.locator("#t-2").locator(".tab"), "box-shadow")
