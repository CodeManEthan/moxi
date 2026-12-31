import assert from "node:assert/strict";
import test from "node:test";

import {
  CHANGED, Feed, parseAdded, parseGithub, parseKinds, parseListing, parseOne, parseProjects, parseRemoveCheck, parseRemoveStatus, parseWhere,
  parseQuestions, parseWritten,
  PICKED, RETRIES, saidOf,
} from "../src/feed.ts";

const PROJECT = { key: "alpha", root: "/w/alpha", kind: "project", lead: "lead-a",
                  associated: ["helper"], agents: ["lead-a", "helper"], notes_root: null,
                  created: "2026-01-02T03:04:05Z" };

/** A feed of `/api/projects` over `answers`, read in order. */
function feedOf(answers) {
  const reads = [];
  const waits = [];
  let changes = 0;
  const feed = new Feed(async () => { reads.push(1); return answers.shift() ?? { status: 0, data: null }; },
                        parseProjects, () => { changes += 1; },
                        { wait: async (ms) => { waits.push(ms); } });
  return { feed, reads, waits, changes: () => changes };
}

test("the events are named", () => {
  assert.equal(PICKED, "moxi-change");
  assert.equal(CHANGED, "moxi-projects-changed");
});

test("a project list, and anything not of its shape refused", () => {
  assert.deepEqual(parseProjects({ projects: [PROJECT] }), { projects: [PROJECT] });
  assert.deepEqual(parseProjects({ projects: [] }), { projects: [] });
  assert.equal(parseProjects({ projects: [{ ...PROJECT, root: null }] }), null);
  assert.equal(parseProjects({ projects: [{ ...PROJECT, associated: "helper" }] }), null);
  assert.equal(parseProjects([]), null);
  assert.equal(parseProjects(null), null);
});

test("the page's list: each project's exists, the home and notes_installed", () => {
  const data = { projects: [{ ...PROJECT, exists: true }, { ...PROJECT, key: "b", exists: false },
                            { ...PROJECT, key: "c", exists: null }],
                 home: "/home/me", notes_installed: false };
  assert.deepEqual(parseListing(data), data);
  assert.deepEqual(parseListing({ projects: [], home: null, notes_installed: true }),
                   { projects: [], home: null, notes_installed: true });
  assert.equal(parseListing({ ...data, projects: [PROJECT] }), null, "a project with no exists");
  assert.equal(parseListing({ ...data, projects: [{ ...PROJECT, exists: "yes" }] }), null);
  assert.equal(parseListing({ projects: [], notes_installed: true }), null, "no home");
  assert.equal(parseListing({ projects: [], home: null }), null, "no notes_installed");
  assert.equal(parseListing({ projects: {}, home: null, notes_installed: true }), null);
});

test("one project, and an add's answer with its notes", () => {
  assert.deepEqual(parseOne({ project: PROJECT }), { project: PROJECT });
  assert.equal(parseOne({ project: null }), null);
  assert.deepEqual(parseWritten({ project: PROJECT, notes: ["made /w/alpha"] }),
                   { project: PROJECT, notes: ["made /w/alpha"] });
  assert.equal(parseWritten({ project: PROJECT }), null);
  assert.deepEqual(parseAdded({ project: PROJECT, notes: [], warnings: ["skipped fake"], asked: ["fake asks: x"] }),
                   { project: PROJECT, notes: [], warnings: ["skipped fake"], asked: ["fake asks: x"] });
  assert.equal(parseAdded({ project: PROJECT, notes: [] }), null);
  assert.equal(parseAdded({ project: PROJECT, notes: [], warnings: [] }), null);
  assert.equal(parseAdded({ project: PROJECT, notes: [], warnings: [3] }), null);
});

test("kinds take only the three mints", () => {
  const kind = { name: "topic", doc: "a subject", module: "notes", mint: "dir" };
  const broken = { module: "fake", reason: "it won't import" };
  assert.deepEqual(parseKinds({ found: [kind], broken: [broken] }), { found: [kind], broken: [broken] });
  assert.equal(parseKinds({ found: [{ ...kind, mint: "maybe" }], broken: [] }), null);
  assert.equal(parseKinds({ found: [kind] }), null);
});

test("where: the store, the git or none, and the note or none", () => {
  assert.deepEqual(parseWhere({ store: "/d/projects.db", git: null, note: null }),
                   { store: "/d/projects.db", git: null, note: null });
  assert.deepEqual(parseWhere({ store: "/d/projects.db", git: "/usr/bin/git", note: null }).git, "/usr/bin/git");
  assert.equal(parseWhere({ store: "/d/projects.db", git: null, note: "differs" }).note, "differs");
  assert.equal(parseWhere({ store: "/d/projects.db", git: null }), null);
  assert.equal(parseWhere({ store: "/d/projects.db", git: null, note: 3 }), null);
  assert.equal(parseWhere({ store: null, git: null, note: null }), null);
});

test("a remove's status: removed, or refused with its sentences", () => {
  const removed = { job: "K", project: "alpha", created: "2026-01-02T03:04:05Z", state: "removed",
                    key: "alpha", reason: null, fix: null, sentences: [], exit_code: null, warnings: [] };
  assert.deepEqual(parseRemoveStatus(removed), removed);
  const warned = { ...removed, warnings: ["rounds still tracks alpha; fix: moxi config set rounds ..."] };
  assert.deepEqual(parseRemoveStatus(warned), warned);
  const { warnings: _none, ...older } = removed;
  assert.deepEqual(parseRemoveStatus(older), removed);
  assert.equal(parseRemoveStatus({ ...removed, warnings: [3] }), null);
  const refused = { ...removed, state: "refused", reason: "it has agents", fix: "remove them",
                    sentences: ["it has agents"], exit_code: 1 };
  assert.deepEqual(parseRemoveStatus(refused), refused);
  assert.equal(parseRemoveStatus({ ...removed, state: "gone" }), null);
  assert.equal(parseRemoveStatus({ ...removed, exit_code: "1" }), null);
});

test("what a remove would meet: each refusal, or none", () => {
  const check = { key: "atlas-api", refusals: [
    { module: "projects", sentence: "it has agents", fix: null },
    { module: "notes", sentence: "its import failed", fix: "repair it" }] };
  assert.deepEqual(parseRemoveCheck(check), check);
  assert.deepEqual(parseRemoveCheck({ key: "a", refusals: [] }), { key: "a", refusals: [] });
  for (const bad of [null, { key: "a" }, { key: 1, refusals: [] }, { key: "a", refusals: [{ module: "x", sentence: "s" }] },
                     { key: "a", refusals: [{ module: "x", sentence: 2, fix: null }] }]) {
    assert.equal(parseRemoveCheck(bad), null, JSON.stringify(bad));
  }
});

test("an answer's own line", () => {
  assert.equal(saidOf({ refused: "no project named nope; fix: list them" }), "no project named nope; fix: list them");
  assert.equal(saidOf({ conflict: "the store is busy" }), "the store is busy");
  assert.equal(saidOf({ refused: "" }), null);
  assert.equal(saidOf("text"), null);
});

test("a 200 gives the value", async () => {
  const { feed, changes } = feedOf([{ status: 200, data: { projects: [PROJECT] } }]);
  assert.equal(feed.loading, true);
  await feed.refresh();
  assert.equal(feed.loading, false);
  assert.deepEqual(feed.value, { projects: [PROJECT] });
  assert.equal(feed.failure, null);
  assert.equal(changes(), 1);
});

test("a 503 is read again after 1 s, and four are a failure", async () => {
  const again = feedOf([{ status: 503, data: null }, { status: 200, data: { projects: [] } }]);
  await again.feed.refresh();
  assert.deepEqual(again.waits, [1000]);
  assert.deepEqual(again.feed.value, { projects: [] });
  const busy = { status: 503, data: null };
  const { feed, reads } = feedOf([busy, busy, busy, busy, { status: 200, data: { projects: [] } }]);
  await feed.refresh();
  assert.equal(reads.length, RETRIES + 1);
  assert.deepEqual(feed.failure, { status: 503, why: "projects' page server answered 503", said: null });
});

test("a refusal keeps its line and the last value; a 404 is gone", async () => {
  const { feed } = feedOf([{ status: 200, data: { projects: [PROJECT] } },
                           { status: 422, data: { refused: "the store is newer; fix: upgrade" } },
                           { status: 404, data: null }]);
  await feed.refresh();
  await feed.refresh();
  assert.deepEqual(feed.failure, { status: 422, why: "projects' page server answered 422",
                                   said: "the store is newer; fix: upgrade" });
  assert.deepEqual(feed.value, { projects: [PROJECT] });
  await feed.refresh();
  assert.equal(feed.gone, true);
  assert.equal(feed.failure, null);
});

test("a body not of the shape is a failure", async () => {
  const { feed } = feedOf([{ status: 200, data: { projects: "none" } }]);
  await feed.refresh();
  assert.equal(feed.failure.status, 200);
  assert.equal(feed.value, null);
});

test("a refresh while one runs reads once more after it; a closed feed changes nothing", async () => {
  const { feed, reads, changes } = feedOf([{ status: 200, data: { projects: [] } },
                                           { status: 200, data: { projects: [PROJECT] } }]);
  const first = feed.refresh();
  const second = feed.refresh();
  await first;
  await second;
  assert.equal(reads.length, 2);
  assert.deepEqual(feed.value, { projects: [PROJECT] });
  assert.equal(changes(), 1);
  const closed = feedOf([{ status: 200, data: { projects: [PROJECT] } }]);
  closed.feed.close();
  await closed.feed.refresh();
  assert.equal(closed.feed.value, null);
  assert.equal(closed.changes(), 0);
});

test("questions take their fields, an after of two, and nothing else", () => {
  const q = { module: "fake", key: "clean", text: "Keep it clean?", choices: ["yes", "no"], suggested: "yes",
              preset: null, after: null, later: "fake clean enable /w" };
  const follow = { ...q, key: "branches", choices: [], suggested: null, after: ["push", "yes"] };
  assert.deepEqual(parseQuestions({ questions: [q, follow] }), [q, follow]);
  assert.equal(parseQuestions({ questions: [{ ...q, after: ["push"] }] }), null);
  assert.equal(parseQuestions({ questions: [{ ...q, later: null }] }), null);
  assert.equal(parseQuestions({}), null);
});

test("parseGithub takes an owner/name or null, and nothing else becomes a link", () => {
  assert.deepEqual(parseGithub({ github: "acme/widget.js" }), { github: "acme/widget.js" });
  assert.deepEqual(parseGithub({ github: null }), { github: null });
  for (const bad of ["acme", "acme/a/b", "https://github.com/acme/w", "javascript:alert(1)//x/y", "-a/b", "a/..",
                     "a/.", "a b/c", `${"o".repeat(40)}/n`, 5]) {
    assert.equal(parseGithub({ github: bad }), null, String(bad));
  }
  assert.equal(parseGithub(null), null);
  assert.equal(parseGithub({}), null);
});
