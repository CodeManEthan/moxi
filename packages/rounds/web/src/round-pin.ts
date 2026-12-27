// <moxi-rounds-round-pin key find>: rounds' kind of pin, `round`, keyed by a round's name
// `<project>/<slug>`. The shell places it (ui's `docs/panels.md`, "What a kind's block
// draws and sends"). With `key` it draws that round's row, its mark, its name, the
// questions that wait on the operator and its step, greyed once the round is closed, and
// sends `moxi-pin-state` whenever that changes. With `find` and no `key` it draws nothing
// and sends `moxi-pin-options`, every open round, then the closed ones; the shell filters
// them by the text typed, so a new `find` sends nothing new. What it says is worked out in
// `round-pin-model.ts`.
//
// Every pin of a tab and the finder share one read of `/api/rounds` and one subscription
// to the topic `rounds`: the first block to connect starts them, the last to leave ends
// them, and each block is told when the board changes. The read is done again when the tab
// is shown again. A read that fails keeps each row as it was and gives the finder the
// reason. On the phone, which reaches no route of rounds', it reads nothing and sends
// nothing, and the shell shows each pin's stored label.

import { api, gateway, subscribe, times } from "/m/ui/client.js";

import { Feed } from "./feed.ts";
import type { CountedBoard } from "./questions-model.ts";
import { parseCountedBoard } from "./questions-model.ts";
import type { PinOptions, PinRow, PinState } from "./round-pin-model.ts";
import { pinOptions, roundPin } from "./round-pin-model.ts";

const TAG = "moxi-rounds-round-pin";
const MODULE = "rounds";

const STYLES = `
  :host { display: block; color: var(--moxi-text); font-size: 14px; line-height: 20px; }
  .name { overflow-wrap: anywhere; }
  .waits { color: var(--moxi-state-yours); white-space: nowrap; }
  .fact { color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; overflow-wrap: anywhere; }
  moxi-ui-mark { margin-right: 6px; }
  :host([data-closed]) .name { color: var(--moxi-text-dim); }
`;

let sheet: CSSStyleSheet | null = null;
function styles(): CSSStyleSheet {
  if (sheet === null) {
    sheet = new CSSStyleSheet();
    sheet.replaceSync(STYLES);
  }
  return sheet;
}

/** The tab's one read of the board, shared by every block while one is connected. */
class Shared {
  readonly feed: Feed<CountedBoard>;
  readonly blocks = new Set<RoundPin>();
  #stop: (() => void) | null = null;
  #closed = false;
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.feed.refresh();
  };

  constructor() {
    this.feed = new Feed<CountedBoard>(() => api(MODULE, "api/rounds"), parseCountedBoard, () => this.#tell());
    document.addEventListener("visibilitychange", this.#shown);
    void this.feed.refresh().then(() => {
      if (!this.#closed) this.#stop = subscribe(MODULE, "rounds", (data) => this.feed.topic(data));
    });
  }

  /** Whether a first read has ended, so a block that joins can say what is known. */
  get started(): boolean {
    return !this.feed.loading;
  }

  close(): void {
    this.#closed = true;
    document.removeEventListener("visibilitychange", this.#shown);
    this.feed.close();
    this.#stop?.();
    this.#stop = null;
  }

  #tell(): void {
    for (const block of this.blocks) block.update();
  }
}

let shared: Shared | null = null;

function join(block: RoundPin): Shared {
  shared ??= new Shared();
  shared.blocks.add(block);
  return shared;
}

function leave(block: RoundPin): void {
  if (shared === null) return;
  shared.blocks.delete(block);
  if (shared.blocks.size > 0) return;
  shared.close();
  shared = null;
}

export class RoundPin extends HTMLElement {
  static get observedAttributes(): string[] {
    return ["key", "find"];
  }

  #shared: Shared | null = null;
  /** The last detail sent, as JSON with its event's type; null before the first. */
  #said: string | null = null;

  connectedCallback(): void {
    if (gateway()) return;
    this.#shared = join(this);
    if (this.#shared.started) this.update();
  }

  disconnectedCallback(): void {
    leave(this);
    this.#shared = null;
    this.#said = null;
  }

  attributeChangedCallback(name: string, before: string | null, after: string | null): void {
    if (before === after || this.#shared === null) return;
    if (name === "key") this.#said = null;
    if (this.#shared.started) this.update();
  }

  /** Draws and sends what the board now says. */
  update(): void {
    const feed = this.#shared?.feed;
    if (!feed || !this.isConnected) return;
    const key = this.getAttribute("key");
    if (key !== null) {
      const said = roundPin(feed, key, times);
      if (said === null) return;
      this.#draw(said.state.gone ? null : said.row);
      this.#send("moxi-pin-state", said.state);
      return;
    }
    if (this.getAttribute("find") === null) return;
    const options = pinOptions(feed, times);
    if (options !== null) this.#send("moxi-pin-options", options);
  }

  #draw(row: PinRow | null): void {
    const root = this.shadowRoot ?? this.attachShadow({ mode: "open" });
    root.adoptedStyleSheets = [styles()];
    this.toggleAttribute("data-closed", row?.closed === true);
    if (row === null) {
      root.replaceChildren();
      return;
    }
    const parts: Node[] = [];
    const mark = row.mark;
    if (mark !== "") {
      const shape = document.createElement("moxi-ui-mark");
      shape.setAttribute("plain", "");
      shape.setAttribute("state", mark);
      parts.push(shape);
    }
    const name = document.createElement("span");
    name.className = "name";
    name.textContent = row.name;
    parts.push(name);
    if (row.questions !== null) {
      const waits = document.createElement("span");
      waits.className = "waits";
      waits.textContent = row.questions;
      parts.push(document.createTextNode(" "), waits);
    }
    const fact = document.createElement("span");
    fact.className = "fact";
    fact.textContent = row.fact;
    parts.push(document.createTextNode(" "), fact);
    root.replaceChildren(...parts);
  }

  #send(type: "moxi-pin-state" | "moxi-pin-options", detail: PinState | PinOptions): void {
    const said = `${type}\n${JSON.stringify(detail)}`;
    if (said === this.#said) return;
    this.#said = said;
    this.dispatchEvent(new CustomEvent(type, { detail, bubbles: true, composed: true }));
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, RoundPin);

declare global {
  interface HTMLElementTagNameMap {
    [TAG]: RoundPin;
  }
}
