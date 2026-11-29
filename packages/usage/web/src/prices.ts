// The Prices tab: its reads and its view. The model (`prices-model.ts`) words everything;
// this file reads and places what it returns:
//
//   div[data-part=prices]
//     p[data-part=unpriced]       the models of the last 30 days with no price, and what
//                                 that leaves out of the total; absent with none
//     section[data-part=rates]    those days' models' prices per million tokens and where
//                                 each came from
//     section[data-part=models]   those days' models with their figures and how each was
//                                 priced; under it the paragraph and the acts (`Find a
//                                 model`, `Check against a bill`, `Details`), each opening
//                                 in place under them
//
// The 30 days' models and the daily answer the unpriced line takes its days from are the
// page's own reads; this tab reads the 30 days' cost terms by model, then the rates of the
// models and providers they priced. Main's `models` address opens the tab with the Models
// table scrolled into view.

import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { ref } from "lit/directives/ref.js";
import type { ApiResult } from "/m/ui/client.js";

import type { Table } from "./chart-model.ts";
import { Feed, parsePrices, parseReport } from "./feed.ts";
import type { DayRow, ModelRow, Prices, Report, TermsRow, TermsTotal } from "./feed.ts";
import type { OtherRead } from "./frame-model.ts";
import { READING } from "./frame-model.ts";
import {
  MODELS_HEADING, MODELS_NOTE, modelCosts, pricesTermsPath, RATE_HEADS, rateRows, RATES_HEADING, RATES_NOTE,
  unpricedLine,
} from "./prices-model.ts";
import { modelsSection } from "./sections-model.ts";
import { PRICES_PARAGRAPH, pricesFor, pricesLeft } from "./terms-model.ts";

type Terms = Report<TermsRow, TermsTotal>;

/** What the page lends the view: the 30 days' models and daily answer it reads, how a table
 * is drawn, and the acts under the Models table with what one of them has open. */
export interface PricesFacts {
  today: string;
  models: Report<ModelRow> | null;
  /** True while the models' read is out with nothing to show. */
  modelsLoading: boolean;
  daily: Report<DayRow> | null;
  /** The address asked for the Models table. */
  modelsAsked: boolean;
  table(table: Table): unknown;
  acts: unknown;
  under: unknown;
}

export class PricesTab {
  #read: (path: string) => Promise<ApiResult>;
  #onChange: () => void;
  #terms: Feed<Terms> | null = null;
  #termsPath: string | null = null;
  #rates: Feed<Prices> | null = null;
  #ratesPath: string | null = null;
  #shown = false;
  #scrolled = false;

  constructor(read: (path: string) => Promise<ApiResult>, onChange: () => void) {
    this.#read = read;
    this.#onChange = onChange;
  }

  /** Makes the reads the tab needs now, once it has been shown: `shown` says it is open. */
  follow(shown: boolean, today: string): void {
    this.#shown ||= shown;
    if (!this.#shown) return;
    const path = pricesTermsPath(today);
    if (path !== this.#termsPath) {
      this.#termsPath = path;
      this.#terms?.close();
      this.#terms = new Feed<Terms>(() => this.#read(path), parseReport<TermsRow, TermsTotal>, this.#onChange)
        .hold(this.#terms?.value ?? null);
      void this.#terms.refresh();
    }
    const terms = this.#terms?.value ?? null;
    const rates = terms === null ? null : pricesFor(terms);
    if (rates !== null && rates !== this.#ratesPath) {
      this.#ratesPath = rates;
      this.#rates?.close();
      this.#rates = new Feed<Prices>(() => this.#read(rates), parsePrices, this.#onChange).hold(this.#rates?.value ?? null);
      void this.#rates.refresh();
    }
  }

  /** The 30 days' cost terms by model; null until they answer. */
  terms(): Terms | null {
    return this.#terms?.value ?? null;
  }

  /** The rates of their models; null until they answer. */
  rates(): Prices | null {
    return this.#rates?.value ?? null;
  }

  feeds(): Feed<unknown>[] {
    return [this.#terms, this.#rates].filter((feed) => feed !== null);
  }

  others(): OtherRead[] {
    return [
      ...(this.#terms === null ? [] : [{ what: "The cost terms of the last 30 days", read: this.#terms, report: true }]),
      ...(this.#rates === null ? [] : [{ what: "The price table", read: this.#rates, report: false }]),
    ];
  }

  refresh(): void {
    for (const feed of this.feeds()) void feed.refresh();
  }

  close(): void {
    for (const feed of this.feeds()) feed.close();
    this.#terms = this.#rates = null;
    this.#termsPath = this.#ratesPath = null;
    this.#shown = false;
  }

  /** The tab. */
  view(facts: PricesFacts): TemplateResult {
    const { today } = facts;
    const unpriced = unpricedLine(facts.models, facts.daily, today);
    const rates = this.rates();
    const terms = this.terms();
    const rows = rates === null ? null : rateRows(rates, modelCosts(facts.models), today);
    const left = terms === null ? 0 : pricesLeft(terms);
    const models = modelsSection(facts.models);
    if (!facts.modelsAsked) this.#scrolled = false;
    const toModels = (element: Element | undefined): void => {
      if (element === undefined || !facts.modelsAsked || this.#scrolled) return;
      this.#scrolled = true;
      requestAnimationFrame(() => element.scrollIntoView({ block: "start" }));
    };
    const reading = (loading: boolean | undefined) => html`<p class="dim">${loading ? READING : nothing}</p>`;
    return html`<div class="prc" data-part="prices">
      ${unpriced === null ? nothing : html`<p class="unpriced" data-part="unpriced">${unpriced}</p>`}
      <section data-part="rates">
        <p class="ph"><span class="b">${RATES_HEADING}</span> <span class="dim">${RATES_NOTE}</span></p>
        ${rows === null ? reading(this.#rates?.loading ?? this.#terms?.loading) : html`<div class="scroll"><table class="tbl"
          data-part="rate-rows">
          <thead><tr>${RATE_HEADS.map((head, i) => html`<th class=${i > 0 && i < 6 ? "n" : ""}>${head}</th>`)}</tr></thead>
          <tbody>${rows.map((row) => html`<tr data-rate=${row.key}><td class="b">${row.model}</td>
            ${row.cells === null ? html`<td colspan="5" class="d">${row.text}</td>`
              : row.cells.map((cell) => html`<td class="n">${cell}</td>`)}
            <td class="d wrap">${row.from}</td></tr>`)}</tbody>
        </table></div>
        ${left ? html`<p class="dim">${left.toLocaleString("en-US")} more models of these days aren't listed; find one by name.</p>`
          : nothing}`}
      </section>
      <section data-part="models" ${ref(toModels)}>
        <p class="ph"><span class="b">${MODELS_HEADING}</span> <span class="dim">${MODELS_NOTE}</span></p>
        ${models === null ? reading(facts.modelsLoading) : facts.table(models.table)}
        <p class="para" data-part="paragraph">${PRICES_PARAGRAPH}</p>
        <p class="acts">${facts.acts}</p>
        ${facts.under}
      </section>
    </div>`;
  }
}

/** The tab's styles, beside the page's own. */
export const PRICES_STYLES = css`
  .prc { max-width: 960px; }
  .prc section + section { margin-top: 22px; }
  .prc .ph { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; margin: 0 0 6px; font-size: 14px;
             line-height: 20px; }
  .prc .ph .b, .prc td.b { font-weight: 600; }
  .prc .unpriced { margin: 0 0 16px; padding: 8px 12px; border-left: 3px solid var(--moxi-warn);
                   background: var(--moxi-warn-soft); font-size: 14px; line-height: 20px; }
  .prc td.wrap { white-space: normal; }
  .prc .para { padding: 10px 0 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .prc .acts { padding: 8px 0 0; font-size: 14px; line-height: 20px; }
  .prc .acts .act { color: var(--moxi-accent); }
`;
