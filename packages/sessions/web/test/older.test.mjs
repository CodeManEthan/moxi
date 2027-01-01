import assert from "node:assert/strict";
import test from "node:test";

import { timesFor } from "../../../ui/web/src/times.ts";

import { NO_FILTERS, NOT_RUNNING, queryOf, refresh } from "../src/list.ts";
import {
  addOlder, NOT_DOWNLOADED, OLDER_HELD, olderShown, OLDER_EMPTY, OLDER_LABEL, OlderReader, olderPath, olderRow, olderView, openOlder,
  takeOlder, toggleOlderProgram,
} from "../src/older.ts";
import { setHarnessNames } from "../src/harness-names.ts";

setHarnessNames({ claude: "Claude Code", codex: "Codex" });

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const at = (text) => Date.parse(`${text.replace(" ", "T")}:00Z`) / 1000;
const TODAY = "2026-11-08";
const NONE = queryOf(NO_FILTERS, TODAY, UTC);
const FOUND = queryOf({ ...NO_FILTERS, find: "chart" }, TODAY, UTC);

const row = (session, changed, over = {}) => ({
  harness: "claude", session, path: `/mnt/old/${session}.jsonl`, changed, size: 100, subagents: 0,
  folder: "/work/atlas", started: changed - 600, by_program: null, name: null, model: null,
  activity: null, prompt: null, recent: false, held_in: "archive", not_downloaded: false, ...over,
});
const folder = (root, over = {}) => ({
  root, harness: "claude", state: "ready", reason: null, read: 0, at: at("2026-11-07 10:00"), unreadable: 0, ...over,
});
const answer = (over = {}) => ({
  count: 2, oldest: at("2026-06-03 10:00"), rows: [row("old-1", at("2026-11-01 15:12")), row("old-2", at("2026-10-01 10:05"))],
  before: null, compressed: 0, program: { count: 0 }, folders: [folder("/mnt/old", { count: 2 })], ...over,
});
const listOf = (groups = [], over = {}) => refresh(null, {
  shape: 1, now: at("2026-11-08 19:10"), today: TODAY, home: "/home/you", all: 3, total: 3, unreadable: 0, roots: [],
  harnesses: [{ harness: "claude", count: 3 }], groups, ...over,
}, over.query ?? NONE).state;
const LIST = listOf();
const reader = (value, query = NONE, extra = {}) => ({ state: takeOlder(null, value, query).state, refused: null, absent: false, ...extra });
const view = (value, list = LIST, query = NONE) => olderView(reader(value, query), { ...list, query }, { times: UTC });

/** Every text the group draws, for the word check. */
function texts(drawn) {
  const out = [drawn.label, drawn.note, drawn.closed?.text, drawn.more?.text, drawn.program?.text, drawn.refused,
               ...drawn.lines.map((line) => line.text)];
  for (const one of [...drawn.rows, ...(drawn.program?.rows ?? [])]) out.push(one.name, one.where, one.state.words, one.time);
  return out.filter((text) => typeof text === "string");
}

test("the group's request carries the key, the list's filters, the kind and the place", () => {
  assert.equal(olderPath(NONE), "api/archived?archived=1");
  assert.equal(olderPath(FOUND, { kind: "program", before: "9:claude:x" }),
               "api/archived?archived=1&kind=program&before=9%3Aclaude%3Ax&find=chart");
});

test("closed, the group is its heading with the folder under home and one line with Show", () => {
  const drawn = view(answer());
  assert.equal(drawn.label, `${OLDER_LABEL}, kept in /mnt/old`);
  assert.equal(drawn.count, 2);
  assert.deepEqual(drawn.closed, { text: "2 sessions, back to Jun 3", act: "Show" });
  assert.deepEqual(drawn.rows, []);
  const home = view(answer({ folders: [folder("/home/you/old-sessions", { count: 2 })] }));
  assert.equal(home.label, "Older sessions, kept in ~/old-sessions");
});

test("with two folders the heading counts them, and the closed line and the opened group name them", () => {
  const two = answer({ folders: [folder("/mnt/old", { count: 1 }), folder("E:\\codex-old", { harness: "codex", count: 1 })] });
  const drawn = view(two);
  assert.equal(drawn.label, "Older sessions, kept in 2 other folders");
  assert.equal(drawn.closed.text, "2 sessions, back to Jun 3, in /mnt/old and E:\\codex-old");
  const opened = olderView({ state: openOlder(takeOlder(null, two, NONE).state).state, refused: null, absent: false },
                           LIST, { times: UTC });
  assert.equal(opened.note, "in /mnt/old and E:\\codex-old");
  assert.equal(opened.closed, null);
  assert.equal(opened.rows.length, 2);
});

test("only folders that hold sessions are named; with none, or from an older server, every folder set up", () => {
  const folders = [folder("/mnt/old", { count: 2 }), folder("/mnt/empty", { count: 0 }), folder("/mnt/old", { harness: "codex", count: 0 })];
  assert.equal(view(answer({ folders })).label, "Older sessions, kept in /mnt/old");
  const none = folders.map((one) => ({ ...one, count: 0 }));
  assert.equal(view(answer({ folders: none })).label, "Older sessions, kept in 2 other folders");
  const uncounted = folders.map(({ count, ...one }) => one);
  assert.equal(view(answer({ folders: uncounted })).label, "Older sessions, kept in 2 other folders");
  assert.equal(view(answer({ folders: uncounted })).closed.text, "2 sessions, back to Jun 3, in /mnt/old and /mnt/empty");
});

test("an opened row is the list's own, its time the last change, not downloaded after its state", () => {
  const drawn = olderRow(row("old-1", at("2026-11-01 15:12"), { not_downloaded: true, subagents: 2 }), LIST, UTC);
  assert.equal(drawn.state.words, `${NOT_RUNNING} · ${NOT_DOWNLOADED} · 2 subagents`);
  assert.equal(drawn.time, "Nov 1 15:12");
  assert.equal(drawn.fact, null);
  assert.equal(drawn.name, "atlas · started Nov 1 15:02");
  assert.equal(olderRow(row("old-2", 5), LIST, UTC).state.words, NOT_RUNNING);
});

test("a row of the group opens in place as the list's rows do, and is open while the list holds it opened", () => {
  const one = row("old-1", at("2026-11-01 15:12"));
  const closed = olderRow(one, LIST, UTC);
  assert.equal(closed.opens, true);
  assert.equal(closed.open, false);
  assert.equal(closed.heldIn, OLDER_HELD);
  const opened = olderRow(one, { ...LIST, opened: [closed.key] }, UTC);
  assert.equal(opened.open, true);
  const state = takeOlder(null, answer({ rows: [one] }), NONE).state;
  assert.equal(olderShown(state, closed.key).session, "old-1");
  assert.equal(olderShown(state, "claude/none"), null);
  assert.equal(olderShown(null, closed.key), null);
});

test("the opened group pages by 30 with Show, and its last line is the sessions a program started", () => {
  const value = answer({ count: 31, before: "p1", program: { count: 8 } });
  let state = openOlder(takeOlder(null, value, NONE).state).state;
  let drawn = olderView({ state, refused: null, absent: false }, LIST, { times: UTC });
  assert.deepEqual(drawn.more, { text: "29 more", act: "Show" });
  assert.deepEqual([drawn.program.text, drawn.program.act], ["8 started by a program", "Show"]);
  assert.equal(drawn.count, 39);
  state = addOlder(state, { kind: "main", before: "p1", pages: 1 }, answer({ rows: [row("old-3", 3)], before: null })).state;
  assert.equal(state.rows.length, 3);
  assert.equal(addOlder(state, { kind: "main", before: "stale", pages: 1 }, answer()).state, state);
  const program = toggleOlderProgram(state);
  assert.deepEqual(program.read, { kind: "program", before: null, pages: 1 });
  state = addOlder(program.state, program.read, answer({ rows: [row("worker", 9, { by_program: true })] })).state;
  drawn = olderView({ state, refused: null, absent: false }, LIST, { times: UTC });
  assert.equal(drawn.program.act, "Hide");
  assert.deepEqual(drawn.program.rows.map((one) => one.session), ["worker"]);
});

test("with only program sessions the closed line is theirs, and Show opens it; no 0 sessions stands", () => {
  const value = answer({ count: 0, oldest: null, rows: [], program: { count: 8 } });
  const drawn = view(value);
  assert.deepEqual(drawn.closed, { text: "8 started by a program", act: "Show" });
  assert.ok(texts(drawn).every((text) => !text.includes("0 sessions")));
  const opened = openOlder(takeOlder(null, value, NONE).state);
  assert.deepEqual(opened.read, { kind: "program", before: null, pages: 1 });
  assert.equal(opened.state.program.open, true);
});

test("each state of the folders has its line, under the closed line too", () => {
  const lines = (folders, over = {}) => view(answer({ folders, ...over })).lines.map((line) => line.text);
  assert.deepEqual(lines([folder("/mnt/old", { state: "reading", at: null, read: 2400, count: 2 })]),
                   ["Reading the folder, 2,400 files so far"]);
  assert.deepEqual(lines([folder("/mnt/a", { state: "reading", at: null, read: 1, count: 1 }),
                          folder("/mnt/b", { state: "reading", at: null, read: 2, count: 1 })]),
                   ["Reading the folders, 3 files so far"]);
  // A later walk is no first walk: its rows stand without a line.
  assert.deepEqual(lines([folder("/mnt/old", { state: "reading", count: 2 })]), []);
  assert.deepEqual(lines([folder("/mnt/old", { state: "offline", reason: "no answer", count: 2 })]),
                   ["/mnt/old isn't answering; its sessions are listed as they were on Nov 7"]);
  assert.deepEqual(lines([folder("/mnt/old", { count: 2 }), folder("/mnt/gone", { state: "offline", at: null, count: 0 })]),
                   ["/mnt/gone isn't answering, so its sessions can't be listed yet"]);
  assert.deepEqual(lines([folder("/mnt/old", { unreadable: 3, count: 2 })], { compressed: 12 }),
                   ["Moxi couldn't read 3 parts of /mnt/old", "12 Codex sessions there are compressed and not listed"]);
  const closed = view(answer({ folders: [folder("/mnt/old", { state: "offline", count: 2 })] }));
  assert.notEqual(closed.closed, null);
  assert.equal(closed.lines.length, 1);
});

test("the empty line stands only when every folder was read whole, with nothing compressed and no filter", () => {
  const empty = { count: 0, oldest: null, rows: [], folders: [folder("/mnt/old", { count: 0 })] };
  assert.deepEqual(view(answer(empty)).lines, [{ key: "empty", text: OLDER_EMPTY }]);
  assert.equal(view(answer(empty)).count, null);
  assert.deepEqual(view(answer({ ...empty, compressed: 1 })).lines.map((line) => line.key), ["compressed"]);
  assert.deepEqual(view(answer({ ...empty, folders: [folder("/mnt/old", { count: 0, unreadable: 1 })] })).lines
    .map((line) => line.key), ["unread"]);
  // A filter or a find that leaves nothing draws no group, whatever its folders do.
  assert.equal(view(answer(empty), LIST, FOUND), null);
  assert.equal(view(answer({ ...empty, folders: [folder("/mnt/old", { state: "offline", count: 0 })] }), LIST, FOUND), null);
});

test("nothing is drawn without a folder set up, on a server without the route, or before an answer", () => {
  assert.equal(view(answer({ folders: [] })), null);
  assert.equal(olderView(reader(answer(), NONE, { absent: true }), LIST, { times: UTC }), null);
  assert.equal(olderView({ state: null, refused: null, absent: false }, LIST, { times: UTC }), null);
});

test("a find opens the group, and a session the list shows is not drawn there again", () => {
  const list = listOf([{ key: "found", count: 1, rows: [row("old-1", 5, { held_in: "live" })], before: null }], { query: FOUND });
  const drawn = view(answer(), list, FOUND);
  assert.equal(drawn.closed, null);
  assert.deepEqual(drawn.rows.map((one) => one.session), ["old-2"]);
});

test("no word the group draws says archive", () => {
  const value = answer({
    count: 31, before: "p", compressed: 2, program: { count: 1 },
    folders: [folder("/mnt/old", { state: "offline", unreadable: 1, count: 31 }), folder("/mnt/b", { state: "reading", at: null, count: 1 })],
  });
  const state = openOlder(takeOlder(null, value, NONE).state).state;
  for (const drawn of [view(value), olderView({ state, refused: "Moxi couldn't read its list of older sessions.", absent: false },
                                              LIST, { times: UTC })]) {
    for (const text of texts(drawn)) assert.doesNotMatch(text, /archiv/i, text);
  }
});

test("a newer answer keeps the opened group, its pages while they stand, and reads them again when they don't", () => {
  let state = openOlder(takeOlder(null, answer({ count: 31, before: "p1" }), NONE).state).state;
  state = addOlder(state, { kind: "main", before: "p1", pages: 1 }, answer({ rows: [row("old-3", 3)], before: null })).state;
  const same = takeOlder(state, answer({ count: 31, before: "p1" }), NONE);
  assert.equal(same.state.open, true);
  assert.deepEqual(same.state.rows.map((one) => one.session), ["old-1", "old-2", "old-3"]);
  assert.deepEqual(same.reads, []);
  const moved = takeOlder(state, answer({ count: 32, before: "p1" }), NONE);
  assert.deepEqual(moved.state.rows.map((one) => one.session), ["old-1", "old-2"]);
  assert.deepEqual(moved.reads, [{ kind: "main", before: "p1", pages: 1 }]);
});

const answered = (status, data) => Promise.resolve({ status, data });

test("the reader asks with prompt matches, takes the answer, and an older ask's answer changes nothing", async () => {
  const asked = [];
  const waits = [];
  const read = (path) => {
    asked.push(path);
    return new Promise((done) => waits.push(done));
  };
  const older = new OlderReader({ read, onChange: () => {} });
  const first = older.ask(NONE);
  const second = older.ask(FOUND);
  assert.deepEqual(asked, ["api/archived?archived=1", "api/archived?archived=1&find=chart"]);
  waits[1]({ status: 200, data: answer({ count: 5 }) });
  await second;
  waits[0]({ status: 200, data: answer({ count: 9 }) });
  await first;
  assert.equal(older.state.count, 5);
  assert.equal(older.answered, true);
});

test("a 404 means there is no group, a 422's sentence stands and the rows stay, a failure changes nothing", async () => {
  const replies = [];
  const older = new OlderReader({ read: () => replies.shift(), onChange: () => {} });
  replies.push(answered(404, { detail: "no route" }));
  await older.ask(NONE);
  assert.equal(older.absent, true);
  assert.equal(older.answered, true);
  replies.push(answered(200, answer()));
  await older.ask(NONE);
  assert.equal(older.absent, false);
  replies.push(answered(422, { refused: "Moxi couldn't read its list of older sessions." }));
  await older.ask(NONE);
  assert.equal(older.refused, "Moxi couldn't read its list of older sessions.");
  assert.equal(older.state.rows.length, 2);
  replies.push(answered(500, null));
  await older.ask(NONE);
  assert.equal(older.state.rows.length, 2);
  replies.push(Promise.reject(new Error("offline")));
  await older.ask(NONE);
  assert.equal(older.state.rows.length, 2);
});

test("once a query has its answer, a later ask for it is not waited for; a new query's first answer is", async () => {
  const waits = [];
  const older = new OlderReader({ read: () => new Promise((done) => waits.push(done)), onChange: () => {} });
  assert.equal(older.hasAnswered(NONE), false);
  const first = older.ask(NONE);
  assert.equal(older.hasAnswered(NONE), false);
  waits[0]({ status: 200, data: answer() });
  await first;
  assert.equal(older.hasAnswered(NONE), true);
  // The ask after a later read of the list, held by the page server: nothing waits for it.
  void older.ask(NONE);
  assert.equal(older.answers(NONE), false);
  assert.equal(older.hasAnswered(NONE), true);
  assert.equal(older.hasAnswered(FOUND), false);
  // A find is a query of its own: its first answer is waited for.
  const found = older.ask(FOUND);
  assert.equal(older.hasAnswered(FOUND), false);
  waits[2]({ status: 200, data: answer({ count: 1 }) });
  await found;
  assert.equal(older.hasAnswered(FOUND), true);
});

test("somebody with no folder for older sessions: once answered, a held ask changes nothing", async () => {
  for (const reply of [{ status: 200, data: answer({ count: 0, rows: [], oldest: null, folders: [] }) },
                       { status: 404, data: { detail: "Not Found" } }]) {
    const waits = [];
    const older = new OlderReader({ read: () => new Promise((done) => waits.push(done)), onChange: () => {} });
    const first = older.ask(NONE);
    waits[0](reply);
    await first;
    void older.ask(NONE);
    assert.equal(older.hasAnswered(NONE), true);
    assert.equal(olderView(older, LIST, { times: UTC }), null);
  }
});

test("Show reads the next 30 and a program line's rows, each with the group's query", async () => {
  const asked = [];
  const replies = [answered(200, answer({ count: 31, before: "p1", program: { count: 1 } })),
                   answered(200, answer({ rows: [row("old-3", 3)], before: null })),
                   answered(200, answer({ rows: [row("worker", 4, { by_program: true })] }))];
  const older = new OlderReader({ read: (path) => { asked.push(path); return replies.shift(); }, onChange: () => {} });
  await older.ask(FOUND);
  older.showMore();
  older.toggleProgram();
  await new Promise((done) => setTimeout(done, 0));
  await new Promise((done) => setTimeout(done, 0));
  assert.deepEqual(asked.slice(1), ["api/archived?archived=1&before=p1&find=chart",
                                    "api/archived?archived=1&kind=program&find=chart"]);
  assert.deepEqual(older.state.rows.map((one) => one.session), ["old-1", "old-2", "old-3"]);
  assert.deepEqual(older.state.program.rows.map((one) => one.session), ["worker"]);
});
