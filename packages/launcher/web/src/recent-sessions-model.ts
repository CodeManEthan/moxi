// What the Recent sessions section on Home's left side, and a pinned session's row, say of
// the launcher's past sessions, worked out with no DOM so the Node tests can drive it.
// recent-sessions.ts draws the section, session-pin.ts a pin's row.
//
// The section lists the launches of `/api/sessions` known by a session id: with no press
// those of the actor `/api/places` reports, with `Show all launches` every one. It shows
// `SHOWN` rows, newest activity first: a row's last activity is its `last_at`, else, while
// that is not known, its `created_at`, and then the row shows no time. A session pinned is
// not repeated, and an entry whose session a later launch holds (`held_by`) stands for that
// launch, so it is left out.
//
// A row's mark and words: `waiting on you` while comms' mail state holds an ask from its
// comms name to the operator, the tool box's words while it waits or is going cold,
// `working` while it is live and wrote in the last
// `WORKING_S`, `idle` while it is live, `ended` once it is not, and no mark while its
// liveness can't be read. An ended row that can be resumed carries `resume`, the session
// id Home's box opens on; one that can't carries the launcher's `why`.
//
// A pin of a session is keyed `<harness>/<session id>` (`pinKey`).
//
// Every string here goes into the page as text.

import type { Past } from "./panel.ts";
import { addressOf } from "./launch-address.ts";
import { folderOf, parseRunning, titledName } from "./running-model.ts";
import type { Place, RunningEntry } from "./running-model.ts";
import { stateOf } from "./tools-model.ts";
import type { TimeAt, Times } from "/m/ui/client.js";

/** The rows the section shows. */
export const SHOWN = 10;
/** The pin kind the launcher announces. */
export const KIND = "session";
/** Seconds since its newest message within which a live session reads as working. */
export const WORKING_S = 120;

/** A mark's state, as `<moxi-ui-mark>` takes it, or "" for none. */
export type MarkState = "running" | "yours" | "idle" | "off" | "";

/** One session as the section and a pin's row draw it. */
export interface RecentRow {
  /** Its pin's key, `<harness>/<session id>`. */
  key: string;
  request: string;
  session: string;
  /** What it is called (`titledName`), and the tooltip that names it in full. */
  name: string;
  title: string;
  mark: MarkState;
  /** The mark in words: `working`, `waiting on you`, `idle`, `ended`, or "". */
  words: string;
  /** Its last activity's time of day, or date when not today; "" when not known. */
  time: string;
  /** Its last activity as the sort reads it: `last_at`, else `created_at`. */
  at: string;
  harness: string;
  /** Its project or folder, where it ran, and its state in words. */
  facts: string;
  live: boolean;
  ended: boolean;
  /** The session id `Resume` opens Home's box on; null when it can't be resumed. */
  resume: string | null;
  /** Why an ended session can't be resumed; null otherwise. */
  why: string | null;
  /** Where a live row opens: the session on the Sessions page, else its Launches row. */
  opens: Place;
}

function text(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

/** A session's pin key. */
export function pinKey(harness: string, session: string): string {
  return `${harness}/${session}`;
}

/** The harness and session id of a pin key; null for a key that isn't one. */
export function parseKey(key: string): { harness: string; session: string } | null {
  const cut = key.indexOf("/");
  if (cut <= 0 || cut === key.length - 1) return null;
  return { harness: key.slice(0, cut), session: key.slice(cut + 1) };
}

/** The `/api/sessions` path the section reads: the actor's launches with a session, or with
 * `all` every launch with one. */
export function sessionsPath(actor: string | null, all: boolean, pinned: ReadonlySet<string>): string {
  const query = new URLSearchParams({ recent: "true" });
  if (!all && actor) query.set("actor", actor);
  if (pinned.size > 0) query.set("exclude", JSON.stringify([...pinned]));
  return `api/sessions?${query}`;
}

/** The running topic's rows, by launch request. */
export function runningRows(data: unknown): ReadonlyMap<string, RunningEntry> {
  const parsed = parseRunning(data);
  return new Map(parsed?.state === "up" ? parsed.sessions.map((row) => [row.request_id, row]) : []);
}

/** The comms names that wait on the operator in a `/api/mail-state` answer: the authors of
 * the asks owed the operator, and the askers of the asks that await an operator's name. An
 * answer that isn't one gives none. */
export function askingNames(data: unknown): Set<string> {
  const names = new Set<string>();
  if (typeof data !== "object" || data === null) return names;
  const state = data as Record<string, unknown>;
  if (state.state !== "up") return names;
  const operators = new Set(Array.isArray(state.operator_names)
    ? state.operator_names.filter((name): name is string => typeof name === "string") : ["operator"]);
  for (const item of Array.isArray(state.owed) ? state.owed : []) {
    const author = text((item as Record<string, unknown> | null)?.author);
    if (author) names.add(author);
  }
  for (const item of Array.isArray(state.asks) ? state.asks : []) {
    const ask = (item ?? {}) as Record<string, unknown>;
    const asker = text(ask.asker);
    const awaited = text(ask.awaited);
    if (asker && awaited && operators.has(awaited)) names.add(asker);
  }
  return names;
}

/** The Comms address actually held by the launch. Global names are bare. */
function commsAddress(past: Past): string {
  if (!past.identity) return "";
  return past.scope && past.scope !== "global" ? `${past.identity}@${past.scope}` : past.identity;
}

/** When a time is today in the shown zone, its time of day, else its date; "" for none. */
function shownTime(at: string | null, times: Times, now: TimeAt): string {
  if (at === null || Number.isNaN(Date.parse(at))) return "";
  return times.day(at) === times.day(now) ? times.clock(at) : times.date(at, { now });
}

function nowMs(now: TimeAt): number {
  return typeof now === "number" ? now * 1000 : new Date(now).getTime();
}

/** Where a past session ran: `slot 3`, else its target. */
function whereOf(past: Past): string {
  return past.target === "slot" && past.slot ? `slot ${past.slot}` : past.target;
}

/** One past session as a row; null for an entry with no session id. `sessions` is whether
 * the Sessions page is installed, which a live row opens on. */
export function recentRow(past: Past, times: Times, now: TimeAt, asking: ReadonlySet<string> = new Set(),
                          sessions = false, running?: RunningEntry): RecentRow | null {
  const session = past.session_id;
  if (!session) return null;
  const lastAt = text(past.last_at);
  const name = text(past.name) ?? "";
  const live = past.live === true;
  const ended = past.live === false;
  let mark: MarkState = "";
  let words = "";
  if (live && asking.has(commsAddress(past))) {
    mark = "yours";
    words = "waiting on you";
  } else if (live && running?.session_id === session && running.waits !== null) {
    const state = stateOf(running, { claim: {}, named: {}, joined: {} }, times);
    mark = state.mark === "scheduled" ? "" : state.mark;
    words = state.words;
  } else if (live) {
    const since = lastAt === null ? Infinity : (nowMs(now) - Date.parse(lastAt)) / 1000;
    mark = since <= WORKING_S ? "running" : "idle";
    words = since <= WORKING_S ? "working" : "idle";
  } else if (ended) {
    mark = "off";
    words = "ended";
  }
  const resume = ended && past.resumable ? session : null;
  return {
    key: pinKey(past.harness, session),
    request: past.request_id,
    session,
    name: titledName(text(past.title), text(past.typed_name) ?? undefined,
                     { name, identity: past.identity, folder: folderOf(past.cwd), started_at: past.created_at },
                     times),
    title: name ? `${name} · launch ${past.request_id}` : `launch ${past.request_id}`,
    mark,
    words,
    time: shownTime(lastAt, times, now),
    at: lastAt ?? past.created_at,
    harness: past.harness,
    facts: [past.project_key ?? folderOf(past.cwd), whereOf(past), words || "state not read"]
      .filter((part) => part).join(" · "),
    live,
    ended,
    resume,
    why: ended && !past.resumable ? past.why : null,
    opens: sessions
      ? { module: "sessions", route: [past.harness, session].map(encodeURIComponent).join("/") }
      : { module: "ui", route: addressOf(past.request_id) },
  };
}

/** The newer of two ISO times first; a time that doesn't parse goes last. */
function newerFirst(a: string, b: string): number {
  const left = Date.parse(a);
  const right = Date.parse(b);
  if (Number.isNaN(left)) return Number.isNaN(right) ? 0 : 1;
  if (Number.isNaN(right)) return -1;
  return right - left;
}

/** Every session of `pasts` as a row, newest activity first, one per pin key: none whose
 * session a later launch holds, and none with no session id. */
export function sessionRows(pasts: readonly Past[], times: Times, now: TimeAt,
                            asking: ReadonlySet<string> = new Set(), sessions = false,
                            running?: ReadonlyMap<string, RunningEntry>): RecentRow[] {
  const rows: RecentRow[] = [];
  const keys = new Set<string>();
  for (const past of pasts) {
    if (past.held_by) continue;
    const row = recentRow(past, times, now, asking, sessions, running?.get(past.request_id));
    if (row === null || keys.has(row.key)) continue;
    keys.add(row.key);
    rows.push(row);
  }
  return rows.sort((a, b) => newerFirst(a.at, b.at));
}

/** The section's rows: the first `SHOWN` of `sessionRows` that aren't pinned. */
export function recentRows(pasts: readonly Past[], pinned: ReadonlySet<string>, times: Times, now: TimeAt,
                           asking: ReadonlySet<string> = new Set(), sessions = false,
                           running?: ReadonlyMap<string, RunningEntry>): RecentRow[] {
  return sessionRows(pasts, times, now, asking, sessions, running)
    .filter((row) => !pinned.has(row.key)).slice(0, SHOWN);
}

/** The pin keys of kind `session` among `pins`. */
export function pinnedKeys(pins: readonly { kind: string; key: string }[]): Set<string> {
  return new Set(pins.filter((pin) => pin.kind === KIND).map((pin) => pin.key));
}

/** The section's report for its strip item: the rows that wait on the operator. */
export function sectionReport(rows: readonly RecentRow[]): { count: number; needs: number } {
  const needs = rows.filter((row) => row.words === "waiting on you").length;
  return { count: rows.length, needs };
}

/** A pinned session's report, as the detail of `moxi-pin-state`; `gone` when no read found it. */
export function pinState(row: RecentRow | null, gone: boolean): {
  label?: string; mark: string; count: number; waits: boolean; words: string; gone: boolean;
} {
  if (row === null) return { mark: "", count: 0, waits: false, words: "", gone };
  const waits = row.words === "waiting on you";
  return { label: row.name, mark: row.mark, count: waits ? 1 : 0, waits, words: row.words, gone: false };
}

/** What can be pinned for the finder's text: every session row whose name, facts or key holds
 * each word typed, whatever the case. */
export function pinOptions(rows: readonly RecentRow[], find: string): {
  key: string; label: string; words: string; mark: string; harness: string;
}[] {
  const words = find.toLowerCase().split(/\s+/).filter((word) => word);
  return rows.filter((row) => {
    const hay = `${row.name} ${row.facts} ${row.key}`.toLowerCase();
    return words.every((word) => hay.includes(word));
  }).map((row) => ({ key: row.key, label: row.name, words: row.facts, mark: row.mark, harness: row.harness }));
}
