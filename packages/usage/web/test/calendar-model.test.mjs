import assert from "node:assert/strict";
import test from "node:test";

import {
  CALENDAR_LABEL, calendarModel, calendarPath, dayClock, HEAD_COLUMNS, PERIODS_SHOWN, periodDays, periodSpan, pickColumn,
  spacedHeads,
} from "../src/calendar-model.ts";
import { timesFor } from "../../../ui/web/src/times.ts";

// Every time is read in UTC here, whatever the machine's zone.
const pad = (n) => String(n).padStart(2, "0");
const UTC = dayClock(timesFor({ zone: "UTC", clock: "24-hour" }));
const WEEK_S = 7 * 86_400;
const OPENED = Date.parse("2026-11-13T23:00:00Z") / 1000;    // a Friday, 23:00
const TODAY = "2026-11-16";
const iso = (at) => new Date(at * 1000).toISOString().replace(".000Z", "Z");

/** 13 weekly periods, newest first, the newest open. */
const periods = (extra = {}) => ({
  now: OPENED + 3 * 86_400, harness: "claude", limit_id: "plan", window_minutes: 10_080, elapsed_s: 3 * 86_400,
  periods: Array.from({ length: PERIODS_SHOWN }, (_, k) => ({
    opened: iso(OPENED - k * WEEK_S), resets_at: iso(OPENED - (k - 1) * WEEK_S), open: k === 0,
    by_harness: [], to_elapsed: null, used_percent: null,
  })),
  usual: null, reason: null, history_days: 8, projected: false, ...extra,
});
const dayRow = (period, cost, extra = {}) => ({ period, model: "m", requests: 1, input: 0, fresh_input: 0,
  cache_read: 0, cache_write: 0, cache_write_1h: 0, output: 0, tokens: 10, unpriced_tokens: 0, unknown_rows: 0, cost,
  complete: true, harness_cost: null, unknown: [], unpriced_models: [], rules: [], ...extra });
const report = (rows) => ({ since: null, until: null, tz: "UTC", filters: [], rows, total: dayRow(null, 0),
  unpriced_models: [], rules: [], index: { passed: true, last_pass: 1, note: null } });

// A day of the clock's year is worded without its year: the tests that word one set the clock
// to the year their data speaks of.
const DATE_NOW = Date.parse("2026-11-16T12:00:00Z");

test("a day falls in the period that holds its local noon", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const open = periods().periods[0];
  assert.deepEqual(periodDays(open, UTC),
                   ["2026-11-14", "2026-11-15", "2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20"]);
  // A reset at 11:00 is before that day's noon: the day goes to the period it opens.
  const morning = { opened: "2026-11-14T11:00:00Z", resets_at: "2026-11-21T11:00:00Z" };
  assert.deepEqual(periodDays(morning, UTC).slice(0, 1), ["2026-11-14"]);
  assert.deepEqual(periodDays(morning, UTC).at(-1), "2026-11-20");
  assert.deepEqual(periodDays({ opened: "nope", resets_at: "nope" }, UTC), []);
  assert.equal(periodSpan(open, UTC), "Nov 14 to Nov 20");
});

test("a reset between a day's noon and its evening leaves the day in the period it closes", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  // Tue Dec 1 15:00 UTC: Dec 1's noon is before it, so Dec 1 belongs to the period before.
  const afternoon = { opened: "2026-12-01T15:00:00Z", resets_at: "2026-12-08T15:00:00Z" };
  assert.deepEqual(periodDays(afternoon, UTC),
                   ["2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06", "2026-12-07", "2026-12-08"]);
  // 01:00 in Tokyo is 16:00 UTC the day before: the window holds Tokyo's Dec 1 to Dec 7.
  const tokyo = dayClock(timesFor({ zone: "Asia/Tokyo", clock: "24-hour" }));
  const early = { opened: "2026-11-30T16:00:00Z", resets_at: "2026-12-07T16:00:00Z" };
  assert.deepEqual(periodDays(early, tokyo),
                   ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06", "2026-12-07"]);
  assert.equal(periodSpan(early, tokyo), "Dec 1 to Dec 7");
  // Auckland at +13: a reset at 13:00 there (00:00 UTC) is after Dec 1's noon.
  const auckland = dayClock(timesFor({ zone: "Pacific/Auckland", clock: "12-hour" }));
  const midday = { opened: "2026-12-01T00:00:00Z", resets_at: "2026-12-08T00:00:00Z" };
  assert.deepEqual(periodDays(midday, auckland).slice(0, 1), ["2026-12-02"]);
  assert.deepEqual(periodDays(midday, auckland).at(-1), "2026-12-08");
});

test("the calendar reads every day since the oldest period opened", () => {
  assert.equal(calendarPath(periods(), TODAY, UTC), "api/daily?by=day&since=2026-08-21&until=2026-11-16");
  assert.equal(calendarPath(periods({ periods: [] }), TODAY, UTC), null);
});

test("a column a period, the oldest left, a row a day named by its weekday, empty past today", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const cal = calendarModel(periods(), report([dayRow("2026-11-15", 30), dayRow("2026-11-14", 3),
                                               dayRow("2026-11-13", 12), dayRow("2026-09-01", 1)]), TODAY, UTC);
  assert.equal(CALENDAR_LABEL, "13 windows, a column each");
  assert.deepEqual(cal.rows, ["Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Fri"]);
  assert.equal(cal.columns.length, 13);
  assert.equal(cal.columns[0].opened, iso(OPENED - 12 * WEEK_S));
  const open = cal.columns.at(-1);
  assert.deepEqual(open.cells.map((cell) => cell?.day ?? null),
                   ["2026-11-14", "2026-11-15", "2026-11-16", null, null, null, null]);
  // The 13th's reset at 11 PM cuts it, and it sits in the period that holds its noon.
  assert.equal(cal.columns.at(-2).cells.at(-1).day, "2026-11-13");
  assert.ok(open.cells[1].step > open.cells[0].step, "the dearer day is a deeper step");
  assert.equal(open.cells[2].step, 0);
  assert.equal(open.cells[2].today, true);
  assert.equal(open.cells[1].today, false);
  assert.equal(open.cells[1].words, "Nov 15: $30.00");
  assert.equal(open.cells[2].words, "Nov 16: $0.00");
  assert.ok(cal.columns.every((column) => column.picked === false), "no column is picked");
  assert.equal(cal.aria, "Each day's estimated cost over the last 13 windows, a column each");
});

test("a cost not whole is worded at least, and one with no price says so", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const cal = calendarModel(periods(), report([dayRow("2026-11-15", 5, { complete: false }), dayRow("2026-11-14", null)]),
                            TODAY, UTC);
  const open = cal.columns.at(-1);
  assert.equal(open.cells[1].words, "Nov 15: at least $5.00");
  assert.equal(open.cells[0].words, "Nov 14: no price");
});

test("a month is named over the column where it changes, and the open column is marked", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const cal = calendarModel(periods(), report([]), TODAY, UTC);
  // The columns open Aug 22, 29, Sep 5, …, Oct 31, Nov 7 and Nov 14 (the open one).
  assert.deepEqual(cal.columns.map((column) => column.head),
                   ["Aug", null, "Sep", null, null, null, "Oct", null, null, null, null, "Nov", null]);
  assert.deepEqual(cal.columns.map((column) => column.open).lastIndexOf(true), 12);
  assert.equal(cal.columns.filter((column) => column.open).length, 1);
  // A month that starts in the open column is named over it.
  const later = Date.parse("2026-11-30T23:00:00Z") / 1000;
  const shifted = periods({ periods: periods().periods.map((one, k) => ({
    ...one, opened: iso(later - k * WEEK_S), resets_at: iso(later - (k - 1) * WEEK_S) })) });
  const heads = calendarModel(shifted, report([]), "2026-12-02", UTC).columns.map((column) => column.head);
  assert.deepEqual(heads.slice(-2), [null, "Dec"]);
  for (let k = 1; k < heads.length; k++) assert.ok(heads[k] === null || heads[k - 1] === null, `columns ${k - 1} and ${k}`);
});

test("a month's name that would touch the one before it is left out, but the first column's gives way", () => {
  // The first column is the last week of Sep, the next opens Oct: Oct would print into Sep.
  // The first column's month gives way, so the whole month after it keeps its name.
  assert.deepEqual(spacedHeads(["Sep", "Oct", null, null, null, "Nov", null]),
                   [null, "Oct", null, null, null, "Nov", null]);
  assert.deepEqual(spacedHeads(["Sep", null, "Oct"]), ["Sep", null, "Oct"]);
  // Any later name that would touch the one before it is the one left out.
  assert.deepEqual(spacedHeads(["Aug", null, null, "Sep", "Oct", null]), ["Aug", null, null, "Sep", null, null]);
  assert.deepEqual(spacedHeads([null, "Oct", "Nov", null]), [null, "Oct", null, null]);
  assert.equal(HEAD_COLUMNS, 2);
  const later = Date.parse("2026-10-01T23:00:00Z") / 1000;
  const shifted = periods({ periods: periods().periods.map((one, k) => ({
    ...one, opened: iso(later - (k + 1) * WEEK_S), resets_at: iso(later - k * WEEK_S) })) });
  const heads = calendarModel(shifted, report([]), "2026-10-03", UTC).columns.map((column) => column.head);
  heads.forEach((head, k) => {
    if (head === null) return;
    for (let j = Math.max(0, k - HEAD_COLUMNS + 1); j < k; j++) assert.equal(heads[j], null, `columns ${j} and ${k}`);
  });
});

test("the table lists every day to today, oldest first, with its window and cost", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const cal = calendarModel(periods(), report([dayRow("2026-11-15", 30)]), TODAY, UTC);
  assert.deepEqual(cal.table.columns.map((column) => column.label), ["Day", "Window", "Est. cost"]);
  assert.equal(cal.table.rows[0].key, "2026-08-22");
  assert.equal(cal.table.rows.at(-1).key, TODAY);
  assert.deepEqual(cal.table.rows.find((row) => row.key === "2026-11-15").cells, ["Nov 15", "Nov 14 to Nov 20", "$30.00"]);
});

test("Windows marks the picked period's column, and only it", () => {
  const cal = calendarModel(periods(), report([]), TODAY, UTC);
  const picked = pickColumn(cal, cal.columns[4].opened);
  assert.deepEqual(picked.columns.map((column) => column.picked).map((one, k) => (one ? k : null)).filter((k) => k !== null),
                   [4]);
  assert.equal(pickColumn(cal, null).columns.some((column) => column.picked), false);
});

test("no calendar without periods or days, or for a window shorter than a week", () => {
  const daily = report([]);
  assert.equal(calendarModel(null, daily, TODAY, UTC), null);
  assert.equal(calendarModel(periods(), null, TODAY, UTC), null);
  assert.equal(calendarModel(periods({ window_minutes: 300 }), daily, TODAY, UTC), null, "a 5-hour window has none");
  assert.equal(calendarModel(periods({ periods: [] }), daily, TODAY, UTC), null);
});

test("the months are named, not dated, on both sides of a new year", (t) => {
  // 13 weekly periods whose newest opens the evening before `first`; the page's clock at
  // `today`'s noon, since the formatter reads this year from it.
  const heads = (first, today) => {
    t.mock.timers.enable({ apis: ["Date"], now: Date.parse(`${today}T12:00:00Z`) });
    const newest = Date.parse(`${first}T00:00:00Z`) / 1000 - 3600;
    const shifted = periods({ periods: periods().periods.map((one, k) => ({
      ...one, opened: iso(newest - k * WEEK_S), resets_at: iso(newest - (k - 1) * WEEK_S) })) });
    const found = calendarModel(shifted, report([]), today, UTC).columns.map((column) => column.head);
    t.mock.timers.reset();
    for (const head of found) assert.ok(head === null || /^[A-Z][a-z]{2}$/.test(head), `a whole date: ${head}`);
    found.forEach((head, k) => {
      if (head === null) return;
      for (let j = Math.max(0, k - HEAD_COLUMNS + 1); j < k; j++) assert.equal(found[j], null, `columns ${j} and ${k}`);
    });
    return found;
  };
  // The columns open Oct 3, 10, …, Dec 19 and Dec 26, which ends in the new year: its
  // first day names it. Today is in the old year.
  assert.deepEqual(heads("2026-12-26", "2026-12-27"),
                   ["Oct", null, null, null, null, "Nov", null, null, null, "Dec", null, null, null]);
  // The same weeks with today in the new year, and one more that opens in it.
  assert.deepEqual(heads("2027-01-02", "2027-01-03"),
                   ["Oct", null, null, null, "Nov", null, null, null, "Dec", null, null, null, "Jan"]);
  // The weeks of the old year with today late in January; the first column, the last week
  // of Oct, gives way to Nov.
  assert.deepEqual(heads("2027-01-22", "2027-01-23"),
                   [null, "Nov", null, null, null, "Dec", null, null, null, "Jan", null, null, null]);
});
