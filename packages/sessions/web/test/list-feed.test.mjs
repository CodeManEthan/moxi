import assert from "node:assert/strict";
import test from "node:test";

import { parseArchived, parseFolders, parseList, parseMore, parseSession, readWithTyped } from "../src/list-feed.ts";

const ROW = {
  harness: "claude", session: "s1", path: "/root/s1.jsonl", changed: 1000, size: 10, subagents: 2,
  folder: "/work/proj-a", started: 900, by_program: null, name: null, model: "model-1",
  activity: { at: 1000, who: "agent", text: "Done." }, prompt: { at: 950, text: "Run it.", truncated: false },
  recent: true,
};
const LIST = {
  shape: 1, now: 1000.5, today: "2026-11-08", home: "/home/alice", all: 3, total: 3, unreadable: 0, roots: [],
  harnesses: [{ harness: "claude", count: 3 }],
  groups: [
    { key: "recent", count: 1, rows: [ROW], before: null },
    { key: "2026-11-07", count: 1, rows: [{ ...ROW, session: "s2", recent: false, prompt: null }], before: null, program: { count: 1 } },
    { key: "earlier", count: 1, oldest: 10, before: "p" },
  ],
};
const SESSION = {
  shape: 1, ...ROW, reply: { at: 1000, text: "Done.", truncated: false },
  subagents: [{ description: "Read the logs", agent_type: "scout", started: 960, last_at: 990, last: "Found it." }],
  more: 0, resume: { command: "claude --resume s1", folder: "/work/proj-a" }, today: "2026-11-08", home: "/home/alice",
  prompts: 7,
};

test("a list answer of shape 1 is read with its three kinds of group", () => {
  assert.deepEqual(parseList(LIST), LIST);
  assert.equal(parseList({ ...LIST, shape: 2 }), null);
  assert.equal(parseList(null), null);
  assert.equal(parseList([]), null);
});

test("the prompt fields are optional and checked on a new answer", () => {
  const row = { ...ROW, typed: { at: null, text: "Écho and <b>" } };
  const groups = [{ key: "found", count: 0, rows: [], before: null },
                  { key: "typed", count: 1, rows: [row], before: null }];
  const list = { ...LIST, groups, finds_typed: true, typed_late: false };
  assert.deepEqual(parseList(list), list);
  assert.equal(parseList({ ...list, finds_typed: "yes" }), null);
  assert.equal(parseList({ ...list, typed_late: null }), null);
  const more = { shape: 1, group: "typed", kind: null, rows: [row], before: null, typed_late: true };
  assert.deepEqual(parseMore(more), more);
  assert.equal(parseMore({ ...more, rows: [{ ...row, typed: { at: 0, text: 7 } }] }), null);
  const folders = { shape: 1, folders: [], more: 0, projects: null, projects_detail: null, typed_late: false };
  assert.deepEqual(parseFolders(folders), folders);
  assert.equal(parseFolders({ ...folders, typed_late: 0 }), null);
});

test("only a 400 for an unknown typed key retries each route without it", async () => {
  const old = { status: 400, data: { error: "unknown key: typed" } };
  const bad = { status: 400, data: { error: "over its max length: find" } };
  const good = { status: 200, data: LIST };
  for (const path of ["api/list", "api/more?group=found&find=atlas", "api/folders?find=atlas"]) {
    for (const [first, result] of [[old, good], [bad, bad], [good, good]]) {
      const asked = [];
      const answer = await readWithTyped(async (sent) => {
        asked.push(sent);
        return asked.length === 1 ? first : good;
      }, path);
      const typed = path + (path.includes("?") ? "&" : "?") + "typed=1";
      assert.deepEqual(asked, first === old ? [typed, path] : [typed]);
      assert.equal(answer, result);
    }
  }
});

test("a list answer is read with a harness missing, a failed root and a root listed in part", () => {
  const roots = [{ harness: "codex", root: null, reason: "no such root", parts: null },
                 { harness: "claude", root: "/root", reason: null, parts: 2 }];
  const read = parseList({ ...LIST, roots, harnesses: [], unreadable: null });
  assert.deepEqual(read.roots, roots);
  assert.equal(read.unreadable, null);
});

test("the home folder is read from a list and an opened session, and is null when the answer names none", () => {
  assert.equal(parseList(LIST).home, "/home/alice");
  assert.equal(parseSession(SESSION).home, "/home/alice");
  const { home: _list, ...list } = LIST;
  const { home: _session, ...session } = SESSION;
  assert.equal(parseList(list).home, null);
  assert.equal(parseList({ ...LIST, home: null }).home, null);
  assert.equal(parseSession(session).home, null);
  assert.equal(parseSession({ ...SESSION, home: null }).home, null);
  assert.equal(parseList({ ...LIST, home: 7 }), null);
  assert.equal(parseSession({ ...SESSION, home: 7 }), null);
});

test("a list answer without what the model reads first is not one", () => {
  for (const over of [{ now: "soon" }, { today: "Nov 8" }, { today: null }, { all: null }, { total: "3" },
                      { roots: null }, { roots: [{ harness: 1 }] }, { harnesses: [{ harness: "claude" }] },
                      { groups: null }, { groups: [{ key: "recent" }] },
                      { groups: [{ key: "recent", count: 1, rows: [{ harness: "claude" }] }] },
                      { groups: [{ key: "recent", count: 1, rows: [{ ...ROW, prompt: "Run it." }] }] },
                      { groups: [{ key: "recent", count: 1, rows: [{ ...ROW, started: "soon" }] }] },
                      { groups: [{ key: "2026-11-07", count: 1, rows: [], program: 1 }] },
                      { groups: [{ key: "earlier", count: 1, before: 7 }] }]) {
    assert.equal(parseList({ ...LIST, ...over }), null, JSON.stringify(over));
  }
});

test("a row is read with every fact that can be null as null", () => {
  const bare = { harness: "opencode", session: "ses_1", path: null, changed: null, size: null, subagents: null,
                 folder: null, started: null, by_program: null, name: null, model: null, activity: null,
                 prompt: null, recent: false };
  const read = parseList({ ...LIST, groups: [{ key: "recent", count: 1, rows: [bare], before: null }] });
  assert.deepEqual(read.groups[0].rows, [bare]);
});

test("more is read in both its forms: a group's next rows, and the next older days", () => {
  const rows = { shape: 1, group: "2026-11-07", kind: "program", rows: [ROW], before: "p" };
  assert.deepEqual(parseMore(rows), rows);
  assert.deepEqual(parseMore({ ...rows, group: "found", kind: null, before: null }).kind, null);
  const days = { shape: 1, groups: [LIST.groups[1]], before: null, left: 0 };
  assert.deepEqual(parseMore(days), days);
  for (const bad of [{ ...rows, shape: 2 }, { ...rows, group: undefined }, { ...rows, rows: [{}] }, { ...rows, before: 4 },
                     { ...days, left: undefined }, { ...days, groups: [{ key: "x" }] }, { shape: 1, before: null }]) {
    assert.equal(parseMore(bad), null, JSON.stringify(bad));
  }
});

test("an opened session is read, with its reply, subagents, count of the rest and resume line null or absent", () => {
  assert.deepEqual(parseSession(SESSION), SESSION);
  const { subagents: _, reply: __, ...bare } = SESSION;
  const read = parseSession({ ...bare, more: null, resume: null });
  assert.deepEqual([read.reply, read.subagents, read.more, read.resume], [null, null, null, null]);
  assert.deepEqual(parseSession({ ...SESSION, resume: { command: "codex resume t1", folder: null } }).resume,
                   { command: "codex resume t1", folder: null });
  for (const over of [{ shape: 2 }, { session: null }, { reply: "Done." }, { subagents: 2 }, { more: "1" },
                      { resume: { folder: "/work" } }, { prompt: 4 }, { today: "Nov 8" }, { today: null }]) {
    assert.equal(parseSession({ ...SESSION, ...over }), null, JSON.stringify(over));
  }
  const { today: _today, ...undated } = SESSION;
  assert.equal(parseSession(undated), null);
});

test("an opened session keeps how many prompts a person typed, null where the harness marks none", () => {
  assert.equal(parseSession(SESSION).prompts, 7);
  assert.equal(parseSession({ ...SESSION, prompts: 0 }).prompts, 0);
  assert.equal(parseSession({ ...SESSION, prompts: null }).prompts, null);
  const { prompts: _, ...older } = SESSION;
  assert.equal(parseSession(older).prompts, null);
  assert.equal(parseSession({ ...SESSION, prompts: "7" }), null);
});

test("the folders are read with their counts and how many were left off, and the projects beside them", () => {
  const folders = { shape: 1, folders: [{ folder: "/work/proj-a", count: 2, changed: 1000 },
                                        { folder: "/work/proj-b", count: 1, changed: null }], more: 3,
                    projects: [{ key: "atlas", count: 3, changed: 1000 }], projects_detail: null };
  assert.deepEqual(parseFolders(folders), folders);
  const off = { ...folders, projects: null, projects_detail: "projects is not installed" };
  assert.deepEqual(parseFolders(off), off);
  // An answer from a server that names no projects reads as one with none read.
  const { projects: _projects, projects_detail: _detail, ...older } = folders;
  assert.deepEqual(parseFolders(older), { ...older, projects: null, projects_detail: null });
  for (const bad of [{ ...folders, shape: 0 }, { ...folders, more: null }, { ...folders, folders: [{ folder: "/work" }] },
                     { ...folders, folders: null }, { ...folders, projects: [{ key: "atlas" }] },
                     { ...folders, projects: "atlas" }, { ...folders, projects_detail: 3 }]) {
    assert.equal(parseFolders(bad), null, JSON.stringify(bad));
  }
});

test("a row's project is a key or nothing", () => {
  const row = { harness: "claude", session: "s1", changed: 1, started: null, subagents: null, folder: "/work/a",
                name: null, prompt: null };
  const listOf = (over) => ({ shape: 1, now: 2, today: "2026-11-08", all: 1, total: 1, unreadable: null, roots: [],
                              harnesses: [], home: null, groups: [{ key: "recent", count: 1, before: null,
                                                                    rows: [{ ...row, ...over }] }] });
  assert.notEqual(parseList(listOf({ project: "atlas" })), null);
  assert.notEqual(parseList(listOf({ project: null })), null);
  assert.notEqual(parseList(listOf({})), null);
  assert.equal(parseList(listOf({ project: 7 })), null);
});

const OLDER = {
  count: 1, oldest: 500, before: null, compressed: 2, program: { count: 3 },
  rows: [{ ...ROW, session: "old-1", held_in: "archive", not_downloaded: true, prompt: null, activity: null, recent: false }],
  folders: [{ root: "/mnt/old", harness: "claude", state: "ready", reason: null, read: 10, at: 400, unreadable: 0, count: 4 }],
};

test("the older sessions' answer is read with each folder's count, and without one from an older server", () => {
  assert.deepEqual(parseArchived(OLDER), OLDER);
  const { count, ...uncounted } = OLDER.folders[0];
  assert.equal(count, 4);
  assert.deepEqual(parseArchived({ ...OLDER, folders: [uncounted] }).folders, [uncounted]);
  assert.equal(parseArchived({ ...OLDER, oldest: undefined, before: undefined }).oldest, null);
  assert.equal(parseArchived({ ...OLDER, folders: [{ ...uncounted, count: "4" }] }), null);
  assert.equal(parseArchived({ ...OLDER, program: null }), null);
  assert.equal(parseArchived({ ...OLDER, rows: [{ ...OLDER.rows[0], not_downloaded: "yes" }] }), null);
  assert.equal(parseArchived({ ...OLDER, folders: undefined }), null);
});
