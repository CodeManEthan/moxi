import assert from "node:assert/strict";
import test from "node:test";

import {
  bgWords, chatOnly, chatPressed, countsOf, DEFAULT_LEVELS, deliveryWords, firstLine, freshKeys, hideOnly, hooksPath, hookWords,
  JUST_THE_CHAT, keptAmong, keptCut, KINDS, kindOf, parseKept, LEVEL_CHOICES, levelOf, loadedFrom, mailKind, mailPath, namedPath, openQuestions, parseLevels, parseMailPage, parseNamed,
  parseOperators, roundNowWords, roundWords, SHOW_EVERYTHING, showOnly, spanBounds, startHooksOf, startWords, threadOf,
  toolsWords, toWords,
} from "../src/activity.ts";
import { itemOf } from "../src/views.ts";

let line = 0;
const row = (kind, fields = {}) => ({ kind, raw_kind: kind, at: { line: ++line, offset: line * 100 }, unknown: [], ...fields });
const say = (writer, role, text, time, fields = {}) => row("message", { role, text, writer, time, ...fields });
const facts = (rows, over = {}) => ({
  rows, items: rows.map(itemOf), atStart: false, startHooks: null, kept: null, mail: null, operators: new Set(["you@desk"]),
  named: null, subagents: null, ...over,
});
const mail = (id, at, author, to, over = {}) => ({
  message_id: id, at, author, author_tier: "agent", to, posture: null, text: `text ${id}`, withdrawn: false, rows: [], ...over,
});
const span = (qualified, from, until = null) => ({ qualified, from, until });

test("the kinds start at A2's levels: mail, hooks and background as one line, For you and rounds as cards", () => {
  assert.deepEqual([...KINDS], ["mail", "foryou", "round", "hook", "bg"]);
  assert.deepEqual(DEFAULT_LEVELS, { mail: "minimal", foryou: "shown", round: "shown", hook: "minimal", bg: "minimal" });
});

test("messages are yours or the agent's by who wrote them, and the records between fold as tool calls", () => {
  const rows = [
    say("person", "user", "do it", 100, { turn_id: "p1" }),
    say("model", "assistant", "on it", 101),
    row("tool_call", { name: "Read", summary: "Read a.ts", writer: "model", time: 102 }),
    row("tool_result", { size_bytes: 5, time: 103 }),
    row("tool_call", { name: "Edit", summary: "Edit a.ts", writer: "model", time: 104 }),
    row("request", { model: "m", time: 104 }),
    say("model", "assistant", "done", 105),
    row("marker", { marker: "turn_end", duration_ms: 1200, time: 106 }),
    row("marker", { marker: "compaction", time: 107 }),
  ];
  const thread = threadOf(facts(rows));
  assert.deepEqual(thread.map((item) => item.type), ["record", "record", "tools", "record", "tools", "record"]);
  assert.deepEqual(thread.filter((item) => item.type === "record").map((item) => item.who), ["you", "agent", "agent", null]);
  const tools = thread[2];
  assert.equal(tools.calls, 2);
  assert.equal(toolsWords(tools.calls, tools.items.length), "2 tool calls");
  assert.equal(toolsWords(thread[4].calls, thread[4].items.length), "1 record");
  assert.equal(toolsWords(1, 3), "1 tool call");
  assert.ok(thread.every((item) => kindOf(item) === null));
});

test("a hook record and a message a hook wrote are Hooks items, and a hook splits a run of tool calls", () => {
  const rows = [
    say("person", "user", "go", 100, { turn_id: "p1" }),
    row("tool_call", { name: "Bash", writer: "model", time: 101 }),
    row("hook", { event: "PreToolUse", label: "PreToolUse:Bash", outcome: "refused", text: "no", text_bytes: 2, time: 102 }),
    row("tool_call", { name: "Bash", writer: "model", time: 103 }),
    say("hook", "user", "mail for you", 104),
  ];
  const thread = threadOf(facts(rows));
  assert.deepEqual(thread.map((item) => item.type), ["record", "tools", "hook", "tools", "delivered"]);
  assert.equal(kindOf(thread[2]), "hook");
  assert.equal(kindOf(thread[4]), "hook");
  assert.equal(hookWords(thread[2].row), "PreToolUse:Bash refused");
  assert.equal(hookWords({ event: "UserPromptSubmit", label: null, outcome: "added", text_bytes: 8400 }), "UserPromptSubmit added 8.2 KB");
});

test("at the session's start its start hooks are one item first, in place of the hook records before the first turn", () => {
  const hooks = [{ time: 90, event: "SessionStart", label: "SessionStart", outcome: "added", text: "a", text_bytes: 6000, truncated: false },
                 { time: 91, event: "SessionStart", label: "SessionStart", outcome: "added", text: "b", text_bytes: 2400, truncated: false }];
  const rows = [
    row("hook", { event: "SessionStart", outcome: "added", text: "a", text_bytes: 6000, time: 90 }),
    row("hook", { event: "SessionStart", outcome: "added", text: "b", text_bytes: 2400, time: 91 }),
    say("person", "user", "go", 100, { turn_id: "p1" }),
    row("hook", { event: "UserPromptSubmit", outcome: "added", text: "c", text_bytes: 10, time: 100, turn_id: "p1" }),
  ];
  const at = threadOf(facts(rows, { atStart: true, startHooks: hooks }));
  assert.deepEqual(at.map((item) => item.type), ["start", "record", "hook"]);
  assert.equal(startWords(at[0].hooks), "Before turn 1, hooks gave the agent 2 injections · 8.2 KB");
  // Not at the start, or with no start hooks read, each hook record is its own item.
  assert.deepEqual(threadOf(facts(rows)).map((item) => item.type), ["hook", "hook", "record", "hook"]);
  assert.deepEqual(threadOf(facts(rows, { atStart: true })).map((item) => item.type), ["hook", "hook", "record", "hook"]);
  assert.deepEqual(startHooksOf({ start_hooks: hooks }).map((hook) => hook.text_bytes), [6000, 2400]);
  assert.equal(startHooksOf({ start_hooks: null }), null);
});

test("start hooks that carry the first turn's id are still only the start item, and a later hook with the same text is its own item", () => {
  const hooks = [{ time: 90, event: null, label: null, outcome: "added", text: "ctx", text_bytes: 3, truncated: false }];
  const rows = [
    row("marker", { marker: "turn_start", time: 89, turn_id: "t1" }),
    row("hook", { outcome: "added", text: "ctx", text_bytes: 3, time: 90, turn_id: "t1" }),
    say("person", "user", "go", 100, { turn_id: "t1" }),
    say("model", "assistant", "done", 101, { turn_id: "t1" }),
    row("hook", { outcome: "added", text: "ctx", text_bytes: 3, time: 200, turn_id: "t2" }),
  ];
  const thread = threadOf(facts(rows, { atStart: true, startHooks: hooks }));
  assert.deepEqual(thread.map((item) => item.type), ["start", "tools", "record", "record", "hook"]);
  assert.equal(thread[4].row.time, 200);
});

const kept = (callId, at, over = {}) => ({
  at, event: "tool.execute.before", tool: "bash", tool_use_id: callId, outcome: "refused", text: "no", text_bytes: 2, ...over,
});

test("a hook result turns kept follows its call's result, or its call where no result is read, and splits the run", () => {
  const rows = [
    say("person", "user", "go", 100, { turn_id: "p1" }),
    row("tool_call", { name: "bash", call_id: "c1", writer: "model", time: 101 }),
    row("tool_result", { call_id: "c1", is_error: true, time: 102 }),
    row("tool_call", { name: "read", call_id: "c2", writer: "model", time: 103 }),
    row("tool_result", { call_id: "c2", time: 104 }),
    row("tool_call", { name: "bash", call_id: "c3", writer: "model", time: 105 }),
    say("model", "assistant", "done", 106),
  ];
  const thread = threadOf(facts(rows, { kept: [kept("c1", 101.5), kept("c3", 105.5)] }));
  assert.deepEqual(thread.map((item) => item.type), ["record", "tools", "kept", "tools", "kept", "record"]);
  assert.deepEqual(thread[1].items.map((item) => item.type), ["call", "result"]);
  assert.deepEqual(thread[3].items.map((item) => item.type), ["call", "result", "call"]);
  assert.equal(kindOf(thread[2]), "hook");
  assert.equal(thread[2].key, "kept:c1:101.5");
  assert.equal(countsOf(thread).hook, 2);
});

test("a kept hook result whose call isn't read is placed by its time inside the records' span, and none before it", () => {
  const rows = [say("person", "user", "go", 100, { turn_id: "p1" }), say("model", "assistant", "done", 110)];
  const thread = threadOf(facts(rows, { kept: [kept("gone", 90), kept("c9", 105)] }));
  assert.deepEqual(thread.map((item) => item.type), ["record", "kept", "record"]);
  assert.equal(thread[1].hook.tool_use_id, "c9");
  assert.deepEqual(threadOf(facts(rows, { kept: [] })).map((item) => item.type), ["record", "record"]);
});

test("a page that draws its records as they are places kept hook results as the thread does, unfolded", () => {
  const rows = [
    say("person", "user", "go", 100, { turn_id: "p1" }),
    row("tool_call", { name: "bash", call_id: "c1", writer: "model", time: 101 }),
    row("tool_result", { call_id: "c1", is_error: true, time: 102 }),
    say("model", "assistant", "done", 110),
  ];
  const items = rows.map(itemOf);
  const out = keptAmong(rows, items, [kept("c1", 101.5), kept("lost", 105), kept("old", 50), kept("late", 200)]);
  assert.deepEqual(out.map((item) => (item.type === "kept" ? item.hook.tool_use_id : item.item.type)),
                   ["message", "call", "result", "c1", "lost", "message", "late"]);
  assert.ok(out.filter((item) => item.type === "kept").every((item) => kindOf(item) === "hook"));
});

test("turns' kept hook results are read since a time, and an answer that isn't one gives nothing", () => {
  assert.equal(hooksPath("opencode", "ses_1", 100.5), "api/hooks?harness=opencode&session_id=ses_1&since=100.5");
  assert.equal(hooksPath("opencode", "a b", null), "api/hooks?harness=opencode&session_id=a+b");
  const record = { at: 5, harness: "opencode", session_id: "s", agent_id: null, event: "tool.execute.before", tool: "bash",
                   tool_use_id: "c1", outcome: "refused", text: "no", text_bytes: 2 };
  assert.deepEqual(parseKept({ records: [record, { ...record, at: "x" }, { ...record, tool_use_id: null }] }),
                   [{ at: 5, event: "tool.execute.before", tool: "bash", tool_use_id: "c1", outcome: "refused", text: "no",
                      text_bytes: 2 }]);
  assert.equal(parseKept({ records: [{ ...record, text: null }] })[0].text, null);
  assert.equal(parseKept({ state: "error" }), null);
  assert.equal(parseKept(null), null);
});

test("a kept refusal names its tool, and a cut text says where it was cut and how big it was", () => {
  assert.equal(hookWords(kept("c1", 1)), "tool.execute.before refused bash");
  assert.equal(hookWords({ ...kept("c1", 1), tool: null }), "tool.execute.before refused");
  assert.equal(keptCut(kept("c1", 1)), null);
  const text = "é".repeat(8000);
  assert.equal(keptCut(kept("c1", 1, { text, text_bytes: 20_000 })), "cut at 8,000 characters of 19.5 KB");
  assert.equal(keptCut(kept("c1", 1, { text: null, text_bytes: 12_700 })), null);
});

test("mail is drawn by time among the records, only inside its span and the records' span", () => {
  const rows = [say("person", "user", "a", 100, { turn_id: "p1" }), say("model", "assistant", "b", 200), say("person", "user", "c", 300)];
  const messages = [
    mail("1", 50, "lead@x", ["builder-1@atlas"]),     // before the oldest record: left out
    mail("2", 150, "lead@x", ["builder-1@atlas"]),
    mail("3", 250, "builder-1@atlas", ["operator"]),
    mail("4", 260, "you@desk", ["builder-1@atlas"], { author_tier: "operator" }),
    mail("5", 400, "lead@x", ["builder-1@atlas"]),    // after the span ended: left out
  ];
  const thread = threadOf(facts(rows, { mail: [{ span: span("builder-1@atlas", 0, 350), messages }] }));
  assert.deepEqual(thread.map((item) => item.key.startsWith("mail:") ? `${item.type}:${item.mail.message_id}` : item.type),
                   ["record", "mail:2", "record", "mail:3", "yours:4", "record"]);
  assert.equal(thread[3].kind, "foryou");
  assert.equal(thread[1].kind, "mail");
});

test("which mail is whose: yours, for you, or agent mail", () => {
  const ops = new Set(["you@desk"]);
  assert.equal(mailKind(mail("1", 1, "you@desk", ["a"]), "a", ops), "yours");
  assert.equal(mailKind(mail("1", 1, "x", ["a"], { author_tier: "operator" }), "a", ops), "yours");
  assert.equal(mailKind(mail("1", 1, "a", ["you@desk"]), "a", ops), "foryou");
  assert.equal(mailKind(mail("1", 1, "a", ["operator"]), "a", ops), "foryou");
  assert.equal(mailKind(mail("1", 1, "a", ["lead"]), "a", ops), "mail");
  assert.equal(mailKind(mail("1", 1, "lead", ["a"]), "a", ops), "mail");
  assert.equal(toWords(mail("1", 1, "a", ["lead", "operator"]), ops), "lead, you");
});

test("how a message of yours was delivered, from comms' rows", () => {
  const m = (rows, over = {}) => mail("1", 1, "you", ["a"], { rows, ...over });
  assert.equal(deliveryWords(m([]), "a"), "delivered");
  assert.equal(deliveryWords(m([{ qualified: "a", state: "waiting", held: false }]), "a"), "waiting");
  assert.equal(deliveryWords(m([{ qualified: "a", state: "waiting", held: true }]), "a"), "waiting, held for its next turn");
  assert.equal(deliveryWords(m([{ qualified: "a", state: "handed", held: false }]), "a"), "in its session, read when the turn ends");
  assert.equal(deliveryWords(m([{ qualified: "a", state: "expired", held: false }]), "a"), "not delivered: expired");
  assert.equal(deliveryWords(m([], { withdrawn: true }), "a"), "taken back");
});

test("rounds' events are one item each, the newest of each round marked, and questions show at every level", () => {
  const rows = [say("person", "user", "a", 100, { turn_id: "p1" }), say("model", "assistant", "b", 300)];
  const named = {
    events: [{ round: "atlas/r1", stage: "B1", step: "build", at: 150, words: "commissioned" },
             { round: "atlas/r1", stage: "B1", step: "check", at: 250, words: "check running" },
             { round: "atlas/r2", stage: null, step: null, at: 260, words: "round opened" }],
    questions: [{ holder: "atlas/r2", id: "Q1", text: "Which?", at: 270 }],
  };
  const thread = threadOf(facts(rows, { named: [{ span: span("lead", 0), named }, { span: span("lead", 0, 10), named }] }));
  const rounds = thread.filter((item) => item.type === "round");
  // The second span ended before these events: they are its read's only where they fall in it.
  assert.deepEqual(rounds.map((item) => [item.event.words, item.newest]),
                   [["commissioned", false], ["check running", true], ["round opened", true]]);
  assert.deepEqual(thread.map((item) => item.type), ["record", "round", "round", "round", "question", "record"]);
  assert.equal(thread.filter((item) => item.type === "question").length, 1);
  assert.equal(kindOf(thread.find((item) => item.type === "question")), null);
  // A question carries the name of the span it was asked in, where its answers go.
  assert.equal(thread.find((item) => item.type === "question").name, "lead");
  assert.equal(roundWords(named.events[1]), "atlas/r1 B1 · check running");
  assert.equal(roundWords(named.events[2]), "atlas/r2 · round opened");
});

test("a round card keeps its key when earlier records bring in older events, and an event said twice is one card", () => {
  const events = [{ round: "atlas/r1", stage: "B1", step: "build", at: 150, words: "commissioned" },
                  { round: "atlas/r1", stage: "B1", step: "check", at: 250, words: "check running" }];
  const named = [{ span: span("lead", 0), named: { events, questions: [] } }];
  const later = [say("person", "user", "a", 200, { turn_id: "p1" }), say("model", "assistant", "b", 300)];
  const earlier = [say("person", "user", "z", 100, { turn_id: "p0" }), ...later];
  const keys = (rows, over = named) => threadOf(facts(rows, { named: over })).filter((item) => item.type === "round")
    .map((item) => item.key);
  const [shown] = keys(later);
  assert.equal(keys(earlier)[1], shown);
  assert.equal(keys(earlier).length, 2);
  const twice = [{ span: span("lead", 0), named: { events: [...events, { ...events[1] }], questions: [] } }];
  assert.deepEqual(keys(earlier, twice), keys(earlier));
});

test("only an item drawn for the first time, and no older than the first drawing, is new", () => {
  const item = (key, at) => ({ type: "record", key, at, item: null, who: null });
  const items = [item("old", 50), item("untimed", null), item("seen", 150), item("new", 210), item("edge", 100)];
  assert.deepEqual([...freshKeys(items, null, 100)], []);
  assert.deepEqual([...freshKeys(items, new Set(["seen"]), 100)].sort(), ["edge", "new"]);
  assert.deepEqual([...freshKeys(items, new Set(["seen"]), null)].sort(), ["edge", "new", "old", "untimed"]);
});

test("what a read brings the first time it is drawn is not new; what a later read adds is", () => {
  const item = (type, key, at) => ({ type, key, at });
  const items = [item("record", "r", 210), item("mail", "mail:1", 220), item("yours", "mail:2", 230),
                 item("round", "round:a", 240), item("question", "q:a", 250)];
  const seen = new Set();
  assert.deepEqual([...freshKeys(items, seen, 100, new Set(["mail", "yours", "round", "question"]))], ["r"]);
  assert.deepEqual([...freshKeys(items, seen, 100, new Set(["round", "question"]))], ["r", "mail:1", "mail:2"]);
  assert.deepEqual([...freshKeys(items, seen, 100)], ["r", "mail:1", "mail:2", "round:a", "q:a"]);
  const hooks = [item("record", "r", 210), item("kept", "kept:c1:220", 220)];
  assert.deepEqual([...freshKeys(hooks, seen, 100, new Set(["kept"]))], ["r"]);
});

test("a subagent's start and end are Background items where the harness says them", () => {
  const rows = [say("person", "user", "a", 100, { turn_id: "p1" }), say("model", "assistant", "b", 300)];
  const agent = { agent_id: "a1", session: "s", agent: "a1", route: "claude/s/a1", path: null, size: null, unknown: [],
                  agent_type: "Explore", description: "Read the logs", started: 150, last_at: 200,
                  ended: { at: 210, status: "completed" } };
  const early = { ...agent, agent_id: "a0", started: 10, ended: null };
  const thread = threadOf(facts(rows, { subagents: [agent, early] }));
  assert.deepEqual(thread.map((item) => item.type), ["record", "bg", "bg", "record"]);
  assert.equal(bgWords(agent, false), "Subagent started · Explore · Read the logs");
  assert.equal(bgWords(agent, true), "Subagent finished · Explore · completed");
  assert.equal(bgWords({ ...agent, agent_type: null, ended: { at: 1, status: null } }, true), "Subagent finished · subagent");
});

test("comms' and rounds' answers are read, and one that isn't up gives nothing", () => {
  assert.equal(mailPath("builder-1@atlas"), "api/thread?a=builder-1%40atlas&limit=100");
  assert.equal(mailPath("b", "42"), "api/thread?a=b&limit=100&before=42");
  const page = parseMailPage({ state: "up", messages: [mail("2", 20, "a", ["b"]), mail("1", 10, "a", ["b"])], earlier: { count: 3, first_at: 1 } });
  assert.deepEqual(page.messages.map((one) => one.message_id), ["1", "2"]);
  assert.equal(page.more, true);
  assert.equal(parseMailPage({ state: "error", messages: [] }), null);
  assert.equal(parseMailPage({ state: "up", messages: [{ message_id: 1 }] }), null);
  assert.deepEqual(parseOperators({ state: "up", operator_names: ["operator", "you@desk"] }), ["operator", "you@desk"]);
  assert.equal(parseOperators({ state: "error", operator_names: ["operator"] }), null);
  assert.equal(namedPath("lead", 0, 60), "api/name?name=lead&since=1970-01-01T00%3A00%3A00.000Z&until=1970-01-01T00%3A01%3A00.000Z");
  assert.equal(namedPath("lead", 0, null), "api/name?name=lead&since=1970-01-01T00%3A00%3A00.000Z");
  const named = parseNamed({ state: "up", events: [{ round: "a/b", stage: "", step: "x", at: "1970-01-01T00:01:00Z", words: "w" },
                                                   { round: "a/b", at: "not a time" }],
                             questions: [{ holder: "a/b", id: "Q1", text: "t", at: "1970-01-01T00:02:00+00:00" }] });
  assert.deepEqual(named.events, [{ round: "a/b", stage: null, step: "x", at: 60, words: "w" }]);
  assert.deepEqual(named.questions, [{ holder: "a/b", id: "Q1", text: "t", at: 120 }]);
  assert.equal(parseNamed({ state: "error", events: [], questions: [] }), null);
});

for (const [name, fields, expected] of [
  ["quotes and a question", { said: ["Yes, B first."], asked: "Which lands first, A or B?" },
    'text 1\nQuotes you: "Yes, B first." Asked: "Which lands first, A or B?"'],
  ["two quotes without a question", { said: ["B first.", "Then A."] }, 'text 1\nQuotes you: "B first." "Then A."'],
  ["quotes that repeat the message", { text: "B first.", said: null, asked: null }, "B first."],
  ["only a words line", { text: "", said: ["Please send the draft."], asked: null }, 'Quotes you: "Please send the draft."'],
  ["no words line", { said: null, asked: null }, "text 1"],
  ["the operator's own words", { author_tier: "operator", said: ["B first."] }, 'text 1\nYour words: "B first."'],
  ["an older comms", { text: 'B first.\n::words {"said":["B first."]}' }, 'B first.\n::words {"said":["B first."]}'],
  ["a non-array of quotes", { said: "B first.", asked: "Which first?" }, "text 1"],
  ["an invalid question and an invalid quote", { said: [1, "B first."], asked: ["Which first?"] },
    'text 1\nQuotes you: "B first."'],
  ["hidden text", { text: null, said: ["B first."], asked: "Which first?" }, null],
]) {
  test(`comms' mail text with ${name}`, () => {
    const page = parseMailPage({ state: "up", messages: [mail("1", 10, "a", ["b"], fields)] });
    assert.equal(page?.messages[0].text, expected);
  });
}

test("a span's read runs from the later of its start and the oldest record, and a span ended before it is not read", () => {
  assert.deepEqual(spanBounds(span("a", 10, null), 50), { since: 50, until: null });
  assert.deepEqual(spanBounds(span("a", 100, 200), 50), { since: 100, until: 200 });
  assert.equal(spanBounds(span("a", 10, 40), 50), null);
  assert.equal(loadedFrom([row("other"), row("message", { time: 7 })]), 7);
  assert.equal(loadedFrom([]), null);
});

test("a first line is the first line with words, cut", () => {
  assert.equal(firstLine("\n  \nhello\nworld"), "hello");
  assert.equal(firstLine("x".repeat(200), 10), `${"x".repeat(9)}…`);
  assert.equal(firstLine(null), "");
});

test("the levels kept in the browser are read kind by kind, with the defaults for what they don't say", () => {
  assert.deepEqual(parseLevels(null), DEFAULT_LEVELS);
  assert.deepEqual(parseLevels("not json"), DEFAULT_LEVELS);
  assert.deepEqual(parseLevels("[1]"), DEFAULT_LEVELS);
  assert.deepEqual(parseLevels(JSON.stringify({ mail: "hidden", round: "loud", bg: "shown", other: "hidden" })),
                   { ...DEFAULT_LEVELS, mail: "hidden", bg: "shown" });
  // A read never hands back the defaults themselves to be changed.
  assert.notEqual(parseLevels(null), DEFAULT_LEVELS);
});

test("Just the chat hides every kind, and once all are hidden the press shows every kind", () => {
  assert.equal(chatOnly(DEFAULT_LEVELS), false);
  const chat = chatPressed(DEFAULT_LEVELS);
  assert.deepEqual(Object.values(chat), ["hidden", "hidden", "hidden", "hidden", "hidden"]);
  assert.equal(chatOnly(chat), true);
  assert.deepEqual(Object.values(chatPressed(chat)), ["shown", "shown", "shown", "shown", "shown"]);
  assert.equal(JUST_THE_CHAT, "Just the chat");
  assert.equal(SHOW_EVERYTHING, "Show everything");
});

test("Show only keeps one kind at its level, shown where it was hidden, and hides the rest", () => {
  const levels = { mail: "minimal", foryou: "hidden", round: "shown", hook: "hidden", bg: "minimal" };
  assert.deepEqual(showOnly(levels, "mail"), { mail: "minimal", foryou: "hidden", round: "hidden", hook: "hidden", bg: "hidden" });
  assert.deepEqual(showOnly(levels, "foryou"), { mail: "hidden", foryou: "shown", round: "hidden", hook: "hidden", bg: "hidden" });
  // The levels it was given are left as they were.
  assert.equal(levels.round, "shown");
});

test("Hide only hides one kind, shows every other hidden kind and keeps the rest at their levels", () => {
  const levels = { mail: "minimal", foryou: "hidden", round: "shown", hook: "hidden", bg: "minimal" };
  assert.deepEqual(hideOnly(levels, "mail"), { mail: "hidden", foryou: "shown", round: "shown", hook: "shown", bg: "minimal" });
  assert.deepEqual(hideOnly(levels, "hook"), { mail: "minimal", foryou: "shown", round: "shown", hook: "hidden", bg: "minimal" });
  assert.equal(levels.foryou, "hidden");
});

test("the Levels switch offers the three levels in order, and only those are read back", () => {
  assert.deepEqual(LEVEL_CHOICES.map((choice) => [choice.level, choice.words]),
                   [["hidden", "Hidden"], ["minimal", "Minimal"], ["shown", "Shown"]]);
  assert.equal(levelOf("minimal"), "minimal");
  assert.equal(levelOf("loud"), null);
  assert.equal(levelOf(""), null);
});

test("the Activity line counts the thread's items by kind, and the chat and questions count under none", () => {
  const rows = [say("person", "user", "ask", 100), row("hook", { time: 101, event: "Stop", outcome: "refused" }),
                say("model", "assistant", "reply", 110)];
  const items = threadOf(facts(rows, {
    mail: [{ span: span("b", 0), messages: [mail("1", 102, "a", ["b"]), mail("2", 103, "b", ["operator"]),
                                           mail("3", 104, "you@desk", ["b"])] }],
    named: [{ span: span("b", 0), named: { rounds: [], events: [{ round: "a/r", stage: null, step: null, at: 105, words: "" }],
                                           questions: [{ holder: "a/r", id: "Q1", text: null, at: 106 }] } }],
  }));
  assert.deepEqual(countsOf(items), { mail: 1, foryou: 1, round: 1, hook: 1, bg: 0 });
});

test("rounds' read of a name gives the step of each round it is on, and its open questions once each", () => {
  const named = parseNamed({ state: "up", events: [], questions: [], rounds: [
    { round: "atlas/tooltips", step: { step: "build", stage: "B1", state: "waiting" }, ended: null },
    { round: "atlas/menus", step: { step: "design", stage: "", state: "" }, ended: null },
    { round: "atlas/old", step: { step: "land", stage: "B2", state: "done" }, ended: { how: "finished", at: "x" } },
    { round: "atlas/none", step: null, ended: null },
  ] });
  assert.deepEqual(named.rounds.map((one) => one.step === null), [false, false, true, true]);
  assert.equal(roundNowWords(named.rounds), "atlas/tooltips B1 · build, waiting; atlas/menus · design");
  assert.equal(roundNowWords([]), null);
  assert.deepEqual(parseNamed({ state: "up", events: [], questions: [] }).rounds, []);
  const q = (holder, id) => ({ holder, id, text: null, at: 1 });
  assert.deepEqual(openQuestions([{ named: { rounds: [], events: [], questions: [q("a/r", "Q1"), q("a/r", "Q2")] } },
                                  { named: { rounds: [], events: [], questions: [q("a/r", "Q1")] } }])
                     .map((one) => one.id), ["Q1", "Q2"]);
});
