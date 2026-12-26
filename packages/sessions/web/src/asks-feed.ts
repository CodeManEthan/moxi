import { api, subscribe } from "/m/ui/client.js";

import { parseInteractions, parseLiveSessions } from "./acp-model.ts";
import type { Interaction, LiveSession } from "./acp-model.ts";
import { askKey, waitingAsks, waitingCards } from "./asks.ts";
import type { AskCard, WaitingAsk } from "./asks.ts";

/** One snapshot for the waiting cards and desk rows. Topic values win over
 * older reads. Ask IDs take stale text away before the replacement read lands. */
export class AsksFeed {
  cards: AskCard[] = [];
  rows: Map<string, WaitingAsk> = new Map();
  #interactions: Interaction[] | null | undefined;
  #sessions: LiveSession[] = [];
  #records = new Map<string, Interaction>();
  #seen = new Map<string, number>();
  #timer: ReturnType<typeof setTimeout> | undefined;
  #interactionRevision = 0;
  #sessionRevision = 0;
  #askRevision = 0;
  #readingInteractions = false;
  #readingSessions = false;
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
          void this.#readInteractions();
          return;
        }
        this.#interactionRevision += 1;
        this.#interactions = value;
        this.#wake();
      }),
      subscribe("turns", "sessions", (data) => {
        const value = parseLiveSessions(data);
        if (value !== null) {
          this.#sessionRevision += 1;
          this.#takeSessions(value);
        }
      }),
    ];
  }

  refresh(): void {
    void this.#readInteractions();
    if (this.#desk) {
      void this.#readSessions();
      void this.#readAsks();
    }
  }

  async #readInteractions(): Promise<void> {
    if (this.#closed || this.#readingInteractions) return;
    const revision = this.#interactionRevision;
    this.#readingInteractions = true;
    try {
      const answer = await api("turns", "api/interactions");
      if (this.#closed || revision !== this.#interactionRevision) return;
      const value = answer.status === 200 ? parseInteractions(answer.data) : null;
      if (value !== null || this.#interactions === undefined) {
        this.#interactions = value;
        this.#wake();
      }
    } finally {
      this.#readingInteractions = false;
    }
  }

  async #readSessions(): Promise<void> {
    if (this.#closed || this.#readingSessions) return;
    const revision = this.#sessionRevision;
    this.#readingSessions = true;
    try {
      const answer = await api("turns", "api/sessions");
      if (!this.#closed && revision === this.#sessionRevision && answer.status === 200) {
        const value = parseLiveSessions(answer.data);
        if (value !== null) this.#takeSessions(value);
      }
    } finally {
      this.#readingSessions = false;
    }
  }

  #takeSessions(value: LiveSession[]): void {
    this.#sessions = this.#desk ? value : value.map((row) => ({ ...row, asks: null }));
    if (this.#desk) {
      const now = Date.now() / 1000;
      const keys = value.flatMap((row) => (row.asks ?? []).map((id) => askKey(row.key, id)));
      const seen = new Map(keys.map((key) => [key, this.#seen.get(key) ?? now]));
      if (seen.size !== this.#seen.size || keys.some((key) => !this.#seen.has(key))) {
        this.#askRevision += 1;
        this.#seen = seen;
        for (const key of this.#records.keys()) {
          if (!seen.has(key)) this.#records.delete(key);
        }
      }
      void this.#readAsks();
    }
    this.#wake();
  }

  async #readAsks(): Promise<void> {
    if (this.#closed || this.#readingAsks || this.#records.size === this.#seen.size) return;
    const revision = this.#askRevision;
    this.#readingAsks = true;
    try {
      const answer = await api("turns", "api/asks");
      if (this.#closed || revision !== this.#askRevision) return;
      const value = answer.status === 200 ? parseInteractions(answer.data, "asks") : null;
      this.#records.clear();
      for (const one of value ?? []) {
        const key = askKey(one.session_key, one.interaction);
        if (one.closed_at === null && this.#seen.has(key)) this.#records.set(key, one);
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
    this.cards = waitingCards(this.#sessions, this.#interactions ?? [], this.#records);
    if (this.#desk) {
      const now = Date.now() / 1000;
      const { rows, next } = waitingAsks(this.#sessions, this.cards, this.#seen, this.#interactions, now);
      this.rows = rows;
      if (next !== null) {
        const delay_ms = Math.min(Math.ceil((next - now) * 1000), 2 ** 31 - 1);
        this.#timer = setTimeout(() => this.#wake(), delay_ms);
      }
    }
    this.#changed();
  }
}
