import assert from "node:assert/strict";
import test from "node:test";

import { filledFields, NO_PRESET, parseForm, parsePresets } from "../src/panel.ts";
import { changes, offRows, optionsWord } from "../src/options-model.ts";
import {
  afterPick, fileProblems, found, HELD_OUTSIDE, heldInComms, homeIsPath, lastQuery, lineSeat, matches, moved, NAMES_SUB, nameWords,
  namesLine, NO_HELD_PLACES, NOT_RUNNING, PALETTES, paletteCount, paletteHeads, paletteOrder, paletteRows, paletteSub,
  parseHeldPlaces, placeWords, presetErrors, presetFace, presetOff, presetPlace, presetSets, rowAct, sameChoice, seatHolders, seatLine, seatRun, STANDING,
} from "../src/preset-model.ts";
import { launchRequest, parseAgentNames } from "../src/prompt-model.ts";

/** A catalog field as the page server sends one. */
const field = (name, extra = {}) => ({
  name, type: "string", default: "", values: null, doc: `About ${name}.`, hidden: false, posture: false,
  group: null, sub: null, label: null, danger: [], carry: true, modes: [], shown: true, typed: true, ...extra,
});

const MODE = field("permission_mode", {
  type: "enum", default: "default", values: ["default", "acceptEdits", "bypassPermissions", "plan"], posture: true,
  group: "access", sub: "Mode", label: "Permission mode", danger: ["bypassPermissions"] });
const DENIED = field("disallowed_tools", {
  type: "list", default: null, posture: true, group: "tools", sub: "Built-in", label: "Disallowed tools" });
const CATALOG = [
  field("harness", { type: "enum", default: "claude", values: ["claude", "codex"] }),
  field("cwd", { type: "path" }), field("project"), field("brief"), field("target"), field("slot"),
  field("model", { label: "Model" }), field("effort", { type: "enum", values: ["low", "high"] }), DENIED, MODE,
];

/** `/api/presets`' answer holding `presets`, each `[kind, name, harness, values]`. */
const listed = (...presets) => parsePresets({
  state: "up", detail: null, problems: [],
  presets: presets.map(([kind, name, harness, values]) => ({
    kind, name, harness, values: Object.entries(values).map(([key, value]) =>
      (Array.isArray(value) ? { name: key, value: null, items: value } : { name: key, value, items: null })),
  })),
}).presets;

const PRESETS = listed(
  ["seat", "planner", "claude", { harness: "claude", model: "opus", effort: "high", home: "proj-b" }],
  ["seat", "reviewer", "claude", { model: "sonnet", permission_mode: "bypassPermissions", home: "~/review" }],
  ["seat", "scout", null, { model: "haiku" }],
  ["project", "proj-a", "codex", { harness: "codex", model: "gpt-5", effort: "low", project: "proj-a" }],
  ["project", "alt-a", "claude", { project: "proj-a", model: "opus" }],
  ["project", "b-first", null, { project: "proj-b" }],
  ["project", "b-second", null, { project: "proj-b" }],
  ["project", "folder", null, { cwd: "/srv/work" }],
);
const named = (kind, name) => PRESETS.find((preset) => preset.kind === kind && preset.name === name);
const PROJECT_A = { kind: "project", key: "proj-a" };
const FOLDER = { kind: "folder", path: "/srv/other" };

test("a place picked applies no preset: a project takes a project preset off, a seat stays, a folder leaves it", () => {
  // A project picked with no preset applied launches as a place, even where it has presets.
  assert.deepEqual(afterPick(NO_PRESET, PROJECT_A), NO_PRESET);
  assert.deepEqual(afterPick({ kind: "project", name: "proj-a" }, { kind: "project", key: "proj-b" }), NO_PRESET);
  assert.deepEqual(afterPick({ kind: "project", name: "proj-a" }, PROJECT_A), NO_PRESET);
  assert.deepEqual(afterPick({ kind: "project", name: "proj-a" }, FOLDER), { kind: "project", name: "proj-a" });
  const seat = { kind: "seat", name: "planner" };
  assert.deepEqual(afterPick(seat, PROJECT_A), seat);
  assert.deepEqual(afterPick(seat, FOLDER), seat);
});

test("a seat a project's name applied goes with another project, and one picked by hand stays", () => {
  const seat = { kind: "seat", name: "planner" };
  const PROJECT_B = { kind: "project", key: "proj-b" };
  // Applied by proj-a's filled name: the same project keeps it, another takes it off.
  assert.deepEqual(afterPick(seat, PROJECT_A, "proj-a"), seat);
  assert.deepEqual(afterPick(seat, PROJECT_B, "proj-a"), NO_PRESET);
  // A folder, Scratch and a new inbox folder leave it, as they leave any preset.
  assert.deepEqual(afterPick(seat, FOLDER, "proj-a"), seat);
  assert.deepEqual(afterPick(seat, { kind: "scratch" }, "proj-a"), seat);
  assert.deepEqual(afterPick(seat, { kind: "inbox" }, "proj-a"), seat);
  // Picked in the palette (no project's key), it stays on any project.
  assert.deepEqual(afterPick(seat, PROJECT_B), seat);
  assert.deepEqual(afterPick(seat, PROJECT_B, null), seat);
  // A project preset goes with any project picked, whatever the key says.
  assert.deepEqual(afterPick({ kind: "project", name: "proj-a" }, PROJECT_B, "proj-a"), NO_PRESET);
  assert.deepEqual(afterPick(NO_PRESET, PROJECT_B, "proj-a"), NO_PRESET);
});

test("a project on the line applies the seat whose comms name it filled", () => {
  const seat = (name, identity) => ({ kind: "seat", name, harness: "claude",
                                      values: identity === null ? [] : [{ name: "identity", value: identity, items: null }] });
  const presets = [seat("a-lead", "proj-a-lead"), seat("scoped", "planner@atlas"), seat("bare", null),
                   { kind: "project", name: "proj-a", harness: null,
                     values: [{ name: "identity", value: "proj-a-helper", items: null }] }];
  const filled = { identity: "proj-a-lead", scope: "" };
  assert.equal(lineSeat(presets, NO_PRESET, PROJECT_A, filled).name, "a-lead");
  // The seat is found as its name's address finds it: a bare name in the one scope that has it.
  assert.equal(lineSeat(presets, NO_PRESET, PROJECT_A, { identity: "planner" }).name, "scoped");
  // Another agent's name, a project preset's, a seat's preset name and no name apply none.
  assert.equal(lineSeat(presets, NO_PRESET, PROJECT_A, { identity: "proj-a-worker-2" }), null);
  assert.equal(lineSeat(presets, NO_PRESET, PROJECT_A, { identity: "proj-a-helper" }), null);
  assert.equal(lineSeat(presets, NO_PRESET, PROJECT_A, { identity: "bare" }), null);
  assert.equal(lineSeat(presets, NO_PRESET, PROJECT_A, { model: "opus" }), null);
  assert.equal(lineSeat(presets, NO_PRESET, PROJECT_A, { identity: "" }), null);
  assert.equal(lineSeat(presets, NO_PRESET, PROJECT_A, { identity: null }), null);
  assert.equal(lineSeat([], NO_PRESET, PROJECT_A, filled), null);
  // Two seats with the bare name in different scopes: neither is the one.
  assert.equal(lineSeat([...presets, seat("twin", "planner@kestrel")], NO_PRESET, PROJECT_A, { identity: "planner" }), null);
  // Only a project applies one, and only while no preset is applied.
  assert.equal(lineSeat(presets, NO_PRESET, FOLDER, filled), null);
  assert.equal(lineSeat(presets, NO_PRESET, { kind: "scratch" }, filled), null);
  assert.equal(lineSeat(presets, NO_PRESET, null, filled), null);
  assert.equal(lineSeat(presets, { kind: "seat", name: "bare" }, PROJECT_A, filled), null);
  assert.equal(lineSeat(presets, { kind: "project", name: "proj-a" }, PROJECT_A, filled), null);
  // The project a seat was taken off on by hand applies none; another one does.
  assert.equal(lineSeat(presets, NO_PRESET, PROJECT_A, filled, "proj-a"), null);
  assert.equal(lineSeat(presets, NO_PRESET, PROJECT_A, filled, "proj-b").name, "a-lead");
  assert.equal(lineSeat(presets, NO_PRESET, PROJECT_A, filled, null).name, "a-lead");
});

test("a seat's home is a path when it has a slash or starts with ~ or a dot, else a project's key", () => {
  for (const home of ["~/x", "/srv/x", "./x", "a/b", "a\\b"]) assert.equal(homeIsPath(home), true, home);
  for (const home of ["proj-a", "x.y", "proj~"]) assert.equal(homeIsPath(home), false, home);
});

test("a preset's place is a seat's home, else its project, else its folder", () => {
  assert.deepEqual(presetPlace(named("seat", "planner"), true), { kind: "project", key: "proj-b" });
  assert.deepEqual(presetPlace(named("seat", "reviewer"), true), { kind: "folder", path: "~/review" });
  assert.equal(presetPlace(named("seat", "scout"), true), null);
  assert.deepEqual(presetPlace(named("project", "proj-a"), true), PROJECT_A);
  assert.deepEqual(presetPlace(named("project", "folder"), true), { kind: "folder", path: "/srv/work" });
  // A relative home is no place the line can show.
  assert.equal(presetPlace(listed(["seat", "s", null, { home: "./here" }])[0], true), null);
});

test("a preset that sets scratch puts the line on Scratch, with projects or without", () => {
  const [seat, project, off] = listed(["seat", "tryout", null, { scratch: "true", model: "haiku" }],
                                      ["project", "sandbox", null, { scratch: "true" }],
                                      ["seat", "kept", null, { scratch: "false", cwd: "/srv/work" }]);
  assert.deepEqual(presetPlace(seat, true), { kind: "scratch" });
  assert.deepEqual(presetPlace(seat, false), { kind: "scratch" });
  assert.deepEqual(presetPlace(project, true), { kind: "scratch" });
  assert.deepEqual(presetPlace(off, true), { kind: "folder", path: "/srv/work" });
  assert.equal(placeWords(presetPlace(seat, true), ""), "in a throwaway folder");
  // A picked scratch folder leaves the preset as it was, as a folder does.
  assert.deepEqual(afterPick({ kind: "project", name: "proj-a" }, { kind: "scratch" }),
                   { kind: "project", name: "proj-a" });
});

/** The facts a palette is worked out from, over `more`. */
const facts = (more = {}) => ({ presets: PRESETS, problems: [], running: [], names: null, applied: NO_PRESET, projects: true,
                                home: "/home/u", fieldsOf: () => CATALOG, ...more });
/** A launch running now, as `/api/running` sends one. */
const entry = (request_id, more = {}) => ({
  request_id, harness: "claude", session_id: `s-${request_id}`, name: request_id, identity: null, seat: null,
  where: { target: "slot", slot: "3", project_key: null, folder: "w" }, started_at: "2026-03-01T10:00:00Z",
  cache: null, waits: null, covered: false, activity: null, ...more });
const at = (target) => ({ target, slot: null, project_key: null, folder: "w" });

test("without projects no project preset names a place, and a seat's project key is none", () => {
  for (const name of ["proj-a", "folder"]) assert.equal(presetPlace(named("project", name), false), null, name);
  assert.equal(presetPlace(named("seat", "planner"), false), null);
  assert.deepEqual(presetPlace(named("seat", "reviewer"), false), { kind: "folder", path: "~/review" });
  const without = facts({ projects: false });
  assert.deepEqual(paletteRows("project", without).map((row) => row.place), ["", "", "", "", ""]);
  assert.deepEqual(paletteRows("seat", without).map((row) => row.place), ["", "in ~/review", ""]);
});

test("the Project palette sorts by project, then by name, case folded, with those that name none after", () => {
  const presets = listed(
    ["project", "zeta", null, { project: "kestrel" }], ["project", "Alpha", null, { project: "kestrel" }],
    ["project", "beta", null, { project: "Atlas" }], ["project", "loose", null, { cwd: "/srv/x" }],
    ["project", "Apart", null, {}], ["project", "gamma", null, { project: "Atlas" }],
    ["project", "Delta", null, { project: "Atlas" }],
    ["seat", "Zed", null, {}], ["seat", "amy", null, {}],
  );
  assert.deepEqual(paletteOrder(presets, "project", true).map((preset) => preset.name),
                   ["beta", "Delta", "gamma", "Alpha", "zeta", "Apart", "loose"]);
  // Without projects no preset names a project: they sort by name alone.
  assert.deepEqual(paletteOrder(presets, "project", false).map((preset) => preset.name),
                   ["Alpha", "Apart", "beta", "Delta", "gamma", "loose", "zeta"]);
  assert.deepEqual(paletteOrder(presets, "seat", true).map((preset) => preset.name), ["amy", "Zed"]);
});

test("the palettes leave out what /api/presets says isn't listed, and every preset is still read", () => {
  const read = parsePresets({
    state: "up", detail: null, problems: [],
    presets: [
      { kind: "project", name: "mine", harness: null, values: [], listed: true },
      { kind: "project", name: "codex-queue", harness: null, values: [], listed: false },
      { kind: "project", name: "older", harness: null, values: [] },
      { kind: "seat", name: "runner", harness: null, values: [], listed: false },
      { kind: "seat", name: "planner", harness: null, values: [], listed: true },
    ],
  });
  // An older server sends no `listed`: its presets read as listed.
  assert.deepEqual(read.presets.map((preset) => [preset.name, preset.listed]),
                   [["mine", true], ["codex-queue", false], ["older", true], ["runner", false], ["planner", true]]);
  assert.deepEqual(paletteOrder(read.presets, "project", true).map((preset) => preset.name), ["mine", "older"]);
  assert.deepEqual(paletteOrder(read.presets, "seat", true).map((preset) => preset.name), ["planner"]);
  const rows = paletteRows("project", facts({ presets: read.presets }));
  assert.deepEqual(rows.map((row) => row.name), ["mine", "older"]);
  // With no other project preset the palette holds no row: only its New button is drawn.
  const alone = read.presets.filter((preset) => preset.name !== "mine" && preset.name !== "older");
  assert.deepEqual(paletteRows("project", facts({ presets: alone })), []);
});

test("each palette lists its kind with its place, what it sets and the tick on the applied one", () => {
  const projects = paletteRows("project", facts({ applied: { kind: "project", name: "proj-a" } }));
  assert.deepEqual(projects.map((row) => row.name), ["alt-a", "proj-a", "b-first", "b-second", "folder"]);
  const said = (row) => row.sets.map((word) => word.text).join(" · ");
  assert.deepEqual(projects.map(said), ["claude · opus", "codex · gpt-5 · low", "", "", ""]);
  assert.deepEqual(projects.map((row) => row.place), ["in proj-a", "in proj-a", "in proj-b", "in proj-b", "in /srv/work"]);
  assert.deepEqual(projects.filter((row) => row.current).map((row) => row.name), ["proj-a"]);
  const seats = paletteRows("seat", facts({ applied: { kind: "project", name: "proj-a" } }));
  assert.deepEqual(seats.map((row) => row.name), ["planner", "reviewer", "scout"]);
  assert.deepEqual(seats.map(said), ["claude · opus · high", "claude · sonnet · bypassPermissions", "haiku"]);
  assert.deepEqual(seats.map((row) => row.place), ["in proj-b", "in ~/review", ""]);
  assert.equal(seats.some((row) => row.current), false);
  assert.deepEqual(seats.map(rowAct), ["Launch", "Launch", "Launch"]);
  assert.equal(PALETTES.project.none, "No project preset");
  assert.equal(PALETTES.seat.none, "No seat preset");
});

test("find matches a name, a place or what a preset sets, case folded, and keeps the palette's order", () => {
  const rows = paletteRows("project", facts());
  assert.deepEqual(found(rows, "PROJ-B").map((row) => row.name), ["b-first", "b-second"]);
  assert.deepEqual(found(rows, "opus").map((row) => row.name), ["alt-a"]);
  assert.deepEqual(found(rows, " Srv ").map((row) => row.name), ["folder"]);
  assert.deepEqual(found(rows, "-a").map((row) => row.name), ["alt-a", "proj-a"]);
  assert.equal(found(rows, "").length, rows.length);
  assert.equal(matches(rows[0], "nothing here"), false);
  assert.equal(paletteCount("project", rows, 2, "b-"), "2 of 5");
  assert.equal(paletteCount("project", rows, 5, ""), "5 presets");
  assert.equal(paletteCount("project", rows.slice(0, 1), 1, ""), "1 preset");
});

test("a seat runs when a launch running now holds its identity or was made from it, newest first", () => {
  const presets = listed(["seat", "planner", "claude", { identity: "plan-lead" }], ["seat", "scout", null, {}],
                         ["seat", "idle", null, { identity: "idle-one" }]);
  const running = [entry("new", { identity: "plan-lead" }), entry("mid", { seat: "planner", identity: "other" }),
                   entry("scouting", { seat: "scout" }), entry("namesake", { identity: "scout" })];
  const [planner, scout, idle] = presets;
  assert.deepEqual(seatHolders(planner, running).map((one) => one.request_id), ["new", "mid"]);
  // With no identity row only the launches made from the seat hold it.
  assert.deepEqual(seatHolders(scout, running).map((one) => one.request_id), ["scouting"]);
  assert.deepEqual(seatHolders(idle, running), []);
  // A launch under the seat's name in a project's scope holds it, and a seat's own scope
  // plays no part: names are compared without their scope.
  const scoped = [entry("in-atlas", { identity: "plan-lead@atlas" }), entry("near", { identity: "plan-leader" })];
  assert.deepEqual(seatHolders(planner, scoped).map((one) => one.request_id), ["in-atlas"]);
  const [atlasPlanner] = listed(["seat", "planner", "claude", { identity: "plan-lead@atlas" }]);
  assert.deepEqual(seatHolders(atlasPlanner, [entry("bare", { identity: "plan-lead" }), ...scoped])
    .map((one) => one.request_id), ["bare", "in-atlas"]);
  const rows = paletteRows("seat", facts({ presets, running }));
  assert.deepEqual(rows.map((row) => [row.name, row.holder?.request_id ?? null, rowAct(row)]),
                   [["idle", null, "Launch"], ["planner", "new", "Open"], ["scout", "scouting", "Open"]]);
  assert.equal(paletteCount("seat", rows, 3, ""), "3 seats · 2 running");
  assert.equal(paletteCount("seat", rows.slice(0, 1), 1, ""), "1 seat");
  // A project preset never runs.
  assert.equal(paletteRows("project", facts({ running })).some((row) => row.holder !== null), false);
});

test("the seat line says where its newest holder runs, else not running, and when it starts from instructions", () => {
  const [seat, plain] = listed(["seat", "ui-lead", "claude", { identity: "ui-lead", instructions_file: "~/ui.md" }],
                               ["seat", "plain", null, {}]);
  assert.equal(seatLine(seat, [entry("r1", { identity: "ui-lead" })]).state, "running in slot 3");
  assert.equal(seatLine(seat, [entry("r1", { identity: "ui-lead", where: at("terminal") })]).state,
               "running in your terminal");
  assert.equal(seatLine(seat, [entry("r1", { seat: "ui-lead", where: at("headless") })]).state, "running headless");
  const idle = seatLine(seat, []);
  assert.deepEqual([idle.name, idle.state, idle.tail, idle.holder], ["ui-lead", NOT_RUNNING, STANDING, null]);
  assert.equal(seatLine(plain, []).tail, "");
});

test("a preset with an error is marked; a warning is not; the file's own problems are the foot's", () => {
  const problems = [
    { where: "seat.reviewer", key: "model", problem: "bad", hint: "", code: "bad-value", level: "error" },
    { where: "seat.planner", key: "model", problem: "odd", hint: "", code: "x", level: "warning" },
    { where: "file", key: null, problem: "not TOML", hint: "fix it", code: "bad-file", level: "error" },
    { where: "defaults", key: "model", problem: "bad", hint: "", code: "bad-value", level: "error" },
  ];
  assert.deepEqual(presetErrors(named("seat", "reviewer"), problems).map((one) => one.problem), ["bad"]);
  const rows = paletteRows("seat", facts({ problems }));
  assert.deepEqual(rows.map((row) => [row.name, row.broken]), [["planner", false], ["reviewer", true], ["scout", false]]);
  assert.deepEqual(fileProblems(problems).map((one) => one.problem), ["not TOML"]);
});

test("the keys move among the rows and stop at the ends", () => {
  assert.equal(moved(0, 1, 3), 1);
  assert.equal(moved(2, 1, 3), 2);
  assert.equal(moved(0, -1, 3), 0);
  assert.equal(moved(-1, 1, 3), 0);
  assert.equal(moved(0, 1, 0), -1);
});

test("a value a preset sets that can do harm is marked in what its row says it sets", () => {
  assert.deepEqual(presetSets(named("seat", "reviewer"), CATALOG), [
    { text: "claude", danger: false }, { text: "sonnet", danger: false }, { text: "bypassPermissions", danger: true }]);
  // The harness's own rows say which values can do harm; another harness's know none.
  assert.deepEqual(presetSets(named("seat", "reviewer"), []).filter((word) => word.danger), []);
});

test("a row's place names its project or folder, wherever the line is", () => {
  assert.equal(placeWords(PROJECT_A, ""), "in proj-a");
  assert.equal(placeWords({ kind: "folder", path: "/home/u/work" }, "/home/u"), "in ~/work");
  assert.equal(placeWords(null, ""), "");
});

test("each trigger reads none, dim, unless a preset of its kind is applied", () => {
  assert.deepEqual(presetFace(NO_PRESET, "project"), { name: "none", dim: true });
  assert.deepEqual(presetFace({ kind: "seat", name: "planner" }, "seat"), { name: "planner", dim: false });
  assert.deepEqual(presetFace({ kind: "seat", name: "planner" }, "project"), { name: "none", dim: true });
  assert.equal(sameChoice(NO_PRESET, { kind: "", name: "" }), true);
  assert.equal(sameChoice({ kind: "seat", name: "a" }, { kind: "project", name: "a" }), false);
});

/** The fields for a form answer's rows, as the page fills them for `choice`. */
const filled = (rows, choice = NO_PRESET) => filledFields(CATALOG, parseForm({
  state: "up", detail: null, harness: "claude", refused: null, modes: [],
  rows: rows.map(([name, value, source]) => ({ name, value: Array.isArray(value) ? null : value,
                                              items: Array.isArray(value) ? value : null, source, withheld: false })),
}), choice);

const SEAT = { kind: "seat", name: "reviewer" };
const BASE = filled([["permission_mode", "default", "shipped"], ["disallowed_tools", [], "shipped"], ["model", "", "shipped"]]);
const WITH_SEAT = filled([["permission_mode", "bypassPermissions", "preset"], ["disallowed_tools", ["Bash(git push:*)"], "preset"],
                          ["model", "sonnet", "preset"], ["slot", "3", "preset"]], SEAT);
const RUN = { target: "slot", slot: 2, named: false };

test("the preset's values are the baseline, and its rows off the usual are named on its own line", () => {
  // Its values, a danger value among them, add no Changed line and no count.
  assert.deepEqual(changes(WITH_SEAT, {}), []);
  assert.equal(optionsWord(changes(WITH_SEAT, {}).length), "Options");
  assert.deepEqual(changes(WITH_SEAT, { permission_mode: "default" }).map((row) => row.name), ["permission_mode"]);
  const rows = offRows(WITH_SEAT, BASE, {});
  assert.deepEqual(rows.map((row) => [row.name, row.source]), [["disallowed_tools", "preset"], ["permission_mode", "preset"]]);
  const off = presetOff(SEAT, WITH_SEAT, {}, rows);
  assert.deepEqual(off, { lead: "Preset reviewer sets", tail: "off your defaults",
                          labels: [{ text: "Permission mode", danger: true }, { text: "Disallowed tools", danger: false }] });
  // A row set back to the usual by hand is a change, not the preset's.
  const typed = offRows(WITH_SEAT, BASE, { permission_mode: "default" });
  assert.deepEqual(presetOff(SEAT, WITH_SEAT, { permission_mode: "default" }, typed).labels.map((word) => word.text),
                   ["Disallowed tools"]);
  // No preset, or a preset at the usual values, has no line.
  assert.equal(presetOff(NO_PRESET, BASE, {}, offRows(BASE, BASE, {})), null);
  assert.equal(presetOff(SEAT, BASE, {}, offRows(BASE, BASE, {})), null);
});

test("a request names the applied preset alone, and is off the usual against the form read with no preset", () => {
  const body = launchRequest(WITH_SEAT, null, { brief: "go", cwd: "/w", project: null }, RUN, BASE, SEAT);
  assert.equal(body.seat, "reviewer");
  assert.equal("project_preset" in body, false);
  assert.equal(body.off_posture, true);
  assert.equal(body.values.permission_mode, "bypassPermissions");
  // The button says where it runs: a slot the preset pins is left out.
  assert.equal("slot" in body.values, false);
  assert.ok(body.leave_out.includes("slot"), body.leave_out);
  const project = launchRequest(BASE, null, { brief: "go" }, RUN, BASE, { kind: "project", name: "proj-a" });
  assert.equal(project.project_preset, "proj-a");
  assert.equal("seat" in project, false);
  assert.equal("off_posture" in project, false);
  // Read against the preset's own form, the same values would be the usual: never sent so.
  assert.equal("off_posture" in launchRequest(WITH_SEAT, null, { brief: "go" }, RUN, WITH_SEAT, SEAT), false);
  assert.equal("seat" in launchRequest(BASE, null, { brief: "go" }, RUN), false);
});

test("the last launch is keyed by the seat applied, else the project on the line, else the folder", () => {
  // The project picked goes with the seat, for the default comms identity; the seat keys the launches.
  assert.equal(lastQuery(SEAT, PROJECT_A), "seat=reviewer&project=proj-a");
  assert.equal(lastQuery(SEAT, FOLDER), "seat=reviewer");
  assert.equal(lastQuery({ kind: "project", name: "proj-a" }, PROJECT_A), "project=proj-a");
  assert.equal(lastQuery(NO_PRESET, PROJECT_A), "project=proj-a");
  assert.equal(lastQuery({ kind: "project", name: "proj-a" }, FOLDER), "cwd=%2Fsrv%2Fother");
  assert.equal(lastQuery(NO_PRESET, { kind: "choose" }), null);
  // A scratch folder has no last launch to fill from; a seat applied over it still has.
  assert.equal(lastQuery(NO_PRESET, { kind: "scratch" }), null);
  assert.equal(lastQuery(SEAT, { kind: "scratch" }), "seat=reviewer");
  assert.equal(lastQuery(NO_PRESET, null), null);
});

test("a name address opens the seat whose comms name it is, and only one", async () => {
  const { seatOfName } = await import("../src/preset-model.ts");
  const seat = (name, identity) => ({ kind: "seat", name, harness: "claude",
                                      values: identity === null ? [] : [{ name: "identity", value: identity, items: null }] });
  const presets = [seat("ops", "ops-lead"), seat("scoped", "planner@atlas"), seat("bare", null),
                   { kind: "project", name: "atlas", harness: null, values: [{ name: "identity", value: "atlas-lead", items: null }] }];
  assert.equal(seatOfName(presets, "ops-lead").name, "ops");
  assert.equal(seatOfName(presets, "planner@atlas").name, "scoped");
  // A bare name finds the one seat with that name in any scope; a scoped one needs its own.
  assert.equal(seatOfName(presets, "planner").name, "scoped");
  assert.equal(seatOfName(presets, "planner@kestrel"), null);
  assert.equal(seatOfName([...presets, seat("twin", "planner@kestrel")], "planner"), null);
  // A name that is no seat's, and a project preset's identity, open no seat.
  assert.equal(seatOfName(presets, "builder-2"), null);
  assert.equal(seatOfName(presets, "atlas-lead"), null);
  assert.equal(seatOfName([], "ops-lead"), null);
});

test("a name no seat's identity holds opens the seat that sets none by its preset name", async () => {
  const { seatOfName, unnamedSeatOf } = await import("../src/preset-model.ts");
  const seat = (name, identity) => ({ kind: "seat", name, harness: "claude",
                                      values: identity === null ? [] : [{ name: "identity", value: identity, items: null }] });
  const presets = [seat("drafter", null), seat("ops", "ops-lead"),
                   { kind: "project", name: "atlas", harness: null, values: [] }];
  assert.equal(seatOfName(presets, "drafter"), null);
  assert.equal(unnamedSeatOf(presets, "drafter").name, "drafter");
  // A seat that sets another identity is never opened by its preset name, nor is a
  // project preset, and the name must be the preset's exactly.
  assert.equal(unnamedSeatOf(presets, "ops"), null);
  assert.equal(unnamedSeatOf(presets, "atlas"), null);
  assert.equal(unnamedSeatOf(presets, "Drafter"), null);
  assert.equal(unnamedSeatOf(presets, "planner"), null);
});

/** `/api/agent-names`' answer as Home parses it, over `more`: proj-a's names through the next
 * and one past, and two seats' held states. */
const agentNames = (more = {}) => parseAgentNames({
  state: "up", detail: null, comms: true, checked: true,
  projects: [
    { preset: "proj-a", next: "proj-a-helper", then: "proj-a-worker-1", names: [
      { name: "proj-a-lead", state: "running", source: "lead" },
      { name: "proj-a-old", state: "taken", source: "associated" },
      { name: "proj-a-helper", state: "next", source: "pattern" },
      { name: "proj-a-worker-1", state: "then", source: "pattern" }] },
    { preset: "b-first", next: "proj-b-lead", then: "proj-b-helper", names: [
      { name: "proj-b-lead", state: "next", source: "lead" },
      { name: "proj-b-helper", state: "then", source: "pattern" }] },
  ],
  seats: [
    { preset: "planner", identity: "plan-lead", state: "running" },
    { preset: "idle", identity: "idle-one", state: "free" },
    { preset: "gone", identity: "gone-one", state: "taken" },
  ],
  ...more,
});

test("the Project palette names each preset's next free name while comms gives names, and none without", () => {
  const names = agentNames();
  const rows = paletteRows("project", facts({ names }));
  assert.deepEqual(rows.map((row) => [row.name, row.next]),
                   [["alt-a", null], ["proj-a", "proj-a-helper"], ["b-first", "proj-b-lead"], ["b-second", null],
                    ["folder", null]]);
  assert.deepEqual(paletteHeads("project", names), ["Preset", "Project", "Sets", "Next name"]);
  assert.equal(paletteSub("project", names), NAMES_SUB);
  // The Seat palette has no fourth column.
  assert.deepEqual(paletteHeads("seat", names), ["Seat", "Project", "Sets"]);
  assert.equal(paletteSub("seat", names), PALETTES.seat.sub);
  // Without comms, an answer that is not up, or none read yet: no column, no names, the palette's own sub.
  for (const without of [null, agentNames({ comms: false, projects: [], seats: [] }), { ...names, state: "error" }]) {
    assert.deepEqual(paletteRows("project", facts({ names: without })).map((row) => row.next), [null, null, null, null, null]);
    assert.deepEqual(paletteHeads("project", without), ["Preset", "Project", "Sets"]);
    assert.equal(paletteSub("project", without), PALETTES.project.sub);
  }
});

test("the Names line names the applied project preset's names in order, and nothing without them", () => {
  const names = agentNames();
  const line = namesLine(names, { kind: "project", name: "proj-a" });
  assert.deepEqual(line.map((entry) => {
    const words = nameWords(entry);
    return [words.before, entry.name, words.after].filter((word) => word !== "").join(" ");
  }), ["proj-a-lead running", "proj-a-old taken", "proj-a-helper next", "then proj-a-worker-1"]);
  assert.equal(namesLine(names, { kind: "project", name: "b-second" }), null);
  assert.equal(namesLine(names, { kind: "seat", name: "planner" }), null);
  assert.equal(namesLine(names, NO_PRESET), null);
  assert.equal(namesLine(agentNames({ comms: false, projects: [], seats: [] }), { kind: "project", name: "proj-a" }), null);
  assert.equal(namesLine(null, { kind: "project", name: "proj-a" }), null);
});

test("a seat whose name only comms says is held, with no session comms' roster names, runs with no Open or Launch", () => {
  const presets = listed(["seat", "planner", "claude", { identity: "plan-lead" }],
                         ["seat", "idle", null, { identity: "idle-one" }],
                         ["seat", "gone", null, { identity: "gone-one" }]);
  const [planner, idle, gone] = presets;
  const names = agentNames();
  assert.equal(heldInComms(planner, names), true);
  assert.equal(heldInComms(idle, names), false);
  // A name comms refuses otherwise is not a session running.
  assert.equal(heldInComms(gone, names), false);
  // The launcher's own launches standing in for comms know no session it did not start.
  assert.equal(heldInComms(planner, { ...names, checked: false }), false);
  assert.equal(heldInComms(planner, agentNames({ comms: false })), false);
  assert.equal(heldInComms(planner, null), false);
  assert.deepEqual(seatRun(planner, [], names), { holder: null, outside: true, outsidePlace: null });
  const rows = paletteRows("seat", facts({ presets, names }));
  assert.deepEqual(rows.map((row) => [row.name, row.outside, rowAct(row)]),
                   [["gone", false, "Launch"], ["idle", false, "Launch"], ["planner", true, null]]);
  assert.equal(paletteCount("seat", rows, 3, ""), "3 seats · 1 running");
  // A launch of the launcher holding the name wins: running, with Open to it.
  const held = paletteRows("seat", facts({ presets, names, running: [entry("mine", { identity: "plan-lead" })] }));
  assert.deepEqual(held.map((row) => [row.name, row.outside, rowAct(row)])[2], ["planner", false, "Open"]);
  // The seat line: running, held by a session this launcher did not start, no holder.
  const line = seatLine(planner, [], names);
  assert.deepEqual([line.state, line.tail, line.holder, line.outsidePlace], ["running", HELD_OUTSIDE, null, null]);
  assert.equal(seatLine(planner, [entry("mine", { identity: "plan-lead" })], names).state, "running in slot 3");
  assert.equal(seatLine(planner, [], null).state, NOT_RUNNING);
});

/** comms' `/api/roster` as its page sends it, holding `rows`, each only the fields Home reads. */
const roster = (...rows) => ({ state: "up", detail: null, waiting: [], rows: rows.map((row) => ({
  name: row.qualified, scope: null, kind: null, module: null, tier: null, adapter: "claude-shim", directors: [],
  policy_directors: [], bound_at: 1, awaiting: [], cache: null, holder: null, via: null, ...row })) });

test("comms' roster names where sessions shows each live name's session", () => {
  const held = parseHeldPlaces(roster(
    { qualified: "plan-lead", live: true, harness: "claude", session_id: "5f0c-a9" },
    { qualified: "ops@kestrel", live: true, harness: "codex", session_id: "019a/b" },
    { qualified: "no-id", live: true, harness: "claude", session_id: null },
    { qualified: "no-harness", live: true, harness: null, session_id: "77" },
    { qualified: "standing", live: false, harness: null, session_id: null }));
  assert.deepEqual([...held], [["plan-lead", { module: "sessions", route: "claude/5f0c-a9" }],
                               ["ops@kestrel", { module: "sessions", route: "codex/019a%2Fb" }]]);
  for (const answer of [null, "up", { state: "offline", detail: null, rows: [] }, { state: "up", rows: null }]) {
    assert.equal(parseHeldPlaces(answer), NO_HELD_PLACES);
  }
});

test("a seat a session the launcher did not start holds opens that session where comms' roster names it", () => {
  const presets = listed(["seat", "planner", "claude", { identity: "plan-lead" }],
                         ["seat", "idle", null, { identity: "idle-one" }]);
  const [planner, idle] = presets;
  const names = agentNames();
  const held = parseHeldPlaces(roster({ qualified: "plan-lead", live: true, harness: "claude", session_id: "5f0c-a9" },
                                      { qualified: "idle-one", live: true, harness: "claude", session_id: "88" }));
  const place = { module: "sessions", route: "claude/5f0c-a9" };
  assert.deepEqual(seatRun(planner, [], names, held), { holder: null, outside: true, outsidePlace: place });
  // A seat comms does not say is held takes no place from the roster.
  assert.deepEqual(seatRun(idle, [], names, held), { holder: null, outside: false, outsidePlace: null });
  const rows = paletteRows("seat", facts({ presets, names, held }));
  assert.deepEqual(rows.map((row) => [row.name, row.outside, row.outsidePlace, rowAct(row)]),
                   [["idle", false, null, "Launch"], ["planner", true, place, "Open"]]);
  assert.equal(paletteCount("seat", rows, 2, ""), "2 seats · 1 running");
  // A launch of the launcher holding the name wins: Open goes to it, not to the roster's session.
  const mine = paletteRows("seat", facts({ presets, names, held, running: [entry("mine", { identity: "plan-lead" })] }));
  assert.deepEqual([mine[1].outside, mine[1].outsidePlace, rowAct(mine[1])], [false, null, "Open"]);
  // The seat line: running, held by a session this launcher did not start, with where it is.
  const line = seatLine(planner, [], names, held);
  assert.deepEqual([line.state, line.tail, line.holder, line.outsidePlace], ["running", HELD_OUTSIDE, null, place]);
  // Without the roster's session (no comms or sessions to read it from), no Open.
  assert.equal(rowAct(paletteRows("seat", facts({ presets, names }))[1]), null);
});
