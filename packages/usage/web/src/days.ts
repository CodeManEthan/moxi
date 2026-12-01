// The page's words for a day and a time. A day is worded against `today`, the page
// server's own date, which every answer the page words a time from carries: the same
// date is the time alone, the day before or after is `yesterday` or `tomorrow`, a day
// within six either side is its weekday, and any other is its date. No DOM here; the
// clock is passed in, so the Node tests read the same words in any zone and locale.

/** How the page reads a moment (epoch seconds): its time of day as shown, and its day. */
export interface Clock {
  /** The hour and minute, as ui shows a time. */
  time(at: number): string;
  /** The day, `YYYY-MM-DD`. */
  day(at: number): string;
}

const pad = (n: number): string => String(n).padStart(2, "0");

/** This browser's zone and its own way of writing a time. */
export const LOCAL: Clock = {
  time: (at) => new Date(at * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
  day: (at) => {
    const d = new Date(at * 1000);
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  },
};

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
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

/** A date alone: `Oct 10`. */
export function dateWord(day: string): string {
  const at = stamp(day);
  if (Number.isNaN(at)) return day;
  const d = new Date(at);
  return `${MONTHS[d.getUTCMonth()]} ${d.getUTCDate()}`;
}

/** A month (`YYYY-MM`) alone: `Oct 2026`. */
export function monthWord(month: string): string {
  const found = /^(\d{4})-(\d{2})$/.exec(month);
  const name = found === null ? undefined : MONTHS[Number(found[2]) - 1];
  return found === null || name === undefined ? month : `${name} ${found[1]}`;
}

/** A day's weekday: `Wed`; the day as given when it is not a day. */
export function weekday(day: string): string {
  const at = stamp(day);
  return Number.isNaN(at) ? day : WEEKDAYS[new Date(at).getUTCDay()];
}

/** A day against `today`: `today`, `yesterday`, `tomorrow`, the weekday within six days
 * either side (`Wed`), else the date (`Nov 3`). */
export function dayWord(day: string, today: string): string {
  const off = daysFrom(today, day);
  if (Number.isNaN(off)) return dateWord(day);
  if (off === 0) return "today";
  if (off === -1) return "yesterday";
  if (off === 1) return "tomorrow";
  if (Math.abs(off) <= 6) return weekday(day);
  return dateWord(day);
}

/** A moment's day as its words carry it: null on `today`'s date, where the time stands
 * alone, and when no `today` is held; `dayWord` otherwise. */
export function dayPart(at: number, today: string | null, clock: Clock = LOCAL): string | null {
  if (today === null) return null;
  const day = clock.day(at);
  return day === today ? null : dayWord(day, today);
}

/**
 * A moment in words: `21:34` on `today`'s date, else `tomorrow 17:51`, `Wed 23:58`,
 * `Nov 3 08:52`. With `named`, a moment on today's date reads `today 11:00`: for a line
 * or list where another day's time stands beside it. With no `today` held the time
 * stands alone, since no day can be said.
 */
export function whenWord(at: number, today: string | null, clock: Clock = LOCAL, named = false): string {
  const time = clock.time(at);
  if (today === null) return time;
  const part = dayPart(at, today, clock) ?? (named ? "today" : null);
  return part === null ? time : `${part} ${time}`;
}

/**
 * A session's start as the Sessions page words it, so both pages name a session alike:
 * `today 08:52`, `yesterday 22:50`, else the date (`Nov 3 08:52`), with its year when
 * that is not `today`'s (`Dec 30, 2025 23:10`). With no `today` held the time stands alone.
 */
export function startWord(at: number, today: string | null, clock: Clock = LOCAL): string {
  const time = clock.time(at);
  if (today === null) return time;
  const day = clock.day(at);
  const off = daysFrom(today, day);
  if (off === 0) return `today ${time}`;
  if (off === -1) return `yesterday ${time}`;
  const date = dateWord(day);
  return `${day.slice(0, 4) === today.slice(0, 4) ? date : `${date}, ${day.slice(0, 4)}`} ${time}`;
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
export function atWords(at: number, today: string | null, clock: Clock = LOCAL): string {
  const day = dayPart(at, today, clock);
  return `${day === null ? "" : `${day} `}at ${clock.time(at)}`;
}
