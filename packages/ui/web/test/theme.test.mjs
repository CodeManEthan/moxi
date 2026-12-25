import assert from "node:assert/strict";
import * as fs from "node:fs";
import test from "node:test";

import { defaultTheme, manifest, namesAnotherFile, themeCss, themes } from "../gen.mjs";

const tokens = JSON.parse(fs.readFileSync(new URL("../tokens.json", import.meta.url), "utf8"));

const PAPER = { paper: { mode: "light" }, night: { mode: "dark" } };
const ONE = { one: { light: "paper", dark: "night" } };

/** A tokens.json with the given tokens, sets and themes: by default one theme of two sets. */
function file(more, $sets = PAPER, $themes = ONE) {
  return { $themes, $sets, ...more };
}

const colour = (values) => ({ $type: "color", $extensions: { moxi: { sets: values } } });

/** The `--moxi-` properties of one block of `css`, as [name, value] pairs in order. */
function properties(css, selector) {
  const start = css.indexOf(`${selector} {\n`);
  assert.notEqual(start, -1, selector);
  const block = css.slice(start, css.indexOf("\n}", start));
  return [...block.matchAll(/^ {2}--moxi-([a-z0-9-]+): (.*);$/gm)].map(([, name, value]) => [name, value]);
}

test("the themes: plain is the default, and midnight-neon keeps calm-workbench and midnight-neon", () => {
  assert.deepEqual(Object.entries(themes(tokens)), [
    ["plain", { light: "plain-day", dark: "plain-night" }],
    ["midnight-neon", { light: "calm-workbench", dark: "midnight-neon" }],
  ]);
  assert.deepEqual(defaultTheme(tokens), { name: "plain", light: "plain-day", dark: "plain-night" });
  assert.deepEqual(Object.keys(tokens.$sets), ["plain-day", "plain-night", "calm-workbench", "midnight-neon"]);
});

test("every token is a --moxi- property on :root, each colour the default theme's light and dark values", () => {
  const css = themeCss(tokens);
  const names = properties(css, ":root");
  assert.equal(names.length, 66);
  assert.deepEqual(names.map(([name]) => name), Object.keys(tokens).filter((name) => !name.startsWith("$")));
  const colours = names.filter(([, value]) => value.startsWith("light-dark("));
  assert.equal(colours.length, 44);
  for (const [name, value] of colours) {
    const values = tokens[name].$extensions.moxi.sets;
    assert.equal(value, `light-dark(${values["plain-day"]}, ${values["plain-night"]})`, name);
  }
  assert.equal(css.match(/^:root \{$/gm).length, 1);
  assert.match(css, /:root \{\n {2}color-scheme: light dark;/);
  assert.match(css, /:root\[data-theme="light"\] \{ color-scheme: light; \}/);
  assert.match(css, /:root\[data-theme="dark"\] \{ color-scheme: dark; \}/);
});

test("each other theme has one block of its colours, after :root, where the root names it", () => {
  const css = themeCss(tokens);
  assert.equal(css.match(/^:root\[data-theme-name="[^"]*"\] \{$/gm).length, 1);
  assert.ok(css.indexOf(':root[data-theme-name="midnight-neon"] {') > css.indexOf(":root {"));
  assert.doesNotMatch(css, /data-theme-name="plain"/);
  const block = properties(css, ':root[data-theme-name="midnight-neon"]');
  assert.equal(block.length, 44);
  assert.deepEqual(block.map(([name]) => name),
                   Object.keys(tokens).filter((name) => tokens[name].$type === "color"));
  for (const [name, value] of block) {
    const values = tokens[name].$extensions.moxi.sets;
    assert.equal(value, `light-dark(${values["calm-workbench"]}, ${values["midnight-neon"]})`, name);
  }
});

test("the header names every theme and its sets, the default first", () => {
  const css = themeCss(tokens);
  const header = css.slice(0, css.indexOf("*/"));
  assert.match(header, /The default theme, plain: light plain-day, dark plain-night\./);
  assert.match(header, /\n {3}midnight-neon: light calm-workbench, dark midnight-neon\. $/);
});

test("midnight-neon lost nothing: every colour it had but the chart series keeps its two values", () => {
  const before = {
    bg: ["#f6f4f1", "#0a0918"], "bg-sunken": ["#efece7", "#0f0d22"], "bg-raised": ["#fffefd", "#141228"],
    "bg-hover": ["#f1eee9", "#1b1836"], track: ["#e4dfd7", "#2a2650"], "border-strong": ["#847c70", "#7369a3"],
    text: ["#1e1a22", "#eeeaf8"], "text-dim": ["#4f4856", "#aca5cb"], "text-faint": ["#686170", "#8f88b4"],
    accent: ["#5a3ccf", "#a78bfa"], "accent-soft": ["#efebfc", "#211a44"], error: ["#a63a26", "#ff7461"],
    "error-soft": ["#fcede9", "#2b1424"], warn: ["#94520f", "#ff9f45"], "warn-soft": ["#fcf0e3", "#2a1b14"],
    ok: ["#2a7049", "#5ee6b5"], live: ["#5a3ccf", "#a78bfa"], "live-soft": ["#efebfc", "#221d43"],
    launching: ["#b3307a", "#ff4f9a"], "launching-soft": ["#fbebf4", "#2e1530"],
    selected: ["#4529a8", "#d66bff"], "selected-soft": ["#efebfc", "#2a1747"],
    attention: ["#7d5c09", "#ffd25e"], "attention-soft": ["#fbf3dc", "#1f1a14"],
    "add-soft": ["#e6f4ea", "#13261f"], "del-soft": ["#fbe9e6", "#2b1424"],
  };
  assert.equal(Object.keys(before).length, 26);
  for (const [name, [light, dark]] of Object.entries(before)) {
    const values = tokens[name].$extensions.moxi.sets;
    assert.deepEqual([values["calm-workbench"], values["midnight-neon"]], [light, dark], name);
  }
});

test("the two added tokens: text on the accent, and danger, which is midnight-neon's error there", () => {
  const sets = (name) => tokens[name].$extensions.moxi.sets;
  assert.deepEqual(sets("on-accent"), { "plain-day": "#ffffff", "plain-night": "#10131c",
                                        "calm-workbench": "#ffffff", "midnight-neon": "#0a0918" });
  assert.deepEqual(sets("danger"), { "plain-day": "#b03c06", "plain-night": "#ff9e6b",
                                     "calm-workbench": sets("error")["calm-workbench"],
                                     "midnight-neon": sets("error")["midnight-neon"] });
});

test("plain is one text colour, one accent and greys besides the state, kind and chart colours", () => {
  const sets = (name) => tokens[name].$extensions.moxi.sets;
  for (const set of ["plain-day", "plain-night"]) {
    for (const name of ["error", "warn", "ok", "live", "launching", "selected", "attention"]) {
      assert.equal(sets(name)[set], sets("text")[set], `${name} in ${set}`);
    }
    const grey = (hex) => {
      const [r, g, b] = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
      return Math.max(r, g, b) - Math.min(r, g, b) <= 4;
    };
    for (const name of Object.keys(tokens)) {
      if (tokens[name].$type !== "color" || ["accent", "accent-soft", "on-accent", "danger"].includes(name)) continue;
      if (name.startsWith("state-") || name.startsWith("kind-") || name.startsWith("series-")) continue;
      assert.ok(grey(sets(name)[set]), `${name} in ${set} is a grey`);
    }
  }
});

/** The hue of `#rrggbb` in degrees, 0 to 360. */
function hue(hex) {
  const [r, g, b] = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16) / 255);
  const max = Math.max(r, g, b);
  const span = max - Math.min(r, g, b);
  if (span === 0) return 0;
  const h = max === r ? ((g - b) / span) % 6 : max === g ? (b - r) / span + 2 : (r - g) / span + 4;
  return (h * 60 + 360) % 360;
}

/** Each state token, with the hues its colour must fall in, as [from, to] degrees. */
const STATE_HUES = {
  "state-done": [90, 170],
  "state-yours": [30, 55],
  "state-yours-soft": [30, 55],
  "state-failed": [345, 15],
};

test("the hue reading", () => {
  assert.equal(hue("#ff0000"), 0);
  assert.equal(hue("#00ff00"), 120);
  assert.equal(hue("#0000ff"), 240);
  assert.equal(Math.round(hue("#2a7049")), 147);
  assert.equal(Math.round(hue("#b3261e")), 3);
});

test("each state colour is a token of its own, green, amber or red in every set, plain included", () => {
  const names = Object.keys(tokens).filter((name) => name.startsWith("state-"));
  assert.deepEqual(names, Object.keys(STATE_HUES));
  for (const [name, [from, to]] of Object.entries(STATE_HUES)) {
    assert.equal(tokens[name].$type, "color", name);
    for (const set of Object.keys(tokens.$sets)) {
      const value = tokens[name].$extensions.moxi.sets[set];
      const h = hue(value);
      const inside = from <= to ? h >= from && h <= to : h >= from || h <= to;
      assert.ok(inside, `${name} in ${set} is ${value}, hue ${h.toFixed(0)}, not within ${from} to ${to}`);
      assert.notEqual(value, tokens.text.$extensions.moxi.sets[set], `${name} in ${set} is not the text colour`);
    }
  }
});

test("in midnight-neon's two sets the state colours are those sets' ok, attention and error", () => {
  const sets = (name) => tokens[name].$extensions.moxi.sets;
  for (const set of ["calm-workbench", "midnight-neon"]) {
    assert.equal(sets("state-done")[set], sets("ok")[set], set);
    assert.equal(sets("state-yours")[set], sets("attention")[set], set);
    assert.equal(sets("state-yours-soft")[set], sets("attention-soft")[set], set);
    assert.equal(sets("state-failed")[set], sets("error")[set], set);
  }
});

test("the plain sets say where the state colours show, that the chart colours are cool, and every other state in words", () => {
  for (const set of ["plain-day", "plain-night"]) {
    assert.match(tokens.$sets[set].$description, /one blue brand accent; green, amber and red for a step's state tokens and, on other pages, for status marks and failure notices only/, set);
    assert.match(tokens.$sets[set].$description, /six cool chart colours, none of them green, amber or red/, set);
    assert.match(tokens.$sets[set].$description, /every other state told in words/, set);
  }
});

/** The six chart series, the same in each light set and in each dark set: blues, violets and a pink. */
const SERIES = {
  light: ["#0b8bc0", "#6f18b7", "#d92d8e", "#6d65fe", "#08a2af", "#0045c7"],
  dark: ["#0481b3", "#b57cff", "#ce1f85", "#665bf3", "#0698a4", "#246bf6"],
};

test("every set draws its charts in the six cool series of its mode", () => {
  for (const [set, { mode }] of Object.entries(tokens.$sets)) {
    const drawn = [1, 2, 3, 4, 5, 6].map((at) => tokens[`series-${at}`].$extensions.moxi.sets[set]);
    assert.deepEqual(drawn, SERIES[mode], set);
  }
});

test("no chart series is green, amber, orange or red in any set", () => {
  for (const set of Object.keys(tokens.$sets)) {
    for (const at of [1, 2, 3, 4, 5, 6]) {
      const value = tokens[`series-${at}`].$extensions.moxi.sets[set];
      const h = hue(value);
      assert.ok(h >= 180 && h <= 330, `series-${at} in ${set} is ${value}, hue ${h.toFixed(0)}, outside 180 to 330`);
    }
  }
});

/** The sizes the kit adds, each a dimension on :root and in no theme's block. */
const SIZES = {
  "font-size-xs": "12px", "font-size-lg": "17px", "font-size-xl": "24px", "font-size-figure": "30px",
  "space-1": "4px", "space-2": "8px", "space-3": "12px", "space-4": "16px", "space-5": "24px", "space-6": "32px",
  "space-7": "48px", "page-width": "1200px", "control-height": "32px", "row-height": "40px", "strip-width": "44px",
};

test("the kit's sizes are dimensions on :root, the same in every theme", () => {
  const css = themeCss(tokens);
  const root = new Map(properties(css, ":root"));
  const other = new Map(properties(css, ':root[data-theme-name="midnight-neon"]'));
  for (const [name, size] of Object.entries(SIZES)) {
    assert.equal(tokens[name].$type, "dimension", name);
    assert.equal(root.get(name), size, name);
    assert.equal(other.has(name), false, name);
  }
  assert.equal(root.get("gap"), "12px");
});

/** `#rrggbb` in OKLab, as [L, a, b]: a distance of 0.02 is about the least an eye tells apart. */
function oklab(hex) {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const c = parseInt(hex.slice(at, at + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
          1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
          0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
}

const distance = (x, y) => Math.hypot(...oklab(x).map((v, i) => v - oklab(y)[i]));
const chroma = (hex) => Math.hypot(oklab(hex)[1], oklab(hex)[2]);
const KINDS = ["kind-1", "kind-2", "kind-3", "kind-4", "kind-5"];

test("the OKLab reading", () => {
  assert.ok(Math.abs(oklab("#ffffff")[0] - 1) < 1e-6);
  assert.ok(chroma("#777777") < 1e-6);
  assert.ok(Math.abs(chroma("#ff0000") - 0.2577) < 0.001);
  assert.ok(Math.abs(distance("#000000", "#ffffff") - 1) < 1e-6);
});

test("five kind colours, one after another, each a colour in every set", () => {
  const names = Object.keys(tokens).filter((name) => name.startsWith("kind-"));
  assert.deepEqual(names, KINDS);
  const at = Object.keys(tokens).indexOf("kind-1");
  assert.deepEqual(Object.keys(tokens).slice(at, at + 5), KINDS);
  for (const name of KINDS) assert.equal(tokens[name].$type, "color", name);
});

test("each kind colour is muted in every set: a colour, not a grey, and no brighter than 0.11 chroma", () => {
  for (const set of Object.keys(tokens.$sets)) {
    for (const name of KINDS) {
      const value = tokens[name].$extensions.moxi.sets[set];
      const c = chroma(value);
      assert.ok(c >= 0.05 && c <= 0.11, `${name} in ${set} is ${value}, chroma ${c.toFixed(3)}`);
    }
  }
});

test("in every set the kinds are told apart from each other, the state colours, the text and the accent", () => {
  for (const set of Object.keys(tokens.$sets)) {
    const value = (name) => tokens[name].$extensions.moxi.sets[set];
    const near = [];
    KINDS.forEach((a, i) => {
      for (const b of KINDS.slice(i + 1)) {
        const d = distance(value(a), value(b));
        if (d < 0.11) near.push(`${a} and ${b}: ${d.toFixed(3)}`);
      }
      for (const other of ["state-done", "state-yours", "state-failed", "text", "text-dim", "accent"]) {
        const d = distance(value(a), value(other));
        if (d < 0.08) near.push(`${a} and ${other}: ${d.toFixed(3)}`);
      }
    });
    assert.deepEqual(near, [], set);
  }
});

test("font stacks lead with Adwaita and quote only names with a space", () => {
  const css = themeCss(tokens);
  assert.match(css, /--moxi-font-sans: "Adwaita Sans", ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto/);
  assert.match(css, /--moxi-font-mono: "Adwaita Mono", ui-monospace, SFMono-Regular, "SF Mono", Menlo/);
  assert.match(css, /--moxi-font-size: 15px;/);
  assert.match(css, /--moxi-font-size-sm: 13px;/);
});

test("the manifest's colour is the default theme's light background", () => {
  const value = JSON.parse(manifest(tokens));
  assert.equal(value.background_color, tokens.bg.$extensions.moxi.sets["plain-day"]);
  const two = file({ bg: colour({ paper: "#ffffff", night: "#000000", dawn: "#eeeeee", dusk: "#111111" }) },
                   { dawn: { mode: "light" }, dusk: { mode: "dark" }, ...PAPER },
                   { one: { light: "paper", dark: "night" }, two: { light: "dawn", dark: "dusk" } });
  assert.equal(JSON.parse(manifest(two)).background_color, "#ffffff");
});

test("a theme's light and dark sets make one light-dark pair, whatever their order in $sets", () => {
  const css = themeCss(file({ bg: colour({ paper: "#ffffff", night: "#000000" }) },
                            { night: { mode: "dark" }, paper: { mode: "light" } }));
  assert.match(css, /--moxi-bg: light-dark\(#ffffff, #000000\);/);
  assert.doesNotMatch(css, /data-theme-name/);
});

test("a second theme's block holds its colours and no dimension or font", () => {
  const css = themeCss(file(
    { bg: colour({ paper: "#ffffff", night: "#000000", dawn: "#eeeeee", dusk: "#111111" }),
      gap: { $type: "dimension", $value: "1px" } },
    { ...PAPER, dawn: { mode: "light" }, dusk: { mode: "dark" } },
    { two: { light: "dawn", dark: "dusk" }, one: { light: "paper", dark: "night" } }));
  assert.deepEqual(properties(css, ":root"), [["bg", "light-dark(#eeeeee, #111111)"], ["gap", "1px"]]);
  assert.deepEqual(properties(css, ':root[data-theme-name="one"]'), [["bg", "light-dark(#ffffff, #000000)"]]);
});

test("$sets names sets, each light or dark", () => {
  const bg = { bg: colour({ paper: "#ffffff", night: "#000000" }) };
  assert.throws(() => themeCss({ $themes: ONE, ...bg }), /\$sets names/);
  assert.throws(() => themeCss(file(bg, { paper: { mode: "light" }, night: { mode: "dim" } })), /light or dark/);
  assert.throws(() => themeCss(file(bg, { paper: { mode: "light" }, Night: { mode: "dark" } })), /not a set name/);
});

test("$themes names themes, each one light set and one dark set of $sets", () => {
  const bg = { bg: colour({ paper: "#ffffff", night: "#000000" }) };
  const refuses = ($themes, why, $sets = PAPER) => assert.throws(() => themeCss(file(bg, $sets, $themes)), why);
  assert.throws(() => themeCss({ $sets: PAPER, ...bg }), /\$themes names the themes/);
  refuses([], /\$themes names the themes/);
  refuses({}, /at least one theme/);
  refuses({ One: { light: "paper", dark: "night" } }, /not a theme name/);
  refuses({ one: "paper" }, /one light set and one dark set/);
  refuses({ one: { light: "paper" } }, /one light set and one dark set/);
  refuses({ one: { dark: "night" } }, /one light set and one dark set/);
  refuses({ one: { light: "paper", dark: "night", dim: "night" } }, /one light set and one dark set/);
  refuses({ one: { light: "paper", dark: "dusk" } }, /"dusk" is not a set in \$sets/);
  refuses({ one: { light: "paper", dark: 3 } }, /is not a set in \$sets/);
  refuses({ one: { light: "night", dark: "paper" } }, /night is a dark set, not a light one/);
  refuses({ one: { light: "paper", dark: "paper" } }, /paper is a light set, not a dark one/);
});

test("a set is in exactly one theme", () => {
  const four = { ...PAPER, dawn: { mode: "light" }, dusk: { mode: "dark" } };
  const bg = { bg: colour({ paper: "#ffffff", night: "#000000", dawn: "#eeeeee", dusk: "#111111" }) };
  assert.throws(() => themeCss(file(bg, four, { one: { light: "paper", dark: "night" },
                                                two: { light: "dawn", dark: "night" } })),
                /night is in one and two/);
  assert.throws(() => themeCss(file(bg, four)), /dawn is in no theme/);
  assert.deepEqual(themes(file(bg, four, { two: { light: "dawn", dark: "dusk" }, one: { light: "paper", dark: "night" } })),
                   { two: { light: "dawn", dark: "dusk" }, one: { light: "paper", dark: "night" } });
});

test("a colour names every set, each #rrggbb, and nothing else", () => {
  assert.throws(() => themeCss(file({ bg: colour({ paper: "#ffffff" }) })), /night's value/);
  assert.throws(() => themeCss(file({ bg: colour({ paper: "#ffffff", night: "black" }) })), /night's value/);
  assert.throws(() => themeCss(file({ bg: colour({ paper: "#ffffff", night: "#000000", dusk: "#111111" }) })),
                /dusk is not a set/);
  assert.throws(() => themeCss(file({ bg: { $type: "color", $value: "#ffffff" } })), /not \$value or dark/);
  assert.throws(() => themeCss(file({ bg: { ...colour({ paper: "#ffffff", night: "#000000" }), $value: "#ffffff" } })),
                /not \$value or dark/);
  assert.throws(() => themeCss(file({ bg: { $type: "color", $extensions: { moxi: { dark: "#000000" } } } })),
                /not \$value or dark/);
  assert.throws(() => themeCss(file({ bg: { $type: "color" } })), /a value for each set/);
});

test("a colour with no value in another theme's set is refused", () => {
  const four = { ...PAPER, dawn: { mode: "light" }, dusk: { mode: "dark" } };
  const two = { one: { light: "paper", dark: "night" }, two: { light: "dawn", dark: "dusk" } };
  assert.throws(() => themeCss(file({ bg: colour({ paper: "#ffffff", night: "#000000", dawn: "#eeeeee" }) }, four, two)),
                /dusk's value/);
});

test("a dimension or a font names no set", () => {
  assert.throws(() => themeCss(file({ gap: { $type: "dimension", $value: "1px",
                                             $extensions: { moxi: { sets: { paper: "2px", night: "3px" } } } } })),
                /only a colour/);
  assert.throws(() => themeCss(file({ gap: { $type: "dimension", $value: "1px", $extensions: { moxi: { dark: "2px" } } } })),
                /only a colour/);
  assert.throws(() => themeCss(file({ "font-sans": { $type: "fontFamily", $value: ["serif"],
                                                     $extensions: { moxi: { sets: { paper: ["serif"] } } } } })),
                /only a colour/);
  assert.throws(() => themeCss(file({ Bad: { $type: "dimension", $value: "1px" } })), /not a token name/);
});

test("the client's declarations may not take a type from another file", () => {
  for (const text of [
    'import type { A } from "./a.ts";', 'export { panels } from "./panels.ts";', 'export * from "./a.ts";',
    'export * as a from "./a.ts";', 'export type { A } from "./a.ts";', 'export {\n  A,\n  B,\n} from "./a.ts";',
  ]) assert.equal(namesAnotherFile(`export declare const X: number;\n${text}\n`), true, text);
  for (const text of ["export {};", "export type A = { from: string };", "export interface B {\n    from: string;\n}"]) {
    assert.equal(namesAnotherFile(text), false, text);
  }
});
