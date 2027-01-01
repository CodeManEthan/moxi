import assert from "node:assert/strict";
import test from "node:test";

import {
  allTimePath, chartPath, chartTermsPath, customRange, figuresPath, filtered, filterLine, heatPath, heldState, holdState,
  modelsPath, modelsSectionPath, placesPath, placesSectionPath, START, stateKeys, tilde, watchState,
} from "../src/filter-model.ts";
const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
import { timesFor } from "../../../ui/web/src/times.ts";

const TODAY = "2026-11-08";
const state = (extra = {}) => ({ ...START, ...extra });

const sums = (extra = {}) => ({ requests: 1, input: 0, fresh_input: 0, cache_read: 0, cache_write: 0,
  cache_write_1h: 0, output: 0, tokens: 0, unpriced_tokens: 0, unknown_rows: 0, cost: 0,
  complete: true, harness_cost: null, unknown: [], unpriced_models: [], rules: [], ...extra });
const report = (rows, extra = {}) => ({ since: null, until: null, tz: "UTC", filters: [], rows,
  total: sums({ cost: rows.reduce((total, row) => total + (row.cost ?? 0), 0) }), unpriced_models: [], rules: [],
  index: { passed: false, last_pass: null, note: null }, today: TODAY, ...extra });
const day = (period, cost) => ({ ...sums({ cost }), period, model: "m-a" });
const lane = (name, files) => ({ lane: name, harness: name, state: "online", reason: null, root: null,
  files, held: 0, held_reasons: [], requests: files });
const facts = (extra = {}) => ({ state: state(), today: TODAY, figures: null, allTime: null, places: null,
  folders: false, models: null, lanes: null, ...extra });
const labels = (menu) => menu.items.map((item) => item.label);

test("the page opens on the last 30 days, by cost split by class, with no filter", () => {
  assert.deepEqual(START, { range: { kind: "30d" }, projects: [], paths: [], harness: "", model: "", measure: "cost",
                           split: "class" });
  assert.equal(filtered(START), false);
  assert.equal(filtered(state({ model: "m-a" })), true);
});

test("the held state is changed in one place and every watcher is told", () => {
  const seen = [];
  const stop = watchState((now) => seen.push(now.range.kind));
  holdState({ range: { kind: "7d" } });
  assert.equal(heldState().range.kind, "7d");
  holdState({ projects: ["proj-a"] });
  holdState({ paths: ["/work/proj-b"] });
  assert.deepEqual([heldState().projects, heldState().paths], [[], ["/work/proj-b"]]);
  holdState({ projects: ["proj-a"] });
  assert.deepEqual([heldState().projects, heldState().paths], [["proj-a"], []]);
  stop();
  holdState({ ...START });
  assert.deepEqual(seen, ["7d", "7d", "7d", "7d"]);
  assert.deepEqual(heldState(), START);
});

test("a report is asked with the range's days and each filter that is set", () => {
  assert.deepEqual(stateKeys(state(), TODAY), [["since", "2026-10-10"], ["until", TODAY]]);
  const all = state({ range: { kind: "all" }, harness: "codex", projects: ["proj-a"], model: "m-a" });
  assert.deepEqual(stateKeys(all, TODAY), [["harness", "codex"], ["project", "proj-a"], ["model", "m-a"]]);
  assert.deepEqual(stateKeys(state({ paths: ["/work/proj-b"] }), TODAY, ["since", "until"]), [["folder", "/work/proj-b"]]);
  const custom = state({ range: { kind: "custom", since: "2026-10-01", until: "2026-10-03" } });
  assert.deepEqual(stateKeys(custom, TODAY), [["since", "2026-10-01"], ["until", "2026-10-03"]]);
});

test("the chart is asked by day, and by month for all time and past 92 days", () => {
  assert.equal(chartPath(state(), TODAY), "api/daily?by=day&since=2026-10-10&until=2026-11-08");
  assert.equal(chartPath(state({ range: { kind: "today" }, harness: "claude" }), TODAY),
               "api/daily?by=day&since=2026-11-08&until=2026-11-08&harness=claude");
  assert.equal(chartPath(state({ range: { kind: "all" } }), TODAY), "api/daily?by=month");
  assert.equal(chartPath(state({ range: { kind: "custom", since: "2026-08-08", until: TODAY } }), TODAY),
               "api/daily?by=month&since=2026-08-08&until=2026-11-08");
  assert.equal(chartPath(state({ range: { kind: "custom", since: "2026-08-09", until: TODAY } }), TODAY),
               "api/daily?by=day&since=2026-08-09&until=2026-11-08");
});

test("the chart's token classes are asked of the terms by the chart's own period and filters", () => {
  assert.equal(chartTermsPath(state({ harness: "claude", model: "m-a" }), TODAY),
               "api/terms?by=day&since=2026-10-10&until=2026-11-08&harness=claude&model=m-a");
  assert.equal(chartTermsPath(state({ range: { kind: "all" } }), TODAY), "api/terms?by=month");
});

test("the heat map is asked for the 53 weeks to today whatever the range, under the place filter alone", () => {
  // The heat map follows the place filter alone.
  assert.equal(heatPath(state({ range: { kind: "7d" }, harness: "claude", model: "m-a", projects: ["atlas"] }), TODAY),
               "api/daily?by=day&since=2025-11-03&until=2026-11-08&project=atlas");
  assert.equal(heatPath(state({ range: { kind: "all" } }), TODAY), "api/daily?by=day&since=2025-11-03&until=2026-11-08");
});

test("the menu's figures have a read of their own only while a filter is set", () => {
  assert.equal(figuresPath(state({ range: { kind: "7d" } }), TODAY), null);
  assert.equal(figuresPath(state({ range: { kind: "7d" }, projects: ["proj-a"] }), TODAY),
               "api/daily?since=2026-08-11&until=2026-11-08&project=proj-a");
  assert.equal(allTimePath(state()), "api/daily?by=month");
  assert.equal(allTimePath(state({ range: { kind: "7d" }, model: "m-a" })), "api/daily?by=month&model=m-a");
});

test("a filter's list is read under the range and the other filters, never its own", () => {
  const set = state({ harness: "codex", projects: ["proj-a"], model: "m-a" });
  assert.equal(placesPath(set, TODAY, false), "api/projects?since=2026-10-10&until=2026-11-08&harness=codex&model=m-a");
  assert.equal(placesPath(state({ paths: ["/work/proj-b"] }), TODAY, true),
               "api/projects?by=folder&since=2026-10-10&until=2026-11-08");
  assert.equal(modelsPath(set, TODAY), "api/models?since=2026-10-10&until=2026-11-08&harness=codex&project=proj-a");
});

test("a section is read under the range and every filter, its own among them", () => {
  const set = state({ harness: "codex", projects: ["proj-a"], model: "m-a" });
  assert.equal(placesSectionPath(set, TODAY, false),
               "api/projects?since=2026-10-10&until=2026-11-08&harness=codex&project=proj-a&model=m-a");
  assert.equal(placesSectionPath(state({ paths: ["/work/proj-b"] }), TODAY, true),
               "api/projects?by=folder&since=2026-10-10&until=2026-11-08&folder=%2Fwork%2Fproj-b");
  assert.equal(modelsSectionPath(set, TODAY),
               "api/models?since=2026-10-10&until=2026-11-08&harness=codex&project=proj-a&model=m-a");
  // With no filter of its own set, a section's read is its filter's list.
  assert.equal(placesSectionPath(state(), TODAY, false), placesPath(state(), TODAY, false));
  assert.equal(modelsSectionPath(state(), TODAY), modelsPath(state(), TODAY));
});

test("the Range menu: four presets with their figures, the two days, then all time", () => {
  const figures = report([day(TODAY, 19.54), day("2026-11-05", 3), day("2026-10-20", 5), day("2026-09-01", 7)]);
  const line = filterLine(facts({ figures }), UTC);
  assert.deepEqual([line.range.label, line.range.value, line.range.set], ["Range", "last 30 days", false]);
  assert.deepEqual(line.range.items.map((item) => [item.label, item.figure, item.picked, item.ruled]), [
    ["Today", "$19.54", false, false], ["Last 7 days", "$22.54", false, false],
    ["Last 30 days", "$27.54", true, false], ["Last 90 days", "$34.54", false, false],
    ["From … to …", null, false, true], ["All time", null, false, false]]);
  assert.deepEqual(line.range.items.map((item) => item.patch), [
    { range: { kind: "today" } }, { range: { kind: "7d" } }, { range: { kind: "30d" } }, { range: { kind: "90d" } },
    null, { range: { kind: "all" } }]);
  const month = { ...day("2026-01", 40) };
  const all = filterLine(facts({ state: state({ range: { kind: "all" } }), figures, allTime: report([month]) }), UTC);
  assert.deepEqual([all.range.value, all.range.set], ["all time", true]);
  assert.deepEqual(all.range.items.at(-1), { key: "all", label: "All time", figure: "$40.00", picked: true, ruled: false, several: false,
                                             patch: { range: { kind: "all" } } });
  // Until its report answers a figure is absent.
  assert.deepEqual(filterLine(facts(), UTC).range.items.map((item) => item.figure), [null, null, null, null, null, null]);
});

// A day of the clock's year is worded without its year: the tests that word one set the clock
// to the year their data speaks of.
const DATE_NOW = Date.parse("2026-11-08T12:00:00Z");

test("the two days open on the range in force and make a range only in order", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  assert.deepEqual(filterLine(facts(), UTC).custom, { from: "From", to: "to", act: "Set", since: "2026-10-10", until: TODAY });
  const all = filterLine(facts({ state: state({ range: { kind: "all" } }) }), UTC);
  assert.deepEqual([all.custom.since, all.custom.until], ["2026-10-10", TODAY]);
  assert.deepEqual(customRange("2026-10-01", "2026-10-03"), { kind: "custom", since: "2026-10-01", until: "2026-10-03" });
  assert.deepEqual(customRange("2026-10-03", "2026-10-03"), { kind: "custom", since: "2026-10-03", until: "2026-10-03" });
  assert.equal(customRange("2026-10-04", "2026-10-03"), null);
  assert.equal(customRange("", "2026-10-03"), null);
  const custom = filterLine(facts({ state: state({ range: { kind: "custom", since: "2026-10-01", until: "2026-10-03" } }) }), UTC);
  assert.deepEqual([custom.range.value, custom.range.set], ["Oct 1 to Oct 3", true]);
  assert.equal(custom.range.items[4].picked, true);
});

test("Project lists the range's projects after All projects, and is absent until they are read", () => {
  assert.equal(filterLine(facts(), UTC).place, null);
  const places = report([{ ...sums(), project: "proj-a", cwd: "/work/proj-a", models: [] },
                         { ...sums(), project: null, cwd: "/work/loose", models: [] },
                         { ...sums(), project: "proj-b", cwd: "/work/proj-b", models: [] }], { home: "/work" });
  const line = filterLine(facts({ places }), UTC);
  assert.deepEqual([line.place.label, line.place.value, line.place.set], ["Project", "All projects", false]);
  assert.deepEqual(labels(line.place), ["All projects", "proj-a", "proj-b"]);
  assert.deepEqual(line.place.items[1].patch, { projects: ["proj-a"], paths: [] });
  assert.deepEqual(line.place.items[0], { key: "", label: "All projects", figure: null, picked: true, ruled: false, several: false,
                                          patch: { projects: [], paths: [] } });
  // One that is set leads the list when the range no longer holds it, and shows before the list
  // answers; the button counts it.
  const set = filterLine(facts({ state: state({ projects: ["proj-c"] }), places }), UTC);
  assert.deepEqual([set.place.value, set.place.set, labels(set.place)], ["1 project", true, ["All projects", "proj-c", "proj-a", "proj-b"]]);
  assert.deepEqual(set.place.items.map((item) => item.picked), [false, true, false, false]);
  assert.deepEqual(labels(filterLine(facts({ state: state({ projects: ["proj-c"] }) }), UTC).place), ["All projects", "proj-c"]);
  // A folder set while the filter is by project: the folder is what it says, the projects stay to pick.
  const folder = filterLine(facts({ state: state({ paths: ["/work/loose"] }), places }), UTC);
  assert.deepEqual([folder.place.label, folder.place.value, labels(folder.place)],
                   ["Project", "1 folder", ["All projects", "~/loose", "proj-a", "proj-b"]]);
  assert.deepEqual(folder.place.items[2].patch, { projects: ["proj-a"], paths: [] });
});

test("without projects the filter is Folder, each folder written whole from the home folder", () => {
  const places = report([{ ...sums(), project: null, cwd: "/home/alice/code/proj-a", models: [] },
                         { ...sums(), project: null, cwd: "/srv/proj-b", models: [] },
                         { ...sums(), project: null, cwd: null, models: [] }], { home: "/home/alice" });
  const line = filterLine(facts({ places, folders: true }), UTC);
  assert.deepEqual([line.place.label, line.place.value], ["Folder", "All folders"]);
  assert.deepEqual(labels(line.place), ["All folders", "~/code/proj-a", "/srv/proj-b"]);
  assert.deepEqual(line.place.items[1].patch, { paths: ["/home/alice/code/proj-a"], projects: [] });
  const set = filterLine(facts({ state: state({ paths: ["/srv/proj-b"] }), places, folders: true }), UTC);
  assert.deepEqual([set.place.value, set.place.set], ["1 folder", true]);
  assert.equal(tilde("/home/alice", "/home/alice/"), "~");
  assert.equal(tilde("/home/alicia/x", "/home/alice"), "/home/alicia/x");
  assert.equal(tilde("/work/x", null), "/work/x");
});

test("a Windows folder is written with slashes, and with a tilde under its home whatever the case", () => {
  assert.equal(tilde("C:\\Users\\alice\\code\\proj-a", "C:\\Users\\Alice"), "~/code/proj-a");
  assert.equal(tilde("C:\\Users\\alice\\code\\proj-a\\", "C:\\Users\\alice\\"), "~/code/proj-a/");
  assert.equal(tilde("c:\\users\\alice", "C:\\Users\\Alice"), "~");
  assert.equal(tilde("C:/Users/alice/x", "C:\\Users\\alice"), "~/x");
  assert.equal(tilde("C:\\Users\\alicia\\x", "C:\\Users\\alice"), "C:/Users/alicia/x");
  assert.equal(tilde("D:\\work\\x", "C:\\Users\\alice"), "D:/work/x");
  assert.equal(tilde("\\\\server\\share\\x", "C:\\Users\\alice"), "//server/share/x");
  assert.equal(tilde("C:\\work\\x", null), "C:/work/x");
  assert.equal(tilde("C:\\work\\x", "/home/alice"), "C:/work/x");
  assert.equal(tilde("/home/alice/x", "C:\\Users\\alice"), "/home/alice/x");
  assert.equal(tilde("/home/alice/a\\b", "/home/alice"), "~/a\\b");
});

test("Harness and Model show only with more than one to choose, or when one is set", () => {
  const models = (...ids) => report(ids.map((model) => ({ ...sums(), model, provenance: [] })));
  const one = filterLine(facts({ lanes: [lane("claude", 3), lane("codex", 0)], models: models("m-a", null) }), UTC);
  assert.deepEqual([one.harness, one.model], [null, null]);
  const two = filterLine(facts({ lanes: [lane("codex", 2), lane("claude", 3), lane("opencode", 0)], models: models("m-a", "m-b") }), UTC);
  assert.deepEqual([two.harness.label, two.harness.value, two.harness.set, labels(two.harness)],
                   ["Harness", "all", false, ["all", "Claude", "Codex"]]);
  assert.deepEqual(two.harness.items[2].patch, { harness: "codex" });
  assert.deepEqual([two.model.label, two.model.value, labels(two.model)], ["Model", "all", ["all", "m-a", "m-b"]]);
  assert.deepEqual(two.model.items[1].patch, { model: "m-a" });
  const set = filterLine(facts({ state: state({ harness: "claude", model: "m-z" }), lanes: [lane("claude", 3)],
                                 models: models("m-a") }), UTC);
  assert.deepEqual([set.harness.value, set.harness.set, labels(set.harness)], ["Claude", true, ["all", "Claude"]]);
  assert.deepEqual([set.model.value, set.model.set, labels(set.model)], ["m-z", true, ["all", "m-z", "m-a"]]);
  // Set before the status or the models have answered.
  const early = filterLine(facts({ state: state({ harness: "codex" }) }), UTC);
  assert.deepEqual([labels(early.harness), early.model], [["all", "Codex"], null]);
});

test("Cost / Tokens says which one the chart shows", () => {
  assert.deepEqual(filterLine(facts(), UTC).measures, [{ key: "cost", label: "Cost", picked: true },
                                                  { key: "tokens", label: "Tokens", picked: false }]);
  assert.deepEqual(filterLine(facts({ state: state({ measure: "tokens" }) }), UTC).measures.map((m) => m.picked), [false, true]);
});

test("By class / By model says what the chart by cost is stacked by, and is off under Tokens", () => {
  assert.deepEqual(filterLine(facts(), UTC).splits, [{ key: "class", label: "By class", picked: true, off: null },
                                                { key: "model", label: "By model", picked: false, off: null }]);
  const tokens = filterLine(facts({ state: state({ measure: "tokens", split: "model" }) }), UTC).splits;
  assert.deepEqual(tokens.map((split) => [split.picked, split.off]),
                   [[false, "Token mode always splits by class"], [true, "Token mode always splits by class"]]);
});

test("no read and no line throws while no day is held", () => {
  const filteredState = state({ range: { kind: "7d" }, model: "m-a" });
  assert.equal(allTimePath(filteredState), "api/daily?by=month&model=m-a");
  assert.deepEqual(stateKeys(filteredState, ""), [["since", ""], ["until", ""], ["model", "m-a"]]);
  assert.deepEqual(stateKeys(filteredState, "", ["since", "until"]), [["model", "m-a"]]);
  assert.equal(chartPath(state(), ""), "api/daily?by=day&since=&until=");
  assert.equal(figuresPath(filteredState, ""), "api/daily?since=&until=&model=m-a");
  const line = filterLine(facts({ today: "", figures: report([day(TODAY, 2)], { today: "" }) }), UTC);
  assert.deepEqual(line.range.items.map((item) => item.figure), [null, null, null, null, null, null]);
  assert.deepEqual([line.custom.since, line.custom.until], ["", ""]);
});

test("Project picks several: each entry adds itself or takes itself away, and the button counts them", () => {
  const places = report([{ ...sums(), project: "proj-a", cwd: "/work/proj-a", models: [] },
                         { ...sums(), project: "proj-b", cwd: "/work/proj-b", models: [] },
                         { ...sums(), project: "proj-c", cwd: "/work/proj-c", models: [] }], { home: "/work" });
  const none = filterLine(facts({ places }), UTC);
  assert.deepEqual(none.place.items.map((item) => item.several), [false, true, true, true]);
  assert.deepEqual(none.place.items[1].patch, { projects: ["proj-a"], paths: [] });
  const one = filterLine(facts({ state: state({ projects: ["proj-a"] }), places }), UTC);
  assert.deepEqual(one.place.items[2].patch, { projects: ["proj-a", "proj-b"], paths: [] });
  const two = filterLine(facts({ state: state({ projects: ["proj-a", "proj-b"] }), places }), UTC);
  assert.deepEqual([two.place.value, two.place.set], ["2 projects", true]);
  assert.deepEqual(two.place.items.map((item) => item.picked), [false, true, true, false]);
  assert.deepEqual(two.place.items[1].patch, { projects: ["proj-b"], paths: [] });
  assert.deepEqual(two.place.items[0].patch, { projects: [], paths: [] });
  assert.deepEqual(stateKeys(state({ range: { kind: "all" }, projects: ["proj-a", "proj-b"] }), TODAY),
                   [["project", "proj-a\nproj-b"]]);
  const paths = filterLine(facts({ state: state({ paths: ["/work/proj-a", "/srv/x"] }), places, folders: true }), UTC);
  assert.deepEqual([paths.place.label, paths.place.value], ["Folder", "2 folders"]);
  assert.deepEqual(stateKeys(state({ range: { kind: "all" }, paths: ["/work/proj-a", "/srv/x"] }), TODAY),
                   [["folder", "/work/proj-a\n/srv/x"]]);
  holdState({ projects: ["proj-a", "proj-b"] });
  holdState({ paths: ["/srv/x"] });
  assert.deepEqual([heldState().projects, heldState().paths], [[], ["/srv/x"]]);
  holdState({ ...START });
});
