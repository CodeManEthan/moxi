// The Prices tab with no DOM: the line that says which models of the tab's range have no
// price and what that leaves out of the total, the table of those models' rates in
// dollars per million tokens with where each came from, and the Models table of the same
// range. A model the table does not know reads `not in the table`; one priced at nothing
// reads so, with its row's note. Every figure is one a read gives.
//
// The tab's range is its own, held for the document's life: the last 30 days until another
// is picked from its menu, which offers what Sessions' and Projects' do (a preset, all time,
// or two days of one's own).

import { costWords, DEFAULT_RANGE, rangeDays, rangeLabel, sumRows } from "./cost-model.ts";
import type { Range } from "./cost-model.ts";
import { dateWord, isDay } from "./days.ts";
import type { Clock } from "./days.ts";
import type { DayRow, ModelRow, Prices, Rate, Report } from "./feed.ts";
import { rangeChoices } from "./projects-model.ts";
import type { RangeChoice } from "./projects-model.ts";
import { UNKNOWN_MODEL } from "./views.ts";
import { fmtTokens } from "./views.ts";

export const RATES_HEADING = "Dollars per million tokens";
export const RATES_NOTE = "API list prices, not your plan's cost";
export const RATE_HEADS = ["Model", "Input", "Cache read", "Write 5 min", "Write 1 h", "Output", "From"] as const;
export const MODELS_NOTE = "cost by model, and where each price came from";
export const NOT_IN_TABLE = "not in the table";
export const PRICED_AT_NOTHING = "priced at nothing";

// --- the tab's range ----------------------------------------------------------------------

/** The range the tab opens with. */
export const PRICES_RANGE: Range = DEFAULT_RANGE;

/** The range menu's choices: the presets, all time and a range of one's own. */
export function pricesChoices(): RangeChoice[] {
  return rangeChoices(null);
}

/** The Models table's heading: `Models, last 30 days`, `Models, all time`, `Models, Oct 10 to Nov 1`. */
export function modelsHeading(range: Range, today: string, clock: Clock): string {
  return `Models, ${rangeLabel(range, today, clock)}`;
}

/** The range as the subject of the unpriced line's last clause, with its verb: `the last
 * 30 days read`, `today reads`, `all time reads`, `Nov 9 reads`, `the days from Oct 10 to
 * Nov 1 read`. */
export function rangeReads(range: Range, today: string, clock: Clock): string {
  if (range.kind === "today" || range.kind === "all") return `${rangeLabel(range, today, clock)} reads`;
  if (range.kind !== "custom") return `the ${rangeLabel(range, today, clock)} read`;
  return range.since === range.until ? `${rangeLabel(range, today, clock)} reads` : `the days from ${rangeLabel(range, today, clock)} read`;
}

// --- the reads -----------------------------------------------------------------------------

/** A path with the range's first and last day, none for all time, after `keys`. */
function rangePath(path: string, range: Range, today: string, keys: [string, string][] = []): string {
  const days = rangeDays(range, today);
  const query = new URLSearchParams([...keys, ...(days === null ? [] : [["since", days.since], ["until", days.until]])])
    .toString();
  return query ? `${path}?${query}` : path;
}

/** The range's models: the Models table, the unpriced line and the rates' order. */
export function pricesModelsPath(range: Range, today: string): string {
  return rangePath("api/models", range, today);
}

/** The cost terms of the range by model: the bill's lines, and the models and providers
 * whose rates the table lists. */
export function pricesTermsPath(range: Range, today: string): string {
  return rangePath("api/terms", range, today, [["by", "model"]]);
}

/** One model's days over the range, for the days the unpriced line names; null for the
 * model of requests that named none, which no read can ask for. */
export function unpricedDaysPath(model: string, range: Range, today: string): string | null {
  return model === UNKNOWN_MODEL ? null : rangePath("api/daily", range, today, [["model", model]]);
}

/** A price per million tokens as short as it is: `4`, `0.125`; a dash where the table has none. */
export function perMillion(price: number | null): string {
  return price === null || !Number.isFinite(price) ? "—" : String(Number(price.toPrecision(6)));
}

/** A day as a sentence carries it, with its year when that is not `today`'s. */
function dayWords(day: string, today: string, clock: Clock): string {
  return dateWord(day, clock);
}

/** Two days as a span: `on Nov 9`, `from Nov 9 to 12`, `from Oct 30 to Nov 2`. */
export function daySpan(first: string, last: string, today: string, clock: Clock): string {
  if (first === last) return `on ${dayWords(first, today, clock)}`;
  const sameMonth = first.slice(0, 7) === last.slice(0, 7);
  const end = sameMonth ? String(Number(last.slice(8, 10))) : dayWords(last, today, clock);
  return `from ${dateWord(first, clock)} to ${end}`;
}

/** `a`, `a and b`, `a, b and c`. */
function listed(names: string[]): string {
  return names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/**
 * The line over the rates while a model of the range has no price: `m-x has no price, so
 * its 1.32B tokens from Nov 9 to 12 count as $0 and the last 30 days read “at least
 * $13,872”.` `models` is the range's models answer and `daily` the daily rows (by day and
 * model) of those models over the range, which give the days; the days' clause is absent
 * until they answer, and the total's when nothing could be priced. Null with no unpriced
 * model.
 */
export function unpricedLine(models: Report<ModelRow> | null, daily: DayRow[] | null, range: Range,
                             today: string, clock: Clock): string | null {
  if (models === null || models.unpriced_models.length === 0) return null;
  const names = models.unpriced_models;
  const tokens = models.rows.filter((row) => names.includes(row.model ?? UNKNOWN_MODEL))
    .reduce((total, row) => total + row.unpriced_tokens, 0);
  const span = rangeDays(range, today);
  const days = (daily ?? []).filter((row) => row.period !== null && isDay(row.period)
    && (span === null || (row.period >= span.since && row.period <= span.until))
    && row.unpriced_tokens > 0 && names.includes(row.model ?? UNKNOWN_MODEL))
    .map((row) => row.period as string).sort();
  const when = days.length ? ` ${daySpan(days[0], days[days.length - 1], today, clock)}` : "";
  const total = sumRows([{ ...models.total, unpriced_models: models.unpriced_models }]);
  const tail = total.cost === null ? "" : ` and ${rangeReads(range, today, clock)} “${costWords(total)}”`;
  const one = names.length === 1;
  return `${listed(names)} ${one ? "has" : "have"} no price, so ${one ? "its" : "their"} ${fmtTokens(tokens)} tokens${when} `
    + `count as $0${tail}.`;
}

/** The unpriced notice's summary over `unpricedLine`'s sentence, its cause: `m-x has no
 * price`, or `3 models have no price`. Null with no unpriced model. */
export function unpricedSummary(models: Report<ModelRow> | null): string | null {
  const names = models?.unpriced_models ?? [];
  if (names.length === 0) return null;
  return names.length === 1 ? `${names[0]} has no price` : `${names.length} models have no price`;
}

/** Where a rate came from: `shipped table, Oct 30`, `price snapshot, Oct 28`, `your row`,
 * with the rule that matched it when that is not the id itself, and the prices a
 * provider's defaults or your row gave. */
export function fromWords(rate: Rate, prices: Pick<Prices, "layers">, today: string, clock: Clock): string {
  const p = rate.provenance;
  if (p.step === 7) return "";
  const dated = (date: string | null | undefined): string => (date && isDay(date) ? `, ${dayWords(date, today, clock)}` : "");
  const layerDate = prices.layers.find((layer) => layer.layer === p.layer)?.date ?? null;
  const source = p.layer === "override" ? "your row"
    : p.layer === "shipped" ? `shipped table${dated(layerDate)}`
      : p.layer === "snapshot" ? `price snapshot${dated(p.snapshot ?? layerDate)}`
        : p.layer ?? p.rule;
  const parts = [source];
  if (p.step !== 2 && p.layer !== null) parts.push(`by ${p.rule}${p.row && p.row !== rate.model ? ` ${p.row}` : ""}`);
  if (p.filled.length) parts.push("cache prices from the provider's defaults");
  if (p.overridden.length && p.layer !== "override") parts.push(`your row for ${p.overridden.join(", ").replaceAll("_", " ")}`);
  if (p.period && (p.period.from || p.period.to)) parts.push(`${p.period.from ?? "the start"} to ${p.period.to ?? "now"}`);
  return parts.join(" · ");
}

/** One line of the rates. */
export interface RateRow {
  key: string;
  model: string;
  /** Input, cache read, write 5 min, write 1 h and output; null for a model the line words
   * instead. */
  cells: string[] | null;
  /** `not in the table`, `a free model on X, priced at nothing`; null with cells. */
  text: string | null;
  from: string;
}

const PRICE_ORDER = ["input", "cache_read", "cache_write_5m", "cache_write_1h", "output"] as const;

/** Whether the table prices a rate at nothing: no price above 0, and input and output 0. */
function free(rate: Rate): boolean {
  return rate.input === 0 && rate.output === 0 && PRICE_ORDER.every((field) => (rate[field] ?? 0) === 0);
}

/**
 * The rates, a line each: the priced ones by the range's cost of their model (`costs`),
 * dearest first, then those the table does not know, then those priced at nothing. A model
 * the table lists under two providers names its provider.
 */
export function rateRows(prices: Prices, costs: Map<string, number | null>, today: string, clock: Clock): RateRow[] {
  const ids = prices.models.map((rate) => rate.model ?? UNKNOWN_MODEL);
  const rank = (rate: Rate): number => (rate.provenance.step === 7 ? 1 : free(rate) ? 2 : 0);
  const lines = prices.models.map((rate, i) => {
    const id = ids[i];
    const twice = ids.filter((other) => other === id).length > 1;
    const known = rate.provenance.step !== 7;
    const text = !known ? NOT_IN_TABLE : free(rate)
      ? (rate.provenance.note ? `${rate.provenance.note}, ${PRICED_AT_NOTHING}` : PRICED_AT_NOTHING) : null;
    const row: RateRow = {
      key: `${id}|${rate.asked_provider ?? ""}`,
      model: twice ? `${id} (${rate.asked_provider ?? "no provider"})` : id,
      cells: text === null ? PRICE_ORDER.map((field) => perMillion(rate[field])) : null,
      text, from: fromWords(rate, prices, today, clock),
    };
    return { row, rank: rank(rate), cost: costs.get(id) ?? null, i };
  });
  lines.sort((a, b) => a.rank - b.rank || (b.cost ?? -1) - (a.cost ?? -1) || a.i - b.i);
  return lines.map((line) => line.row);
}

/** Each model's cost over a models answer, by its id. */
export function modelCosts(models: Report<ModelRow> | null): Map<string, number | null> {
  return new Map((models?.rows ?? []).map((row) => [row.model ?? UNKNOWN_MODEL, row.cost]));
}
