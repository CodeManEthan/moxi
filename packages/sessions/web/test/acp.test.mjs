import assert from "node:assert/strict";
import test from "node:test";

import {
  actVisibility, agentName, callWords, CHAT_UNREADABLE, chatReadNote, closedWords, hasUndrawableRequired,
  mayHaveOutput, mergeChat, parseChat, parseInteraction, parseLiveSessions, parseOptions, planEntries,
  questionErrors, questionFields, phoneAnswers, requestOrigin, toolBlocks,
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

test("a request and a tool row as the gateway sends them stay readable, the paths left out", () => {
  const sent = { ...PERMISSION, title: "Run a command",
    detail: { title: null, kind: "execute", locations: [{ path: null }], rawInput: null },
    options: PERMISSION.options.map((one) => ({ ...one, name: null })) };
  const parsed = parseInteraction(sent);
  assert.deepEqual(parsed.detail.locations, []);
  assert.deepEqual(parsed.options.map((one) => one.name), [null, null]);
  const chat = parseChat({ session: "s-1", cursor: 1, items: [
    item("tool", 1, 1, { kind: "tool", tool_kind: "edit", locations: [{ path: null }], content: null, whole_content: null })] });
  assert.deepEqual([chat.items[0].locations, chat.items[0].content, chat.items[0].whole_content], [[], null, null]);
});

test("a call may have output unless it is pending or has no status", () => {
  assert.deepEqual(["completed", "failed", "in_progress", "unknown", "pending", null].map(mayHaveOutput),
    [true, true, true, true, false, false]);
});

test("the phone's answers go by kind, and leave out one that allows for good, an unknown kind and two that read the same", () => {
  const option = (id, kind) => ({ option: id, name: "a secret", kind });
  assert.deepEqual(phoneAnswers([option("a", "allow_once"), option("b", "reject_once")]),
    { answers: [{ option: "a", words: "Allow once" }, { option: "b", words: "Reject once" }], left: false });
  assert.deepEqual(phoneAnswers([option("a", "allow_once"), option("b", "allow_always"), option("c", "reject_always")]),
    { answers: [{ option: "a", words: "Allow once" }, { option: "c", words: "Reject always" }], left: true });
  assert.deepEqual(phoneAnswers([option("a", "reject_once"), option("b", "reject_once"), option("c", "reject_always")]),
    { answers: [{ option: "c", words: "Reject always" }], left: true });
  assert.deepEqual(phoneAnswers([option("a", "toString"), option("b", "")]), { answers: [], left: true });
  assert.equal(callWords("execute"), "Run a command");
  assert.equal(callWords("toString"), "Use a tool");
  assert.equal(callWords(null), "Use a tool");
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

test("a chat that can't be read says so in place of an empty chat, until a read brings one", () => {
  const chat = parseChat({ session: "s-1", cursor: 1, items: [item("one", 10, 1)] });
  assert.ok(chat);
  assert.equal(chatReadNote(null, null, null), CHAT_UNREADABLE);
  assert.equal(chatReadNote(null, chat, null), null);
  assert.equal(chatReadNote(chat, chat, CHAT_UNREADABLE), null);
  assert.equal(chatReadNote(chat, chat, "The message was not sent."), "The message was not sent.");
  assert.equal(chatReadNote(null, null, "The message was not sent."), CHAT_UNREADABLE);
});

test("live rows keep only sessions with an id, facts and capabilities", () => {
  const parsed = parseLiveSessions({ sessions: [
    { harness: "codex", session_id: "s-1", capabilities: ["chat", "cancel"], facts: { turn_open: true } },
    { harness: "codex", session_id: null, capabilities: [], facts: { turn_open: false } },
  ] });
  assert.deepEqual(parsed, [{ key: null, asks: null, interactions: null,
                              harness: "codex", session_id: "s-1", capabilities: ["chat", "cancel"], turn_open: true,
                              agents: [] }]);
});

test("chat items keep the subagent's id and Moxi's event, both null for the main agent", () => {
  const parsed = parseChat({ session: "s-1", cursor: 3, items: [
    item("main", 1, 1),
    item("sub", 2, 2, { agent_id: "agent-7" }),
    item("retry", 3, 3, { kind: "moxi", agent_id: "agent-7", event: "retry", text: "Retried" }),
  ] });
  assert.deepEqual(parsed.items.map((one) => [one.id, one.agent_id, one.event]),
    [["main", null, null], ["sub", "agent-7", null], ["retry", "agent-7", "retry"]]);
});

const ROW = { harness: "codex", session_id: "s-1", capabilities: ["chat"], facts: { turn_open: false } };

test("live rows read each agent's id and title, and a bad list or entry leaves the row readable", () => {
  const parsed = parseLiveSessions({ sessions: [
    { ...ROW, agents: { complete: true, entries: [
      { id: "agent-1", kind: "subagent", state: "running", final: null, description: "Check the links", parent_id: null },
      { id: "agent-2", kind: "subagent", state: "done", final: true, description: null, parent_id: null },
      { id: 3, kind: "subagent", description: "No text id" },
      "not an entry",
      null,
      { id: "agent-4", description: 12 },
    ] } },
    { ...ROW, session_id: "s-null", agents: null },
    { ...ROW, session_id: "s-absent" },
    { ...ROW, session_id: "s-text", agents: "many" },
    { ...ROW, session_id: "s-entries", agents: { entries: { id: "agent-1" }, complete: true } },
  ] });
  assert.deepEqual(parsed.map((row) => [row.session_id, row.agents]), [
    ["s-1", [{ id: "agent-1", title: "Check the links" }, { id: "agent-2", title: null },
             { id: "agent-4", title: null }]],
    ["s-null", []], ["s-absent", []], ["s-text", []], ["s-entries", []],
  ]);
});

test("a subagent shows by its title, else by its id; the main agent shows by nothing", () => {
  const agents = [{ id: "agent-1", title: "Check the links" }, { id: "agent-2", title: null },
                  { id: "agent-3", title: "" }, { id: "agent-4", title: " \t\n" }];
  assert.equal(agentName(agents, "agent-1"), "Check the links");
  assert.equal(agentName(agents, "agent-2"), "agent-2");
  assert.equal(agentName(agents, "agent-3"), "agent-3");
  assert.equal(agentName(agents, "agent-4"), "agent-4");
  assert.equal(agentName(agents, "agent-9"), "agent-9");
  assert.equal(agentName([], "agent-1"), "agent-1");
  assert.equal(agentName(agents, null), null);
});

test("a waiting request's subagent is named from its own session's row, else from the one row that holds it", () => {
  const live = (session_id, agents) => ({ harness: "codex", session_id, capabilities: [], turn_open: false, agents });
  const ask = (extra) => ({ ...PERMISSION, agent_id: "agent-1", ...extra });
  const sessions = [
    live("s-1", [{ id: "agent-1", title: "Check the links" }]),
    live("s-2", [{ id: "agent-2", title: "Write the notes" }, { id: "agent-1", title: "Elsewhere" }]),
    live("s-3", [{ id: "child-1", title: "Read the logs" }]),
    live("s-4", [{ id: "child-2", title: "One" }]),
    live("s-5", [{ id: "child-2", title: "Two" }]),
  ];
  assert.deepEqual(requestOrigin(sessions, ask({})), { session: sessions[0], agent: "Check the links" });
  assert.equal(requestOrigin(sessions, ask({ agent_id: "agent-9" })).agent, "agent-9");
  assert.deepEqual(requestOrigin(sessions, ask({ session_id: "child-1", agent_id: "child-1" })),
    { session: null, agent: "Read the logs" });
  assert.equal(requestOrigin(sessions, ask({ session_id: "child-2", agent_id: "child-2" })).agent, "child-2");
  assert.equal(requestOrigin(sessions, ask({ session_id: "child-9", agent_id: "child-9" })).agent, "child-9");
  assert.equal(requestOrigin(sessions, ask({ session_id: null, agent_id: "child-1" })).agent, "Read the logs");
  assert.equal(requestOrigin(sessions, ask({ agent_id: null })).agent, null);
  assert.equal(requestOrigin([], ask({})).agent, "agent-1");
});

test("a waiting request with a shared session id shows the subagent id alone", () => {
  const owner = { harness: "opencode", session_id: "s-1", capabilities: [], turn_open: true,
    agents: [{ id: "agent-1", title: "OpenCode agent" }] };
  const other = { ...owner, harness: "grok", agents: [{ id: "agent-1", title: "Grok agent" }] };
  const ask = { ...PERMISSION, agent_id: "agent-1" };
  const unlinked = { session: null, agent: "agent-1" };
  assert.deepEqual(requestOrigin([other, owner], ask), unlinked);
  assert.deepEqual(requestOrigin([other, { ...owner, agents: [] }], ask), unlinked);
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
