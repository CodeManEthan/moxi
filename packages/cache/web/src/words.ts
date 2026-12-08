// The page's words for a time, a span, a lifetime and a session's name, with no DOM. A
// time is worded by ui's shared formatter, in the shown zone and clock, against `today`,
// the page server's date in that zone, which every answer the page words a time from
// carries: the same date is the time alone, the day before or after is `yesterday` or
// `tomorrow`, a day within six either side is its weekday, and any other is its date. The
// formatter is passed in, so the Node tests read the same words in any zone and locale.

import type { Times } from "/m/ui/client.js";

/** A day as milliseconds at its UTC midnight; NaN when it is not `YYYY-MM-DD`. */
function stamp(day: string): number {
  return /^\d{4}-\d{2}-\d{2}$/.test(day) ? Date.parse(`${day}T00:00:00Z`) : NaN;
}

/** Whether `day` is a day as the page's answers write one, `YYYY-MM-DD`. */
export function isDay(day: unknown): day is string {
  return typeof day === "string" && !Number.isNaN(stamp(day));
}

/** The later of two days, either of which may be missing: the newest `today` held. */
export function newestDay(...days: (string | null | undefined)[]): string | null {
  let newest: string | null = null;
  for (const day of days) if (isDay(day) && (newest === null || day > newest)) newest = day;
  return newest;
}

/** A moment the formatter reads as inside `day` in its zone, or null when `day` is not a
 * day. Noon UTC is the next day in a zone at UTC+13 or +14, so the search steps out from
 * it an hour at a time. */
function inDay(day: string, times: Times): number | null {
  const noon = stamp(day) / 1000 + 12 * 3600;
  if (!Number.isFinite(noon)) return null;
  for (let hours = 0; hours <= 26; hours += 1) {
    for (const at of hours === 0 ? [noon] : [noon - hours * 3600, noon + hours * 3600]) {
      if (times.day(at) === day) return at;
    }
  }
  return null;
}

/**
 * A moment in words: `21:34` on `today`'s date, else `tomorrow 00:10`, `Wed 23:58`,
 * `Nov 3 08:52`, or in another year `2025-11-03 08:52`. With `named`, a moment on today's date reads `today 11:00`, as a
 * session's name carries it. With `exact`, the time is to the second. With no `today`
 * held the time stands alone, since no day can be said.
 */
export function whenWord(at: number, today: string | null, times: Times,
                         { named = false, exact = false }: { named?: boolean; exact?: boolean } = {}): string {
  const now = today === null ? null : inDay(today, times);
  if (now === null) return times.clock(at, { showSeconds: exact });
  return times.near(at, { now, showSeconds: exact, sayToday: named, words: true });
}

const unit = (n: number, one: string): string => `${n} ${n === 1 ? one : `${one}s`}`;

/**
 * A length of time in whole units, by the chip's steps: seconds under a minute
 * (`45 seconds`), minutes under an hour, hours and minutes under a day (`1 hour 4
 * minutes`, and `2 hours` with no minutes over), then days. One of a unit is singular.
 * The seconds are rounded down; a caller that counts time left rounds up first.
 */
export function spanWords(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  if (total < 60) return unit(total, "second");
  if (total < 3600) return unit(Math.floor(total / 60), "minute");
  if (total < 86400) {
    const minutes = Math.floor((total % 3600) / 60);
    const hours = unit(Math.floor(total / 3600), "hour");
    return minutes ? `${hours} ${unit(minutes, "minute")}` : hours;
  }
  return unit(Math.floor(total / 86400), "day");
}

const AFTER = "after the last request";

/**
 * A clock's lifetime in words, from its `ttl`: 3600 is `one hour after the last
 * request`, 300 `five minutes …`, 60 `one minute …`, any other whole number of minutes
 * `N minutes …`, and any other value `N seconds …`. The record does not say why a
 * lifetime is what it is, so no cause is worded.
 */
export function lifetimeWords(ttl: number): string {
  if (ttl === 3600) return `one hour ${AFTER}`;
  if (ttl === 300) return `five minutes ${AFTER}`;
  if (ttl === 60) return `one minute ${AFTER}`;
  if (ttl > 0 && Number.isInteger(ttl / 60)) return `${ttl / 60} minutes ${AFTER}`;
  return `${ttl} ${ttl === 1 ? "second" : "seconds"} ${AFTER}`;
}

// --- names --------------------------------------------------------------------------------

/** Names supplied by the page data; before that arrives, a harness keeps its raw name. */
let HARNESS_WORDS: Record<string, string> = {};

export function setHarnessWords(value: unknown): void {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return;
  const rows = Object.entries(value).filter((row): row is [string, string] => typeof row[1] === "string");
  HARNESS_WORDS = Object.fromEntries(rows);
}

export function harnessWords(harness: string): string {
  return Object.hasOwn(HARNESS_WORDS, harness) ? HARNESS_WORDS[harness] : harness;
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

/** What a session is named from: the record's harness and what the names read gave. */
export interface Naming {
  harness: string;
  name: string | null;
  folder: string | null;
  started: number | null;
}

/** A row's first line: its name, and the dim `where` after it. */
export interface SessionName {
  name: string;
  /** The folder's last segment beside a typed name; null otherwise. */
  where: string | null;
}

/**
 * A session's name, by the Sessions page's rule. With a typed name: the name, and the
 * folder's last segment as `where`. Without one: `<folder's last segment> · started
 * <day> <time>`; with no start, the folder's last segment alone; with no folder,
 * `<harness> session` in its place. Never the id. Today's own start reads `today 11:00`.
 */
export function sessionName(ref: Naming, today: string | null, times: Times): SessionName {
  const folder = typeof ref.folder === "string" && ref.folder.trim() !== "" ? lastSegment(ref.folder.trim()) : null;
  const typed = typeof ref.name === "string" ? ref.name.replace(/\s+/g, " ").trim() : "";
  if (typed !== "") return { name: typed, where: folder };
  const what = folder ?? `${harnessWords(ref.harness)} session`;
  if (typeof ref.started !== "number" || !Number.isFinite(ref.started)) return { name: what, where: null };
  return { name: `${what} · started ${whenWord(ref.started, today, times, { named: true })}`, where: null };
}
