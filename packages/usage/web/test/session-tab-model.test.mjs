import assert from "node:assert/strict";
import test from "node:test";

import {
  agentLabel, agentLabels, agentsHead, cacheWord, LOWER_BOUND, lowerBound, modelWord, sessionHead, sessionModels,
  sessionsPageRoute, spanWords, tabMap, wentTo,
} from "../src/session-tab-model.ts";
import { COST_SERIES } from "../src/chart-model.ts";
import { timesFor } from "../../../ui/web/src/times.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const TODAY = "2026-11-19";
const at = (text) => Date.parse(`${text.replace(" ", "T")}:00Z`) / 1000;

const sums = (extra = {}) => ({ requests: 1, input: 0, fresh_input: 0, cache_read: 0, cache_write: 0,
  cache_write_1h: 0, output: 0, tokens: 0, unpriced_tokens: 0, unknown_rows: 0, cost: 0,
  complete: true, harness_cost: null, unknown: [], ...extra });
const report = (rows, total = {}, extra = {}) => ({ since: null, until: null, tz: "UTC", filters: [], rows,
  total: sums(total), unpriced_models: [], rules: [], index: { passed: true, last_pass: 1, note: null },
  today: TODAY, ...extra });
const agent = (name, cost, extra = {}) => ({ ...sums({ cost, requests: 2, tokens: 1000 }), unpriced_models: [],
  rules: [], agent: name, kind: name === "main" ? "main" : "subagent", title: "a title the harness wrote",
  model: "claude-opus-5-5", first_ts: at("2026-11-18 20:23"), last_ts: at("2026-11-19 15:16"), ...extra });
const ref = (extra = {}) => ({ harness: "claude", session_id: "s1", name: null, folder: "/home/you/work/moxi",
  started: at("2026-11-18 20:23"), known: true, ...extra });

test("the head names the session, sums its cost and says its folder, models, span and requests", () => {
  const answer = report([
    agent("main", 73.87, { requests: 666 }),
    agent("a1", 200, { model: "claude-sonnet-5-5", requests: 4000, first_ts: at("2026-11-18 20:29") }),
    agent("a2", 60.34, { requests: 689 }),
  ], { cost: 334.21, requests: 5355 });
  const head = sessionHead(answer, ref({ name: "pages-lead" }), "claude", TODAY, UTC);
  assert.equal(head.name, "pages-lead");
  assert.equal(head.cost, "$334.21");
  assert.equal(head.why, null);
  assert.equal(head.meta, "moxi · claude-sonnet-5-5, claude-opus-5-5 · yesterday 20:23 to today 15:16 (18 h 53 m)"
    + " · 5,355 requests, 666 by the main agent");
});

test("an unnamed session's folder is in its name, so the line leaves it out; one agent counts its requests alone", () => {
  const answer = report([agent("main", 2, { requests: 9, last_ts: at("2026-11-18 21:00") })], { cost: 2, requests: 9 });
  const head = sessionHead(answer, ref(), "claude", TODAY, UTC);
  assert.equal(head.name, "moxi · started yesterday 20:23");
  assert.equal(head.meta, "claude-opus-5-5 · yesterday 20:23 to 21:00 (37 m) · 9 requests");
});

test("a launch names the session and its effort joins the line; a cost not whole says why", () => {
  const answer = report([agent("main", 1, { complete: false, unpriced_tokens: 5, unpriced_models: ["m-x"] })],
    { cost: 1, complete: false, unpriced_tokens: 5 }, { unpriced_models: ["m-x"] });
  const head = sessionHead(answer, ref(), "claude", TODAY, UTC, { name: "slot-4", runs: "slot 4", effort: "high" });
  assert.equal(head.name, "slot-4");
  assert.match(head.meta, /^moxi · claude-opus-5-5 · high effort · /);
  assert.equal(head.cost, "at least $1.00");
  assert.notEqual(head.why, null);
});

test("models go dearest first; a span of one moment says when", () => {
  assert.deepEqual(sessionModels([agent("main", 1), agent("a", 5, { model: "m-b" }), agent("b", null, { model: "m-c" })]),
    ["m-b", "claude-opus-5-5", "m-c"]);
  assert.equal(spanWords({ first: at("2026-11-19 09:00"), last: at("2026-11-19 09:00") }, TODAY, UTC), "at today 09:00");
});

const term = (cls, tokens, cost) => ({ class: cls, tokens, cost });
const terms = (split, groups = []) => ({ ...report([{ ...sums(), unpriced_models: [], rules: [], groups }],
  { cache_write: 10, output: 10, cache_read: 10, fresh_input: 10 }), total: { ...sums({ cache_write: 10, output: 10,
  cache_read: 10, fresh_input: 10 }), split, saving: null } });

test("went to lists the classes with a cost, dearest first, each with its share of the bar and the daily chart's shade", () => {
  const went = wentTo(terms([
    { class: "cache_read", tier: null, cost: 182.04 }, { class: "cache_write_5m", tier: null, cost: 50 },
    { class: "cache_write_1h", tier: null, cost: 41.1 }, { class: "output", tier: null, cost: 61.03 },
    { class: "input", tier: "over-200k", cost: 0.04 },
  ]));
  assert.deepEqual(went.classes.map((one) => [one.name, one.cost, one.shade]),
    [["Cache reads", "$182.04", 3], ["Cache create", "$91.10", 2], ["Output", "$61.03", 1], ["Input", "$0.04", 4]]);
  const daily = new Map(COST_SERIES.map((one) => [one.key === "input" ? "fresh_input" : one.key, one.shade]));
  assert.deepEqual(went.classes.map((one) => one.shade), went.classes.map((one) => daily.get(one.key)),
    "each class takes the shade Overview's daily chart gives it");
  assert.ok(Math.abs(went.classes.reduce((sum, one) => sum + one.share, 0) - 1) < 1e-9);
  assert.equal(went.classes[3].tiers?.startsWith("$0.04 at "), true);
  assert.equal(went.harness, null);
});

test("an unpriced class goes last with no share; nothing used is no went-to", () => {
  const went = wentTo(terms([{ class: "output", tier: null, cost: 2 }],
    [{ model: "m-x", terms: [term("cache_read", 50, null)] }]));
  assert.deepEqual(went.classes.map((one) => [one.name, one.cost, one.share]), [["Output", "$2.00", 1], ["Cache reads", "no price", 0]]);
  assert.equal(wentTo({ ...terms([]), rows: [] }), null);
});

test("a subagent is named by its model's word and start, never its id or title", () => {
  assert.equal(modelWord("claude-sonnet-5-5"), "Sonnet");
  assert.equal(modelWord("gpt-5-codex"), "gpt-5-codex");
  assert.equal(modelWord(null), null);
  assert.equal(agentLabel("main", [agent("main", 1)], UTC), "main agent");
  assert.equal(agentLabel("a1", [agent("a1", 1, { model: "claude-sonnet-5-5", first_ts: at("2026-11-18 20:29") })], UTC),
    "Sonnet 20:29");
  assert.equal(agentLabel("a2", [agent("a2", 1, { model: null, first_ts: null })], UTC), "subagent");
  assert.deepEqual([...agentLabels(report([agent("main", 1), agent("x", 1, { model: "m-haiku-1" })]), UTC)],
    [["main", "main agent"], ["x", "Haiku 20:23"]]);
});

test("the subagents' head counts them and sets their cost against the session's", () => {
  const answer = report([agent("main", 73.87), agent("a", 200), agent("a", 60.34, { model: "m-b" }), agent("b", 0)],
    { cost: 334.21 });
  assert.equal(agentsHead(answer), "2 subagents, $260.34 of $334.21");
  assert.equal(agentsHead(report([agent("main", 1)])), null);
});

test("the map sizes cells by cost, names each by its label, and words only what fits", () => {
  const answer = report([agent("main", 70), agent("a1", 30, { model: "claude-sonnet-5-5", first_ts: at("2026-11-18 20:29") })],
    { cost: 100 });
  const map = tabMap(answer, 380, 210, UTC);
  assert.equal(map.measure, "cost");
  const [main, one] = map.cells;
  assert.equal(main.main, true);
  assert.deepEqual(main.words, ["main agent", "$70.00"]);
  assert.equal(one.title, "Sonnet 20:29: $30.00, 30% of the session");
  assert.ok(!map.cells.some((cell) => cell.title.includes("a1")));
  assert.equal(tabMap(report([agent("main", 0, { tokens: 0 })]), 380, 210, UTC), null);
});

test("cache's word: warm until its cold time, cold since it with the resume cost where priced", () => {
  const now = at("2026-11-19 12:00");
  assert.equal(cacheWord(null, null, null, now, TODAY, UTC), null);
  assert.deepEqual(cacheWord({ cold: false, at: now + 23 * 60 }, { tokens: 404_000 }, null, now, TODAY, UTC),
    { cold: false, text: "Warm, cold in 23 m. Resuming now costs nothing extra." });
  assert.equal(cacheWord({ cold: true, at: at("2026-11-19 06:12") }, { tokens: 404_000 }, { dollars: 3.23 }, now,
    TODAY, UTC).text, "Cold since 06:12. Resuming writes 404k tokens back to the cache, about $3.23.");
  assert.equal(cacheWord({ cold: true, at: at("2026-11-18 06:12") }, { tokens: 404_000 }, { dollars: null }, now,
    TODAY, UTC).text, "Cold since yesterday 06:12. Resuming writes 404k tokens back to the cache.");
});

test("Open in Sessions goes to the Sessions page's route for the session", () => {
  assert.equal(sessionsPageRoute("claude", "a b/c"), "claude/a%20b%2Fc");
});

test("a cloud copy's tab says its figures are a lower bound in sessions' words; a local session's says nothing", () => {
  const lacks = ["A cloud copy never holds a subagent's own turns, only the call that started it and its report."];
  assert.deepEqual(lowerBound(report([agent("main", 1)], {}, { lower_bound: lacks })), [LOWER_BOUND, ...lacks]);
  assert.deepEqual(lowerBound(report([agent("main", 1)], {}, { lower_bound: [] })), []);
  // an older server's answer has no such field
  assert.deepEqual(lowerBound(report([agent("main", 1)])), []);
});
