// <moxi-sessions-session-facts>: sessions' facts for Home. It draws nothing; it reports, in
// a bubbling, composed `moxi-home-facts` event, what `homeFacts` makes of `/api/names`: by
// session claim, `<harness>/<session id>`, the name typed in the harness for each of the
// newest sessions that has one. Home hands those facts to the row components that draw
// sessions, which show the name over their own.
//
// It reads `/api/names` when it is connected and then once a minute, and reads nothing of
// another module's. While the document is hidden its timer stops; it reads once when the
// document shows again. A read that fails, is refused or finds sessions gone reports null;
// the next good read puts the facts back. It reports only when what it would say changed,
// and always once after its first read since it was connected.
//
// On the phone it reads nothing and reports nothing: sessions' routes are not the gateway's.

import { api, gateway } from "/m/ui/client.js";

import { goodValue } from "./facts.ts";
import { Feed } from "./feed.ts";
import { HOME_FACTS_EVENT, homeFacts, NAMES_READ_MS, parseNames } from "./home-facts.ts";
import type { NamesAnswer } from "./home-facts.ts";

const TAG = "moxi-sessions-session-facts";

export class SessionsSessionFacts extends HTMLElement {
  #feed: Feed<NamesAnswer> | null = null;
  #timer: ReturnType<typeof setInterval> | null = null;
  /** The last report sent, as JSON; undefined until the first read since connecting. */
  #last: string | undefined = undefined;
  #shown = (): void => {
    if (document.visibilityState === "visible") this.#follow();
    else this.#pause();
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
    this.#feed = new Feed<NamesAnswer>(() => api("sessions", "api/names"), parseNames, () => this.#report());
    document.addEventListener("visibilitychange", this.#shown);
    if (document.visibilityState === "visible") this.#follow();
  }

  disconnectedCallback(): void {
    document.removeEventListener("visibilitychange", this.#shown);
    this.#pause();
    this.#feed?.close();
    this.#feed = null;
  }

  /** Reads once, then again on the timer. */
  #follow(): void {
    const feed = this.#feed;
    if (feed === null) return;
    void feed.refresh();
    if (this.#timer === null) this.#timer = setInterval(() => void this.#feed?.refresh(), NAMES_READ_MS);
  }

  #pause(): void {
    if (this.#timer !== null) clearInterval(this.#timer);
    this.#timer = null;
  }

  #report(): void {
    const feed = this.#feed;
    if (feed === null || feed.loading) return;
    const detail = homeFacts(goodValue(feed));
    const text = JSON.stringify(detail);
    if (text === this.#last) return;
    this.#last = text;
    this.dispatchEvent(new CustomEvent(HOME_FACTS_EVENT, { detail, bubbles: true, composed: true }));
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, SessionsSessionFacts);
