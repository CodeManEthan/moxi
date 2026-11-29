import assert from "node:assert/strict";
import test from "node:test";

import {
  cacheOf, dollars, headOf, launchesOf, launchOf, nameOf, nameOfPath, parseSpans, parseUsage, usagePath, usageWords,
} from "../src/thread.ts";

/** A zone the tests can read: UTC, with a 24-hour clock. */
const UTC = {
  clock: (epoch) => new Date(epoch * 1000).toISOString().slice(11, 16),
  day: (epoch) => new Date(epoch * 1000).toISOString().slice(0, 10),
  start: (day) => Date.parse(`${day}T00:00:00Z`) / 1000,
};
const at = (text) => Date.parse(`${text.replace(" ", "T")}:00Z`) / 1000;
const TODAY = "2026-11-08";
const ID = "0190b000-0000-7000-8000-000000000001";

const answer = (over = {}) => ({
  shape: 1, harness: "claude", session: ID, path: "/root/one.jsonl", changed: at("2026-11-08 08:55"), size: 100,
  subagents: [], folder: "/home/alice/code/atlas", started: at("2026-11-08 07:40"), by_program: false, name: null,
  model: "model-1", activity: null, prompt: null, recent: false, more: 0, reply: null, resume: null, today: TODAY,
  home: "/home/alice", prompts: 3, start_hooks: [], ...over,
});
const launch = (over = {}) => ({
  request_id: "r1", harness: "claude", session_id: ID, name: "builder-1", identity: null,
  where: { target: "slot", slot: "2", project_key: "atlas", folder: "/home/alice/code/atlas" },
  started_at: "2026-11-08T07:40:00Z", model: "model-2", effort: "high", cache: null, waits: null, covered: false,
  coverable: null, activity: null, ...over,
});
const FALLBACK = { name: "fix-tooltips", where: "atlas" };

test("the name read asks comms for the session's spans", () => {
  assert.equal(nameOfPath("a b"), "api/name-of?session=a+b");
});

test("spans read newest first, and an answer that is not one gives none", () => {
  const spans = parseSpans({ state: "up", detail: null, spans: [
    { qualified: "atlas-lead@atlas", from: 100, until: 200 },
    { qualified: "builder-1@atlas", from: 300, until: null },
  ] });
  assert.deepEqual(spans.map((span) => span.qualified), ["builder-1@atlas", "atlas-lead@atlas"]);
  assert.equal(parseSpans({ state: "error", detail: "down", spans: [] }), null);
  assert.equal(parseSpans({ state: "up", spans: [{ qualified: "", from: 1, until: null }] }), null);
  assert.equal(parseSpans({ state: "up", spans: [{ qualified: "a", from: "x", until: null }] }), null);
  assert.deepEqual(parseSpans({ state: "up", spans: [] }), []);
});

test("the name is the newest span's, bound while that span is open", () => {
  assert.deepEqual(nameOf([{ qualified: "b", from: 3, until: null }, { qualified: "a", from: 1, until: 2 }]),
                   { name: "b", bound: true });
  assert.deepEqual(nameOf([{ qualified: "a", from: 1, until: 2 }]), { name: "a", bound: false });
  assert.equal(nameOf([]), null);
  assert.equal(nameOf(null), null);
});

test("a session comms never bound heads with the list's name and where", () => {
  const head = headOf({ answer: answer(), spans: [], launch: null, usage: null }, FALLBACK, UTC);
  assert.equal(head.name, "fix-tooltips");
  assert.equal(head.where, "atlas");
  assert.equal(head.bound, null);
  assert.equal(head.session, "claude · model-1 · started today 07:40");
  assert.equal(head.usage, null);
});

test("a bound session heads with comms' name, and a launch's where, model and effort", () => {
  const head = headOf({ answer: answer(), spans: [{ qualified: "builder-1@atlas", from: 1, until: null }],
                        launch: launch(), usage: { cost: 4.125, tokens: 61200, window: 200000 } }, FALLBACK, UTC);
  assert.equal(head.name, "builder-1@atlas");
  assert.deepEqual(head.bound, { now: true });
  assert.equal(head.where, "slot 2 · atlas");
  assert.equal(head.session, "claude · model-2 · effort high · started today 07:40");
  assert.equal(head.usage, "$4.13 · context 61,200 of 200,000 tokens");
});

test("a name held once, with no launch, is placed by the folder", () => {
  const head = headOf({ answer: answer({ model: null, started: null }), spans: [{ qualified: "a", from: 1, until: 2 }],
                        launch: null, usage: null }, FALLBACK, UTC);
  assert.deepEqual(head.bound, { now: false });
  assert.equal(head.where, "atlas");
  assert.equal(head.session, "claude");
});

test("usage's words leave out what usage does not say", () => {
  assert.equal(usageWords({ cost: null, tokens: 10, window: null }), "context 10 tokens");
  assert.equal(usageWords({ cost: 0.001, tokens: null, window: null }), "<$0.01");
  assert.equal(usageWords({ cost: null, tokens: null, window: null }), null);
  assert.equal(dollars(0), "$0.00");
  assert.equal(usagePath("claude", "x"), "api/session?session=x&harness=claude");
  assert.deepEqual(parseUsage({ total: { cost: 1.5 }, context: { tokens: 5, window: 10 } }), { cost: 1.5, tokens: 5, window: 10 });
  assert.deepEqual(parseUsage({ total: { cost: null }, context: null }), { cost: null, tokens: null, window: null });
  assert.equal(parseUsage({ rows: [] }), null);
});

test("launches carry launcher's model and effort, and a failed read gives none", () => {
  const data = { state: "up", detail: null, count: 1, sessions: [launch()] };
  const [one] = launchesOf({ status: 200, data });
  assert.equal(one.model, "model-2");
  assert.equal(one.effort, "high");
  const [bare] = launchesOf({ status: 200, data: { ...data, sessions: [launch({ model: null, effort: "" })] } });
  assert.equal(bare.model, null);
  assert.equal(bare.effort, null);
  assert.equal(launchesOf({ status: 500, data: null }), null);
  assert.equal(launchesOf({ status: 404, data: null }), null);
});

test("the launch holding a session is found by harness and id", () => {
  assert.equal(launchOf([launch()], "claude", ID).name, "builder-1");
  assert.equal(launchOf([launch()], "codex", ID), null);
  assert.equal(launchOf(null, "claude", ID), null);
});

test("the cache line is launcher's fact, else cache's clock", () => {
  const when = (t) => UTC.clock(t);
  const warm = launch({ cache: { state: "warm", until: "2026-11-08T09:00:00Z", estimated: false } });
  assert.equal(cacheOf(warm, null, at("2026-11-08 08:00"), when).value, "warm until 09:00");
  const clock = { harness: "claude", session: ID, kind: "warm", last_request: at("2026-11-08 08:00"), ttl: 300,
                  warn_before: 60, seen_at: at("2026-11-08 08:00"), stale_after: 3600, code: null };
  assert.equal(cacheOf(null, clock, at("2026-11-08 08:01"), when).value, "warm until 08:05");
  assert.equal(cacheOf(launch(), clock, at("2026-11-08 08:06"), when).value, "cold since 08:05");
  assert.equal(cacheOf(null, null, 0, when), null);
});
