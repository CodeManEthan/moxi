import assert from "node:assert/strict";
import test from "node:test";

import {
  barsDraw, changeWords, inspectorModel, percentNote, periodLabels, periodModelsPath, periodSessionsPath, periodsPath,
  periodsWindow, pickedPeriod, PROJECTED, shortCost, usualWords, windowBars, windowsHeading,
} from "../src/windows-model.ts";
import { dayClock, PERIODS_SHOWN } from "../src/calendar-model.ts";
import { timesFor } from "../../../ui/web/src/times.ts";

// Every time is read in UTC here, whatever the machine's zone.
const pad = (n) => String(n).padStart(2, "0");
const UTC = dayClock(timesFor({ zone: "UTC", clock: "24-hour" }));
const WEEK_S = 7 * 86_400;
const OPENED = Date.parse("2026-11-13T23:00:00Z") / 1000;    // a Friday, 23:00
const iso = (at) => new Date(at * 1000).toISOString().replace(".000Z", "Z");

const sums = (harness, cost, extra = {}) => ({ harness, cost, output: cost * 1000, requests: cost * 10, complete: true,
                                              ...extra });
/** 13 periods, newest first; the k-th has Claude at 100 + k and Codex at 10. */
const periods = (extra = {}, each = () => ({})) => ({
  now: OPENED + 3 * 86_400, harness: "claude", limit_id: "plan", window_minutes: 10_080, elapsed_s: 3 * 86_400,
  periods: Array.from({ length: PERIODS_SHOWN }, (_, k) => ({
    opened: iso(OPENED - k * WEEK_S), resets_at: iso(OPENED - (k - 1) * WEEK_S), open: k === 0,
    by_harness: [sums("claude", 100 + k), sums("codex", 10), sums("opencode", 0)],
    to_elapsed: [sums("claude", 50 + k), sums("codex", 5)],
    used_percent: k === 0 ? 62 : null, ...each(k),
  })),
  usual: [{ harness: "claude", cost: 100, output: 100_000, cost_to_elapsed: 40, output_to_elapsed: 40_000 },
          { harness: "codex", cost: 10, output: 10_000, cost_to_elapsed: 5, output_to_elapsed: 5000 }],
  reason: null, history_days: 8, projected: false, ...extra,
});
const ROW = { harness: "claude", limit_id: "plan", window_minutes: 10_080, used_percent: 62,
              resets_at: iso(OPENED + WEEK_S) };

const window = (extra = {}) => ({ harness: "claude", limit_id: "plan", label: "weekly", state: "fresh",
  window_minutes: 10_080, reason: null, used_percent: 40, resets_at: "2026-11-20T23:00:00Z",
  observed_at: "2026-11-16T10:00:00Z", full_at: null, opened: "2026-11-13T23:00:00Z", projection: null, note: null,
  dollars: [], unknown: [], ...extra });
const limits = (rows) => ({ today: "2026-11-16", rows, pull: null, notes: [] });

test("the tab cuts the leading harness's weekly window, else another harness's that has a start", () => {
  const codex = window({ harness: "codex", limit_id: "codex", observed_at: "2026-11-16T09:00:00Z" });
  assert.equal(periodsWindow(limits([window(), codex])).harness, "claude");
  const noStart = window({ opened: null });
  assert.equal(periodsWindow(limits([noStart, codex])).harness, "codex");
  const fiveHour = window({ window_minutes: 300 });
  assert.equal(periodsWindow(limits([fiveHour])), null);
  assert.equal(periodsWindow(limits([])), null);
  assert.equal(periodsWindow(null), null);
});

test("the reads name the window and the period by its times", () => {
  assert.equal(periodsPath(ROW), "api/periods?harness=claude&limit_id=plan&minutes=10080&count=13");
  assert.equal(periodsPath({ ...ROW, window_minutes: null }), null);
  const period = { opened: "2026-11-13T23:00:00Z", resets_at: "2026-11-20T23:00:00Z" };
  assert.equal(periodModelsPath(period), "api/models?since=2026-11-13T23%3A00%3A00Z&until=2026-11-20T23%3A00%3A00Z");
  assert.equal(periodSessionsPath(period, "codex"),
               "api/sessions?since=2026-11-13T23%3A00%3A00Z&until=2026-11-20T23%3A00%3A00Z&harness=codex&top=10");
});

test("the heading names the weekdays and the reset time of the open period", () => {
  assert.equal(windowsHeading(periods(), UTC), "Weekly windows, Sat to Fri, cut at the 23:00 reset");
  assert.equal(windowsHeading(null, UTC), "Weekly windows");
  const loud = dayClock({ ...UTC, date: (at, options) => UTC.date(at, options).toUpperCase() });
  assert.equal(windowsHeading(periods(), loud), "Weekly windows, SAT to FRI, cut at the 23:00 reset");
});

// A day of the clock's year is worded without its year: the tests that word one set the clock
// to the year their data speaks of.
const DATE_NOW = Date.parse("2026-11-16T12:00:00Z");

test("a bar is labelled by its first day and where it ends", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const list = periods().periods;
  assert.deepEqual(periodLabels(list[0], UTC), ["Nov 14", "now"]);
  assert.deepEqual(periodLabels(list[1], UTC), ["Nov 7", "to 13"]);
  assert.deepEqual(periodLabels(list[3], UTC), ["Oct 24", "to 30"]);
  assert.deepEqual(periodLabels(list[2], UTC), ["Oct 31", "to Nov 6"]);
});

test("the figures' words", () => {
  assert.equal(shortCost(2600), "$2.6k");
  assert.equal(shortCost(412.4), "$412");
  assert.equal(shortCost(8.4), "$8.40");
  assert.equal(shortCost(null), "—");
  assert.equal(changeWords(154, 100), "▲ 54%");
  assert.equal(changeWords(88, 100), "▼ 12%");
  assert.equal(changeWords(100.2, 100), "level");
  assert.equal(changeWords(5, 0), null);
  assert.equal(changeWords(null, 5), null);
  assert.equal(usualWords(170, 100), "1.7× a usual week");
  assert.equal(usualWords(170, null), null);
});

test("the plan percent note says which periods have one", () => {
  assert.equal(percentNote(periods()), "Plan percent only for this window: readings are kept 8 days.");
  const three = periods({}, (k) => ({ used_percent: k < 3 ? 50 : null }));
  assert.equal(percentNote(three), "Plan percent only for the newest 3 windows: readings are kept 8 days.");
  assert.equal(percentNote(periods({}, () => ({ used_percent: 40 }))), null);
});

test("the bars run oldest left, stacked by harness, the window's own first", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const model = windowBars(periods(), "cost", null, ROW, UTC);
  assert.deepEqual(model.series.map((one) => [one.key, one.label, one.shade]), [["claude", "Claude", 1], ["codex", "Codex", 2]]);
  assert.equal(model.bars.length, 13);
  const open = model.bars.at(-1);
  assert.equal(open.open, true);
  assert.equal(open.picked, true);
  assert.equal(open.total, 110);
  assert.equal(open.label, "$110");
  assert.equal(open.percent, "62% so far");
  assert.deepEqual(open.under, ["Nov 14", "now"]);
  assert.equal(model.bars[0].total, 122);
  assert.equal(model.bars[0].percent, null);
  assert.deepEqual(model.usual, { value: 100, label: "usual week $100" });
  assert.equal(model.top, 200);
  assert.equal(model.projected, null);
  assert.equal(model.table.rows[0].cells[0], "Nov 14 to Nov 20");
  assert.deepEqual(model.table.columns.map((one) => one.label), ["Window", "Claude", "Codex", "Requests", "Plan"]);
});

test("a harness with no request in any period is left out of the bars and the inspector", () => {
  const list = periods();
  assert.ok(!windowBars(list, "cost", null, ROW, UTC).series.some((one) => one.key === "opencode"));
  const model = inspectorModel({ periods: list, period: list.periods[0], row: ROW, today: "2026-11-16", models: null,
                                 used: null, sessions: null, name }, UTC);
  assert.ok(!model.lines.some((line) => line.key === "opencode"));
});

test("Output tokens stacks output, and a picked closed period carries its own percent", () => {
  const list = periods({ projected: true }, (k) => ({ used_percent: k === 2 ? 71 : k === 0 ? 62 : null }));
  const picked = list.periods[2].opened;
  const model = windowBars(list, "output", picked, ROW, UTC);
  const bar = model.bars.find((one) => one.opened === picked);
  assert.equal(bar.picked, true);
  assert.equal(bar.percent, "71%");
  assert.equal(bar.label, "112k");
  assert.equal(model.bars.at(-1).picked, false);
  assert.equal(model.usual.label, "usual week 100k");
  assert.equal(model.projected, PROJECTED);
});

test("no bars where the answer sums no spend", () => {
  const none = periods({ reason: "not the main limit", usual: null }, () => ({ by_harness: null, to_elapsed: null }));
  assert.equal(windowBars(none, "cost", null, ROW, UTC), null);
});

test("the bars are placed under one scale", () => {
  const draw = barsDraw(windowBars(periods(), "cost", null, ROW, UTC));
  const open = draw.bars.at(-1);
  assert.equal(open.rects.length, 2);
  assert.ok(Math.abs(open.height - (110 / 200) * (132 - 30)) < 1e-9);
  assert.ok(open.x > draw.bars[0].x);
  assert.equal(draw.usual.y, 132 - (100 / 200) * (132 - 30));
});

test("a picked period that is gone falls back to the open one", () => {
  assert.equal(pickedPeriod(periods(), "2020-01-01T00:00:00Z").open, true);
  assert.equal(pickedPeriod(null, null), null);
});

const dayRow = (period, cost) => ({ period, model: "m", requests: 1, input: 0, fresh_input: 0, cache_read: 0,
  cache_write: 0, cache_write_1h: 0, output: 0, tokens: 10, unpriced_tokens: 0, unknown_rows: 0, cost, complete: true,
  harness_cost: null, unknown: [], unpriced_models: [], rules: [] });
const report = (rows) => ({ since: null, until: null, tz: "UTC", filters: [], rows,
  total: dayRow(null, 0), unpriced_models: [], rules: [], index: { passed: true, last_pass: 1, note: null } });

const ref = (id, extra = {}) => ({ harness: "claude", session_id: id, name: null, folder: "/work/a", started: null,
                                   known: true, ...extra });
const name = (one) => ({ name: `s-${one.session_id}`, where: null });
const models = report([]);
models.rows = [
  { ...dayRow(null, 50), model: "big", provenance: [] }, { ...dayRow(null, null), model: "odd", tokens: 2_500_000, provenance: [] },
  { ...dayRow(null, 5), model: "small", provenance: [] },
];

test("the open period's inspector: its percent, like-with-like comparisons, models and dearest sessions", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const list = periods();
  const used = { now: 0, today: "2026-11-16", harness: "claude", limit_id: "plan", window_minutes: 10_080,
                 resets_at: ROW.resets_at, used_percent: 62, opened: list.periods[0].opened, readings: null,
                 used: { since: list.periods[0].opened, count: 42, requests: 900, cost: 4178, complete: true,
                         rows: [{ ...ref("a"), requests: 3, cost: 2000 }, { ...ref(null), requests: 1, cost: 1 }] } };
  const model = inspectorModel({ periods: list, period: list.periods[0], row: ROW, today: "2026-11-16", models,
                                 used, sessions: null, name }, UTC);
  assert.equal(model.title, "Nov 14 to Nov 20");
  assert.equal(model.status, "Open now. Claude at 62%, resets Fri 23:00.");
  const lines = Object.fromEntries(model.lines.map((line) => [line.key, line.figure]));
  assert.equal(lines.claude, "$100.00");
  // To the elapsed point: 50 against a usual 40, and against the week before's 51.
  assert.equal(lines.usual, "1.3× a usual week");
  assert.equal(lines.before, "▼ 2%");
  assert.equal(lines.codex, "$10.00");
  assert.equal(lines.output, "110k tokens");
  assert.equal(lines.requests, "1,100");
  assert.deepEqual(model.lines.map((line) => line.key), ["claude", "usual", "before", "codex", "output", "requests"]);
  assert.deepEqual(model.models.map((line) => [line.label, line.figure]),
                   [["big", "$50.00"], ["small", "$5.00"], ["odd", "2.50M tokens unpriced"]]);
  assert.deepEqual(model.sessions.map((one) => [one.id, one.name, one.figure]), [["a", "s-a", "$2,000"]]);
  assert.equal(model.sessionsAll, "42 Claude sessions, $4,178 in all.");
});

test("a closed period's inspector compares whole weeks and lists its sessions from the sessions read", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const list = periods({}, (k) => ({ used_percent: k === 1 ? 71 : k === 0 ? 62 : null }));
  const sessions = report([{ ...dayRow(null, 30), ...ref("b") }]);
  sessions.count = 7;
  sessions.total = { ...dayRow(null, 120) };
  const model = inspectorModel({ periods: list, period: list.periods[1], row: ROW, today: "2026-11-16", models: null,
                                 used: null, sessions, name }, UTC);
  assert.equal(model.status, "Closed Fri Nov 13 at 23:00, at 71%.");
  const lines = Object.fromEntries(model.lines.map((line) => [line.key, line.figure]));
  assert.equal(lines.usual, "1.0× a usual week");
  assert.equal(lines.before, "▼ 1%");
  assert.equal(model.models, null);
  assert.deepEqual(model.sessions.map((one) => one.id), ["b"]);
  assert.equal(model.sessionsAll, "7 Claude sessions, $120.00 in all.");
  const bare = inspectorModel({ periods: list, period: list.periods[4], row: ROW, today: "2026-11-16", models: null,
                                used: null, sessions: null, name }, UTC);
  assert.equal(bare.status, "Closed Fri Oct 23 at 23:00. No plan percent kept.");
  assert.equal(bare.sessions, null);
});

test("the oldest period has no window before it, and no usual leaves the line out", () => {
  const list = periods({ usual: null });
  const model = inspectorModel({ periods: list, period: list.periods.at(-1), row: ROW, today: "2026-11-16",
                                 models: null, used: null, sessions: null, name }, UTC);
  assert.deepEqual(model.lines.map((line) => line.key), ["claude", "codex", "output", "requests"]);
});
