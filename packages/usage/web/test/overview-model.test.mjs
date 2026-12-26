import assert from "node:assert/strict";
import test from "node:test";

import {
  basesOffered, basisLabel, basisShown, buysModel, chartKey, chartProjects, costFigure,
  curveDraw, dearestModel, EVEN_AT, EVEN_WORDS, dearestPath, headModel, historySwitches, otherLines, otherRows, paceWords, perPercentPath,
  PROJECT_MARKS, projectReport, readingsPath, resetMarks, unpricedNotice,
} from "../src/overview-model.ts";
import { modelSeries, OTHER_KEY, OTHER_MODELS } from "../src/chart-model.ts";
import { timesFor } from "../../../ui/web/src/times.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const at = (iso) => Date.parse(iso) / 1000;
const TODAY = "2026-11-20";
const NOW = at("2026-11-20T06:09:00Z");

const window = (extra = {}) => ({ harness: "claude", limit_id: "plan", window_minutes: 10080, label: "Weekly",
  state: "fresh", reason: null, used_percent: 62, resets_at: "2026-11-20T23:00:00Z",
  observed_at: "2026-11-20T06:06:00Z", full_at: null, opened: "2026-11-13T23:00:00Z", projection: null,
  note: null, dollars: [], unknown: [], ...extra });

const pace = (basis, extra = {}) => ({ basis, from: basis === "recent" ? "now" : "newest", since: null, per_hour: 0.5,
  at_reset: 70.5, full_at: null, readings: 5, reason: null, ...extra });
const readings = (extra = {}) => ({
  now: NOW, harness: "claude", limit_id: "plan", window_minutes: 10080, opened: "2026-11-13T23:00:00Z",
  resets_at: "2026-11-20T23:00:00Z", used_percent: 62, at: "2026-11-20T06:00:00Z",
  readings: [{ at: "2026-11-14T10:00:00Z", used_percent: 10 }, { at: "2026-11-14T12:00:00Z", used_percent: 14 },
             { at: "2026-11-19T06:00:00Z", used_percent: 50 }, { at: "2026-11-20T06:00:00Z", used_percent: 62 }],
  level_since: "2026-11-20T06:00:00Z", recent_minutes: 60,
  paces: [pace("recent", { per_hour: 5, at_reset: 100, full_at: "2026-11-20T13:36:00Z" }),
          pace("day", { since: "2026-11-19T06:00:00Z" }), pace("window", { since: "2026-11-13T23:00:00Z", per_hour: 0.36, at_reset: 68 })],
  needed_per_hour: 38 / 17, ...extra });

test("the head says what is left, when it resets and fills, and whose reading it is", () => {
  const head = headModel({ lead: window({ full_at: "2026-11-20T18:20:00Z" }), recentMinutes: 60, reader: "planner",
                           now: NOW, today: TODAY }, UTC);
  assert.equal(head.left, "38% left");
  assert.equal(head.of, "of Claude's week");
  assert.equal(head.sub, "Resets today at 23:00, in 16 h 51 m. Fills at 18:20 at the last hour's pace. "
    + "Read today 06:06 from planner.");
  assert.equal(head.key, "claude/plan/10080");
  const plain = headModel({ lead: window({ harness: "codex", limit_id: "codex", window_minutes: 300 }), recentMinutes: null,
                            reader: null, now: NOW, today: TODAY }, UTC);
  assert.equal(plain.of, "of Codex's 5-hour");
  assert.equal(plain.sub, "Resets today at 23:00, in 16 h 51 m. Read today 06:06.", "no fill clause without a fill time");
});

test("the head's read time is the last report of the figures", () => {
  const head = headModel({ lead: window({ seen_at: "2026-11-20T06:40:00Z" }), recentMinutes: null, reader: null,
                           now: NOW, today: TODAY }, UTC);
  assert.match(head.sub, /Read today 06:40\.$/);
});

test("a period that began with a reset ahead of schedule says so in the head and on another window's line", () => {
  const unscheduled_reset = { observed_at: "2026-11-18T22:01:00Z", used_percent: 0, before_observed_at: "2026-11-18T21:51:00Z",
                              before_percent: 88, scheduled_reset_at: "2026-11-22T00:52:00Z" };
  const head = headModel({ lead: window({ unscheduled_reset }), recentMinutes: null, reader: null, now: NOW, today: TODAY }, UTC);
  assert.equal(head.sub, "Resets today at 23:00, in 16 h 51 m. Reset early Wed 22:01 from 88% used, ahead of Sun 00:52. "
    + "Read today 06:06.");
  const [line] = otherLines([window({ unscheduled_reset })], new Map(), NOW, TODAY, UTC);
  assert.equal(line.when, "resets 23:00, reset early Wed 22:01 from 88% used, ahead of Sun 00:52");
});

test("the switch offers the day basis only when a reading a day old starts it", () => {
  assert.deepEqual(basesOffered(readings()), ["recent", "day", "window"]);
  const young = readings({ paces: [pace("recent", { per_hour: null }), pace("day", { since: "2026-11-13T23:00:00Z" }),
                                   pace("window", { since: "2026-11-13T23:00:00Z" })] });
  assert.deepEqual(basesOffered(young), ["recent", "window"]);
  assert.equal(basisShown("day", ["recent", "window"]), "window");
  assert.equal(basisShown("recent", ["recent", "window"]), "recent");
  assert.equal(basisLabel("recent", 45), "Last 45 minutes");
  assert.equal(basisLabel("recent", 60), "Last hour");
});

test("the pace sentence says where the chosen pace ends, what the rest needs, and the recent fill", () => {
  const day = paceWords(readings(), "day", TODAY, UTC);
  assert.equal(day.say, "At the last 24 hours' pace you end near 71%. 29% would go unused.");
  assert.equal(day.need, "To use it all by 23:00: 2.2% an hour, 4.5× this pace.");
  assert.deepEqual(day.recent, { text: "The last hour alone would fill it at 13:36.", act: "Show that pace" });
  const recent = paceWords(readings(), "recent", TODAY, UTC);
  assert.equal(recent.say, "At the last hour's pace it fills at 13:36, 9 h 24 m before the reset.");
  assert.equal(recent.fills, true);
  assert.equal(recent.need, "To last until 23:00, slow to 2.2% an hour.");
  assert.equal(recent.recent, null);
  const none = paceWords(readings({ paces: [pace("recent", { per_hour: null, reason: "fewer than three readings" })] }),
                         "recent", TODAY, UTC);
  assert.equal(none.say, "The last hour's pace can't be worked out: fewer than three readings.");
});

test("the curve runs from the window's start to its reset, with a gap named and the fan's ends", () => {
  const draw = curveDraw(readings(), "day", 780, TODAY, UTC);
  assert.equal(draw.width, 780);
  assert.equal(draw.ticks.length, 7);
  assert.equal(draw.ticks[0].label, "Sat");
  assert.equal(draw.gapLabel.text, "no readings Sat to Thu");
  assert.equal(draw.runs.length, 3);
  assert.equal(draw.newest.text, "62% used now");
  assert.deepEqual(draw.fan.map((line) => [line.basis, line.chosen, line.end.text]),
                   [["recent", false, "full 13:36"], ["day", true, "71%"], ["window", false, "68%"]]);
  assert.ok(draw.unused !== null, "the chosen pace leaves room to 100%");
  const [, day, win] = draw.fan;
  assert.ok(Math.abs(day.end.y - win.end.y) >= 11, "ends beside the reset are kept apart");
  // Two paces that end at the same percent name it once, by the chosen one.
  const same = readings({ paces: [pace("recent", { per_hour: 0.5, at_reset: 72.2 }),
                                  pace("window", { since: "2026-11-13T23:00:00Z", at_reset: 71.8 })] });
  assert.deepEqual(curveDraw(same, "window", 780, TODAY, UTC).fan.map((line) => [line.basis, line.end?.text ?? null]),
                   [["recent", null], ["window", "72%"]]);
  assert.deepEqual(curveDraw(same, "day", 780, TODAY, UTC).fan.map((line) => [line.basis, line.end?.text ?? null]),
                   [["recent", "72%"], ["window", null]], "with neither chosen the first names it");
  // Two that fill at the same minute name it once too.
  const full = readings({ paces: [pace("recent", { per_hour: 5, at_reset: 100, full_at: "2026-11-20T13:36:00Z" }),
                                  pace("day", { since: "2026-11-19T06:00:00Z", per_hour: 5, at_reset: 100,
                                                full_at: "2026-11-20T13:36:00Z" })] });
  assert.deepEqual(curveDraw(full, "day", 780, TODAY, UTC).fan.map((line) => line.end?.text ?? null),
                   [null, "full 13:36"]);
  // Two that fill half an hour apart, less than their words' width, are kept apart: the
  // earlier over the 100% line, the later under it.
  const near = readings({ paces: [pace("recent", { per_hour: 5, at_reset: 100, full_at: "2026-11-20T13:36:00Z" }),
                                  pace("day", { since: "2026-11-19T06:00:00Z", per_hour: 4.6, at_reset: 100,
                                                full_at: "2026-11-20T14:06:00Z" })] });
  const [early, late] = curveDraw(near, "day", 780, TODAY, UTC).fan;
  assert.deepEqual([early.end.text, late.end.text], ["full 13:36", "full 14:06"]);
  assert.ok(Math.abs(late.end.x - early.end.x) < "full 13:36".length * 7, "the two ends' words would overlap in place");
  assert.ok(early.end.y < early.to.y, "the earlier keeps its place over the line");
  assert.ok(late.end.y - 11 > early.to.y, "the later goes under the line");
  assert.ok(late.end.y - 11 >= early.end.y + 3, "and clear of the earlier's words");
  // One that fills just before the reset ends its words left of the reset line.
  const last = curveDraw(readings({ paces: [pace("recent", { per_hour: 5, at_reset: 100, full_at: "2026-11-20T22:30:00Z" })] }),
                         "recent", 780, TODAY, UTC);
  assert.equal(last.fan[0].end.anchor, "end");
  assert.equal(last.fan[0].end.x, last.reset.x - 4);
  const roomy = curveDraw(readings({ paces: [pace("recent", { per_hour: 5, at_reset: 100, full_at: "2026-11-19T12:00:00Z" })] }),
                          "recent", 780, TODAY, UTC).fan[0];
  assert.deepEqual([roomy.end.anchor, roomy.end.x], ["middle", roomy.to.x], "one with room keeps its words over its end");
  const old = curveDraw(readings({ now: at("2026-11-20T09:00:00Z") }), "day", 780, TODAY, UTC);
  assert.equal(old.newest.text, "62% used 06:00", "an old reading says when it was read");
  assert.equal(curveDraw(readings({ opened: null, window_minutes: 0 }), "day", 780, TODAY, UTC), null);
});

test("the even line's words never touch the newest reading's, wherever the reading sits", () => {
  // Words' boxes as the page sets them: 11 px type, a character no wider than 7 px.
  const box = (text, x, y, anchor) => {
    const wide = text.length * 7;
    const left = anchor === "end" ? x - wide : anchor === "middle" ? x - wide / 2 : x;
    return { left, right: left + wide, top: y - 11, bottom: y + 3 };
  };
  const apart = (a, b) => a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top;
  const opened = at("2026-11-13T23:00:00Z");
  const resets = at("2026-11-20T23:00:00Z");
  const iso = (t) => new Date(t * 1000).toISOString();
  // A reading at 41% used, 42% of the way through the window, sits where the words
  // first go: they move to the next place on the line.
  const t42 = opened + 0.42 * (resets - opened);
  const there = readings({ now: t42 + 60, at: iso(t42), used_percent: 41,
                           readings: [{ at: iso(t42 - 3600), used_percent: 40 }, { at: iso(t42), used_percent: 41 }],
                           paces: [pace("recent", { per_hour: 1, at_reset: 100, full_at: iso(t42 + 59 * 3600) })] });
  const moved = curveDraw(there, "recent", 780, TODAY, UTC);
  assert.equal(moved.newest.text, "41% used now");
  const usual = curveDraw(readings(), "day", 780, TODAY, UTC);
  assert.notDeepEqual(moved.even.label, usual.even.label, "the words left their first place");
  // Across the window and the percents, at two widths, the two sets of words never touch.
  for (const width of [280, 780]) {
    for (let share = 0.05; share < 1; share += 0.05) {
      for (let used = 2; used <= 98; used += 4) {
        const t = opened + share * (resets - opened);
        const draw = curveDraw(readings({ now: t + 60, at: iso(t), used_percent: used, paces: [],
                                          readings: [{ at: iso(t), used_percent: used }] }), null, width, TODAY, UTC);
        assert.ok(draw.even.label !== null, `the words find a place at ${share}, ${used}%`);
        assert.ok(apart(box(EVEN_WORDS, draw.even.label.x, draw.even.label.y, "end"),
                        box(draw.newest.text, draw.newest.label.x, draw.newest.label.y, "end")),
                  `apart at ${width} px, ${share} of the window, ${used}% used`);
      }
    }
  }
  assert.equal(EVEN_AT[0], 0.42, "the words' first place is where they always went");
});

test("other windows: the harness named once, left, reset and fill times, flat since", () => {
  const lead = window();
  const five = window({ window_minutes: 300, used_percent: 0, resets_at: "2026-11-20T11:05:00Z", opened: null });
  const codex = window({ harness: "codex", limit_id: "codex", used_percent: 58, resets_at: "2026-11-20T22:50:00Z",
                         full_at: "2026-11-20T21:10:00Z" });
  const opus = window({ limit_id: "opus", label: "Weekly Opus", state: "reset", used_percent: null,
                        resets_at: "2026-11-19T21:00:00Z" });
  const rows = otherRows([lead, five, codex, opus], lead, [codex, five]);
  assert.deepEqual(rows, [codex, five, opus]);
  const flat = readings({ harness: "codex", level_since: "2026-11-14T08:00:00Z", at: "2026-11-20T06:00:00Z" });
  const lines = otherLines(rows, new Map([["codex/codex/10080", flat]]), NOW, TODAY, UTC);
  assert.deepEqual(lines.map((line) => [line.name, line.left, line.of, line.when, line.flat]), [
    ["Codex", "42% left", "of the week", "resets 22:50, fills at 21:10", "flat since Sat"],
    ["Claude", "100% left", "of the 5-hour", "resets 11:05", null],
    ["Claude", null, "of the weekly Opus", "reset yesterday 21:00", null],
  ]);
  assert.deepEqual(Object.keys(lines[0].meter).sort(), ["label", "tick", "value"]);
  assert.equal(lines[2].meter, null);
});

test("the path of a window's readings", () => {
  assert.equal(readingsPath(window()), "api/readings?harness=claude&limit_id=plan&minutes=10080");
  assert.equal(readingsPath(window({ window_minutes: null })), null);
});

const sums = (cost, extra = {}) => [{ harness: "claude", cost, output: 1000, requests: 3, complete: true, ...extra }];
const period = (opened, cost, before, extra = {}) => ({ opened, resets_at: opened, open: false, by_harness: sums(cost),
  to_elapsed: sums(before), used_percent: null, ...extra });
const periods = (extra = {}) => ({ now: NOW, harness: "claude", limit_id: "plan", window_minutes: 10080, elapsed_s: 3600,
  periods: [period("2026-11-13T23:00:00Z", 4178, 4178, { open: true, to_elapsed: null }),
            period("2026-11-06T23:00:00Z", 5000, 2713), period("2026-10-30T23:00:00Z", 3000, 1500)],
  usual: null, reason: null, history_days: 8, projected: false, ...extra });

test("the cost figure compares this window with the last at the same point", () => {
  const cost = costFigure(periods());
  assert.equal(cost.caption, "This window so far, Claude");
  assert.equal(cost.figure, "$4,178");
  assert.equal(cost.why, null);
  assert.equal(cost.trend.words, "▲ 54% on last window at this point");
  assert.equal(cost.trend.title, "The last window to the same point: $2,713");
  assert.equal(cost.spark.values, "1500 2713 4178");
  assert.equal(cost.spark.title, null);
  const partial = costFigure(periods({ projected: true, periods: [period("2026-11-13T23:00:00Z", 10, 0,
    { open: true, by_harness: sums(10, { complete: false }) })] }));
  assert.equal(partial.figure, "at least $10.00");
  assert.equal(partial.trend, null);
  assert.equal(partial.spark, null);
  assert.equal(costFigure(periods({ reason: "not the main limit" })), null);
});

// --- under the head ---------------------------------------------------------------------

const sumsOf = (extra = {}) => ({ requests: 1, input: 0, fresh_input: 0, cache_read: 0, cache_write: 0, cache_write_1h: 0,
  output: 0, tokens: 0, unpriced_tokens: 0, unknown_rows: 0, cost: 0, complete: true, harness_cost: null, unknown: [],
  unpriced_models: [], rules: [], ...extra });
const report = (rows, extra = {}) => ({ since: null, until: null, tz: "UTC", filters: [], rows, total: sumsOf(),
  unpriced_models: [], rules: [], index: { passed: true, last_pass: null, note: null }, ...extra });

test("no unpriced notice with no model lacking a price, or before the answer", () => {
  assert.equal(unpricedNotice(null), null);
  assert.equal(unpricedNotice(report([sumsOf({ model: "priced", provenance: [] })])), null);
});

test("one model with no price is one notice: its name, its tokens in the cause, and its Price it", () => {
  const models = report([sumsOf({ model: "local-7b", unpriced_tokens: 535_000, provenance: [] }),
                         sumsOf({ model: "priced", provenance: [] })], { unpriced_models: ["local-7b"] });
  assert.deepEqual(unpricedNotice(models), {
    summary: "local-7b has no price",
    cause: '535k tokens in the last 30 days count as $0, so 30-day totals read "at least".',
    models: [{ model: "local-7b", tokens: "535k tokens", price: "local-7b" }],
  });
  const uncounted = unpricedNotice(report([], { unpriced_models: ["gone"] }));
  assert.equal(uncounted.cause, 'Its tokens in the last 30 days count as $0, so 30-day totals read "at least".');
});

test("several models with no price are one notice that says once what their tokens do, a line each", () => {
  const models = report([sumsOf({ model: "local-7b", unpriced_tokens: 1_200_000, provenance: [] }),
                         sumsOf({ model: "local-3b", unpriced_tokens: 900, provenance: [] })],
                        { unpriced_models: ["local-7b", "local-3b", "gone"] });
  const notice = unpricedNotice(models);
  assert.equal(notice.summary, "3 models have no price");
  assert.equal(notice.cause, 'Their tokens in the last 30 days count as $0, so 30-day totals read "at least".');
  assert.deepEqual(notice.models, [{ model: "local-7b", tokens: "1.20M tokens", price: "local-7b" },
                                   { model: "local-3b", tokens: "900 tokens", price: "local-3b" },
                                   { model: "gone", tokens: null, price: "gone" }]);
});

test("the model of requests that named none keeps its words and has no Price it", () => {
  const alone = unpricedNotice(report([sumsOf({ model: null, unpriced_tokens: 40, provenance: [] })],
                                      { unpriced_models: ["unknown model"] }));
  assert.equal(alone.summary, "unknown model has no price");
  assert.deepEqual(alone.models, [{ model: "unknown model", tokens: null, price: null }]);
  const models = report([sumsOf({ model: "local-7b", unpriced_tokens: 900, provenance: [] }),
                         sumsOf({ model: null, unpriced_tokens: 40, provenance: [] })],
                        { unpriced_models: ["local-7b", "unknown model"] });
  assert.deepEqual(unpricedNotice(models).models.map((one) => [one.model, one.price]),
                   [["local-7b", "local-7b"], ["unknown model", null]]);
});

const rate = (output, cost, complete = true) => ({ output, cost, complete });
const perPercent = (extra = {}) => ({ now: NOW, harness: "claude", limit_id: "plan", window_minutes: 10080,
  opened: "2026-11-13T23:00:00Z", used_percent: 40, at: "2026-11-20T06:00:00Z", spent: rate(20_000_000, 2000),
  typical: rate(500_000, 50), typical_reason: null, low: rate(200_000, 15), high: rate(900_000, 100), range_reason: null,
  climb_count: 3,
  climbs: [{ from: "2026-11-14T10:00:00Z", to: "2026-11-14T12:00:00Z", points: 4, output: 1_200_000, cost: 80, complete: true },
           { from: "2026-11-19T06:00:00Z", to: "2026-11-19T09:00:00Z", points: 5, output: 4_500_000, cost: 500, complete: true },
           { from: "2026-11-20T01:00:00Z", to: "2026-11-20T06:00:00Z", points: 3, output: 600_000, cost: 45, complete: false }],
  left: 60, buys: { typical: rate(30_000_000, 3000), low: rate(12_000_000, 900), high: rate(54_000_000, 6000) },
  note: "The plan counts the whole account; the index this machine.", ...extra });

test("what the rest buys: the window's rate with the range its climbs ran at, and the working", () => {
  const buys = buysModel(perPercent(), TODAY, UTC);
  assert.equal(buys.lead, "60% left buys about");
  assert.equal(buys.rest, " 30.0M output, about $3,000 at API prices, at this window's rate; $900.00 to $6,000 at the rates "
    + "its climbs ran at.");
  assert.equal(buys.working.length, 4);
  assert.equal(buys.working[0], "This window so far: 20.0M output and $2,000 over 40 points: 500k output and $50.00 a point.");
  assert.match(buys.working[3], /^Today 01:00 to today 06:00: 3 points, 600k output, at least \$45\.00$/);
  assert.equal(buys.note, perPercent().note);
  const one = buysModel(perPercent({ climb_count: 1, climbs: [], low: rate(null, null), high: rate(null, null),
    buys: { typical: rate(30_000_000, 3000), low: rate(null, null), high: rate(null, null) } }), TODAY, UTC);
  assert.equal(one.rest, " 30.0M output, about $3,000 at API prices, at this window's rate, from one climb this window.");
  // A figure holding unpriced tokens reads `at least` once, with no `about` before it.
  const bound = buysModel(perPercent({ climb_count: 1, climbs: [], low: rate(null, null), high: rate(null, null),
    buys: { typical: rate(27_400, 0.41, false), low: rate(null, null), high: rate(null, null) } }), TODAY, UTC);
  assert.equal(bound.rest, " 27.4k output, at least $0.41 at API prices, at this window's rate, from one climb this window.");
  assert.equal(buysModel(perPercent({ climb_count: 0, climbs: [] }), TODAY, UTC), null, "no climb, no block");
  assert.equal(buysModel(perPercent({ buys: { typical: rate(null, null), low: rate(null, null), high: rate(null, null) } }),
                         TODAY, UTC), null, "no typical figure, no block");
  assert.equal(buysModel(null, TODAY, UTC), null);
  assert.equal(perPercentPath(window()), "api/per-percent?harness=claude&limit_id=plan&minutes=10080");
});

test("the window's dearest sessions, with the count and cost of all of them", () => {
  const session = (id, cost, extra = {}) => sumsOf({ harness: "claude", session_id: id, name: null, folder: null,
    started: null, known: null, cwd: null, project: null, models: [], first_ts: null, last_ts: null, turns: 0,
    subagent_share: null, context: null, cost, ...extra });
  const top = report([session("a", 334), session(null, 50), session("b", 120, { complete: false })],
                     { count: 12, total: sumsOf({ cost: 4178 }) });
  const dearest = dearestModel(top, (row) => `named ${row.session_id}`);
  assert.deepEqual(dearest.rows, [{ harness: "claude", session: "a", name: "named a", cost: "$334.00" },
                                  { harness: "claude", session: "b", name: "named b", cost: "at least $120.00" }]);
  assert.equal(dearest.foot, "12 sessions, $4,178 in all.");
  assert.equal(dearestModel(report([], { count: 0 }), () => "").foot, null);
  assert.equal(dearestPath("2026-11-13T23:00:00Z"), "api/sessions?since=2026-11-13T23%3A00%3A00Z&top=3");
});

const UTC_DAY = { start: (day) => Date.parse(`${day}T00:00:00Z`) / 1000 };

test("a reset is marked where its time falls across its day's bar", () => {
  const bars = [{ period: "2026-11-13", slot: { x: 0, width: 20 } }, { period: "2026-11-14", slot: { x: 20, width: 20 } }];
  const marks = resetMarks(periods(), bars, UTC_DAY.start, UTC);
  assert.deepEqual(marks, [19.2], "11 PM is 23/24 of the way across the 13th; the older resets are off the chart");
  assert.deepEqual(resetMarks(null, bars, UTC_DAY.start, UTC), []);
});

const project = (key, cost) => sumsOf({ project: key, cwd: `/work/${key}`, models: [], cost });
const day = (period, cost, extra = {}) => sumsOf({ period, model: null, cost, ...extra });

test("the chart by project: the six dearest, then Other per day", () => {
  const places = report([project("a", 5), project("b", 50), project("c", 1), project("d", 9), project("e", 3),
                         project("f", 7), project("g", 2), sumsOf({ project: null, cwd: null, cost: 99 })], { home: "/work" });
  assert.equal(PROJECT_MARKS, 6);
  assert.deepEqual(chartProjects(places, false).map((one) => one.key), ["b", "d", "f", "a", "e", "g"]);
  assert.deepEqual(chartProjects(places, true).slice(0, 2), [{ key: "/work/b", label: "~/b" }, { key: "/work/d", label: "~/d" }]);
  assert.deepEqual(chartProjects(null, false), []);
  const all = report([day("2026-11-19", 10), day("2026-11-19", 5), day("2026-11-20", 4, { complete: false })]);
  const joined = projectReport(all, [{ label: "b", report: report([day("2026-11-19", 12)]) },
                                     { label: "d", report: report([day("2026-11-20", 4)]) }]);
  assert.deepEqual(joined.rows.map((row) => [row.period, row.model, row.cost]),
                   [["2026-11-19", "b", 12], ["2026-11-20", "d", 4], ["2026-11-19", OTHER_KEY, 3]]);
  assert.equal(projectReport(all, [{ label: "b", report: null }]), null, "not drawn until every read is in");
  // Six projects stack each in a part of its own and the rest in `Other`, last, even where
  // the rest costs more than a project.
  const six = ["b", "d", "f", "a", "e", "g"].map((label, i) => ({ label, report: report([day("2026-11-19", 10 - i)]) }));
  const series = modelSeries(projectReport(report([day("2026-11-19", 200)]), six).rows);
  assert.deepEqual(series.map((one) => one.label), ["b", "d", "f", "a", "e", "g", OTHER_MODELS]);
  assert.equal(series[6].key, OTHER_KEY);
});

test("the history's switches, the split off under tokens, and the chart's key", () => {
  const cost = historySwitches("cost", "project", true);
  assert.deepEqual(cost.splits.map((one) => one.label), ["By kind", "By model", "By folder"]);
  assert.equal(cost.off, null);
  assert.equal(historySwitches("tokens", "class", false).off, "Token mode always splits by class");
  assert.equal(historySwitches("cost", "class", false).splits[2].label, "By project");
  const bars = [{ period: "2026-11-13", whole: true, empty: false }, { period: "2026-11-14", whole: false, empty: false }];
  assert.equal(chartKey(periods(), bars, UTC), "Dashed: where a window reset · +? not whole");
  assert.equal(chartKey(periods(), [{ period: "2026-11-20", whole: false, empty: true }], UTC), null,
               "no reset on its days, and an empty day is no bar");
});
