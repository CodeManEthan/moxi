// <moxi-comms-panel-feed> reads mail state on Home and again on each roster value.
// The shell draws the feed. A failed read leaves the last report in place.

import { api, gateway, subscribe } from "/m/ui/client.js";

import { Feed } from "./feed.ts";
import type { PanelFeed } from "./panel-feed-model.ts";
import { panelFeed } from "./panel-feed-model.ts";

const TAG = "moxi-comms-panel-feed";
const MODULE = "comms";

export class CommsPanelFeed extends HTMLElement {
  #feed: Feed<PanelFeed> | null = null;
  #stop: (() => void) | null = null;
  #said: string | null = null;

  connectedCallback(): void {
    if (gateway()) return;
    const feed = new Feed(() => api(MODULE, "api/mail-state"), panelFeed,
                          () => this.#report(feed), { clocked: false });
    this.#feed = feed;
    void feed.refresh();
    this.#stop = subscribe(MODULE, "roster", () => { void feed.refresh(); });
  }

  disconnectedCallback(): void {
    this.#stop?.();
    this.#stop = null;
    this.#feed?.close();
    this.#feed = null;
    this.#said = null;
  }

  #report(feed: Feed<PanelFeed>): void {
    if (feed !== this.#feed || !this.isConnected || feed.failure !== null) return;
    const detail = feed.gone ? { tiles: [], items: [] } : feed.value;
    if (detail === null) return;
    const said = JSON.stringify(detail);
    if (this.#said === said) return;
    this.#said = said;
    this.dispatchEvent(new CustomEvent("moxi-panel-feed", { detail, bubbles: true, composed: true }));
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, CommsPanelFeed);

declare global {
  interface HTMLElementTagNameMap {
    [TAG]: CommsPanelFeed;
  }
}
