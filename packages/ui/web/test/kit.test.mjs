import assert from "node:assert/strict";
import * as fs from "node:fs";
import test from "node:test";

import { EMPTY_ACT_SLOT, EMPTY_ATTRIBUTES, emptyPlan } from "../src/empty.ts";
import { KIT_CSS } from "../src/kit.ts";
import {
  COPY_WORDS, MORE, NOTICE_ATTRIBUTES, NOTICE_DETAIL_SLOT, NOTICE_KINDS, copyText, noticePlan,
} from "../src/notice.ts";

const reader = (attrs) => (name) => (name in attrs ? attrs[name] : null);

test("an empty state reads its icon, line and detail, and draws an act only when the page gives one", () => {
  assert.deepEqual([...EMPTY_ATTRIBUTES], ["icon", "line", "detail"]);
  assert.equal(EMPTY_ACT_SLOT, "act");
  const attrs = { icon: "service", line: "No services yet", detail: "A module's services show here once it runs one." };
  assert.deepEqual(emptyPlan(reader(attrs), false), { ...attrs, act: false });
  assert.deepEqual(emptyPlan(reader(attrs), true), { ...attrs, act: true });
  assert.deepEqual(emptyPlan(reader({ icon: " ", line: "", detail: "\t" }), false),
                   { icon: null, line: null, detail: null, act: false });
});

test("a notice reads its kind, summary, cause and fold words; another kind draws no mark", () => {
  assert.deepEqual([...NOTICE_ATTRIBUTES], ["kind", "summary", "cause", "more"]);
  assert.deepEqual([...NOTICE_KINDS], ["failure", "waiting"]);
  assert.equal(NOTICE_DETAIL_SLOT, "detail");
  const attrs = { kind: "failure", summary: "3 reads failed", cause: "The store is locked. Close the other shell." };
  assert.deepEqual(noticePlan(reader(attrs), false, false),
                   { kind: "failure", summary: "3 reads failed", cause: attrs.cause, fold: null });
  assert.equal(noticePlan(reader({ kind: "waiting" }), false, false).kind, "waiting");
  for (const kind of ["", "error", "Failure"]) assert.equal(noticePlan(reader({ kind }), false, false).kind, null);
});

test("a notice folds its detail behind its words, which say Hide while it is unfolded", () => {
  const plan = (attrs, unfolded) => noticePlan(reader(attrs), true, unfolded).fold;
  assert.equal(plan({ more: "Show the 3 reads" }, false), "Show the 3 reads");
  assert.equal(plan({ more: "Show the 3 reads" }, true), "Hide the 3 reads");
  assert.equal(plan({}, false), MORE);
  assert.equal(plan({}, true), "Hide the detail");
  assert.equal(plan({ more: "The reads" }, true), "The reads");
  // With no detail there is no fold, and no Copy.
  assert.equal(noticePlan(reader({ more: "Show the 3 reads" }), false, true).fold, null);
});

test("Copy copies the detail's text, a line each, trimmed, blank lines left out", () => {
  assert.deepEqual({ ...COPY_WORDS }, { ready: "Copy", copied: "Copied", failed: "Not copied" });
  assert.ok(Object.isFrozen(COPY_WORDS));
  assert.equal(copyText(["  sessions: 503 from the store ", "", "usage: 503 from the store", " \n"]),
               "sessions: 503 from the store\nusage: 503 from the store");
  assert.equal(copyText([]), "");
});

test("kitStyles draws only with the theme's tokens and holds no colour of its own", () => {
  const tokens = JSON.parse(fs.readFileSync(new URL("../tokens.json", import.meta.url), "utf8"));
  const text = JSON.stringify(tokens);
  const used = [...new Set([...KIT_CSS.matchAll(/var\((--[a-z0-9-]+)/g)].map((m) => m[1]))];
  assert.ok(used.length > 20, used.join(" "));
  // The one property kitStyles reads that is no token: the page's columns, set on its table.
  const own = ["--moxi-row-columns"];
  for (const name of used) {
    assert.ok(name.startsWith("--moxi-"), name);
    if (!own.includes(name)) assert.ok(text.includes(`"${name.slice("--moxi-".length)}"`), `${name} is no token`);
  }
  assert.doesNotMatch(KIT_CSS, /#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(|color-mix\(|oklch\(/i);
  assert.doesNotMatch(KIT_CSS, /text-overflow|line-clamp|overflow:\s*hidden(?![^{}]*clip-path)/);
});
