import assert from "node:assert/strict";
import test from "node:test";

import { itemsOf, verdict } from "../src/items-model.ts";
import {
  COLUMNS, headerOf, NO_HOOKS, newsOf, noHooksShown, repoRow, reposView, shownNames, specNews, unindexedRow, whereLine,
} from "../src/rows-model.ts";
import { AT, event, HOME, piece, problem, record, repo, spec, T, TODAY, UTC, value } from "./fixtures.mjs";

const opts = { home: HOME, today: TODAY, times: UTC };
const line = (row) => [row.name, row.where, row.fact, row.factHeavy, row.latest, row.note];
/** The row's first piece of news, which leads it. */
const lead = (row) => newsOf(row.repo, shownNames(row.repo.pieces), TODAY, UTC, row.items)[0] ?? null;

test("where: pieces in run order, off ones, then its own hook, and own hooks of events with no piece", () => {
  const pieces = [piece({ id: "notes/push-gate", event: "pre-push", order: 10 }),
                  piece({ id: "repo/commit-rules", event: "commit-msg", order: 50 }),
                  piece({ id: "repo/commit-proof", event: "commit-msg", order: 60, enabled: false }),
                  piece({ id: "notes/secret-gate", event: "pre-commit", order: 10 }),
                  piece({ id: "x/odd", event: "zz-event", order: 1 })];
  const events = [event({ event: "pre-commit", existing_hook: "/r/.git/hooks/pre-commit.local" })];
  assert.equal(whereLine({ pieces, events, own_hooks: ["post-merge", "post-commit"] }),
               "secret-gate, then its own hook · commit-rules · commit-proof off · push-gate · odd"
               + " · its own hook after a commit · its own hook after a merge or pull");
  // Order breaks ties by id, and two pieces with one name show by id.
  const twins = [piece({ id: "b/gate", event: "pre-commit", order: 5 }), piece({ id: "a/gate", event: "pre-commit", order: 5 })];
  assert.equal(whereLine({ pieces: twins, events: [], own_hooks: [] }), "a/gate · b/gate");
});

test("the fact: a need's short words, heavy; else the quiet ones", () => {
  const left = problem({ code: "no-module", piece: "inkwell/prose-check", event: "pre-commit" });
  const cases = [
    [repo({ problems: [left] }), "refuses every commit", true],
    [repo({ problems: [{ ...left, event: "pre-push" }] }), "refuses every push", true],
    [repo({ problems: [{ ...left, event: "post-commit" }] }), "a piece has no module", true],
    [repo({ specs: [spec({ refused_since: T("18:45") })] }), "auto-commit refused", true],
    [repo({ specs: [spec({ error_since: T("18:45") })] }), "auto-commit failed", true],
    [repo({ specs: [spec({ index_stale: true })] }), "auto-commit held up", true],
    [repo({ specs: [spec({ push_failed: [{ branch: "main", error: null, failed_at: null, since: null }] })] }), "can't push", true],
    [repo({ records: [record({ piece: "a/b" })] }), "a piece broke", true],
    [repo({ problems: [problem({ code: "shim-missing" })] }), "hooks can't run", true],
    [repo({ problems: [problem({ code: "gone" })] }), "the folder is gone", false],
    [repo({ problems: [problem({ code: "unreadable" })], pieces: [piece()] }), "can't be read", false],
    [repo({ pieces: [] }), "no hooks", false],
    [repo({ indexed: false, pieces: [piece()] }), "not in the list", false],
    [repo({ pieces: [piece()], problems: [problem({ state: "warn" })] }), null, false],
  ];
  for (const [row, fact, heavy] of cases) {
    const drawn = repoRow(row, opts);
    assert.deepEqual([drawn.fact, drawn.factHeavy], [fact, heavy], JSON.stringify(row.problems));
  }
});

test("the news splits by weight: a need's on the problem line, the rest in Latest, each in its order", () => {
  const notes = repo({
    root: `${HOME}/notes`, pieces: [piece({ id: "notes/secret-gate", event: "pre-commit" })],
    records: [record({ piece: "notes/secret-gate", at: AT("16:40") }), record({ piece: "x/y", at: "soon" })],
    specs: [spec({ refused_since: T("18:45"), last_commit_time: T("18:30") }),
            spec({ name: "notes/b", remote: "origin" })],
  });
  assert.deepEqual(line(repoRow(notes, opts)), [
    "~/notes", "secret-gate", "auto-commit refused", true, "Auto-commit notes/b: last commit 18:30, pushed",
    "Auto-commit notes/snapshot: refused since 18:45 · last commit 18:30 · secret-gate broke at 16:40 · y broke",
  ]);
  // A repo with news of no need has no problem line; every piece of news is said once.
  const pushed = repoRow(repo({ pieces: [piece()], specs: [spec({ remote: "origin" }), spec({ name: "notes/b" })] }), opts);
  assert.deepEqual([pushed.latest, pushed.note],
                   ["Auto-commit notes/snapshot: last commit 18:30, pushed · Auto-commit notes/b: last commit 18:30", null]);
  const quiet = repoRow(repo({ project: "atlas-api", pieces: [piece()] }), opts);
  assert.deepEqual(line(quiet), ["atlas-api", "commit-rules", null, false, null, null]);
  assert.deepEqual([quiet.open, quiet.refresh, quiet.add], [true, false, false]);
});

test("a repo leads with its heaviest item: one that stops every commit, a need before a warning, then the newest, untimed last", () => {
  const left = problem({ code: "no-module", piece: "inkwell/prose-check", event: "pre-commit" });
  const leads = (row) => { const drawn = repoRow(row, opts); return [drawn.fact, lead(drawn)]; };
  // A hook that refuses every commit and broke leads over an older break.
  assert.deepEqual(leads(repo({ problems: [left], records: [
    record({ piece: "a/old", at: AT("09:00") }), record({ piece: "inkwell/prose-check", at: AT("17:55") })] })),
  ["refuses every commit", "prose-check broke at 17:55"]);
  // The newest need leads: a spec refused since 18:45 over a break at 16:40.
  assert.deepEqual(leads(repo({ records: [record({ piece: "a/b", at: AT("16:40") })],
                               specs: [spec({ refused_since: T("18:45") })] })),
                   ["auto-commit refused", "Auto-commit notes/snapshot: refused since 18:45 · last commit 18:30"]);
  // A need that stops every commit leads over a newer break, timed or not.
  assert.deepEqual(leads(repo({ problems: [left], records: [record({ piece: "a/b", at: AT("08:00") })] })),
                   ["refuses every commit", "b broke at 08:00"]);
  assert.deepEqual(leads(repo({ problems: [left], records: [
    record({ piece: "a/b", at: AT("18:00") }), record({ piece: "inkwell/prose-check", at: AT("09:00") })] })),
  ["refuses every commit", "prose-check broke at 09:00"]);
  // A need with no time comes after a timed need of its rank, but before any warning.
  const hookless = { ...left, event: "post-commit" };
  assert.deepEqual(leads(repo({ problems: [hookless], records: [record({ piece: "a/b", at: AT("08:00") })] })),
                   ["a piece broke", "b broke at 08:00"]);
  assert.deepEqual(leads(repo({ problems: [problem({ state: "warn", detail: "late" }), left] })),
                   ["refuses every commit", null]);
  // A spec's line with no item comes after the news of a need, whatever its time.
  assert.deepEqual(leads(repo({ records: [record({ piece: "a/b", at: AT("08:00") })], specs: [spec()] })),
                   ["a piece broke", "b broke at 08:00"]);
});

test("a spec's line: refused, failed, last commit, and pushed only with a remote and nothing left", () => {
  assert.equal(specNews(spec({ error_since: T("17:00"), last_commit_time: null }), TODAY, UTC),
               "Auto-commit notes/snapshot: failed since 17:00");
  assert.equal(specNews(spec(), TODAY, UTC), "Auto-commit notes/snapshot: last commit 18:30");
  assert.equal(specNews(spec({ remote: "origin" }), TODAY, UTC), "Auto-commit notes/snapshot: last commit 18:30, pushed");
  assert.equal(specNews(spec({ remote: "origin", unpushed: [{ branch: "main", ahead: 2 }] }), TODAY, UTC),
               "Auto-commit notes/snapshot: last commit 18:30");
  assert.equal(specNews(spec({ remote: "origin", push_failed: [{ branch: "main", error: "x", failed_at: null, since: null }] }),
                        TODAY, UTC), "Auto-commit notes/snapshot: last commit 18:30");
  assert.equal(specNews(spec({ last_commit_time: T("22:10", "2026-11-17") }), TODAY, UTC),
               "Auto-commit notes/snapshot: last commit yesterday 22:10");
  assert.equal(specNews(spec({ last_commit_time: null }), TODAY, UTC), null);
});

test("a spec's line says when the committer last pushed, unless everything is pushed", () => {
  const pushed = [{ branch: "main", sha: "fedcba9", at: T("13:15") }, { branch: "b", sha: "1234567", at: T("09:00") }];
  const failing = [{ branch: "main", error: "over quota", failed_at: T("18:00"), since: T("17:00") }];
  assert.equal(specNews(spec({ refused_since: T("18:45"), remote: "origin", pushed, push_failed: failing }), TODAY, UTC),
               "Auto-commit notes/snapshot: refused since 18:45 · last commit 18:30, last pushed 13:15");
  assert.equal(specNews(spec({ error_since: T("18:45"), last_commit_time: null, remote: "origin", pushed }), TODAY, UTC),
               "Auto-commit notes/snapshot: failed since 18:45 · last pushed 13:15");
  assert.equal(specNews(spec({ remote: "origin", pushed, push_failed: failing }), TODAY, UTC),
               "Auto-commit notes/snapshot: last commit 18:30, last pushed 13:15");
  // Everything pushed reads `pushed`, the time left to the opened row.
  assert.equal(specNews(spec({ remote: "origin", pushed }), TODAY, UTC), "Auto-commit notes/snapshot: last commit 18:30, pushed");
  // The opened row joins them with a dot.
  assert.equal(specNews(spec({ remote: "origin", pushed, push_failed: failing }), TODAY, UTC, { join: " · " }),
               "Auto-commit notes/snapshot: last commit 18:30 · last pushed 13:15");
  // A push time not known says nothing.
  assert.equal(specNews(spec({ remote: "origin", pushed: [{ ...pushed[0], at: null }], push_failed: failing }), TODAY, UTC),
               "Auto-commit notes/snapshot: last commit 18:30");
});

test("acts: Refresh where an item's fix is one, Add on no hooks and not in the list", () => {
  const stale = repoRow(repo({ pieces: [piece()], problems: [problem({ refresh: true })] }), opts);
  assert.equal(stale.refresh, true);
  const unlisted = repoRow(repo({ indexed: false, pieces: [piece()] }), opts);
  assert.deepEqual([unlisted.add, unlisted.addPiece], [true, false]);
  const project = unindexedRow({ project: "atlas-api", root: `${HOME}/code/atlas-api` });
  assert.deepEqual([project.add, project.addPiece], [true, false]);
  // In the list with no hooks: adding the repo would write nothing, so its Add opens it
  // with Add a piece open.
  const bare = repoRow(repo({ pieces: [] }), opts);
  assert.deepEqual([bare.fact, bare.add, bare.addPiece], ["no hooks", false, true]);
  assert.equal(repoRow(repo({ pieces: [piece()] }), opts).addPiece, false);
  assert.equal(repoRow(repo({ pieces: [], problems: [problem({ code: "gone" })] }), opts).addPiece, false);
});

test("rows: needs by their first item, then project keys, then ~ folders, a gone repo last", () => {
  const repos = [
    repo({ root: `${HOME}/code/zeta`, pieces: [piece()] }),
    repo({ root: `${HOME}/code/gone`, problems: [problem({ code: "gone" })] }),
    repo({ root: "/r/b", project: "bravo", pieces: [piece()] }),
    repo({ root: "/r/late", project: "late", records: [record({ piece: "a/b", at: AT("17:00") })] }),
    repo({ root: "/r/a", project: "alpha", pieces: [piece()] }),
    repo({ root: "/r/early", project: "early", records: [record({ piece: "a/b", at: AT("09:00") })] }),
    repo({ root: `${HOME}/code/able`, pieces: [piece()] }),
  ];
  const view = reposView(value({ repos, unindexed: [{ project: "reviewer-home", root: "/r/rh" },
                                                    { project: "orbit-cli", root: "/r/oc" }] }), { home: HOME, times: UTC });
  assert.deepEqual(view.rows.map((row) => row.name),
                   ["early", "late", "alpha", "bravo", "~/code/able", "~/code/zeta", "~/code/gone"]);
  assert.equal(view.noHooks.label, NO_HOOKS);
  assert.deepEqual(view.noHooks.rows.map((row) => [row.name, row.key, row.state.words, row.add, row.open]),
                   [["orbit-cli", "/r/oc", "no hooks", true, false], ["reviewer-home", "/r/rh", "no hooks", true, false]]);
});

test("with no repo in the list, each project with no hooks is a row; without projects, nothing", () => {
  const view = reposView(value({ repos: [], unindexed: [{ project: "orbit-cli", root: "/r/oc" }] }), { times: UTC });
  assert.equal(view.noHooks, null);
  assert.deepEqual(view.rows.map((row) => [row.name, row.fact, row.add, row.open]), [["orbit-cli", "no hooks", true, false]]);
  assert.deepEqual(reposView(value({ repos: [repo({ pieces: [piece()] })] }), { times: UTC }).noHooks, null);
  assert.deepEqual(reposView(value({ repos: [repo({ pieces: [piece()] })], unindexed: [] }), { times: UTC }).noHooks, null);
});

test("the No hooks rows: every one up to five; past five, five and a line of how many more", () => {
  const projects = (count) => Array.from({ length: count }, (_, at) => ({ project: `p${at}`, root: `/r/p${at}` }));
  const group = (count) => reposView(value({ repos: [repo({ pieces: [piece()] })], unindexed: projects(count) }),
                                     { times: UTC }).noHooks;
  const five = noHooksShown(group(5), { all: false });
  assert.deepEqual([five.rows.map((row) => row.name), five.more], [["p0", "p1", "p2", "p3", "p4"], null]);
  const seven = group(7);
  const folded = noHooksShown(seven, { all: false });
  assert.deepEqual([folded.rows.length, folded.more], [5, "2 more"]);
  const all = noHooksShown(seven, { all: true });
  assert.deepEqual([all.rows.map((row) => row.name).at(-1), all.more], ["p6", "2 more"]);
  // Each row is the project's name, the State `no hooks` by the off mark, and its own Add.
  assert.deepEqual(all.rows.map((row) => [row.state.mark, row.state.words, row.add]),
                   Array(7).fill(["off", "no hooks", true]));
});

test("the State cell: a need's words by the yours mark, heavy; can't be read failed; the quiet ones off; in place done", () => {
  const left = problem({ code: "no-module", piece: "inkwell/prose-check", event: "pre-commit" });
  const cases = [
    [repo({ problems: [left] }), "yours", "refuses every commit", true],
    [repo({ problems: [problem({ code: "unreadable" })], pieces: [piece()] }), "failed", "can't be read", false],
    [repo({ problems: [problem({ code: "gone" })] }), "off", "the folder is gone", false],
    [repo({ pieces: [] }), "off", "no hooks", false],
    [repo({ indexed: false, pieces: [piece()] }), "off", "not in the list", false],
    [repo({ pieces: [piece()] }), "done", "in place", false],
    [repo({ pieces: [piece()], problems: [problem({ state: "warn" })] }), "done", "in place", false],
    [repo({ pieces: [piece({ enabled: false })] }), "off", "off", false],
  ];
  for (const [row, mark, words, need] of cases) {
    assert.deepEqual(repoRow(row, opts).state, { mark, words, need }, JSON.stringify([row.problems, row.pieces]));
  }
  assert.deepEqual(unindexedRow({ project: "atlas-api", root: "/r/a" }).state, { mark: "off", words: "no hooks", need: false });
});

test("the header: the verdict's words with nothing to say, else the counts of repos and pieces", () => {
  const quiet = value({ repos: [repo({ pieces: [piece(), piece({ id: "notes/secret-gate" })] }), repo({ root: "/r/b", pieces: [piece()] })] });
  const calm = verdict(itemsOf(quiet, { times: UTC }), quiet.repos);
  assert.deepEqual(headerOf(calm, quiet.repos), { done: true, text: "Every repo runs its hooks. · 2 repos · 3 pieces in place" });
  const left = problem({ code: "no-module", piece: "inkwell/prose-check", event: "pre-commit" });
  const busy = value({ repos: [repo({ problems: [left], pieces: [piece()] }), repo({ root: "/r/b", pieces: [piece()] }),
                               repo({ root: "/r/c", indexed: false, pieces: [piece()] })] });
  const needs = verdict(itemsOf(busy, { times: UTC }), busy.repos);
  assert.equal(needs.needs > 0, true);
  assert.deepEqual(headerOf(needs, busy.repos), { done: false, text: "2 repos · 2 pieces" });
  const warned = value({ repos: [repo({ pieces: [piece()], problems: [problem({ state: "warn" })] })] });
  const warnings = verdict(itemsOf(warned, { times: UTC }), warned.repos);
  assert.deepEqual([warnings.needs, headerOf(warnings, warned.repos)], [0, { done: false, text: "1 repo · 1 piece" }]);
  const none = value({ repos: [] });
  assert.deepEqual(headerOf(verdict([], none.repos), none.repos), { done: false, text: "No repo has a hook yet." });
});

test("the columns: Repo, Pieces, State, Latest and the act, Latest dropping first, then Pieces", () => {
  assert.deepEqual(COLUMNS.map((column) => [column.label, column.drops]),
                   [["Repo", null], ["Pieces", 2], ["State", null], ["Latest", 1], ["", null]]);
});
