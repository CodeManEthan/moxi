import assert from "node:assert/strict";
import test from "node:test";

import {
  checkWords, chipsModel, countPath, filterWords, findOf, findRunning, heldScope, holdScope, listPath, nextTabOrder,
  orderWords, rangeWords, rowWindow, runningReads, runningRow, scopeOf, sentence, sortRows, stepCursor, TAB_PAGE, TAB_ROW,
  TAB_START, tabTable, toggleChecked,
} from "../src/sessions-tab-model.ts";
import { TOP_MAX } from "../src/sessions-model.ts";
import { START } from "../src/filter-model.ts";
import { FIND_MIN, finderPath } from "../src/frame-model.ts";
import { timesFor } from "../../../ui/web/src/times.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const TODAY = "2026-11-08";
const at = (text) => Date.parse(`${text.replace(" ", "T")}:00Z`) / 1000;
const OPENED = "2026-11-06T11:00:00+00:00";

const sums = (extra = {}) => ({ requests: 1, input: 0, fresh_input: 0, cache_read: 0, cache_write: 0,
  cache_write_1h: 0, output: 0, tokens: 0, unpriced_tokens: 0, unknown_rows: 0, cost: 0,
  complete: true, harness_cost: null, unknown: [], unpriced_models: [], rules: [], ...extra });
const row = (extra = {}) => ({ ...sums(), harness: "claude", session_id: "s-1", name: null, folder: "/work/proj-a",
  started: at("2026-11-08 08:52"), known: true, cwd: "/work/proj-a", project: "atlas-api", models: ["opus"],
  first_ts: at("2026-11-08 08:52"), last_ts: at("2026-11-08 10:20"), turns: 3, subagent_share: null, context: null,
  marks: [], marks_reason: null, ...extra });
const MARKS = [{ mark: "1x", tokens: 116000 }, { mark: "1.5x", tokens: 220000 }, { mark: "2x", tokens: 279000 }];
const launched = (entries) => new Map(entries.map(([key, extra = {}]) =>
  [key, { name: "builder", runs: "slot 4", effort: null, project: "atlas-api", cache: null, ...extra }]));

test("the chip held stays while the range is the one it was picked under, and falls to the range otherwise", () => {
  assert.deepEqual(heldScope(), { scope: "window", pinned: START.range });
  const range = { kind: "7d" };
  const held = holdScope("running", range);
  assert.equal(scopeOf(held, range, OPENED, new Map()), "running");
  assert.equal(scopeOf(held, { kind: "7d" }, OPENED, new Map()), null, "a range set again drops the chip");
  assert.equal(scopeOf(held, range, OPENED, null), null, "without launcher");
  assert.equal(scopeOf(held, range, OPENED, undefined), "running", "launcher not in yet");
  const window = holdScope("window", range);
  assert.equal(scopeOf(window, range, OPENED, null), "window");
  assert.equal(scopeOf(window, range, null, null), null, "no window opened");
  assert.equal(scopeOf(window, range, undefined, null), "window", "limits not in yet");
  assert.equal(scopeOf(holdScope(null, range), range, OPENED, null), null);
});

test("the chips: this window with an opening, running with launcher up, the last 30 days always", () => {
  const range = { kind: "30d" };
  assert.deepEqual(chipsModel({ scope: "window", range, opened: OPENED, running: new Map(), counts: { window: 54, running: 2, "30d": 1210 } }),
                   { chips: [{ key: "window", label: "This window 54" }, { key: "running", label: "Running now 2" },
                             { key: "30d", label: "Last 30 days 1,210" }], value: "window" });
  assert.deepEqual(chipsModel({ scope: null, range, opened: null, running: null, counts: {} }),
                   { chips: [{ key: "30d", label: "Last 30 days" }], value: "30d" });
  assert.equal(chipsModel({ scope: null, range: { kind: "7d" }, opened: null, running: null, counts: {} }).value, null);
});

test("the sentence names the scope, the filters and the order", () => {
  const base = { count: 54, lead: { harness: "claude", limit_id: "plan", window_minutes: 10080, label: "week" },
                 opened: OPENED, range: START.range, today: TODAY, state: START, find: null, by: TAB_START, home: null, clock: UTC };
  assert.equal(sentence({ ...base, scope: "running", count: 3 }), "The 3 sessions running now.");
  assert.equal(sentence({ ...base, scope: "window" }), "54 sessions since Claude's week opened Fri 11:00, dearest first.");
  assert.equal(sentence({ ...base, scope: null, count: 1 }), "1 session in the last 30 days, dearest first.");
  assert.equal(sentence({ ...base, scope: null, state: { ...START, harness: "codex", projects: ["a", "b"], model: "gpt-5" },
                          find: "atlas", by: { sort: "started", order: "asc" } }),
               "54 sessions in the last 30 days, in Codex, in 2 projects, on gpt-5, matching \"atlas\", oldest first.");
  assert.equal(sentence({ ...base, scope: null, count: null }), null);
});

// A day of the clock's year is worded without its year: the tests that word one set the clock
// to the year their data speaks of.
const DATE_NOW = Date.parse("2026-11-08T12:00:00Z");

test("ranges, filters and orders in the sentence's words", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  assert.equal(rangeWords({ kind: "today" }, TODAY, UTC), "today");
  assert.equal(rangeWords({ kind: "all" }, TODAY, UTC), "in all time");
  assert.equal(rangeWords({ kind: "custom", since: "2026-11-01", until: "2026-11-01" }, TODAY, UTC), "on Nov 1");
  assert.equal(rangeWords({ kind: "custom", since: "2026-11-01", until: "2026-11-03" }, TODAY, UTC), "from Nov 1 to Nov 3");
  assert.equal(filterWords({ ...START, paths: ["/home/u/code/a"] }, null, "/home/u"), ", in ~/code/a");
  assert.equal(orderWords({ sort: "context", order: "desc" }), "fullest context first");
  assert.deepEqual(nextTabOrder(TAB_START, "cost"), { sort: "cost", order: "asc" });
  assert.deepEqual(nextTabOrder(TAB_START, "context"), { sort: "context", order: "desc" });
});

test("two rows check; a third replaces the oldest; a checked row unchecks", () => {
  const a = { harness: "claude", session: "a" };
  const b = { harness: "claude", session: "b" };
  const c = { harness: "codex", session: "c" };
  assert.deepEqual(toggleChecked(toggleChecked(toggleChecked([], a), b), c), [b, c]);
  assert.deepEqual(toggleChecked([a, b], a), [b]);
  assert.equal(checkWords(0), "A row opens as a tab. Check two to compare.");
  assert.equal(checkWords(1), "1 checked; check one more to compare.");
  assert.equal(checkWords(2), "2 checked");
});

test("the list is read since the window opened with no end, or over the range, with the order and the find", () => {
  const state = { ...START, harness: "codex" };
  assert.equal(listPath(state, TODAY, OPENED, TAB_START, "atlas", 500),
               `api/sessions?since=${encodeURIComponent(OPENED)}&harness=codex&sort=cost&order=desc&q=atlas&top=500`);
  assert.equal(listPath(START, TODAY, null, { sort: "context", order: "asc" }, null, 500, 500),
               "api/sessions?since=2026-10-10&until=2026-11-08&sort=context&order=asc&top=500&skip=500");
  assert.equal(countPath(state, TODAY, "30d", null), "api/sessions?since=2026-10-10&until=2026-11-08&harness=codex&top=1");
  assert.equal(countPath(START, TODAY, "window", null), null);
  assert.equal(countPath(START, TODAY, "window", OPENED), `api/sessions?since=${encodeURIComponent(OPENED)}&top=1`);
});

test("a find is sent from 2 to 200 characters, trimmed", () => {
  assert.equal(findOf(" a "), null);
  assert.equal(findOf(" at "), "at");
  assert.equal(findOf("x".repeat(201)), null);
});

test("Sessions' find and + Open…'s search start at the same length", () => {
  const short = "x".repeat(FIND_MIN - 1);
  const enough = "x".repeat(FIND_MIN);
  assert.equal(findOf(short), null);
  assert.equal(findOf(enough), enough);
  assert.ok(!finderPath(null, TODAY, short).includes("q="));
  assert.ok(finderPath(null, TODAY, enough).includes(`q=${enough}`));
});

test("each running launch is read on its own under the filters but the range; another harness's is not", () => {
  const reads = runningReads(launched([["claude/s-1"], ["codex/s-2"]]), { ...START, harness: "claude", model: "opus" }, TODAY);
  assert.deepEqual(reads, [{ key: "claude/s-1", harness: "claude", session: "s-1",
                             path: "api/session?session=s-1&harness=claude&model=opus" }]);
});

test("a running row is the session's whole read with launcher's project; a read with no row is dropped", () => {
  const report = { since: null, until: null, tz: "UTC", filters: [], unpriced_models: [], rules: [], index: {},
    total: sums({ requests: 12, cost: 2 }), rows: [{ ...sums(), agent: "main", kind: "main", title: null, model: "opus",
      first_ts: at("2026-11-08 08:52"), last_ts: at("2026-11-08 10:20") }],
    context: { tokens: 404000, window: 1000000 }, marks: MARKS, marks_reason: null,
    ref: { harness: "claude", session_id: "s-1", name: null, folder: "/work/proj-a", started: null, known: true } };
  const found = runningRow(report, launched([["claude/s-1"]]).get("claude/s-1"));
  assert.equal(found.project, "atlas-api");
  assert.equal(found.requests, 12);
  assert.deepEqual(found.context, { tokens: 404000, window: 1000000 });
  assert.deepEqual(found.marks, MARKS, "a running row carries the marks its session's read does");
  assert.equal(runningRow({ ...report, rows: [] }, null), null);
});

test("running rows found by typed name, folder or project, and sorted in the tab's order", () => {
  const rows = [row({ session_id: "a", name: "Atlas fix", cost: 1 }), row({ session_id: "b", folder: "/w/kestrel", project: null, cost: 3 }),
                row({ session_id: "c", cost: null })];
  assert.deepEqual(findRunning(rows, "kest").map((one) => one.session_id), ["b"]);
  assert.deepEqual(findRunning(rows, "ATLAS").map((one) => one.session_id), ["a", "c"]);
  assert.deepEqual(sortRows(rows, TAB_START, true).map((one) => one.session_id), ["b", "a", "c"]);
  assert.deepEqual(sortRows(rows, { sort: "cost", order: "asc" }, true).map((one) => one.session_id), ["a", "b", "c"]);
});

test("the table: its columns, Running drawing Requests alone, and Cache and To resume only with a state", () => {
  const facts = { by: TAB_START, today: TODAY, projects: true, home: null, running: false, launched: null, clocks: null,
                  now: at("2026-11-08 12:00"), checked: [{ harness: "claude", session: "s-1" }], clock: UTC };
  const rows = [row({ cost: 4, context: { tokens: 404000, window: 1000000,
                                          resume: { dollars: 3.25, write: "1h", model: "opus", reason: null } } }),
                row({ session_id: "s-2", harness: "codex", cost: 2, output: 12300 }),
                row({ session_id: "s-3", cost: null, complete: false, unpriced_tokens: 500 })];
  const table = tabTable({ ...facts, rows });
  assert.deepEqual(table.columns.map((one) => one.label),
                   ["Session", "Project", "Started", "Active", "Requests", "Output", "Context", "Cost"]);
  assert.equal(table.columns.find((one) => one.key === "cost").arrow, "↓");
  const [first, second, third] = table.rows;
  assert.equal(first.checked, true);
  assert.equal(first.name, "proj-a · started today 08:52");
  assert.equal(first.started, "today 08:52");
  assert.equal(first.active, "1h 28m");
  assert.deepEqual(first.context, { words: "404k", tokens: 404000, window: 1000000, title: "context 40% full of 1.00M",
                                    ticks: null, past: null, warn: false });
  assert.deepEqual(first.cost, { words: "$4.00", fraction: 1, why: null });
  assert.equal(second.cost.fraction, 0.5);
  assert.equal(third.cost.words, "no price");
  assert.equal(third.cost.fraction, null, "an unpriced session draws no cost meter");
  assert.equal(second.badge.text, "codex");
  assert.equal(second.output, "12.3k");
  assert.equal(first.cache, null);

  const clocks = new Map([["claude/s-1", { session: "s-1", harness: "claude", kind: "cold", last_request: at("2026-11-08 02:00"),
    ttl: 3600, warn_before: 300, seen_at: at("2026-11-08 11:00"), stale_after: 120, code: null }]]);
  const cached = tabTable({ ...facts, rows, clocks });
  assert.deepEqual(cached.columns.slice(-2).map((one) => one.label), ["Cache", "To resume"]);
  assert.equal(cached.rows[0].cache, "cold 9 h");
  assert.deepEqual(cached.rows[0].resume.text, "$3.25");
  assert.equal(cached.rows[1].cache, null);

  const run = tabTable({ ...facts, rows: rows.slice(0, 1), running: true, clocks,
    launched: launched([["claude/s-1", { cache: { state: "warm", until: at("2026-11-08 12:56"), estimated: false } }]]) });
  assert.deepEqual(run.columns.map((one) => one.label),
                   ["Session", "Project", "Started", "Requests", "Context", "Cost", "Cache", "To resume"]);
  assert.equal(run.rows[0].name, "builder");
  assert.equal(run.rows[0].cache, "warm 56 m more");
  assert.equal(run.rows[0].resume.text, "no cost", "the Cache cell beside it says warm");
});

test("a row's context bar ticks at each of the session's marks, with past 2× naming the highest passed", () => {
  const facts = { by: TAB_START, today: TODAY, projects: true, home: null, running: false, launched: null, clocks: null,
                  now: at("2026-11-08 12:00"), checked: [], clock: UTC };
  const context = (tokens, window = 1000000) => ({ tokens, window, resume: { dollars: null, write: "5m", model: null, reason: null } });
  const rows = [row({ session_id: "past", context: context(404000), marks: MARKS }),
                row({ session_id: "half", context: context(230000), marks: MARKS }),
                row({ session_id: "under", context: context(90000), marks: MARKS }),
                row({ session_id: "none", context: context(404000), marks_reason: "no model is known for the session" }),
                row({ session_id: "small", context: context(240000, 250000), marks: MARKS }),
                row({ session_id: "nowindow", context: { ...context(404000), window: null }, marks: MARKS })];
  const [past, half, under, none, small, nowindow] = tabTable({ ...facts, rows }).rows.map((one) => one.context);
  assert.deepEqual(past, { words: "404k", tokens: 404000, window: 1000000, ticks: "116000 220000 279000", past: "past 2×",
                           warn: true, title: "context 40% full of 1.00M; restart marks 1× 116k, 1.5× 220k, 2× 279k" });
  assert.deepEqual([half.past, half.warn], ["past 1.5×", false]);
  assert.deepEqual([under.past, under.warn, under.ticks], [null, false, "116000 220000 279000"]);
  assert.deepEqual([none.past, none.warn, none.ticks, none.title], [null, false, null, "context 40% full of 1.00M"],
                   "a session with no marks draws none and says nothing in their place");
  assert.equal(small.ticks, "116000 220000", "a mark past the window has no tick");
  assert.deepEqual([nowindow.window, nowindow.ticks, nowindow.past, nowindow.title],
                   [null, null, "past 2×", "restart marks 1× 116k, 1.5× 220k, 2× 279k"]);
});

test("j and k, and the arrow keys, step the cursor within the rows", () => {
  assert.equal(stepCursor(0, "j", 3), 1);
  assert.equal(stepCursor(2, "j", 3), 2);
  assert.equal(stepCursor(0, "k", 3), 0);
  assert.equal(stepCursor(1, "x", 3), 1);
  assert.equal(stepCursor(0, "ArrowDown", 3), 1);
  assert.equal(stepCursor(2, "ArrowDown", 3), 2);
  assert.equal(stepCursor(2, "ArrowUp", 3), 1);
  assert.equal(stepCursor(0, "ArrowUp", 3), 0);
  assert.equal(stepCursor(0, "ArrowLeft", 3), 0);
  assert.equal(stepCursor(0, "j", 0), 0);
});

test("the list reads 500 rows at a time, the most one read sends", () => {
  assert.equal(TAB_PAGE, 500);
  assert.equal(TAB_PAGE, TOP_MAX);
  assert.match(listPath(START, TODAY, null, TAB_START, null, TAB_PAGE), /&top=500$/);
  assert.match(listPath(START, TODAY, null, TAB_START, null, TAB_PAGE, 500), /&top=500&skip=500$/);
});

test("the box draws the rows in view and a few more, and says when the end is near", () => {
  const { height, overscan, prefetch } = TAB_ROW;
  // At the top of 500 rows in a 400 px box: the ten in view and the overscan below them.
  const top = rowWindow(500, 0, 400);
  assert.deepEqual(top, { start: 0, end: 10 + overscan * 2, above: 0, below: (500 - 10 - overscan * 2) * height, near: false });
  // Scrolled to row 200: the overscan above it too, and the pads keep the box as tall as every row.
  const mid = rowWindow(500, 200 * height, 400);
  assert.equal(mid.start, 200 - overscan);
  assert.equal(mid.end, mid.start + 10 + overscan * 2);
  assert.equal(mid.above + (mid.end - mid.start) * height + mid.below, 500 * height);
  assert.equal(mid.near, false);
  // At the bottom the last row is drawn and the next page is due.
  const end = rowWindow(500, 500 * height - 400, 400);
  assert.equal(end.end, 500);
  assert.equal(end.below, 0);
  assert.equal(end.near, true);
  // Within `prefetch` rows of the end counts as near; one more row away does not.
  const viewRows = 10 + overscan * 2;
  const justNear = 500 - prefetch - viewRows + overscan;
  assert.equal(rowWindow(500, justNear * height, 400).near, true);
  assert.equal(rowWindow(500, (justNear - 1) * height, 400).near, false);
  // A short list draws every row and is at its end.
  assert.deepEqual(rowWindow(5, 0, 400), { start: 0, end: 5, above: 0, below: 0, near: true });
  assert.deepEqual(rowWindow(0, 0, 400), { start: 0, end: 0, above: 0, below: 0, near: true });
});

test("a scroll held from a longer list never leaves the box empty", () => {
  const win = rowWindow(30, 400 * TAB_ROW.height, 400);
  assert.equal(win.end, 30);
  assert.ok(win.end - win.start >= 10, `${win.start}..${win.end}`);
  assert.equal(win.above + (win.end - win.start) * TAB_ROW.height + win.below, 30 * TAB_ROW.height);
});

test("the box measures in the height a drawn row was found to be", () => {
  // Rows that wrap on a phone, 64 px each: fewer fit the box, and the pads follow.
  const win = rowWindow(500, 100 * 64, 560, 64);
  assert.equal(win.start, 100 - TAB_ROW.overscan);
  assert.equal(win.end, win.start + Math.ceil(560 / 64) + TAB_ROW.overscan * 2);
  assert.equal(win.above, win.start * 64);
  assert.equal(win.below, (500 - win.end) * 64);
  // No measure yet, or no viewport yet, falls back to the defaults.
  assert.deepEqual(rowWindow(500, 0, 0, 0), rowWindow(500, 0, TAB_ROW.box));
});

test("the range menu while a chip holds, and the selects drawn from the filter line's menus", async () => {
  const { modelSelect, placePick, placeSelect, scopedRange } = await import("../src/sessions-tab-model.ts");
  const range = { key: "range", label: "Range", value: "last 30 days", set: false,
    items: [{ key: "30d", label: "Last 30 days", figure: null, picked: true, several: false, ruled: false, patch: { range: { kind: "30d" } } }] };
  const held = scopedRange(range, "window");
  assert.equal(held.value, "this window");
  assert.equal(held.items[0].picked, false);
  assert.equal(scopedRange(range, null), range);
  const item = (key, label, picked, patch) => ({ key, label, figure: null, picked, several: key !== "", ruled: false, patch });
  const place = { key: "place", label: "Project", value: "2 projects", set: true,
    items: [item("", "All projects", false, { projects: [], paths: [] }), item("a", "a", true, { projects: ["b"], paths: [] }),
            item("b", "b", true, { projects: ["a"], paths: [] }), item("c", "c", false, { projects: ["a", "b", "c"], paths: [] })] };
  assert.deepEqual(placeSelect(place), { label: "Project", value: "", several: "2 projects",
    choices: [{ key: "", label: "Every project" }, { key: "a", label: "a" }, { key: "b", label: "b" }, { key: "c", label: "c" }] });
  const state = { ...START, projects: ["a", "b"] };
  assert.deepEqual(placePick(state, place, "c"), { projects: ["c"], paths: [] });
  assert.deepEqual(placePick(state, place, ""), { projects: [], paths: [] });
  const folders = { ...place, label: "Folder", value: "All folders",
    items: [item("", "All folders", true, { paths: [], projects: [] }), item("/w/a", "~/a", false, { paths: ["/w/a"], projects: [] }),
            { ...item("project:k", "k", false, { projects: ["k"], paths: [] }) }] };
  assert.equal(placeSelect(folders).choices[0].label, "Every folder");
  assert.deepEqual(placePick(START, folders, "/w/a"), { paths: ["/w/a"], projects: [] });
  assert.deepEqual(placePick(START, folders, "project:k"), { projects: ["k"], paths: [] });
  const model = { key: "model", label: "Model", value: "opus", set: true,
    items: [item("", "all", false, { model: "" }), item("opus", "opus", true, { model: "opus" })] };
  assert.deepEqual(modelSelect(model), { label: "Model", value: "opus", several: null,
    choices: [{ key: "", label: "Every model" }, { key: "opus", label: "opus" }] });
});
