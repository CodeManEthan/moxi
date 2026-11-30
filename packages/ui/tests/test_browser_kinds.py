"""The five kind colours in a browser: `--moxi-kind-1` to `--moxi-kind-5`, drawn as marks on
the shell's served theme in each colour set, are tokens.json's values, five apart, and none
of them the text, accent or a state colour.

The marks are put in the shell's panel by the test: the tokens are the theme's, so no
module's page is needed to draw them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytestmark = [pytest.mark.browser, pytest.mark.timeout(90, method="thread")]

TOKENS = json.loads((Path(__file__).resolve().parents[1] / "web" / "tokens.json").read_text())

KINDS = [f"kind-{n}" for n in range(1, 6)]
# The four colour sets, as the theme and mode that show each.
SETS = [("plain", "light", "plain-day"), ("plain", "dark", "plain-night"),
        ("midnight-neon", "light", "calm-workbench"), ("midnight-neon", "dark", "midnight-neon")]
OTHERS = ["text", "accent", "state-done", "state-yours", "state-failed"]

_JS_MARKS = """(kinds) => {
  const box = document.createElement("div");
  box.id = "kinds";
  for (const kind of kinds) {
    const mark = document.createElement("span");
    mark.id = kind;
    mark.title = kind;
    mark.style.cssText = `display: inline-block; width: 12px; height: 12px; margin: 4px;
                          background: var(--moxi-${kind}); border: 2px solid var(--moxi-${kind});`;
    box.append(mark);
  }
  document.getElementById("moxi-panel").replaceChildren(box);
}"""

_JS_TOKEN = """(name) => {
  const probe = document.createElement("span");
  probe.style.color = `var(--moxi-${name})`;
  document.body.append(probe);
  const colour = getComputedStyle(probe).color;
  probe.remove();
  return colour;
}"""


def _rgb(hex_value: str) -> str:
    return "rgb({}, {}, {})".format(*(int(hex_value[i:i + 2], 16) for i in (1, 3, 5)))


def _value(name: str, colour_set: str) -> str:
    return TOKENS[name]["$extensions"]["moxi"]["sets"][colour_set]


@pytest.mark.parametrize(("theme", "mode", "colour_set"), SETS)
def test_each_kind_mark_takes_its_own_colour_in_each_set(ui_page, theme, mode, colour_set):
    ui_page.evaluate(_JS_MARKS, KINDS)
    ui_page.evaluate("([theme, mode]) => { document.documentElement.dataset.theme = mode;"
                     " document.documentElement.dataset.themeName = theme; }", [theme, mode])
    drawn = [ui_page.locator(f"#{kind}").evaluate("node => getComputedStyle(node).backgroundColor")
             for kind in KINDS]
    assert drawn == [_rgb(_value(kind, colour_set)) for kind in KINDS]
    assert len({*drawn}) == 5
    others = {name: ui_page.evaluate(_JS_TOKEN, name) for name in OTHERS}
    assert others == {name: _rgb(_value(name, colour_set)) for name in OTHERS}
    assert not {*drawn} & {*others.values()}, (colour_set, drawn, others)
