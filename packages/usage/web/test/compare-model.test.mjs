import assert from "node:assert/strict";
import test from "node:test";

import { cacheState, compareAddress, parseClocks, scaleRows, sharedScale } from "../src/compare-model.ts";
import { sessionChart } from "../src/opened-session.ts";

const sums = (extra = {}) => ({ requests: 1, input: 0, fresh_input: 0, cache_read: 0, cache_write: 0,
  cache_write_1h: 0, output: 0, tokens: 0, unpriced_tokens: 0, unknown_rows: 0, cost: 0,
  complete: true, harness_cost: null, unknown: [], ...extra });
const report = (rows, total = {}, extra = {}) => ({ since: null, until: null, tz: "UTC", filters: [], rows,
  total: sums(total), unpriced_models: [], rules: [], index: { passed: true, last_pass: 1, note: null }, ...extra });
const request = (n, ts, cost, context) => ({ n, ts, model: "m", tier: null, turn: 1, turn_start: n === 1, context,
  window: 1_000_000, fresh_input: 1, cache_read: 1, cache_write_5m: 0, cache_write_1h: 0, output: 1, unknown: [],
  synthetic: false, cost, split: [] });
const reqs = (rows) => report(rows, {}, { total: { ...sums(), marks: [], turns: 1, claimed_elsewhere: 0,
  copied_marks: 0, marks_known: true } });
const agent = (name, cost, first, last, extra = {}) => ({ ...sums({ cost, requests: 10, output: 100 }),
  unpriced_models: [], rules: [], agent: name, kind: "k", title: null, model: "m", first_ts: first, last_ts: last, ...extra });

test("both sides share the longer span in whole hours, the larger bar and the larger context", () => {
  const a = reqs([request(1, 0, 0.1, 100_000), request(2, 4.4 * 3600, 0.14, 404_000)]);
  const b = reqs([request(1, 0, 0.05, 50_000), request(2, 7.7 * 3600, 0.02, 344_000)]);
  assert.deepEqual(sharedScale(a, b, "cost"), { seconds: 8 * 3600, top: 0.14, context: 404_000 });
  const chart = sessionChart(b, "cost", 470, () => 30, null, undefined, undefined, sharedScale(a, b, "cost"));
  assert.equal(chart.top, "$0.14");
  assert.equal(chart.window, null);
  assert.deepEqual(chart.ceiling.words, "404k");
  assert.deepEqual(chart.labels.map((label) => label.text), ["0 h", "2 h", "4 h", "6 h", "8 h"]);
});

test("On one scale marks the larger figure, and To resume reads cache's word only with cache", () => {
  const side = (id, cost, hours, extra = {}) => ({ harness: "claude", id, requests: null, cache: null,
    session: report([agent("main", cost, 0, hours * 3600), agent("x", 1, 0, 60)], { cost: cost + 1, requests: 20,
      output: 200 }, { context: { tokens: 404_000, window: null, resume: { dollars: 3.23, write: "1h", model: "m",
      reason: null } } }), ...extra });
  const a = side("a", 101.39, 4.4, { cache: { cold: true, coldAt: 0 } });
  const b = side("b", 47.57, 7.7, { cache: { cold: false, coldAt: 10 } });
  const rows = scaleRows(a, b, true);
  assert.deepEqual(rows.map((row) => row.label), ["Cost", "Cost an hour", "Active", "Requests", "Output",
    "Context at the end", "Subagents", "To resume"]);
  assert.deepEqual(rows[0], { key: "cost", label: "Cost", cells: ["$102.39", "$48.57"], larger: 0 });
  assert.equal(rows[2].larger, 1);
  assert.equal(rows[3].larger, null);
  assert.deepEqual(rows[6].cells, ["1, $1.00", "1, $1.00"]);
  assert.deepEqual(rows[7].cells, ["$3.23", "warm, no cost"]);
  assert.equal(scaleRows(a, b, false).length, 7);
});

test("cache's records: warm before last_request + ttl, cold from then; a record without its clock says nothing", () => {
  const records = parseClocks({ state: "up", clocks: [
    { session: "s1", harness: "claude", kind: "warm", last_request: 100, ttl: 3600, warn_before: 60, stale_after: 600 },
    { session: "s2", harness: "claude", kind: "unknown", last_request: null, ttl: null, warn_before: null, stale_after: null },
  ] });
  assert.deepEqual(cacheState(records, { harness: "claude", session: "s1" }, 200), { cold: false, coldAt: 3700 });
  assert.deepEqual(cacheState(records, { harness: "claude", session: "s1" }, 3700), { cold: true, coldAt: 3700 });
  assert.equal(cacheState(records, { harness: "claude", session: "s2" }, 200), null);
  assert.equal(parseClocks({ state: "error" }).size, 0);
  assert.equal(parseClocks(7), null);
  assert.deepEqual(compareAddress({ a: { harness: "h", session: "1" }, b: { harness: "h", session: "2" } }),
    { piece: "compare", a: { harness: "h", session: "1" }, b: { harness: "h", session: "2" } });
});
