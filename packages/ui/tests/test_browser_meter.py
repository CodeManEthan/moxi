"""`<moxi-ui-meter>` and `<moxi-ui-spark>` in a browser: the meter's used part, ticks, label
and tones, its name and value to assistive tech, and its size; the spark's line, its runs
and gaps, the dot on its last value, its scale, its name and its size. Every colour is the
theme's.

The parts are put in the shell's panel by the test: the elements are the client's, so no
module's page is needed to draw one."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

pytestmark = [pytest.mark.browser, pytest.mark.timeout(90, method="thread")]

_JS_PLACE = """(parts) => {
  const box = document.createElement("div");
  box.id = "box";
  for (const [tag, id, attrs, text] of parts) {
    const node = document.createElement(tag);
    node.id = id;
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    if (text) node.append(text);
    const line = document.createElement("div");
    line.append(node);
    box.append(line);
  }
  document.getElementById("moxi-panel").replaceChildren(box);
}"""


def _place(page, parts):
    """Puts each `(tag, id, attributes, text)` in the panel, one a line."""
    page.evaluate(_JS_PLACE, [list(part) for part in parts])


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


def test_a_meter_draws_its_used_part_and_tick_with_its_label_beside(ui_page):
    errors: list[str] = []
    ui_page.on("pageerror", lambda err: errors.append(str(err)))
    _place(ui_page, [("moxi-ui-meter", "m", {"value": "62", "tick": "70"}, "62% used")])
    meter = ui_page.get_by_role("meter", name="62% used")
    expect(meter).to_have_attribute("aria-valuenow", "62")
    expect(meter).to_have_attribute("aria-valuemin", "0")
    expect(meter).to_have_attribute("aria-valuemax", "100")
    host = ui_page.locator("#m")
    bar, fill, tick = (_box(host.locator(part)) for part in (".bar", ".fill", ".tick"))
    assert (bar["width"], bar["height"]) == (72, 6)
    assert fill["x"] == bar["x"]
    assert abs(fill["width"] - 72 * 0.62) < 0.5
    assert abs(tick["x"] + tick["width"] / 2 - (bar["x"] + 72 * 0.7)) < 0.5
    assert tick["height"] > bar["height"]
    # The label is drawn after the bar, on its line.
    text = _box(host.locator(".text"))
    assert text["x"] > bar["x"] + bar["width"]
    assert abs((text["y"] + text["height"] / 2) - (bar["y"] + bar["height"] / 2)) < 2
    expect(host).to_contain_text("62% used")
    # The theme's colours: ground, used part, tick.
    assert _style(host.locator(".bar"), "background-color") == _token(ui_page, "border")
    assert _style(host.locator(".fill"), "background-color") == _token(ui_page, "text-dim")
    assert _style(host.locator(".tick"), "background-color") == _token(ui_page, "text")
    assert errors == []


def test_a_meter_follows_its_attributes_label_max_and_tone(ui_page):
    _place(ui_page, [("moxi-ui-meter", "m", {"value": "3", "max": "4", "label": "Context, 3 of 4 used"}, "3 / 4"),
                     ("moxi-ui-meter", "bare", {}, None)])
    host = ui_page.locator("#m")
    meter = ui_page.get_by_role("meter", name="Context, 3 of 4 used")
    expect(meter).to_have_attribute("aria-valuemax", "4")
    expect(meter).to_have_attribute("aria-valuenow", "3")
    assert abs(_box(host.locator(".fill"))["width"] - 54) < 0.5
    expect(host.locator(".tick")).to_be_hidden()
    for tone, token in (("warn", "warn"), ("error", "error"), ("faint", "text-faint")):
        host.evaluate("(node, tone) => node.setAttribute('tone', tone)", tone)
        assert _style(host.locator(".fill"), "background-color") == _token(ui_page, token), tone
    host.evaluate("(node) => { node.setAttribute('value', '9'); node.setAttribute('tick', '1');"
                  " node.style.setProperty('--moxi-meter-width', '100px'); }")
    assert _box(host.locator(".fill"))["width"] == 100
    expect(host.locator(".tick")).to_be_visible()
    # Without a label the text names it, and a new text renames it.
    host.evaluate("(node) => { node.removeAttribute('label'); node.textContent = 'all of it'; }")
    expect(ui_page.get_by_role("meter", name="all of it")).to_have_attribute("aria-valuenow", "4")
    # A meter with no value is an empty bar with no value to report, and no label is drawn.
    bare = ui_page.locator("#bare")
    assert _box(bare.locator(".fill"))["width"] == 0
    assert not bare.locator(".bar").evaluate("(node) => node.hasAttribute('aria-valuenow')")
    expect(bare.locator(".text")).to_be_hidden()


def test_a_meter_draws_a_tick_for_each_number_of_its_tick(ui_page):
    _place(ui_page, [("moxi-ui-meter", "m", {"value": "400", "max": "1000",
                                             "tick": "116 220 279"}, None)])
    host = ui_page.locator("#m")
    ticks = host.locator(".tick")
    expect(ticks).to_have_count(3)
    bar = _box(host.locator(".bar"))
    for i, at in enumerate((0.116, 0.22, 0.279)):
        tick = _box(ticks.nth(i))
        assert abs(tick["x"] + tick["width"] / 2 - (bar["x"] + 72 * at)) < 0.5, at
        assert _style(ticks.nth(i), "background-color") == _token(ui_page, "text")
    # Fewer numbers take ticks away, and none leaves the bar bare.
    host.evaluate("(node) => node.setAttribute('tick', '500')")
    expect(ticks).to_have_count(1)
    host.evaluate("(node) => node.removeAttribute('tick')")
    expect(ticks).to_have_count(0)


def _dot(page, host_id: str, cls: str = ".dot:not(.lone)") -> dict:
    return _box(page.locator(f"#{host_id}").locator(cls))


def test_a_spark_draws_its_values_from_left_to_right_with_a_dot_on_the_last(ui_page):
    _place(ui_page, [("moxi-ui-spark", "s", {"values": "4, 9, 2, 6", "label": "Cost, last 4 windows"}, None)])
    spark = ui_page.get_by_role("img", name="Cost, last 4 windows")
    expect(spark).to_be_visible()
    host = ui_page.locator("#s")
    whole = _box(host)
    assert (whole["width"], whole["height"]) == (70, 18)
    expect(host.locator("polyline")).to_have_count(1)
    points = host.locator("polyline").get_attribute("points").split(" ")
    assert len(points) == 4
    # The last value's dot sits at the right of the drawing box, its height on the scale.
    area = _box(host.locator(".sp"))
    dot = _dot(ui_page, "s")
    centre = (dot["x"] + dot["width"] / 2, dot["y"] + dot["height"] / 2)
    assert abs(centre[0] - (area["x"] + area["width"])) < 0.5
    assert abs(centre[1] - (area["y"] + area["height"] * (1 - 4 / 7))) < 0.5
    assert dot["width"] == dot["height"] == 5
    assert _style(host.locator("polyline"), "stroke") == _token(ui_page, "text-dim")
    assert _style(host.locator(".dot"), "background-color") == _token(ui_page, "text")
    # It follows its attributes, and its size follows its properties.
    host.evaluate("(node) => { node.setAttribute('values', '1 2'); node.setAttribute('min', '0');"
                  " node.setAttribute('max', '4'); node.style.setProperty('--moxi-spark-width', '120px'); }")
    assert _box(host)["width"] == 120
    area = _box(host.locator(".sp"))
    dot = _dot(ui_page, "s")
    assert abs(dot["y"] + 2.5 - (area["y"] + area["height"] / 2)) < 0.5
    assert dot["width"] == dot["height"] == 5


def test_a_gap_breaks_the_line_and_a_spark_with_no_label_is_hidden_from_assistive_tech(ui_page):
    _place(ui_page, [("moxi-ui-spark", "s", {"values": "1 3 - 2 - 5 4"}, None),
                     ("moxi-ui-spark", "none", {"values": "- -"}, None)])
    host = ui_page.locator("#s")
    expect(host.locator("polyline")).to_have_count(2)
    expect(host.locator(".dot.lone")).to_have_count(1)
    expect(host.locator(".dot:not(.lone)")).to_have_count(1)
    expect(ui_page.locator("#box").get_by_role("img")).to_have_count(0)
    expect(ui_page.locator("#none").locator(".dot")).to_have_count(0)
    expect(ui_page.locator("#none").locator("polyline")).to_have_count(0)
    host.evaluate("(node) => node.setAttribute('label', 'Output by day')")
    expect(ui_page.get_by_role("img", name="Output by day")).to_be_visible()
