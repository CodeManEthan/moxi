// <moxi-rounds-questions>: rounds' Questions row on Home. It says how many questions wait
// on the operator and in which rounds, from `/api/rounds`, and reports that to Home with a
// `moxi-home-row` event: the line, `needs` 20, the figure `open questions` and one item for
// every open question (`questions-model.ts`). It draws nothing itself: Home draws the row,
// as a link to the Rounds page. With no open question it reports nothing.
//
// It reads the route when it is connected, then follows the topic `rounds`, and reads the
// route again when the document is shown again. A read that fails keeps the last report.
// On the phone, which reaches no route of rounds', it reads nothing and reports nothing.

import { api, gateway, subscribe } from "/m/ui/client.js";

import { Feed, parseBoard } from "./feed.ts";
import type { Board } from "./feed.ts";
import { questionsReport } from "./questions-model.ts";

const TAG = "moxi-rounds-questions";
const MODULE = "rounds";

export class RoundsQuestions extends HTMLElement {
  #feed: Feed<Board> | null = null;
  #stop: (() => void) | null = null;
  /** The last report, as JSON; null before the first. */
  #said: string | null = null;
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#feed?.refresh();
  };

  connectedCallback(): void {
    if (gateway()) return;
    document.addEventListener("visibilitychange", this.#shown);
    const feed = new Feed<Board>(() => api(MODULE, "api/rounds"), parseBoard, () => this.#onValue(feed));
    this.#feed = feed;
    void feed.refresh().then(() => {
      if (this.#feed === feed) this.#stop = subscribe(MODULE, "rounds", (data) => feed.topic(data));
    });
  }

  disconnectedCallback(): void {
    document.removeEventListener("visibilitychange", this.#shown);
    this.#feed?.close();
    this.#feed = null;
    this.#stop?.();
    this.#stop = null;
    this.#said = null;
  }

  #onValue(feed: Feed<Board>): void {
    if (feed !== this.#feed || !this.isConnected) return;
    this.#report(feed.gone ? null : questionsReport(feed.value));
  }

  /** Tells Home the row's report when it changed. */
  #report(report: ReturnType<typeof questionsReport>): void {
    const said = JSON.stringify(report);
    if (said === this.#said) return;
    this.#said = said;
    this.dispatchEvent(new CustomEvent("moxi-home-row", { detail: report, bubbles: true, composed: true }));
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, RoundsQuestions);

declare global {
  interface HTMLElementTagNameMap {
    [TAG]: RoundsQuestions;
  }
}
