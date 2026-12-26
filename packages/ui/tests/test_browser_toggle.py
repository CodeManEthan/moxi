"""`<moxi-ui-toggle>` in a browser: a switch with its state and its name on the element the
page places, its size and the theme's colours on and off, the danger tone, the change a
click, Space or Enter asks for once a press, a held key and a key with a modifier asking
nothing, a toggle that changes only when the page sets it, the focus kept through a press,
a disabled toggle, the event crossing a shadow root, Space not scrolling the page, and the
knob still showing in forced colours.

The toggles are put in the shell's panel by the test: the element is the client's, so no
module's page is needed to draw one."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect
from moxi_ui.testing.browser import tab

pytestmark = [pytest.mark.browser, pytest.mark.timeout(90, method="thread")]

#: Puts a `Before` button, a toggle with `attrs` and an `After` button in the panel, and
#: records each change the toggle asks for. With `answer`, the page sets or takes away `on`
#: from each change, as a page does; without it, the page leaves the toggle as it is.
_JS_TOGGLE = """([attrs, answer]) => {
  window.changes = [];
  const toggle = document.createElement("moxi-ui-toggle");
  toggle.id = "tg";
  for (const [name, value] of Object.entries(attrs)) toggle.setAttribute(name, value);
  toggle.addEventListener("moxi-toggle-change", (event) => {
    window.changes.push(event.detail.on);
    if (answer) toggle.toggleAttribute("on", event.detail.on);
  });
  const before = document.createElement("button");
  before.textContent = "Before";
  const after = document.createElement("button");
  after.textContent = "After";
  document.getElementById("moxi-panel").replaceChildren(before, toggle, after);
}"""

#: What has the focus, as a failure names it: `#` and its id, else its tag.
_FOCUSED = """() => {
  const node = document.activeElement;
  if (node === null) return "nothing";
  return node.id ? `#${node.id}` : node.tagName.toLowerCase();
}"""


def _toggle(page, attrs: dict[str, str] | None = None, *, answer: bool = True):
    page.set_viewport_size({"width": 1000, "height": 700})
    page.evaluate(_JS_TOGGLE, [attrs or {}, answer])
    return page.locator("#tg")


def _changes(page) -> list[bool]:
    return page.evaluate("() => window.changes")


def _style(locator, prop: str, pseudo: str | None = None) -> str:
    return locator.evaluate("(node, [prop, pseudo]) => getComputedStyle(node, pseudo).getPropertyValue(prop)",
                            [prop, pseudo])


def _knob(locator, prop: str) -> str:
    return locator.evaluate(
        "(node, prop) => getComputedStyle(node.shadowRoot.querySelector('.knob')).getPropertyValue(prop)", prop)


def _knob_x(locator) -> float:
    """The knob's left edge from the toggle's own left edge, in px."""
    return locator.evaluate("""(node) => node.shadowRoot.querySelector('.knob').getBoundingClientRect().left
                               - node.getBoundingClientRect().left""")


def _token(page, name: str) -> str:
    return page.evaluate("""(name) => {
      const probe = document.createElement("span");
      probe.style.color = `var(--moxi-${name})`;
      document.body.append(probe);
      const colour = getComputedStyle(probe).color;
      probe.remove();
      return colour;
    }""", name)


def _ground_and_edge(locator) -> tuple[str, str]:
    return _style(locator, "background-color"), _style(locator, "border-top-color")


def test_the_toggle_is_a_switch_with_its_state_and_name_on_the_element_the_page_placed(ui_page):
    errors: list[str] = []
    ui_page.on("pageerror", lambda err: errors.append(str(err)))
    toggle = _toggle(ui_page, {"label": "Loud", "data-control": "loud"})
    switch = ui_page.get_by_role("switch", name="Loud")
    expect(switch).to_have_count(1)
    expect(switch).not_to_be_checked()
    # The role, the state, the name, the tab stop and the page's own attribute on one element.
    expect(toggle).to_have_attribute("role", "switch")
    expect(toggle).to_have_attribute("aria-checked", "false")
    expect(toggle).to_have_attribute("aria-label", "Loud")
    expect(toggle).to_have_attribute("tabindex", "0")
    expect(ui_page.locator("[role=switch][data-control=loud]")).to_have_count(1)
    expect(toggle).not_to_have_attribute("aria-disabled", "true")
    toggle.evaluate("(node) => node.setAttribute('on', '')")
    expect(switch).to_be_checked()
    expect(toggle).to_have_attribute("aria-checked", "true")
    toggle.evaluate("(node) => node.setAttribute('label', 'Quiet')")
    expect(ui_page.get_by_role("switch", name="Quiet")).to_be_checked()
    assert errors == []


def test_a_blank_label_names_nothing_and_leaves_the_pages_own_name(ui_page):
    toggle = _toggle(ui_page, {"label": " "})
    expect(toggle).not_to_have_attribute("aria-label", " ")
    assert toggle.get_attribute("aria-label") is None
    # The page's own name stands while the toggle has no label.
    ui_page.evaluate("""() => {
      const words = document.createElement("span");
      words.id = "words";
      words.textContent = "Backups";
      document.getElementById("moxi-panel").prepend(words);
      document.getElementById("tg").setAttribute("aria-labelledby", "words");
    }""")
    expect(ui_page.get_by_role("switch", name="Backups")).to_have_count(1)
    toggle.evaluate("(node) => node.setAttribute('label', '')")
    expect(toggle).to_have_attribute("aria-labelledby", "words")
    toggle = _toggle(ui_page, {"aria-label": "Own name"})
    toggle.evaluate("(node) => { node.setAttribute('label', ''); node.removeAttribute('label'); }")
    expect(toggle).to_have_attribute("aria-label", "Own name")


#: Takes the label away, or leaves it blank.
_CLEARED = {"cleared": "(node) => node.removeAttribute('label')",
            "emptied": "(node) => node.setAttribute('label', '')",
            "blanked": "(node) => node.setAttribute('label', ' ')"}


@pytest.mark.parametrize("clear", _CLEARED.values(), ids=_CLEARED.keys())
def test_the_pages_own_name_comes_back_once_the_label_is_gone(ui_page, clear):
    def label(toggle, name: str) -> None:
        toggle.evaluate("(node, name) => node.setAttribute('label', name)", name)
        expect(toggle).to_have_attribute("aria-label", name)

    # A name that came only from the label goes with it.
    toggle = _toggle(ui_page, {"label": "Loud"})
    expect(toggle).to_have_attribute("aria-label", "Loud")
    toggle.evaluate(clear)
    assert toggle.get_attribute("aria-label") is None
    # The page's own name, also one equal to the label, comes back, and does so again.
    for own in ("Own name", "Loud"):
        toggle = _toggle(ui_page, {"aria-label": own})
        for name in ("Loud", "Quiet", "Loud"):
            label(toggle, name)
        toggle.evaluate(clear)
        expect(ui_page.get_by_role("switch", name=own, exact=True)).to_have_count(1)
        label(toggle, "Loud")
        toggle.evaluate(clear)
        expect(toggle).to_have_attribute("aria-label", own)
    # So does one the page gives while the label stands, and one it takes away stays away.
    for own in ("Own name", "Loud"):
        toggle = _toggle(ui_page, {"label": "Loud", "aria-label": own})
        expect(toggle).to_have_attribute("aria-label", "Loud")
        toggle.evaluate(clear)
        expect(toggle).to_have_attribute("aria-label", own)
    label(toggle, "Loud")
    toggle.evaluate("(node) => node.removeAttribute('aria-label')")
    expect(toggle).to_have_attribute("aria-label", "Loud")
    toggle.evaluate(clear)
    assert toggle.get_attribute("aria-label") is None


@pytest.mark.parametrize("order", [("label", "aria-label"), ("aria-label", "label")],
                         ids=["label-first", "own-name-first"])
@pytest.mark.parametrize("own", ["Own name", "Loud"])
def test_a_toggle_that_had_both_names_before_it_was_a_switch_keeps_the_pages_own(ui_page, order, own):
    # Made in a document with no elements of ours, as a page's HTML is read before client.js
    # runs, it becomes a switch with every attribute there.
    ui_page.evaluate("""(attrs) => {
      const toggle = document.implementation.createHTMLDocument("").createElement("moxi-ui-toggle");
      toggle.id = "tg";
      for (const [name, value] of attrs) toggle.setAttribute(name, value);
      document.getElementById("moxi-panel").replaceChildren(toggle);
    }""", [[name, {"label": "Loud", "aria-label": own}[name]] for name in order])
    toggle = ui_page.locator("#tg")
    expect(toggle).to_have_attribute("aria-label", "Loud")
    toggle.evaluate("(node) => node.removeAttribute('label')")
    expect(toggle).to_have_attribute("aria-label", own)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_toggle_is_36_by_20_in_the_themes_colours_its_knob_at_the_side_of_its_state(
        ui_contexts, scheme):
    page = ui_contexts(color_scheme=scheme).pages[0]
    toggle = _toggle(page, {"label": "Loud"})
    box = toggle.bounding_box()
    assert box is not None and (box["width"], box["height"]) == (36, 20), box
    assert _style(toggle, "border-top-width") == "1px" and _style(toggle, "border-top-style") == "solid"
    assert _style(toggle, "border-top-left-radius") == "10px"
    # Off: the raised ground, edged and knobbed in the dim text colour, the knob at the left.
    assert _ground_and_edge(toggle) == (_token(page, "bg-raised"), _token(page, "text-dim"))
    assert _knob(toggle, "background-color") == _token(page, "text-dim")
    assert (_knob(toggle, "width"), _knob(toggle, "height"), _knob(toggle, "border-top-left-radius")) == (
        "12px", "12px", "50%")
    assert _knob_x(toggle) == 4, "1 px of edge and 3 px in"
    # On: the text colour, the knob in the ground's colour at the right.
    toggle.evaluate("(node) => node.setAttribute('on', '')")
    assert _ground_and_edge(toggle) == (_token(page, "text"), _token(page, "text"))
    assert _knob(toggle, "background-color") == _token(page, "bg")
    assert _knob_x(toggle) == 20
    # `hidden` hides it.
    toggle.evaluate("(node) => node.hidden = true")
    expect(toggle).to_be_hidden()


def test_the_danger_tone_colours_the_toggle_only_while_it_is_on(ui_page):
    toggle = _toggle(ui_page, {"label": "Loud", "tone": "danger"})
    plain = _toggle_beside(ui_page)
    # Off, the tone changes nothing.
    assert _ground_and_edge(toggle) == _ground_and_edge(plain)
    assert _ground_and_edge(toggle) == (_token(ui_page, "bg-raised"), _token(ui_page, "text-dim"))
    toggle.evaluate("(node) => node.setAttribute('on', '')")
    assert _ground_and_edge(toggle) == (_token(ui_page, "danger"), _token(ui_page, "danger"))
    assert _knob_x(toggle) == 20
    # Any other tone draws as unset.
    for tone in ("warn", "Danger", ""):
        toggle.evaluate("(node, tone) => node.setAttribute('tone', tone)", tone)
        assert _ground_and_edge(toggle) == (_token(ui_page, "text"), _token(ui_page, "text")), tone
    toggle.evaluate("(node) => node.setAttribute('tone', 'danger')")
    assert _ground_and_edge(toggle) == (_token(ui_page, "danger"), _token(ui_page, "danger"))
    toggle.evaluate("(node) => node.removeAttribute('tone')")
    assert _ground_and_edge(toggle) == (_token(ui_page, "text"), _token(ui_page, "text"))


def _toggle_beside(page):
    """A plain toggle, off, put in the panel after the one there."""
    page.evaluate("""() => {
      const plain = document.createElement("moxi-ui-toggle");
      plain.id = "plain";
      plain.setAttribute("label", "Plain");
      document.getElementById("moxi-panel").append(plain);
    }""")
    return page.locator("#plain")


def test_a_click_asks_once_for_the_other_state_and_the_page_sets_it(ui_page):
    toggle = _toggle(ui_page, {"label": "Loud"})
    toggle.click()
    assert _changes(ui_page) == [True]
    expect(toggle).to_have_attribute("aria-checked", "true")
    assert ui_page.evaluate(_FOCUSED) == "#tg"
    toggle.click()
    assert _changes(ui_page) == [True, False]
    expect(toggle).to_have_attribute("aria-checked", "false")
    assert ui_page.evaluate(_FOCUSED) == "#tg"


def test_the_toggle_never_changes_by_itself(ui_page):
    toggle = _toggle(ui_page, {"label": "Loud"}, answer=False)
    toggle.click()
    toggle.focus()
    ui_page.keyboard.press("Space")
    ui_page.keyboard.press("Enter")
    # Each press asks for on, since the page left it off.
    assert _changes(ui_page) == [True, True, True]
    expect(toggle).to_have_attribute("aria-checked", "false")
    expect(toggle).not_to_have_attribute("on", "")
    assert _knob_x(toggle) == 4
    on = _toggle(ui_page, {"label": "Loud", "on": ""}, answer=False)
    on.click()
    assert _changes(ui_page) == [False]
    expect(on).to_have_attribute("aria-checked", "true")


def test_space_and_enter_ask_once_a_press_and_the_focus_stays(ui_page):
    toggle = _toggle(ui_page, {"label": "Loud"})
    ui_page.get_by_role("button", name="Before").focus()
    tab(ui_page)
    expect(toggle).to_be_focused()
    ui_page.keyboard.press("Space")
    assert _changes(ui_page) == [True]
    expect(toggle).to_have_attribute("aria-checked", "true")
    expect(toggle).to_be_focused()
    ui_page.keyboard.press("Enter")
    assert _changes(ui_page) == [True, False]
    expect(toggle).to_be_focused()
    # The page changing `on` by itself leaves the focus where it is.
    toggle.evaluate("(node) => node.setAttribute('on', '')")
    expect(toggle).to_be_focused()
    # One tab stop: Tab goes on to the next control, Shift+Tab back to the one before.
    tab(ui_page)
    expect(ui_page.get_by_role("button", name="After")).to_be_focused()
    tab(ui_page, back=True)
    tab(ui_page, back=True)
    expect(ui_page.get_by_role("button", name="Before")).to_be_focused()


def test_a_key_held_down_asks_once_and_a_key_with_a_modifier_asks_nothing(ui_page):
    toggle = _toggle(ui_page, {"label": "Loud"})
    toggle.focus()
    for key in ("Enter", " "):
        ui_page.keyboard.down(key)
        ui_page.keyboard.down(key)
        ui_page.keyboard.down(key)
        ui_page.keyboard.up(key)
    assert _changes(ui_page) == [True, False]
    for chord in ("Shift+Space", "Control+Space", "Alt+Enter", "Meta+Enter", "Shift+Enter"):
        ui_page.keyboard.press(chord)
    assert _changes(ui_page) == [True, False]
    # Keys that are not a press of the toggle ask nothing.
    for key in ("ArrowRight", "ArrowLeft", "a", "Escape"):
        ui_page.keyboard.press(key)
    assert _changes(ui_page) == [True, False]
    expect(toggle).to_have_attribute("aria-checked", "false")


def test_space_on_the_toggle_does_not_scroll_the_page(ui_page):
    toggle = _toggle(ui_page, {"label": "Loud"})
    ui_page.evaluate("""() => {
      const tall = document.createElement("div");
      tall.id = "tall";
      tall.style.height = "4000px";
      document.getElementById("moxi-panel").append(tall);
    }""")
    toggle.focus()
    before = ui_page.evaluate("() => [scrollX, scrollY, document.scrollingElement.scrollTop]")
    ui_page.keyboard.press("Space")
    ui_page.keyboard.down(" ")
    ui_page.keyboard.down(" ")
    ui_page.keyboard.up(" ")
    ui_page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    assert ui_page.evaluate("() => [scrollX, scrollY, document.scrollingElement.scrollTop]") == before
    assert _changes(ui_page) == [True, False]
    # The same Space on the button beside it scrolls, so the page could scroll.
    ui_page.get_by_role("button", name="After").focus()
    ui_page.evaluate("() => document.getElementById('tall').tabIndex = -1")
    ui_page.locator("#tall").focus()
    ui_page.keyboard.press("Space")
    ui_page.wait_for_function("(top) => document.scrollingElement.scrollTop > top", arg=before[2], timeout=5_000)


def test_a_disabled_toggle_is_no_tab_stop_looks_off_and_sends_nothing(ui_page):
    toggle = _toggle(ui_page, {"label": "Loud", "disabled": ""})
    switch = ui_page.get_by_role("switch", name="Loud")
    expect(switch).to_be_disabled()
    expect(toggle).to_have_attribute("aria-disabled", "true")
    assert toggle.get_attribute("tabindex") is None
    assert _style(toggle, "opacity") == "0.6" and _style(toggle, "cursor") == "not-allowed"
    toggle.dispatch_event("click")
    toggle.click(force=True)
    toggle.evaluate("""(node) => {
      for (const key of [" ", "Enter"]) node.dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true}));
    }""")
    assert _changes(ui_page) == []
    expect(toggle).to_have_attribute("aria-checked", "false")
    assert ui_page.evaluate(_FOCUSED) != "#tg"
    # Tab goes past it.
    ui_page.get_by_role("button", name="Before").focus()
    tab(ui_page)
    expect(ui_page.get_by_role("button", name="After")).to_be_focused()
    # Turned on again, it is a tab stop and sends.
    toggle.evaluate("(node) => node.removeAttribute('disabled')")
    expect(switch).to_be_enabled()
    expect(toggle).not_to_have_attribute("aria-disabled", "true")
    assert _style(toggle, "opacity") == "1" and _style(toggle, "cursor") == "pointer"
    toggle.click()
    assert _changes(ui_page) == [True]


def test_the_change_bubbles_out_of_a_shadow_root(ui_page):
    ui_page.set_viewport_size({"width": 1000, "height": 700})
    ui_page.evaluate("""() => {
      window.heard = [];
      document.addEventListener("moxi-toggle-change", (event) => {
        window.heard.push({on: event.detail.on, composed: event.composed, target: event.target.localName});
      }, {once: true});
      const host = document.createElement("div");
      host.id = "host";
      const root = host.attachShadow({mode: "open"});
      const toggle = document.createElement("moxi-ui-toggle");
      toggle.setAttribute("label", "Inside");
      toggle.setAttribute("on", "");
      root.append(toggle);
      document.getElementById("moxi-panel").replaceChildren(host);
    }""")
    ui_page.get_by_role("switch", name="Inside").click()
    assert ui_page.evaluate("() => window.heard") == [{"on": False, "composed": True, "target": "div"}]


def test_in_forced_colours_the_edge_and_the_knob_show_and_the_knobs_place_tells_the_state(ui_page):
    ui_page.emulate_media(forced_colors="active")
    try:
        toggle = _toggle(ui_page, {"label": "Loud"})
        assert ui_page.evaluate("() => matchMedia('(forced-colors: active)').matches")
        assert _style(toggle, "border-top-style") == "solid" and _style(toggle, "border-top-width") == "1px"
        ground = _style(toggle, "background-color")
        assert _style(toggle, "border-top-color") != ground
        # The knob is drawn by its edge, in a colour unlike the ground's.
        assert _knob(toggle, "border-top-width") == "6px"
        assert _knob(toggle, "border-top-color") != ground
        off = _knob_x(toggle)
        toggle.evaluate("(node) => node.setAttribute('on', '')")
        assert (off, _knob_x(toggle)) == (4, 20)
    finally:
        ui_page.emulate_media(forced_colors="none")
