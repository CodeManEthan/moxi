// The Prices tab: its reads and its view. The model (`prices-model.ts`) words everything;
// this file reads, holds the tab's range and places what the model returns:
//
//   div[data-part=prices]
//     div[data-part=range-line]   the toolbar over the sections, with the range menu
//                                 (`select[data-part=range]`)
//     form[data-part=custom]      the two days of a range of one's own, while it is picked
//     div[data-part=unpriced-line]  absent while every model of the range has a price
//       moxi-ui-notice[data-part=unpriced]  a waiting notice: the models of the range with
//                                 no price, and as its cause what that leaves out of the
//                                 total
//       button[data-act=add-price]  under it, `Add a price for it` (or one for each model
//                                 by name), which opens the price form (`price-form.ts`)
//     section[data-part=rates]    the range's models' prices per million tokens and where
//                                 each came from, in a box
//     section[data-part=models]   the range's models with their figures and how each was
//                                 priced, in a box; under it the paragraph and the acts
//                                 (`Find a model`, `Check against a bill`, `Details`), each
//                                 opening under them
//
// The tab reads, once it is first shown, the range's models, its cost terms by model,
// then the rates of the models and providers those priced, and each unpriced model's days.
// The range is held for the document's life, the last 30 days until another is picked.
// Main's `models` address opens the tab with the Models table scrolled into view.

import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { ref } from "lit/directives/ref.js";
import { times } from "/m/ui/client.js";
import type { ApiResult } from "/m/ui/client.js";

import type { Table } from "./chart-model.ts";
import type { Range } from "./cost-model.ts";
import { Feed, parsePrices, parseReport } from "./feed.ts";
import type { DayRow, ModelRow, Prices, Report, TermsRow, TermsTotal } from "./feed.ts";
import { customRange } from "./filter-model.ts";
import type { OtherRead } from "./frame-model.ts";
import { READING } from "./frame-model.ts";
import {
  modelCosts, modelsHeading, MODELS_NOTE, pricesChoices, pricesModelsPath, PRICES_RANGE, pricesTermsPath, RATE_HEADS, rateRows,
  RATES_HEADING, RATES_NOTE, unpricedDaysPath, unpricedLine, unpricedSummary,
} from "./prices-model.ts";
import { addActs } from "./price-form-model.ts";
import { choiceRange, CUSTOM, customDays } from "./projects-model.ts";
import type { TabRangeKey } from "./projects-model.ts";
import { modelsSection } from "./sections-model.ts";
import { PRICES_PARAGRAPH, pricesFor, pricesLeft } from "./terms-model.ts";

type Terms = Report<TermsRow, TermsTotal>;

/** What the tab has set, held for the document's life. */
const held = {
  range: PRICES_RANGE,
  /** The range menu shows the two days of a range of one's own. */
  custom: false,
};

/** What the page lends the view: the day, whether the address asked for the Models table,
 * how a table is drawn, the acts under the Models table with what one of them has open,
 * and the act that opens the price form. */
export interface PricesFacts {
  today: string;
  /** The address asked for the Models table. */
  modelsAsked: boolean;
  table(table: Table): unknown;
  acts: unknown;
  under: unknown;
  /** Draws the act that opens the price form for a model, with its words; null where the
   * page offers no acts. */
  addPrice: ((model: string, label: string) => unknown) | null;
}

/** One of the tab's reads, with the path it was asked with. */
interface Held<V> {
  path: string;
  feed: Feed<V>;
}

export class PricesTab {
  #read: (path: string) => Promise<ApiResult>;
  #onChange: () => void;
  #models: Held<Report<ModelRow>> | null = null;
  #terms: Held<Terms> | null = null;
  #rates: Held<Prices> | null = null;
  /** Each unpriced model's days over the range, by the path they were asked with. */
  #days = new Map<string, Feed<Report<DayRow>>>();
  #shown = false;
  #scrolled = false;

  constructor(read: (path: string) => Promise<ApiResult>, onChange: () => void) {
    this.#read = read;
    this.#onChange = onChange;
  }

  /** The read of `path` as `last` holds it, or a new one in its place that shows the last
   * one's answer until its own comes; null for no path. */
  #follow<V>(last: Held<V> | null, path: string | null, parse: (data: unknown) => V | null): Held<V> | null {
    if (last?.path === path) return last;
    last?.feed.close();
    if (path === null) return null;
    const feed = new Feed<V>(() => this.#read(path), parse, this.#onChange).hold(last?.feed.value ?? null);
    void feed.refresh();
    return { path, feed };
  }

  /** Makes the reads the tab needs now, once it has been shown: `shown` says it is open. */
  follow(shown: boolean, today: string): void {
    this.#shown ||= shown;
    if (!this.#shown) return;
    const range = held.range;
    this.#models = this.#follow(this.#models, pricesModelsPath(range, today), parseReport<ModelRow>);
    this.#terms = this.#follow(this.#terms, pricesTermsPath(range, today), parseReport<TermsRow, TermsTotal>);
    const terms = this.terms();
    this.#rates = this.#follow(this.#rates, terms === null ? this.#rates?.path ?? null : pricesFor(terms), parsePrices);
    // The unpriced models' days, once the models of the range have answered for it.
    const models = this.#models?.feed.loading ? null : this.models();
    if (models === null) return;
    const wanted = new Set(models.unpriced_models.map((model) => unpricedDaysPath(model, range, today))
      .filter((path) => path !== null));
    for (const [path, feed] of this.#days) {
      if (wanted.has(path)) continue;
      feed.close();
      this.#days.delete(path);
    }
    for (const path of wanted) {
      if (this.#days.has(path)) continue;
      const feed = new Feed<Report<DayRow>>(() => this.#read(path), parseReport<DayRow>, this.#onChange);
      this.#days.set(path, feed);
      void feed.refresh();
    }
  }

  /** The range's models; null until they answer. */
  models(): Report<ModelRow> | null {
    return this.#models?.feed.value ?? null;
  }

  /** The range's cost terms by model; null until they answer. */
  terms(): Terms | null {
    return this.#terms?.feed.value ?? null;
  }

  /** The rates of their models; null until they answer. */
  rates(): Prices | null {
    return this.#rates?.feed.value ?? null;
  }

  /** The unpriced models' days, once every one has answered. */
  #dayRows(): DayRow[] | null {
    const reports = [...this.#days.values()].map((feed) => feed.value);
    return reports.some((report) => report === null) ? null : reports.flatMap((report) => (report as Report<DayRow>).rows);
  }

  feeds(): Feed<unknown>[] {
    return [...[this.#models, this.#terms, this.#rates].flatMap((one) => (one === null ? [] : [one.feed])),
            ...this.#days.values()];
  }

  others(): OtherRead[] {
    const named: [string, Feed<unknown> | undefined, boolean][] = [
      ["The models of the range", this.#models?.feed, true],
      ["The cost terms of the range", this.#terms?.feed, true],
      ["The price table", this.#rates?.feed, false],
      ...[...this.#days.values()].map((feed): [string, Feed<unknown>, boolean] => ["The days of a model with no price", feed, true]),
    ];
    return named.flatMap(([what, read, report]) => (read === undefined ? [] : [{ what, read, report }]));
  }

  refresh(): void {
    for (const feed of this.feeds()) void feed.refresh();
  }

  close(): void {
    for (const feed of this.feeds()) feed.close();
    this.#models = this.#terms = this.#rates = null;
    this.#days.clear();
    this.#shown = false;
  }

  /** The tab. */
  view(facts: PricesFacts): TemplateResult {
    const { today } = facts;
    const range = held.range;
    const models = this.models();
    const unpriced = unpricedLine(models, this.#dayRows(), range, today, times);
    const adds = facts.addPrice === null ? [] : addActs(models?.unpriced_models ?? []);
    const rates = this.rates();
    const terms = this.terms();
    const rows = rates === null ? null : rateRows(rates, modelCosts(models), today, times);
    const left = terms === null ? 0 : pricesLeft(terms);
    const section = modelsSection(models);
    // A read of a new range shows the last range's answer, dimmed, until its own comes.
    const stale = this.feeds().some((feed) => feed.loading && feed.value !== null);
    if (!facts.modelsAsked) this.#scrolled = false;
    const toModels = (element: Element | undefined): void => {
      if (element === undefined || !facts.modelsAsked || this.#scrolled) return;
      this.#scrolled = true;
      requestAnimationFrame(() => element.scrollIntoView({ block: "start" }));
    };
    const reading = (loading: boolean | undefined) => html`<p class="dim">${loading ? READING : nothing}</p>`;
    return html`<div class=${stale ? "prc stale" : "prc"} data-part="prices">
      <div class="moxi-toolbar prtop" data-part="range-line">${this.#range()}</div>
      ${held.custom || range.kind === "custom" ? this.#custom(today) : nothing}
      ${unpriced === null ? nothing : html`<div class="unpriced" data-part="unpriced-line">
        <moxi-ui-notice kind="waiting" data-part="unpriced" summary=${unpricedSummary(models) ?? nothing}
          cause=${unpriced}></moxi-ui-notice>
        ${adds.length === 0 ? nothing : html`<p class="adds">${adds.map((act) => facts.addPrice?.(act.model, act.label))}</p>`}
      </div>`}
      <section class="moxi-section" data-part="rates">
        <div class="moxi-section-head"><h2>${RATES_HEADING}</h2><span class="moxi-note">${RATES_NOTE}</span></div>
        ${rows === null ? reading(this.#rates?.feed.loading ?? this.#terms?.feed.loading) : html`<div class="moxi-box"><div
          class="scroll"><table class="moxi-table" data-part="rate-rows">
          <thead><tr>${RATE_HEADS.map((head, i) => html`<th class=${i > 0 && i < 6 ? "moxi-num" : ""}>${head}</th>`)}</tr></thead>
          <tbody>${rows.map((row) => html`<tr data-rate=${row.key}><td>${row.model}</td>
            ${row.cells === null ? html`<td colspan="5" class="d">${row.text}</td>`
              : row.cells.map((cell) => html`<td class="moxi-num">${cell}</td>`)}
            <td class="d wrap">${row.from}</td></tr>`)}</tbody>
        </table></div></div>
        ${left ? html`<p class="dim left">${left.toLocaleString("en-US")} more models of these days aren't listed; find one by name.</p>`
          : nothing}`}
      </section>
      <section class="moxi-section" data-part="models" ${ref(toModels)}>
        <div class="moxi-section-head"><h2>${modelsHeading(range, today, times)}</h2><span class="moxi-note">${
          MODELS_NOTE}</span></div>
        ${section === null ? reading(this.#models?.feed.loading) : html`<div class="moxi-box">${facts.table(section.table)}</div>`}
        <p class="para" data-part="paragraph">${PRICES_PARAGRAPH}</p>
        <p class="acts">${facts.acts}</p>
        ${facts.under}
      </section>
    </div>`;
  }

  /** The range menu: the presets, all time and a range of one's own. */
  #range() {
    const shown = held.custom ? "custom" : held.range.kind;
    const pick = (event: Event) => {
      const key = (event.target as HTMLSelectElement).value as Exclude<TabRangeKey, "window">;
      if (key === "custom") {
        held.custom = true;
      } else {
        held.custom = false;
        held.range = choiceRange(key) as Range;
      }
      this.#onChange();
    };
    return html`<select aria-label="Range" data-part="range" @change=${pick}>
      ${pricesChoices().map((choice) => html`<option value=${choice.key} ?selected=${choice.key === shown}>${choice.label}</option>`)}
    </select>`;
  }

  /** The two days of a range of one's own, and `Set`. */
  #custom(today: string) {
    const days = customDays(held.range, null, today);
    const set = (event: Event) => {
      event.preventDefault();
      const form = event.target as HTMLFormElement;
      const since = (form.elements.namedItem("since") as HTMLInputElement).value;
      const until = (form.elements.namedItem("until") as HTMLInputElement).value;
      const range = customRange(since, until);
      if (range === null) return;
      held.range = range;
      held.custom = false;
      this.#onChange();
    };
    return html`<form class="pcustom" data-part="custom" @submit=${set}>
      <label>${CUSTOM.split(" ")[0]} <input type="date" name="since" .value=${days.since} max=${today}></label>
      <label>to <input type="date" name="until" .value=${days.until} max=${today}></label>
      <button type="submit" class="moxi-button moxi-small">Set</button>
    </form>`;
  }
}

/** The tab's styles, beside the page's own. What the kit does not draw is drawn here, in
 * the theme's tokens: the fields' height, a table that goes to its box's edges inside its
 * round corners, the acts under the unpriced notice, and the words under a box. */
export const PRICES_STYLES = css`
  .prc .moxi-section { margin: 0 0 24px; }
  .prc .prtop { margin: 0 0 16px; }
  .prc :is(select, input[type=date]) { box-sizing: border-box; height: 36px; max-width: 100%; padding: 0 8px;
                                       border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
                                       background-color: var(--moxi-bg-raised); color: var(--moxi-text); font: inherit;
                                       font-size: var(--moxi-font-size-sm); }
  .prc .pcustom { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; margin: -8px 0 16px;
                  font-size: var(--moxi-font-size-sm); color: var(--moxi-text-dim); }
  .prc.stale section, .prc.stale .unpriced { opacity: 0.6; }
  .prc .unpriced { margin: 0 0 24px; }
  .prc .adds { display: flex; flex-wrap: wrap; gap: 8px; margin: 8px 0 0; }
  /* A table that is all its box holds goes to the box's edges, and scrolls inside its round
     corners. */
  .prc .moxi-box > .scroll { padding: 0; border-radius: calc(var(--moxi-radius-lg) - 1px); }
  .prc .left { padding: 8px 0 0; font-size: var(--moxi-font-size-sm); line-height: 18px; }
  .prc .para { padding: 10px 0 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .prc .acts { display: flex; flex-wrap: wrap; gap: 8px; padding: 12px 0 0; }
`;
