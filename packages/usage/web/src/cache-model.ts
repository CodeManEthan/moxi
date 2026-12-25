// What cache's clock records say of a session, with no DOM so the Node tests can drive it:
// the Sessions tab's rows, a session's own tab and Compare all read them here. With cache
// installed, at the desk, the page reads cache's `/api/clocks` and follows its topic
// `clocks`; a session takes the record of its own harness and session id.
//
// A row with a timed record has a Cache cell, `warm 56 m more` or `cold 9 h`, and a To
// resume cell: what a cold resume would pay to write the context again (usage's own figure
// on the row's context), or `no cost` while the cache is warm, since the Cache cell beside
// it says so. Compare all, with no Cache cell beside its own, reads `warm, no cost`. A row
// with no record has neither. Without cache, or while its read fails, the two columns are
// not drawn.
//
// A session launcher runs now takes launcher's own cache fact where launcher gives one, as
// the Sessions page does, so the same session reads the same on both pages.
//
// Which records have a clock time and when each goes cold are cache's rules, as its page
// has them; a test holds them equal where cache's source sits beside usage's.
//
// Every string here goes into the page as text.

import type { Resume } from "./feed.ts";
import type { LaunchCache } from "./launched-model.ts";
import { fmtCost } from "./views.ts";

/** One clock record, as cache's `/api/clocks` and its topic send it. */
export interface ClockRow {
  session: string;
  harness: string;
  kind: string;
  last_request: number | null;
  ttl: number | null;
  warn_before: number | null;
  seen_at: number;
  stale_after: number | null;
  code: string | null;
}

/** The records by `<harness>/<session id>`. */
export type Clocks = ReadonlyMap<string, ClockRow>;

/** The route the tab reads cache's records from, relative to cache's page. */
export const CLOCKS_PATH = "api/clocks";
/** The topic of cache's stream that carries the same records. */
export const CLOCKS_TOPIC = "clocks";

const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const isTable = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** The records of the route's or the topic's value, by harness and session; null for a
 * value that is not one. A value whose `state` is `error` holds no record. */
export function parseClocks(data: unknown): Clocks | null {
  if (!isTable(data)) return null;
  if (data.state === "error") return new Map();
  if (data.state !== "up" || !Array.isArray(data.clocks)) return null;
  const rows = new Map<string, ClockRow>();
  for (const row of data.clocks) {
    if (!isTable(row) || typeof row.session !== "string" || typeof row.harness !== "string") continue;
    rows.set(`${row.harness}/${row.session}`, row as unknown as ClockRow);
  }
  return rows;
}

/** A session's record, by its harness and session id; null with none. */
export function clockOf(clocks: Clocks | null, harness: string, session: string): ClockRow | null {
  return clocks?.get(`${harness}/${session}`) ?? null;
}

// --- cache's rules, as its page has them --------------------------------------------------

/** A record with a clock time: `warm` or `cold`, and `last_request`, `ttl`, `warn_before`
 * and `stale_after` all finite. */
export function timed(row: ClockRow): boolean {
  return (row.kind === "warm" || row.kind === "cold") && finite(row.last_request) && finite(row.ttl)
    && finite(row.warn_before) && finite(row.stale_after);
}

/** A timed record's cold time, `last_request + ttl`; null for one that is not timed. */
export function coldAt(row: ClockRow): number | null {
  return timed(row) ? (row.last_request as number) + (row.ttl as number) : null;
}

/** A timed record is cold from its cold time on, on the server's clock `now`. */
export function isCold(row: ClockRow, now: number): boolean {
  if (!timed(row)) return false;
  return Math.max(0, now - (row.last_request as number)) >= (row.ttl as number);
}

// --- a row's cells --------------------------------------------------------------------------

/** A row's cache as the tab knows it: warm or cold, and when it goes or went cold (epoch
 * seconds, server clock), null where no time is known. */
export interface CacheState {
  cold: boolean;
  at: number | null;
  /** Launcher marks the lifetime as estimated. */
  estimated: boolean;
}

/** A row's cache state: launcher's fact for a running launch that has one, else cache's
 * timed record; null with neither. */
export function cacheState(record: ClockRow | null, launch: LaunchCache | null, now: number): CacheState | null {
  if (launch !== null) return { cold: launch.state === "cold", at: launch.until, estimated: launch.estimated };
  if (record === null) return null;
  const at = coldAt(record);
  if (at === null) return null;
  return { cold: isCold(record, now), at, estimated: false };
}

/** A length as the Cache cell words it: `56 m`, `9 h`, `3 d`; minutes below an hour,
 * hours below two days. Warm time is rounded up, cold time down. */
export function lengthWords(seconds: number, up: boolean): string {
  const minutes = (up ? Math.ceil : Math.floor)(Math.max(0, seconds) / 60);
  if (minutes < 60) return `${Math.max(up ? 1 : 0, minutes)} m`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return `${hours} h`;
  return `${Math.floor(hours / 24)} d`;
}

/** The Cache cell: `warm 56 m more`, `cold 9 h`, with `, est.` where launcher marks
 * its time estimated; `warm` or `cold` alone with no time. */
export function cacheWords(state: CacheState, now: number): string {
  const est = state.estimated ? ", est." : "";
  if (state.at === null) return `${state.cold ? "cold" : "warm"}${est}`;
  return state.cold ? `cold ${lengthWords(now - state.at, false)}${est}`
    : `warm ${lengthWords(state.at - now, true)} more${est}`;
}

/** The resume on a row's context; null where the context or its resume was not sent. */
export function resumeOf(context: unknown): Resume | null {
  if (!isTable(context) || !isTable(context.resume)) return null;
  const resume = context.resume;
  return {
    dollars: finite(resume.dollars) ? resume.dollars : null,
    write: typeof resume.write === "string" ? resume.write : "",
    model: typeof resume.model === "string" ? resume.model : null,
    reason: typeof resume.reason === "string" ? resume.reason : null,
  };
}

/** The words for a resume's write price, for the To resume cell's hover. */
const WRITE_WORDS: Record<string, string> = { "1h": "1-hour", "5m": "5-minute" };

/** The To resume cell: its words and its hover. */
export interface ResumeCell {
  text: string;
  title: string | null;
}

export const NO_COST = "no cost";
export const NO_PRICE = "no price";

/** The To resume cell: the resume's dollars once the cache is cold (`no price`, with why
 * as its hover, when usage could not price it), `no cost` while it is warm, the Cache cell
 * beside it saying warm; null with no cache state, or cold with no resume sent. */
export function resumeCell(state: CacheState | null, resume: Resume | null): ResumeCell | null {
  if (state === null) return null;
  if (!state.cold) return { text: NO_COST, title: null };
  if (resume === null) return null;
  if (resume.dollars === null) return { text: NO_PRICE, title: resume.reason };
  const write = WRITE_WORDS[resume.write];
  const model = resume.model === null ? "" : ` of ${resume.model}`;
  return { text: fmtCost(resume.dollars), title: write === undefined ? null : `The context written again at the ${write} cache-write price${model}` };
}
