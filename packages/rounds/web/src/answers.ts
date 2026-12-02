// <moxi-rounds-answers name="<agent>" since="<time>" until="<time>">, or
// question="<round>/<id>": the operator's open questions with their answers, the block
// another module's page places with `place(host, "rounds", "answers", attrs)`. Placed
// with a name, it holds the open questions that name asked, or that a round it leads
// holds, asked from `since` to `until` (each left out: no bound); with a question, that
// one question while it is open.
//
// Each question shows its words, the prepared answer's line, its options with the one
// recommended marked, and a box for own words. A pick or a typed word goes into the
// Rounds page's tray as it is made. The tray is the document's one (`sharedTray`): every
// `answers` block and the Rounds page draw from the same object, which tells each of a
// change at once; another document's change arrives as a `storage` event. Under each
// question its tray row is drawn as the page draws it (`tray-view.ts`).
//
// `Send N answers` posts the drafts of this block's questions, and only those, to
// `/api/answers` with `to` set to the name (each round's lead when placed with a question
// alone); every other draft stays in the tray. Each receipt shows under its question,
// and under `Sent` once its question is no longer open (with `Send again` for an answer
// recorded but not told).
//
// It reads `/api/rounds`, then follows the topic `rounds`, and reads the route again when
// its tab is shown again. It reads its attributes once, when it connects. It is desk
// only: through the phone's gateway it draws nothing, since answering is an act.

import { css, html, LitElement, nothing } from "lit";
import type { TemplateResult } from "lit";
import { api, gateway, installed, subscribe, times } from "/m/ui/client.js";

import { Feed, parseBoard } from "./feed.ts";
import type { Board, Entry } from "./feed.ts";
import { CANT_READ, leadOf, preparedView, READING, RECOMMENDED } from "./model.ts";
import { EACH, leadsKnown, sharedTray, Tray, trayKey } from "./tray.ts";
import type { Draft, Reach, Store } from "./tray.ts";
import { sentRow, TRAY_STYLES, trayRow } from "./tray-view.ts";
import type { TrayHost } from "./tray-view.ts";
import {
  BAD_SPAN, goesWords, holds, NO_PLACE, NONE_OPEN, OWN_WORDS, pick, pickedOf, questionRef, questionsFor,
  sendAnswersWords, sendDrafts, spanOf, toSend, wordsOf, write,
} from "./answers-model.ts";
import type { Placed } from "./answers-model.ts";

const TAG = "moxi-rounds-answers";
const MODULE = "rounds";

const STYLES = [TRAY_STYLES, css`
  :host { display: block; min-width: 0; font: var(--moxi-font-size, 13px) var(--moxi-font-sans); color: var(--moxi-text); }
  * { box-sizing: border-box; }
  button { font: inherit; color: inherit; }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  .mono { font-family: var(--moxi-font-mono); font-size: 12px; }
  .stale { opacity: 0.55; }
  .answers { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
  .card { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
  .card + .card { border-top: 1px solid var(--moxi-border); padding-top: 12px; }
  .qhead { display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; }
  .question { font-weight: 600; overflow-wrap: anywhere; }
  .option { display: flex; gap: 12px; border: 1px solid var(--moxi-border); border-radius: 6px; padding: 8px 10px;
            user-select: none; cursor: pointer; background: none; text-align: left; width: 100%; }
  .option[aria-pressed="true"] { border-color: var(--moxi-accent); box-shadow: 0 0 0 1px var(--moxi-accent); }
  .option .k { color: var(--moxi-text-dim); }
  .option .rec { margin-left: auto; color: var(--moxi-text-dim); font-size: 11px; white-space: nowrap; }
  .sendrow { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
`];

/** The browser's storage, or null where it can't be reached. */
function browserStore(): Store | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

export class RoundsAnswers extends LitElement {
  static styles = STYLES;

  #placed: Placed | null = null;
  #feed: Feed<Board> | null = null;
  #stop: (() => void) | null = null;
  #tray: Tray = new Tray(null, "");
  #untray: (() => void) | null = null;
  #sending = false;
  #sendNote: string | null = null;
  #editing: string | null = null;
  /** The acts this block sent, so their receipts stay once their questions close. */
  #sent = new Set<string>();

  connectedCallback(): void {
    super.connectedCallback();
    this.#placed = this.#readPlaced();
    this.#tray = sharedTray(browserStore(), trayKey(location.origin));
    this.#untray = this.#tray.listen(() => this.requestUpdate());
    document.addEventListener("visibilitychange", this.#onVisible);
    if (this.#placed === null || gateway()) return;
    const feed = new Feed<Board>(() => api(MODULE, "api/rounds"), parseBoard, () => this.requestUpdate());
    this.#feed = feed;
    void feed.refresh().then(() => {
      if (this.#feed === feed) this.#stop = subscribe(MODULE, "rounds", (data) => feed.topic(data));
    });
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#feed?.close();
    this.#feed = null;
    this.#stop?.();
    this.#stop = null;
    this.#untray?.();
    this.#untray = null;
    document.removeEventListener("visibilitychange", this.#onVisible);
  }

  #onVisible = (): void => {
    if (document.visibilityState === "visible") void this.#feed?.refresh();
  };

  /** What the block is placed with; null when it names nothing or its span can't be read. */
  #readPlaced(): Placed | null {
    const name = (this.getAttribute("name") ?? "").trim() || null;
    const question = questionRef(this.getAttribute("question") ?? "");
    const span = spanOf(this.getAttribute("since") || null, this.getAttribute("until") || null);
    if ((name === null && question === null) || span === null) return null;
    return { name, question, span };
  }

  #reach(value: Board): Reach {
    return { comms: installed("comms"), to: this.#placed?.name ?? EACH,
             leadOf: leadsKnown(leadOf(value), this.#tray.drafts) };
  }

  #host(value: Board): TrayHost {
    return {
      tray: this.#tray, reach: this.#reach(value), today: value.today, times, sending: this.#sending, editing: this.#editing,
      edit: (act) => { this.#editing = act; this.requestUpdate(); },
      send: (drafts) => void this.#send(drafts),
      correction: () => nothing,
      redraw: () => this.requestUpdate(),
    };
  }

  /** Posts drafts with the block's `to`, and keeps their acts for `Sent`. */
  async #send(drafts: readonly Draft[]): Promise<void> {
    if (this.#sending || drafts.length === 0) return;
    this.#sending = true;
    this.#sendNote = null;
    drafts.forEach((one) => this.#sent.add(one.act));
    this.requestUpdate();
    try {
      this.#sendNote = await sendDrafts(this.#tray, drafts, this.#placed?.name ?? EACH,
                                        (body) => api(MODULE, "api/answers", body));
    } finally {
      this.#sending = false;
      this.requestUpdate();
    }
  }

  render(): TemplateResult | typeof nothing {
    if (gateway()) return nothing;
    const placed = this.#placed;
    if (placed === null) {
      const named = this.getAttribute("name")?.trim() || questionRef(this.getAttribute("question") ?? "");
      return html`<p class="dim" data-line="refused">${named ? BAD_SPAN : NO_PLACE}</p>`;
    }
    const feed = this.#feed;
    if (!feed || feed.gone) return nothing;
    const value = feed.value;
    if (value === null) {
      return feed.failure ? html`<p>${CANT_READ}</p><p class="dim">${feed.failure.why}</p>`
                          : html`<p class="dim">${READING}</p>`;
    }
    if (value.state === "error") return html`<p>${CANT_READ}</p><p class="dim">${value.detail ?? ""}</p>`;
    const questions = questionsFor(value, placed);
    const host = this.#host(value);
    const going = toSend(this.#tray, questions, host.reach);
    // What this block sent for a question no longer open: a draft whose answer stands
    // with Send again (recorded, not told), then each answer sent.
    const mine = (one: Draft) => this.#sent.has(one.act) && !holds(questions, one);
    const gone = [...this.#tray.drafts.filter((one) => one.receipt !== null && mine(one)), ...this.#tray.sent.filter(mine)];
    const ref = placed.question;
    return html`<section class="answers ${feed.failure ? "stale" : ""}" aria-label="Answers">
      ${placed.name ? html`<div class="dim" data-line="goes">${goesWords(placed.name)}</div>` : nothing}
      ${questions.length ? questions.map((one) => this.#card(one, value, host))
        : html`<p class="dim" data-line="none">${ref ? `${ref.id} of ${ref.holder} is not open.` : NONE_OPEN}</p>`}
      ${questions.length ? html`<div class="sendrow"><button type="button" class="btn accent" data-action="send"
          ?disabled=${this.#sending || going.length === 0} @click=${() => void this.#send(going)}>
          ${sendAnswersWords(going.length, host.reach)}</button></div>` : nothing}
      ${this.#sendNote ? html`<div class="t-failed">${this.#sendNote}</div>` : nothing}
      ${gone.length ? html`<div class="strong">Sent</div>${gone.map((one) => (one.receipt?.state === "recorded-not-told" ? trayRow(one, host) : sentRow(one, host)))}` : nothing}
    </section>`;
  }

  /** One question: its words, the prepared answer's line, its options to pick, a box for
   * own words, and its row in the tray. */
  #card(question: Entry, value: Board, host: TrayHost): TemplateResult {
    const tray = this.#tray;
    const prepared = preparedView(question.prepared, leadOf(value)(question.holder));
    const picked = pickedOf(tray, question);
    const row = tray.of(question.holder, question.id);
    const waiting = row !== null && tray.drafts.includes(row);
    return html`<div class="card" data-question=${`${question.holder}/${question.id}`}>
      <div class="qhead"><span class="strong">${question.id}</span><span class="dim">${question.holder}</span></div>
      <div class="question">${question.text ?? ""}</div>
      ${prepared ? html`<div class="dim">${prepared.line}</div>` : nothing}
      ${(question.options ?? []).map((one) => html`<button type="button" class="option" data-key=${one.key}
          aria-pressed=${picked === one.key ? "true" : "false"} @click=${() => pick(tray, question, one.key)}>
          <span class="k">${one.key}</span><span>${one.text}</span>
          ${prepared?.recommend === one.key ? html`<span class="rec">${RECOMMENDED}</span>` : nothing}</button>`)}
      <textarea aria-label=${OWN_WORDS} placeholder=${OWN_WORDS} .value=${wordsOf(tray, question)}
        @input=${(event: Event) => write(tray, question, (event.target as HTMLTextAreaElement).value)}></textarea>
      ${row === null ? nothing : waiting ? trayRow(row, host) : sentRow(row, host)}
    </div>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, RoundsAnswers);

declare global {
  interface HTMLElementTagNameMap {
    [TAG]: RoundsAnswers;
  }
}
