import assert from "node:assert/strict";
import test from "node:test";

import {
  actVisibility, closedWords, hasUndrawableRequired, mergeChat, parseChat,
  parseInteraction, parseLiveSessions, parseOptions, planEntries, questionErrors,
  questionFields, toolBlocks,
} from "../src/acp-model.ts";

const PERMISSION = {
  interaction: "ask-1", session_id: "s-1", agent_id: null, kind: "permission",
  title: "Run a command", detail: { title: "Shell", kind: "execute", locations: [{ path: "/work" }],
    rawInput: '{"command":"make test"}' },
  options: [
    { option: "once", name: "Allow once", kind: "allow_once" },
    { option: "always", name: "Always allow", kind: "allow_always" },
  ],
  schema: null, turn_id: "turn-1", opened_at: 10, closed_at: null, how: null, by: null,
};

const item = (id, at, cursor, extra = {}) => ({
  id, at, cursor, kind: "message", role: "assistant", text: id, state: null, reason: null,
  by: null, session_id: "s-1", agent_id: null, turn_id: "turn-1", delivery: null,
  event: null, title: null, tool_kind: null, status: null, input: null, content: null,
  locations: [], plan: null, interaction: null, collapsed: null, ...extra,
});

test("interactions keep every permission option and reject malformed marked fields", () => {
  const parsed = parseInteraction(PERMISSION);
  assert.deepEqual(parsed.options.map((one) => one.option), ["once", "always"]);
  assert.deepEqual(parsed.detail.locations, ["/work"]);
  assert.equal(parseInteraction({ ...PERMISSION, detail: { ...PERMISSION.detail, locations: [{}] } }), null);
});

test("chat updates replace by id but stay ordered by creation time", () => {
  const first = parseChat({ session: "s-1", cursor: 2, items: [item("later", 20, 2), item("early", 10, 1)] });
  const update = parseChat({ session: "s-1", cursor: 3, items: [item("early", 10, 3, { text: "finished" })] });
  assert.ok(first && update);
  const merged = mergeChat(first, update);
  assert.deepEqual(merged.items.map((one) => one.id), ["early", "later"]);
  assert.equal(merged.items[0].text, "finished");
  assert.equal(merged.cursor, 3);
});

test("live rows keep only sessions with an id, facts and capabilities", () => {
  const parsed = parseLiveSessions({ sessions: [
    { harness: "codex", session_id: "s-1", capabilities: ["chat", "cancel"], facts: { turn_open: true } },
    { harness: "codex", session_id: null, capabilities: [], facts: { turn_open: false } },
  ] });
  assert.deepEqual(parsed, [{ harness: "codex", session_id: "s-1", capabilities: ["chat", "cancel"], turn_open: true }]);
});

test("mode, model and thought options parse both ACP option shapes", () => {
  const parsed = parseOptions({ options: [
    JSON.stringify({ id: "model", name: "Model", category: "model", currentValue: "fast",
      options: [{ value: "fast", name: "Fast" }, { value: "deep", name: "Deep" }] }),
    JSON.stringify({ id: "mode", name: "Mode", category: "mode", currentValue: "ask",
      options: [{ id: "ask", name: "Ask" }, { id: "code", name: "Code" }] }),
    JSON.stringify({ id: "theme", name: "Theme", category: "appearance", currentValue: "dark",
      options: [{ value: "dark", name: "Dark" }] }),
  ] });
  assert.deepEqual(parsed.map((one) => [one.id, one.options.map((option) => option.value)]),
    [["model", ["fast", "deep"]], ["mode", ["ask", "code"]]]);
  assert.deepEqual(parseOptions({ options: ["not json"] }), []);
});

test("one bad picker row never hides the good ones, and grouped options flatten", () => {
  const parsed = parseOptions({ options: [
    JSON.stringify({ id: "model", name: "Model", category: "model", currentValue: "fast",
      options: [{ group: "Fast", options: [{ value: "fast", name: "Fast" }] },
                { value: "deep", name: "Deep" }] }),
    JSON.stringify({ id: "effort", name: "Effort", currentValue: "low",
      options: [{ value: "low", name: "Low" }] }),
    JSON.stringify({ id: "flag", name: "Flag", category: "mode", type: "boolean",
      currentValue: true }),
    JSON.stringify({ id: "broken", name: "Broken", category: "model", currentValue: "x",
      options: "nope" }),
  ] });
  assert.deepEqual(parsed.map((one) => [one.id, one.options.map((option) => option.value)]),
    [["model", ["fast", "deep"]]]);
});

test("a flat question exposes string, number, boolean and enum fields", () => {
  const fields = questionFields(JSON.stringify({
    type: "object", required: ["name", "count"], properties: {
      name: { type: "string", title: "Name" }, count: { type: "integer", title: "Count" },
      enabled: { type: "boolean", title: "Enabled" },
      colour: { type: "string", title: "Colour", enum: ["blue", "green"] },
      nested: { type: "object", properties: {} },
    },
  }));
  assert.deepEqual(fields.map((field) => [field.name, field.kind, field.required]), [
    ["name", "string", true], ["count", "number", true], ["enabled", "boolean", false],
    ["colour", "enum", false], ["nested", "unsupported", false],
  ]);
  assert.deepEqual(fields.at(-2).options,
    [{ value: "blue", label: "blue" }, { value: "green", label: "green" }]);
});

test("titled enums, limits and an undrawable required field are checked", () => {
  const fields = questionFields(JSON.stringify({
    type: "object", required: ["size", "count", "tags"], properties: {
      size: { title: "Size", oneOf: [{ const: "s", title: "Small" }, { const: "l", title: "Large" }] },
      count: { type: "integer", title: "Count", minimum: 1, maximum: 5 },
      name: { type: "string", title: "Name", minLength: 2, pattern: "^a" },
      tags: { type: "array", title: "Tags", items: { type: "string" } },
    },
  }));
  assert.deepEqual(fields[0].options,
    [{ value: "s", label: "Small" }, { value: "l", label: "Large" }]);
  assert.equal(hasUndrawableRequired(fields), true);
  assert.match(questionErrors(fields, { size: "x", count: 2.5, name: "b" })[0], /Size/);
  assert.match(questionErrors(fields, { size: "s", count: 9, name: "abc" })
    .find((one) => one.includes("Count")), /at most 5/);
  assert.match(questionErrors(fields, { size: "s", count: 2, name: "a" })
    .find((one) => one.includes("Name")), /at least 2/);
  assert.deepEqual(questionErrors(fields.filter((one) => one.name !== "tags"),
    { size: "s", count: 2, name: "ab" }), []);
});

test("plans, tool blocks and closed words read as the design words them", () => {
  assert.deepEqual(planEntries('[{"content":"Step","status":"pending"}]'),
    [{ content: "Step", status: "pending" }]);
  assert.equal(planEntries("not json"), null);
  assert.deepEqual(toolBlocks('[{"type":"diff","path":"a.py","oldText":"x","newText":"y"},'
    + '{"type":"content","content":{"type":"text","text":"hi"}}]'),
    [{ kind: "diff", text: "", path: "a.py", oldText: "x", newText: "y" },
     { kind: "text", text: "hi", path: null, oldText: null, newText: null }]);
  assert.equal(closedWords({ ...PERMISSION, closed_at: 1, how: "answered", by: "socket" }),
    "answered through Moxi");
  assert.equal(closedWords({ ...PERMISSION, closed_at: 1, how: "cancelled", by: "policy" }),
    "cancelled by policy");
});

test("acts follow the live capabilities and release uses the newest chat turn id", () => {
  const live = { harness: "codex", session_id: "s-1", turn_open: true,
    capabilities: ["chat", "cancel", "turn-end", "steer"] };
  const items = [item("a", 1, 1, { turn_id: "turn-1" }), item("b", 2, 2, { turn_id: "turn-2" })];
  assert.deepEqual(actVisibility(live, items, true), {
    send: true, next: true, interrupt: true, cancel: true, release: true, turnId: "turn-2",
  });
  assert.equal(actVisibility(live, items).release, false);
  assert.equal(actVisibility({ ...live, turn_open: false }, items, true).release, false);
  assert.equal(actVisibility({ ...live, capabilities: ["chat"] }, items).interrupt, false);
});
