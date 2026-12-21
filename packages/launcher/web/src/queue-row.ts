// <moxi-launcher-queue-row>: Home's Queue row. It says in one line how many queued jobs
// run, wait and are held by hand, and reports that line to Home with a `moxi-home-row`
// event, with the three counts as figures; with no such job it reports null and Home
// shows no row. It draws nothing of its own: the whole queue is the `queue` block on the
// Modules page.
//
// It reads `/api/queue` each time it is connected and each time the document is shown
// again, and follows the topic `queue`. When a read fails it keeps its last line until a
// read succeeds. The phone reads no queue route, so there it reports null. The line is
// worked out in `queue-model.ts`.

import { LitElement } from "lit";
import { api, gateway, subscribe } from "./client.ts";

import { Feed, parseQueue } from "./feed.ts";
import type { QueueJobs } from "./feed.ts";
import { queueReport } from "./queue-model.ts";

const TAG = "moxi-launcher-queue-row";

export class LauncherQueueRow extends LitElement {
  #feed: Feed<QueueJobs> | null = null;
  /** The last queue read, kept while Home moves the row, so a move reports no null. */
  #value: QueueJobs | null = null;
  #stop: (() => void) | null = null;
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#feed?.refresh();
  };

  connectedCallback(): void {
    super.connectedCallback();
    if (gateway()) {
      this.#report();
      return;
    }
    const feed = new Feed<QueueJobs>(() => api("launcher", "api/queue"), parseQueue, () => {
      if (feed.value === null) return;
      this.#value = feed.value;
      this.#report();
    });
    this.#feed = feed;
    void feed.refresh().then(() => {
      if (this.#feed === feed) this.#stop = subscribe("launcher", "queue", (data) => feed.topic(data));
    });
    document.addEventListener("visibilitychange", this.#shown);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#feed?.close();
    this.#feed = null;
    this.#stop?.();
    this.#stop = null;
    document.removeEventListener("visibilitychange", this.#shown);
  }

  /** Tells Home the row's line. */
  #report(): void {
    this.dispatchEvent(new CustomEvent("moxi-home-row", {
      detail: gateway() ? null : queueReport(this.#value), bubbles: true, composed: true,
    }));
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, LauncherQueueRow);
