import assert from "node:assert/strict";
import test from "node:test";

import { timesFor } from "../../../../packages/ui/web/src/times.ts";
import {
  allProjectsLabel, DEFAULT_TILES, homeProjectsView, LAUNCHES_PATH, MAX_TILES, newestActivity,
  parseLauncherLaunches, parseLauncherRunning, PIN_KIND, pinnedFirst, projectTiles, RUNNING_PATH, tilesThatFit,
  withLauncherActivity,
} from "../src/home-projects-model.ts";
import { addNameLine, emptyForm, folderFilled, folderHint, keyTyped, rootTyped } from "../src/views.ts";

const TIMES = timesFor({ zone: "UTC", clock: "12-hour" });
const NOW = Date.parse("2026-12-24T17:00:00Z") / 1000;

const KINDS = {
  found: [
    { name: "project", doc: "code", module: "projects", mint: "git" },
    { name: "agent", doc: "agent home", module: "projects", mint: "git" },
    { name: "topic", doc: "a subject", module: "notes", mint: "dir" },
    { name: "shelf", doc: "made elsewhere", module: "shelves", mint: "refuse" },
  ],
  broken: [],
};

// -- AddForm auto-fill via /api/folder & folder hint -------------------------------------------

test("AddForm fills Name from /api/folder's checked key and clears on invalid folders", () => {
  let form = emptyForm("project");
  assert.equal(form.named, false);
  form = rootTyped(form, "/home/you/code/first-app");
  assert.equal(form.key, "");
  form = folderFilled(form, { key: "first-app" });
  assert.equal(form.key, "first-app");
  assert.equal(addNameLine(form, { key: "first-app", taken: false }),
               "Taken from the folder. Change it if you like.");

  // Folders whose last segment fails rules.check_key (My Project, .config) give key: null.
  form = rootTyped(form, "/home/you/code/My Project");
  form = folderFilled(form, { key: null });
  assert.equal(form.key, "");
  assert.equal(addNameLine(form, { key: null, taken: null }), "");

  form = rootTyped(form, "/home/you/.config");
  form = folderFilled(form, { key: null });
  assert.equal(form.key, "");

  // Emptying the folder clears an auto-filled name.
  form = folderFilled(rootTyped(form, "/home/you/code/win-app"), { key: "win-app" });
  assert.equal(form.key, "win-app");
  form = rootTyped(form, "   ");
  assert.equal(form.key, "");
});

test("AddForm reports when /api/folder says the key is taken, ignoring case", () => {
  let form = rootTyped(emptyForm("project"), "/home/you/code/delta.web");
  const taken = { key: "delta.web", taken: true };
  form = folderFilled(form, taken);
  assert.equal(form.key, "delta.web");
  assert.equal(addNameLine(form, taken), "That name is taken.");
  // Typing the same taken key in another case still warns.
  assert.equal(addNameLine(keyTyped(form, "DELTA.WEB"), taken), "That name is taken.");
  // Typing a different key clears the warning.
  assert.equal(addNameLine(keyTyped(form, "delta-2"), taken), "");
});

test("AddForm name typed by the user is never overwritten, including by a late answer", () => {
  let form = rootTyped(emptyForm("project"), "/home/you/code/slow-app");
  form = keyTyped(form, "custom");
  assert.equal(form.named, true);
  // Late /api/folder answer arrives after the user typed a name.
  form = folderFilled(form, { key: "slow-app" });
  assert.equal(form.key, "custom");
  // Even clearing the name field keeps it manual.
  form = keyTyped(form, "");
  form = folderFilled(rootTyped(form, "/home/you/code/third-app"), { key: "third-app" });
  assert.equal(form.key, "");
  // Resetting the form starts fresh.
  const fresh = emptyForm("project");
  assert.equal(folderFilled(rootTyped(fresh, "/home/you/code/again"), { key: "again" }).key, "again");
});

test("folderHint returns the empty-folder hint only for kinds from contributing modules", () => {
  assert.equal(folderHint(KINDS, "project"), null);
  assert.equal(folderHint(KINDS, "agent"), null);
  assert.equal(folderHint(KINDS, "topic"), "Leave it empty when the kind's module gives one.");
  assert.equal(folderHint(KINDS, "shelf"), "Leave it empty when the kind's module gives one.");
  assert.equal(folderHint(KINDS, "unknown"), null);
  assert.equal(folderHint(null, "topic"), null);
});

// -- Launcher activity parsing -----------------------------------------------------------------

test("launcher routes read running and one max-size page of launches", () => {
  assert.equal(RUNNING_PATH, "api/running");
  assert.equal(LAUNCHES_PATH, "api/launches?limit=200");
});

test("parseLauncherRunning counts live sessions per project case-insensitively", () => {
  const parsed = parseLauncherRunning({
    state: "up",
    count: 4,
    sessions: [
      { where: { project_key: "Alpha" }, started_at: "2026-12-24T10:00:00Z",
        activity: { at: "2026-12-24T12:00:00Z" } },
      { where: { project_key: "alpha" }, started_at: "2026-12-24T11:00:00Z", activity: null },
      { where: { project_key: "beta" }, started_at: "2026-12-24T09:00:00Z", activity: null },
      { where: { project_key: null }, started_at: "2026-12-24T15:00:00Z", activity: null },
    ],
  });
  assert.ok(parsed !== null);
  assert.deepEqual(parsed.get("alpha"), { running: 2, lastUsed: "2026-12-24T12:00:00Z" });
  assert.deepEqual(parsed.get("beta"), { running: 1, lastUsed: "2026-12-24T09:00:00Z" });
  assert.equal(parsed.size, 2);
  // Error or wrong shape returns null cleanly.
  assert.equal(parseLauncherRunning({ state: "error", sessions: [] }), null);
  assert.equal(parseLauncherRunning(null), null);
  assert.equal(parseLauncherRunning({ state: "up" }), null);
});

test("parseLauncherLaunches takes the newest non-failed launch per project", () => {
  const parsed = parseLauncherLaunches({
    state: "up",
    launches: [
      { project_key: "Zebra", created_at: "2026-12-20T08:00:00Z", state: "started" },
      { project_key: "zebra", created_at: "2026-12-23T09:00:00Z", state: "ended" },
      { project_key: "alpha", created_at: "2026-12-24T16:00:00Z", state: "failed" },
      { project_key: null, created_at: "2026-12-24T16:00:00Z", state: "started" },
      { project_key: "bad-time", created_at: "not-a-date", state: "started" },
    ],
  });
  assert.ok(parsed !== null);
  assert.equal(parsed.get("zebra"), "2026-12-23T09:00:00Z");
  assert.equal(parsed.has("alpha"), false);
  assert.equal(parsed.has("bad-time"), false);
  assert.equal(parseLauncherLaunches({ state: "error", launches: [] }), null);
  assert.equal(parseLauncherLaunches({}), null);
});

test("withLauncherActivity merges running and launch maps and leaves absent projects on own time", () => {
  const projects = [
    { key: "Alpha", created: "2025-11-03T12:00:00Z" },
    { key: "zebra", created: "2026-12-10T12:00:00Z" },
    { key: "older", created: "2026-12-05T12:00:00Z" },
  ];
  const running = new Map([["alpha", { running: 2, lastUsed: "2026-12-24T12:00:00Z" }]]);
  const launches = new Map([["zebra", "2026-12-22T15:00:00Z"]]);
  const joined = withLauncherActivity(projects, running, launches);
  assert.equal(joined[0].running, 2);
  assert.equal(joined[0].lastUsed, "2026-12-24T12:00:00Z");
  assert.equal(joined[1].running, undefined);
  assert.equal(joined[1].lastUsed, "2026-12-22T15:00:00Z");
  assert.equal(joined[2].running, undefined);
  assert.equal(joined[2].lastUsed, undefined);
  // Without launcher (both null), projects stay untouched.
  assert.deepEqual(withLauncherActivity(projects, null, null), projects);
});

// -- Home Projects row -------------------------------------------------------------------------

test("tilesThatFit measures how many tiles fit one row", () => {
  assert.equal(tilesThatFit(0), DEFAULT_TILES);
  assert.equal(tilesThatFit(-10), DEFAULT_TILES);
  assert.equal(tilesThatFit(Number.NaN), DEFAULT_TILES);
  assert.equal(tilesThatFit(358), 1);
  assert.equal(tilesThatFit(500), 2);
  assert.equal(tilesThatFit(800), 3);
  assert.equal(tilesThatFit(1120), 4);
  assert.equal(tilesThatFit(3000), MAX_TILES);
});

test("newestActivity picks the newest of lastUsed, updated and created", () => {
  const older = "2026-12-10T10:00:00Z";
  const mid = "2026-12-15T10:00:00Z";
  const newer = "2026-12-20T10:00:00Z";
  assert.equal(newestActivity({ key: "a", created: older, lastUsed: newer }), Date.parse(newer) / 1000);
  assert.equal(newestActivity({ key: "a", created: newer, lastUsed: older }), Date.parse(newer) / 1000);
  assert.equal(newestActivity({ key: "a", created: older, updated: mid }), Date.parse(mid) / 1000);
  assert.equal(newestActivity({ key: "a", created: older }), Date.parse(older) / 1000);
  assert.equal(newestActivity({ key: "a", created: "not-a-date", lastUsed: newer }), Date.parse(newer) / 1000);
  assert.equal(newestActivity({ key: "a", created: "not-a-date" }), null);
});

test("projectTiles orders running first, then newest activity, with truthful subtitles", () => {
  const projects = [
    { key: "zeta", created: "2026-12-19T12:00:00Z" },
    { key: "alpha", created: "2025-11-03T12:00:00Z" },
    { key: "edited", created: "2026-12-01T12:00:00Z", updated: "2026-12-20T12:00:00Z" },
    { key: "same-day-edit", created: "2026-12-18T10:00:00Z", updated: "2026-12-18T15:00:00Z" },
    { key: "delta.web", created: "2026-12-21T12:00:00Z", lastUsed: "2026-12-23T08:00:00Z" },
    { key: "readded", created: "2026-12-22T12:00:00Z", lastUsed: "2026-12-10T08:00:00Z" },
    { key: "beta", created: "2026-12-01T12:00:00Z", running: 2 },
    { key: "gamma", created: "2026-12-22T12:00:00Z", running: 1 },
    { key: "bad-time", created: "invalid" },
  ];
  const tiles = projectTiles(projects, { now: NOW, times: TIMES });
  assert.deepEqual(tiles.map((t) => [t.key, t.meta]), [
    ["beta", "2 running"],
    ["gamma", "1 running"],
    ["delta.web", "last used Dec 23"],
    ["readded", "added Dec 22"],
    ["edited", "changed Dec 20"],
    ["zeta", "added Dec 19"],
    ["same-day-edit", "added Dec 18"],
    ["alpha", "added 2025-11-03"],
    ["bad-time", ""],
  ]);
  assert.equal(tiles[2].route, "open/delta.web");
  assert.equal(tiles[2].href, "/m/projects/open/delta.web");
});

test("tile links encode odd keys safely", () => {
  const [tile] = projectTiles([{ key: "a b/c", created: "2026-12-19T12:00:00Z" }], { now: NOW, times: TIMES });
  assert.equal(tile.route, "open/a%20b%2Fc");
  assert.equal(tile.href, "/m/projects/open/a%20b%2Fc");
});

test("homeProjectsView caps tiles to what fits and formats All label", () => {
  assert.equal(allProjectsLabel(1), "All 1 project");
  assert.equal(allProjectsLabel(9), "All 9 projects");
  const projects = ["p1", "p2", "p3", "p4", "p5"].map((key, index) => ({
    key, created: `2026-12-1${index}T12:00:00Z`,
  }));
  const view = homeProjectsView(projects, 800, { now: NOW, times: TIMES });
  assert.equal(view.total, 5);
  assert.equal(view.columns, 3);
  assert.equal(view.allLabel, "All 5 projects");
  assert.deepEqual(view.tiles.map((t) => t.key), ["p5", "p4", "p3"]);
});

// -- pins ------------------------------------------------------------------------------------

/** A pin of `kind` and `key`, as the shell gives it. */
function pinOf(key, kind = "project") {
  return { kind, key, label: key, at: "2026-12-24T10:00:00Z" };
}

/** Five projects whose order today is p5, p4, p3, p2, p1. */
const FIVE = ["p1", "p2", "p3", "p4", "p5"].map((key, index) => ({ key, created: `2026-12-1${index}T12:00:00Z` }));

function rowKeys(pins, width = 1400) {
  return homeProjectsView(FIVE, width, { now: NOW, times: TIMES }, pins).tiles.map((t) => t.key);
}

test("with no pin the row's order is today's", () => {
  assert.equal(PIN_KIND, "project");
  assert.deepEqual(rowKeys([]), ["p5", "p4", "p3", "p2", "p1"]);
  assert.deepEqual(rowKeys([]), homeProjectsView(FIVE, 1400, { now: NOW, times: TIMES }).tiles.map((t) => t.key));
});

test("a pinned project stands first, then the rest as projectTiles orders them", () => {
  assert.deepEqual(rowKeys([pinOf("p2")]), ["p2", "p5", "p4", "p3", "p1"]);
});

test("several pinned projects stand first in the pins' order, not today's", () => {
  assert.deepEqual(rowKeys([pinOf("p1"), pinOf("p4"), pinOf("p2")]), ["p1", "p4", "p2", "p5", "p3"]);
});

test("a pin of a project that isn't there, of another kind, or written otherwise, is passed over", () => {
  assert.deepEqual(rowKeys([pinOf("removed"), pinOf("p1", "agent"), pinOf("P2"), pinOf("p3")]),
                   ["p3", "p5", "p4", "p2", "p1"]);
  const tiles = projectTiles(FIVE, { now: NOW, times: TIMES });
  assert.deepEqual(pinnedFirst(tiles, [pinOf("removed")]), tiles);
});

test("more pins than fit: the row shows the first pinned as far as it fits", () => {
  const pins = [pinOf("p1"), pinOf("p2"), pinOf("p3"), pinOf("p4")];
  assert.deepEqual(rowKeys(pins, 800), ["p1", "p2", "p3"]);
});
