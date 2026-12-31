// The list of sessions as the page draws it, worked out with no DOM, no Lit and no request
// so the Node tests can read it. Three parts:
//
// - the requests: which query a state of the filters and the find field makes;
// - the kept list: the rows loaded so far, how a newer `/api/list` answer and each
//   `/api/more` answer change them, and which reads a change asks for;
// - the drawing: for the kept list, the header's summary, the groups with their headings,
//   counts, notes and count lines, and for each row the values its cells and the row
//   element take. A piece that is not drawn is null: the view places what it is given
//   and decides nothing about what shows.
//
// Every string here goes into the page as text.

import { charCount, cutAt, fmtCount, harnessLabel, isHarness, routeOf } from "./views.ts";
import type { FeedState } from "./views.ts";
import type { FoldersAnswer, Group, ListAnswer, ListRow, MoreAnswer, Root } from "./list-feed.ts";
import { askDetail, orderByAsk, WAITING_ON_YOU } from "./asks.ts";
import type { WaitingAsk } from "./asks.ts";
import { countedKinds, factOf, lastAt, leadOf, ordered, stampOf, whereText } from "./running.ts";
import type { RunningEntry, RunningRead } from "./running.ts";
import { liveOpened, liveRow, pairsOf, unreadRow } from "./live.ts";
import type { LiveOpened, LiveRead, LiveSession } from "./live.ts";
import { clockFact, clockLine, clockOf, launchedLine } from "./clocks.ts";
import type { CacheLine, Clocks } from "./clocks.ts";
import { pinFor, pinKey, runningPins } from "./pin.ts";
import type { Times } from "/m/ui/client.js";

// -- days and times -------------------------------------------------------------------------
//
// Every time and day here is ui's shared formatter's (`Times`), in the shown zone and clock:
// the page passes the `times` its shell sets, a test `timesFor` a zone and clock. The list
// is cut into days by the page server in the same zone; the page words each day against
// the `today` an answer carries.

const HOUR_S = 3_600;
const DAY_S = 86_400;

/** The start of a calendar day in UTC, epoch seconds; null when `day` isn't one. */
function utcStart(day: string): number | null {
  const found = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day);
  if (found === null) return null;
  const start = Date.UTC(Number(found[1]), Number(found[2]) - 1, Number(found[3])) / 1000;
  return Number.isFinite(start) ? start : null;
}

/** A moment inside `day` in the shown zone, epoch seconds, for the formatter's `now`:
 * noon UTC, or midnight UTC in a zone so far east (UTC+12 and on) that noon UTC is the
 * next day there. NaN when `day` isn't one. */
export function inDay(day: string, times: Times): number {
  const start = utcStart(day);
  if (start === null) return NaN;
  return times.day(start + 12 * HOUR_S) === day ? start + 12 * HOUR_S : start;
}

/** The first moment of a calendar day in the shown zone, epoch seconds; NaN when `day`
 * isn't one. Every zone's day starts between 15 hours before and 13 hours after the same
 * day starts in UTC, so it is the first second in that span whose day is `day`. */
export function dayStart(day: string, times: Times): number {
  const start = utcStart(day);
  if (start === null) return NaN;
  let before = start - 15 * HOUR_S;
  let from = start + 13 * HOUR_S;
  while (from - before > 1) {
    const middle = Math.floor((before + from) / 2);
    if (times.day(middle) < day) before = middle;
    else from = middle;
  }
  return from;
}

/** The calendar day `n` days after `day` (before it, for a negative `n`). */
export function dayAfter(day: string, n: number, times: Times): string {
  const start = dayStart(day, times);
  return Number.isNaN(start) ? day : times.day(start + 12 * HOUR_S + n * DAY_S);
}

/** A day as a date: `Nov 6`, or `2025-11-06` in a year that is not `today`'s. */
export function dateWords(day: string, today: string, times: Times): string {
  return times.date(day, { now: inDay(today, times) });
}

/** A day inside a sentence: `today`, `yesterday`, a weekday in the past week, else its
 * date. */
export function dayWords(day: string, today: string, times: Times): string {
  return times.date(day, { now: inDay(today, times), words: true });
}

/** A day group's label: `Today`, `Yesterday`, else `Fri Nov 6`. */
export function dayLabel(day: string, today: string, times: Times): string {
  const words = dayWords(day, today, times);
  if (words === "today") return "Today";
  if (words === "yesterday") return "Yesterday";
  const own = inDay(day, times);
  if (Number.isNaN(own)) return day;
  // Seen from three days on, the formatter words a day by its weekday.
  return `${times.date(day, { now: own + 3 * DAY_S, words: true })} ${dateWords(day, today, times)}`;
}

/** A time as it stands beside something of the day `on`: its clock time alone when it
 * falls on that day, else with its own day before it (`yesterday 22:50`, `Nov 6 22:10`),
 * so a time never reads as one of a day it was not. */
export function timeWords(at: number, on: string, today: string, times: Times): string {
  if (times.day(at) === on) return times.clock(at);
  return times.near(at, { now: inDay(today, times), words: true, sayToday: true });
}

/** A start as `today 14:00`, `yesterday 22:50`, `Nov 6 22:10`. */
export function startWords(at: number, today: string, times: Times): string {
  return times.near(at, { now: inDay(today, times), words: true, sayToday: true });
}

// -- the filters and the requests -----------------------------------------------------------

/** The find field sends its text once it holds this many characters. */
export const FIND_MIN = 2;
/** The longest text the find field sends, in characters. */
export const FIND_MAX = 256;
/** How long the find field waits after the last key before it sends, in milliseconds. */
export const FIND_WAIT_MS = 250;
/** How often the list is read again while its tab is visible, in milliseconds. */
export const REFRESH_MS = 30_000;

/** The `When` filter: any time, today, the last 7 or 30 days, or a range of days (either
 * end may be open). */
export type When =
  | { kind: "any" }
  | { kind: "today" }
  | { kind: "last"; days: number }
  | { kind: "range"; from: string | null; to: string | null };

/** The filter line and the find field as the person left them. `project` is a project's
 * key, set where projects is installed and the line shows `Project` in `Folder`'s place;
 * a filters value made before it was there reads as no project. */
export interface Filters {
  folder: string | null;
  project?: string | null;
  harness: string | null;
  when: When;
  find: string;
}

export const NO_FILTERS: Filters = { folder: null, project: null, harness: null, when: { kind: "any" }, find: "" };

/** The project the filters are set to; null for none. */
export const projectOf = (filters: Filters): string | null =>
  typeof filters.project === "string" && filters.project !== "" ? filters.project : null;

/** What a list is asked with: each filter as the route takes it, null when it is not set. */
export interface Query {
  harness: string | null;
  /** Changed at or after it, and before it: epoch seconds. */
  since: number | null;
  until: number | null;
  folder: string | null;
  project: string | null;
  find: string | null;
}

const usable = (seconds: number): number | null => (Number.isFinite(seconds) ? seconds : null);

/** The find field's text as it is sent: trimmed, and only once it holds two characters,
 * cut at 256; null when it is not sent. */
export function findSent(text: string): string | null {
  const typed = text.trim();
  return charCount(typed) >= FIND_MIN ? cutAt(typed, FIND_MAX) : null;
}

/**
 * The query a state of the filters makes on the server's day `today`.
 *
 * `When` is in whole calendar days: `today` is from the day's first moment; the last 7
 * days are today and the six days before it; a range runs from the first moment of its
 * first day to the last of its last. The find field's text is sent trimmed, and only once
 * it holds two characters: shorter, the list is asked without it and stays as it is.
 */
export function queryOf(filters: Filters, today: string, times: Times): Query {
  const when = filters.when;
  let since: number | null = null;
  let until: number | null = null;
  if (when.kind === "today") since = usable(dayStart(today, times));
  if (when.kind === "last") since = usable(dayStart(dayAfter(today, 1 - Math.max(1, when.days), times), times));
  if (when.kind === "range") {
    if (when.from !== null) since = usable(dayStart(when.from, times));
    if (when.to !== null) until = usable(dayStart(dayAfter(when.to, 1, times), times));
  }
  return {
    harness: filters.harness !== null && filters.harness !== "" ? filters.harness : null,
    since,
    until,
    folder: filters.folder !== null && filters.folder !== "" ? filters.folder : null,
    project: projectOf(filters),
    find: findSent(filters.find),
  };
}

/** Whether a query narrows the list: any filter or the find field is set. */
export function isFiltered(query: Query): boolean {
  return query.harness !== null || query.since !== null || query.until !== null
    || query.folder !== null || query.project !== null || query.find !== null;
}

const sameQuery = (a: Query, b: Query): boolean =>
  a.harness === b.harness && a.since === b.since && a.until === b.until && a.folder === b.folder
  && a.project === b.project && a.find === b.find;

/** The filters as query keys, but those named in `leave`. A filter that is not set is left
 * out: the routes refuse an empty value. */
function filterKeys(query: Query, leave: readonly ("folder" | "project")[] = []): URLSearchParams {
  const keys = new URLSearchParams();
  if (query.harness !== null) keys.set("harness", query.harness);
  if (query.since !== null) keys.set("since", String(query.since));
  if (query.until !== null) keys.set("until", String(query.until));
  if (!leave.includes("folder") && query.folder !== null) keys.set("folder", query.folder);
  if (query.find !== null) keys.set("find", query.find);
  if (!leave.includes("project") && query.project !== null) keys.set("project", query.project);
  return keys;
}

const pathOf = (route: string, keys: URLSearchParams): string => {
  const text = keys.toString();
  return text === "" ? route : `${route}?${text}`;
};

/** `/api/list`'s request for a query. */
export function listPath(query: Query): string {
  return pathOf("api/list", filterKeys(query));
}

/** `/api/folders`' request: the folders under every filter but `folder`. */
export function foldersPath(query: Query): string {
  return pathOf("api/folders", filterKeys(query, ["folder"]));
}

/** `/api/folders`' request for the Project menu: the projects under every filter but
 * `project` (and `folder`, which the route does not take). */
export function projectsPath(query: Query): string {
  return pathOf("api/folders", filterKeys(query, ["folder", "project"]));
}

/** `/api/session`'s request for one session of the list. */
export function sessionPath(harness: string, session: string): string {
  return `api/session?${new URLSearchParams({ harness, session })}`;
}

/** One read of `/api/more`, and how many reads follow it. */
export interface MoreRequest {
  /** `recent`, `found`, `typed`, `earlier`, `undated` or a day's key. */
  group: string;
  /** `main` or `program` for `recent` and a day; null for `found`, `typed` and `earlier`, whose
   * sessions are of both kinds. */
  kind: "main" | "program" | null;
  /** The place to read from; null for a day's program sessions from their start. */
  before: string | null;
  /** The `now` of the list answer being paged. */
  now: number;
  /** How many pages to read, this one counted. */
  pages: number;
  /** A read from the start that only checks rows already shown: when its first row is
   * the first one shown, the shown rows stand and nothing more is read. */
  check: boolean;
}

/** `/api/more`'s request: the group, its place, the paged list's `now` and its filters. */
export function morePath(request: MoreRequest, query: Query): string {
  const keys = new URLSearchParams({ group: request.group });
  if (request.kind !== null) keys.set("kind", request.kind);
  if (request.before !== null) keys.set("before", request.before);
  keys.set("now", String(request.now));
  for (const [key, value] of filterKeys(query)) keys.set(key, value);
  return `api/more?${keys}`;
}

// -- the kept list --------------------------------------------------------------------------

/** A day's sessions that a program started, behind their line. */
export interface ProgramState {
  count: number;
  /** The line was opened: its rows show under it. */
  open: boolean;
  rows: ListRow[];
  before: string | null;
  /** How many pages of them were read. */
  pages: number;
}

/** One group of the kept list. */
export interface GroupState {
  key: string;
  /** `recent`, a day: its sessions started in a terminal. `found`: its matches. `earlier`:
   * the sessions not yet shown as days. */
  count: number;
  rows: ListRow[];
  before: string | null;
  /** How many pages were read after the ones the list answer brought. */
  pages: number;
  program: ProgramState | null;
  /** `earlier`: the oldest change among its sessions. */
  oldest: number | null;
  /** A day that `earlier` opened. */
  older: boolean;
}

/** The list as the page keeps it between reads: one row per harness and session. */
export interface ListState {
  query: Query;
  now: number;
  today: string;
  /** The account's home folder, which a folder under it is worded against; null when
   * the answer named none. */
  home: string | null;
  all: number;
  total: number;
  unreadable: number | null;
  findsTyped: boolean;
  roots: Root[];
  harnesses: { harness: string; count: number }[];
  groups: GroupState[];
  /** `earlier` as the list answer gave it, and how many times it was opened since. */
  earlier: { count: number; before: string | null; pages: number } | null;
  /** The rows opened in place, by key. */
  opened: string[];
}

/** A row's key: the same string as the launcher's session pin (`pinKey`). */
export const keyOf = (row: { harness: string; session: string }): string => pinKey(row.harness, row.session);

const kindOf = (group: string): "main" | null =>
  group === "found" || group === "typed" || group === "earlier" ? null : "main";

/** The same session, unchanged since. */
const sameRow = (a: ListRow | undefined, b: ListRow | undefined): boolean =>
  a === undefined || b === undefined ? a === b : keyOf(a) === keyOf(b) && a.changed === b.changed;

const closed = (count: number): ProgramState => ({ count, open: false, rows: [], before: null, pages: 0 });

function groupState(group: Group, older: boolean): GroupState {
  const programs = group.program?.count ?? 0;
  return {
    key: group.key,
    count: group.count,
    rows: group.rows ?? [],
    before: group.before ?? null,
    pages: 0,
    program: programs > 0 ? closed(programs) : null,
    oldest: group.oldest ?? null,
    older,
  };
}

function shownKeys(groups: GroupState[]): Set<string> {
  const keys = new Set<string>();
  for (const group of groups) {
    for (const row of group.rows) keys.add(keyOf(row));
    for (const row of group.program?.rows ?? []) keys.add(keyOf(row));
  }
  return keys;
}

/** `rows` without any session in `seen`, each one then added to `seen`. */
function unseen(rows: ListRow[], seen: Set<string>): ListRow[] {
  return rows.filter((row) => {
    const key = keyOf(row);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** A newer list, and the reads that bring it to the depth the kept one was opened to. */
export interface Refreshed {
  state: ListState;
  reads: MoreRequest[];
}

/**
 * The kept list after a newer `/api/list` answer.
 *
 * The one rule: a kept row never shows a session where the server no longer has it. The
 * answer's rows replace the kept ones and sit where the answer puts them. Rows a group
 * read past the answer's own stand only while the group's count and first row are the
 * answer's; when either changed they are dropped and the group is read again to the same
 * depth (`reads`). Kept find rows lose their excerpts when the answer has no prompt search.
 * Kept days stand while `earlier` has the same count and starts at the same place.
 * A day's opened program sessions are not in a list answer: when
 * their count changed they are dropped and read again, and otherwise they stand while a
 * read from their start checks their first row. Rows opened in place stay open, and an
 * opened program line stays open.
 *
 * A list asked with another query, or asked to `restart` (a query the user changed, even back
 * to the kept one's), keeps nothing but the opened rows' keys.
 */
export function refresh(kept: ListState | null, answer: ListAnswer, query: Query,
                        { restart = false, rereadFindPages = false }:
                        { restart?: boolean; rereadFindPages?: boolean } = {}): Refreshed {
  const old = !restart && kept !== null && sameQuery(kept.query, query) ? kept : null;
  const now = answer.now;
  const findsTyped = answer.finds_typed === true;
  const reads: MoreRequest[] = [];
  const fresh = new Set<string>();
  for (const group of answer.groups) for (const row of group.rows ?? []) fresh.add(keyOf(row));

  const groups = answer.groups.map((group): GroupState => {
    const next = groupState(group, false);
    const before = old?.groups.find((one) => one.key === group.key);
    if (before === undefined || group.key === "earlier") return next;
    if (before.pages > 0) {
      if (!rereadFindPages && before.count === next.count && sameRow(before.rows[0], next.rows[0])) {
        const keptRows = before.rows.filter((row) => !fresh.has(keyOf(row)));
        const rows = findsTyped ? keptRows : keptRows.map((row) => row.typed ? { ...row, typed: null } : row);
        next.rows = [...next.rows, ...rows];
        next.before = before.before;
        next.pages = before.pages;
      } else if (next.before !== null) {
        reads.push({ group: next.key, kind: kindOf(next.key), before: next.before, now, pages: before.pages, check: false });
      }
    }
    if (next.program !== null && before.program?.open === true) {
      const stands = before.program.count === next.program.count && before.program.rows.length > 0;
      next.program = stands
        ? { ...before.program, rows: before.program.rows.filter((row) => !fresh.has(keyOf(row))) }
        : { ...next.program, open: true };
      reads.push({ group: next.key, kind: "program", before: null, now,
                   pages: Math.max(1, before.program.pages), check: stands });
    }
    return next;
  });

  const earlier = groups.find((group) => group.key === "earlier");
  let opened = earlier === undefined ? null : { count: earlier.count, before: earlier.before, pages: 0 };
  if (earlier !== undefined && opened !== null && old !== null && old.earlier !== null && old.earlier.pages > 0) {
    if (old.earlier.count === earlier.count && old.earlier.before === earlier.before) {
      const keys = new Set(groups.map((group) => group.key));
      const days = old.groups.filter((group) => group.older && !keys.has(group.key)).map((group) => ({
        ...group,
        rows: group.rows.filter((row) => !fresh.has(keyOf(row))),
        program: group.program === null ? null
          : { ...group.program, rows: group.program.rows.filter((row) => !fresh.has(keyOf(row))) },
      }));
      const left = old.groups.find((group) => group.key === "earlier");
      groups.splice(groups.indexOf(earlier), 1, ...days, ...(left !== undefined ? [left] : []));
      opened = old.earlier;
    } else if (earlier.before !== null) {
      reads.push({ group: "earlier", kind: null, before: earlier.before, now, pages: old.earlier.pages, check: false });
    }
  }

  return {
    state: {
      query,
      now,
      today: answer.today,
      home: answer.home ?? null,
      all: answer.all,
      total: answer.total,
      unreadable: answer.unreadable ?? null,
      findsTyped,
      roots: answer.roots,
      harnesses: answer.harnesses,
      groups,
      earlier: opened,
      opened: kept?.opened ?? [],
    },
    reads,
  };
}

/** The list after one `/api/more` answer, and the read that follows it, if one does. */
export interface Added {
  state: ListState;
  next: MoreRequest | null;
}

/**
 * The kept list after the answer to `request`.
 *
 * Rows are added under the rows of their group; the days `earlier` answers are placed
 * above it, and its line counts what is left (and goes when nothing is). A session
 * already shown anywhere is not added again. An answer to a request made of another list
 * (an older `now`), from a place the group has moved on from, or for a group or a program
 * line that is no longer there or no longer open, changes nothing.
 */
export function addMore(state: ListState, request: MoreRequest, answer: MoreAnswer): Added {
  const same: Added = { state, next: null };
  if (request.now !== state.now) return same;
  const index = state.groups.findIndex((group) => group.key === request.group);
  const group = state.groups[index];
  if (group === undefined) return same;
  const seen = shownKeys(state.groups);
  const following = (before: string | null): MoreRequest | null =>
    request.pages > 1 && before !== null ? { ...request, before, pages: request.pages - 1, check: false } : null;
  const put = (groups: GroupState[], more: Partial<ListState> = {}): ListState => ({ ...state, ...more, groups });
  const swap = (next: GroupState): GroupState[] => state.groups.map((one, at) => (at === index ? next : one));

  if (answer.groups !== undefined) {
    if (request.group !== "earlier" || state.earlier === null || request.before !== group.before) return same;
    const keys = new Set(state.groups.map((one) => one.key));
    const days = answer.groups.filter((one) => !keys.has(one.key)).map((one) => {
      const day = groupState(one, true);
      return { ...day, rows: unseen(day.rows, seen) };
    });
    const before = answer.before ?? null;
    const left = answer.left ?? 0;
    const rest = left > 0 && before !== null ? [{ ...group, count: left, before }] : [];
    const groups = [...state.groups.slice(0, index), ...days, ...rest, ...state.groups.slice(index + 1)];
    return {
      state: put(groups, { earlier: { ...state.earlier, pages: state.earlier.pages + 1 } }),
      next: rest.length > 0 ? following(before) : null,
    };
  }

  if (answer.rows === undefined || (answer.group !== undefined && answer.group !== request.group)) return same;
  const before = answer.before ?? null;

  if (request.kind === "program") {
    const program = group.program;
    if (program === null || !program.open) return same;
    if (request.before !== null) {
      if (request.before !== program.before) return same;
      const rows = [...program.rows, ...unseen(answer.rows, seen)];
      return { state: put(swap({ ...group, program: { ...program, rows, before, pages: program.pages + 1 } })),
               next: following(before) };
    }
    // From the start: the first read of an opened line, or a newer list's check of it.
    const stands = request.check && program.pages > 1 && program.rows.length > 0
      && sameRow(program.rows[0], answer.rows[0]);
    const others = shownKeys(state.groups.map((one, at) => (at === index ? { ...one, program: null } : one)));
    const first = unseen(answer.rows, others);
    if (stands) {
      const rows = [...first, ...unseen(program.rows, others)];
      return { state: put(swap({ ...group, program: { ...program, rows } })), next: null };
    }
    return { state: put(swap({ ...group, program: { ...program, rows: first, before, pages: 1 } })),
             next: following(before) };
  }

  if (request.before === null || request.before !== group.before || group.key === "earlier") return same;
  const rows = [...group.rows, ...unseen(answer.rows, seen)];
  return { state: put(swap({ ...group, rows, before, pages: group.pages + 1 })), next: following(before) };
}

/** The read a group's `Show` makes: its next rows, or `earlier`'s next older days. Null
 * when the group holds nothing more. */
export function showMore(state: ListState, key: string): MoreRequest | null {
  const group = state.groups.find((one) => one.key === key);
  if (group === undefined || group.before === null) return null;
  return { group: key, kind: kindOf(key), before: group.before, now: state.now, pages: 1, check: false };
}

/** The read the `Show` under a day's opened program sessions makes: the next of them. */
export function showMoreProgram(state: ListState, key: string): MoreRequest | null {
  const program = state.groups.find((one) => one.key === key)?.program ?? null;
  if (program === null || !program.open || program.before === null) return null;
  return { group: key, kind: "program", before: program.before, now: state.now, pages: 1, check: false };
}

/** A day's program line opened (`Show`), with the read of its first rows, or hidden
 * again (`Hide`), which lets its rows go. */
export function toggleProgram(state: ListState, key: string): { state: ListState; read: MoreRequest | null } {
  const group = state.groups.find((one) => one.key === key);
  const program = group?.program ?? null;
  if (group === undefined || program === null) return { state, read: null };
  const next = program.open ? closed(program.count) : { ...closed(program.count), open: true };
  return {
    state: { ...state, groups: state.groups.map((one) => (one === group ? { ...group, program: next } : one)) },
    read: next.open ? { group: key, kind: "program", before: null, now: state.now, pages: 1, check: false } : null,
  };
}

/** A row opened in place, or closed again. */
export function toggleOpen(state: ListState, key: string): ListState {
  const opened = state.opened.includes(key) ? state.opened.filter((one) => one !== key) : [...state.opened, key];
  return { ...state, opened };
}

/** The row shown for `key` (`<harness>/<session>`), among a group's rows or a day's opened
 * program sessions; null when the list shows none. */
export function shownRow(state: ListState, key: string): ListRow | null {
  for (const group of state.groups) {
    for (const row of group.rows) if (keyOf(row) === key) return row;
    for (const row of group.program?.rows ?? []) if (keyOf(row) === key) return row;
  }
  return null;
}

// -- the drawing ----------------------------------------------------------------------------

/** A row's message is kept up to this many characters as the row's `rest`. */
export const REST_MAX = 300;

/** A harness as a sentence names it: `Claude Code`; one the page does not know, as sent. */
export function harnessWords(harness: string): string {
  return harnessLabel(harness);
}

/**
 * Whether `path` is written as Windows writes one: a drive (`C:\\work`, `C:/work`) or a
 * UNC share (`\\\\server\\share`). Such a path is shown with `/` and compared without case.
 */
function windowsPath(path: string): boolean {
  return /^[A-Za-z]:[\\/]/.test(path) || path.startsWith("\\\\");
}

/** `path` with each backslash written `/`, when it is a Windows path; else as it is. */
function slashed(path: string): string {
  return windowsPath(path) ? path.replace(/\\/g, "/") : path;
}

/** A folder's last segment: `proj-a` for `/work/proj-a/` and for `C:\\work\\proj-a`. */
export function lastSegment(folder: string): string {
  const cut = slashed(folder).replace(/\/+$/, "");
  const last = cut.slice(cut.lastIndexOf("/") + 1);
  return last !== "" ? last : folder;
}

/**
 * A folder as it is drawn: one under the account's home folder starts with `~`
 * (`~/code/proj-a`, and `~` for the home folder itself). A folder that is not under
 * `home`, and any folder when `home` is not known, is shown as it is. A Windows folder,
 * on a drive or a UNC share, is drawn with `/` for each separator, and its home is matched
 * without case, as Windows matches names.
 */
export function folderWords(folder: string, home: string | null | undefined): string {
  const windows = windowsPath(folder);
  const shown = slashed(folder);
  if (typeof home !== "string") return shown;
  const base = slashed(home).replace(/\/+$/, "");
  if (base === "" || !(base.startsWith("/") || windowsPath(home))) return shown;
  if (windows !== windowsPath(home)) return shown;
  const same = (a: string, b: string): boolean =>
    windows ? a.toLowerCase() === b.toLowerCase() : a === b;
  if (same(shown.replace(/\/+$/, ""), base)) return "~";
  return same(shown.slice(0, base.length + 1), `${base}/`) ? `~${shown.slice(base.length)}` : shown;
}

const count = (n: number, one: string, many: string): string => `${fmtCount(n)} ${n === 1 ? one : many}`;

/**
 * Line one of a row. Where it runs is the key of the project that holds its folder, where
 * the row names one, else the folder's last segment. With a typed name: the name, and
 * where it runs as `where`. Without one: `<where it runs> · started <day> <time>`, where
 * it runs alone when the start was not read, and `<harness> session` in its place when
 * the folder was not read. Chat rows show their title and app. A row held in
 * `cowork`, `cloud` or `uploaded` carries that mark after its name (in `where`).
 */
export function rowName(row: Pick<ListRow, "harness" | "folder" | "name" | "started" | "project" | "held_in" | "title" | "app">,
                        today: string, times: Times): { name: string; where: string | null } {
  const folder = typeof row.project === "string" && row.project !== "" ? row.project
    : typeof row.folder === "string" && row.folder !== "" ? lastSegment(row.folder) : null;
  const mark = row.held_in === "cowork" || row.held_in === "cloud" || row.held_in === "uploaded"
    ? row.held_in : null;
  const withMark = (where: string | null): string | null =>
    mark === null ? where : where !== null ? `${where} · ${mark}` : mark;
  if (row.harness === "chat") {
    return { name: row.title?.trim() || "Chat session", where: withMark(row.app || null) };
  }
  if (typeof row.name === "string" && row.name.trim() !== "") return { name: row.name.trim(), where: withMark(folder) };
  const what = folder ?? `${harnessWords(row.harness)} session`;
  if (typeof row.started !== "number") return { name: what, where: mark };
  return { name: `${what} · started ${startWords(row.started, today, times)}`, where: mark };
}

/** `2 subagents`, the phrase after a row's State words; null when the session has none or they
 * were not counted. */
export function subagentsLead(row: ListRow): string | null {
  return typeof row.subagents === "number" && row.subagents > 0 ? count(row.subagents, "subagent", "subagents") : null;
}

/** A row's State cell: the plain mark's state, the words beside it, whether they are the
 * row's need (drawn heavier), and the row's own text after them on a row that can't open. */
export interface StateView {
  mark: "running" | "idle" | "off" | "yours";
  words: string;
  heavy: boolean;
  more: string | null;
}

/** An open request leads a row's State cell. Its other cells keep their own facts. */
function withAsk<Row extends RowView>(row: Row, ask: WaitingAsk | undefined,
                                      when: (at: number) => string): Row {
  if (ask === undefined) return row;
  return {
    ...row,
    state: { mark: "yours", words: WAITING_ON_YOU, heavy: true, more: askDetail(ask, when) },
  };
}

/** The row's own message, whole: what the opened row shows until the session's read gives
 * that piece. `you` when it is a message typed into the session. */
export interface RowSaid {
  you: boolean;
  text: string;
  at: number | null;
}

/** One row as the row element takes it. Null means the piece is not drawn and its
 * attribute is left off. The table draws `name`, `where`, `state`, `time`, `fact`,
 * `harnessName` with `model`, and `note`; the other pieces stay on the row as data. */
export interface RowView {
  key: string;
  harness: string;
  session: string;
  /** The page's route for the session's transcript; null for a harness the page has no
   * view for. */
  route: string | null;
  name: string;
  where: string | null;
  /** The Harness cell: the harness as a sentence names it. */
  harnessName: string;
  /** The model a running launch runs at, where launcher says it; null on every other row. */
  model: string | null;
  /** The State cell. */
  state: StateView;
  /** The Cache cell: the session's cache fact, launcher's on a running launch that has
   * one, else cache's record's on a running or `Active recently` row; null for none, and
   * always on the other groups' rows. */
  fact: string | null;
  /** Whether the fact is heavy: a running launch that goes cold with nothing to keep it warm. */
  factHeavy: boolean;
  /** `2 subagents`; on a running launch, `waiting on 2 agents` when it goes cold uncovered. */
  lead: string | null;
  /** Whether the lead is heavy, as `waiting on 2 agents` is. */
  leadHeavy: boolean;
  /** The time of the row's message, the Last message cell. */
  time: string | null;
  /** `you` when the row's message is one the record marks as typed. */
  saidBy: "you" | null;
  /** That message's text, cut at `REST_MAX`. */
  rest: string | null;
  /** The row's message whole, for the opened row; null for none. */
  said: RowSaid | null;
  /** The search snippet, with the matching parts marked for bold. */
  typed: TypedPiece[] | null;
  /** The problem line under the row: turns' trouble and comms' held mail; null for none. */
  note: string | null;
  /** Whether the row opens in place: it has the chevron. */
  opens: boolean;
  open: boolean;
  /** The day the row's times are of where they give a clock time alone: its group's day,
   * and today for a group that is no day. What the opened row shows is worded against it. */
  on: string;
  /** The opened row's `Cache` line, from the same source as `fact`; null for none. */
  cache: CacheLine | null;
  /** The kind of root holding this session (`live`, `cowork`, `cloud`, `uploaded`, etc.). */
  heldIn?: string;
  /** A stored cloud copy's claude.ai/code link, which the opened row links as `Open in
   * Claude`. */
  link?: string;
  /** The launcher's session pin key when a launch holds the session. Absent on a row
   * started by hand, and when the launcher is not installed, so the view places no control. */
  pin?: string;
}

/** A stored row's State words: the list can't tell an ended session from one started
 * outside Moxi. */
export const NOT_RUNNING = "not running in Moxi";
/** A running launch's State words when nothing says more. */
export const RUNNING_WORD = "running";
/** The dim note of the first group after Running: what its rows' state means. */
export const NOT_RUNNING_NOTE = "ended, or started outside Moxi";
/** The Running group's dim note. */
export const RUNNING_NOTE = "launched by Moxi";
/** A launch's own text in its State cell is led by this where it was typed. */
export const YOU_SAID = "You:";
export const YOU_TYPED = "You typed:";

export interface TypedPiece {
  text: string;
  match: boolean;
}

/** Fold one character, allowing folds that grow, such as sharp S and ligatures. */
function foldChar(char: string): string {
  if (char === "ı") return char;
  if (char === "ẞ") return "ss";
  return char.toUpperCase().toLowerCase();
}

const isAscii = (word: string): boolean => /^[\x00-\x7f]+$/u.test(word);
const foldAscii = (char: string): string => /[A-Z]/u.test(char) ? char.toLowerCase() : char;

/** Mark each occurrence of each find word, including overlaps and parts of words.
 * ASCII words use ASCII folding, as in the search. Other words use Unicode folding.
 * The folded offsets point back to the original characters, which are shown as sent. */
export function typedPieces(text: string, find: string): TypedPiece[] {
  const chars = Array.from(text);
  const words = find.split(/[\p{White_Space}\u001c-\u001f]+/u).filter(Boolean);
  const matches = new Set<number>();
  const mark = (words: string[], fold: (char: string) => string): void => {
    if (words.length === 0) return;
    const folded = chars.map(fold);
    const owners = folded.flatMap((part, index) => Array<number>(part.length).fill(index));
    const haystack = folded.join("");
    for (const word of words) {
      const needle = Array.from(word, fold).join("");
      for (let at = haystack.indexOf(needle); at >= 0; at = haystack.indexOf(needle, at + 1)) {
        for (let index = owners[at]; index <= owners[at + needle.length - 1]; index += 1) matches.add(index);
      }
    }
  };
  mark(words.filter(isAscii), foldAscii);
  mark(words.filter((word) => !isAscii(word)), foldChar);
  const pieces: TypedPiece[] = [];
  for (const [index, char] of chars.entries()) {
    const match = matches.has(index);
    const last = pieces.at(-1);
    if (last?.match === match) last.text += char;
    else pieces.push({ text: char, match });
  }
  return pieces;
}

function typedLine(row: ListRow | null, find: string | null): TypedPiece[] | null {
  const text = row?.typed?.text;
  return typeof text === "string" && text !== "" ? typedPieces(text, find ?? "") : null;
}

/** The problem line: each part that is set, joined with a middle dot; null with none. */
export function problemLine(...parts: (string | null)[]): string | null {
  const set = parts.filter((part): part is string => part !== null && part !== "");
  return set.length > 0 ? set.join(" · ") : null;
}

/**
 * A row of the list, in a group whose rows are of the day `on`.
 *
 * Its message is the session's newest typed message and nothing else: its time, `You` and
 * its text. A session without one has no time and no text, whatever was said in it last;
 * a session a program started never has them. Its state is the dashed ring and `not
 * running in Moxi`, then `n subagents` when there are any. Every such row opens in place.
 */
export function rowView(row: ListRow, on: string, today: string, open: boolean, times: Times,
                        find: string | null = null): RowView {
  const { name, where } = rowName(row, today, times);
  const prompt = row.by_program === true ? null : row.prompt;
  const text = typeof prompt?.text === "string" ? prompt.text.replace(/\s+/g, " ").trim() : "";
  const said = prompt !== null && prompt !== undefined && text !== "";
  const lead = subagentsLead(row);
  const promptAt = said && typeof prompt.at === "number" ? prompt.at : null;
  return {
    key: keyOf(row),
    harness: row.harness,
    session: row.session,
    route: isHarness(row.harness) ? routeOf({ harness: row.harness, session: row.session, agent: null }) : null,
    name,
    where,
    harnessName: harnessWords(row.harness),
    model: null,
    state: { mark: "off", words: lead !== null ? `${NOT_RUNNING} · ${lead}` : NOT_RUNNING, heavy: false, more: null },
    fact: null,
    factHeavy: false,
    lead,
    leadHeavy: false,
    time: promptAt !== null ? timeWords(promptAt, on, today, times) : null,
    saidBy: said ? "you" : null,
    rest: said ? cutAt(text, REST_MAX) : null,
    said: said ? { you: true, text, at: promptAt } : null,
    typed: typedLine(row, find),
    note: null,
    opens: true,
    open,
    on,
    cache: null,
    ...(row.held_in !== undefined && row.held_in !== "live" ? { heldIn: row.held_in } : {}),
    ...(typeof row.link === "string" && row.link !== "" ? { link: row.link } : {}),
  };
}

/** cache's records where the list reads them, and the time on the server's clock they
 * are judged at. */
export interface CacheRead {
  clocks: Clocks;
  now: number;
}

/** A moment as a cache fact words it, beside today: `19:12`, `yesterday 18:35`. */
const cacheWhen = (today: string, times: Times) => (at: number): string => timeWords(at, today, today, times);

/** A row with what cache's record for its session says: the fact at the right of line one
 * and the opened row's `Cache` line. A row with no record, or one with no clock time, is
 * as it was. */
export function withClock(view: RowView, cache: CacheRead | null, today: string, times: Times): RowView {
  const clock = cache === null ? null : clockOf(cache.clocks, view);
  if (clock === null || cache === null) return view;
  const when = cacheWhen(today, times);
  return { ...view, fact: clockFact(clock, cache.now, when), cache: clockLine(clock, cache.now, when) };
}

/** A dim line with one act: `12 more` and `Show`. */
export interface LineView {
  text: string;
  act: string;
}

/** A day's line for the sessions a program started, and their rows while it is open. */
export interface ProgramView {
  /** `3 started by a program`. */
  text: string;
  act: "Show" | "Hide";
  open: boolean;
  rows: RowView[];
  /** `12 more` and `Show`, under the opened rows, while there are more of them. */
  more: LineView | null;
}

/** One group as it is drawn, top to bottom: its heading with the count and the note, the
 * rows, `N more`, the program line with its rows; `Earlier` is its heading and one line. */
export interface GroupView {
  key: string;
  /** `Active recently`, `Today`, `Yesterday`, `Fri Nov 6`, `Earlier`, `In your prompts`;
   * null for matches by name, id or folder. */
  label: string | null;
  /** The heading's count: the sessions the group holds, of both kinds, less those the
   * running group draws. */
  count: number;
  /** The heading's dim note; null for none. */
  note: string | null;
  rows: RowView[];
  /** `12 more` and `Show`: the group's sessions started in a terminal that are not shown. */
  more: LineView | null;
  program: ProgramView | null;
  /** `37 sessions, back to Sep 27` and `Show`. */
  earlier: LineView | null;
}

/** A dim line under the list for a harness whose sessions were not all read. */
export interface Notice {
  harness: string;
  line: string;
  /** Why, in the page server's words: shown at the desk. */
  reason: string | null;
}

/** What stands in the list's place when it has no row. */
export interface EmptyView {
  line: string;
  sentence: string | null;
  /** The link's words, drawn only where the launcher is installed. */
  start: string | null;
}

/** A launch running now, as its row is drawn: a row of the list, with what launcher adds. */
export interface RunningRowView extends RowView {
  /** The launch's request id, the row's `data-request`. */
  request: string;
  /** A second phrase after a heavy lead: turns' words there. */
  leadMore: string | null;
  /** Whether turns says the session's turn is open. */
  working: boolean;
  /** turns' lines on the opened row, where turns has the session; null elsewhere. */
  liveLines: LiveOpened | null;
}

/** The group of the launches running now, drawn first. */
export interface RunningGroupView {
  /** `Running`. */
  label: string;
  /** The heading's count: its rows. */
  count: number;
  /** The heading's dim note. */
  note: string;
  rows: RunningRowView[];
  /** That the running launches could not be read; null with rows. */
  line: string | null;
  /** Why they could not be read, in launcher's words: shown at the desk. */
  reason: string | null;
}

/** A run of the header's summary: words, or a number drawn in the text colour. */
export interface SummaryPiece {
  text: string;
  number: boolean;
}

/** One part of the header's summary, the parts joined with a middle dot: `running` (the
 * running rows), `working` (those turns says are working) and `count` (`countLine`). */
export interface SummaryPart {
  key: "running" | "working" | "count";
  text: string;
  pieces: SummaryPiece[];
}

/** The list as it is drawn. */
export interface ListView {
  /** `62 sessions`, or `15 of 62 sessions` with a filter or the find field set; null when
   * no session was counted. */
  count: string | null;
  /** The header's summary: `3 running · 1 working · 62 sessions`, each part only when it
   * has something to count. */
  summary: SummaryPart[];
  /** The launches running now, with launcher installed; null where nothing of them is drawn. */
  running: RunningGroupView | null;
  groups: GroupView[];
  empty: EmptyView | null;
  findHint: string;
  findScope: string | null;
  notices: Notice[];
  /** The line for Codex sessions left out because their files are compressed; null when
   * there is none, or they were not counted. */
  unlisted: string | null;
}

/** The page's title. */
export const TITLE = "Sessions";
/** The name of the find field's results' table, which has no heading. */
export const FOUND = "Sessions found";
/** The table's columns, in order, by their cells' class and label; the label of the
 * chevron's column is for assistive tech only. */
export const COLUMNS: readonly { key: string; label: string }[] = [
  { key: "session", label: "Session" },
  { key: "project", label: "Project" },
  { key: "state", label: "State" },
  { key: "time", label: "Last message" },
  { key: "cache", label: "Cache" },
  { key: "harness", label: "Harness" },
];
/** The table's columns where `projects` says whether projects is installed: without it
 * the second column holds the session's folder, so it is labelled as the filter is. */
export function columnsOf(projects: boolean): readonly { key: string; label: string }[] {
  return projects ? COLUMNS : COLUMNS.map((column) => (column.key === "project" ? { ...column, label: "Folder" } : column));
}
export const OPEN_COLUMN = "Open";
export const RUNNING = "Running";
export const WORKING_COUNT = "working";
export const RUNNING_UNREAD = "Moxi couldn't read the running sessions";
export const LAUNCHED = "launched";
export const ACTIVE_RECENTLY = "Active recently";
export const EARLIER = "Earlier";
export const UNDATED = "No date";
export const SHOW = "Show";
export const HIDE = "Hide";
export const NO_SESSIONS = "No sessions yet.";
export const NO_SESSIONS_SENTENCE = "Moxi lists every Claude Code, Codex, OpenCode and Grok Build session on this machine, "
  + "whether it was started here or in a terminal. It looked and found none.";
export const START_ONE = "Start one from Home";
export const NO_MATCH = "No sessions match.";
/** What the list says before its first answer. */
export const WAITING = "Reading the sessions…";
export const GONE = "sessions is no longer installed.";

/** A group's label. */
export function groupLabel(key: string, today: string, times: Times): string | null {
  if (key === "recent") return ACTIVE_RECENTLY;
  if (key === "earlier") return EARLIER;
  if (key === "found") return null;
  if (key === "typed") return "In your prompts";
  if (key === "undated") return UNDATED;
  return dayLabel(key, today, times);
}

/** The count at the right of the filter line: `N of M sessions` when a filter or the find
 * field leaves sessions out, else the whole list's `M sessions`, so a filter that leaves
 * nothing out is counted as the list with none. */
export function countLine(state: ListState): string | null {
  if (state.all === 0) return null;
  if (!isFiltered(state.query) || state.total === state.all) return count(state.all, "session", "sessions");
  return `${fmtCount(state.total)} of ${count(state.all, "session", "sessions")}`;
}

/** A text cut into its numbers (`1,200`, `15`) and the words between them. */
export function numberPieces(text: string): SummaryPiece[] {
  return text.split(/(\d[\d,.]*)/).filter((piece) => piece !== "")
    .map((piece) => ({ text: piece, number: /^\d/.test(piece) }));
}

/** The header's summary: the running rows, those working, and the list's count. */
export function summaryOf(running: RunningGroupView | null, count: string | null): SummaryPart[] {
  const parts: SummaryPart[] = [];
  const add = (key: SummaryPart["key"], text: string): void => { parts.push({ key, text, pieces: numberPieces(text) }); };
  const rows = running?.rows ?? [];
  if (rows.length > 0) add("running", `${fmtCount(rows.length)} running`);
  const working = rows.filter((row) => row.working).length;
  if (working > 0) add("working", `${fmtCount(working)} ${WORKING_COUNT}`);
  if (count !== null) add("count", count);
  return parts;
}

/** `N more` and `Show`: what a count holds past the rows shown, while there is a place to
 * read more from. */
function moreLine(total: number, shown: number, before: string | null): LineView | null {
  const more = total - shown;
  return before !== null && more > 0 ? { text: `${fmtCount(more)} more`, act: SHOW } : null;
}

/** `Earlier`'s line: how many sessions it holds and how far back they go. */
export function earlierLine(group: GroupState, today: string, times: Times): LineView {
  const back = group.oldest !== null ? `, back to ${dateWords(times.day(group.oldest), today, times)}` : "";
  return { text: `${count(group.count, "session", "sessions")}${back}`, act: SHOW };
}

/** The line for one harness whose sessions were not all read: a root that could not be
 * listed, or one listed with parts that could not be. */
export function noticeOf(root: Root): Notice {
  const whose = `${harnessWords(root.harness)}'s sessions`;
  if (root.reason === null && typeof root.parts === "number" && root.parts > 0) {
    return { harness: root.harness, reason: null,
             line: `Moxi couldn't read ${count(root.parts, "part", "parts")} of ${whose}; the counts leave them out` };
  }
  return { harness: root.harness, line: `Moxi couldn't read ${whose}`, reason: root.reason };
}

/** The line for the Codex sessions the list leaves out because their files are
 * compressed; null when none is, or when Codex's root was not listed. */
export function unlistedLine(state: ListState): string | null {
  const n = state.unreadable;
  if (n === null || n <= 0) return null;
  return n === 1 ? "1 Codex session is compressed and not listed."
    : `${fmtCount(n)} Codex sessions are compressed and not listed.`;
}

/** The key of a running launch's row: its session's, so it opens as the list's row of that
 * session would; a launch with no session id yet is keyed by its request. */
function runningKey(entry: RunningEntry): string {
  return entry.session_id !== null ? keyOf({ harness: entry.harness, session: entry.session_id })
    : `launch/${entry.request_id}`;
}

/** comms' held mail for a session, `1 held`, where the list reads comms; null for none. */
export type HeldOf = (session: string) => string | null;

/**
 * One running launch as its row is drawn, as Home's running rows word it: the launch's
 * name, where it runs, its cache fact and, when it goes cold uncovered, `waiting on n
 * agents` as its lead. Then the time of its latest message (else of its launch) and that
 * message, `You` before one the user typed, or `launched` when none was read. A launch
 * whose session id is known opens in place as the list's rows do; one without has no
 * chevron, and its State cell carries its message after the words, `You:` before one the
 * user typed. Its Harness cell names the model where launcher says it.
 *
 * Its State words are its lead and turns' words after it (`waiting on 2 agents · working`),
 * else `launched` while no message was read, else `running`; they are heavy with a heavy
 * lead. Its mark is `idle` where turns has its session and says its turn is not open, else
 * `running`.
 *
 * With turns' part (`turnsPart`), its words follow launcher's heavy lead where there is
 * one, and lead alone where there is none; its trouble is the problem line, with comms'
 * held mail (`held`) after it; and the opened row takes its lines. A launch with a
 * session id says that turns can't read its state when turns' list could not be read.
 *
 * Its cache fact and the opened row's `Cache` line are launcher's; where launcher gives the
 * launch no cache, they are what cache's record for its session says (`cache`), if any.
 * A launch whose session id is known carries the launcher's pin key; one without has no pin.
 */
export function runningRowView(entry: RunningEntry, state: ListState,
                               { times, turnsPart = null, cache = null, held = null }:
                               { times: Times; turnsPart?: TurnsPart | null; cache?: CacheRead | null;
                                 held?: HeldOf | null })
  : RunningRowView {
  const key = runningKey(entry);
  const fact = factOf(entry, (at) => times.clock(at));
  // Launcher's cache fact wins; cache's record speaks only where launcher gives none.
  const when = cacheWhen(state.today, times);
  const clock = fact === null && cache !== null && entry.session_id !== null
    ? clockOf(cache.clocks, { harness: entry.harness, session: entry.session_id }) : null;
  const launcherLead = leadOf(entry);
  // Launcher's heavy lead counts the agents a waiting session waits on from turns' own
  // list, so turns' phrases for the kinds it counts are not said twice.
  const live = turnsPart?.session ?? null;
  const said = turnsPart === null ? null
    : live !== null ? liveRow(live, countedKinds(entry))
      : turnsPart.failure !== null && entry.session_id !== null ? unreadRow(turnsPart.failure) : null;
  const words = said?.words ?? null;
  const working = live?.facts?.turn_open === true;
  const activity = entry.activity;
  const at = lastAt(entry);
  const text = activity?.text?.replace(/\s+/g, " ").trim() ?? "";
  const opens = entry.session_id !== null;
  const open = opens && state.opened.includes(key);
  const lead = launcherLead ?? words;
  const leadMore = launcherLead !== null ? words : null;
  const saidBy = activity?.by === "you" && text !== "" ? "you" : null;
  const rest = activity === null ? LAUNCHED : text !== "" ? cutAt(text, REST_MAX) : null;
  const stateWords = problemLine(lead, leadMore) ?? (activity === null ? LAUNCHED : RUNNING_WORD);
  return {
    key,
    harness: entry.harness,
    session: entry.session_id ?? "",
    route: opens && isHarness(entry.harness)
      ? routeOf({ harness: entry.harness, session: entry.session_id as string, agent: null }) : null,
    name: entry.name,
    where: whereText(entry.where) || null,
    harnessName: harnessWords(entry.harness),
    model: entry.model,
    state: {
      mark: live !== null && !working ? "idle" : "running",
      words: stateWords,
      heavy: launcherLead !== null,
      more: !opens && activity !== null && text !== "" ? `${saidBy === "you" ? `${YOU_SAID} ` : ""}${rest}` : null,
    },
    fact: fact?.text ?? (clock !== null && cache !== null ? clockFact(clock, cache.now, when) : null),
    factHeavy: fact?.heavy ?? false,
    lead,
    leadHeavy: launcherLead !== null,
    time: at !== null ? timeWords(at, state.today, state.today, times) : null,
    saidBy,
    rest,
    said: text !== "" ? { you: saidBy === "you", text, at: activity !== null ? stampOf(activity.at) : null } : null,
    typed: state.query.find !== null ? typedLine(shownRow(state, key), state.query.find) : null,
    note: problemLine(said?.trouble ?? null, opens && held !== null ? held(entry.session_id as string) : null),
    opens,
    open,
    on: state.today,
    cache: launchedLine(entry, when) ?? (clock !== null && cache !== null ? clockLine(clock, cache.now, when) : null),
    ...(entry.session_id !== null && entry.session_id !== ""
      ? { pin: pinKey(entry.harness, entry.session_id) } : {}),
    request: entry.request_id,
    leadMore,
    working,
    liveLines: live !== null
      ? liveOpened(live, (when) => timeWords(when, state.today, state.today, times)) : null,
  };
}

/** What turns says of one running launch: its paired session, or why turns' list could not
 * be read. Null where turns is not read. */
export interface TurnsPart {
  session: LiveSession | null;
  failure: string | null;
}

/** turns' part for each launch of `entries`, by request id, from its read. Without a read
 * (turns not installed, or not read yet) there is none. */
function turnsPartOf(entries: readonly RunningEntry[], turnsRead: LiveRead | null): (entry: RunningEntry) => TurnsPart | null {
  if (turnsRead === null) return () => null;
  if (turnsRead.value === null) return () => ({ session: null, failure: turnsRead.failure });
  const pairs = pairsOf(entries, turnsRead.value);
  return (entry) => ({ session: pairs.get(entry.request_id) ?? null, failure: null });
}

/**
 * The running group, and the sessions it holds, which no other group then draws: each
 * session shows once, in the running group while it runs.
 *
 * A find keeps matching launches when prompts can be searched. A find draws nothing
 * from a failed launcher read, and an ordinary list draws `Running` and the failure.
 * A list with a filter set holds only the launches whose session the
 * filtered list holds; without one, every launch running. With no launch to draw there is
 * no group at all. `turnsRead` is turns' read, where turns is read: each row then carries what
 * turns says of its session. `cache` is cache's records, where the list reads them, and
 * `held` comms' held mail, where the list reads comms.
 */
export function runningGroup(state: ListState, read: RunningRead | null,
                             { times, turnsRead = null, cache = null, held = null, asks = null }:
                             { times: Times; turnsRead?: LiveRead | null; cache?: CacheRead | null;
                               held?: HeldOf | null; asks?: ReadonlyMap<string, WaitingAsk> | null })
  : { group: RunningGroupView | null; taken: Set<string> } {
  const taken = new Set<string>();
  const finding = state.query.find !== null;
  if (read === null || (finding && (!state.findsTyped || read.value === null))) return { group: null, taken };
  if (read.value === null) {
    return { group: { label: RUNNING, count: 0, note: RUNNING_NOTE, rows: [], line: RUNNING_UNREAD, reason: read.failure },
             taken };
  }
  const kept = isFiltered(state.query) ? shownKeys(state.groups) : null;
  const entries = ordered(read.value.sessions).filter((entry) => kept === null || kept.has(runningKey(entry)));
  const partOf = turnsPartOf(entries, turnsRead);
  const when = cacheWhen(state.today, times);
  const rows = entries.map((entry) => {
    const row = runningRowView(entry, state, { times, turnsPart: partOf(entry), cache, held });
    return withAsk(row, asks?.get(row.key), when);
  });
  if (asks !== null) orderByAsk(rows, (row) => asks.get(row.key));
  for (const row of rows) taken.add(row.key);
  if (rows.length === 0) return { group: null, taken };
  return { group: { label: RUNNING, count: rows.length, note: RUNNING_NOTE, rows, line: null, reason: null }, taken };
}

function groupView(group: GroupState, state: ListState, times: Times, taken: Set<string>,
                   cache: CacheRead | null, held: HeldOf | null,
                   asks: ReadonlyMap<string, WaitingAsk> | null,
                   pins: { launcher: boolean; running: ReadonlySet<string>; launched: ReadonlySet<string> }): GroupView | null {
  const today = state.today;
  const label = groupLabel(group.key, today, times);
  if (group.key === "earlier") {
    if (group.count <= 0) return null;
    return { key: group.key, label, count: group.count, note: null, rows: [], more: null, program: null,
             earlier: earlierLine(group, today, times) };
  }
  const programCount = group.program?.count ?? 0;
  if (group.rows.length === 0 && group.count <= 0 && programCount <= 0) return null;
  // The day a time in this group is taken to be of, unless it says otherwise.
  const on = /^\d{4}-\d{2}-\d{2}$/.test(group.key) ? group.key : today;
  // Cache's records speak only on `Active recently`'s rows; a day's, a find's and an
  // earlier day's rows say nothing of cache, whatever it holds.
  const clocks = group.key === "recent" ? cache : null;
  const recentAsks = group.key === "recent" ? asks : null;
  const askOf = (row: ListRow) => row.held_in === undefined || row.held_in === "live"
    ? recentAsks?.get(keyOf(row)) : undefined;
  const when = cacheWhen(today, times);
  const view = (row: ListRow): RowView => {
    const drawn = withClock(rowView(row, on, today, state.opened.includes(keyOf(row)), times, state.query.find),
                            clocks, today, times);
    const mail = held !== null ? held(row.session) : null;
    const withMail = mail !== null ? { ...drawn, note: mail } : drawn;
    const pin = pinFor(row, pins);
    return withAsk(pin !== null ? { ...withMail, pin } : withMail, askOf(row), when);
  };
  // A session the running group holds is drawn there only. It still counts as shown here,
  // so `N more` stays the group's count less the rows read.
  const free = (row: ListRow): boolean => !taken.has(keyOf(row));
  const program = group.program;
  const runs = [...group.rows, ...(program?.rows ?? [])].filter((row) => !free(row)).length;
  const rows = group.rows.filter(free);
  if (recentAsks !== null) orderByAsk(rows, askOf);
  const drawn: GroupView = {
    key: group.key,
    label,
    count: Math.max(0, group.count + programCount - runs),
    note: null,
    rows: rows.map(view),
    more: moreLine(group.count, group.rows.length, group.before),
    program: program === null || program.count <= 0 ? null : {
      text: `${fmtCount(program.count)} started by a program`,
      act: program.open ? HIDE : SHOW,
      open: program.open,
      rows: program.open ? program.rows.filter(free).map(view) : [],
      more: program.open ? moreLine(program.count, program.rows.length, program.before) : null,
    },
    earlier: null,
  };
  return drawn.rows.length === 0 && drawn.more === null && drawn.program === null && group.rows.length > 0 ? null : drawn;
}

/**
 * The list as it is drawn: the count, the groups in the kept list's order (a group with
 * no session of either kind is left out), what stands in an empty list's place, and a
 * line for each harness whose sessions were not all read.
 *
 * `No sessions yet.` is drawn only when the machine holds no session and every root was
 * read: with a root unread, an empty list says nothing of what is there. A list that a
 * filter or the find field leaves empty reads `No sessions match.`.
 *
 * With `cache`, cache's records where the list reads them, each row of `Active recently`
 * with a record says what it says (`withClock`), and so does a running launch where
 * launcher gives it no cache. The rows of the other groups say nothing of cache. With
 * `held`, comms' held mail where the list reads comms, a row whose session holds mail
 * says so on its problem line.
 *
 * The first time group with a heading carries the note that its rows are not running in Moxi
 * (`ended, or started outside Moxi`). The summary counts the running rows, those working,
 * and the list.
 *
 * With the launcher installed, a running launch whose session id is known carries its pin
 * key, and `launched` is the set of pin keys a past launch holds: a stored row in either
 * set carries the key, and any other stored row carries none.
 */
export function listView(state: ListState, { times, launcher = false, running = null,
                                            readsTurns = false, turnsRead = null, cache = null, held = null, asks = null,
                                            launched = null }:
  { times: Times; launcher?: boolean; running?: RunningRead | null; readsTurns?: boolean;
    turnsRead?: LiveRead | null; cache?: CacheRead | null; held?: HeldOf | null;
    asks?: ReadonlyMap<string, WaitingAsk> | null; launched?: ReadonlySet<string> | null }): ListView {
  const shown = runningGroup(state, launcher ? running : null,
                             { times, turnsRead: readsTurns ? turnsRead : null, cache, held, asks });
  const pins = {
    launcher, running: launcher ? runningPins(running?.value?.sessions ?? []) : new Set<string>(),
    launched: launcher && launched !== null ? launched : new Set<string>(),
  };
  const groups = state.groups.map((group) => groupView(group, state, times, shown.taken, cache, held, asks, pins))
    .filter((group): group is GroupView => group !== null);
  const first = groups.findIndex((group) => group.label !== null && group.key !== "typed");
  if (first >= 0) groups[first] = { ...groups[first], note: NOT_RUNNING_NOTE };
  const notices = state.roots.map(noticeOf);
  let empty: EmptyView | null = null;
  let group = shown.group;
  const findsPrompts = state.findsTyped && state.query.find !== null;
  if (findsPrompts && groups.length === 0 && group === null) {
    empty = { line: NO_MATCH, sentence: null, start: null };
  } else if (state.all === 0 && state.roots.length === 0) {
    // With no session on the machine, the running group stands in the empty state's place
    // only while a launch runs.
    if (group === null || group.rows.length === 0) {
      empty = { line: NO_SESSIONS, sentence: NO_SESSIONS_SENTENCE, start: launcher ? START_ONE : null };
      group = null;
    }
  } else if (groups.length === 0 && (group === null || group.rows.length === 0) && state.all > 0
             && isFiltered(state.query)) {
    empty = { line: NO_MATCH, sentence: null, start: null };
    group = null;
  }
  const count = countLine(state);
  return { count, summary: summaryOf(group, count), running: group, groups: empty === null ? groups : [], empty, notices,
           unlisted: unlistedLine(state), findHint: state.findsTyped ? TYPED_FIND_PLACEHOLDER : FIND_PLACEHOLDER,
           findScope: findsPrompts ? TYPED_FIND_SCOPE : null };
}

// -- the find field and the filter line -----------------------------------------------------

export const FIND_PLACEHOLDER = "Find a session by its name, id or folder";
export const TYPED_FIND_PLACEHOLDER = "Find by name, id, folder or your prompts";
export const TYPED_FIND_SCOPE = "Searches the sessions in this list, not archived ones";
export const FIND_LABEL = "Find a session";
export const CLEAR = "Clear";
export const RANGE_FROM = "From";
export const RANGE_TO = "To";
export const NARROW_FOLDERS = "Narrow the folders";
export const NO_FOLDERS = "No folder matches.";
export const NARROW_PROJECTS = "Narrow the projects";
export const NO_PROJECTS = "No project matches.";
export const IN_NO_PROJECT = "No project holds a folder these sessions ran in.";
export const PROJECTS_UNREAD = "Moxi couldn't read the projects";

/** Which filter a menu is of. */
export type FilterKey = "folder" | "project" | "harness" | "when";

/** One filter of the line: its label, the value it is set to in words, and whether it is
 * set (a set filter is drawn in the text colour). */
export interface FilterView {
  key: FilterKey;
  label: string;
  value: string;
  set: boolean;
}

/** The filter line: the three filters in order, and `Clear` when one is set. */
export interface FilterLine {
  filters: FilterView[];
  clear: string | null;
}

const isDay = (day: string | null): day is string => day !== null && /^\d{4}-\d{2}-\d{2}$/.test(day);

/** The `When` filter with a range's unusable ends dropped; a range with neither end is
 * any time. */
export function whenOf(when: When): When {
  if (when.kind !== "range") return when;
  const from = isDay(when.from) ? when.from : null;
  const to = isDay(when.to) ? when.to : null;
  return from === null && to === null ? { kind: "any" } : { kind: "range", from, to };
}

/** The `When` filter in words, as the filter line shows its value. */
export function whenWords(when: When, today: string, times: Times): string {
  const set = whenOf(when);
  if (set.kind === "today") return "today";
  if (set.kind === "last") return `last ${fmtCount(set.days)} days`;
  if (set.kind === "range") {
    if (set.from !== null && set.to !== null) {
      const [from, to] = [dateWords(set.from, today, times), dateWords(set.to, today, times)];
      return set.from === set.to ? from : `${from} to ${to}`;
    }
    return set.from !== null ? `from ${dateWords(set.from, today, times)}` : `up to ${dateWords(set.to as string, today, times)}`;
  }
  return "any time";
}

/**
 * The filter line for the filters as the person left them: `Folder all · Harness all ·
 * When any time`, each with its value once set, and `Clear` when any is. With projects
 * installed (`projects`) `Project` stands in `Folder`'s place. Null while the list has
 * counted no session: there is nothing to narrow.
 */
export function filterLine(state: ListState, filters: Filters, { times, projects = false }: { times: Times; projects?: boolean })
  : FilterLine | null {
  if (state.all === 0) return null;
  const folder = filters.folder !== null && filters.folder !== "" ? filters.folder : null;
  const project = projectOf(filters);
  const harness = filters.harness !== null && filters.harness !== "" ? filters.harness : null;
  const when = whenOf(filters.when);
  const first: FilterView = projects
    ? { key: "project", label: "Project", value: project ?? "all", set: project !== null }
    : { key: "folder", label: "Folder", value: folder !== null ? lastSegment(folder) : "all", set: folder !== null };
  return {
    filters: [
      first,
      { key: "harness", label: "Harness", value: harness !== null ? harnessWords(harness) : "all", set: harness !== null },
      { key: "when", label: "When", value: whenWords(when, state.today, times), set: when.kind !== "any" },
    ],
    clear: folder !== null || project !== null || harness !== null || when.kind !== "any" ? CLEAR : null,
  };
}

/** One choice of a filter's menu. */
export interface MenuItem<V> {
  value: V;
  label: string;
  /** Dim words after the label. */
  dim: string | null;
  /** Dim words at the right end: a count, or when the newest session changed. */
  tail: string | null;
  checked: boolean;
}

/** The Harness menu: `All harnesses`, then each harness that has sessions under the
 * other filters, with how many. The harness the filter is set to is listed even when it
 * has none now, so it can be seen and unset. */
export function harnessMenu(state: ListState, filters: Filters): MenuItem<string | null>[] {
  const set = filters.harness !== null && filters.harness !== "" ? filters.harness : null;
  const rows = state.harnesses.filter((row) => row.count > 0 || row.harness === set);
  const listed = set === null || rows.some((row) => row.harness === set) ? rows : [...rows, { harness: set, count: 0 }];
  return [
    { value: null, label: "All harnesses", dim: null, tail: null, checked: set === null },
    ...listed.map((row) => ({ value: row.harness, label: harnessWords(row.harness), dim: null,
                              tail: row.count > 0 ? fmtCount(row.count) : null, checked: row.harness === set })),
  ];
}

/** The When menu's choices; a range is typed into the two fields under them. */
export function whenMenu(filters: Filters): MenuItem<When>[] {
  const when = whenOf(filters.when);
  const last = (days: number): MenuItem<When> => ({
    value: { kind: "last", days }, label: `Last ${days} days`, dim: null, tail: null,
    checked: when.kind === "last" && when.days === days,
  });
  return [
    { value: { kind: "any" }, label: "Any time", dim: null, tail: null, checked: when.kind === "any" },
    { value: { kind: "today" }, label: "Today", dim: null, tail: null, checked: when.kind === "today" },
    last(7),
    last(30),
  ];
}

/** The Folder menu: `All folders`, then the folders the listed sessions ran in. */
export interface FolderMenu {
  all: MenuItem<null>;
  items: MenuItem<string>[];
  /** A dim line under them: no folder matches the narrowing text, or how many folders
   * the answer left off. */
  line: string | null;
}

/**
 * The Folder menu from `/api/folders`' answer, narrowed to the folders whose path holds
 * `narrow` (without regard to case). A folder is its last segment, the path before it in
 * dim (with `~` for the part that is `home`), and when its newest session changed: the
 * time today, else the date.
 */
export function folderMenu(answer: FoldersAnswer | null, filters: Filters, narrow: string, today: string,
                           times: Times, home: string | null = null): FolderMenu {
  const set = filters.folder !== null && filters.folder !== "" ? filters.folder : null;
  const text = narrow.trim().toLowerCase();
  // The text narrows by the path as it is and as it is drawn, so `~/code` finds a folder too.
  const folders = (answer?.folders ?? []).filter((row) => text === "" || row.folder.toLowerCase().includes(text)
                                                 || folderWords(row.folder, home).toLowerCase().includes(text));
  const items = folders.map((row): MenuItem<string> => {
    const name = lastSegment(row.folder);
    const cut = row.folder.replace(/\/+$/, "");
    const parent = cut.endsWith(name) ? cut.slice(0, cut.length - name.length) : "";
    const day = typeof row.changed === "number" ? times.day(row.changed) : null;
    return {
      value: row.folder,
      label: name,
      dim: parent !== "" && parent !== "/" ? folderWords(parent.replace(/\/+$/, ""), home) : null,
      tail: day === null ? null : day === today ? times.clock(row.changed as number) : dateWords(day, today, times),
      checked: row.folder === set,
    };
  });
  const more = answer?.more ?? 0;
  const line = answer !== null && items.length === 0 ? NO_FOLDERS
    : more > 0 ? `${count(more, "more folder", "more folders")} not listed; narrow the list with the other filters` : null;
  return { all: { value: null, label: "All folders", dim: null, tail: null, checked: set === null }, items, line };
}

/** The Project menu: `All projects`, then the projects the listed sessions ran in. */
export interface ProjectMenu {
  all: MenuItem<null>;
  items: MenuItem<string>[];
  /** A dim line under them: why no project is listed. */
  line: string | null;
}

/**
 * The Project menu from `/api/folders`' answer: each project that holds a folder the
 * sessions under the other filters ran in, by its key, and when its newest session
 * changed (the time today, else the date), narrowed to the keys that hold `narrow`
 * (without regard to case). With no project in the answer, the line says why: none
 * matches the narrowing text, none holds those folders, or projects did not answer (its
 * own sentence).
 */
export function projectMenu(answer: FoldersAnswer | null, filters: Filters, narrow: string, today: string,
                            times: Times): ProjectMenu {
  const set = projectOf(filters);
  const text = narrow.trim().toLowerCase();
  const held = answer?.projects ?? [];
  const items = held.filter((row) => text === "" || row.key.toLowerCase().includes(text)).map((row): MenuItem<string> => {
    const day = typeof row.changed === "number" ? times.day(row.changed) : null;
    return {
      value: row.key,
      label: row.key,
      dim: null,
      tail: day === null ? null : day === today ? times.clock(row.changed as number) : dateWords(day, today, times),
      checked: row.key === set,
    };
  });
  let line: string | null = null;
  if (answer !== null && answer.projects === null) {
    line = answer.projects_detail !== null ? `${PROJECTS_UNREAD}: ${answer.projects_detail}` : `${PROJECTS_UNREAD}.`;
  } else if (answer !== null && items.length === 0) {
    line = held.length > 0 ? NO_PROJECTS : IN_NO_PROJECT;
  }
  return { all: { value: null, label: "All projects", dim: null, tail: null, checked: set === null }, items, line };
}

// -- reading and failing --------------------------------------------------------------------

/** A line the list shows about its own reading, and whether it is a problem (drawn in
 * the text colour) or only says the list is on its way (dim). */
export interface StatusLine {
  state: "waiting" | "gone" | "refused" | "failed";
  line: string;
}

/**
 * What the list says about a read of `what` (the list itself, more of it, or the folders
 * for the menu): nothing once the read gave a value and no later one failed; that it is
 * reading, before the first answer; else why there is no answer. A list read before a
 * failure stays drawn under the line.
 */
export function statusLine(feed: FeedState<unknown>,
                           what: "the list" | "more of the list" | "the folders" | "the projects" = "the list"): StatusLine | null {
  if (feed.gone) return { state: "gone", line: GONE };
  if (feed.refused !== null) return { state: "refused", line: `Moxi couldn't read ${what}: ${feed.refused}` };
  if (feed.failure !== null) return { state: "failed", line: `Moxi couldn't read ${what}: ${feed.failure.why}` };
  if (feed.loading && feed.value === null) return { state: "waiting", line: WAITING };
  return null;
}
