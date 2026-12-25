import assert from "node:assert/strict";
import test from "node:test";

import { browseRoute, browseView, listLine, parseBrowse } from "../src/browse-model.ts";

const HOME = { path: "C:\\Users\\you", state: "up" };
const ANSWER = {
  roots: [HOME], note: null, path: "C:\\Users\\you\\code", root: "C:\\Users\\you",
  crumbs: [{ name: "C:\\Users\\you", path: "C:\\Users\\you" }, { name: "code", path: "C:\\Users\\you\\code" }],
  folders: [{ name: "finch", path: "C:\\Users\\you\\code\\finch" }], more: 0, problem: null,
};

test("an answer parses, and one out of shape doesn't", () => {
  assert.deepEqual(parseBrowse(ANSWER), ANSWER);
  assert.equal(parseBrowse({ ...ANSWER, more: "3" }), null);
  assert.equal(parseBrowse({ ...ANSWER, roots: [{ path: "/x", state: "odd" }] }), null);
  assert.equal(parseBrowse({ ...ANSWER, folders: [{ name: "a" }] }), null);
  assert.equal(parseBrowse(null), null);
});

test("the route sends the path as given, separators and all", () => {
  assert.equal(browseRoute(null), "api/browse");
  assert.equal(browseRoute("\\\\server\\share\\a b"), "api/browse?path=%5C%5Cserver%5Cshare%5Ca%20b");
});

test("one root that is up shows no roots line; more than one, or a gone one, does", () => {
  assert.deepEqual(browseView(ANSWER).roots, []);
  const two = browseView({ ...ANSWER, roots: [HOME, { path: "D:\\work", state: "gone" }] });
  assert.deepEqual(two.roots, [{ path: "C:\\Users\\you", words: "", current: true },
                               { path: "D:\\work", words: "isn't there", current: false }]);
  assert.equal(browseView({ ...ANSWER, roots: [{ ...HOME, state: "unknown" }] }).roots[0].words, "can't be read");
});

test("the folder shown is the one picked, unless it has a problem", () => {
  assert.equal(browseView(ANSWER).pick, "C:\\Users\\you\\code");
  const gone = browseView({ ...ANSWER, folders: [], problem: "That folder isn't there." });
  assert.equal(gone.pick, null);
  assert.equal(gone.listLine, "");
  assert.equal(browseView({ ...ANSWER, path: null, crumbs: [], folders: [] }).pick, null);
});

test("the list's line says how many more, or that there are none", () => {
  assert.equal(listLine(200, 3), "3 more folders aren't shown. Type the path to reach one.");
  assert.equal(listLine(200, 1), "1 more folder isn't shown. Type the path to reach one.");
  assert.equal(listLine(0, 0), "No folders here.");
  assert.equal(listLine(4, 0), "");
});
