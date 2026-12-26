// How turns' panel reads its data: the route first, then the topic, with every answer that
// isn't a readable 200 mapped to a state. No DOM and no Lit here, so the Node tests drive
// it with a stubbed `read` and clock.

import type { ApiResult } from "/m/ui/client.js";
import { setHarnessNames } from "./harness-names.ts";

/** The last `session.ready` an endpoint raised. */
export interface Ready {
  source: string | null;
  /** The session id the ready was raised for. */
  session_id: string | null;
  at: number | null;
}

/** One session's facts, as its last read gave them. */
export interface Facts {
  /** The session id the reading was taken under. */
  session_id: string | null;
  turn_number: number;
  turn_open: boolean;
  /** When the open turn started, epoch seconds; null when no turn is open and while an
   * open turn waits for its tie. */
  turn_started_at: number | null;
  /** Busy subagents; null when they could not be listed. */
  agents: number | null;
  /** On a session with `has_box`: true for a draft, false for an empty box, null when the
   * box was not read. */
  draft: boolean | null;
  /** The reading is not one moment: the turn ledger moved while it was read. */
  stale: boolean;
  ready: Ready | null;
  /** When the read was made, epoch seconds on the server's clock. */
  at: number;
  /** When the session's last turn ended, as its endpoint keeps it; null before the first
   * end at this session id. */
  ended_at: number | null;
  /** Why the live part did not read: `timeout` (the session did not answer in time) or
   * `failed`; null when it answered. */
  live_error: string | null;
  /** Open interactions; null where the session has none to count. */
  interactions?: number | null;
}

/** One subagent, teammate or background shell. */
export interface Agent {
  id: string;
  kind: string;
  state: string;
  final: boolean | null;
  description: string | null;
  parent_id: string | null;
}

export interface Agents {
  entries: Agent[];
  complete: boolean;
}

/** One session turns can reach. `cwd` is display-only: nothing builds a request from it. */
export interface Session {
  /** The endpoint's name, fixed for its life: the row's identity. */
  key: string;
  harness: string;
  pid: number | null;
  session_id: string | null;
  cwd: string | null;
  started: number | null;
  capabilities: string[];
  endpoint_version: string | null;
  mod_version: string | null;
  trouble: string | null;
  facts: Facts | null;
  agents: Agents | null;
  /** Why a read failed, as one sentence (with a read failed, the reason it failed); null
   * when every read answered. */
  read_error: string | null;
  /** When the last turn ended, sent only while the latest facts show no turn open: the
   * endpoint's own, else the time the page server's watch saw it; else null. */
  ended_at: number | null;
  /** Whether turns reads this harness's prompt box, so `facts.draft` can be true. */
  has_box: boolean;
  /** When a run of unread readings began: a facts or agents read failed, or the facts
   * reading has `agents` null. The watch alone being down doesn't count. */
  unread_since: number | null;
  /** The name the person typed for the session in the harness; null when there is none. */
  typed_name: string | null;
  /** The ids of the requests the session holds open, Claude Code's too; null for a
   * session without the `interactions` capability and on the phone, and absent from a
   * turns that sends no such field. An empty list says nothing is asked. */
  asks?: string[] | null;
}

/** Whether Claude Code sessions started by hand run with turns: `start` (they do), `setup`
 * (`moxi install turns` would make it so), `absent` (Claude Code was not found when turns
 * was installed), or null when that can't be told. */
export type ClaudeReach = "start" | "setup" | "absent" | null;

/** What this machine can show: how Claude Code sessions reach turns, and whether
 * launched Codex sessions can run under turns' host. */
export interface Reach {
  claude: ClaudeReach;
  codex: boolean;
}

/** The value of `/api/sessions` (without `now`) and of the topic `sessions`. */
export interface SessionList {
  /** False until the page server's first scan has finished. */
  listed: boolean;
  /** Null unless the page server's last scan failed; then one sentence. */
  detail: string | null;
  /** The page server's home folder, for writing a folder in `~` form; null when not sent. */
  home: string | null;
  /** Null until the page server's first reach read has answered. */
  reach: Reach | null;
  sessions: Session[];
}

/** A request that gave no readable value. */
export interface Failure {
  /** The answer's status: 0 when no answer came, 200 for a body that can't be read. */
  status: number;
  /** One line saying what went wrong. */
  why: string;
}

/** How many times a 503 (the page server's in-flight cap) is read again, 1 s apart. */
export const RETRIES = 3;
export const RETRY_MS = 1000;

const CLAUDE_REACH = new Set(["start", "setup", "absent"]);

/** The list's `reach`, or null when it is not one. A `claude` word the page doesn't know
 * reads as null: it can't be told. */
export function parseReach(data: unknown): Reach | null {
  if (typeof data !== "object" || data === null) return null;
  const { claude, codex } = data as Record<string, unknown>;
  if (typeof codex !== "boolean") return null;
  return { claude: typeof claude === "string" && CLAUDE_REACH.has(claude) ? claude as ClaudeReach : null,
           codex };
}

/** The route's or the topic's value, or null when it isn't one. A row with no text `key`
 * is dropped, since it can't be told apart from the others. */
export function parseList(data: unknown): SessionList | null {
  if (typeof data !== "object" || data === null) return null;
  const { listed, detail, home, reach, sessions } = data as Record<string, unknown>;
  if (typeof listed !== "boolean" || !Array.isArray(sessions)) return null;
  if (detail !== null && detail !== undefined && typeof detail !== "string") return null;
  const rows = sessions.filter((row): row is Session =>
    typeof row === "object" && row !== null && typeof (row as Session).key === "string");
  return { listed, detail: detail ?? null, home: typeof home === "string" && home !== "" ? home : null,
           reach: parseReach(reach), sessions: rows };
}

/** The line a failure shows. */
export function failureWhy(status: number): string {
  if (status === 0) return "no answer from the shell";
  if (status === 200) return "turns' page server sent an answer that can't be read";
  return `turns' page server answered ${status}`;
}

type Wait = (ms: number) => Promise<void>;
const sleep: Wait = (ms) => new Promise((done) => setTimeout(done, ms));

/** Runs one read at a time and coalesces calls made during a read. An accepted topic
 * event supersedes the value of a read already in flight. */
export class Refresh {
  #read: (current: () => boolean) => Promise<void>;
  #running: Promise<void> | null = null;
  #again = false;
  #closed = false;
  #topicRevision = 0;

  constructor(read: (current: () => boolean) => Promise<void>) {
    this.#read = read;
  }

  get closed(): boolean {
    return this.#closed;
  }

  close(): void {
    this.#closed = true;
  }

  supersede(): void {
    this.#topicRevision += 1;
  }

  run(): Promise<void> {
    if (this.#closed) return Promise.resolve();
    if (this.#running) {
      this.#again = true;
      return this.#running;
    }
    this.#running = (async () => {
      try {
        do {
          this.#again = false;
          const revision = this.#topicRevision;
          await this.#read(() => !this.#closed && revision === this.#topicRevision);
        } while (this.#again && !this.#closed);
      } finally {
        this.#running = null;
      }
    })();
    return this.#running;
  }
}

/**
 * The data the panel shows, kept current. `refresh()` reads the route; `topic()` takes a
 * topic event. `onChange` is called after every change.
 *
 * - A 200 with a readable body gives the value and the offset of the server's clock.
 * - A 503 is read again after 1 s, up to three times; then it is a failure.
 * - A 404 means the module went away while the panel was open: `gone`.
 * - Every other answer (any other status, a network failure, a body that isn't JSON or
 *   isn't the route's shape) is a failure. The last value is kept, and the next topic
 *   event or `refresh()` reads the route again.
 * - A topic event replaces the value at once while the last read succeeded and
 *   supersedes the value of a read already in flight. A failure or 404 from that read
 *   still updates the route state. If the topic value can't be used, the feed reads
 *   the route again to recover the value and the clock's offset.
 */
export class Feed<V> {
  /** The last value read, or null before the first. */
  value: V | null = null;
  /** The last request's failure, null once a read succeeds. */
  failure: Failure | null = null;
  /** The route answered 404. */
  gone = false;
  /** No read has finished yet. */
  loading = true;
  /** The server's clock minus this browser's, in seconds; null before the first read. */
  offset: number | null = null;
  /** When the value was last read, on the server's clock: the route's `now`, or the
   * server's time when a topic event came. Null before the first read. */
  readAt: number | null = null;

  #read: () => Promise<ApiResult>;
  #parse: (data: unknown) => V | null;
  #onChange: () => void;
  #wait: Wait;
  #clock: () => number;
  #refresh = new Refresh((current) => this.#once(current));

  constructor(read: () => Promise<ApiResult>, parse: (data: unknown) => V | null,
              onChange: () => void,
              { wait = sleep, clock = () => Date.now() / 1000 }: { wait?: Wait; clock?: () => number } = {}) {
    this.#read = read;
    this.#parse = parse;
    this.#onChange = onChange;
    this.#wait = wait;
    this.#clock = clock;
  }

  /** The server's time now, in epoch seconds, or null before the first read. */
  now(): number | null {
    return this.offset === null ? null : this.#clock() + this.offset;
  }

  /** Stops every change: a later answer or event is dropped. */
  close(): void {
    this.#refresh.close();
  }

  /** Reads the route; a call while a read runs makes one more read after it. */
  refresh(): Promise<void> {
    return this.#refresh.run();
  }

  /** One topic event. */
  topic(data: unknown): void {
    if (this.#refresh.closed) return;
    const value = this.#parse(data);
    if (value === null || this.offset === null || this.failure !== null || this.gone) {
      void this.refresh();
      return;
    }
    this.#refresh.supersede();
    this.#setValue(value, data);
    this.readAt = this.now();
    this.#onChange();
  }

  #setValue(value: V, data: unknown): void {
    this.value = value;
    setHarnessNames((data as Record<string, unknown> | null)?.harness_names);
  }

  async #once(current: () => boolean): Promise<void> {
    let answer = await this.#read();
    for (let tries = 0; answer.status === 503 && tries < RETRIES && !this.#refresh.closed; tries += 1) {
      await this.#wait(RETRY_MS);
      if (this.#refresh.closed) return;
      answer = await this.#read();
    }
    if (this.#refresh.closed) return;
    const data = answer.data as Record<string, unknown> | null;
    const value = answer.status === 200 ? this.#parse(data) : null;
    const now = data?.now;
    if (value !== null && typeof now === "number" && Number.isFinite(now)) {
      if (!current()) return;
      this.#setValue(value, data);
      this.offset = now - this.#clock();
      this.readAt = now;
      this.failure = null;
      this.gone = false;
    } else if (answer.status === 404) {
      this.gone = true;
      this.failure = null;
    } else {
      this.failure = { status: answer.status, why: failureWhy(answer.status) };
    }
    this.loading = false;
    this.#onChange();
  }
}
