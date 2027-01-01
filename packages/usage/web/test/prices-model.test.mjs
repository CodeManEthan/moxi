import assert from "node:assert/strict";
import test from "node:test";

import {
  daySpan, fromWords, modelCosts, modelsHeading, NOT_IN_TABLE, perMillion, pricesChoices, pricesModelsPath, PRICES_RANGE,
  pricesTermsPath, rangeReads, rateRows, unpricedDaysPath, unpricedLine, unpricedSummary,
} from "../src/prices-model.ts";
const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
import { timesFor } from "../../../ui/web/src/times.ts";

const TODAY = "2026-11-20";
const sums = (extra = {}) => ({ requests: 1, input: 0, fresh_input: 0, cache_read: 0, cache_write: 0,
  cache_write_1h: 0, output: 0, tokens: 100, unpriced_tokens: 0, unknown_rows: 0, cost: 0,
  complete: true, harness_cost: null, unknown: [], unpriced_models: [], rules: [], ...extra });
const answer = (rows, extra = {}) => ({ since: null, until: null, tz: "UTC", filters: [], rows, total: sums(),
  unpriced_models: [], rules: [], index: { passed: true, last_pass: 1, note: null }, today: TODAY, ...extra });
const provenance = (extra = {}) => ({ layer: "shipped", step: 2, rule: "exact", row: null, snapshot: null,
  overridden: [], period: null, note: null, filled: [], variant: null, ...extra });
const rate = (model, prices, extra = {}) => ({ model, asked_provider: null, window: null, max_output: null, provider: null,
  tiers: [], unknown: [], input: null, output: null, cache_read: null, cache_write_5m: null, cache_write_1h: null,
  ...prices, provenance: provenance(extra), });
const PRICES = { effective_date: "2026-10-30", rows: 3000, layers: [{ layer: "shipped", date: "2026-10-30", rows: 3000 }],
  overrides: [], problems: [], matched: 0, models: [] };

const LAST_30 = { kind: "30d" };
const ALL = { kind: "all" };
const OWN = { kind: "custom", since: "2026-10-10", until: "2026-11-01" };

test("the range opens at the last 30 days, and its menu is Sessions' and Projects'", () => {
  assert.deepEqual(PRICES_RANGE, LAST_30);
  assert.deepEqual(pricesChoices().map((choice) => choice.label),
                   ["Today", "Last 7 days", "Last 30 days", "Last 90 days", "All time", "From … to"]);
});

test("the reads follow the range: its models, its terms by model, and an unpriced model's days", () => {
  assert.equal(pricesTermsPath(LAST_30, TODAY), "api/terms?by=model&since=2026-10-22&until=2026-11-20");
  assert.equal(pricesTermsPath(ALL, TODAY), "api/terms?by=model");
  assert.equal(pricesTermsPath(OWN, TODAY), "api/terms?by=model&since=2026-10-10&until=2026-11-01");
  assert.equal(pricesModelsPath(LAST_30, TODAY), "api/models?since=2026-10-22&until=2026-11-20");
  assert.equal(pricesModelsPath({ kind: "90d" }, TODAY), "api/models?since=2026-08-23&until=2026-11-20");
  assert.equal(pricesModelsPath(ALL, TODAY), "api/models");
  assert.equal(unpricedDaysPath("m-x", { kind: "today" }, TODAY), "api/daily?model=m-x&since=2026-11-20&until=2026-11-20");
  assert.equal(unpricedDaysPath("m-x", ALL, TODAY), "api/daily?model=m-x");
  assert.equal(unpricedDaysPath("unknown model", LAST_30, TODAY), null, "no read asks for requests that named no model");
});

// A day of the clock's year is worded without its year: the tests that word one set the clock
// to the year their data speaks of.
const DATE_NOW = Date.parse("2026-11-20T12:00:00Z");

test("the Models heading and the unpriced line's total name the range", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  assert.equal(modelsHeading(LAST_30, TODAY, UTC), "Models, last 30 days");
  assert.equal(modelsHeading(ALL, TODAY, UTC), "Models, all time");
  assert.equal(modelsHeading(OWN, TODAY, UTC), "Models, Oct 10 to Nov 1");
  assert.equal(rangeReads(LAST_30, TODAY, UTC), "the last 30 days read");
  assert.equal(rangeReads({ kind: "7d" }, TODAY, UTC), "the last 7 days read");
  assert.equal(rangeReads({ kind: "today" }, TODAY, UTC), "today reads");
  assert.equal(rangeReads(ALL, TODAY, UTC), "all time reads");
  assert.equal(rangeReads(OWN, TODAY, UTC), "the days from Oct 10 to Nov 1 read");
  assert.equal(rangeReads({ kind: "custom", since: "2026-11-09", until: "2026-11-09" }, TODAY, UTC), "Nov 9 reads");
});

test("a price per million tokens is as short as it is", () => {
  assert.equal(perMillion(4), "4");
  assert.equal(perMillion(0.125), "0.125");
  assert.equal(perMillion(3.75), "3.75");
  assert.equal(perMillion(null), "—");
});

test("a span of days", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  assert.equal(daySpan("2026-11-09", "2026-11-12", TODAY, UTC), "from Nov 9 to 12");
  assert.equal(daySpan("2026-10-30", "2026-11-02", TODAY, UTC), "from Oct 30 to Nov 2");
  assert.equal(daySpan("2026-11-09", "2026-11-09", TODAY, UTC), "on Nov 9");
});

test("the unpriced line names the model, its tokens, its days and the range's total", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const models = answer([{ ...sums({ cost: null, unpriced_tokens: 1.32e9, complete: false }), model: "m-x", provenance: [] },
                         { ...sums({ cost: 13872 }), model: "m-a", provenance: [] }],
                        { unpriced_models: ["m-x"], total: sums({ cost: 13872, complete: false, unpriced_tokens: 1.32e9 }) });
  const daily = [
    { ...sums({ unpriced_tokens: 5 }), period: "2026-11-09", model: "m-x" },
    { ...sums({ unpriced_tokens: 5 }), period: "2026-11-12", model: "m-x" },
    { ...sums({ unpriced_tokens: 5 }), period: "2026-10-01", model: "m-x" },
    { ...sums(), period: "2026-11-15", model: "m-a" },
  ];
  assert.equal(unpricedLine(models, daily, LAST_30, TODAY, UTC),
               "m-x has no price, so its 1.32B tokens from Nov 9 to 12 count as $0 and the last 30 days read “at least $13,872”.");
  assert.equal(unpricedLine(models, null, LAST_30, TODAY, UTC),
               "m-x has no price, so its 1.32B tokens count as $0 and the last 30 days read “at least $13,872”.");
  // Over all time every day counts, and the total names all time.
  assert.equal(unpricedLine(models, daily, ALL, TODAY, UTC),
               "m-x has no price, so its 1.32B tokens from Oct 1 to Nov 12 count as $0 and all time reads “at least $13,872”.");
  assert.equal(unpricedLine(answer([]), daily, LAST_30, TODAY, UTC), null);
  assert.equal(unpricedLine(null, daily, LAST_30, TODAY, UTC), null);
});

test("two unpriced models share the line", () => {
  const models = answer([{ ...sums({ cost: null, unpriced_tokens: 1000 }), model: "m-x", provenance: [] },
                         { ...sums({ cost: null, unpriced_tokens: 500 }), model: "m-y", provenance: [] }],
                        { unpriced_models: ["m-x", "m-y"], total: sums({ cost: null, complete: false }) });
  assert.equal(unpricedLine(models, null, LAST_30, TODAY, UTC), "m-x and m-y have no price, so their 1.50k tokens count as $0.");
});

test("the unpriced notice's summary names one model, or counts several, over the line as its cause", () => {
  const priced = (names) => answer([], { unpriced_models: names, total: sums({ cost: null, complete: false }) });
  assert.equal(unpricedSummary(priced(["acme-large-1"])), "acme-large-1 has no price");
  assert.equal(unpricedSummary(priced(["m-x", "m-y", "m-z"])), "3 models have no price");
  assert.equal(unpricedSummary(priced([])), null);
  assert.equal(unpricedSummary(null), null);
});

test("where a rate came from", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  assert.equal(fromWords(rate("m-a", {}), PRICES, TODAY, UTC), "shipped table, Oct 30");
  assert.equal(fromWords(rate("m-a", {}, { layer: "override" }), PRICES, TODAY, UTC), "your row");
  assert.equal(fromWords(rate("m-a-2025", {}, { step: 5, rule: "date suffix", row: "m-a" }), PRICES, TODAY, UTC),
               "shipped table, Oct 30 · by date suffix m-a");
  assert.equal(fromWords(rate("m-a", {}, { layer: "snapshot", snapshot: "2025-12-01", filled: ["cache_read"] }), PRICES, TODAY, UTC),
               "price snapshot, 2025-12-01 · cache prices from the provider's defaults");
  assert.equal(fromWords(rate("m-a", {}, { overridden: ["cache_write_1h"] }), PRICES, TODAY, UTC),
               "shipped table, Oct 30 · your row for cache write 1h");
  assert.equal(fromWords(rate("m-z", {}, { layer: null, step: 7, rule: "unknown" }), PRICES, TODAY, UTC), "");
});

test("the rates: priced by cost, then not in the table, then priced at nothing", () => {
  const prices = { ...PRICES, models: [
    rate("cheap", { input: 0.2, output: 1.2, cache_read: 0.02, cache_write_5m: 0.25, cache_write_1h: 0.2 }),
    rate("free-x", { input: 0, output: 0, cache_read: 0, cache_write_5m: 0, cache_write_1h: 0 },
         { note: "a free model on OpenCode" }),
    rate("unknown-y", {}, { layer: null, step: 7, rule: "unknown" }),
    rate("dear", { input: 4, output: 20, cache_read: 0.2, cache_write_5m: 5, cache_write_1h: 8 }),
  ] };
  const costs = modelCosts(answer([{ ...sums({ cost: 900 }), model: "dear", provenance: [] },
                                   { ...sums({ cost: 3 }), model: "cheap", provenance: [] }]));
  const rows = rateRows(prices, costs, TODAY, UTC);
  assert.deepEqual(rows.map((row) => row.model), ["dear", "cheap", "unknown-y", "free-x"]);
  assert.deepEqual(rows[0].cells, ["4", "0.2", "5", "8", "20"]);
  assert.equal(rows[2].text, NOT_IN_TABLE);
  assert.equal(rows[2].cells, null);
  assert.equal(rows[3].text, "a free model on OpenCode, priced at nothing");
});

test("a model listed under two providers names each", () => {
  const prices = { ...PRICES, models: [rate("m", { input: 1, output: 2 }), { ...rate("m", { input: 3, output: 4 }), asked_provider: "p2" }] };
  assert.deepEqual(rateRows(prices, new Map(), TODAY, UTC).map((row) => row.model), ["m (no provider)", "m (p2)"]);
});
