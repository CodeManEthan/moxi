import assert from "node:assert/strict";
import test from "node:test";

import { timesFor } from "../../../../packages/ui/web/src/times.ts";
import {
  allProjectsLabel, DEFAULT_TILES, homeProjectsView, MAX_TILES, newestActivity, projectTiles, tilesThatFit,
} from "../src/home-projects-model.ts";
import { emptyForm, folderName, keyTyped, rootTyped } from "../src/views.ts";

const TIMES = timesFor({ zone: "UTC", clock: "12-hour" });
const NOW = Date.parse("2026-12-24T17:00:00Z") / 1000;

// -- folderName & AddForm auto-fill ------------------------------------------------------------

test("folderName extracts the last segment of POSIX and Windows paths", () => {
  assert.equal(folderName("/home/you/code/recipe-box"), "recipe-box");
  assert.equal(folderName("/home/you/code/recipe-box/"), "recipe-box");
  assert.equal(folderName("/home/you/code/recipe-box///"), "recipe-box");
  assert.equal(folderName("~/code/recipe-box"), "recipe-box");
  assert.equal(folderName("C:\\Users\\you\\code\\recipe-box"), "recipe-box");
  assert.equal(folderName("C:\\Users\\you\\code\\recipe-box\\"), "recipe-box");
  assert.equal(folderName("D:/work/delta.web/"), "delta.web");
  assert.equal(folderName("\\\\server\\share\\moxi"), "moxi");
  assert.equal(folderName("  /tmp/my-app  "), "my-app");
  for (const empty of ["", "   ", "/", "///", "\\", "C:\\", "C:", "~", "~/", "~\\", "/a/.", "/a/.."]) {
    assert.equal(folderName(empty), "", JSON.stringify(empty));
  }
});

test("AddForm name follows folder until typed in, then never again", () => {
  let form = emptyForm("project");
  assert.equal(form.named, false);
  form = rootTyped(form, "~/code/first-app");
  assert.equal(form.key, "first-app");
  form = rootTyped(form, "C:\\Users\\you\\work\\win-app\\");
  assert.equal(form.key, "win-app");
  form = rootTyped(form, "");
  assert.equal(form.key, "");
  // Once someone types in the name field, further folder edits never overwrite it.
  form = keyTyped(form, "custom");
  assert.equal(form.named, true);
  form = rootTyped(form, "~/code/other-app");
  assert.equal(form.key, "custom");
  // Even clearing the name field keeps it manual.
  form = keyTyped(form, "");
  assert.equal(form.named, true);
  form = rootTyped(form, "~/code/third-app");
  assert.equal(form.key, "");
  // Resetting the form starts fresh.
  const fresh = emptyForm("project");
  assert.equal(rootTyped(fresh, "~/code/again").key, "again");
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

test("newestActivity picks the newer of lastUsed and created", () => {
  const older = "2026-12-10T10:00:00Z";
  const newer = "2026-12-20T10:00:00Z";
  assert.equal(newestActivity({ key: "a", created: older, lastUsed: newer }), Date.parse(newer) / 1000);
  assert.equal(newestActivity({ key: "a", created: newer, lastUsed: older }), Date.parse(newer) / 1000);
  assert.equal(newestActivity({ key: "a", created: older }), Date.parse(older) / 1000);
  assert.equal(newestActivity({ key: "a", created: "not-a-date", lastUsed: newer }), Date.parse(newer) / 1000);
  assert.equal(newestActivity({ key: "a", created: "not-a-date" }), null);
});

test("projectTiles orders running first, then newest activity, then key", () => {
  const projects = [
    { key: "zeta", created: "2026-12-19T12:00:00Z" },
    { key: "alpha", created: "2025-11-03T12:00:00Z" },
    { key: "delta.web", created: "2026-12-21T12:00:00Z", lastUsed: "2026-12-23T08:00:00Z" },
    { key: "beta", created: "2026-12-01T12:00:00Z", running: 2 },
    { key: "gamma", created: "2026-12-22T12:00:00Z", running: 1 },
    { key: "bad-time", created: "invalid" },
  ];
  const tiles = projectTiles(projects, { now: NOW, times: TIMES });
  assert.deepEqual(tiles.map((t) => [t.key, t.meta]), [
    ["beta", "2 running"],
    ["gamma", "1 running"],
    ["delta.web", "last used Dec 23"],
    ["zeta", "last used Dec 19"],
    ["alpha", "last used 2025-11-03"],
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
