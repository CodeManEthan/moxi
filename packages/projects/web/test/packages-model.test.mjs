import assert from "node:assert/strict";
import test from "node:test";

import {
  addList, answeredNo, editList, listNotWritten, moreSettingsLine, ownQuestions, packageWords, parseLeftOut,
  parsePackages, shownRows, ticksChanged, ticksOf,
} from "../src/packages-model.ts";

const BOXES = { name: "boxes", short_summary: "", summary: "A record of your machines, checked over ssh.", ticked: true };
const RECALL = { name: "recall", short_summary: "searches your past sessions", summary: "Search past sessions.",
                 ticked: false };
const ROUNDS = { name: "rounds", short_summary: "work tracked", summary: "Work tracked.", ticked: true };
const read = (over = {}) => ({ packages: [BOXES, RECALL, ROUNDS], changeable: true, note: null, left_out: [], ...over });

test("a row shows the short summary where the package sets one, else its summary", () => {
  assert.equal(packageWords(RECALL), "searches your past sessions");
  assert.equal(packageWords(BOXES), "A record of your machines, checked over ssh.");
});

test("the read is parsed, with no left_out read as none, and a wrong shape is null", () => {
  const { left_out: _kept, ...older } = read();
  assert.deepEqual(parsePackages(older), read());
  assert.deepEqual(parsePackages(read({ left_out: ["audio"] })).left_out, ["audio"]);
  for (const bad of [null, "x", { ...read(), packages: [{ name: "x" }] }, { ...read(), changeable: "yes" },
                     { ...read(), note: 3 }, { ...read(), left_out: [1] }]) {
    assert.equal(parsePackages(bad), null);
  }
  assert.deepEqual(parseLeftOut({ key: "robotics", left_out: ["boxes"] }), { key: "robotics", left_out: ["boxes"] });
  assert.equal(parseLeftOut({ key: "robotics" }), null);
});

test("the form leaves out each package that asks a question of its own", () => {
  const own = ownQuestions([{ module: "rounds", key: "track" }, { module: "fixture", key: "tidy" }]);
  assert.deepEqual(shownRows(read(), own).map((row) => row.name), ["boxes", "recall"]);
  assert.deepEqual(shownRows(read()).map((row) => row.name), ["boxes", "recall", "rounds"]);
  assert.deepEqual(shownRows(null), []);
});

test("an add writes the unticked rows, and nothing when all are ticked", () => {
  const value = read({ packages: [BOXES, { ...RECALL, ticked: true }] });
  const ticks = ticksOf(value);
  assert.deepEqual(addList(value, ticks, { own: new Set(), answers: [] }), []);
  ticks.set("boxes", false);
  assert.deepEqual(addList(value, ticks, { own: new Set(), answers: [] }), ["boxes"]);
});

test("an add writes rounds when rounds' question is answered no, and not when yes", () => {
  const value = read();
  const ticks = new Map([["boxes", true], ["recall", true], ["rounds", true]]);
  const own = new Set(["rounds"]);
  assert.deepEqual(addList(value, ticks, { own, answers: ["rounds.track=no", "fixture.tidy=yes"] }), ["rounds"]);
  assert.deepEqual(addList(value, ticks, { own, answers: ["rounds.track=yes"] }), []);
  // A row of rounds the form doesn't show is not written from its tick.
  ticks.set("rounds", false);
  assert.deepEqual(addList(value, ticks, { own, answers: ["rounds.track=yes"] }), []);
  assert.equal(answeredNo(["fixture.tidy=no"], "rounds"), false);
  assert.equal(answeredNo(["roundsy.track=no"], "rounds"), false);
});

test("an add writes no list, rounds' no included, without the mark, a read or a package", () => {
  const answers = ["rounds.track=no"];
  const own = new Set(["rounds"]);
  const ticks = new Map([["boxes", false]]);
  assert.equal(addList(read({ changeable: false, note: "not yours" }), ticks, { own, answers }), null);
  assert.equal(addList(null, ticks, { own, answers }), null);
  assert.equal(addList(read({ packages: [] }), ticks, { own, answers }), null);
});

test("Edit writes the unticked rows and sends back the names the page doesn't show", () => {
  const value = read({ left_out: ["recall", "audio", "launcher"] });
  const ticks = ticksOf(value);
  assert.equal(ticksChanged(value, ticks), false);
  ticks.set("boxes", false);
  ticks.set("recall", true);
  assert.equal(ticksChanged(value, ticks), true);
  assert.deepEqual(editList(value, value, ticks), ["boxes", "audio", "launcher"]);
  assert.deepEqual(editList(null, value, ticks), null);
  assert.deepEqual(editList(value, null, ticks), null);
});

test("Edit applies only its changed ticks to the list as read again at Save", () => {
  const drawn = read({ packages: [{ ...BOXES }, { ...RECALL, ticked: true }, ROUNDS], left_out: [] });
  const ticks = ticksOf(drawn);
  ticks.set("boxes", false);
  // Meanwhile another page left recall out and took audio off the list.
  const fresh = read({ left_out: ["recall"] });
  assert.deepEqual(editList(fresh, drawn, ticks), ["boxes", "recall"]);
  // A tick put back on takes its name off the fresh list; untouched names stay.
  const back = ticksOf(drawn);
  back.set("rounds", false);
  assert.deepEqual(editList(read({ left_out: ["audio", "boxes"] }), drawn, back), ["boxes", "rounds", "audio"]);
  const on = ticksOf(read({ left_out: ["recall"] }));
  on.set("recall", true);
  assert.deepEqual(editList(read({ left_out: ["recall", "audio"] }), read({ left_out: ["recall"] }), on), ["audio"]);
  // No tick changed: the fresh list as it stands.
  assert.deepEqual(editList(read({ left_out: ["recall", "audio"] }), drawn, ticksOf(drawn)), ["recall", "audio"]);
});

test("More settings' line names the list while there is one", () => {
  assert.equal(moreSettingsLine({ notes: true, list: true }),
               "Kind, a different name, notes folder, what its agents are told about");
  assert.equal(moreSettingsLine({ notes: false, list: true }), "Kind, a different name, what its agents are told about");
  assert.equal(moreSettingsLine({ notes: true, list: false }), "Kind, a different name, notes folder");
  assert.equal(moreSettingsLine({ notes: false, list: false }), "Kind, a different name");
});

test("a list that wasn't written says the project stays and where to change it", () => {
  assert.deepEqual(listNotWritten("the config is locked; try again", "robotics"), [
    "robotics was added, but which packages its agents are told about wasn't saved.",
    "the config is locked; try again", "Change it in Edit on the Projects page."]);
});
