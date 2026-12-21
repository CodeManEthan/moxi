import assert from "node:assert/strict";
import test from "node:test";

import { parseLanes, parseLoads } from "../src/feed.ts";
import { shelf } from "../src/shelf-model.ts";
import {
  countedFrom, gapsLine, itemUseKey, PassAsk, spellDir, strayUseKey, uncountedLine, useLine, usesOf,
} from "../src/use-model.ts";
import { fullView, HOME, item, row } from "./fixtures.mjs";

const DAYS = ["2026-12-18", "2026-12-19", "2026-12-20"];
const COUNTED = ["claude", "codex", "opencode"];
// usage reads a lane of Pi's requests, and none of its skill loads.
const LANES = [...COUNTED, "pi"].map((harness) => ({ harness, state: "online" }));
const WHEN = { date: (at) => `day ${at}`, near: (at) => `near ${at}` };

const load = (over) => ({ harness: "claude", name: "tidy-notes", dir: `${HOME}/.claude/skills/tidy-notes`,
  via: "skill", counts: [0, 0, 1], loads: 1, last_at: 100, in: [0], ...over });
const gap = (over) => ({ code: "unsure", harness: "codex", count: 1, date: null, note: null, name: null,
  dir: null, ...over });
const read = (over) => ({ days: DAYS, rows: [], sessions: [], harnesses: COUNTED, complete: true, missing: [], last_pass: 50,
  running: false, ...over });
const facts = (over) => ({ problem: null, items: [], strays: [], ...over });
const stray = (over) => ({ harness: "codex", kind: "skill", name: "loose", path: `${HOME}/.codex/skills/loose`,
  description: null, description_chars: 0, ...over });

const uses = (loads, { view = fullView(), seen = facts() } = {}) => usesOf(view, seen, read(loads));
const user = (name) => itemUseKey("user", "skill", name);

test("loads from each harness's placement join their item, by the folder alone", () => {
  const found = uses({ rows: [
    load({ counts: [1, 0, 2], loads: 3, last_at: 90, in: [0, 1] }),
    load({ harness: "codex", name: "renamed", dir: `${HOME}/.codex/skills/tidy-notes`, via: "listed_read",
           counts: [0, 4, 0], loads: 4, last_at: 80, in: [1, 2] }),
  ] });
  assert.deepEqual(found.skills.get(user("tidy-notes")),
    { counts: [1, 4, 2], loads: 7, sessions: 3, last_at: 90, unused: false });
  assert.deepEqual(found.outside, []);
});

test("a folder is compared as usage spells it, without case on a Windows drive", () => {
  assert.equal(spellDir("C:\\Users\\Me\\.claude\\skills\\Tidy\\"), "c:/users/me/.claude/skills/tidy");
  assert.equal(spellDir("/Home/Me/"), "/Home/Me");
  assert.equal(spellDir("/"), "/");
  assert.equal(spellDir("C:\\"), "c:/");
  const view = fullView({ items: [item({})], rows: [row({ target: "C:\\Users\\Me\\.claude\\skills\\tidy-notes" })] });
  const found = uses({ rows: [load({ dir: "c:/users/me/.claude/skills/tidy-notes" })] }, { view });
  assert.equal(found.skills.get(user("tidy-notes")).loads, 1);
});

test("a load from a folder nothing holds is outside, though an item has its name", () => {
  const found = uses({ rows: [
    load({ dir: "/plugins/x/tidy-notes", loads: 2 }),
    load({ name: "pdf", dir: null, loads: 5 }),
    load({ harness: "codex", name: "pdf", dir: "/plugins/pdf", loads: 1 }),
    load({ name: null, dir: "/somewhere/odd" }),
  ] });
  assert.deepEqual(found.outside, [{ name: "pdf", loads: 6 }, { name: "tidy-notes", loads: 2 },
    { name: "odd", loads: 1 }]);
  assert.equal(found.skills.get(user("tidy-notes")).unused, true);
});

test("with no folder a load joins by name, but never a Claude Code one", () => {
  const codex = uses({ rows: [load({ harness: "codex", dir: null, via: "skills_read" })] });
  assert.equal(codex.skills.get(user("tidy-notes")).loads, 1);
  const claude = uses({ rows: [load({ dir: null })] });
  assert.equal(claude.skills.get(user("tidy-notes")).unused, true);
  assert.deepEqual(claude.outside, [{ name: "tidy-notes", loads: 1 }]);
});

test("a name two skills hold joins neither, and neither shows any use", () => {
  const found = uses({ rows: [
    load({ harness: "codex", name: "release-checklist", dir: null }),
    load({ name: "release-checklist", dir: `${HOME}/.claude/skills/release-checklist` }),
  ] });
  assert.equal(found.skills.has(user("release-checklist")), false);
  assert.equal(found.skills.has(itemUseKey("atlas-api", "skill", "release-checklist")), false);
  assert.deepEqual(found.outside, []);
});

test("a stray takes its loads, and Codex's own skills, which have no row, are listed outside", () => {
  const view = fullView({ codex_skills: [{ name: "imagegen", path: `${HOME}/.codex/skills/.system/imagegen`,
    description: null }] });
  const found = uses({ rows: [
    load({ harness: "codex", name: "loose", dir: `${HOME}/.codex/skills/loose` }),
    load({ harness: "codex", name: "imagegen", dir: `${HOME}/.codex/skills/.system/imagegen`, loads: 4 }),
    load({ harness: "codex", name: "imagegen", dir: null, loads: 2 }),
  ] }, { view, seen: facts({ strays: [stray()] }) });
  assert.equal(found.skills.get(strayUseKey("codex", "skill", "loose")).loads, 1);
  assert.deepEqual(found.outside, [{ name: "imagegen", loads: 6 }]);
});

test("a load with no folder is not given to a listed skill that shares its name with Codex's own", () => {
  const view = fullView({ codex_skills: [{ name: "tidy-notes", path: `${HOME}/.codex/skills/.system/tidy-notes`,
    description: null }] });
  const found = uses({ rows: [load({ harness: "codex", dir: null })] }, { view });
  assert.equal(found.skills.has(user("tidy-notes")), false);
  assert.deepEqual(found.outside, []);
});

test("no skill reads unused while the count may have missed a load of it", () => {
  const key = user("tidy-notes");
  assert.equal(uses({}).skills.get(key).unused, true);
  assert.equal(uses({ complete: false }).skills.has(key), false);
  // A usage that doesn't say whose loads it counts: no zero, and no harness called uncounted.
  const unsaid = uses({ harnesses: null });
  assert.equal(unsaid.complete, false);
  assert.equal(unsaid.skills.has(key), false);
  assert.deepEqual(unsaid.uncounted, []);
  // A record usage couldn't tell names it, by folder or by name; the others keep their zero.
  for (const over of [{ dir: `${HOME}/.codex/skills/tidy-notes` }, { name: "tidy-notes" }]) {
    const found = uses({ missing: [gap(over)] });
    assert.equal(found.skills.has(key), false);
    assert.equal(found.skills.get(user("review-diff")).unused, true);
  }
  // loadout knows no folder of it: its section can't be placed.
  const view = fullView();
  view.rows = view.rows.map((one) => one.scope === "atlas-api" ? { ...one, target: null } : one);
  assert.equal(uses({}, { view }).skills.has(itemUseKey("atlas-api", "skill", "release-checklist")), false);
  // A count that isn't whole still counts what it read.
  assert.equal(uses({ complete: false, rows: [load()] }).skills.get(key).loads, 1);
});

test("a skill that stands in a harness whose loads usage doesn't count shows no zero", () => {
  const view = fullView();
  view.rows.push(row({ harness: "pi", target: `${HOME}/.pi/agent/skills/tidy-notes` }),
    row({ name: "review-diff", harness: "pi", state: "off", target: `${HOME}/.pi/agent/skills/review-diff` }));
  // Where Pi isn't on the machine, nothing there loads a skill.
  assert.deepEqual(uses({}, { view }).uncounted, []);
  assert.equal(uses({}, { view }).skills.get(user("tidy-notes")).unused, true);
  view.present.push("pi");
  const found = uses({}, { view });
  assert.deepEqual(found.uncounted, ["pi"]);
  assert.deepEqual([...found.uncountedOf], [[user("tidy-notes"), ["pi"]]]);
  assert.equal(uncountedLine(["pi"]), "Loads in pi are not counted.");
  // Its loads elsewhere are still drawn, and the pane still says Pi's are not counted.
  const loaded = uses({ rows: [load()] }, { view });
  assert.equal(loaded.skills.get(user("tidy-notes")).loads, 1);
  assert.deepEqual(loaded.uncountedOf.get(user("tidy-notes")), ["pi"]);
  // Once usage says it counts Pi's, the zero is drawn.
  const counted = uses({ harnesses: [...COUNTED, "pi"] }, { view });
  assert.deepEqual(counted.uncounted, []);
  assert.equal(counted.skills.get(user("tidy-notes")).unused, true);
  assert.equal(found.skills.has(user("tidy-notes")), false);
  assert.equal(found.skills.get(user("review-diff")).unused, true);
  assert.equal(gapsLine(read(), WHEN, found.uncounted),
    "Loads in pi are not counted: skills placed there show no zero.");
});

test("no use is known before the facts are read, or with no index", () => {
  assert.equal(usesOf(fullView(), null, read()), null);
  assert.equal(usesOf(fullView(), facts({ problem: "busy" }), read()), null);
  assert.equal(usesOf(fullView(), facts(), null), null);
  assert.equal(uses({ complete: false, missing: [gap({ code: "index", harness: null })] }), null);
});

test("the shelf filters the unused, counts their descriptions and sorts by use", () => {
  const view = fullView();
  const seen = facts({ strays: [stray({ description_chars: 7 })], items: view.items.map((one) => ({
    scope: one.scope, kind: one.kind, name: one.name, description: null, description_chars: 10,
    changed_at: null, uncommitted: false })) });
  const found = uses({ rows: [load(), load({ name: "write-changelog", loads: 9,
    dir: `${HOME}/.claude/skills/write-changelog` })] }, { view, seen });
  const all = shelf(view, seen, { uses: found, sort: "used" });
  // review-diff, release-checklist twice, and the stray.
  assert.deepEqual(all.unused, { count: 4, description_chars: 37 });
  assert.deepEqual(all.sections[0].rows.slice(0, 3).map((one) => one.name),
    ["write-changelog", "tidy-notes", "release-checklist"]);
  assert.equal(all.rows.find((one) => one.kind === "agent").use, null);
  const only = shelf(view, seen, { uses: found, only: "unused" });
  assert.deepEqual(only.rows.map((one) => one.name), ["release-checklist", "review-diff", "release-checklist", "loose"]);
  // A count that can't say so now leaves the shelf whole.
  const partly = usesOf(view, seen, read({ complete: false }));
  const whole = shelf(view, seen, { uses: partly, only: "unused" });
  assert.equal(whole.unused, null);
  assert.equal(whole.rows.length, view.items.length + 1);
  assert.equal(shelf(view, seen, { sort: "used" }).unused, null);
});

test("the pane's line names the loads, the sessions and the last one", () => {
  const use = { counts: [], loads: 581, sessions: 228, last_at: 7, unused: false };
  assert.equal(useLine(use, WHEN), "Used 581 times in the last 30 days, in 228 sessions; last day 7.");
  assert.equal(useLine({ ...use, loads: 1, sessions: 1 }, WHEN),
    "Used 1 time in the last 30 days, in 1 session; last day 7.");
  assert.equal(useLine({ ...use, loads: 0, unused: true }, WHEN), "Not used in the last 30 days.");
  const lanes = [...LANES.filter((lane) => lane.harness !== "opencode"), LANES[0],
    { harness: "opencode", state: "absent" }];
  assert.equal(countedFrom(COUNTED, lanes), "Counted from Claude Code and Codex.");
  assert.equal(countedFrom(COUNTED, []), null);
  assert.equal(countedFrom(null, lanes), null);
});

test("what the count did not read is one line, in words", () => {
  const said = (over) => gapsLine(read({ complete: false, ...over }), WHEN);
  assert.equal(gapsLine(read(), WHEN), null);
  assert.equal(said({ missing: [gap({ code: "index", harness: null, note: "there is no index yet" }),
    gap({ code: "old", harness: null })] }), "Skill use is not counted: there is no index yet.");
  assert.equal(said({ missing: [gap({ code: "kept", harness: "claude", count: 14, date: "2026-12-06" }),
    gap({ code: "compressed", count: 3 })] }),
  "Claude Code keeps 14 days of transcripts: counted since day 2026-12-06. 3 Codex rollouts are compressed and not read.");
  assert.equal(said({ missing: [gap({ code: "kept", harness: "claude", count: null })] }),
    "How long Claude Code keeps transcripts could not be read.");
  assert.equal(said({ missing: [gap({ code: "root", count: 0 }), gap({ code: "held", count: 2 }),
    gap({ code: "archived" })] }), "Codex's transcripts could not all be listed. "
    + "2 Codex transcripts are counted as last read: a new read failed. 1 archived Codex rollout is not read.");
  const behind = [gap({ code: "unread", harness: null }), gap({ code: "unread", count: 4 }), gap({ code: "old", harness: null })];
  assert.equal(said({ missing: behind, running: true }), "Still reading transcripts.");
  assert.equal(said({ missing: behind }), "The last read of the transcripts did not finish. "
    + "4 Codex transcripts are not read yet. Last counted near 50.");
  assert.equal(said({ missing: behind.slice(0, 1), last_pass: null }), "No read of the transcripts has finished yet.");
  assert.equal(gapsLine(read({ missing: [gap({ name: "a" }), gap({ name: "b" })] }), WHEN),
    "2 Codex skill reads could not be told apart: those skills show no zero.");
});

test("a pass is asked for once for each old count, never while one runs or with no index", () => {
  const ask = new PassAsk();
  const old = read({ missing: [gap({ code: "old", harness: null })] });
  assert.equal(ask.due(read()), false);
  assert.equal(ask.due({ ...old, running: true }), false);
  assert.equal(ask.due({ ...old, missing: [...old.missing, gap({ code: "index", harness: null })] }), false);
  assert.equal(ask.due(old), true);
  assert.equal(ask.due(old), false);
  assert.equal(ask.due({ ...old, last_pass: 900 }), true);
  const never = new PassAsk();
  assert.equal(never.due({ ...old, last_pass: null }), true);
  assert.equal(never.due({ ...old, last_pass: null }), false);
});

test("usage's answers are read by shape", () => {
  const good = read({ rows: [load()], sessions: [{ harness: "claude", session: "s" }], missing: [gap()] });
  assert.deepEqual(parseLoads({ ...good, tz: "UTC" }), good);
  assert.equal(parseLoads({ ...good, rows: [{ ...load(), counts: ["1"] }] }), null);
  assert.equal(parseLoads({ ...good, running: undefined }), null);
  assert.equal(parseLoads({ ...good, harnesses: undefined }).harnesses, null);
  assert.equal(parseLoads({ ...good, harnesses: [1] }), null);
  assert.deepEqual(parseLanes({ today: "x", lanes: [{ ...LANES[0], reason: null }] }), { lanes: [LANES[0]] });
  assert.equal(parseLanes({ lanes: [{ harness: 3 }] }), null);
});
