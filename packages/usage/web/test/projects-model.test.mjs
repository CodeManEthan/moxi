import assert from "node:assert/strict";
import test from "node:test";

import {
  chartBy, chartedPlaces, chartPath, CHARTS, choiceRange, customDays, dayCosts, dearestFirst, NOTHING_HERE, placeKey, placeName,
  placePatch, placesTable, projectsModel, projectsPaths, rangeChoices, rangeInForce, rangeKeys, rangeTitle, shadeStart,
} from "../src/projects-model.ts";
import { timesFor } from "../../../ui/web/src/times.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const TODAY = "2026-11-20";
const OPENED = "2026-11-14T23:00:00+00:00";
const HOME = "/home/you";

const sums = (extra = {}) => ({ requests: 1, input: 0, fresh_input: 0, cache_read: 0, cache_write: 0,
  cache_write_1h: 0, output: 0, tokens: 100, unpriced_tokens: 0, unknown_rows: 0, cost: 0,
  complete: true, harness_cost: null, unknown: [], unpriced_models: [], rules: [], ...extra });
const place = (project, cwd, cost, extra = {}) => ({ ...sums({ cost }), project, cwd, models: ["m-a"], ...extra });
const answer = (rows, extra = {}) => ({ since: null, until: null, tz: "UTC", filters: [], rows,
  total: sums(), unpriced_models: [], rules: [], index: { passed: true, last_pass: 1, note: null },
  today: TODAY, home: HOME, ...extra });
const day = (period, cost, model = "m-a") => ({ ...sums({ cost }), period, model });

test("the tab's range reads the window since it opened, a preset by its days, all time by none", () => {
  assert.deepEqual(rangeKeys({ kind: "window" }, OPENED, TODAY), [["since", OPENED]]);
  assert.deepEqual(rangeKeys({ kind: "7d" }, OPENED, TODAY), [["since", "2026-11-14"], ["until", TODAY]]);
  assert.deepEqual(rangeKeys({ kind: "all" }, OPENED, TODAY), []);
  assert.deepEqual(rangeKeys({ kind: "custom", since: "2026-10-01", until: "2026-10-03" }, null, TODAY),
                   [["since", "2026-10-01"], ["until", "2026-10-03"]]);
});

// A day of the clock's year is worded without its year: the tests that word one set the clock
// to the year their data speaks of.
const DATE_NOW = Date.parse("2026-11-20T12:00:00Z");

test("This window with no window open is the last 30 days", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  assert.deepEqual(rangeInForce({ kind: "window" }, null), { kind: "30d" });
  assert.deepEqual(rangeKeys({ kind: "window" }, null, TODAY), [["since", "2026-10-22"], ["until", TODAY]]);
  assert.equal(rangeTitle({ kind: "window" }, null, TODAY, UTC), "Last 30 days");
  assert.equal(rangeTitle({ kind: "window" }, OPENED, TODAY, UTC), "This window");
  assert.equal(rangeTitle({ kind: "all" }, OPENED, TODAY, UTC), "All time");
  assert.equal(rangeTitle({ kind: "custom", since: "2026-10-10", until: "2026-11-01" }, OPENED, TODAY, UTC), "Oct 10 to Nov 1");
});

test("the range menu offers This window only while a window is open", () => {
  assert.deepEqual(rangeChoices(OPENED).map((one) => one.key), ["window", "today", "7d", "30d", "90d", "all", "custom"]);
  assert.deepEqual(rangeChoices(null).map((one) => one.key), ["today", "7d", "30d", "90d", "all", "custom"]);
  assert.deepEqual(choiceRange("90d"), { kind: "90d" });
  assert.deepEqual(customDays({ kind: "7d" }, OPENED, TODAY), { since: "2026-11-14", until: TODAY });
  assert.deepEqual(customDays({ kind: "window" }, OPENED, TODAY), { since: "2026-10-22", until: TODAY });
});

test("the reads: the range's places, charted and listed, beside the window; by folder without projects", () => {
  assert.deepEqual(projectsPaths({ kind: "window" }, OPENED, TODAY, false), {
    window: `api/projects?since=${encodeURIComponent(OPENED)}`,
    table: `api/projects?since=${encodeURIComponent(OPENED)}`,
  });
  assert.deepEqual(projectsPaths({ kind: "30d" }, null, TODAY, true), {
    window: null, table: "api/projects?by=folder&since=2026-10-22&until=2026-11-20",
  });
});

test("a place is asked for by its key, a keyless one by its folder, none without a folder", () => {
  assert.equal(placeKey({ project: "atlas", cwd: "/w/atlas" }, false), "atlas");
  assert.equal(placeKey({ project: null, cwd: "/w/loose" }, false), "/w/loose");
  assert.equal(placeKey({ project: "atlas", cwd: "/w/atlas" }, true), "/w/atlas");
  assert.equal(placeKey({ project: null, cwd: null }, false), null);
  assert.equal(chartPath({ project: "atlas", cwd: null }, false, { kind: "7d" }, OPENED, TODAY),
               "api/daily?by=day&since=2026-11-14&until=2026-11-20&project=atlas");
  assert.equal(chartPath({ project: null, cwd: "/w/loose" }, true, { kind: "all" }, OPENED, TODAY),
               "api/daily?by=month&folder=%2Fw%2Floose");
  assert.equal(chartPath({ project: "atlas", cwd: null }, false,
                         { kind: "custom", since: "2026-08-20", until: TODAY }, OPENED, TODAY),
               "api/daily?by=month&since=2026-08-20&until=2026-11-20&project=atlas");
  assert.equal(chartPath({ project: null, cwd: null }, false, { kind: "30d" }, OPENED, TODAY), null);
  assert.deepEqual(placePatch({ project: null, cwd: "/w/loose" }, false), { projects: ["/w/loose"], paths: [] });
  assert.deepEqual(placePatch({ project: null, cwd: "/w/loose" }, true), { paths: ["/w/loose"], projects: [] });
  assert.equal(placePatch({ project: null, cwd: null }, true), null);
});

test("a place is named by its key, else its folder under home, else no folder", () => {
  assert.equal(placeName({ project: "atlas", cwd: `${HOME}/atlas` }, false, HOME), "atlas");
  assert.equal(placeName({ project: null, cwd: `${HOME}/code/loose` }, false, HOME), "~/code/loose");
  assert.equal(placeName({ project: "atlas", cwd: `${HOME}/atlas` }, true, HOME), "~/atlas");
  assert.equal(placeName({ project: null, cwd: "/srv/x" }, true, HOME), "/srv/x");
  assert.equal(placeName({ project: null, cwd: null }, true, HOME), "no folder");
});

test("dearest first, an unpriced place last, then by tokens and name", () => {
  const rows = [place("b", null, 2), place("a", null, null, { tokens: 900 }), place("c", null, 5), place("d", null, 2, { tokens: 50 })];
  assert.deepEqual(dearestFirst(rows, (row) => row.project).map((row) => row.project), ["c", "b", "d", "a"]);
});

test("nine places are charted, the dearest a filter can ask for", () => {
  const rows = Array.from({ length: 12 }, (_, i) => place(`p${i}`, null, i));
  rows.push(place(null, null, 100));
  const charted = chartedPlaces(answer(rows), false);
  assert.equal(charted.length, CHARTS);
  assert.deepEqual(charted.map((row) => row.project), ["p11", "p10", "p9", "p8", "p7", "p6", "p5", "p4", "p3"]);
  assert.deepEqual(chartedPlaces(null, false), []);
});

test("a day's cost sums its models; a day with no row or no price is 0", () => {
  const report = answer([day("2026-11-19", 2), day("2026-11-19", 1.5, "m-b"), day("2026-11-20", null)]);
  assert.deepEqual(dayCosts(report, ["2026-11-18", "2026-11-19", "2026-11-20"]), [0, 3.5, 0]);
});

test("the shade starts on the day the window opened", () => {
  const days = ["2026-11-12", "2026-11-13", "2026-11-14", "2026-11-15", "2026-11-16"];
  assert.equal(shadeStart(OPENED, days, UTC), 0.5);
  assert.equal(shadeStart("2026-11-01T00:00:00Z", days, UTC), 0);
  assert.equal(shadeStart("2026-12-01T00:00:00Z", days, UTC), null);
  assert.equal(shadeStart(null, days, UTC), null);
});

const LAST_30 = answer([place("atlas", `${HOME}/atlas`, 3603, { output: 4e6 }), place(null, `${HOME}/scratch`, 12.5),
                      place("kestrel", `${HOME}/kestrel`, 409, { complete: false, unpriced_tokens: 2e6, unpriced_models: ["m-x"] })]);
const WINDOW = answer([place("atlas", `${HOME}/atlas`, 423, { output: 38.5e6 }), place(null, `${HOME}/scratch`, 0.27, { output: 720 })]);

test("the model: charts follow the 30-day range beside this window, with the range's table", () => {
  const daily = new Map([["atlas", answer([day("2026-11-19", 300), day("2026-11-20", 40)])], ["/home/you/scratch", null]]);
  const model = projectsModel({ range: { kind: "30d" }, opened: OPENED, today: TODAY, folders: false,
                                window: WINDOW, table: LAST_30, daily }, UTC);
  assert.equal(model.chartsHeading, "Projects, each day, Last 30 days");
  assert.equal(model.chartsNote, "shaded: this window. One scale for all.");
  assert.equal(model.days.length, 30);
  assert.deepEqual(model.charts.map((chart) => [chart.name, chart.figure]), [
    ["atlas", "$3,603 in the last 30 days · $423.00 this window"],
    ["kestrel", "at least $409.00 in the last 30 days · $0.00 this window"],
    ["~/scratch", "$12.50 in the last 30 days · $0.27 this window"],
  ]);
  assert.match(model.charts[1].why, /2\.00M tokens have no price \(m-x\)/);
  assert.equal(model.charts[0].values.at(-1), 40);
  assert.equal(model.charts[1].values, null);
  assert.equal(model.top, 300);
  assert.equal(model.shadeFrom, 23 / 29);
  assert.deepEqual(model.charts[2].patch, { projects: [`${HOME}/scratch`], paths: [] });
  assert.equal(model.tableHeading, "Last 30 days, dearest first");
  assert.equal(model.column, "Project");
  assert.deepEqual(model.rows.map((row) => [row.name, row.cost, row.output, row.title]), [
    ["atlas", "$3,603", "4.00M", null], ["kestrel", "at least $409.00", "0", null],
    ["~/scratch", "$12.50", "0", `${HOME}/scratch`],
  ]);
  assert.equal(model.count, "3 in all. Click one to see its sessions.");
  assert.deepEqual(model.chartsTable.columns.map((column) => column.label), ["Day", "atlas", "kestrel", "~/scratch"]);
  assert.deepEqual(model.chartsTable.rows[0].cells, ["2026-11-20", "$40.00", "", ""]);
  assert.deepEqual(model.figures.columns.map((column) => column.label),
                   ["Project", "Folder", "Models", "Requests", "Tokens", "Est. cost"]);
});

test("with no window open: no shade, no window's figure, the table over the last 30 days", () => {
  const model = projectsModel({ range: { kind: "window" }, opened: null, today: TODAY, folders: true,
                                window: null, table: LAST_30, daily: new Map() }, UTC);
  assert.equal(model.chartsHeading, "Folders, each day, Last 30 days");
  assert.equal(model.chartsNote, "One scale for all.");
  assert.equal(model.shadeFrom, null);
  assert.equal(model.charts[0].figure, "$3,603 in the last 30 days");
  assert.equal(model.charts[0].name, "~/atlas");
  assert.equal(model.tableHeading, "Last 30 days, dearest first");
  assert.equal(model.column, "Folder");
  assert.deepEqual(model.rows.map((row) => row.name), ["~/atlas", "~/kestrel", "~/scratch"]);
});

test("until the range's places answer, nothing is charted or listed", () => {
  const model = projectsModel({ range: { kind: "30d" }, opened: OPENED, today: TODAY, folders: false,
                                window: WINDOW, table: null, daily: new Map() }, UTC);
  assert.deepEqual(model.charts, []);
  assert.equal(model.rows, null);
  assert.equal(model.count, null);
});

test("This window's charts count its days from the local day it opened on", () => {
  // Ten hours east of UTC the window opened on Aug 21, the day after its UTC date: 92
  // days to TODAY, which a chart still draws by day.
  const east = timesFor({ zone: "Etc/GMT-10", clock: "24-hour" });
  const opened = "2026-08-20T15:00:00+00:00";
  assert.equal(chartBy({ kind: "window" }, opened, TODAY, east), "day");
  assert.equal(chartBy({ kind: "window" }, opened, TODAY, UTC), "month");
  assert.equal(chartPath({ project: "atlas", cwd: null }, false, { kind: "window" }, opened, TODAY, east),
               `api/daily?by=day&since=${encodeURIComponent(opened)}&project=atlas`);
  const model = projectsModel({ range: { kind: "window" }, opened, today: TODAY, folders: false,
                                window: WINDOW, table: WINDOW, daily: new Map() }, east);
  assert.equal(model.chartsHeading, "Projects, each day, This window");
  assert.equal(model.days.length, 92);
  assert.equal(model.days[0], "2026-08-21");
});

test("the window range charts only the window and does not repeat it as a comparison", () => {
  const model = projectsModel({ range: { kind: "window" }, opened: OPENED, today: TODAY, folders: false,
                                window: WINDOW, table: WINDOW, daily: new Map() }, UTC);
  assert.equal(model.chartsHeading, "Projects, each day, This window");
  assert.equal(model.days.length, 7);
  assert.equal(model.charts[0].figure, "$423.00 this window");
  assert.equal(model.shadeFrom, null);
});

test("a range with nothing in it says so", () => {
  const model = projectsModel({ range: { kind: "today" }, opened: OPENED, today: TODAY, folders: false,
                                window: WINDOW, table: answer([]), daily: new Map() }, UTC);
  assert.deepEqual(model.rows, []);
  assert.equal(model.count, NOTHING_HERE);
  assert.equal(model.figures, null);
  assert.equal(model.tableHeading, "Today, dearest first");
});

test("the figures table names each place's folder and models", () => {
  const table = placesTable(WINDOW, false);
  assert.deepEqual(table.rows.map((row) => row.cells.slice(0, 2)), [["atlas", "~/atlas"], ["", "~/scratch"]]);
  const folders = placesTable(WINDOW, true);
  assert.deepEqual(folders.columns.map((column) => column.label), ["Folder", "Models", "Requests", "Tokens", "Est. cost"]);
});
