import assert from "node:assert/strict";
import test from "node:test";

import {
  agentCard, ALL_SKILLS, cardHelpers, cardLabel, cardRows, cardState, skillsText,
} from "../src/agent-card-model.ts";
import { parsePresets } from "../src/panel.ts";
import { BY_DEFAULT_COUNT, CAN_DO_HARM, FROM_LAST_COUNT, optionsLabel, optionsWord } from "../src/options-model.ts";
import { HELD_OUTSIDE, namesLine, NO_HELD_PLACES, NOT_RUNNING, parseHeldPlaces, presetOff, STANDING } from "../src/preset-model.ts";
import { parseAgentNames } from "../src/prompt-model.ts";

/** A catalog field as the page server sends one. */
const field = (name, extra = {}) => ({
  name, type: "string", default: "", values: null, doc: `About ${name}.`, hidden: false, posture: false,
  group: null, sub: null, label: null, danger: [], carry: true, modes: [], shown: true, typed: true, ...extra,
});

const MODEL = field("model", { group: "model", label: "Model" });
const EFFORT = field("effort", { type: "enum", values: ["low", "high"], group: "model", label: "Effort" });
const MODE = field("permission_mode", {
  type: "enum", default: "default", values: ["default", "acceptEdits", "bypassPermissions", "plan"], posture: true,
  group: "access", sub: "Mode", label: "Permission mode", danger: ["bypassPermissions"] });
const LIMIT = field("tool_limit", {
  type: "enum", default: "none", values: ["none", "read-only", "listed"], group: "access", sub: "Tools limit",
  label: "Tool limit" });
const LIMIT_LIST = field("tool_limit_list", { type: "list", default: null, group: "access", sub: "Tools limit" });
const SKILLS = field("skills", { type: "list", default: null, group: "tools", sub: "Skills", label: "Skills kept" });
const APPROVAL = field("approval", {
  type: "enum", default: "on-request", values: ["untrusted", "on-request", "never"], posture: true,
  group: "access", sub: "Mode", label: "Approval" });
const SANDBOX = field("sandbox", {
  type: "enum", default: "workspace-write", values: ["read-only", "workspace-write", "danger-full-access"],
  posture: true, group: "access", sub: "Mode", label: "Sandbox", danger: ["danger-full-access"] });
const PI_TOOLS = field("tools", { type: "list", default: null, group: "tools", sub: "Built-in", label: "Tools" });

const CLAUDE = [MODEL, EFFORT, MODE, LIMIT, LIMIT_LIST, SKILLS];
const CODEX = [MODEL, EFFORT, APPROVAL, SANDBOX, SKILLS];
const PI = [MODEL, LIMIT, LIMIT_LIST, PI_TOOLS, SKILLS];

/** `/api/presets`' presets holding `presets`, each `[kind, name, harness, values]`. */
const listed = (...presets) => parsePresets({
  state: "up", detail: null, problems: [],
  presets: presets.map(([kind, name, harness, values]) => ({
    kind, name, harness, values: Object.entries(values).map(([key, value]) =>
      (Array.isArray(value) ? { name: key, value: null, items: value } : { name: key, value, items: null })),
  })),
}).presets;

const entry = (request_id, more = {}) => ({
  request_id, harness: "claude", session_id: `s-${request_id}`, name: request_id, identity: null, seat: null,
  where: { target: "slot", slot: "3", project_key: null, folder: "w" }, started_at: "2026-03-01T10:00:00Z",
  cache: null, waits: null, covered: false, activity: null, ...more });

const names = parseAgentNames({
  state: "up", detail: null, comms: true, checked: true,
  projects: [{ preset: "crew", next: "crew-helper", then: "crew-worker-1", names: [
    { name: "crew-lead", state: "running", source: "lead" },
    { name: "crew-old", state: "taken", source: "associated" },
    { name: "crew-helper", state: "next", source: "pattern" },
    { name: "crew-worker-1", state: "then", source: "pattern" }] }],
  seats: [{ preset: "watcher", identity: "watcher", state: "running" }],
});

const [PLANNER, CREW, BROKEN, WATCHER] = listed(
  ["seat", "planner", "claude", { identity: "planner", instructions_file: "~/planner.md", model: "opus" }],
  ["project", "crew", "claude", { permission_mode: "bypassPermissions" }],
  ["seat", "broken", "claude", { model: "nope" }],
  ["seat", "watcher", "claude", { identity: "watcher" }],
);

const shipped = (name, more = {}) => ({ name, origin: "launcher", user: false, shadows: null, from: null, attachments: 1,
                                        values: [], copy: [], edit: [], ...more });

/** The facts a card is read from, for a Claude form with no rows set. */
const facts = (more = {}) => ({
  name: "planner", choice: { kind: "seat", name: "planner" }, preset: PLANNER, harness: "claude", fields: CLAUDE,
  values: { model: "opus", effort: "high" }, mode: undefined, refused: false, running: [], names: null,
  held: NO_HELD_PLACES, nameLine: null, off: null, children: [], childPresets: [], problems: [], ...more,
});

test("a seat's card names it, says whether it runs and draws the four rows Claude Code has", () => {
  const card = agentCard(facts());
  assert.equal(card.name, "planner");
  assert.deepEqual(card.preset, { kind: "seat", name: "planner" });
  assert.deepEqual([card.state.state, card.state.tail, card.state.holder], [NOT_RUNNING, STANDING, null]);
  assert.deepEqual(card.rows.map((row) => [row.label, row.text]), [
    ["Model", "opus · high"], ["Permissions", "Asks first"], ["Tools", "All tools"], ["Skills", ALL_SKILLS]]);
  assert.deepEqual([card.names, card.off, card.helpers, card.errors, card.refused], [null, null, [], [], false]);
  assert.equal(cardLabel(card.name), "Agent planner");
  // Running in a slot, with its holder for Open.
  const running = [entry("r1", { identity: "planner" })];
  const held = agentCard(facts({ running })).state;
  assert.deepEqual([held.state, held.holder?.request_id], ["running in slot 3", "r1"]);
});

test("a seat comms says is held by a session this launcher did not start says so", () => {
  const card = agentCard(facts({ name: "watcher", choice: { kind: "seat", name: "watcher" }, preset: WATCHER, names }));
  assert.deepEqual([card.state.state, card.state.tail, card.state.holder], ["running", HELD_OUTSIDE, null]);
});

test("a bare name held by a live roster session is running and can open it", () => {
  const held = parseHeldPlaces({ state: "up", rows: [
    { qualified: "visitor", live: true, harness: "claude", session_id: "existing" },
    { qualified: "away", live: false, harness: "claude", session_id: "ended" },
  ] });
  const state = cardState("visitor", null, [], null, held);
  assert.deepEqual(state, {
    state: "running", tail: HELD_OUTSIDE, holder: null, outsidePlace: { module: "sessions", route: "claude/existing" },
  });
  assert.equal(cardState("away", null, [], null, held).state, NOT_RUNNING);
});

test("each row opens its own group, and a harmful permission is marked", () => {
  const rows = cardRows("claude", CLAUDE, { permission_mode: "bypassPermissions" }, undefined);
  const perm = rows.find((row) => row.key === "permissions");
  assert.deepEqual([perm.text, perm.danger, perm.group, perm.sub], ["Doesn't ask", true, "access", "Mode"]);
  assert.deepEqual(rows.map((row) => [row.key, row.group, row.sub]), [
    ["model", "", ""], ["permissions", "access", "Mode"], ["tools", "access", "Tools limit"],
    ["skills", "tools", "Skills"]]);
});

test("which rows each harness has: Codex no Tools, Pi no Permissions and no Skills", () => {
  assert.deepEqual(cardRows("codex", CODEX, { sandbox: "danger-full-access" }, undefined)
    .map((row) => [row.label, row.text, row.danger]), [
    ["Model", "default", false], ["Permissions", "Asks first, can write anywhere", true], ["Skills", ALL_SKILLS, false]]);
  assert.deepEqual(cardRows("pi", PI, { tool_limit: "read-only" }, undefined).map((row) => [row.label, row.text]), [
    ["Model", "default"], ["Tools", "Read-only"]]);
  // A limit on Claude Code composes the permission mode: the Permissions row stands aside, as its chip does.
  assert.deepEqual(cardRows("claude", CLAUDE, { tool_limit: "listed", tool_limit_list: ["Read", "Grep"] }, undefined)
    .map((row) => [row.label, row.text]), [["Model", "default"], ["Tools", "2 tools"], ["Skills", ALL_SKILLS]]);
  // A harness whose form has none of the rows draws none.
  assert.deepEqual(cardRows("opencode", [], {}, undefined), []);
});

test("Skills says All skills for an empty row, else the names kept in order", () => {
  assert.equal(skillsText(null), ALL_SKILLS);
  assert.equal(skillsText([]), ALL_SKILLS);
  assert.equal(skillsText(""), ALL_SKILLS);
  assert.equal(skillsText(["review", "commit"]), "review, commit");
  const rows = cardRows("codex", CODEX, { skills: ["review"] }, undefined);
  assert.equal(rows.find((row) => row.key === "skills").text, "review");
});

test("Pi's card reads thinking only where the launch command takes it", () => {
  const thinking = field("thinking", { type: "enum", default: null, modes: ["cli"] });
  const values = { model: "test/model", thinking: "high" };
  assert.equal(cardRows("pi", [...PI, thinking], values, "cli")[0].text, "test/model · high");
  assert.equal(cardRows("pi", [...PI, thinking], values, "acp")[0].text, "test/model");
  assert.equal(cardRows("pi", [...PI, { ...thinking, needs_absent: true }], values, "cli")[0].text, "test/model");
});

test("a project preset that gives names has them in order, and what it sets off the usual", () => {
  const off = presetOff({ kind: "project", name: "crew" }, CLAUDE, {},
                        [{ name: "permission_mode", label: "Permission mode", source: "preset" }]);
  const nameLine = namesLine(names, { kind: "project", name: "crew" });
  const card = agentCard(facts({ name: "crew-helper", choice: { kind: "project", name: "crew" }, preset: CREW,
                                 values: { permission_mode: "bypassPermissions" }, nameLine, off, names }));
  assert.deepEqual(card.names.map((row) => [row.name, row.state]), [
    ["crew-lead", "running"], ["crew-old", "taken"], ["crew-helper", "next"], ["crew-worker-1", "then"]]);
  assert.equal(card.off.lead, "Preset crew sets");
  assert.deepEqual(card.off.labels, [{ text: "Permission mode", danger: false }]);
  assert.equal(card.state.state, NOT_RUNNING);
  // Without names shown (no comms), or a name set by hand, the card has no names.
  assert.equal(agentCard(facts({ choice: { kind: "project", name: "crew" }, preset: CREW, nameLine: null })).names, null);
  // A seat never has them.
  assert.equal(agentCard(facts({ nameLine })).names, null);
});

test("the helpers a launch starts have Edit, and Copy on a shipped one", () => {
  const children = ["reviewer", "mine", "clash", "gone"];
  const summaries = [shipped("reviewer"), shipped("mine", { origin: "user", user: true }),
                     shipped("clash", { origin: "conflict: a, b" })];
  assert.deepEqual(cardHelpers(children, summaries).map((row) => [row.name, row.acts]), [
    ["reviewer", ["copy", "edit"]], ["mine", ["edit"]], ["clash", []], ["gone", []]]);
  const card = agentCard(facts({ children, childPresets: summaries }));
  assert.deepEqual(card.helpers.map((row) => row.name), children);
});

test("a preset that needs a fix says it in the file's words, beside its rows", () => {
  const problems = [
    { where: "seat.broken", key: "model", problem: "model nope is not known", hint: "pick one of opus, sonnet",
      code: "bad-value", level: "error" },
    { where: "seat.broken", key: "effort", problem: "odd", hint: "", code: "x", level: "warning" },
    { where: "file", key: null, problem: "not TOML", hint: "fix it", code: "bad-file", level: "error" },
  ];
  const card = agentCard(facts({ name: "broken", choice: { kind: "seat", name: "broken" }, preset: BROKEN, problems }));
  assert.deepEqual(card.errors.map((row) => [row.problem, row.hint]), [["model nope is not known", "pick one of opus, sonnet"]]);
  assert.equal(card.rows.length, 4);
});

test("while the form is refused for the preset, the card draws none of its rows", () => {
  const card = agentCard(facts({ refused: true }));
  assert.deepEqual([card.rows, card.refused, card.preset], [[], true, { kind: "seat", name: "planner" }]);
});

test("an agent with no preset has a card without a preset, helpers or what it sets", () => {
  const card = agentCard(facts({ name: "desk-agent", choice: null, preset: null, children: ["reviewer"],
                                 off: { lead: "x", labels: [], tail: "" } }));
  assert.deepEqual([card.preset, card.helpers, card.off, card.names], [null, [], null, null]);
  assert.equal(card.rows.length, 4);
  assert.equal(agentCard(facts({ name: "desk-agent", choice: { kind: "", name: "" }, preset: null })).preset, null);
  assert.deepEqual(cardState("desk-agent", null, [entry("r2", { identity: "desk-agent" })], null, NO_HELD_PLACES).state,
                   "running in slot 3");
});

test("with no agent on there is no card", () => {
  assert.equal(agentCard(facts({ name: "", choice: null, preset: null })), null);
});

test("the Options word counts changed rows and filled values, and a harmful one is said", () => {
  assert.equal(optionsWord(0), "Options");
  assert.equal(optionsWord(2), "Options · 2");
  assert.equal(optionsWord(0, 3), `Options · 3 ${FROM_LAST_COUNT}`);
  assert.equal(optionsWord(1, 3), "Options · 1 · 3 from last launch");
  assert.equal(optionsWord(0, 3, true), `Options · 3 ${BY_DEFAULT_COUNT}`);
  assert.equal(optionsWord(0, 1, true), "Options · 1 by default");
  assert.equal(optionsLabel("Options", "planner", false), "Options, planner");
  assert.equal(optionsLabel("Options · 3 from last launch", "", true), `Options · 3 from last launch, ${CAN_DO_HARM}`);
  assert.equal(optionsLabel("Options · 1", "planner", true), "Options · 1, planner, one can do harm");
  assert.equal(optionsLabel("Options", "", false), "Options");
});
