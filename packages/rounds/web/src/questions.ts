// <moxi-rounds-questions>: rounds' Questions row on Home. It reports to Home with a
// `moxi-home-row` event what `questionsReport` (`questions-model.ts`) makes of
// `/api/rounds`: the line of the open questions and the rounds that hold them, `needs` 20,
// the figure `open questions`, one item for every open question and one for every
// decision put to the operator, and `also`, the jobs and switches that wait on the Rounds
// page. It draws nothing itself: Home draws the row, as a link to the Rounds page.
//
// Which layout Home is in comes from ui's topic `modules`: the desk layout while a present
// module declares a `tools` component, the rows until the first value says so. On the
// rows it reports only while a question is open, and a read that fails keeps the last
// report. On the desk it reports while it has a line, an item or an `also`, and a read
// that fails, or a board rounds could not read, gives the last good report with
// `unread`, until the next good read. A change of layout reports again. A route that
// answers 404 reports null.
//
// It reads the route when it is connected, then follows the topic `rounds`, and reads the
// route again when the document is shown again. On the phone, which reaches no route of
// rounds', it reads nothing and reports nothing.

import { api, gateway, subscribe } from "/m/ui/client.js";

import { Feed } from "./feed.ts";
import type { CountedBoard, QuestionsReport } from "./questions-model.ts";
import { isDesk, lastGood, parseCountedBoard, questionsReport } from "./questions-model.ts";

const TAG = "moxi-rounds-questions";
const MODULE = "rounds";

export class RoundsQuestions extends HTMLElement {
  #feed: Feed<CountedBoard> | null = null;
  #stop: (() => void) | null = null;
  #stopModules: (() => void) | null = null;
  /** Whether Home is the desk layout, as ui's topic `modules` last said. */
  #desk = false;
  /** The last board read in `state` `up`. */
  #good: CountedBoard | null = null;
  /** The last report, as JSON; null before the first. */
  #said: string | null = null;
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#feed?.refresh();
  };

  connectedCallback(): void {
    if (gateway()) return;
    document.addEventListener("visibilitychange", this.#shown);
    const feed = new Feed<CountedBoard>(() => api(MODULE, "api/rounds"), parseCountedBoard,
                                        () => this.#onValue(feed));
    this.#feed = feed;
    this.#stopModules = subscribe("ui", "modules", (data) => {
      const desk = isDesk(data);
      if (desk === this.#desk) return;
      this.#desk = desk;
      if (!feed.loading) this.#onValue(feed);
    });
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
    this.#stopModules?.();
    this.#stopModules = null;
    this.#said = null;
  }

  #onValue(feed: Feed<CountedBoard>): void {
    if (feed !== this.#feed || !this.isConnected) return;
    this.#good = lastGood(this.#good, feed.value);
    // While the first board is read, what waits and what of it is counted are whole in
    // what is read so far.
    const soFar = feed.value === null && feed.reading !== null ? parseCountedBoard(feed.soFar) : null;
    this.#report(feed.gone ? null : questionsReport(feed.value ?? soFar, {
      desk: this.#desk, failed: feed.failure !== null, good: this.#good,
      reading: feed.value === null && feed.reading !== null && soFar === null }));
  }

  /** Tells Home the row's report when it changed. */
  #report(report: QuestionsReport | null): void {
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
