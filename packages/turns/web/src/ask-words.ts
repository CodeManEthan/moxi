// What turns says of the requests a session holds open, as plain data, so the Node tests
// check it directly: the words for them (`askWords`), which requests are open and whose
// (`asksBySession`), and the reader that keeps `/api/interactions` and its topic
// `interactions` (`Records`). Home's `asks` row, Home's session facts and the Live sessions
// page all take their words from here.
//
// A request's words are the desk's own: no surface of turns' sends them to the phone. Home's
// row and facts show a request only once it has been open `SHOW_AFTER_S`, since one opens
// before turns' guards judge it, and a request a guard answers would flash. The Live
// sessions page shows each one from the moment it opens.

import type { ApiResult } from "/m/ui/client.js";

import { Refresh } from "./feed.ts";
import type { Session } from "./feed.ts";

/** One open request, as `/api/interactions` and its topic carry it. The desk reads
 * `detail.title`, the agent's own title; `title` is the kind of call in plain words for a
 * permission, the question for a question. */
export interface Interaction {
  interaction: string;
  session_id: string | null;
  /** The owning endpoint's key, from the desk's interactions list. */
  session_key: string | null;
  title: string;
  detail: { title: string | null };
  /** When the request opened, epoch seconds on the server's clock. */
  opened_at: number;
}

/** The state's words for a session that waits on the person. */
export const WAITING_ON_YOU = "waiting on you";
/** The words for a session with more than one open request. */
export const SEVERAL = "has several requests";
/** How long a request's title may be in its words, ellipsis included. */
export const TITLE_MAX_CHARS = 80;
/** How long a request has been open before Home shows it. */
export const SHOW_AFTER_S = 1;

const isText = (value: unknown): value is string => typeof value === "string" && value !== "";

/** The request's title: the first line of the agent's own (`detail.title`), else of
 * `title`, its ends trimmed, cut to `TITLE_MAX_CHARS` with an ellipsis; empty when neither
 * holds a word. */
export function askTitle(record: Interaction): string {
  const own = record.detail.title;
  const line = (isText(own) && own.trim() !== "" ? own : record.title).trim().split(/\r?\n/)[0].trim();
  const chars = Array.from(line);
  return chars.length <= TITLE_MAX_CHARS ? line : `${chars.slice(0, TITLE_MAX_CHARS - 1).join("").trimEnd()}…`;
}

/** The words for a session's open requests: `asks: git push` for one, `has several
 * requests` for more, `waiting on you` for one with no title; null for none. */
export function askWords(records: readonly Interaction[]): string | null {
  if (records.length === 0) return null;
  if (records.length > 1) return SEVERAL;
  const title = askTitle(records[0]);
  return title === "" ? WAITING_ON_YOU : `asks: ${title}`;
}

/** One request as the route or the topic gives it, or null when it isn't one or is closed. */
function parseOne(row: unknown): Interaction | null {
  if (typeof row !== "object" || row === null) return null;
  const { interaction, session_id, session_key, title, detail, opened_at, closed_at } = row as Record<string, unknown>;
  if (!isText(interaction) || typeof opened_at !== "number" || !Number.isFinite(opened_at)) return null;
  if (closed_at !== null && closed_at !== undefined) return null;
  const own = typeof detail === "object" && detail !== null ? (detail as Record<string, unknown>).title : null;
  return { interaction, session_id: isText(session_id) ? session_id : null,
           session_key: isText(session_key) ? session_key : null,
           title: typeof title === "string" ? title : "", detail: { title: typeof own === "string" ? own : null },
           opened_at };
}

/** The open requests of the route's value (`{interactions: [...]}`) or the topic's (the
 * list itself), or null when it is neither. */
export function parseInteractions(data: unknown): Interaction[] | null {
  const rows = Array.isArray(data) ? data
    : typeof data === "object" && data !== null && Array.isArray((data as Record<string, unknown>).interactions)
      ? (data as Record<string, unknown[]>).interactions : null;
  if (rows === null) return null;
  return rows.map(parseOne).filter((one): one is Interaction => one !== null);
}

/** Open requests by owning endpoint, oldest first (ties by request id). A request
 * belongs to a row only while that endpoint lists the session the request names.
 * With `now`, include only requests open for at least `SHOW_AFTER_S`. */
export function asksBySession(records: readonly Interaction[], sessions: readonly Session[],
                              now: number | null = null): Map<string, Interaction[]> {
  const found = new Map<string, Interaction[]>();
  const sessionIds = new Map(sessions.map((session) => [session.key, session.session_id]));
  const sorted = [...records].sort((a, b) => a.opened_at - b.opened_at
    || (a.interaction < b.interaction ? -1 : a.interaction > b.interaction ? 1 : 0));
  for (const record of sorted) {
    const key = record.session_key;
    if (key === null || record.session_id === null || sessionIds.get(key) !== record.session_id) continue;
    if (now !== null && now < record.opened_at + SHOW_AFTER_S) continue;
    const held = found.get(key);
    if (held === undefined) found.set(key, [record]);
    else held.push(record);
  }
  return found;
}

/** The first moment after `now` at which one more request has been open `SHOW_AFTER_S`,
 * epoch seconds; null when none is still to show. */
export function nextShowAt(records: readonly Interaction[], now: number): number | null {
  let next: number | null = null;
  for (const record of records) {
    const at = record.opened_at + SHOW_AFTER_S;
    if (record.session_key !== null && record.session_id !== null && at > now && (next === null || at < next)) next = at;
  }
  return next;
}

/**
 * The open requests, kept current: `refresh()` reads `/api/interactions`, `topic()` takes
 * the topic's whole list. `records` is null before the first good read and after a read
 * that failed, until the next good one or a topic event. `onChange` is called after every
 * change. The latest topic list takes precedence over a read already in flight.
 */
export class Records {
  records: Interaction[] | null = null;
  /** Whether a read has answered, or a topic event come, since this was made. */
  answered = false;
  #read: () => Promise<ApiResult>;
  #onChange: () => void;
  #refresh = new Refresh((current) => this.#once(current));

  constructor(read: () => Promise<ApiResult>, onChange: () => void) {
    this.#read = read;
    this.#onChange = onChange;
  }

  /** Stops every change: a later answer or event is dropped. */
  close(): void {
    this.#refresh.close();
  }

  refresh(): Promise<void> {
    return this.#refresh.run();
  }

  topic(data: unknown): void {
    if (this.#refresh.closed) return;
    const records = parseInteractions(data);
    if (records === null) {
      void this.refresh();
      return;
    }
    this.#refresh.supersede();
    this.records = records;
    this.answered = true;
    this.#onChange();
  }

  async #once(current: () => boolean): Promise<void> {
    let answer: ApiResult;
    try {
      answer = await this.#read();
    } catch {
      answer = { status: 0, data: null };
    }
    if (!current()) return;
    this.records = answer.status === 200 ? parseInteractions(answer.data) : null;
    this.answered = true;
    this.#onChange();
  }
}
