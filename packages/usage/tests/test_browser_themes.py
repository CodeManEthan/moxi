"""Usage's page in both themes' day and night sets, on every tab, through a real shell over
seeded stores: every colour the page shows is one of the theme's tokens, so it writes no
colour of its own and follows the set chosen; and the accent marks only what a click or
key acts on (a button, a link, a field, the selected tab, a switch's segment).

A set is chosen as the shell chooses it, by `data-theme` (`light` or `dark`) and
`data-theme-name` on the document's root. The tokens' values are read from the shell's
own theme in that set, so the test holds whatever values the theme gives them. The
stores are seeded as `test_browser_phone.py` seeds them.
"""

from __future__ import annotations

import sys

import pytest
from playwright.sync_api import expect

from test_browser_phone import FIRST, SECOND, open_tab, seed_shell

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

#: The four colour sets, as the theme and the mode that show each.
SETS = {"plain-day": ("plain", "light"), "plain-night": ("plain", "dark"),
        "calm-workbench": ("midnight-neon", "light"), "midnight-neon": ("midnight-neon", "dark")}

#: Each tab, by its name, as its address and the `data-tab` its view takes.
TABS = {
    "overview": ("", "overview"),
    "windows": ("windows", "windows"),
    "sessions": ("sessions", "sessions"),
    "projects": ("projects", "projects"),
    "prices": ("prices", "prices"),
    "session": (f"sessions/claude/{FIRST}", f"session:claude/{FIRST}"),
    "compare": (f"compare/claude/{FIRST}/claude/{SECOND}", "compare"),
}

#: The colours the page shows, element by element through every shadow root under it,
#: pseudo-elements with their element, and what each is: a token's value or a stray, and
#: whether a colour that is the accent sits on something a click or key acts on.
_JS_COLOURS = """async () => {
  await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  function* tree(root) {
    for (const node of root.querySelectorAll("*")) {
      yield node;
      if (node.shadowRoot) yield* tree(node.shadowRoot);
    }
  }
  function* walk(element) {
    yield element;
    if (element.shadowRoot) yield* tree(element.shadowRoot);
    yield* tree(element);
  }
  const page = document.querySelector("#moxi-panel > moxi-usage-page");
  // The theme's tokens, each resolved in the set shown, from the rules on the root.
  const names = new Set();
  for (const sheet of document.styleSheets) {
    let rules;
    try { rules = sheet.cssRules; } catch { continue; }
    for (const rule of rules) {
      if (!(rule instanceof CSSStyleRule) || !rule.selectorText.startsWith(":root")) continue;
      for (const property of rule.style) if (property.startsWith("--moxi-")) names.add(property);
    }
  }
  const box = document.createElement("div");
  box.style.color = "rgb(1, 2, 3)";
  const probe = document.createElement("span");
  box.append(probe);
  document.getElementById("moxi-panel").append(box);
  const tokens = new Map();
  for (const name of names) {
    probe.style.color = `var(${name})`;
    const value = getComputedStyle(probe).color;
    if (value !== "rgb(1, 2, 3)" && !tokens.has(value)) tokens.set(value, name);
  }
  const accents = new Set();
  for (const name of ["--moxi-accent", "--moxi-accent-soft"]) {
    probe.style.color = `var(${name})`;
    accents.add(getComputedStyle(probe).color);
  }
  box.remove();
  const ACTS = "a[href], button, input, select, textarea, summary, moxi-ui-tab, moxi-ui-segment, "
    + "[role=button], [role=link], [role=tab], [role=radio], [role=checkbox], [role=switch], [role=menuitem], "
    + "[role=option]";
  const up = (node) => {
    if (node.assignedSlot) return node.assignedSlot;
    if (node.parentElement) return node.parentElement;
    const root = node.getRootNode();
    return root instanceof ShadowRoot ? root.host : null;
  };
  const isAct = (node) => {
    for (let at = node; at; at = up(at)) if (at.matches(ACTS)) return true;
    return false;
  };
  const name = (node) => {
    let text = node.localName;
    if (typeof node.className === "string" && node.className.trim())
      text += "." + node.className.trim().split(/\\s+/).join(".");
    for (const key of ["part", "act", "col", "limit"]) if (node.dataset?.[key]) text += `[data-${key}=${node.dataset[key]}]`;
    const root = node.getRootNode();
    return root instanceof ShadowRoot && root.host !== page ? `${name(root.host)} > ${text}` : text;
  };
  const SHAPES = new Set(["rect", "circle", "ellipse", "line", "polyline", "polygon", "path", "text", "tspan"]);
  const FIELDS = new Set(["input", "select", "textarea", "button"]);
  const SIDES = ["top", "right", "bottom", "left"];
  const shown = (node, style, pseudo) => {
    const found = [];
    const add = (property) => found.push([property, style.getPropertyValue(property)]);
    if (style.backgroundColor !== "rgba(0, 0, 0, 0)") add("background-color");
    for (const side of SIDES) {
      if (parseFloat(style.getPropertyValue(`border-${side}-width`)) > 0
          && style.getPropertyValue(`border-${side}-style`) !== "none") add(`border-${side}-color`);
    }
    if (style.outlineStyle !== "none" && parseFloat(style.outlineWidth) > 0) add("outline-color");
    if (style.boxShadow !== "none") {
      for (const colour of style.boxShadow.match(/rgba?\\([^)]*\\)/g) ?? []) found.push(["box-shadow", colour]);
    }
    if (node instanceof SVGElement) {
      // A line has no inside to fill, and what is defined in defs shows only where used.
      if (SHAPES.has(node.localName) && !pseudo && !node.closest("defs, pattern, clipPath, mask, symbol, marker")) {
        for (const property of node.localName === "line" ? ["stroke"] : ["fill", "stroke"]) {
          const value = style.getPropertyValue(property);
          if (value !== "none" && !value.startsWith("url(")) add(property);
        }
      }
      return found;
    }
    const own = pseudo ? style.content !== "none" && /[^"' ]/.test(style.content.replace(/^"|"$/g, "").trim())
      : [...node.childNodes].some((child) => child.nodeType === Node.TEXT_NODE && child.textContent.trim() !== "");
    // A check box draws no text: it shows its accent colour instead.
    const check = !pseudo && node.localName === "input" && ["checkbox", "radio"].includes(node.type);
    if (check) add("accent-color");
    else if (own || (!pseudo && FIELDS.has(node.localName))) add("color");
    return found;
  };
  const strays = [];
  const offActs = [];
  let onActs = 0;
  for (const node of walk(page)) {
    if (node.checkVisibility && !node.checkVisibility({visibilityProperty: true})) continue;
    const looks = [[null, getComputedStyle(node)]];
    if (!(node instanceof SVGElement)) {
      for (const pseudo of ["::before", "::after"]) {
        const style = getComputedStyle(node, pseudo);
        if (style.content !== "none" && style.display !== "none") looks.push([pseudo, style]);
      }
    }
    for (const [pseudo, style] of looks) {
      for (const [property, value] of shown(node, style, pseudo)) {
        const where = `${name(node)}${pseudo ?? ""} ${property} ${value}`;
        if (value === "rgba(0, 0, 0, 0)") continue;
        if (property === "accent-color" && value === "auto") { strays.push(where); continue; }
        if (!tokens.has(value)) strays.push(where);
        else if (accents.has(value)) {
          if (isAct(node)) onActs += 1;
          else offActs.push(`${where} (${tokens.get(value)})`);
        }
      }
    }
  }
  return {strays: [...new Set(strays)].slice(0, 20), offActs: [...new Set(offActs)].slice(0, 20),
          onActs, tokens: tokens.size,
          set: [document.documentElement.dataset.themeName, document.documentElement.dataset.theme]};
}"""


@pytest.fixture(scope="module")
def seeded(ui_shells, ui_shell_options):
    """A shell of the module's own: two sessions indexed, and the plan readings stored."""
    shell = ui_shells(**ui_shell_options)
    seed_shell(shell)
    return shell


def show_set(page, colour_set: str) -> None:
    theme, mode = SETS[colour_set]
    page.evaluate("([theme, mode]) => { document.documentElement.dataset.theme = mode;"
                  " document.documentElement.dataset.themeName = theme; }", [theme, mode])


@pytest.mark.parametrize("tab", list(TABS))
def test_each_tab_shows_only_the_themes_colours_and_the_accent_only_on_acts(seeded, ui_contexts, tab):
    page = ui_contexts(seeded, viewport={"width": 1280, "height": 900}).pages[0]
    route, view = TABS[tab]
    panel = open_tab(page, route, view)
    expect(panel.locator("[data-part=status]")).to_be_visible()
    # The tab drawn once, then read in each set in turn.
    for colour_set in SETS:
        show_set(page, colour_set)
        seen = page.evaluate(_JS_COLOURS)
        where = f"{tab}, {colour_set}"
        assert seen["set"] == list(SETS[colour_set]), f"{where}: the set was not shown: {seen['set']}"
        assert seen["tokens"] > 10, f"{where}: the theme's tokens were not found: {seen}"
        assert not seen["strays"], f"{where}: colours that are no token of the set: " + "; ".join(seen["strays"])
        assert not seen["offActs"], (f"{where}: the accent on what no click or key acts on: "
                                     + "; ".join(seen["offActs"]))
        # The accent is on the page: at the least, the selected tab is marked with it.
        assert seen["onActs"] > 0, f"{where}: {seen}"
