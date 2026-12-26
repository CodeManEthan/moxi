import { api, subscribe } from "/m/ui/client.js";

import { parseInteractions } from "./acp-model.ts";
import type { Interaction } from "./acp-model.ts";
import { nextAskAt } from "./asks.ts";
import type { AskRows } from "./asks.ts";

/** The page's open-interactions read. The topic takes precedence over a route read
 * that was already out. Closing the reader drops late answers and the grace timer. */
export class AsksFeed {
  #value: Interaction[] | null | undefined;
  #timer: ReturnType<typeof setTimeout> | undefined;
  #revision = 0;
  #reading = false;
  #closed = false;
  #stop: () => void;
  #changed: () => void;
  #trackRows: boolean;

  constructor({ changed, trackRows }: { changed: () => void; trackRows: boolean }) {
    this.#changed = changed;
    this.#trackRows = trackRows;
    this.#stop = subscribe("turns", "interactions", (data) => {
      const value = parseInteractions(data);
      if (value === null) {
        void this.refresh();
        return;
      }
      this.#revision += 1;
      this.#replace(value);
    });
  }

  async refresh(): Promise<void> {
    if (this.#closed || this.#reading) return;
    const revision = this.#revision;
    this.#reading = true;
    try {
      const answer = await api("turns", "api/interactions");
      if (this.#closed || revision !== this.#revision) return;
      const value = answer.status === 200 ? parseInteractions(answer.data) : null;
      if (value !== null || this.#value === undefined) this.#replace(value);
    } finally {
      this.#reading = false;
    }
  }

  get interactions(): readonly Interaction[] | null | undefined {
    return this.#value;
  }

  get rows(): AskRows {
    return { interactions: this.#value, now: Date.now() / 1000 };
  }

  close(): void {
    this.#closed = true;
    this.#stop();
    clearTimeout(this.#timer);
  }

  #replace(value: Interaction[] | null): void {
    this.#value = value;
    this.#wake();
  }

  #wake(): void {
    clearTimeout(this.#timer);
    const now = Date.now() / 1000;
    const next = this.#trackRows ? nextAskAt(this.#value ?? [], now) : null;
    if (next !== null) {
      const delay_ms = Math.min(Math.ceil((next - now) * 1000), 2 ** 31 - 1);
      this.#timer = setTimeout(() => this.#wake(), delay_ms);
    }
    this.#changed();
  }
}
