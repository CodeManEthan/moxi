import assert from "node:assert/strict";
import test from "node:test";

import {
  actVisibility, mergeChat, parseChat, parseInteraction, parseLiveSessions,
  parseOptions, questionFields,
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
  assert.equal(parseOptions({ options: ["not json"] }), null);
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
    ["colour", "enum", false],
  ]);
  assert.deepEqual(fields.at(-1).options, ["blue", "green"]);
});

test("acts follow the live capabilities and release uses the newest chat turn id", () => {
  const live = { harness: "codex", session_id: "s-1", turn_open: true,
    capabilities: ["chat", "cancel", "turn-end", "steer"] };
  const items = [item("a", 1, 1, { turn_id: "turn-1" }), item("b", 2, 2, { turn_id: "turn-2" })];
  assert.deepEqual(actVisibility(live, items), {
    send: true, next: true, interrupt: true, cancel: true, release: true, turnId: "turn-2",
  });
  assert.equal(actVisibility({ ...live, turn_open: false }, items).release, false);
  assert.equal(actVisibility({ ...live, capabilities: ["chat"] }, items).interrupt, false);
});
