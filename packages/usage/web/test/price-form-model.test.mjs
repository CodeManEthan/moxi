import assert from "node:assert/strict";
import test from "node:test";

import {
  addActs, EMPTY, fillChoices, fillFailed, fillLabel, fillPath, filledValues, formHeading, PRICE_BOXES, priceBody, priceable,
  priceFields, savedOutcome,
} from "../src/price-form-model.ts";

const sums = (extra = {}) => ({ requests: 1, input: 0, fresh_input: 0, cache_read: 0, cache_write: 0, cache_write_1h: 0,
  output: 0, tokens: 100, unpriced_tokens: 0, unknown_rows: 0, cost: 1, complete: true, harness_cost: null, unknown: [],
  unpriced_models: [], rules: [], provenance: [], ...extra });
const report = (rows, unpriced = []) => ({ since: null, until: null, tz: "UTC", filters: [], rows, total: sums(),
  unpriced_models: unpriced, rules: [], index: { passed: true, last_pass: 1, note: null } });
const provenance = (step = 2) => ({ layer: "shipped", step, rule: "exact", row: null, snapshot: null, overridden: [],
  period: null, note: null, filled: [], variant: null });
const rate = (model, prices, step = 2) => ({ model, asked_provider: null, window: null, max_output: null, provider: null,
  tiers: [], unknown: [], input: null, output: null, cache_read: null, cache_write_5m: null, cache_write_1h: null, ...prices,
  provenance: provenance(step) });
const prices = (models) => ({ effective_date: "2026-10-30", rows: 3, layers: [], overrides: [], problems: [], models,
  matched: models.length });

test("the form's words name the model it prices", () => {
  assert.equal(formHeading("m-x"), "A price for m-x");
  assert.equal(fillLabel("m-y"), "Fill with m-y's prices");
  assert.equal(fillFailed("m-y"), "m-y's prices could not be read.");
});

test("every model can take a price but the one of requests that named none", () => {
  assert.equal(priceable("m-x"), true);
  assert.equal(priceable("unknown model"), false);
  assert.equal(priceable("(no model)"), false);
  assert.equal(priceable(null), false);
  assert.equal(priceable("  "), false);
});

test("the unpriced line's act says `it` for one model alone, and names each model of several", () => {
  assert.deepEqual(addActs(["m-x"]), [{ model: "m-x", label: "Add a price for it" }]);
  assert.deepEqual(addActs(["m-x", "m-y"]), [{ model: "m-x", label: "Add a price for m-x" },
                                             { model: "m-y", label: "Add a price for m-y" }]);
  // The line names the unknown model too, so `it` would not say which.
  assert.deepEqual(addActs(["unknown model", "m-x"]), [{ model: "m-x", label: "Add a price for m-x" }]);
  assert.deepEqual(addActs(["unknown model"]), []);
  assert.deepEqual(addActs(["(no model)", "m-x"]), [{ model: "m-x", label: "Add a price for m-x" }]);
  assert.deepEqual(addActs(["(no model)"]), []);
  assert.deepEqual(addActs([]), []);
});

test("the form asks for five prices, every one needed, as numbers holding the values given", () => {
  assert.deepEqual(PRICE_BOXES.map((box) => [box.name, box.key, box.needed]), [
    ["Input", "input", true], ["Cache read", "cache_read", true], ["Cache write, 5 min", "cache_write_5m", true],
    ["Cache write, 1 h", "cache_write_1h", true], ["Output", "output", true]]);
  assert.deepEqual(priceFields(EMPTY).map((field) => [field.name, field.type, field.value]), [
    ["Input", "float", ""], ["Cache read", "float", ""], ["Cache write, 5 min", "float", ""],
    ["Cache write, 1 h", "float", ""], ["Output", "float", ""]]);
  const filled = { ...EMPTY, input: "3", output: "15" };
  assert.deepEqual(priceFields(filled).map((field) => field.value), ["3", "", "", "", "15"]);
});

test("Fill offers the priced model with the most tokens in the last 30 days, then the range's others", () => {
  const last30 = report([
    sums({ model: "small", tokens: 500 }),
    sums({ model: "big", tokens: 9000 }),
    sums({ model: "m-x", tokens: 20000, unpriced_tokens: 20000, cost: null }),
    sums({ model: "free-1", tokens: 50000, cost: 0 }),
    sums({ model: "part", tokens: 40000, unpriced_tokens: 10, cost: 3 }),
    sums({ model: null, tokens: 60000, unpriced_tokens: 60000, cost: null }),
  ], ["m-x", "unknown model"]);
  const range = report([
    sums({ model: "small", tokens: 300 }), sums({ model: "big", tokens: 100 }), sums({ model: "old", tokens: 200 }),
    sums({ model: "m-x", tokens: 20000, unpriced_tokens: 20000, cost: null }),
  ], ["m-x"]);
  // Unpriced, partly priced, priced at nothing and unknown models are not offered.
  assert.deepEqual(fillChoices(last30, range, "m-x"), { first: "big", others: ["small", "old"] });
  // The range alone: no first, the range's priced models.
  assert.deepEqual(fillChoices(null, range, "m-x"), { first: null, others: ["small", "old", "big"] });
  // The model being priced is never offered.
  assert.deepEqual(fillChoices(last30, range, "big"), { first: "small", others: ["old"] });
  assert.deepEqual(fillChoices(null, null, "m-x"), { first: null, others: [] });
});

test("a model's prices are read by its id and fill every box the table gives a price for", () => {
  assert.equal(fillPath("claude-sonnet-4-5"), "api/prices?models=claude-sonnet-4-5");
  assert.equal(fillPath("a b/c"), "api/prices?models=a+b%2Fc");
  const answer = prices([rate("big", { input: 3, output: 15, cache_read: 0.3, cache_write_5m: 3.75, cache_write_1h: 6 })]);
  assert.deepEqual(filledValues(answer, "big"),
                   { input: "3", cache_read: "0.3", cache_write_5m: "3.75", cache_write_1h: "6", output: "15" });
  const part = prices([rate("big", { input: 0.125, output: 1 })]);
  assert.deepEqual(filledValues(part, "big"),
                   { input: "0.125", cache_read: "", cache_write_5m: "", cache_write_1h: "", output: "1" });
});

test("a model the answer doesn't price fills nothing", () => {
  assert.equal(filledValues(null, "big"), null);
  assert.equal(filledValues(prices([]), "big"), null);
  assert.equal(filledValues(prices([rate("big", {}, 7)]), "big"), null);
  assert.equal(filledValues(prices([rate("other", { input: 1, output: 2 })]), "big"), null);
  assert.equal(filledValues(prices([rate("big", { input: 1 })]), "big"), null);
});

test("the body sends every price as typed, empty where a box was left empty", () => {
  const values = { "Input": " 1.25 ", "Cache read": null, "Cache write, 5 min": "1.5625", "Cache write, 1 h": "",
                   "Output": "6.5" };
  assert.deepEqual(priceBody("m-x", values),
                   { id: "m-x", input: "1.25", cache_read: "", cache_write_5m: "1.5625", cache_write_1h: "", output: "6.5" });
  assert.deepEqual(priceBody("m-x", { "Input": null, "Output": null }),
                   { id: "m-x", input: "", cache_read: "", cache_write_5m: "", cache_write_1h: "", output: "" });
});

test("a save lands, or comes back with the server's words under the box they name or under the form", () => {
  assert.deepEqual(savedOutcome({ status: 200, data: { model: "m-x", saved: true } }), { saved: true });
  assert.deepEqual(savedOutcome({ status: 422, data: { refused: "Input must be a number of 0 or more" } }),
                   { saved: false, field: "Input", words: "Input must be a number of 0 or more" });
  assert.deepEqual(savedOutcome({ status: 422, data: { refused: "Cache write, 1 h must be a number of 0 or more" } }),
                   { saved: false, field: "Cache write, 1 h", words: "Cache write, 1 h must be a number of 0 or more" });
  assert.deepEqual(savedOutcome({ status: 422, data: { refused: "Cache write, 5 min must be a number of 0 or more" } }),
                   { saved: false, field: "Cache write, 5 min", words: "Cache write, 5 min must be a number of 0 or more" });
  assert.deepEqual(savedOutcome({ status: 422, data: { refused: "Every box needs a number. Use 0 for a class the model never bills." } }),
                   { saved: false, field: null, words: "Every box needs a number. Use 0 for a class the model never bills." });
  assert.deepEqual(savedOutcome({ status: 409, data: { conflict: "the config changed; try again" } }),
                   { saved: false, field: null, words: "the config changed; try again" });
});

test("a save with no answer it can take says why", () => {
  const words = (answer) => savedOutcome(answer).words;
  assert.equal(words({ status: 0, data: null }), "The price could not be saved: no answer from the shell.");
  assert.equal(words({ status: 400, data: { error: "not a string: input" } }),
               "The price could not be saved: usage's page server answered 400: not a string: input.");
  assert.equal(words({ status: 500, data: null }), "The price could not be saved: usage's page server answered 500.");
  assert.equal(words({ status: 200, data: { saved: false } }),
               "The price could not be saved: usage's page server sent an answer that can't be read.");
});
