// The form that adds a price for a model with none: its state and its view. The model
// (`price-form-model.ts`) words everything; this file holds which model is being priced,
// reads a model's prices to fill with, sends the save and places what the model returns:
//
//   moxi-ui-popover.price[data-part=price-form]   hung from the act that opened it
//     h3                         `A price for m-x`
//     p                          what the prices are, and that the row is your own
//     p[data-part=fill]          `Fill with m-y's prices`, and a select of the range's other
//                                priced models; each fills the boxes and saves nothing
//     moxi-ui-form               a box per price, and `Save the price`
//     div[data-part=price-line]  an alert holding a failure notice: a refusal that names no
//                                box, or why the save or a fill failed, as its summary
//     p                          `Cancel`
//
// A save that is refused leaves the form open with what was typed and the server's words
// under the box they name, else under the form. A save that lands closes the form and
// tells the page, which reads its figures again.

import { css, html, nothing } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { ref } from "lit/directives/ref.js";
import type { ApiResult, FormElement, FormSubmit } from "/m/ui/client.js";

import { parsePrices } from "./feed.ts";
import {
  ANOTHER_MODEL, CANCEL, EMPTY, FILL_OTHER, fillFailed, fillLabel, fillPath, filledValues, formHeading, PRICE_NOTE, priceBody,
  priceFields, SAVE_PRICE, savedOutcome,
} from "./price-form-model.ts";
import type { FillChoices, PriceValues } from "./price-form-model.ts";

export class PriceForm {
  #api: (path: string, body?: object) => Promise<ApiResult>;
  #onChange: () => void;
  #onSaved: (model: string) => void;
  /** The model being priced; null while the form is closed. */
  #model: string | null = null;
  /** What the boxes were last filled with. */
  #values: PriceValues = EMPTY;
  /** Counts each fill, so the form is drawn afresh with the values filled in. */
  #fills = 0;
  #line: string | null = null;
  #saving = false;
  #form: FormElement | null = null;

  constructor(api: (path: string, body?: object) => Promise<ApiResult>, onChange: () => void,
              onSaved: (model: string) => void) {
    this.#api = api;
    this.#onChange = onChange;
    this.#onSaved = onSaved;
  }

  /** The model being priced; null while the form is closed. */
  get model(): string | null {
    return this.#model;
  }

  /** Opens the form for `model`, its boxes empty; one already open for it stays as it is. */
  start(model: string): void {
    if (this.#model === model) return;
    this.#model = model;
    this.#values = EMPTY;
    this.#fills += 1;
    this.#line = null;
    this.#saving = false;
  }

  /** Closes the form. It asks for no drawing: the caller draws. */
  close(): void {
    this.#model = null;
    this.#line = null;
    this.#saving = false;
    this.#form = null;
  }

  /** Fills the boxes with `model`'s prices, read now. */
  async fill(model: string): Promise<void> {
    const pricing = this.#model;
    if (pricing === null || model === "") return;
    const answer = await this.#api(fillPath(model));
    if (this.#model !== pricing) return;
    const values = filledValues(answer.status === 200 ? parsePrices(answer.data) : null, model);
    if (values === null) {
      this.#line = fillFailed(model);
    } else {
      this.#values = values;
      this.#fills += 1;
      this.#line = null;
    }
    this.#onChange();
  }

  async #save(event: CustomEvent<FormSubmit>): Promise<void> {
    const model = this.#model;
    if (model === null || this.#saving) return;
    this.#saving = true;
    this.#line = null;
    this.#onChange();
    const outcome = savedOutcome(await this.#api("api/model-price", priceBody(model, event.detail.values)));
    if (this.#model !== model) return;
    this.#saving = false;
    if (outcome.saved) {
      this.close();
      this.#onSaved(model);
      return;
    }
    if (outcome.field !== null && this.#form !== null) this.#form.setError(outcome.field, outcome.words);
    else this.#line = outcome.words;
    this.#onChange();
  }

  /** The form, for the model being priced; `fill` is what it offers to fill with and
   * `closed` is called once Cancel, Escape or a press outside has closed it. */
  view(fill: FillChoices, closed: () => void) {
    const model = this.#model;
    if (model === null) return nothing;
    const cancel = () => {
      this.close();
      closed();
    };
    const pick = (event: Event) => {
      const select = event.target as HTMLSelectElement;
      const picked = select.value;
      select.value = "";
      void this.fill(picked);
    };
    const held = (element: Element | undefined) => {
      this.#form = (element as FormElement | undefined) ?? null;
    };
    const fills = fill.first !== null || fill.others.length > 0;
    return html`<moxi-ui-popover class="price" label=${formHeading(model)} data-part="price-form"
        data-model=${model} @moxi-popover-close=${cancel}>
      <h3>${formHeading(model)}</h3>
      <p class="dim">${PRICE_NOTE}</p>
      ${fills ? html`<p class="fill" data-part="fill">
        ${fill.first === null ? nothing : html`<button type="button" class="moxi-button moxi-small" data-act="fill"
          @click=${() => void this.fill(fill.first as string)}>${fillLabel(fill.first)}</button>`}
        ${fill.others.length === 0 ? nothing : html`<select aria-label=${FILL_OTHER} data-part="fill-other" @change=${pick}>
          <option value="">${ANOTHER_MODEL}</option>
          ${fill.others.map((one) => html`<option value=${one}>${one}</option>`)}
        </select>`}
      </p>` : nothing}
      ${keyed(this.#fills, html`<moxi-ui-form mode="submit" submit-label=${SAVE_PRICE} ?disabled=${this.#saving}
        .fields=${priceFields(this.#values)} ${ref(held)}
        @moxi-submit=${(event: CustomEvent<FormSubmit>) => void this.#save(event)}></moxi-ui-form>`)}
      ${this.#line === null ? nothing : html`<div class="problem" role="alert" data-part="price-line"><moxi-ui-notice
        kind="failure" summary=${this.#line}></moxi-ui-notice></div>`}
      <p class="end"><button type="button" class="moxi-button moxi-small" data-act="cancel" @click=${cancel}>${
        CANCEL}</button></p>
    </moxi-ui-popover>`;
  }
}

/** The form's styles, beside the page's own. */
export const PRICE_FORM_STYLES = css`
  .price { --moxi-popover-height: min(92vh, 680px); display: block; padding: 12px 14px; font-size: 14px; line-height: 20px; }
  .price h3 { margin: 0 0 4px; font-size: 14px; font-weight: 600; }
  .price > p { margin: 0 0 10px; }
  .price .fill { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; }
  .price .problem { margin: 10px 0 0; }
  .price .end { display: flex; justify-content: flex-end; margin: 10px 0 0; }
`;
