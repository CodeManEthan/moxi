import assert from "node:assert/strict";
import test from "node:test";

import {
  GROUPS, groupOf, groupState, NOT_ANSWERING, parseRoute, READING, READING_AFTER_MS, Reader, readOf, resolve,
  routeOf, shownGroups, statusWords, titleOf, toggled, UNREADABLE_ANSWER,
} from "../src/frame.ts";
import { parseDoor } from "../src/words.ts";
import { parseSignins } from "../src/signins.ts";

test("the groups stand in their order", () => {
  assert.deepEqual(GROUPS.map((group) => group.title), ["Door", "Today", "Signed in", "Refused", "Offers"]);
  assert.equal(titleOf("signed-in"), "Signed in");
});

test("each address round-trips through its route", () => {
  const cases = [
    ["door", { kind: "door", day: null }],
    ["shut", { kind: "shut", day: null }],
    ["today", { kind: "today", day: null }],
    ["today/2026-11-09", { kind: "today", day: "2026-11-09" }],
    ["signed-in", { kind: "signed-in", day: null }],
    ["add", { kind: "add", day: null }],
    ["refused", { kind: "refused", day: null }],
    ["refused/2026-11-01", { kind: "refused", day: "2026-11-01" }],
    ["offers", { kind: "offers", day: null }],
  ];
  for (const [route, open] of cases) {
    assert.deepEqual(parseRoute(route), open, route);
    assert.equal(routeOf(open), route);
  }
  assert.equal(parseRoute(""), null);
  assert.equal(routeOf(null), "");
  assert.deepEqual(parseRoute("/door/"), { kind: "door", day: null });
});

test("an address the page can't read opens the page as it is", () => {
  for (const route of ["nothing", "door/x", "today/yesterday", "today/2026-13-40", "signed-in/a/b",
                       "refused/2026-11-01/more", "Door", "toString", "add/1"]) {
    assert.equal(parseRoute(route), null, route);
  }
});

test("a thing not drawn, or a day not kept, opens nothing", () => {
  const can = { kinds: new Set(["door", "today"]), days: ["2026-11-09"] };
  assert.deepEqual(resolve({ kind: "door", day: null }, can), { kind: "door", day: null });
  assert.equal(resolve({ kind: "add", day: null }, can), null);
  assert.deepEqual(resolve({ kind: "today", day: "2026-11-09" }, can), { kind: "today", day: "2026-11-09" });
  assert.equal(resolve({ kind: "today", day: "2026-11-01" }, can), null);
  assert.equal(resolve(null, can), null);
});

test("one thing is open at a time", () => {
  const door = toggled(null, "door");
  assert.deepEqual(door, { kind: "door", day: null });
  assert.deepEqual(toggled(door, "add"), { kind: "add", day: null });
  assert.equal(toggled(door, "door"), null);
  assert.equal(groupOf("shut"), "door");
  assert.equal(groupOf("add"), "signed-in");
  assert.equal(groupOf("today"), "today");
});

test("a read's answer: its value, an error answer's detail, or why it can't be drawn", () => {
  const up = { state: "up", detail: null, today: "2026-11-10", live: [], ended: [] };
  assert.deepEqual(readOf({ status: 200, data: up }, parseSignins), { ok: true, value: parseSignins(up) });
  assert.deepEqual(readOf({ status: 200, data: { ...up, state: "error", detail: "The sign-ins file can't be read." } },
                          parseSignins), { ok: false, error: "The sign-ins file can't be read." });
  assert.deepEqual(readOf({ status: 0, data: null }, parseDoor), { ok: false, error: NOT_ANSWERING });
  assert.deepEqual(readOf({ status: 502, data: null }, parseDoor), { ok: false, error: NOT_ANSWERING });
  assert.deepEqual(readOf({ status: 500, data: null }, parseDoor), { ok: false, error: statusWords(500) });
  assert.deepEqual(readOf({ status: 200, data: "x" }, parseDoor), { ok: false, error: UNREADABLE_ANSWER });
  assert.equal(statusWords(404), "The connector's page server answered with status 404.");
});

test("a group shows nothing at first, then Reading…, then its error or its value", () => {
  const unread = { value: null, error: null, loading: true };
  assert.deepEqual(groupState(unread, 0), { kind: "waiting" });
  assert.deepEqual(groupState(unread, READING_AFTER_MS), { kind: "reading" });
  assert.equal(READING, "Reading…");
  assert.equal(READING_AFTER_MS, 400);
  assert.deepEqual(groupState({ value: null, error: "e", loading: false }, 0), { kind: "error", error: "e" });
  assert.deepEqual(groupState({ value: 1, error: "e", loading: false }, 0), { kind: "error", error: "e" });
  assert.deepEqual(groupState({ value: 1, error: null, loading: false }, 0), { kind: "value", value: 1 });
});

test("the reader keeps its last value through a failed read, and drops it for an error answer", async () => {
  const answers = [];
  let changes = 0;
  const reader = new Reader(async () => answers.shift(), parseSignins, () => { changes += 1; });
  const up = { state: "up", detail: null, today: "2026-11-10", live: [], ended: [] };
  answers.push({ status: 200, data: up });
  await reader.refresh();
  assert.equal(reader.loading, false);
  assert.equal(reader.value.state, "up");
  answers.push({ status: 0, data: null });
  await reader.refresh();
  assert.equal(reader.error, NOT_ANSWERING);
  assert.equal(reader.value.state, "up");
  answers.push({ status: 200, data: { ...up, state: "error", detail: "d" } });
  await reader.refresh();
  assert.deepEqual([reader.value, reader.error], [null, "d"]);
  answers.push({ status: 200, data: up });
  await reader.refresh();
  assert.equal(reader.error, null);
  assert.equal(changes, 4);
});

test("a read asked for while one runs makes one more after it, and a closed reader changes nothing", async () => {
  let asked = 0;
  let release;
  const reader = new Reader(() => {
    asked += 1;
    return new Promise((done) => { release = () => done({ status: 200, data: { state: "up", detail: null,
                                                                                today: null, live: [], ended: [] } }); });
  }, parseSignins, () => {});
  const first = reader.refresh();
  reader.refresh();
  reader.refresh();
  release();
  await new Promise((done) => setImmediate(done));
  release();
  await first;
  assert.equal(asked, 2);
  const thrown = new Reader(async () => { throw new Error("no network"); }, parseSignins, () => {});
  await thrown.refresh();
  assert.equal(thrown.error, NOT_ANSWERING);
  const closed = new Reader(async () => ({ status: 200, data: { state: "up", detail: null, today: null, live: [],
                                                                ended: [] } }), parseSignins, () => {
    throw new Error("changed after close");
  });
  closed.close();
  await closed.refresh();
  assert.equal(closed.value, null);
});

test("the Door alone while elsewhere, or off and never set up", () => {
  const has = ["door", "signed-in"];
  assert.deepEqual(shownGroups(has, { elsewhere: false, offAlone: false }), ["door", "signed-in"]);
  assert.deepEqual(shownGroups(has, { elsewhere: true, offAlone: false }), ["door"]);
  assert.deepEqual(shownGroups(has, { elsewhere: false, offAlone: true }), ["door"]);
  assert.deepEqual(shownGroups(["signed-in", "offers", "door"], { elsewhere: false, offAlone: false }),
                   ["door", "signed-in", "offers"]);
});

test("Revoke opens at signed-in/<id>, and only for a live sign-in's id", () => {
  const open = parseRoute("signed-in/9f2c");
  assert.deepEqual(open, { kind: "revoke", day: null, grant: "9f2c" });
  assert.equal(routeOf(open), "signed-in/9f2c");
  assert.equal(groupOf("revoke"), "signed-in");
  const can = { kinds: new Set(["revoke", "signed-in"]), grants: ["9f2c", "77ab"] };
  assert.deepEqual(resolve(open, can), open);
  assert.equal(resolve(parseRoute("signed-in/2026-11-09"), can), null);
  assert.equal(resolve(open, { kinds: new Set(["signed-in"]), grants: ["9f2c"] }), null);
  assert.equal(resolve(open, { kinds: new Set(["revoke"]) }), null);
  // `signed-in` alone still opens the ended ones' fold.
  assert.deepEqual(parseRoute("signed-in"), { kind: "signed-in", day: null });
  // A press on one row's Revoke closes it when it was open, and moves to another row's.
  assert.equal(toggled(open, "revoke", null, "9f2c"), null);
  assert.deepEqual(toggled(open, "revoke", null, "77ab"), { kind: "revoke", day: null, grant: "77ab" });
  assert.deepEqual(toggled(null, "door"), { kind: "door", day: null });
});
