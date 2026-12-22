// The page's words for a day and a time. A day is worded against `today`, the page
// server's own date, which every answer the page words a time from carries: the same
// date is the time alone, the day before or after is `yesterday` or `tomorrow`, a day
// within six either side is its weekday, and any other is its date. No DOM here; the
// shared `Times` is passed in, so the Node tests read the same words in any zone and
// clock.

import type { Times } from "/m/ui/client.js";

/** How the page reads a moment: ui's shared `Times`, in the shown zone and clock. */
export type Clock = Times;

const DAY_MS = 86_400_000;

/** A day as milliseconds at its UTC midnight; NaN when it is not `YYYY-MM-DD`. */
function stamp(day: string): number {
  return /^\d{4}-\d{2}-\d{2}$/.test(day) ? Date.parse(`${day}T00:00:00Z`) : NaN;
}

/** An ISO 8601 time as epoch seconds, or null. */
export function seconds(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const ms = Date.parse(iso);
  return Number.isFinite(ms) ? ms / 1000 : null;
}

/** Whether `day` is a day as the page's answers write one, `YYYY-MM-DD`. */
export function isDay(day: unknown): day is string {
  return typeof day === "string" && !Number.isNaN(stamp(day));
}

/** `day` moved by `n` days; null when `day` is not a day, since no day can be said. */
export function addDays(day: string, n: number): string | null {
  const at = stamp(day) + n * DAY_MS;
  return Number.isNaN(at) ? null : new Date(at).toISOString().slice(0, 10); // noqa: MX7 -- day-key arithmetic
}

/** How many days `day` is after `from`; negative when it is before. */
export function daysFrom(from: string, day: string): number {
  return Math.round((stamp(day) - stamp(from)) / DAY_MS);
}

/** Every day from `since` to `until`, both included, oldest first; none when either is
 * not a day. */
export function daysOf(since: string, until: string): string[] {
  const count = daysFrom(since, until) + 1;
  if (Number.isNaN(count)) return [];
  return Array.from({ length: Math.max(0, count) }, (_, i) => addDays(since, i))
    .filter((day): day is string => day !== null);
}

/** `day`'s noon in the shown zone, epoch seconds: a moment inside the day there, for a
 * formatter's `now` and for the day a period holds. Found by stepping from the day's UTC
 * noon an hour at a time until the formatter names the day, then moving to 12:00 by the
 * time it reads. NaN when `day` is not a day. */
export function noonIn(day: string, clock: Clock): number {
  if (!isDay(day)) return NaN;
  let at = Date.parse(`${day}T12:00:00Z`) / 1000;
  for (let i = 0; i < 30 && clock.day(at) < day; i++) at += 3600;
  for (let i = 0; i < 30 && clock.day(at) > day; i++) at -= 3600;
  const [hours, minutes] = clock.parseTimeOfDay(clock.clock(at)).split(":").map(Number);
  return at - (hours * 60 + minutes - 12 * 60) * 60;
}

/** A date alone: `Oct 10` this year, `2025-10-10` another. */
export function dateWord(day: string, clock: Clock): string {
  return clock.date(day);
}

/** A month's name (`YYYY-MM`), as the formatter's date names it: `Oct`; empty when it
 * is not a month. */
export function monthName(month: string, clock: Clock): string {
  const found = /^(\d{4})-(\d{2})$/.exec(month);
  if (found === null || Number(found[2]) < 1 || Number(found[2]) > 12) return "";
  return clock.date(`${month}-15`, { now: `${month}-15T12:00:00Z` }).split(" ")[0] ?? "";
}

/** A month (`YYYY-MM`) alone: `Oct 2026`. */
export function monthWord(month: string, clock: Clock): string {
  const name = monthName(month, clock);
  return name === "" ? month : `${name} ${month.slice(0, 4)}`;
}

/** A day's weekday: `Wed`; the day as given when it is not a day. */
export function weekday(day: string, clock: Clock): string {
  if (!isDay(day)) return day;
  const before = addDays(day, -2);
  return before === null ? day : clock.date(day, { now: noonIn(before, clock), words: true });
}

/** A day against `today`: `today`, `yesterday`, `tomorrow`, the weekday within six days
 * either side (`Wed`), else the date (`Nov 3`). */
export function dayWord(day: string, today: string, clock: Clock): string {
  if (!isDay(day) || !isDay(today)) return dateWord(day, clock);
  return clock.date(day, { now: noonIn(today, clock), words: true });
}

/** A moment's day as its words carry it: null on `today`'s date, where the time stands
 * alone, and when no `today` is held; `dayWord` otherwise. */
export function dayPart(at: number, today: string | null, clock: Clock): string | null {
  if (today === null) return null;
  const day = clock.day(at);
  return day === today ? null : dayWord(day, today, clock);
}

/**
 * A moment in words: `21:34` on `today`'s date, else `tomorrow 17:51`, `Wed 23:58`,
 * `Nov 3 08:52`. With `named`, a moment on today's date reads `today 11:00`: for a line
 * or list where another day's time stands beside it. With no `today` held the time
 * stands alone, since no day can be said.
 */
export function whenWord(at: number, today: string | null, clock: Clock, named = false): string {
  if (today === null) return clock.clock(at);
  return clock.near(at, { now: noonIn(today, clock), words: true, sayToday: named });
}

/**
 * A session's start as the Sessions page words it, so both pages name a session alike:
 * `today 08:52`, `yesterday 22:50`, else its day in words with the date. With no
 * `today` held the time stands alone.
 */
export function startWord(at: number, today: string | null, clock: Clock): string {
  if (today === null) return clock.clock(at);
  return clock.near(at, { now: noonIn(today, clock), words: true, sayToday: true });
}

/** A span of time, short and never more than it is: `16 h 51 m`, `40 m`, `2 d 3 h`,
 * `under a minute` below one. */
export function spanShort(secs: number): string {
  const minutes = Math.floor(Math.max(0, secs) / 60);
  if (minutes < 1) return "under a minute";
  if (minutes < 60) return `${minutes} m`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return minutes % 60 ? `${hours} h ${minutes % 60} m` : `${hours} h`;
  const days = Math.floor(hours / 24);
  return hours % 24 ? `${days} d ${hours % 24} h` : `${days} d`;
}

/** A moment with its day as a sentence says it: `at 6:20 PM` on `today`'s date, else
 * `tomorrow at 6:20 PM`, `Wed at 6:20 PM`. */
export function atWords(at: number, today: string | null, clock: Clock): string {
  const day = dayPart(at, today, clock);
  return `${day === null ? "" : `${day} `}at ${clock.clock(at)}`;
}
