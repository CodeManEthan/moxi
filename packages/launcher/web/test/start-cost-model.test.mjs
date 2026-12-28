import assert from "node:assert/strict";
import test from "node:test";

import {
  countAnswer, countOff, CountRequests, countedRows, firstRows, HOME_WORDS, ownWords, pressOff,
  problemWords, roomWords, rowWords, textsAnswer, totalWords, unlistedWords,
} from "../src/start-cost-model.ts";

const name = (key, fixed = null) => ({ name: key, label: key, fixed });
const row = (key, values = {}) => ({
  ...name(key), key, kind: "text", tokens: 65, is_off: false, is_locked: false, about: "", ...values,
});
const count = (values = {}) => ({
  state: "up", count: "kept", harness_name: "Claude Code", is_home: false, reached: true,
  total_tokens: 830, at_least: false, used_tokens: 640, room_tokens: 2380,
  rows: [], unlisted: [], own: null, estimate: "Estimated from the text itself.", not_counted: null, ...values,
});

test("a count is asked with the switches' list, and a null list is the defaults'", () => {
  assert.deepEqual(countOff(null, ["notes"]), ["notes"]);
  assert.deepEqual(countOff(null, []), []);
  assert.deepEqual(countOff(["memory"], ["notes"]), ["memory"]);
  assert.deepEqual(countOff([], ["notes"]), []);
});

test("a press keeps unlisted names, compares sets against defaults, and can save an empty override", () => {
  const defaults = ["memory", "notes"];
  const off = pressOff(defaults, null, "memory");
  assert.deepEqual(off, ["notes"]);
  assert.equal(pressOff(defaults, off, "memory"), null);
  assert.deepEqual(pressOff(defaults, off, "notes"), []);
  assert.deepEqual(pressOff(defaults, ["unlisted", "notes"], "comms"), ["unlisted", "notes", "comms"]);
});

test("counts update rows by key, keep surviving places, and append new rows in count order", () => {
  const initial = firstRows(["comms", "notes", "memory"].map((one) => name(one)));
  const tools = row("comms/tools/mcp", { name: "comms", kind: "tools", fixed: "no switch here" });
  const rows = countedRows(initial, [row("memory"), row("fleet"), row("comms"), tools]);
  assert.deepEqual(rows.map(({ key }) => key), ["comms", "memory", "fleet", "comms/tools/mcp"]);
  assert.equal(rows.at(-1).cost, tools);
  assert.deepEqual(countedRows(rows, [row("notes"), tools, row("comms")]).map(({ key }) => key),
    ["comms", "comms/tools/mcp", "notes"]);
});

test("the label and note follow the row's count, including unknown and locked rows", () => {
  const words = (cost) => rowWords(countedRows([], [cost])[0]);
  assert.deepEqual(rowWords(firstRows([name("memory")])[0]),
    { figure: "counting", tokens: null, note: "" });
  assert.deepEqual(words(row("memory", { tokens: 1200, about: "grows with use", fixed: "with the switch above" })),
    { figure: "about 1,200", tokens: 1200, note: "grows with use; with the switch above" });
  assert.deepEqual(words(row("memory", { tokens: null, about: "the cache was unavailable" })),
    { figure: "not known yet", tokens: null, note: "the cache was unavailable" });
  assert.deepEqual(words(row("memory", { is_off: true, about: "it won't read your notes" })),
    { figure: "off", tokens: null, note: "it won't read your notes" });
  assert.equal(words(row("memory", { is_off: true })).note, "it won't get this text");
  assert.deepEqual(words(row("memory", { is_locked: true, tokens: null })),
    { figure: "", tokens: null, note: "" });
});

test("a failed count keeps a row's note only when its switch matches the last count", () => {
  const note = "it won't read your memory";
  const [memory] = countedRows([], [row("memory", { is_off: true, about: note })]);
  assert.equal(rowWords(memory, { switchOff: true }).note, note);
  assert.equal(rowWords(memory, { switchOff: false }).note, "");
  assert.equal(rowWords({ ...memory, fixed: "with the switch above" }, { switchOff: false }).note,
    "with the switch above");
});

test("the total, room, default exclusions and home line use the server's figures and flags", () => {
  assert.equal(totalWords(null, { newName: false }), "counting");
  assert.equal(totalWords(count(), { newName: false }), "About 830 tokens from Moxi");
  assert.equal(totalWords(count({ at_least: true }), { newName: true }), "At least 830 tokens from Moxi, for a new name");
  assert.equal(totalWords(count({ total_tokens: null }), { newName: false }), "Moxi's total: not known yet");
  const { lead, wide, room, tail } = roomWords(count());
  assert.equal(lead + room, "Start text: 640 of 2,380");
  assert.equal(lead + wide + room + tail, "Start text: 640 of the 2,380 there is room for");
  assert.equal(roomWords(count({ reached: false })).lead, "Start text doesn't reach this launch");
  assert.equal(roomWords(count({ used_tokens: null })).lead, "Start text: not known yet");
  assert.equal(unlistedWords(count({ unlisted: ["Directories", "Fleet"] })), "Off for every agent: Directories, Fleet.");
  assert.equal(unlistedWords(count({ reached: false, unlisted: ["Directories"] })), "");
  assert.equal(HOME_WORDS, "It has no set place, so this is counted in your home folder.");
});

test("own files get their own figures and distinguish none from unknown or a partial count", () => {
  const own = {
    is_known: true, total_tokens: 4100, at_least: false, every_project_tokens: 3800,
    this_folder_tokens: 300, reasons: [],
  };
  assert.deepEqual(ownWords(own), {
    line: "Your own instruction files: about 4,100, not in Moxi's total",
    scopes: "for every project about 3,800, for this folder about 300",
  });
  assert.equal(ownWords({ ...own, at_least: true }).line,
    "Your own instruction files: at least 4,100, not in Moxi's total");
  assert.equal(ownWords({ ...own, total_tokens: 0 }).line, "Your own instruction files: none");
  assert.equal(ownWords({ ...own, total_tokens: 0, at_least: true }).line,
    "Your own instruction files: at least 0, not in Moxi's total");
  assert.equal(ownWords({ ...own, is_known: false }).line, "Your own instruction files: not known");
});

test("unavailable turns, failed reads, and refused or failed counts have distinct messages", () => {
  const absent = { state: "error", why: "no-turns", detail: null };
  const old = { ...absent, why: "old-turns" };
  assert.deepEqual(problemWords(textsAnswer(absent), "texts"), {
    message: "Nothing is counted here: turns isn't installed, and it does the counting.", retry: false,
  });
  assert.deepEqual(problemWords(countAnswer(old), "count"), { message: "Update moxi-turns", retry: false });
  assert.deepEqual(problemWords(textsAnswer(null), "texts"), {
    message: "Moxi couldn't read what is added at its start. The agent takes your defaults.", retry: true,
  });
  const message = "Moxi couldn't count this. The switches still work.";
  assert.deepEqual(problemWords(countAnswer({ ...absent, why: "refused", detail: "bad name" }), "count"),
    { message, cause: "bad name", retry: true });
  assert.deepEqual(problemWords(countAnswer({ ...absent, why: "failed", detail: "internal detail" }), "count"),
    { message, cause: null, retry: true });
});

const launch = (identity) => ({ launch: { values: { identity } }, own_folder: true });

function lane(t) {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const sent = [];
  const shown = [];
  const requests = new CountRequests(
    (body) => new Promise((resolve, reject) => sent.push({ body, resolve, reject })),
    (answer) => shown.push(answer),
  );
  return { requests, sent, shown };
}

test("only the newest press waits, and the in-flight count supplies its id without being shown", async (t) => {
  const { requests, sent, shown } = lane(t);
  const named = launch("agent");
  requests.ask(named, null, "now");
  requests.ask(named, ["notes"], "now");
  requests.ask(named, ["notes", "memory"], "now");
  requests.ask(named, ["memory"], "now");
  assert.deepEqual(sent.map(({ body }) => body), [named]);

  sent[0].resolve(count());
  await Promise.resolve();
  assert.deepEqual(sent.map(({ body }) => body), [named, { ...named, off: ["memory"], count: "kept" }]);
  assert.deepEqual(shown, []);
  const last = count({ total_tokens: 780 });
  sent[1].resolve(last);
  await Promise.resolve();
  assert.deepEqual(shown, [last]);
});

test("launch changes wait from the last change and never send an id for a different launch", async (t) => {
  const { requests, sent, shown } = lane(t);
  requests.ask(launch("one"), null, "now");
  requests.ask(launch("two"), null, "launch");
  t.mock.timers.tick(499);
  requests.ask(launch("three"), [], "launch");
  t.mock.timers.tick(499);
  sent[0].resolve(count());
  await Promise.resolve();
  assert.equal(sent.length, 1);
  assert.deepEqual(shown, []);
  t.mock.timers.tick(1);
  assert.deepEqual(sent[1].body, { ...launch("three"), off: [] });

  requests.ask(launch("four"), null, "launch");
  t.mock.timers.tick(500);
  assert.equal(sent.length, 2);
  sent[1].resolve(count());
  await Promise.resolve();
  assert.deepEqual(sent[2].body, launch("four"));
});

test("a timed-out ask gives the lane to the newest, and its late answer is dropped", async (t) => {
  const { requests, sent, shown } = lane(t);
  const named = launch("agent");
  requests.ask(named, null, "now");
  requests.ask(named, [], "now");
  t.mock.timers.tick(9999);
  assert.equal(sent.length, 1);
  t.mock.timers.tick(1);
  assert.deepEqual(sent[1].body, { ...named, off: [] });
  sent[0].resolve(count());
  await Promise.resolve();
  assert.deepEqual(shown, []);
  t.mock.timers.tick(10_000);
  assert.deepEqual(shown, [countAnswer(null)]);
  sent[1].resolve(count());
  await Promise.resolve();
  assert.deepEqual(shown, [countAnswer(null)]);
});

test("a cleared lane drops its queued and returning counts, and retries can follow a refusal", async (t) => {
  const { requests, sent, shown } = lane(t);
  const named = launch("agent");
  requests.ask(named, null, "now");
  requests.ask(launch("another"), null, "launch");
  requests.clear();
  t.mock.timers.tick(500);
  sent[0].resolve(count());
  await Promise.resolve();
  assert.equal(sent.length, 1);
  assert.deepEqual(shown, []);

  requests.ask(named, [], "now");
  sent[1].reject(new Error("offline"));
  await Promise.resolve();
  assert.deepEqual(shown, [countAnswer(null)]);
  requests.ask(named, [], "now");
  assert.deepEqual(sent[2].body, { ...named, off: [] });
});
