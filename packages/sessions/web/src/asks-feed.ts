import { api, subscribe } from "/m/ui/client.js";

import { parseInteractions, parseLiveSessions } from "./acp-model.ts";
import type { Interaction, LiveSession } from "./acp-model.ts";
import { askKey, phoneWaitingLine, waitingAsks, waitingCards } from "./asks.ts";
import type { AskCard, WaitingAsk } from "./asks.ts";
import { LIVE_PATH, LIVE_TOPIC, liveRead, parseLive } from "./live.ts";
import type { LiveRead } from "./live.ts";

export interface DeskSessions {
  read: LiveRead | null;
  follow: boolean;
  sessions: readonly LiveSession[];
}

/** One snapshot for the waiting cards and desk rows. Topic values win over
 * older reads. Ask IDs take stale text away before the replacement read lands.
 * `emptyLine` is what a paired phone says with no card to draw, null at the desk. */
export class AsksFeed {
  cards: AskCard[] = [];
  emptyLine: string | null = null;
  rows: Map<string, WaitingAsk> = new Map();
  deskSessions: DeskSessions | null = null;
  // The last usable list keeps its cards if the next read or topic value fails.
  #interactions: Interaction[] | null | undefined;
  #interactionReadFailed = false;
  #phoneSessions: LiveSession[] = [];
  #records = new Map<string, Interaction>();
  #askTimes = new Map<string, number>();
  #timer: ReturnType<typeof setTimeout> | undefined;
  #interactionRevision = 0;
  #sessionRevision = 0;
  #askRevision = 0;
  #readingInteractions = false;
  #readingSessions = false;
  #sessionsAgain = false;
  #readingAsks = false;
  #closed = false;
  #stops: (() => void)[];
  #changed: () => void;
  #desk: boolean;

  constructor({ changed, desk }: { changed: () => void; desk: boolean }) {
    this.#changed = changed;
    this.#desk = desk;
    this.#stops = [
      subscribe("turns", "interactions", (data) => {
        const value = parseInteractions(data);
        if (value === null) {
          if (!this.#desk && !this.#interactionReadFailed) {
            this.#interactionReadFailed = true;
            this.#wake();
          }
          void this.#readInteractions();
          return;
        }
        this.#interactionRevision += 1;
        this.#interactions = value;
        this.#interactionReadFailed = false;
        this.#wake();
      }),
      subscribe("turns", LIVE_TOPIC, (data) => {
        if (this.#desk) {
          this.#sessionRevision += 1;
          const live = parseLive(data);
          if (live === null) {
            this.#sessionsAgain = this.#readingSessions;
            void this.#readSessions();
            return;
          }
          this.#sessionsAgain = false;
          this.#takeDeskSessions({ value: live, failure: null }, parseLiveSessions(data), true);
          return;
        }
        const value = parseLiveSessions(data);
        if (value !== null) {
          this.#phoneSessions = value.map((row) => ({ ...row, asks: null }));
          this.#wake();
        }
      }),
    ];
  }

  refresh(): void {
    void this.#readInteractions();
    if (this.#desk) void this.#readSessions();
  }

  async #readInteractions(): Promise<void> {
    if (this.#closed || this.#readingInteractions) return;
    const revision = this.#interactionRevision;
    this.#readingInteractions = true;
    try {
      const answer = await api("turns", "api/interactions");
      if (this.#closed || revision !== this.#interactionRevision) return;
      const value = answer.status === 200 ? parseInteractions(answer.data) : null;
      this.#interactionReadFailed = value === null;
      const takeList = value !== null || this.#interactions === undefined;
      if (takeList) this.#interactions = value;
      if (takeList || !this.#desk) this.#wake();
    } finally {
      this.#readingInteractions = false;
    }
  }

  async #readSessions(): Promise<void> {
    if (this.#closed || this.#readingSessions) return;
    this.#readingSessions = true;
    try {
      do {
        this.#sessionsAgain = false;
        const revision = this.#sessionRevision;
        const answer = await api("turns", LIVE_PATH);
        if (this.#closed) return;
        if (revision !== this.#sessionRevision) continue;
        const read = liveRead(answer);
        const value = read?.value ? parseLiveSessions(answer.data) : null;
        this.#takeDeskSessions(read, value, false);
      } while (this.#sessionsAgain);
    } finally {
      this.#readingSessions = false;
    }
  }

  #takeDeskSessions(read: LiveRead | null, value: LiveSession[] | null, follow: boolean): void {
    // A failed session read does not revoke the last list of open IDs.
    this.deskSessions = { read, follow, sessions: value ?? this.deskSessions?.sessions ?? [] };
    if (value !== null) {
      const now = Date.now() / 1000;
      const keys = value.flatMap((row) => (row.asks ?? []).map((id) => askKey(row.key, id)));
      const askTimes = new Map(keys.map((key) => [key, this.#askTimes.get(key) ?? now]));
      if (askTimes.size !== this.#askTimes.size || keys.some((key) => !this.#askTimes.has(key))) {
        this.#askRevision += 1;
        this.#askTimes = askTimes;
        for (const key of this.#records.keys()) {
          if (!askTimes.has(key)) this.#records.delete(key);
        }
      }
    }
    void this.#readAsks();
    this.#wake();
  }

  async #readAsks(): Promise<void> {
    if (this.#closed || this.#readingAsks || this.#records.size === this.#askTimes.size) return;
    const revision = this.#askRevision;
    this.#readingAsks = true;
    try {
      const answer = await api("turns", "api/asks");
      if (this.#closed || revision !== this.#askRevision) return;
      const value = answer.status === 200 ? parseInteractions(answer.data, "asks") : null;
      this.#records.clear();
      for (const one of value ?? []) {
        const key = askKey(one.session_key, one.interaction);
        if (one.closed_at === null && this.#askTimes.has(key)) this.#records.set(key, one);
      }
      this.#wake();
    } finally {
      this.#readingAsks = false;
      if (revision !== this.#askRevision) void this.#readAsks();
    }
  }

  close(): void {
    this.#closed = true;
    for (const stop of this.#stops) stop();
    clearTimeout(this.#timer);
  }

  #wake(): void {
    clearTimeout(this.#timer);
    const sessions = this.deskSessions?.sessions ?? this.#phoneSessions;
    this.cards = waitingCards(sessions, this.#interactions ?? [], this.#records);
    const latest = this.#interactionReadFailed ? null : this.#interactions;
    this.emptyLine = this.#desk ? null : phoneWaitingLine(latest, this.cards.length);
    if (this.#desk) {
      for (const { request, session } of this.cards) {
        if (session === null) continue;
        const key = askKey(session.key, request.interaction);
        if (this.#askTimes.has(key)) this.#askTimes.set(key, request.opened_at);
      }
      const now = Date.now() / 1000;
      const { rows, next } = waitingAsks(sessions, this.cards, this.#askTimes, this.#interactions, now);
      this.rows = rows;
      if (next !== null) {
        const delay_ms = Math.min(Math.ceil((next - now) * 1000), 2 ** 31 - 1);
        this.#timer = setTimeout(() => this.#wake(), delay_ms);
      }
    }
    this.#changed();
  }
}
