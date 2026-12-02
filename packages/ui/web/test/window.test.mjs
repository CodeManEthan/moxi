import assert from "node:assert/strict";
import test from "node:test";

import {
  BACK_INTO, backInto, pagePathOf, readBackInto, where, windowLine, windowName, windowPath,
} from "../src/window-model.ts";

test("a path names its module, route and form", () => {
  assert.deepEqual(where("/m/atlas/item/a/b"), { module: "atlas", route: "item/a/b", windowed: false });
  assert.deepEqual(where("/w/atlas/item/a/b"), { module: "atlas", route: "item/a/b", windowed: true });
  assert.deepEqual(where("/w/atlas/"), { module: "atlas", route: "", windowed: true });
  assert.equal(where("/x/atlas/"), null);
  assert.equal(where("/w/Atlas/"), null);
  assert.equal(where("/w/atlas"), null);
});

test("the window form's path and the page's are the same route", () => {
  assert.equal(windowPath("/m/atlas/item/a"), "/w/atlas/item/a");
  assert.equal(pagePathOf("/w/atlas/item/a"), "/m/atlas/item/a");
  assert.equal(windowPath("/w/atlas/x"), "/w/atlas/x");
  assert.equal(pagePathOf("/m/atlas/x"), "/m/atlas/x");
});

test("a pop-out's window name is one per module and route", () => {
  assert.equal(windowName("atlas", "item/yours/skill/kestrel"), "moxi-atlas-item-yours-skill-kestrel");
  assert.equal(windowName("atlas", ""), "moxi-atlas-");
  assert.notEqual(windowName("atlas", "item/a"), windowName("atlas", "item/b"));
});

test("Back into the page's message reads back, and no other does", () => {
  assert.equal(BACK_INTO, "Back into the page");
  assert.deepEqual(readBackInto(backInto("atlas", "item/a")), { module: "atlas", route: "item/a" });
  assert.equal(readBackInto({ moxi: "back-into", module: "../x", route: "" }), null);
  assert.equal(readBackInto({ moxi: "other", module: "atlas", route: "" }), null);
  assert.equal(readBackInto({ moxi: "back-into", module: "atlas" }), null);
  assert.equal(readBackInto("back-into"), null);
  assert.equal(readBackInto(null), null);
});

test("the window form's line names the page and the item", () => {
  assert.equal(windowLine("Atlas", "kestrel"), "Atlas › kestrel");
  assert.equal(windowLine("Atlas", " "), "Atlas");
  assert.equal(windowLine(null, "kestrel"), "kestrel");
  assert.equal(windowLine(null, null), "");
});
