// <moxi-rounds-session-facts>: rounds' facts for Home. It draws nothing; it reports, in a
// bubbling, composed `moxi-home-facts` event, what `homeFacts` (`facts-model.ts`) makes of
// the board's `work`: by session claim, `<harness>/<session id>`, the build a session
// holds, and by `@<name>` the rounds a lead leads. Home hands those facts to the row
// components that draw sessions.
//
// It reads `/api/rounds` when it is connected, then follows rounds' topic `rounds`, and
// reads the route again when the document is shown again. It keeps no timer: while the
// topic is followed the page server gathers at least once a minute, so a build that
// turns quiet is said within that minute. A read that fails, finds rounds gone or reads a
// board rounds could not read reports null; the next good read puts the facts back. It
// reports only when what it would say changed, and always once after its first read
// since it was connected.
//
// On the phone it reads nothing and reports nothing: rounds' route is not the gateway's.

import { api, gateway, subscribe } from "/m/ui/client.js";

import { Feed } from "./feed.ts";
import type { WorkBoard } from "./facts-model.ts";
import { goodValue, HOME_FACTS_EVENT, homeFacts, parseWork } from "./facts-model.ts";

const TAG = "moxi-rounds-session-facts";
const MODULE = "rounds";

export class RoundsSessionFacts extends HTMLElement {
  #feed: Feed<WorkBoard> | null = null;
  #stop: (() => void) | null = null;
  /** The last report sent, as JSON; undefined until the first read since connecting. */
  #last: string | undefined = undefined;
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#feed?.refresh();
  };

  connectedCallback(): void {
    if (this.shadowRoot === null) {
      // A constructed sheet, which the shell's content policy lets in where a <style>
      // element is refused: the element takes no room.
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(":host { display: none; }");
      this.attachShadow({ mode: "open" }).adoptedStyleSheets = [sheet];
    }
    this.#last = undefined;
    if (gateway()) return;
    document.addEventListener("visibilitychange", this.#shown);
    const feed = new Feed<WorkBoard>(() => api(MODULE, "api/rounds"), parseWork, () => this.#report(feed));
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
  }

  #report(feed: Feed<WorkBoard>): void {
    if (feed !== this.#feed || feed.loading) return;
    const detail = homeFacts(goodValue(feed));
    const text = JSON.stringify(detail);
    if (text === this.#last) return;
    this.#last = text;
    this.dispatchEvent(new CustomEvent(HOME_FACTS_EVENT, { detail, bubbles: true, composed: true }));
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, RoundsSessionFacts);

declare global {
  interface HTMLElementTagNameMap {
    [TAG]: RoundsSessionFacts;
  }
}
