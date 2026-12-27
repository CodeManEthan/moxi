// <moxi-comms-send to="<address>" session="<id>">: comms' send box, the one drawing of it.
// Any page places it with `to`; the Comms page draws its opened row's box with it too. From
// top to bottom: the message it answers, quoted and cut at four lines with `Show all`; the
// text; one line of controls, `From operator`, `Reply wanted` and, with cache installed,
// `Deliver`, each a menu, and `Send` at the right, the only piece in the accent, with
// `Steer` in an outline directly left of it while the last check says the address can be
// steered (no button and no gap otherwise); then the line under it, the last check's (`If
// sent`, or why it wouldn't send, with `Check again`) or the receipt of Send or Steer.
// Every word comes from the box's model (`box-model.ts`).
//
// Placed with `to` alone, it keeps its own box written to `to`: it checks how a message
// would go when it is connected and when its posture or `Deliver` changes, sends once, and
// after the answer of Send or Steer reads `to`'s queue (`/api/queue`) until it lists the message sent, a
// few times at most (`readQueueAfterSend`), so a held message's receipt says how many now
// wait. It offers no `Take back`, so its receipt doesn't say a message can
// be taken back; the Comms page, which offers it on the queue, says so. With `session`, the
// session id that holds `to`, and turns installed, each check reads turns' `/api/sessions`
// too, so the line says when that session is working. A host that keeps the box itself (the Comms page) sets `box`, `view`
// and `queue` together instead, and the element draws them and reads nothing.
//
// It is desk only: through the phone's gateway it draws nothing, since comms' acts are not
// the gateway's.

import { css, html, LitElement, nothing } from "lit";
import { api, gateway, installed, times } from "/m/ui/client.js";

import {
  CHECK_AGAIN, DELIVER, FROM, OPERATOR, readQueueAfterSend, REPLY_WANTED, SEND, SendBox, STEER, STEER_SAYS,
  TEXT_MAX_CHARS,
} from "./box-model.ts";
import type { BoxView, Choice } from "./box-model.ts";
import { SHOW_ALL } from "./opened-model.ts";
import type { Queue } from "./messages-model.ts";
import { openTurns, TURNS_PATH } from "./turns-model.ts";
import { whenWords } from "./words.ts";
import type { Said } from "./words.ts";

const TAG = "moxi-comms-send";

/** The line under an act, as the box and the Comms page's `Take back` draw it. */
export const SAID_STYLES = css`
  .dry { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; column-gap: 10px; padding: 8px 2px 0;
         align-items: baseline; }
  .dry .k, .dry .d { color: var(--moxi-text-dim); }
  .dry b { font-weight: 600; }
  .dry button { padding-left: 18px; color: var(--moxi-text); }
  .dry .t { min-width: 0; overflow-wrap: anywhere; }
`;

// The text, then one line of controls with Send at its right, the only piece in the accent,
// and Steer beside it in an outline, the two kept together on one line; the line under it
// says how the message would go or went.
const STYLES = css`
  :host { display: block; min-width: 0; color: var(--moxi-text); font-family: var(--moxi-font-sans); font-size: 13px;
          line-height: 18px; }
  * { box-sizing: border-box; outline-color: var(--moxi-accent); }
  p { margin: 0; }
  button { font: inherit; color: inherit; background: none; border: 0; padding: 0; margin: 0; cursor: pointer;
           text-align: left; }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  .send { position: relative; border: 1px solid var(--moxi-border-strong); border-radius: 10px; padding: 10px 12px 9px;
          margin-top: 10px; font-size: 14px; line-height: 20px; }
  .send textarea { display: block; width: 100%; min-height: 40px; resize: vertical; border: 0; outline: 0; padding: 0;
                   margin: 0; background: none; color: var(--moxi-text); font: 14px/20px var(--moxi-font-sans); }
  .send textarea::placeholder { color: var(--moxi-text-dim); opacity: 1; }
  .send .quote { padding-bottom: 8px; margin-bottom: 8px; border-bottom: 1px solid var(--moxi-border); font-size: 13px;
                 line-height: 18px; }
  .send .quote .ql, .send .quote .d { color: var(--moxi-text-dim); }
  .send .quote .msg { white-space: pre-wrap; overflow-wrap: anywhere; }
  .send .quote .msg.cut { display: -webkit-box; -webkit-line-clamp: 4; -webkit-box-orient: vertical; overflow: hidden; }
  .send .ctl { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px 14px;
               margin-top: 8px; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; }
  .send .ctl .k { margin-right: 7px; }
  .send .ctl .sep { margin: 0 10px; }
  .send .ctl .pick { color: var(--moxi-text); }
  .send .ctl .v { margin-left: 5px; color: var(--moxi-text-dim); }
  .send .ctl .is { color: var(--moxi-text); }
  .send .go { flex: none; padding: 8px 16px; border-radius: 7px; background: var(--moxi-accent); color: var(--moxi-on-accent);
              font: 600 13px/1 var(--moxi-font-sans); }
  .send .go.off { background: none; color: var(--moxi-text-dim); box-shadow: inset 0 0 0 1px var(--moxi-border);
                  cursor: default; }
  .send .acts { flex: none; display: flex; gap: 8px; margin-left: auto; white-space: nowrap; }
  .send .steer { flex: none; padding: 8px 16px; border-radius: 7px; background: none; color: var(--moxi-text);
                 box-shadow: inset 0 0 0 1px var(--moxi-border); font: 600 13px/1 var(--moxi-font-sans); }
  .send .steer.off { color: var(--moxi-text-dim); cursor: default; }
  .menu { position: absolute; z-index: 2; left: 0; bottom: calc(100% + 6px); width: min(430px, 100%); padding: 6px 0;
          background: var(--moxi-bg-raised); border: 1px solid var(--moxi-border); border-radius: 10px;
          color: var(--moxi-text); font-size: 14px; line-height: 20px; }
  .menu button { display: grid; grid-template-columns: 20px minmax(0, 1fr); width: 100%; padding: 5px 14px; }
  .menu button:hover { background: var(--moxi-bg-hover); }
  .menu .d { display: block; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; }
`;

/** One act's line: its key, the heavy lead, the words in the text colour, the dim part, and
 * `Check again` when it follows. Styled by `SAID_STYLES`. */
export function saidLine(said: Said | null, key: string, again?: () => void): unknown {
  if (said === null) return nothing;
  return html`<div class="dry" data-line=${key} role="status"><span class="k">${said.key ?? ""}</span><span class="t">${
    said.heavy !== null ? html`<b>${said.heavy}</b> ` : nothing}${said.text}${said.dim !== null
    ? html` <span class="d">${said.dim}</span>` : nothing}</span>${said.again && again !== undefined
    ? html`<button type="button" data-action="check-again" @click=${again}>${CHECK_AGAIN}</button>`
    : html`<span></span>`}</div>`;
}

export class CommsSend extends LitElement {
  static styles = [SAID_STYLES, STYLES];

  static properties = {
    to: { type: String },
    session: { type: String },
    box: { attribute: false },
    view: { attribute: false, hasChanged: () => true },
    queue: { attribute: false },
  };

  /** The address the box is written to, as placed. */
  to: string | null = null;
  /** The session id that holds `to`, when the placing page knows it. */
  session: string | null = null;
  /** A host's box and what it shows, set together; null while the element keeps its own. */
  box: SendBox | null = null;
  view: BoxView | null = null;
  /** The host's read of the address's queue, as it holds it now, with a host's box. */
  queue: Queue | null = null;

  #own: SendBox | null = null;
  /** `to`'s queue read after the own box's last Send answered, and the session ids whose
   * turn turns' last read found open. */
  #queue: Queue | null = null;
  #open: ReadonlySet<string> | null = null;
  /** Which menu is open, and the box it was opened in. */
  #menu: "posture" | "deliver" | null = null;
  #menuBox: SendBox | null = null;
  /** The quoted message is cut at four lines, or shown in full; by its message id. */
  #cut = new Set<string>();
  #whole = new Set<string>();

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#own?.close();
    this.#own = null;
  }

  /** Puts the focus in the text. */
  focusText(): void {
    this.renderRoot.querySelector<HTMLTextAreaElement>("textarea")?.focus();
  }

  /** The box drawn: the host's, else the element's own, made for `to` on first need. */
  #box(): SendBox | null {
    if (this.box !== null) return this.box;
    const to = this.to ?? "";
    if (to === "") return null;
    if (this.#own === null || this.#own.to !== to) {
      this.#own?.close();
      this.#queue = null;
      const box: SendBox = new SendBox(to, null, {
        post: (path, body) => {
          if (path === "api/check") void this.#readTurns();
          return api("comms", path, body);
        },
        onChange: () => this.requestUpdate(),
        onActed: (act) => { if (act === "send") void this.#readQueue(box); },
        now: () => Date.now() / 1000,
        hasCache: installed("cache"),
        offersTakeBack: false,
      });
      this.#own = box;
      void box.check();
    }
    return this.#own;
  }

  /** Reads `box.to`'s queue after its send; a box closed or replaced meanwhile takes no
   * answer. */
  async #readQueue(box: SendBox): Promise<void> {
    await readQueueAfterSend(
      () => api("comms", `api/queue?name=${encodeURIComponent(box.to)}`), box.sent?.answer ?? null,
      (queue) => { this.#queue = queue; this.requestUpdate(); },
      () => this.#own !== box || box.closed);
  }

  async #readTurns(): Promise<void> {
    const session = this.session ?? "";
    if (session === "" || !installed("turns")) return;
    const result = await api("turns", TURNS_PATH);
    if (!this.isConnected) return;
    this.#open = result.status === 200 ? openTurns(result.data) : null;
    this.requestUpdate();
  }

  render() {
    if (gateway()) return nothing;
    const box = this.#box();
    if (box === null) return nothing;
    if (this.#menuBox !== box) {
      this.#menu = null;
      this.#menuBox = box;
    }
    const session = this.session ?? "";
    const view = this.box !== null && this.view !== null ? this.view
      : box.view({ when: (at) => whenWords(at, null, times), queue: this.#queue,
                   working: (qualified) => qualified === box.to && session !== "" && (this.#open?.has(session) ?? false) });
    const quote = view.quote;
    const quoteId = box.reply?.message_id ?? "";
    const deliver = view.deliver;
    const steer = view.steer;
    const queue = (): Queue | null => (this.box !== null ? this.queue : this.#queue);
    return html`<div class="send" data-part="box" data-to=${box.to}>
        ${quote !== null ? html`<div class="quote" data-line="quote"><p class="ql">${quote.lead}</p><p
          class=${this.#whole.has(quoteId) ? "msg" : "msg cut"} data-message=${quoteId}>${quote.text}</p>${
          this.#cut.has(quoteId) && !this.#whole.has(quoteId) ? html`<button type="button" class="d" data-action="show-all"
            @click=${() => { this.#whole.add(quoteId); this.requestUpdate(); }}>${SHOW_ALL}</button>` : nothing}</div>`
          : nothing}
        <textarea data-field="text" aria-label=${view.placeholder} placeholder=${view.placeholder}
          maxlength=${TEXT_MAX_CHARS} .value=${box.text} ?readonly=${view.sending}
          @input=${(event: Event) => box.setText((event.target as HTMLTextAreaElement).value)}></textarea>
        <div class="ctl"><span class="cl"><span class="k">${FROM}</span><span class="is" data-line="from">${OPERATOR}</span><span
          class="sep">·</span><span class="k">${REPLY_WANTED}</span>${this.#pick("posture", view.posture.word,
            view.posture.menu, (value) => box.setPosture(value))}${deliver !== null ? html`<span class="sep">·</span><span
          class="k">${DELIVER}</span>${deliver.menu !== null ? this.#pick("deliver", deliver.word, deliver.menu,
            (value) => box.setHeld(value)) : html`<span class="is" data-line="deliver">${deliver.word}</span>`}` : nothing}</span>
          <span class="acts">${steer !== null ? html`<button type="button" class=${steer.ready ? "steer" : "steer off"}
            data-action="steer" aria-label=${STEER_SAYS} title=${STEER_SAYS} ?disabled=${!steer.ready}
            @click=${() => void box.steer(queue())}>${STEER}</button>` : nothing}<button type="button"
            class=${view.ready ? "go" : "go off"} data-action="send" ?disabled=${!view.ready}
            @click=${() => void box.send(queue())}>${SEND}</button></span></div>
      </div>
      ${saidLine(view.line, "dry", () => void box.check())}`;
  }

  /** A control of the box that opens a menu: its word and `▾`, and the menu while open. */
  #pick<V>(which: "posture" | "deliver", word: string, menu: Choice<V>[], set: (value: V) => void) {
    const open = this.#menu === which;
    const close = (): void => { this.#menu = null; this.requestUpdate(); };
    return html`<button type="button" class="pick" data-action=${which} aria-haspopup="menu"
        aria-expanded=${open ? "true" : "false"} @click=${() => { this.#menu = open ? null : which; this.requestUpdate(); }}
        >${word}<span class="v" aria-hidden="true">▾</span></button>${open ? html`<div class="menu" role="menu"
        data-menu=${which} @keydown=${(event: KeyboardEvent) => { if (event.key === "Escape") close(); }}>${
        menu.map((choice) => html`<button type="button" role="menuitemradio" aria-checked=${choice.current ? "true" : "false"}
          data-choice=${String(choice.value)} @click=${() => { this.#menu = null; set(choice.value); this.requestUpdate(); }}
          ><span aria-hidden="true">${choice.current ? "✓" : ""}</span><span>${choice.label}${choice.says !== null
            ? html`<span class="d">${choice.says}</span>` : nothing}</span></button>`)}</div>` : nothing}`;
  }

  /** Marks the quote when a four-line cut hides part of it. */
  protected updated(changed: Map<PropertyKey, unknown>): void {
    super.updated(changed);
    const node = this.renderRoot.querySelector<HTMLElement>(".quote .msg.cut");
    const id = node?.dataset.message;
    if (node && id !== undefined && node.scrollHeight > node.clientHeight + 1 && !this.#cut.has(id)) {
      this.#cut.add(id);
      this.requestUpdate();
    }
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, CommsSend);
