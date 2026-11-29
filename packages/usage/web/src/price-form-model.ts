// The form that adds a price for a model with none, with no DOM: which models it is offered
// for and the words of the acts that open it, the fields `<moxi-ui-form>` draws, the
// models `Fill with …'s prices` offers and the values one of them fills in, the body
// `POST /api/model-price` is sent, and what its answer comes to.
//
// The form saves one exact row of your own in usage's config, prices in dollars per
// million tokens. Input and output are needed; a cache price left empty is not sent.
// Filling saves nothing: it puts a priced model's prices in the boxes, to change or save.

import type { FieldDescriptor, FormValue } from "/m/ui/client.js";

import { failureWhy } from "./feed.ts";
import type { ModelRow, PriceSet, Prices, Report } from "./feed.ts";
import { UNKNOWN_MODEL } from "./views.ts";

export const PRICE_IT = "Price it";
export const SAVE_PRICE = "Save the price";
export const CANCEL = "Cancel";
export const PRICE_NOTE = "Dollars per million tokens. Your row is kept apart from the shipped table, so an update never "
  + "overwrites it.";
/** The select of the other models: its name, and its first line, which picks none. */
export const FILL_OTHER = "Fill with another model's prices";
export const ANOTHER_MODEL = "Another model…";

/** The form's heading: `A price for m-x`. */
export function formHeading(model: string): string {
  return `A price for ${model}`;
}

/** `Fill with m-y's prices`. */
export function fillLabel(model: string): string {
  return `Fill with ${model}'s prices`;
}

/** Whether a model can be given a price: every one but the model of requests that named
 * none. */
export function priceable(model: string | null): model is string {
  return model !== null && model !== UNKNOWN_MODEL && model.trim() !== "";
}

// --- the acts that open it ----------------------------------------------------------------

/** One act that opens the form, for its model. */
export interface AddAct {
  model: string;
  label: string;
}

/**
 * The acts beside the unpriced line, one per model it names that can take a price: `Add
 * a price for it` while the line names that model alone, else `Add a price for m-x` for
 * each, so each says which model it prices.
 */
export function addActs(unpriced: readonly string[]): AddAct[] {
  const models = unpriced.filter(priceable);
  if (models.length === 1 && unpriced.length === 1) return [{ model: models[0], label: "Add a price for it" }];
  return models.map((model) => ({ model, label: `Add a price for ${model}` }));
}

// --- the fields ---------------------------------------------------------------------------

/** The prices the form asks for, in the order it asks: its field's name and the key it is
 * sent under. Input and output are needed. */
export const PRICE_BOXES = [
  { name: "Input", key: "input", needed: true },
  { name: "Cache read", key: "cache_read", needed: false },
  { name: "Cache write, 5 min", key: "cache_write_5m", needed: false },
  { name: "Cache write, 1 h", key: "cache_write_1h", needed: false },
  { name: "Output", key: "output", needed: true },
] as const satisfies readonly { name: string; key: keyof PriceSet; needed: boolean }[];

export type PriceKey = (typeof PRICE_BOXES)[number]["key"];

/** What each box holds, by the key it is sent under. */
export type PriceValues = Record<PriceKey, string>;

/** Every box empty. */
export const EMPTY: PriceValues = { input: "", cache_read: "", cache_write_5m: "", cache_write_1h: "", output: "" };

/** The form's fields, each a number in dollars per million tokens holding `values`. */
export function priceFields(values: PriceValues): FieldDescriptor[] {
  return PRICE_BOXES.map((box) => ({ name: box.name, type: "float", value: values[box.key] }));
}

// --- filling ------------------------------------------------------------------------------

/** Whether a models answer's row is a model with a price above nothing for all it used. */
function priced(row: ModelRow, report: Report<ModelRow>): row is ModelRow & { model: string } {
  return priceable(row.model) && !report.unpriced_models.includes(row.model) && row.unpriced_tokens === 0
    && row.cost !== null && row.cost > 0;
}

/** The priced models of an answer, most tokens first, leaving out `pricing`. */
function pricedModels(report: Report<ModelRow> | null, pricing: string): string[] {
  if (report === null) return [];
  return report.rows.filter((row) => priced(row, report) && row.model !== pricing)
    .sort((a, b) => b.tokens - a.tokens || (a.model as string).localeCompare(b.model as string))
    .map((row) => row.model as string);
}

/** What `Fill with …'s prices` offers. */
export interface FillChoices {
  /** The priced model with the most tokens in the last 30 days; null with none. */
  first: string | null;
  /** The range's other priced models, most tokens first. */
  others: string[];
}

/**
 * What the form offers to fill with, for `pricing`: the priced model with the most tokens
 * in `last30`, the models answer of the last 30 days, and the other priced models of
 * `range`, the Prices tab's range's answer. A model priced at nothing is not offered.
 */
export function fillChoices(last30: Report<ModelRow> | null, range: Report<ModelRow> | null,
                            pricing: string): FillChoices {
  const first = pricedModels(last30, pricing)[0] ?? null;
  return { first, others: pricedModels(range, pricing).filter((model) => model !== first) };
}

/** The read of one model's prices, to fill with. */
export function fillPath(model: string): string {
  return `api/prices?${new URLSearchParams([["models", model]]).toString()}`;
}

/** A price as a box holds it: `3`, `0.3`; empty where the table has none. */
function boxText(price: number | null): string {
  return price === null || !Number.isFinite(price) ? "" : String(price);
}

/** The values `model`'s rate in a prices answer fills in; null when the answer has no
 * price for it. */
export function filledValues(prices: Prices | null, model: string): PriceValues | null {
  const rate = prices?.models.find((one) => one.model === model && one.provenance.step !== 7);
  if (rate === undefined || rate.input === null || rate.output === null) return null;
  return Object.fromEntries(PRICE_BOXES.map((box) => [box.key, boxText(rate[box.key])])) as PriceValues;
}

/** The line when a model's prices can't be filled in. */
export function fillFailed(model: string): string {
  return `${model}'s prices could not be read.`;
}

// --- saving -------------------------------------------------------------------------------

/** The body `POST /api/model-price` is sent: the model, input and output as typed (empty
 * when left empty, which the server refuses in its own words), and each cache price that
 * was given. */
export function priceBody(model: string, values: Record<string, FormValue>): Record<string, string> {
  const body: Record<string, string> = { id: model };
  for (const box of PRICE_BOXES) {
    const value = values[box.name];
    const text = typeof value === "string" ? value.trim() : "";
    if (text !== "" || box.needed) body[box.key] = text;
  }
  return body;
}

/** What an answer to `POST /api/model-price` comes to. A refusal that names one of the
 * prices goes under that box (`field`, the field's name); any other goes under the form. */
export type Saved =
  | { saved: true }
  | { saved: false; field: string | null; words: string };

/** The answer to a save: saved, or the server's own words for a refusal (422) or a config
 * changed since it was read (409), or why there was no answer it could take. */
export function savedOutcome(answer: { status: number; data: unknown }): Saved {
  const data = answer.data !== null && typeof answer.data === "object" ? answer.data as Record<string, unknown> : null;
  if (answer.status === 200 && data?.saved === true) return { saved: true };
  if (answer.status === 422 && typeof data?.refused === "string") {
    const words = data.refused;
    const box = PRICE_BOXES.find((one) => words.startsWith(`${one.key} `));
    return { saved: false, field: box?.name ?? null, words };
  }
  if (answer.status === 409 && typeof data?.conflict === "string") return { saved: false, field: null, words: data.conflict };
  const why = answer.status === 400 && typeof data?.error === "string" ? `${failureWhy(400)}: ${data.error}`
    : failureWhy(answer.status);
  return { saved: false, field: null, words: `The price could not be saved: ${why}.` };
}
