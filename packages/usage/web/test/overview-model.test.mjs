import assert from "node:assert/strict";
import test from "node:test";

import {
  basesOffered, basisLabel, basisShown, costFigure, curveDraw, headModel, otherLines, otherRows, paceWords, periodsPath,
  readingsPath,
} from "../src/overview-model.ts";

const UTC = {
  time: (at) => new Date(at * 1000).toISOString().slice(11, 16),
  day: (at) => new Date(at * 1000).toISOString().slice(0, 10),
};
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
  const old = curveDraw(readings({ now: at("2026-11-20T09:00:00Z") }), "day", 780, TODAY, UTC);
  assert.equal(old.newest.text, "62% used 06:00", "an old reading says when it was read");
  assert.equal(curveDraw(readings({ opened: null, window_minutes: 0 }), "day", 780, TODAY, UTC), null);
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
    [null, null, "of the weekly Opus", "reset yesterday 21:00", null],
  ]);
  assert.equal(lines[0].meter.warn, true);
  assert.equal(lines[2].meter, null);
});

test("paths of a window's readings and periods", () => {
  assert.equal(readingsPath(window()), "api/readings?harness=claude&limit_id=plan&minutes=10080");
  assert.equal(periodsPath(window()), "api/periods?harness=claude&limit_id=plan&minutes=10080&count=13");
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
