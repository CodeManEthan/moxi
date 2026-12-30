// What the desk's Launches section says of the launch log, worked out with no DOM so the
// Node tests can drive it. launches.ts draws it.
//
// Its facts come from `launchesView` in `panel.ts`: the launch state (with `(stale)` for
// one not yet started; one that started says `running` or `ended` as its row's run says,
// or its launch state while that is not known), the failure reason, the folder, the
// request id, where it ran and its comms name, and for a live launch the session's state
// cell. An ended launch whose joined `/api/sessions` entry says `resumable` carries
// `resume`, the session id `Resume` opens Home's box on; an ended launch whose row says
// `again` carries `again`, the request id `Run again` opens Home's box on. A row with no
// `again`, from a launcher that sends none, has no `Run again`.
//
// The section stands last on the desk, under its own heading: `Launches`, today's count
// and `the newest that ended`, with `All launches` and `Past sessions` at its right. With
// no press it lists the newest `SHOWN` launches that neither run nor start (those that
// ended, failed, went stale before a session, or whose run isn't known); the running and
// starting ones are the tool boxes'. `All launches` shows every launch read, running ones
// too, and reads the next older page of the log in place, as long as the last page read
// was a full one.
//
// Each launch has an address on Home, `#launch-<request id>`, which shows and opens its row
// whatever its state (`launch-address.ts`). Each row is led by the mark of its harness, and
// named as the tool boxes name a running session (`titledName`), its launch's full name and
// request id in its tooltip. A launch known by a session id carries its session's pin key.
//
// Every string here goes into the page as text.

import type { LaunchRow } from "./feed.ts";
import type { LaunchItem, LaunchesView, Past } from "./panel.ts";
import { pinKey } from "./recent-sessions-model.ts";
import { folderOf, titledName } from "./running-model.ts";
import type { TimeAt, Times } from "/m/ui/client.js";

/** How many launches the list shows before `All launches`. */
export const SHOWN = 5;
/** The rows one page of `/api/launches` holds, the route's default `limit`: a page that
 * comes back shorter is the log's last. */
export const PAGE = 50;

/** The section's report, as the `detail` of a `moxi-home-row` event: no parts and no
 * needs, and `unread` while the log can't be read. */
export interface RowReport {
  parts: [];
  needs: 0;
  unread?: true;
}

/** One launch as Home's list draws it. */
export interface HomeLaunch {
  request: string;
  /** The time of day for a launch made today, else its date. */
  time: string;
  /** When the launch was made, with the clock time on older days too. */
  fullTime: string;
  /** What it is called on Home (`titledName`), and the tooltip that names it in full. */
  name: string;
  title: string;
  /** Its harness, the name a person knows that by, and its model; null for none. */
  harness: string;
  harnessName: string;
  model: string | null;
  /** Its preset, harness (by the name a person knows it by), model and effort, those it
   * has. */
  how: string;
  /** Its state in a word (`stateWord`). */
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
  /** The request id `Run again` opens Home's box on; null when this launch cannot run
   * again. */
  again: string | null;
  /** Its session's pin key, `<harness>/<session id>`; null for a launch with no session id. */
  pin: string | null;
}

/** When a launch was made, in the shown zone and clock: its time of day when that is
 * today there, else its date; "" for no time. */
export function launchTime(at: string, times: Times, now: TimeAt): string {
  if (Number.isNaN(Date.parse(at))) return "";
  return times.day(at) === times.day(now) ? times.clock(at) : times.date(at, { now });
}

/** Both action links start with their visible words and name the launch and its time. */
export function launchActionLabel(action: "Resume" | "Run again", row: HomeLaunch): string {
  const label = `${action} ${row.name}`;
  return row.fullTime ? `${label}, launched ${row.fullTime}` : label;
}

/** A launch's state in a word: before its session started, its launch state with
 * `(stale)` beside a stale one; after, as its row's run says, `running`, or `ended` for a
 * run that ended or is gone, stale or not; while its run is not known, its launch state
 * again (`started`, `ready`), never `ended`. */
export function stateWord(item: LaunchItem): string {
  if (!item.started) return item.state;
  if (item.run === "running") return "running";
  if (item.run === "ended" || item.run === "gone") return "ended";
  return item.state;
}

/** Whether the row's run is known: `running`, `ended` or `gone`. */
function runKnown(item: LaunchItem): boolean {
  return item.run === "running" || item.run === "ended" || item.run === "gone";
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

/** The request id `Run again` opens Home's box on: only an ended launch whose row says
 * the reader may run it again (`again`). */
export function againRequest(item: LaunchItem): string | null {
  return item.again && stateWord(item) === "ended" ? item.request : null;
}

export function homeLaunch(item: LaunchItem, times: Times, now: TimeAt,
                           pasts?: ReadonlyMap<string, Past>): HomeLaunch {
  const time = launchTime(item.at, times, now);
  const fullTime = time && times.day(item.at) !== times.day(now) ? `${time}, ${times.clock(item.at)}` : time;
  return {
    request: item.request,
    time,
    fullTime,
    name: titledName(item.title, undefined,
                     { name: item.name, identity: item.identity, folder: folderOf(item.cwd), started_at: item.at },
                     times),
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
    again: againRequest(item),
    pin: item.session ? pinKey(item.harness, item.session) : null,
  };
}

/** How many of `rows` were made today; `+` after it when every row is today's and an
 * older page may hold more. */
export function todayWords(rows: readonly LaunchItem[], more: boolean, times: Times, now: TimeAt): string {
  const today = rows.filter((row) => !Number.isNaN(Date.parse(row.at)) && times.day(row.at) === times.day(now)).length;
  if (today === 0) return "none today";
  return today === rows.length && more ? `${today}+ today` : `${today} today`;
}

/** The section's report to Home: null while there is nothing read (the log not read yet,
 * or gone with its module); `unread` while it can't be read. */
export function rowReport(view: LaunchesView): RowReport | null {
  if (view.state === "loading" || view.state === "gone") return null;
  if (view.state === "error" || view.state === "failed") return { parts: [], needs: 0, unread: true };
  return { parts: [], needs: 0 };
}

/** Whether a launch runs or starts now: its session's run is `running`, or it is still
 * `spawning` and not stale. The tool boxes show those. */
export function runsOrStarts(item: LaunchItem): boolean {
  const word = stateWord(item);
  return word === "running" || word === "spawning";
}

/** The launches that neither run nor start, in the order read: those that ended, failed,
 * went stale before a session, or whose run isn't known. */
export function endedLaunches(view: LaunchesView): LaunchItem[] {
  return view.rows.filter((row) => !runsOrStarts(row));
}

/** The launches the list shows: the newest `SHOWN` that neither run nor start and each one
 * `kept` (an address opened it), whatever its state; or with `all` every one read. */
export function shownLaunches(view: LaunchesView, all: boolean, kept: ReadonlySet<string> = new Set()): LaunchItem[] {
  if (all) return view.rows;
  const first = new Set(endedLaunches(view).slice(0, SHOWN).map((row) => row.request));
  return view.rows.filter((row) => first.has(row.request) || kept.has(row.request));
}

/** The heading's dim words: today's count and `the newest that ended`, or with `all` only
 * the count. */
export function headWords(view: LaunchesView, all: boolean, more: boolean, times: Times, now: TimeAt): string {
  const today = todayWords(view.rows, more, times, now);
  return all ? today : `${today}, the newest that ended`;
}

/** What the list draws with no press: `list` its rows; `none` the heading and `No launch
 * has ended yet.`, while launches run and none ended; `nothing` no heading and no list. */
export function listState(view: LaunchesView, all: boolean, kept: ReadonlySet<string> = new Set()):
    "list" | "none" | "nothing" {
  if (all || shownLaunches(view, false, kept).length > 0) return "list";
  return view.rows.some(runsOrStarts) ? "none" : "nothing";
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
  return (!all && view.rows.length > shownLaunches(view, false).length) || more;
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

/** Each launch's current state word, keyed by request id; a started launch whose run is
 * not known now keeps its word from `before`, so a run read as unknown for a while and
 * then ended still turns from `running` to `ended`. */
export function stateWords(items: readonly LaunchItem[],
                           before: ReadonlyMap<string, string> = new Map()): Map<string, string> {
  return new Map(items.map((item) => {
    const kept = item.started && !runKnown(item) ? before.get(item.request) : undefined;
    return [item.request, kept ?? stateWord(item)];
  }));
}

/** The request ids whose state word turned from `running` to `ended`; a run only not known
 * now turns nothing. */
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
