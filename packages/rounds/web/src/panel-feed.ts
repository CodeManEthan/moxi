// <moxi-rounds-panel-feed>: rounds' part of Home's right side. It sends the shell a
// `moxi-panel-feed` event with what `panelFeed` (`panel-feed-model.ts`) makes of
// `/api/feed`: the Live tile, the lines with an open build, and the feed's items, the
// counted open questions and decisions and the build events of the last day. It draws
// nothing itself: the shell draws the tiles and the feed.
//
// It reads the route when it is connected, then follows the topic `rounds`, which says
// only that the board changed: at each new mark it reads the route again, which answers
// from the board the server already holds, so a build that moves gives the feed its new
// line without a reload. It reads the route again when the document is shown again. A
// board rounds could not read, or a read that fails, sends nothing, and the shell keeps
// what it had; a route that answers 404 takes the tile away. On the phone, which reaches
// no route of rounds', it reads nothing and sends nothing.

import { api, gateway, subscribe } from "/m/ui/client.js";

import { Feed } from "./feed.ts";
import type { FeedBoard, PanelFeed } from "./panel-feed-model.ts";
import { panelFeed, parseFeedBoard } from "./panel-feed-model.ts";

const TAG = "moxi-rounds-panel-feed";
const MODULE = "rounds";

export class RoundsPanelFeed extends HTMLElement {
  #feed: Feed<FeedBoard> | null = null;
  #stop: (() => void) | null = null;
  /** The last detail sent, as JSON; null before the first. */
  #said: string | null = null;
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#feed?.refresh();
  };

  connectedCallback(): void {
    if (gateway()) return;
    document.addEventListener("visibilitychange", this.#shown);
    const feed = new Feed<FeedBoard>(() => api(MODULE, "api/feed"), parseFeedBoard,
                                     () => this.#onValue(feed));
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

  #onValue(feed: Feed<FeedBoard>): void {
    if (feed !== this.#feed || !this.isConnected) return;
    if (feed.gone) {
      this.#send({ tiles: [], items: [] });
      return;
    }
    if (feed.failure !== null) return;
    const made = panelFeed(feed.value);
    if (made !== null) this.#send(made);
  }

  /** Tells the shell the detail when it changed. */
  #send(detail: PanelFeed): void {
    const said = JSON.stringify(detail);
    if (said === this.#said) return;
    this.#said = said;
    this.dispatchEvent(new CustomEvent("moxi-panel-feed", { detail, bubbles: true, composed: true }));
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, RoundsPanelFeed);

declare global {
  interface HTMLElementTagNameMap {
    [TAG]: RoundsPanelFeed;
  }
}
