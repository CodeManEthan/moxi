"""`<moxi-ui-rail>` in a browser: each state's marker, its word, count, `here` and hover
title, a count of several digits on one line at desk and phone widths, the line solid
through what is settled and dashed after, the cell widths, a wide mark's children, the
`moxi-rail-mark` event for a click, Enter and Space, a quiet mark, `open`, the small and
vertical rails, the plain marks of an engine below the floor, the three state colours in
every colour set, and the moving and stalled rings, still under reduced motion, in their
colours in every colour set.

The rails are put in the shell's panel by the test: the element is the client's, so no
module's page is needed to draw one."""

from __future__ import annotations

import colorsys
import json
import re
from pathlib import Path

import pytest
from moxi_ui.testing import browser
from moxi_ui.testing.browser import tab
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.timeout(90, method="thread")]

TOKENS = json.loads((Path(__file__).resolve().parents[1] / "web" / "tokens.json").read_text())

STATES = ["done", "none", "yours", "failed", "owed", "waiting", "todo", "child"]

_JS_RAILS = """(rails) => {
  const box = document.createElement("div");
  box.id = "rails";
  for (const [id, attrs, marks] of rails) {
    const rail = document.createElement("moxi-ui-rail");
    rail.id = id;
    for (const [name, value] of Object.entries(attrs)) rail.setAttribute(name, value);
    marks.forEach(([markAttrs, inner], i) => {
      const mark = document.createElement("moxi-ui-mark");
      mark.id = `${id}-${i}`;
      for (const [name, value] of Object.entries(markAttrs)) mark.setAttribute(name, value);
      for (const [tag, text] of inner ?? []) {
        if (tag === "") {
          mark.append(text);
          continue;
        }
        const node = document.createElement(tag);
        node.textContent = text;
        if (tag === "button") {
          node.type = "button";
          node.addEventListener("click", () => window.__pressed.push(text));
        }
        mark.append(node);
      }
      rail.append(mark);
    });
    box.append(rail);
  }
  window.__marks = [];
  window.__pressed = [];
  box.addEventListener("moxi-rail-mark", (event) => {
    window.__marks.push([event.target.id, event.detail, event.bubbles, event.composed]);
  });
  document.getElementById("moxi-panel").replaceChildren(box);
}"""


def _place(page, rails):
    """Puts rails in the panel: each `(id, rail attributes, marks)`, a mark being
    `(attributes, children or None)`, each child `(tag, text)`, a text node's tag empty. Mark `i` of rail `r` has the id `r-i`."""
    page.evaluate(_JS_RAILS, [[rid, attrs, [list(mark) for mark in marks]] for rid, attrs, marks in rails])


def _marks(page) -> list:
    return page.evaluate("() => window.__marks")


def _cell(page, mark_id: str):
    return page.locator(f"#{mark_id}").locator(".cell")


def _style(locator, prop: str) -> str:
    return locator.evaluate("(node, prop) => getComputedStyle(node).getPropertyValue(prop)", prop)


def _token(page, name: str) -> str:
    """The colour `--moxi-<name>` resolves to, as a computed style gives it."""
    return page.evaluate("""(name) => {
      const probe = document.createElement("span");
      probe.style.color = `var(--moxi-${name})`;
      document.body.append(probe);
      const colour = getComputedStyle(probe).color;
      probe.remove();
      return colour;
    }""", name)


def _rgb(hex_value: str) -> str:
    return "rgb({}, {}, {})".format(*(int(hex_value[i:i + 2], 16) for i in (1, 3, 5)))


def _hue(rgb: str) -> float:
    r, g, b = (int(part) / 255 for part in re.findall(r"\d+", rgb)[:3])
    return colorsys.rgb_to_hls(r, g, b)[0] * 360


def _box(locator) -> dict:
    return locator.evaluate("(node) => { const r = node.getBoundingClientRect();"
                            " return {x: r.x, y: r.y, width: r.width, height: r.height}; }")


def _focused(page):
    """The id of the mark whose marker holds the focus, or None."""
    return page.evaluate("""() => {
      const mark = document.activeElement;
      const inner = mark?.shadowRoot?.activeElement;
      return inner && inner.classList.contains("mk") ? mark.id : null;
    }""")


def test_each_state_draws_its_marker_and_an_unset_or_unknown_state_draws_none(ui_page):
    errors: list[str] = []
    ui_page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    ui_page.on("pageerror", lambda err: errors.append(str(err)))
    marks = [({"state": state, "key": state}, None) for state in STATES]
    marks += [({}, None), ({"state": "bogus", "label": "x"}, None)]
    _place(ui_page, [("r", {}, marks)])
    for i, state in enumerate(STATES):
        cell = _cell(ui_page, f"r-{i}")
        expect(cell).to_have_class(re.compile(rf"\bs-{state}\b"))
        expect(cell.locator("button.mk svg")).to_have_count(1)
        # Its shape's first part carries the state's class.
        assert cell.locator("svg > *").first.get_attribute("class") == f"p-{state}"
    # The fallback names: the state in words.
    expect(ui_page.get_by_role("button", name="done", exact=True)).to_have_count(1)
    expect(ui_page.get_by_role("button", name="waiting on you", exact=True)).to_have_count(1)
    expect(ui_page.get_by_role("button", name="built in a round of its own")).to_have_count(1)
    for i in (8, 9):
        expect(_cell(ui_page, f"r-{i}").locator(".mk")).to_have_count(0)
    expect(ui_page.locator("#r").get_by_role("button")).to_have_count(8)
    assert errors == []


def test_word_count_label_here_and_the_hover_title_are_drawn_and_text_stays_text(ui_page):
    _place(ui_page, [("r", {}, [
        ({"state": "done", "word": "v8", "label": "design: done, v8", "settled": ""}, None),
        ({"state": "yours", "count": "3", "here": "", "label": "docket: 3 waiting on you"}, None),
        ({"state": "failed", "word": "<b>red</b>"}, None),
        ({"state": "todo"}, None),
    ])])
    expect(ui_page.get_by_role("button", name="design: done, v8")).to_be_visible()
    expect(_cell(ui_page, "r-0").locator(".word")).to_have_text("v8")
    expect(_cell(ui_page, "r-1").locator(".count")).to_have_text("3")
    expect(_cell(ui_page, "r-1").locator(".here")).to_have_count(1)
    expect(_cell(ui_page, "r-0").locator(".here")).to_have_count(0)
    expect(_cell(ui_page, "r-2").locator(".word")).to_have_text("<b>red</b>")
    expect(ui_page.get_by_role("button", name="failed or sent back, <b>red</b>")).to_be_visible()
    word = _cell(ui_page, "r-0").locator(".word")
    assert _style(word, "font-size") == "11px"
    # The word sits under the marker, in the cell's middle.
    svg, under = _box(_cell(ui_page, "r-0").locator("svg")), _box(word)
    assert under["y"] >= svg["y"] + svg["height"] - 2
    assert abs((under["x"] + under["width"] / 2) - (svg["x"] + svg["width"] / 2)) < 1
    # A marker's hover title is its name.
    expect(_cell(ui_page, "r-0").locator(".mk")).to_have_attribute("title", "design: done, v8")
    expect(_cell(ui_page, "r-2").locator(".mk")).to_have_attribute("title", "failed or sent back, <b>red</b>")
    # A changed attribute is drawn again; a removed one goes.
    ui_page.locator("#r-0").evaluate("(node) => { node.setAttribute('word', 'v9'); node.removeAttribute('label'); }")
    expect(_cell(ui_page, "r-0").locator(".word")).to_have_text("v9")
    expect(ui_page.get_by_role("button", name="done, v9")).to_be_visible()
    expect(_cell(ui_page, "r-0").locator(".mk")).to_have_attribute("title", "done, v9")
    ui_page.locator("#r-1").evaluate("(node) => node.removeAttribute('count')")
    expect(_cell(ui_page, "r-1").locator(".count")).to_have_count(0)


@pytest.mark.parametrize("width", [1280, 390])
def test_a_count_of_two_or_three_digits_stays_on_one_line(ui_page, width):
    ui_page.set_viewport_size({"width": width, "height": 800})
    _place(ui_page, [("r", {}, [
        ({"state": "done", "settled": ""}, None),
        ({"state": "yours", "count": "21", "here": ""}, None),
        ({"state": "yours", "count": "121"}, None),
        ({"state": "todo"}, None),
    ])])
    for i, digits in ((1, "21"), (2, "121")):
        count = _cell(ui_page, f"r-{i}").locator(".count")
        expect(count).to_have_text(digits)
        # One line is the count's line height; a wrapped count is two or three of them.
        assert _box(count)["height"] == 11, (width, digits, _box(count))


def test_the_line_is_solid_through_settled_marks_to_the_first_not_settled_and_dashed_after(ui_page):
    _place(ui_page, [("r", {}, [
        ({}, None),
        ({"state": "done", "settled": ""}, None),
        ({"state": "none", "settled": ""}, None),
        ({}, None),
        ({"state": "owed"}, None),
        ({"state": "done", "settled": ""}, None),
        ({"state": "todo"}, None),
        ({}, None),
    ])])
    done = _token(ui_page, "state-done")
    strong = _token(ui_page, "border-strong")

    def halves(i):
        cell = _cell(ui_page, f"r-{i}")
        out = []
        for part in (".before", ".after"):
            node = cell.locator(part)
            if not node.is_visible():
                out.append(None)
                continue
            style = _style(node, "border-top-style")
            colour = _style(node, "border-top-color")
            width = _style(node, "border-top-width")
            out.append({("solid", done, "3px"): "=", ("dashed", strong, "1px"): "-"}[(style, colour, width)])
        return out

    assert [halves(i) for i in range(8)] == [
        [None, None], [None, "="], ["=", "="], ["=", "="], ["=", "-"], ["-", "-"], ["-", None], [None, None],
    ]
    # Settling the owed mark carries the solid line on to the next one not settled.
    ui_page.locator("#r-4").evaluate("(node) => { node.setAttribute('state', 'done'); node.setAttribute('settled', ''); }")
    expect(_cell(ui_page, "r-6").locator(".before")).to_have_class(re.compile(r"\bsolid\b"))
    assert halves(5) == ["=", "="]
    # The solid line runs through each marker, at its middle.
    line, svg = _box(_cell(ui_page, "r-1").locator(".after")), _box(_cell(ui_page, "r-1").locator("svg"))
    assert abs((line["y"] + 1.5) - (svg["y"] + svg["height"] / 2)) <= 1


def test_cells_are_56_px_and_a_wide_one_132_and_both_follow_their_properties(ui_page):
    _place(ui_page, [("r", {}, [
        ({"state": "done", "settled": ""}, None),
        ({"wide": "", "state": "done"}, [["span", "B1"], ["", " billing-export "], ["button", "+1"]]),
        ({"state": "todo"}, None),
    ])])
    assert _box(ui_page.locator("#r-0"))["width"] == 56
    assert _box(ui_page.locator("#r-1"))["width"] == 132
    assert _box(ui_page.locator("#r-0"))["height"] == 34
    rows = _box(ui_page.locator("#r-0"))["y"], _box(ui_page.locator("#r-1"))["y"], _box(ui_page.locator("#r-2"))["y"]
    assert len(set(rows)) == 1
    # A wide mark shows its children over the line and draws no marker of its own, even
    # with a state; the line passes behind it.
    wide = _cell(ui_page, "r-1")
    expect(wide.locator(".mk")).to_have_count(0)
    expect(ui_page.locator("#r-1")).to_contain_text("B1 billing-export +1")
    expect(wide.locator(".before")).to_have_class(re.compile(r"\bsolid\b"))
    ui_page.locator("#r").evaluate("(node) => { node.style.setProperty('--moxi-rail-cell', '40px');"
                                   " node.style.setProperty('--moxi-rail-label', '100px'); }")
    assert _box(ui_page.locator("#r-0"))["width"] == 40
    assert _box(ui_page.locator("#r-1"))["width"] == 100
    # Its button stays the page's: a click on it is the page's and sends no mark event.
    ui_page.get_by_role("button", name="+1").click()
    assert ui_page.evaluate("() => window.__pressed") == ["+1"]
    assert _marks(ui_page) == []


def test_a_click_enter_or_space_on_a_marker_sends_one_event_from_the_rail_with_its_key(ui_page):
    _place(ui_page, [("r", {}, [
        ({"state": "done", "key": "design", "label": "design"}, None),
        ({"state": "failed", "key": "check|B1", "label": "check of B1"}, None),
        ({"state": "todo", "label": "finish of B1"}, None),
    ])])
    ui_page.get_by_role("button", name="design").click()
    assert _marks(ui_page) == [["r", {"key": "design"}, True, True]]
    ui_page.get_by_role("button", name="finish of B1").click()
    assert _marks(ui_page)[-1] == ["r", {"key": None}, True, True]
    ui_page.locator("#r-1").evaluate("(node) => node.focus()")
    assert _focused(ui_page) == "r-1"
    ui_page.keyboard.press("Enter")
    ui_page.keyboard.press("Space")
    assert _marks(ui_page)[2:] == [["r", {"key": "check|B1"}, True, True]] * 2
    # A key held down sends once; a key with a modifier sends nothing.
    ui_page.keyboard.down("Enter")
    ui_page.keyboard.down("Enter")
    ui_page.keyboard.up("Enter")
    ui_page.keyboard.press("Shift+Enter")
    assert len(_marks(ui_page)) == 5
    # Tab moves along the markers in order.
    tab(ui_page, back=True)
    assert _focused(ui_page) == "r-0"
    tab(ui_page)
    tab(ui_page)
    assert _focused(ui_page) == "r-2"
    # The rail opens nothing itself.
    for i in range(3):
        assert not ui_page.locator(f"#r-{i}").evaluate("(node) => node.hasAttribute('open')")


def test_a_quiet_mark_is_drawn_and_named_but_is_no_button(ui_page):
    _place(ui_page, [("r", {}, [({"state": "done", "quiet": "", "key": "a", "label": "design"}, None),
                               ({"state": "todo", "key": "b"}, None)])])
    expect(ui_page.get_by_role("img", name="design")).to_be_visible()
    expect(ui_page.locator("#r").get_by_role("button")).to_have_count(1)
    ui_page.get_by_role("img", name="design").click()
    assert _marks(ui_page) == []
    assert _style(_cell(ui_page, "r-0").locator(".mk"), "cursor") != "pointer"


def test_open_draws_the_ring_and_aria_expanded_and_keeps_the_focus(ui_page):
    _place(ui_page, [("r", {}, [({"state": "failed", "key": "check", "label": "check"}, None)])])
    button = ui_page.get_by_role("button", name="check")
    expect(button).to_have_attribute("aria-expanded", "false")
    assert _style(_cell(ui_page, "r-0").locator(".mk"), "box-shadow") == "none"
    button.focus()
    ui_page.locator("#r-0").evaluate("(node) => node.setAttribute('open', '')")
    expect(button).to_have_attribute("aria-expanded", "true")
    accent = _token(ui_page, "accent")
    assert accent in _style(_cell(ui_page, "r-0").locator(".mk"), "box-shadow")
    assert _style(_cell(ui_page, "r-0").locator(".mk"), "background-color") == _token(ui_page, "accent-soft")
    assert _focused(ui_page) == "r-0"
    ui_page.locator("#r-0").evaluate("(node) => node.removeAttribute('open')")
    expect(button).to_have_attribute("aria-expanded", "false")
    assert _focused(ui_page) == "r-0"


@pytest.mark.parametrize("width", [390, 1280])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_selected_markers_word_clears_the_ring(ui_page, width, theme):
    ui_page.set_viewport_size({"width": width, "height": 780})
    ui_page.evaluate("(theme) => { document.documentElement.dataset.theme = theme; }", theme)
    _place(ui_page, [("r", {}, [
        ({"state": "done", "key": "build", "word": "Build"}, None),
        ({"state": "failed", "key": "check", "word": "Check", "open": ""}, None),
    ])])
    cell = _cell(ui_page, "r-1")
    button = cell.get_by_role("button")
    expect(button).to_have_attribute("aria-expanded", "true")
    word = cell.get_by_text("Check", exact=True)
    expect(word).to_be_visible()
    ring, label = _box(button), _box(word)
    assert label["y"] >= ring["y"] + ring["height"]
    assert label["y"] == _box(_cell(ui_page, "r-0").get_by_text("Build", exact=True))["y"]
    rail = _box(ui_page.locator("#r"))
    assert label["y"] + label["height"] <= rail["y"] + rail["height"]


@pytest.mark.render
@pytest.mark.timeout(300, method="thread")
def test_the_worded_rail_renders_with_selected_and_stalled_steps(ui_page, ui_render, monkeypatch):
    def open_worded_rail(page, module, route):
        _place(page, [("worded-rail", {}, [
            ({"state": "done", "settled": "", "label": "Design", "word": "Design"}, None),
            ({"state": "failed", "open": "", "label": "Check", "word": "Check"}, None),
            ({"state": "owed", "stalled": "", "label": "Build", "word": "Build"}, None),
        ])])
        rail = page.locator("#worded-rail")
        selected = rail.get_by_role("button", name="Check", exact=True)
        expect(selected).to_have_attribute("aria-expanded", "true")
        expect(rail.get_by_role("button", name="Build, stalled", exact=True)).to_be_visible()
        for word in ("Design", "Check", "Build"):
            mark = rail.locator(f'moxi-ui-mark[word="{word}"]')
            expect(mark.get_by_text(word, exact=True)).to_be_visible()
            expect(mark).to_have_css("height", "46px")

    # The renderer opens a fresh page for each width and theme.
    monkeypatch.setattr(browser, "_open_page", open_worded_rail)
    ui_render(ui_page, module="ui", route="#worded-rail", fixed_text=True)


def test_a_small_rail_is_a_picture_of_11_px_markers_and_7_px_stretches(ui_page):
    _place(ui_page, [("r", {"size": "small"}, [
        ({"state": "done", "settled": "", "word": "v8", "label": "design"}, None),
        ({"state": "yours", "count": "3", "here": ""}, None),
        ({"state": "todo"}, None),
    ])])
    expect(ui_page.locator("#r").get_by_role("button")).to_have_count(0)
    expect(ui_page.locator("#r").get_by_role("img")).to_have_count(3)
    for i in range(3):
        svg = _box(_cell(ui_page, f"r-{i}").locator("svg"))
        assert (svg["width"], svg["height"]) == (11, 11)
        for part in (".word", ".count", ".here"):
            expect(_cell(ui_page, f"r-{i}").locator(part)).to_have_count(0)
    stretch = _cell(ui_page, "r-1").locator(".before")
    assert _box(stretch)["width"] == 7
    assert _style(stretch, "border-top-color") == _token(ui_page, "state-done")
    expect(_cell(ui_page, "r-0").locator(".before")).to_be_hidden()
    assert _box(ui_page.locator("#r"))["width"] == 11 * 3 + 7 * 2
    ui_page.get_by_role("img", name="design").click()
    assert _marks(ui_page) == []


#: An engine below the rail's floor, made of the one the test runs: Firefox before 126
#: has no custom states, and Chrome 123 and 124 refuse a name that doesn't start `--`.
_OLD_STATES = {
    "none": "() => undefined",
    "dashed names only": """() => ({
      add(name) { if (!name.startsWith("--")) throw new DOMException(name, "SyntaxError"); },
      delete() { return false; }, has() { return false; } })""",
}


@pytest.mark.parametrize("states", list(_OLD_STATES))
def test_below_the_floor_a_small_or_vertical_mark_draws_plainly_and_nothing_throws(ui_page,
                                                                                   states):
    errors: list[str] = []
    ui_page.on("pageerror", lambda err: errors.append(str(err)))
    ui_page.evaluate("(getter) => Object.defineProperty(ElementInternals.prototype, 'states',"
                     " { configurable: true, get: eval(getter) })", _OLD_STATES[states])
    _place(ui_page, [
        ("s", {"size": "small"}, [({"state": "done", "settled": ""}, None), ({"state": "todo"}, None)]),
        ("v", {"vertical": ""}, [({"state": "yours", "label": "docket", "key": "docket"}, None)]),
    ])
    expect(ui_page.locator("#s").get_by_role("img")).to_have_count(2)
    expect(ui_page.locator("#v").get_by_role("button", name="docket")).to_have_count(1)
    # Plainly: the host keeps a full cell's size, which the states would have changed.
    assert _box(ui_page.locator("#s-0"))["width"] == 56
    assert errors == []


def test_a_vertical_rail_stacks_the_marks_with_label_and_word_and_runs_the_line_down(ui_page):
    _place(ui_page, [("r", {"vertical": ""}, [
        ({"state": "done", "settled": "", "label": "design", "word": "v3, publishable"}, None),
        ({"state": "yours", "here": "", "label": "docket", "word": "3 questions for you", "key": "docket"}, None),
        ({"state": "todo", "label": "commission of B1"}, None),
    ])])
    boxes = [_box(ui_page.locator(f"#r-{i}")) for i in range(3)]
    assert boxes[0]["x"] == boxes[1]["x"] == boxes[2]["x"]
    assert boxes[0]["y"] < boxes[1]["y"] < boxes[2]["y"]
    expect(_cell(ui_page, "r-0").locator(".text")).to_have_text("designv3, publishable")
    expect(_cell(ui_page, "r-1").locator(".text")).to_have_text("docket ◂ here3 questions for you")
    expect(_cell(ui_page, "r-1").locator(".count")).to_have_count(0)
    # The line runs down from each marker to the next: solid after the settled one.
    after = _cell(ui_page, "r-0").locator(".after")
    assert _style(after, "border-left-style") == "solid"
    assert _style(after, "border-left-color") == _token(ui_page, "state-done")
    assert _box(after)["height"] > 10
    assert _style(_cell(ui_page, "r-1").locator(".after"), "border-left-style") == "dashed"
    expect(_cell(ui_page, "r-2").locator(".after")).to_be_hidden()
    ui_page.get_by_role("button", name="docket").click()
    assert _marks(ui_page) == [["r", {"key": "docket"}, True, True]]


# The four colour sets, as the theme and mode that show each.
SETS = [("plain", "light", "plain-day"), ("plain", "dark", "plain-night"),
        ("midnight-neon", "light", "calm-workbench"), ("midnight-neon", "dark", "midnight-neon")]
# Each state colour's hue, from and to in degrees.
HUES = {"state-done": (90, 170), "state-yours": (30, 55), "state-failed": (345, 15)}


@pytest.mark.parametrize(("theme", "mode", "colour_set"), SETS)
def test_done_yours_and_failed_markers_take_their_state_colour_in_each_set(ui_page, theme, mode, colour_set):
    _place(ui_page, [("r", {}, [
        ({"state": "done", "settled": "", "word": "v8"}, None),
        ({"state": "yours", "count": "3"}, None),
        ({"state": "failed", "word": "red"}, None),
    ])])
    ui_page.evaluate("([theme, mode]) => { document.documentElement.dataset.theme = mode;"
                     " document.documentElement.dataset.themeName = theme; }", [theme, mode])
    text = _token(ui_page, "text")
    assert text == _rgb(TOKENS["text"]["$extensions"]["moxi"]["sets"][colour_set])
    for i, (state, token) in enumerate([("done", "state-done"), ("yours", "state-yours"),
                                        ("failed", "state-failed")]):
        want = _rgb(TOKENS[token]["$extensions"]["moxi"]["sets"][colour_set])
        assert _token(ui_page, token) == want, token
        shape = _cell(ui_page, f"r-{i}").locator(f".p-{state}")
        fill = _style(shape, "fill")
        assert fill == want, (state, fill, want)
        assert fill != text, state
        low, high = HUES[token]
        hue = _hue(fill)
        assert (low <= hue <= high) if low <= high else (hue >= low or hue <= high), (state, hue)
    cell = _cell(ui_page, "r-0")
    done = _rgb(TOKENS["state-done"]["$extensions"]["moxi"]["sets"][colour_set])
    assert _style(cell.locator(".word"), "color") == done
    assert _style(cell.locator(".after"), "border-top-color") == done
    assert _style(_cell(ui_page, "r-1").locator(".count"), "color") == _rgb(
        TOKENS["state-yours"]["$extensions"]["moxi"]["sets"][colour_set])
    assert _style(_cell(ui_page, "r-2").locator(".word"), "color") == _rgb(
        TOKENS["state-failed"]["$extensions"]["moxi"]["sets"][colour_set])


def test_the_other_states_stay_ink_and_grey(ui_page):
    _place(ui_page, [("r", {}, [({"state": state}, None) for state in ("none", "owed", "waiting", "todo", "child")])])
    greys = {_token(ui_page, name) for name in ("text", "text-dim", "text-faint", "border-strong", "bg", "bg-raised")}
    for i, state in enumerate(("none", "owed", "waiting", "todo", "child")):
        for part in _cell(ui_page, f"r-{i}").locator("svg > *").all():
            for prop in ("fill", "stroke"):
                value = _style(part, prop)
                assert value == "none" or value in greys, (state, prop, value)


def _motion(page, mark_id: str) -> dict:
    """What a mark draws for its motion: the cell's classes, and the ring's and the pause
    sign's parts as they are drawn."""
    return _cell(page, mark_id).evaluate("""(cell) => {
      const style = (node) => node === null ? null : getComputedStyle(node);
      const ring = cell.querySelector(".p-moving, .p-stalled");
      const look = style(ring);
      return {
        classes: [...cell.classList].filter((name) => name === "moving" || name === "stalled"),
        ring: ring === null ? null : ring.getAttribute("class"),
        stroke: look?.stroke ?? null,
        dashes: look?.strokeDasharray ?? null,
        animation: look?.animationName ?? null,
        pause: cell.querySelectorAll(".p-pause").length,
      };
    }""")


def test_a_moving_mark_draws_a_pulsing_ring_and_a_stalled_one_a_still_dashed_ring_and_a_pause(ui_page):
    _place(ui_page, [("r", {}, [
        ({"state": "done", "settled": ""}, None),
        ({"state": "owed", "here": "", "moving": "", "word": "14m", "label": "check: owed"}, None),
        ({"state": "owed", "stalled": ""}, None),
        ({"state": "owed", "moving": "", "stalled": ""}, None),
        ({"wide": "", "state": "owed", "moving": ""}, [["span", "B1"]]),
        ({"moving": "", "stalled": ""}, None),
    ])])
    live, warn = _token(ui_page, "live"), _token(ui_page, "warn")
    moving = _motion(ui_page, "r-1")
    assert moving == {"classes": ["moving"], "ring": "p-moving", "stroke": live, "dashes": "none",
                      "animation": "moxi-rail-pulse", "pause": 0}
    stalled = _motion(ui_page, "r-2")
    assert stalled["classes"] == ["stalled"] and stalled["ring"] == "p-stalled" and stalled["stroke"] == warn
    assert stalled["dashes"] != "none" and stalled["animation"] == "none" and stalled["pause"] == 2
    for part in _cell(ui_page, "r-2").locator(".p-pause").all():
        assert _style(part, "fill") == warn
    # A mark said to be both is drawn stalled.
    assert _motion(ui_page, "r-3")["ring"] == "p-stalled"
    # The name ends with the motion, after the label or the state words.
    expect(ui_page.get_by_role("button", name="check: owed, moving", exact=True)).to_be_visible()
    expect(ui_page.get_by_role("button", name="owed by an agent, stalled", exact=True)).to_have_count(2)
    # A wide mark and a mark with no state draw no marker, so no ring.
    for i in (4, 5):
        assert _motion(ui_page, f"r-{i}") == {"classes": [], "ring": None, "stroke": None, "dashes": None,
                                              "animation": None, "pause": 0}
    # The ring stays clear of the `here` sign over it and passes under the word, which
    # keeps the marker's background; the pause sign stays clear of the sign and the count.
    ring = _box(_cell(ui_page, "r-1").locator(".p-moving"))
    here = _box(_cell(ui_page, "r-1").locator(".here"))
    assert ring["y"] >= here["y"] + here["height"]
    assert _style(_cell(ui_page, "r-1").locator(".word"), "background-color") == _token(ui_page, "bg")
    ui_page.locator("#r-2").evaluate("(node) => { node.setAttribute('here', ''); node.setAttribute('count', '21'); }")
    pause = _cell(ui_page, "r-2").locator(".p-pause")
    for part in (".here", ".count"):
        other = _box(_cell(ui_page, "r-2").locator(part))
        for bar in (_box(pause.nth(0)), _box(pause.nth(1))):
            assert bar["x"] + bar["width"] <= other["x"] or bar["y"] >= other["y"] + other["height"], part
    # Taking the flag away takes the ring away; a changed flag is drawn again.
    ui_page.locator("#r-1").evaluate("(node) => node.removeAttribute('moving')")
    expect(_cell(ui_page, "r-1").locator(".p-moving")).to_have_count(0)
    expect(ui_page.get_by_role("button", name="check: owed", exact=True)).to_be_visible()
    ui_page.locator("#r-1").evaluate("(node) => node.setAttribute('stalled', '')")
    expect(_cell(ui_page, "r-1").locator(".p-stalled")).to_have_count(1)
    expect(ui_page.get_by_role("button", name="check: owed, stalled", exact=True)).to_be_visible()


def test_a_small_and_a_vertical_rail_draw_the_same_rings_and_name_them(ui_page):
    marks = [({"state": "done", "settled": ""}, None),
             ({"state": "owed", "moving": "", "label": "check"}, None),
             ({"state": "waiting", "stalled": "", "label": "verify"}, None)]
    _place(ui_page, [("s", {"size": "small"}, marks), ("v", {"vertical": ""}, marks)])
    for rail in ("s", "v"):
        assert _motion(ui_page, f"{rail}-1")["ring"] == "p-moving"
        assert _motion(ui_page, f"{rail}-1")["animation"] == "moxi-rail-pulse"
        assert _motion(ui_page, f"{rail}-2")["ring"] == "p-stalled"
        assert _motion(ui_page, f"{rail}-2")["pause"] == 2
    expect(ui_page.locator("#s").get_by_role("img", name="check, moving", exact=True)).to_have_count(1)
    expect(ui_page.locator("#v").get_by_role("button", name="verify, stalled", exact=True)).to_have_count(1)
    # Each marker's hover title is its name, on a small rail's pictures too.
    for rail in ("s", "v"):
        expect(_cell(ui_page, f"{rail}-1").locator(".mk")).to_have_attribute("title", "check, moving")
        expect(_cell(ui_page, f"{rail}-0").locator(".mk")).to_have_attribute("title", "done")
    # The small rail keeps its size: the ring is drawn past the marker, not beside it.
    assert _box(ui_page.locator("#s"))["width"] == 11 * 3 + 7 * 2


def test_with_reduced_motion_the_moving_ring_is_still_and_solid_and_the_stalled_one_dashed(ui_page):
    ui_page.emulate_media(reduced_motion="reduce")
    _place(ui_page, [("r", {}, [({"state": "owed", "moving": ""}, None), ({"state": "owed", "stalled": ""}, None)])])
    moving, stalled = _motion(ui_page, "r-0"), _motion(ui_page, "r-1")
    assert moving["animation"] == "none" and moving["dashes"] == "none"
    assert _style(_cell(ui_page, "r-0").locator(".p-moving"), "opacity") == "1"
    assert stalled["animation"] == "none" and stalled["dashes"] != "none" and stalled["pause"] == 2


@pytest.mark.parametrize(("theme", "mode", "colour_set"), SETS)
def test_the_moving_and_stalled_rings_take_the_live_and_warn_colours_in_each_set(ui_page, theme, mode, colour_set):
    _place(ui_page, [("r", {}, [({"state": "owed", "moving": ""}, None), ({"state": "owed", "stalled": ""}, None)])])
    ui_page.evaluate("([theme, mode]) => { document.documentElement.dataset.theme = mode;"
                     " document.documentElement.dataset.themeName = theme; }", [theme, mode])
    for i, token in enumerate(("live", "warn")):
        want = _rgb(TOKENS[token]["$extensions"]["moxi"]["sets"][colour_set])
        assert _motion(ui_page, f"r-{i}")["stroke"] == want, (token, colour_set)


def test_at_phone_width_a_vertical_rail_draws_its_rings_inside_the_screen(ui_page):
    ui_page.set_viewport_size({"width": 390, "height": 800})
    _place(ui_page, [("v", {"vertical": ""}, [
        ({"state": "done", "settled": "", "label": "build"}, None),
        ({"state": "owed", "here": "", "moving": "", "label": "check", "word": "14m"}, None),
        ({"state": "owed", "stalled": "", "label": "verify"}, None),
    ])])
    for i, ring in ((1, ".p-moving"), (2, ".p-stalled")):
        box = _box(_cell(ui_page, f"v-{i}").locator(ring))
        assert box["x"] >= 0 and box["x"] + box["width"] <= 390, (i, box)
    pause = _box(_cell(ui_page, "v-2").locator(".p-pause").first)
    assert pause["x"] >= 0
    assert ui_page.evaluate("() => document.documentElement.scrollWidth") <= 390
