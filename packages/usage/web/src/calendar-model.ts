// The calendar of a week-long window's last periods, with no DOM: a column a period, the
// oldest left, a cell a day shaded by its cost. A day sits in the column of the period that
// holds its local noon, so a day a reset cuts late in the evening falls wholly in one
// period. Overview draws it under the history; Windows draws the same calendar with the
// picked period's column marked (`pickColumn`). The clock is passed in, so the Node tests
// read the same words in any zone.

import type { Table } from "./chart-model.ts";
import { costWords, countWords, sumRows } from "./cost-model.ts";
import { addDays, dateWord, daysOf, monthName, noonIn, seconds, weekday } from "./days.ts";
import type { Clock } from "./days.ts";
import type { DayRow, Period, Periods, Report } from "./feed.ts";
import { heatStep, heatThresholds } from "./heat-model.ts";

/** A clock that also says when a day's local noon falls, epoch seconds. */
export interface DayClock extends Clock {
  noon(day: string): number;
}

/** A `DayClock` from the shared `Times`: a day's noon in its zone (`noonIn`). */
export function dayClock(times: Clock): DayClock {
  return { ...times, noon: (day) => noonIn(day, times) };
}

/** How many periods are read, for the calendar and Windows' bars. */
export const PERIODS_SHOWN = 13;

export const CALENDAR_LABEL = `${PERIODS_SHOWN} windows, a column each`;

/** The days of a period: each day whose local noon falls in it, in order. */
export function periodDays(period: Pick<Period, "opened" | "resets_at">, clock: DayClock ): string[] {
  const opened = seconds(period.opened);
  const resets = seconds(period.resets_at);
  if (opened === null || resets === null) return [];
  const first = addDays(clock.day(opened), -1);
  const last = addDays(clock.day(resets), 1);
  if (first === null || last === null) return [];
  return daysOf(first, last).filter((day) => {
    const noon = clock.noon(day);
    return noon >= opened && noon < resets;
  });
}

/** A period's span in words: `Nov 14 to Nov 20`. */
export function periodSpan(period: Pick<Period, "opened" | "resets_at">, clock: DayClock ): string {
  const days = periodDays(period, clock);
  if (days.length === 0) return period.opened;
  return `${dateWord(days[0], clock)} to ${dateWord(days[days.length - 1], clock)}`;
}

/** The path of the calendar's days: every day since the oldest period opened. */
export function calendarPath(periods: Periods, today: string, clock: Clock ): string | null {
  const opened = periods.periods.map((period) => seconds(period.opened)).filter((at): at is number => at !== null);
  if (opened.length === 0) return null;
  const since = clock.day(Math.min(...opened));
  return `api/daily?${new URLSearchParams({ by: "day", since, until: today }).toString()}`;
}

/** One day of the calendar. */
export interface CalendarCell {
  day: string;
  /** 0 for a day nothing was used, else 1 to 5, as the heat map steps. */
  step: number;
  /** `Nov 15: $30.00`, its hover and its name. */
  words: string;
  today: boolean;
}

/** The fewest columns between two month names drawn over the grid: a name is about two
 * columns wide at the grid's size, so one a column after the last would print into it. */
export const HEAD_COLUMNS = 2;

/** The heads with each one left out that comes closer than `HEAD_COLUMNS` columns after
 * the last one kept, but the first column's: a month that starts there gives way to the
 * next one when that comes too close, so the next, whole month keeps its name. */
export function spacedHeads(heads: (string | null)[]): (string | null)[] {
  const next = heads.findIndex((head, k) => k > 0 && head !== null);
  const yields = heads[0] !== null && next > 0 && next < HEAD_COLUMNS;
  let last = -Infinity;
  return heads.map((head, k) => {
    if (head === null || (k === 0 && yields) || k - last < HEAD_COLUMNS) return null;
    last = k;
    return head;
  });
}

/** One period's column. */
export interface CalendarColumn {
  /** The period's `opened`, which names it to a pick. */
  opened: string;
  /** The month over the column where it changes (the first column's always); else null.
   * A month's name that would touch the one before it, closer than `HEAD_COLUMNS`
   * columns, is left out, but where the first column's would touch the next, the first
   * is left out. */
  head: string | null;
  /** The open period's column, which has `now` under it. */
  open: boolean;
  picked: boolean;
  /** A cell a row, top first; null for a day after today or one the period lacks. */
  cells: (CalendarCell | null)[];
}

/** A week-long window's last periods, a column each and a cell a day. */
export interface Calendar {
  /** Each row's weekday: `Sat`. */
  rows: string[];
  /** The oldest left. */
  columns: CalendarColumn[];
  /** Every day to today, oldest first: the day, its period, its cost. */
  table: Table;
  aria: string;
}

/**
 * The calendar of a week-long window's periods from a daily report by day. Each day is
 * shaded by its cost among the calendar's days to `today`; a day after today is left
 * empty. No column is picked. Null with no periods or no report, and for a window shorter
 * than a week, whose periods are shorter than a day.
 */
export function calendarModel(periods: Periods | null, daily: Report<DayRow> | null, today: string,
                              clock: DayClock ): Calendar | null {
  if (periods === null || daily === null || periods.window_minutes < 7 * 24 * 60) return null;
  const ordered = [...periods.periods].reverse()
    .map((period) => ({ period, days: periodDays(period, clock) }))
    .filter((one) => one.days.length > 0);
  if (ordered.length === 0) return null;
  const byDay = new Map<string, DayRow[]>();
  for (const row of daily.rows) if (row.period !== null) byDay.set(row.period, [...(byDay.get(row.period) ?? []), row]);
  const sumOf = (day: string) => sumRows(byDay.get(day) ?? []);
  const shown = ordered.flatMap((one) => one.days.filter((day) => day <= today));
  const thresholds = heatThresholds(shown.map((day) => sumOf(day).cost ?? 0));
  const longest = Math.max(...ordered.map((one) => one.days.length));
  const sample = ordered.find((one) => one.days.length === longest)?.days ?? [];
  const months = ordered.map((one) => monthName(one.days[0].slice(0, 7), clock));
  const heads = spacedHeads(months.map((month, k) => k > 0 && month === months[k - 1] ? null : month));
  const columns = ordered.map((one, k): CalendarColumn => ({
    opened: one.period.opened,
    head: heads[k],
    open: one.period.open,
    picked: false,
    cells: Array.from({ length: longest }, (_, i) => {
      const day = one.days[i];
      if (day === undefined || day > today) return null;
      const sum = sumOf(day);
      return { day, step: heatStep(sum.cost ?? 0, thresholds), words: `${dateWord(day, clock)}: ${costWords(sum)}`,
               today: day === today };
    }),
  }));
  const table: Table = {
    columns: [{ label: "Day", num: false }, { label: "Window", num: false }, { label: "Est. cost", num: true }],
    rows: ordered.flatMap((one) => one.days.filter((day) => day <= today).map((day) => ({
      key: day, cells: [dateWord(day, clock), periodSpan(one.period, clock), costWords(sumOf(day))] }))),
  };
  return { rows: sample.map((day) => weekday(day, clock)), columns, table,
           aria: `Each day's estimated cost over the last ${countWords(columns.length, "window")}, a column each` };
}

/** The calendar with the column of the period opened at `opened` marked as picked. */
export function pickColumn(calendar: Calendar, opened: string | null): Calendar {
  return { ...calendar, columns: calendar.columns.map((column) => ({ ...column, picked: column.opened === opened })) };
}
