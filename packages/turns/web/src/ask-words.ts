// What turns says of the requests a session holds open, as plain data, so the Node tests
// check it directly: the words for them (`askWords`), which sessions wait and on what
// (`waitsBySession`), and the readers of `/api/interactions` and its topic `interactions`
// (`Records`) and of `/api/asks` (`AskRecords`). Home's `asks` row, Home's session facts
// and the Live sessions page all take their words from here.
//
// Whether a session waits comes from its `asks`, the ids of its open requests, where the
// list carries one; what it asks comes from `/api/asks`, joined by id and endpoint. Until
// the record of every id listed is read, the session waits with no words of its own, so an
// old request's words never stand under a new one. A session whose `asks` is null (no
// `interactions` capability, a turns that sends no such field) is read as before: by
// `/api/interactions`, joined by endpoint and session id.
//
// A request's words are the desk's own: no surface of turns' sends them to the phone. Home's
// row and facts show a request only once it has counted `SHOW_AFTER_S` from its moment (its
// `opened_at` once known, else when the page first saw its id), since one opens before
// turns' guards judge it, and a request a guard answers would flash. Live sessions shows
// each one from the moment it opens.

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

/** Every open request of `/api/asks`'s value (`{asks: [...]}`), or null when it isn't one. */
export function parseAsks(data: unknown): Interaction[] | null {
  const rows = typeof data === "object" && data !== null ? (data as Record<string, unknown>).asks : null;
  return Array.isArray(rows) ? rows.map(parseOne).filter((one): one is Interaction => one !== null) : null;
}

/** The ids a session's `asks` lists, or null where it is not a list: a turns with no such
 * field, a session without the `interactions` capability, the phone. */
export function idsOf(session: Session): string[] | null {
  const ids = session.asks;
  return Array.isArray(ids) ? ids.filter(isText) : null;
}

/** What the surfaces read the requests from: `/api/interactions` (or its topic) and
 * `/api/asks`, each null when it was not read or its read failed, and when each listed
 * ask counts from, by `<key>\n<id>`. */
export interface Reads {
  interactions: readonly Interaction[] | null;
  asks: readonly Interaction[] | null;
  countFrom?: ReadonlyMap<string, number>;
}

/** What one waiting session holds. `records` are its requests, oldest first, given only
 * when every one shown was read, else empty; `since` the oldest's `opened_at` then, else
 * null. `from` is the earliest moment a request is known to count from, epoch seconds, or
 * null when none is known. */
export interface Waits {
  records: Interaction[];
  since: number | null;
  from: number | null;
}

const byOpened = (a: Interaction, b: Interaction): number => a.opened_at - b.opened_at
  || (a.interaction < b.interaction ? -1 : a.interaction > b.interaction ? 1 : 0);

/** A request's place in `Reads.countFrom`. */
export const askKey = (key: string, id: string): string => `${key}\n${id}`;

/** Each request a session holds, with its record (null while not read) and the moment it
 * counts from (null when neither its record nor the page's first sight is known). A
 * session whose `asks` is a list holds the ids it lists, each joined to the `/api/asks`
 * record of that id and endpoint. A session whose `asks` is null holds the
 * `/api/interactions` records of its endpoint that name its session id. */
function heldBy(session: Session, reads: Reads): { record: Interaction | null; at: number | null }[] {
  const ids = idsOf(session);
  if (ids === null) {
    const id = session.session_id;
    if (id === null) return [];
    return (reads.interactions ?? []).filter((record) => record.session_key === session.key && record.session_id === id)
      .map((record) => ({ record, at: record.opened_at }));
  }
  return ids.map((id) => {
    const record = reads.asks?.find((one) => one.interaction === id && one.session_key === session.key) ?? null;
    return { record, at: record?.opened_at ?? reads.countFrom?.get(askKey(session.key, id)) ?? null };
  });
}

/** The sessions that wait, by endpoint key. With `now`, a request counts only once it has
 * counted `SHOW_AFTER_S` from its moment, and one with no moment known doesn't count. */
export function waitsBySession(sessions: readonly Session[], reads: Reads,
                               now: number | null = null): Map<string, Waits> {
  const found = new Map<string, Waits>();
  for (const session of sessions) {
    const shown = heldBy(session, reads)
      .filter((one) => now === null || (one.at !== null && now >= one.at + SHOW_AFTER_S));
    if (shown.length === 0) continue;
    const moments = shown.map((one) => one.at).filter((at): at is number => at !== null);
    const from = moments.length === 0 ? null : Math.min(...moments);
    const records = shown.every((one) => one.record !== null)
      ? shown.map((one) => one.record as Interaction).sort(byOpened) : [];
    found.set(session.key, { records, since: records.length === 0 ? null : records[0].opened_at, from });
  }
  return found;
}

/** The first moment after `now` at which one more request has counted `SHOW_AFTER_S`,
 * epoch seconds; null when none is still to show. */
export function nextShowAt(sessions: readonly Session[], reads: Reads, now: number): number | null {
  let next: number | null = null;
  for (const session of sessions) {
    for (const { at } of heldBy(session, reads)) {
      if (at === null) continue;
      const due = at + SHOW_AFTER_S;
      if (due > now && (next === null || due < next)) next = due;
    }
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

/**
 * Every open request `/api/asks` gives, Claude Code's too, read only while some session's
 * `asks` lists an id. `sessions()` takes each good list: it keeps the opening time of each
 * listed id once known, else the time it first saw that id (`countFrom`). It forgets ids
 * no longer listed. When some listed id has no record, it reads once for that set of ids.
 * `refresh()` (the timer, the tab shown again) reads only while some id is listed.
 * `records` is null before the first good read and after a read that failed or found no
 * route (an older turns), until the next good one. `onChange` is called after every read.
 */
export class AskRecords {
  records: Interaction[] | null = null;
  #countFrom = new Map<string, number>();
  /** The `<key>\n<id>` of every id the last list gave, sorted, as one string. */
  #listed = "";
  /** `#listed` as it was when the last read was made. */
  #readFor: string | null = null;
  #read: () => Promise<ApiResult>;
  #onChange: () => void;
  #refresh = new Refresh((current) => this.#once(current));

  constructor(read: () => Promise<ApiResult>, onChange: () => void) {
    this.#read = read;
    this.#onChange = onChange;
  }

  /** When each listed request counts from, epoch seconds, by `<key>\n<id>`. */
  get countFrom(): ReadonlyMap<string, number> {
    return this.#countFrom;
  }

  /** Stops every change: a later answer is dropped. */
  close(): void {
    this.#refresh.close();
  }

  refresh(): Promise<void> {
    return this.#listed === "" ? Promise.resolve() : this.#refresh.run();
  }

  /** Takes the sessions of a good list; `now` is the server's time, else the page's. */
  sessions(sessions: readonly Session[], now: number | null): void {
    const listed = new Set<string>();
    let held = true;
    for (const session of sessions) {
      for (const id of idsOf(session) ?? []) {
        const key = askKey(session.key, id);
        listed.add(key);
        const record = this.records?.find((one) => one.interaction === id && one.session_key === session.key);
        if (record !== undefined) this.#countFrom.set(key, record.opened_at);
        else {
          held = false;
          if (!this.#countFrom.has(key)) this.#countFrom.set(key, now ?? Date.now() / 1000);
        }
      }
    }
    for (const key of this.#countFrom.keys()) if (!listed.has(key)) this.#countFrom.delete(key);
    this.#listed = [...listed].sort().join("\0");
    if (!held && this.#listed !== this.#readFor) void this.#refresh.run();
  }

  async #once(current: () => boolean): Promise<void> {
    if (this.#listed === "") return;
    this.#readFor = this.#listed;
    let answer: ApiResult;
    try {
      answer = await this.#read();
    } catch {
      answer = { status: 0, data: null };
    }
    if (!current()) return;
    this.records = answer.status === 200 ? parseAsks(answer.data) : null;
    for (const record of this.records ?? []) {
      if (record.session_key === null) continue;
      const key = askKey(record.session_key, record.interaction);
      if (this.#countFrom.has(key)) this.#countFrom.set(key, record.opened_at);
    }
    this.#onChange();
  }
}
