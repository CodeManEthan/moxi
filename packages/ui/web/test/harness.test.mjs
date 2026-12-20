import assert from "node:assert/strict";
import test from "node:test";

import { HARNESS_ATTRIBUTES, SHIPPED, SIZES, colourOf, derivedMonogram, markOf, marksOf, sizeOf, titleOf } from "../src/harness-model.ts";

test("a mark reads four attributes and takes three sizes besides the row's", () => {
  assert.deepEqual([...HARNESS_ATTRIBUTES], ["name", "label", "model", "size"]);
  assert.deepEqual({ ...SIZES }, { small: 16, large: 28, xlarge: 36 });
  for (const size of Object.keys(SIZES)) assert.equal(sizeOf(size), size);
  for (const value of [null, "", "Large", "medium", "20", "constructor"]) assert.equal(sizeOf(value), null, String(value));
});

test("the five shipped harnesses draw their own letters in their kind colour", () => {
  const drawn = Object.fromEntries(Object.keys(SHIPPED).map((name) => [name, markOf(name)]));
  assert.deepEqual(Object.fromEntries(Object.entries(drawn).map(([name, mark]) => [name, mark.monogram])),
                   { claude: "Cl", codex: "Cx", grok: "Gk", muse: "Mu", antigravity: "Ag" });
  assert.equal(drawn.claude.colour, "var(--moxi-harness-claude, var(--moxi-kind-4))");
  assert.equal(drawn.codex.colour, "var(--moxi-harness-codex, var(--moxi-kind-1))");
  assert.equal(drawn.grok.colour, "var(--moxi-harness-grok, var(--moxi-kind-2))");
  assert.equal(drawn.muse.colour, "var(--moxi-harness-muse, var(--moxi-kind-3))");
  assert.equal(drawn.antigravity.colour, "var(--moxi-harness-antigravity, var(--moxi-kind-5))");
  for (const mark of Object.values(drawn)) assert.equal(mark.tone, "kind");
  const kinds = Object.values(SHIPPED).map((row) => row.kind).sort();
  assert.deepEqual(kinds, [1, 2, 3, 4, 5], "each kind colour is one harness's");
});

test("any other name draws letters from its name alone, in the neutral colour", () => {
  assert.deepEqual(markOf("opencode"), { name: "opencode", monogram: "Op", tone: "neutral", colour: "var(--moxi-text-dim)" });
  assert.equal(markOf("openx").monogram, "Op", "two names may share letters; the tooltip tells them apart");
  assert.equal(colourOf("opencode"), null);
  assert.equal(colourOf("constructor"), null);
  assert.equal(markOf("constructor").tone, "neutral");
});

test("a derived monogram steps past the shipped ones: first and last, then first and x", () => {
  assert.equal(derivedMonogram("aider"), "Ai");
  assert.equal(derivedMonogram("cline"), "Ce", "Cl is claude's, so the first and last letters");
  assert.equal(derivedMonogram("agent"), "At", "Ag is antigravity's");
  assert.equal(derivedMonogram("mum"), "Mm");
  assert.equal(derivedMonogram("cxl"), "Cx", "Cx and Cl are both taken, so C and x, which is codex's too");
  assert.equal(derivedMonogram("gk"), "Gx", "Gk is grok's, and so are its first and last");
  assert.equal(derivedMonogram("Zed"), "Ze");
  assert.equal(derivedMonogram("x"), "X");
  assert.equal(derivedMonogram("  "), "?");
});

test("a command job draws >_ and an any job an outlined star", () => {
  assert.deepEqual(markOf("command"), { name: "command", monogram: ">_", tone: "command", colour: "var(--moxi-text-dim)" });
  assert.deepEqual(markOf("any"), { name: "any", monogram: "*", tone: "any", colour: null });
});

test("a list of names draws a mark for each, and no name draws none", () => {
  assert.deepEqual(marksOf("claude,codex").map((mark) => mark.monogram), ["Cl", "Cx"]);
  assert.deepEqual(marksOf(" claude , , grok ").map((mark) => mark.name), ["claude", "grok"]);
  assert.deepEqual(marksOf(null), []);
  assert.deepEqual(marksOf(" "), []);
});

test("the accessible name is the display name and the model", () => {
  assert.equal(titleOf("claude", "Claude Code", "opus"), "Claude Code · opus");
  assert.equal(titleOf("claude", "Claude Code", null), "Claude Code");
  assert.equal(titleOf("claude", null, "opus"), "claude · opus", "without a label, the name");
  assert.equal(titleOf("claude", "  ", " "), "claude");
  assert.equal(titleOf(null, null, "opus"), "");
});
