// <moxi-turns-session-facts>: turns' facts for Home. It draws nothing; it reports, in a
// bubbling, composed `moxi-home-facts` event, what `homeFacts` makes of `/api/sessions`:
// by session claim, `<harness>/<session id>`, whether each session turns can read is
// working or idle, and since when, or that it waits on you and since when (`facts-model.ts`).
// Home hands those facts to the row components that draw sessions.
//
// It reads `/api/sessions` and `/api/interactions` when it is connected, then follows
// turns' topics `sessions` and `interactions` and reads both again every 30 seconds. While
// some session's `asks` lists an id it reads `/api/asks` too: when a list names an id it
// holds no record of, and every 30 seconds (`AskRecords` in `ask-words.ts`). A request
// shows once it has counted a second, so it reports again then. It reads nothing of
// another module's. While the document
// is hidden its timer and topic stop; it reads once when the document shows again. A read
// that fails, is refused or finds turns gone reports null; the next good read puts the
// facts back. It reports only when what it would say changed, and always once after its
// first read since it was connected.
//
// On the phone it reads nothing and reports nothing: turns' route is not the gateway's.

import { api, gateway, subscribe } from "/m/ui/client.js";

import { AskRecords, nextShowAt, Records } from "./ask-words.ts";
import { goodValue, HOME_FACTS_EVENT, homeFacts, READ_MS } from "./facts-model.ts";
import { Feed, parseList } from "./feed.ts";
import type { SessionList } from "./feed.ts";

const TAG = "moxi-turns-session-facts";

export class TurnsSessionFacts extends HTMLElement {
  #feed: Feed<SessionList> | null = null;
  #timer: ReturnType<typeof setInterval> | null = null;
  #stop: (() => void) | null = null;
  #records: Records | null = null;
  #asks: AskRecords | null = null;
  #stopRecords: (() => void) | null = null;
  /** The report again once the next request has been open long enough to show. */
  #due: ReturnType<typeof setTimeout> | undefined;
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
    const feed = new Feed<SessionList>(() => api("turns", "api/sessions"), parseList, () => {
      const list = goodValue(feed);
      if (list !== null) this.#asks?.sessions(list.sessions, feed.now());
      this.#report();
    });
    this.#feed = feed;
    this.#records = new Records(() => api("turns", "api/interactions"), () => this.#report());
    this.#asks = new AskRecords(() => api("turns", "api/asks"), () => this.#report());
    document.addEventListener("visibilitychange", this.#shown);
    if (document.visibilityState === "visible") this.#follow();
  }

  disconnectedCallback(): void {
    document.removeEventListener("visibilitychange", this.#shown);
    this.#pause();
    this.#feed?.close();
    this.#feed = null;
    this.#records?.close();
    this.#records = null;
    this.#asks?.close();
    this.#asks = null;
  }

  /** Reads once, then follows the topic and the timer. */
  #follow(): void {
    const feed = this.#feed;
    const records = this.#records;
    if (feed === null || records === null) return;
    void feed.refresh().then(() => {
      if (this.#feed === feed && this.#stop === null && document.visibilityState === "visible") {
        this.#stop = subscribe("turns", "sessions", (data) => feed.topic(data));
      }
    });
    void this.#asks?.refresh();
    void records.refresh().then(() => {
      if (this.#records === records && this.#stopRecords === null && document.visibilityState === "visible") {
        this.#stopRecords = subscribe("turns", "interactions", (data) => records.topic(data));
      }
    });
    if (this.#timer === null) {
      this.#timer = setInterval(() => {
        void this.#feed?.refresh();
        void this.#records?.refresh();
        void this.#asks?.refresh();
      }, READ_MS);
    }
  }

  #pause(): void {
    if (this.#timer !== null) clearInterval(this.#timer);
    this.#timer = null;
    this.#stop?.();
    this.#stop = null;
    this.#stopRecords?.();
    this.#stopRecords = null;
    clearTimeout(this.#due);
  }

  #report(): void {
    const feed = this.#feed;
    if (feed === null || feed.loading) return;
    const reads = { interactions: this.#records?.records ?? null, asks: this.#asks?.records ?? null,
                    countFrom: this.#asks?.countFrom };
    const now = feed.now() ?? Date.now() / 1000;
    const list = goodValue(feed);
    const detail = homeFacts(list, reads, now);
    clearTimeout(this.#due);
    const next = list === null ? null : nextShowAt(list.sessions, reads, now);
    if (next !== null) this.#due = setTimeout(() => this.#report(), (next - now) * 1000 + 50);
    const text = JSON.stringify(detail);
    if (text === this.#last) return;
    this.#last = text;
    this.dispatchEvent(new CustomEvent(HOME_FACTS_EVENT, { detail, bubbles: true, composed: true }));
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, TurnsSessionFacts);
