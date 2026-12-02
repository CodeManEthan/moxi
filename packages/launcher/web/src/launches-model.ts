// What Home's Launches row says of the launch log, worked out with no DOM so the Node tests
// can drive it. launches.ts draws it.
//
// Its facts come from `launchesView`, the model the launcher's page draws its Launches part
// from, so Home shows every fact of a launch that part shows: the launch state (with
// `(stale)` for one not yet started; one that started says `running` or `ended`), the
// failure reason, the folder, the request id, where it ran and its comms name, and for a
// live launch the session's state cell. An ended launch whose joined `/api/sessions` entry
// says `resumable` carries `resume`, the session id `Resume` opens Home's box on.
//
// The row holds itself open and bare, so Home draws no line and the list shows with no
// click under its own full-width heading: `Launches`, today's count, and `All launches` at
// its right. The list shows the newest `SHOWN` launches; `All launches`
// shows every launch read so far and reads the next older page of the log in place, as
// long as the last page read was a full one.
//
// Each launch has an address on Home, `#launch-<request id>`, which opens its row. Each
// row is led by the mark of its harness, and named as Home names a running session
// (`shownName`), its launch's full name and request id in its tooltip.
//
// Every string here goes into the page as text.

import type { LaunchRow } from "./feed.ts";
import type { LaunchItem, LaunchesView, Past } from "./panel.ts";
import { clock, folderOf, shownName } from "./running-model.ts";

/** How many launches the list shows before `All launches`. */
export const SHOWN = 5;
/** The rows one page of `/api/launches` holds, the route's default `limit`: a page that
 * comes back shorter is the log's last. */
export const PAGE = 50;

/** The row's line, as the `detail` of a `moxi-home-row` event. */
export interface RowReport {
  parts: Array<{ text: string }>;
  needs: 0;
  opens: true;
  open: true;
  /** Home draws no line: the list draws its own heading, full width. */
  bare: true;
}

/** One launch as Home's list draws it. */
export interface HomeLaunch {
  request: string;
  /** The time of day for a launch made today, else its date. */
  time: string;
  /** What it is called on Home (`shownName`), and the tooltip that names it in full. */
  name: string;
  title: string;
  /** Its harness, the name a person knows that by, and its model; null for none. */
  harness: string;
  harnessName: string;
  model: string | null;
  /** Its preset, harness (by the name a person knows it by), model and effort, those it
   * has. */
  how: string;
  /** Its state in a word: the launch state before the session started (`spawning`,
   * `failed`, with `(stale)` beside a stale one), else `running` while the session is live
   * and `ended` once it isn't, with no `(stale)`. */
  word: string;
  failed: boolean;
  reason: string | null;
  cwd: string;
  /** Where it ran, and its comms name. */
  where: string;
  /** The session whose state cell an opened live launch shows; null for none. */
  session: string | null;
  /** The session id `Resume` opens Home's box on; null when this launch cannot be resumed. */
  resume: string | null;
}

/** Whether two times fall on one day of this machine's calendar. */
function sameDay(a: Date, b: Date): boolean {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}

/** When a launch was made: its time of day when that is today, else its date, with the
 * year when that isn't this one; "" for no time. */
export function launchTime(at: string, now: Date): string {
  const when = Date.parse(at);
  if (Number.isNaN(when)) return "";
  const then = new Date(when);
  if (sameDay(then, now)) return clock(at);
  return then.toLocaleDateString([], then.getFullYear() === now.getFullYear()
    ? { month: "short", day: "numeric" } : { year: "numeric", month: "short", day: "numeric" });
}

/** A launch's state in a word: before its session started, its launch state with
 * `(stale)` beside a stale one; after, `running` or `ended` only, stale or not. */
export function stateWord(item: LaunchItem): string {
  if (!item.started) return item.state;
  return item.live ? "running" : "ended";
}

/** The preset a launch started from, as `seat preset planner`; null for none. */
function presetWords(preset: string | null): string | null {
  if (preset === null) return null;
  const [kind, ...name] = preset.split(" ");
  return name.length ? `${kind} preset ${name.join(" ")}` : preset;
}

/** Joins `/api/sessions` entries by `request_id`, replacing any older entry for the same
 * launch while keeping entries from other pages. */
export function pastByRequest(pasts: readonly Past[],
                              existing?: ReadonlyMap<string, Past>): Map<string, Past> {
  const joined = new Map<string, Past>(existing);
  for (const entry of pasts) joined.set(entry.request_id, entry);
  return joined;
}

/** Drops entries for `requests` after a failed `/api/sessions` read so no stale `Resume`
 * stands for them. */
export function withoutRequests(existing: ReadonlyMap<string, Past>,
                                requests: Iterable<string>): Map<string, Past> {
  const next = new Map<string, Past>(existing);
  for (const request of requests) next.delete(request);
  return next;
}

/** The session id `Resume` opens Home's box on: only an ended launch whose joined
 * `/api/sessions` entry says `resumable` and carries a session id. */
export function resumeSession(item: LaunchItem, past: Past | undefined): string | null {
  if (stateWord(item) !== "ended") return null;
  if (past === undefined || !past.resumable || !past.session_id) return null;
  return past.session_id;
}

export function homeLaunch(item: LaunchItem, now: Date,
                           pasts?: ReadonlyMap<string, Past>): HomeLaunch {
  return {
    request: item.request,
    time: launchTime(item.at, now),
    name: shownName({ name: item.name, identity: item.identity, folder: folderOf(item.cwd), started_at: item.at }),
    title: `${item.name} · launch ${item.request}`,
    harness: item.harness,
    harnessName: item.harnessName,
    model: item.model,
    how: [presetWords(item.preset), item.harnessName, item.model, item.effort].filter((part) => part).join(" · "),
    word: stateWord(item),
    failed: item.state === "failed",
    reason: item.reason,
    cwd: item.cwd,
    where: [item.where, item.identity].filter((part) => part).join(" · "),
    session: item.live ? item.session : null,
    resume: resumeSession(item, pasts?.get(item.request)),
  };
}

/** How many of `rows` were made today; `+` after it when every row is today's and an
 * older page may hold more. */
export function todayWords(rows: readonly LaunchItem[], more: boolean, now: Date): string {
  const today = rows.filter((row) => {
    const when = Date.parse(row.at);
    return !Number.isNaN(when) && sameDay(new Date(when), now);
  }).length;
  if (today === 0) return "none today";
  return today === rows.length && more ? `${today}+ today` : `${today} today`;
}

/** The row's report to Home, held open and bare; its one part is the count the heading
 * shows. Null while there is nothing to show (the log not read yet, empty, or gone with
 * its module). */
export function rowReport(view: LaunchesView, more: boolean, now: Date): RowReport | null {
  const report = (text: string): RowReport => ({ parts: [{ text }], needs: 0, opens: true, open: true, bare: true });
  if (view.state === "error") return report("can't be read");
  if (view.rows.length === 0) return null;
  return report(todayWords(view.rows, more, now));
}

/** The launches the list shows: the newest `SHOWN` and each one `kept` (an address opened
 * it), or with `all` every one read. */
export function shownLaunches(view: LaunchesView, all: boolean, kept: ReadonlySet<string> = new Set()): LaunchItem[] {
  return all ? view.rows : view.rows.filter((row, at) => at < SHOWN || kept.has(row.request));
}

/** The older rows to hold once the newest page went from `before` to `after`: each row of
 * `before` that `after` no longer holds, newest first, then `older`. A new launch pushes
 * the newest page's oldest row off it, and an older page read before that doesn't hold
 * it, so without this it would drop out of the list. The log only gains launches, so a
 * row the newest page lost is older than every row it holds now. */
export function keptOlder(before: readonly LaunchRow[], after: readonly LaunchRow[],
                          older: readonly LaunchRow[]): LaunchRow[] {
  const held = new Set([...after, ...older].map((row) => row.request_id));
  const dropped = before.filter((row) => !held.has(row.request_id));
  return dropped.length ? [...dropped, ...older] : [...older];
}

/** Whether `All launches` has more to show: rows read and not shown, or an older page. */
export function hasMore(view: LaunchesView, all: boolean, more: boolean): boolean {
  if (view.state !== "up" && view.state !== "failed") return false;
  return (!all && view.rows.length > SHOWN) || more;
}

/** The prefix of a launch's address on Home. */
const ADDRESS = "#launch-";

/** A launch's address on Home, `#launch-<request id>`. */
export function addressOf(request: string): string {
  return `${ADDRESS}${encodeURIComponent(request)}`;
}

/** The request id an address names; null for a hash that names no launch. */
export function requestOf(hash: string): string | null {
  if (!hash.startsWith(ADDRESS) || hash.length === ADDRESS.length) return null;
  try {
    return decodeURIComponent(hash.slice(ADDRESS.length));
  } catch {
    return null;
  }
}

/** The `/api/launches` path for one launch, by its request id. */
export function onePath(request: string): string {
  return `api/launches?request=${encodeURIComponent(request)}`;
}

/** The `/api/sessions` path for one launch, by its request id. */
export function oneSessionPath(request: string): string {
  return `api/sessions?request=${encodeURIComponent(request)}`;
}

/** The `/api/sessions` path for the page after the oldest row of `rows`, matching
 * `olderLaunchesPath` on the same `before`. */
export function olderSessionsPath(rows: readonly LaunchRow[]): string | null {
  const last = rows[rows.length - 1];
  return last ? `api/sessions?before=${encodeURIComponent(last.created_at)}` : null;
}

/** Each launch's current state word, keyed by request id. */
export function stateWords(items: readonly LaunchItem[]): Map<string, string> {
  return new Map(items.map((item) => [item.request, stateWord(item)]));
}

/** The request ids whose state word turned from `running` to `ended`. */
export function endedFromRunning(before: ReadonlyMap<string, string>,
                                 after: readonly LaunchItem[]): string[] {
  return after.filter((item) => before.get(item.request) === "running" && stateWord(item) === "ended")
    .map((item) => item.request);
}

/** Rows of `rows` whose request id is not yet in `seen`. */
export function unseenLaunches(seen: ReadonlySet<string>,
                               rows: readonly LaunchRow[]): LaunchRow[] {
  return rows.filter((row) => !seen.has(row.request_id));
}
