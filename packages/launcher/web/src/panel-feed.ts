// The launcher reports the Ended today tile and feed items. Launch and queue
// updates come through their topics. Launch and session changes refresh the ends.

import { api, gateway, installed, subscribe, times } from "/m/ui/client.js";

import { Feed, parseLaunches, parseQueue } from "./feed.ts";
import type { Launches, QueueJobs } from "./feed.ts";
import { DAY_MS, dayWindow, panelFeed, parseEnds } from "./panel-feed-model.ts";
import type { Ends } from "./panel-feed-model.ts";

const TAG = "moxi-launcher-panel-feed";
const MODULE = "launcher";

function readEnds(sinceMs: number) {
  const since = new Date(sinceMs).toISOString(); // noqa: MX7 -- cutoff for the launch log
  return api(MODULE, `api/ended?since=${encodeURIComponent(since)}`);
}

export class LauncherPanelFeed extends HTMLElement {
  #today: Feed<Ends> | null = null;
  #todaySinceMs: number | null = null;
  #recent: Feed<Ends> | null = null;
  #launches: Feed<Launches> | null = null;
  #queue: Feed<QueueJobs> | null = null;
  #midnight: number | undefined;
  #stop: Array<() => void> = [];
  #zone = new MutationObserver(() => this.#setDay());
  #said: string | null = null;

  connectedCallback(): void {
    if (gateway()) return;
    const report = () => this.#report();
    const launches = this.#launches = new Feed(
      () => api(MODULE, "api/launches?limit=100"), parseLaunches, report);
    const queue = this.#queue = new Feed(() => api(MODULE, "api/queue"), parseQueue, report);
    this.#recent = new Feed(() => readEnds(Date.now() - DAY_MS), parseEnds, report);
    this.#zone.observe(document.documentElement, {
      attributes: true, attributeFilter: ["data-time-zone"],
    });
    document.addEventListener("visibilitychange", this.#onShown);
    this.#setDay();
    void this.#recent.refresh();
    void launches.refresh().then(() => {
      if (this.#launches !== launches) return;
      this.#stop.push(subscribe(MODULE, "launches", (data) => {
        launches.topic(data);
        this.#refreshEnds();
      }));
    });
    void queue.refresh().then(() => {
      if (this.#queue === queue) this.#stop.push(subscribe(MODULE, "queue", (data) => queue.topic(data)));
    });
    this.#stop.push(subscribe(MODULE, "sessions", () => this.#refreshEnds()));
  }

  disconnectedCallback(): void {
    clearTimeout(this.#midnight);
    this.#zone.disconnect();
    document.removeEventListener("visibilitychange", this.#onShown);
    for (const stop of this.#stop.splice(0)) stop();
    for (const feed of [this.#today, this.#recent, this.#launches, this.#queue]) feed?.close();
    this.#today = this.#recent = this.#launches = this.#queue = null;
    this.#todaySinceMs = this.#said = null;
  }

  #onShown = (): void => {
    if (document.visibilityState !== "visible") return;
    this.#setDay();
    this.#refreshEnds();
  };

  #setDay(): void {
    clearTimeout(this.#midnight);
    const { sinceMs, nextMs } = dayWindow(Date.now(), times);
    if (sinceMs !== this.#todaySinceMs) {
      this.#todaySinceMs = sinceMs;
      this.#today?.close();
      this.#today = new Feed(() => readEnds(sinceMs), parseEnds, () => this.#report());
      this.#report();
      void this.#today.refresh();
    }
    this.#midnight = window.setTimeout(() => this.#setDay(), Math.max(1, nextMs - Date.now()));
  }

  #refreshEnds(): void {
    void this.#today?.refresh();
    void this.#recent?.refresh();
  }

  #report(): void {
    if (!this.isConnected) return;
    const today = this.#today;
    const count = today?.failure || today?.gone ? null : today?.value ?? undefined;
    const detail = panelFeed(count,
                             this.#recent?.value ?? null, this.#launches?.value ?? null,
                             this.#queue?.value ?? null, installed("sessions"), times);
    const said = JSON.stringify(detail);
    if (this.#said === said) return;
    this.#said = said;
    this.dispatchEvent(new CustomEvent("moxi-panel-feed", { detail, bubbles: true, composed: true }));
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, LauncherPanelFeed);

declare global {
  interface HTMLElementTagNameMap {
    [TAG]: LauncherPanelFeed;
  }
}
