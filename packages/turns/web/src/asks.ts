// <moxi-turns-asks>: turns' row on Home, the sessions that wait on you. It draws nothing;
// it reports its line, in a bubbling, composed `moxi-home-row` event, as `asksRow` makes
// it (`asks-model.ts`): `needs` 20 with one item per waiting session, or null with none.
// Home sets `facts`, by session claim, and the row takes a session's `name` from it.
//
// It reads `/api/sessions` and `/api/interactions` when it is connected, then follows
// turns' topics `sessions` and `interactions` and reads both again every 30 seconds. While
// some session's `asks` lists an id it reads `/api/asks` too: when a list names an id it
// holds no record of, and every 30 seconds (`AskRecords` in `ask-words.ts`). A request
// shows once it has counted a second, so it reports again then. While the document is
// hidden its timers and topics stop; it reads once when the document shows again. A
// sessions read that fails reports null; the next good read puts the line back. A failed
// `/api/asks` read takes the requests' words away and leaves the sessions waiting. It
// reports only when its line changed, and always once after its first read since it was
// connected.
//
// On the phone it reads nothing and reports nothing: a request's words are the desk's.

import { api, gateway, installed, subscribe, times } from "/m/ui/client.js";

import { AskRecords, nextShowAt, Records } from "./ask-words.ts";
import { asksRow } from "./asks-model.ts";
import type { Named } from "./asks-model.ts";
import { goodValue, READ_MS } from "./facts-model.ts";
import { Feed, parseList } from "./feed.ts";
import type { SessionList } from "./feed.ts";

const TAG = "moxi-turns-asks";
const ROW_EVENT = "moxi-home-row";

export class TurnsAsks extends HTMLElement {
  #feed: Feed<SessionList> | null = null;
  #records: Records | null = null;
  #asks: AskRecords | null = null;
  #timer: ReturnType<typeof setInterval> | null = null;
  #due: ReturnType<typeof setTimeout> | undefined;
  #stop: (() => void) | null = null;
  #stopRecords: (() => void) | null = null;
  #facts: Readonly<Record<string, Named>> = {};
  /** The last report sent, as JSON; undefined until the first read since connecting. */
  #last: string | undefined = undefined;
  #shown = (): void => {
    if (document.visibilityState === "visible") this.#follow();
    else this.#pause();
  };

  /** Home's facts by session claim. */
  get facts(): Readonly<Record<string, Named>> {
    return this.#facts;
  }

  set facts(value: unknown) {
    this.#facts = typeof value === "object" && value !== null ? value as Record<string, Named> : {};
    this.#report();
  }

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

  /** Reads once, then follows the topics and the timer. */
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
    if (feed === null || feed.loading || this.#records?.answered !== true) return;
    const reads = { interactions: this.#records?.records ?? null, asks: this.#asks?.records ?? null,
                    countFrom: this.#asks?.countFrom };
    const now = feed.now() ?? Date.now() / 1000;
    const list = goodValue(feed);
    const detail = asksRow(list, reads, this.#facts, now, times, { hasSessions: installed("sessions") });
    clearTimeout(this.#due);
    const next = list === null ? null : nextShowAt(list.sessions, reads, now);
    if (next !== null) this.#due = setTimeout(() => this.#report(), (next - now) * 1000 + 50);
    const text = JSON.stringify(detail);
    if (text === this.#last) return;
    this.#last = text;
    this.dispatchEvent(new CustomEvent(ROW_EVENT, { detail, bubbles: true, composed: true }));
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, TurnsAsks);
