// Every time a page shows a person: the forms of the core's `moxi.times`, built the same
// way from the same table of cases (the core's tests/time_cases.json).
//
// The zone and clock are the core settings `time.zone` and `time.clock`, which the shell
// writes on its document's root as `data-time-zone` and `data-clock` each time it is
// served. `times` reads them at each call; `timesFor({zone, clock})` is the same forms for
// a zone and clock given, for a model's test. With neither given (a page before sign-in,
// the offline page before the worker noted them) a time is shown in the browser's own
// zone and hour cycle, and a zone the browser's `Intl` doesn't know falls back to the
// browser's own zone: a time is always shown.
//
// Each form is built from one set of fields (year, month, day, weekday, hour, minute,
// second) in the zone, read through `Intl.DateTimeFormat("en-US", {hourCycle: "h23"})`,
// with English month and weekday names and ISO dates in both clocks. "Today", "the next
// six days" and "this year" are judged in the zone. `at` is epoch seconds or ISO 8601
// text with a zone in the one shape `moxi.times` reads too; other text, and a moment
// outside the years 0001 to 9999 in the zone, comes back as given, so a caller keeps its
// own word for no time.
//
// The module touches no DOM when it loads, so a Node test imports it by its path.

import type { TimeAt, TimeSettings, Times, TimeSpan } from "./client.ts";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const TWELVE = "12-hour";
const TWENTY_FOUR = "24-hour";
/** How many days either side of today `near` (after it) and `words` (both ways) name a
 * day by its weekday. */
const WEEK_DAYS = 6;
const DAY_MS = 86_400_000;

/** One moment's fields in a zone: month 1 to 12, weekday 0 (Monday) to 6. */
interface Fields {
  year: number;
  month: number;
  day: number;
  weekday: number;
  hour: number;
  minute: number;
  second: number;
}

// --- the settings as a document carries them ----------------------------------------------

const ZONE_NAME = /^[A-Za-z0-9_+/-]{1,64}$/;

/** `value` when it reads as a zone a root may carry (at most 64 characters of
 * `[A-Za-z0-9_+/-]`), else null. */
export function checkedZone(value: unknown): string | null {
  return typeof value === "string" && ZONE_NAME.test(value) ? value : null;
}

/** `value` when it is `12-hour` or `24-hour`, else null. */
export function checkedClock(value: unknown): string | null {
  return value === TWELVE || value === TWENTY_FOUR ? value : null;
}

// --- the zone's fields -----------------------------------------------------------------

const formats = new Map<string, Intl.DateTimeFormat>();

/** The browser's own zone, by `Intl`'s resolved options. */
function browserZone(): string {
  return new Intl.DateTimeFormat().resolvedOptions().timeZone;
}

/** The browser's own clock, by its locale's hour cycle. */
function browserClock(): string {
  const cycle = new Intl.DateTimeFormat(undefined, { hour: "numeric" }).resolvedOptions().hourCycle;
  return cycle === "h11" || cycle === "h12" ? TWELVE : TWENTY_FOUR;
}

/** The fields' format for `zone`, kept per zone; `RangeError` for a zone `Intl` doesn't
 * know. */
function formatFor(zone: string): Intl.DateTimeFormat {
  let found = formats.get(zone);
  if (found === undefined) {
    found = new Intl.DateTimeFormat("en-US", {
      timeZone: zone, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric",
      weekday: "short", hour: "numeric", minute: "numeric", second: "numeric",
    });
    formats.set(zone, found);
  }
  return found;
}

/** `zone` when the browser's `Intl` knows it, else the browser's own. */
function knownZone(zone: string | null | undefined): string {
  if (typeof zone !== "string" || zone === "") return browserZone();
  try {
    formatFor(zone);
    return zone;
  } catch (err) {
    if (err instanceof RangeError) return browserZone();
    throw err;
  }
}

/** Epoch seconds' fields in `zone`, or null for a moment `Date` can't hold or one whose
 * year there is not a `YYYY` one (`Intl` gives 1 BC as year 1, so the fields' wall time is
 * held to within a day of the moment). */
function fieldsIn(zone: string, seconds: number): Fields | null {
  const when = new Date(Math.floor(seconds * 1000));
  if (Number.isNaN(when.getTime())) return null;
  const parts: Record<string, string> = {};
  for (const part of formatFor(zone).formatToParts(when)) parts[part.type] = part.value;
  const f = {
    year: Number(parts.year),
    month: Number(parts.month),
    day: Number(parts.day),
    weekday: WEEKDAYS.indexOf(parts.weekday),
    hour: Number(parts.hour) % 24,
    minute: Number(parts.minute),
    second: Number(parts.second),
  };
  const wall = ordinal(f.year, f.month, f.day) * 86_400 + f.hour * 3600 + f.minute * 60 + f.second;
  if (f.year < 1 || f.year > 9999 || Math.abs(wall - when.getTime() / 1000) >= 86_400) return null;
  return f;
}

// --- reading `at` ----------------------------------------------------------------------

/** The one shape `at` takes as text, in both formatters (`moxi.times` holds the same
 * pattern): ISO 8601 with a zone, its date, `T` or a space, hours and minutes, seconds with
 * a fraction if any, and `Z` or an offset. Any other text comes back as given. */
const ISO = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:[.,](\d+))?)?(Z|[+-]\d{2}(?::?\d{2}(?::?\d{2}(?:\.\d+)?)?)?)$/;

/** `at` as epoch seconds, or null when it is neither a finite number nor ISO 8601 text
 * with a zone in `ISO`'s shape, naming a real day of a year 0001 to 9999 and a real time of
 * day (`00:00` to `23:59:59`), with an offset under a day. */
function epoch(at: unknown): number | null {
  if (typeof at === "number") return Number.isFinite(at) ? at : null;
  if (typeof at !== "string") return null;
  const found = ISO.exec(at.trim());
  if (found === null) return null;
  const [, year, month, day, hour, minute, second, fraction, zone] = found;
  if (Number(year) < 1 || !validDay(Number(year), Number(month), Number(day)) || Number(hour) > 23
      || Number(minute) > 59 || Number(second ?? 0) > 59) {
    return null;
  }
  let offsetS = 0;
  if (zone !== "Z") {
    const digits = zone.slice(1).replaceAll(":", "");
    const minutes = Number(digits.slice(2, 4) || 0);
    const rest = Number(digits.slice(4) || 0);
    if (minutes > 59 || rest >= 60) return null;
    offsetS = Number(digits.slice(0, 2)) * 3600 + minutes * 60 + rest;
    if (offsetS >= 86_400) return null;
    if (zone[0] === "-") offsetS = -offsetS;
  }
  const wall = ordinal(Number(year), Number(month), Number(day)) * 86_400 + Number(hour) * 3600
    + Number(minute) * 60 + Number(second ?? 0);
  return wall + Number(`0.${fraction ?? "0"}`) - offsetS;
}

/** Days from 1970-01-01 to a date. */
function ordinal(year: number, month: number, day: number): number {
  const when = new Date(0);
  when.setUTCFullYear(year, month - 1, day);
  return Math.round(when.getTime() / DAY_MS);
}

function validDay(year: number, month: number, day: number): boolean {
  if (month < 1 || month > 12 || day < 1) return false;
  return day <= ordinal(year + (month === 12 ? 1 : 0), month % 12 + 1, 1) - ordinal(year, month, 1);
}

/** A `YYYY-MM-DD` day's year, month and day, or null. */
function dayParts(text: unknown): [number, number, number] | null {
  if (typeof text !== "string") return null;
  const found = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text);
  if (found === null) return null;
  const parts: [number, number, number] = [Number(found[1]), Number(found[2]), Number(found[3])];
  return validDay(...parts) ? parts : null;
}

// --- the forms -------------------------------------------------------------------------

function pad(value: number, width = 2): string {
  return String(value).padStart(width, "0");
}

function clockText(f: Fields, clock: string, showSeconds: boolean): string {
  const tail = showSeconds ? `:${pad(f.second)}` : "";
  if (clock === TWELVE) return `${f.hour % 12 || 12}:${pad(f.minute)}${tail} ${f.hour < 12 ? "AM" : "PM"}`;
  return `${pad(f.hour)}:${pad(f.minute)}${tail}`;
}

function isoDay(year: number, month: number, day: number): string {
  return `${pad(year, 4)}-${pad(month)}-${pad(day)}`;
}

/** `words`' word for a day `ahead` days after today (before it when negative), or null
 * beyond six days either side. */
function dayWord(ahead: number, weekday: number): string | null {
  if (ahead === -1) return "yesterday";
  if (ahead === 1) return "tomorrow";
  if (Math.abs(ahead) <= WEEK_DAYS) return WEEKDAYS[weekday];
  return null;
}

const HHMM = /^\s*(\d{1,2}):(\d{2})\s*$/;
const CLOCK = /^\s*(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\s*([ap]m))?\s*$/i;

/** A clock text in either clock as `HH:MM`. Throws `RangeError`. */
function parseClock(text: unknown): string {
  const found = typeof text === "string" ? CLOCK.exec(text) : null;
  if (found === null) {
    throw new RangeError(`${JSON.stringify(text)} is not a time of day; give one such as 5:30 PM or 17:30`);
  }
  let hour = Number(found[1]);
  const minute = Number(found[2]);
  if (found[4] !== undefined) {
    if (hour < 1 || hour > 12) throw new RangeError(`${JSON.stringify(text)}: a 12-hour time's hour is 1 to 12`);
    hour = hour % 12 + (found[4].toLowerCase() === "pm" ? 12 : 0);
  }
  if (hour > 23 || minute > 59 || (found[3] !== undefined && Number(found[3]) > 59)) {
    throw new RangeError(`${JSON.stringify(text)} is not a time of day`);
  }
  if (found[3] !== undefined) {
    throw new RangeError(`${JSON.stringify(text)} has seconds; give a time of day such as 5:30 PM or 17:30`);
  }
  return `${pad(hour)}:${pad(minute)}`;
}

/** The forms in a zone and clock given; a zone `Intl` doesn't know, or none, is the
 * browser's own, and a clock that is neither `12-hour` nor `24-hour` the browser's. */
export function timesFor(settings: TimeSettings = {}): Times {
  const zone = knownZone(settings.zone);
  const clock = settings.clock === TWELVE || settings.clock === TWENTY_FOUR ? settings.clock : browserClock();
  const fieldsAt = (at: unknown): Fields | null => {
    const seconds = epoch(at);
    return seconds === null ? null : fieldsIn(zone, seconds);
  };
  const nowFields = (now: TimeAt | undefined): Fields => {
    return (now === undefined ? null : fieldsAt(now)) ?? (fieldsIn(zone, Date.now() / 1000) as Fields);
  };
  return {
    clock(at, options = {}) {
      const f = fieldsAt(at);
      return f === null ? String(at) : clockText(f, clock, options.showSeconds === true);
    },
    near(at, options = {}) {
      const f = fieldsAt(at);
      if (f === null) return String(at);
      const now = nowFields(options.now);
      const text = clockText(f, clock, options.showSeconds === true);
      const ahead = ordinal(f.year, f.month, f.day) - ordinal(now.year, now.month, now.day);
      if (ahead === 0) return options.sayToday === true ? `today ${text}` : text;
      const word = options.words === true ? dayWord(ahead, f.weekday) : null;
      if (word !== null) return `${word} ${text}`;
      if (ahead >= 1 && ahead <= WEEK_DAYS) return `${WEEKDAYS[f.weekday]} ${MONTHS[f.month - 1]} ${f.day} ${text}`;
      if (f.year === now.year) return `${MONTHS[f.month - 1]} ${f.day} ${text}`;
      return `${isoDay(f.year, f.month, f.day)} ${text}`;
    },
    moment(at, options = {}) {
      const f = fieldsAt(at);
      return f === null ? String(at) : `${isoDay(f.year, f.month, f.day)} ${clockText(f, clock, options.showSeconds === true)}`;
    },
    day(at) {
      const f = fieldsAt(at);
      return f === null ? String(at) : isoDay(f.year, f.month, f.day);
    },
    date(at, options = {}) {
      let parts = dayParts(at);
      if (parts === null) {
        const f = fieldsAt(at);
        if (f === null) return String(at);
        parts = [f.year, f.month, f.day];
      }
      const now = nowFields(options.now);
      if (options.words === true) {
        const day = ordinal(...parts);
        const ahead = day - ordinal(now.year, now.month, now.day);
        const word = ahead === 0 ? "today" : dayWord(ahead, ((day + 3) % 7 + 7) % 7);
        if (word !== null) return word;
      }
      if (parts[0] === now.year) return `${MONTHS[parts[1] - 1]} ${parts[2]}`;
      return isoDay(...parts);
    },
    timeOfDay(text) {
      const found = typeof text === "string" ? HHMM.exec(text) : null;
      if (found === null || Number(found[1]) > 23 || Number(found[2]) > 59) return String(text);
      const f: Fields = { year: 0, month: 0, day: 0, weekday: 0, hour: Number(found[1]), minute: Number(found[2]), second: 0 };
      return clockText(f, clock, false);
    },
    parseTimeOfDay(text) {
      return parseClock(text);
    },
  };
}

/** The root's settings: the `data-time-zone` and `data-clock` the shell wrote, or none
 * outside a document. */
function rootSettings(): TimeSettings {
  const root = (globalThis as { document?: Document }).document?.documentElement;
  return { zone: root?.dataset.timeZone ?? null, clock: root?.dataset.clock ?? null };
}

/** The forms in the zone and clock on the document's root, read at each call. */
export const times: Times = {
  clock: (at, options) => timesFor(rootSettings()).clock(at, options),
  near: (at, options) => timesFor(rootSettings()).near(at, options),
  moment: (at, options) => timesFor(rootSettings()).moment(at, options),
  day: (at) => timesFor(rootSettings()).day(at),
  date: (at, options) => timesFor(rootSettings()).date(at, options),
  timeOfDay: (text) => timesFor(rootSettings()).timeOfDay(text),
  parseTimeOfDay: (text) => parseClock(text),
};

/** A length of time, the same in every zone and clock: `lengthS` seconds, or with
 * `lengthS` null, from moment `start` to moment `end`, cut down to the unit shown. `0m`
 * for zero or less, or a length that is no finite number; `<1m` under a minute; `14m`;
 * `3h 05m`, or `3h` on an exact hour, under ten hours; `13h`; `2d 4h`, or `2d` on an exact
 * day, under ten days; `12d`. A length that is no number, or a moment that doesn't parse,
 * comes back as given. */
export function duration(lengthS: unknown, span: TimeSpan = {}): string {
  let length: number;
  if (lengthS === null || lengthS === undefined) {
    const first = typeof span.start === "number" ? span.start : epoch(span.start);
    if (first === null) return String(span.start);
    const last = typeof span.end === "number" ? span.end : epoch(span.end);
    if (last === null) return String(span.end);
    length = last - first;
  } else if (typeof lengthS !== "number") {
    return String(lengthS);
  } else {
    length = lengthS;
  }
  if (!Number.isFinite(length) || length <= 0) return "0m";
  let minutes = Math.floor(length / 60);
  if (minutes < 1) return "<1m";
  if (minutes < 60) return `${minutes}m`;
  let hours = Math.floor(minutes / 60);
  minutes %= 60;
  if (hours < 10) return minutes ? `${hours}h ${pad(minutes)}m` : `${hours}h`;
  if (hours < 24) return `${hours}h`;
  const days = Math.floor(hours / 24);
  hours %= 24;
  if (days < 10) return hours ? `${days}d ${hours}h` : `${days}d`;
  return `${days}d`;
}

const ISO_STAMP = /\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;
const UTC_TIME = /\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z\b|\s?UTC\b)/;
const CLOCK_TIME = /(?<![\d:])(\d{1,2}):(\d{2})(?::\d{2})?(?![\d:])(\s*[AaPp][Mm]\b)?/g;

/** Throws when `text` holds a time the formatter didn't write under `clock`: an ISO
 * stamp, a time with `Z` or ` UTC`, under `12-hour` a 24-hour time (an hour from 13 or
 * with a leading zero, no AM or PM after it), under `24-hour` any AM or PM. For a test,
 * after each drawing, with the clock set opposite to the browser's own. */
export function noRawTimes(text: string, clock: string): void {
  const raw = ISO_STAMP.exec(text) ?? UTC_TIME.exec(text);
  if (raw !== null) throw new Error(`a raw time ${JSON.stringify(raw[0])} in ${JSON.stringify(text)}`);
  for (const found of text.matchAll(CLOCK_TIME)) {
    const [whole, hour, , half] = found;
    if (clock === TWENTY_FOUR && half !== undefined) {
      throw new Error(`a 12-hour time ${JSON.stringify(whole)} under 24-hour in ${JSON.stringify(text)}`);
    }
    if (clock === TWELVE && half === undefined && (Number(hour) >= 13 || hour.startsWith("0"))) {
      throw new Error(`a 24-hour time ${JSON.stringify(whole)} under 12-hour in ${JSON.stringify(text)}`);
    }
  }
}
