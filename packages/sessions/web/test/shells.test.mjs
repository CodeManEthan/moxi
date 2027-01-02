import assert from "node:assert/strict";
import test from "node:test";

import { countsOf, DEFAULT_LEVELS, threadOf } from "../src/activity.ts";
import {
  LAST_4_KB, paneTail, parseLiveTails, parseShells, ranWords, runningKeys, shellEndWords, shellKey, shellMiniWords, shellsPath, SHELLS_UNREAD, shellsUnread,
  shellStartWords, shellStateWords, shellWhat, shownTail, tailsLive,
} from "../src/shells.ts";
import { itemOf } from "../src/views.ts";

const shell = (over = {}) => ({
  id: "t1", agent: null, command: "uv run pytest -q\nsecond line", description: "Run tests", cwd: null, started_at: 100,
  noted_at: 100, status: "completed", ended_at: 292, exit_code: 0, tail: "ok\n", tail_cut: false, tail_at: 292, ...over,
});
const live = (over = {}) => ({
  key: "k", harness: "codex", session_id: "s", capabilities: ["agents"], trouble: null, facts: null,
  agents: { entries: [], complete: true }, read_error: null, ended_at: null, has_box: false, unread_since: null, ...over,
});
const agent = (id, kind = "shell") => ({ id, kind, state: "running", final: false, description: null });

let line = 0;
const row = (kind, fields = {}) => ({ kind, raw_kind: kind, at: { line: ++line, offset: line * 100 }, unknown: [], ...fields });
const say = (writer, role, text, time) => row("message", { role, text, writer, time });
const facts = (rows, shells) => ({
  rows, items: rows.map(itemOf), atStart: false, startHooks: null, kept: null, mail: null, operators: new Set(), named: null,
  subagents: null, shells,
});

test("sessions' answer is read whole, and an entry that can't be read leaves it not whole", () => {
  const read = parseShells({ entries: [shell(), { id: 3, status: "open" }, shell({ status: "paused" })], complete: true });
  assert.equal(read.entries.length, 1);
  assert.equal(read.complete, false);
  assert.deepEqual(parseShells({ entries: [shell()], complete: true }), { entries: [shell()], complete: true });
  assert.equal(parseShells({ entries: "no" }), null);
  assert.equal(parseShells(null), null);
  assert.equal(parseShells({ entries: [shell({ exit_code: 1.5 })], complete: true }).entries[0].exit_code, null);
});

test("turns' live tails are read by id", () => {
  const tails = parseLiveTails({ entries: [{ id: "9", tail: "x", tail_cut: true, tail_at: 5 }, { id: 4 }], complete: true });
  assert.deepEqual([...tails.keys()], ["9"]);
  assert.deepEqual(tails.get("9"), { id: "9", tail: "x", tail_cut: true, tail_at: 5 });
  assert.equal(parseLiveTails([]), null);
});

test("both routes are asked for one session by harness and id", () => {
  assert.equal(shellsPath("codex", "019a-b"), "api/shells?harness=codex&session=019a-b");
});

test("an open shell runs only while turns lists the session, and where it offers shells only while its whole list names it", () => {
  const open = shell({ status: "open", ended_at: null, exit_code: null });
  const done = shell({ id: "t2" });
  // No turns session: nothing runs.
  assert.deepEqual([...runningKeys([open], null)], []);
  assert.equal(tailsLive(null), false);
  // Claude Code: every open shell of a listed session runs; an ended one never does.
  assert.deepEqual([...runningKeys([open, done], live({ harness: "claude", agents: null }))], [shellKey(open)]);
  // A session that offers `shells` (Codex): only where the whole list names it as a shell.
  const codex = (over) => live({ capabilities: ["agents", "shells"], ...over });
  const named = codex({ agents: { entries: [agent("t1")], complete: true } });
  assert.equal(tailsLive(named), true);
  assert.deepEqual([...runningKeys([open], named)], [shellKey(open)]);
  assert.deepEqual([...runningKeys([open], codex({ agents: { entries: [agent("t1")], complete: false } }))], []);
  assert.deepEqual([...runningKeys([open], codex({ agents: null }))], []);
  assert.deepEqual([...runningKeys([open], codex({ agents: { entries: [agent("t9")], complete: true } }))], []);
  assert.deepEqual([...runningKeys([open], codex({ agents: { entries: [agent("t1", "subagent")], complete: true } }))], []);
  // The capability decides, not the name: a Codex session without `shells` (over ACP) and a
  // harness the page has no note for read as a session whose agent list names no shells.
  for (const other of [live({ agents: null }), live({ harness: "copilot", agents: null })]) {
    assert.equal(tailsLive(other), false);
    assert.deepEqual([...runningKeys([open], other)], [shellKey(open)]);
  }
});

test("a shell's items say how it started and ended, shown and as one line", () => {
  assert.equal(shellWhat(shell()), "Run tests");
  assert.equal(shellWhat(shell({ description: null })), "uv run pytest -q");
  assert.equal(shellWhat(shell({ description: " ", command: null })), null);
  assert.equal(shellStartWords(shell()), "Shell started · Run tests");
  assert.equal(shellStartWords(shell({ description: null, command: null })), "Shell started");
  assert.equal(shellEndWords(shell()), "Shell finished · exit 0 · ran 3m 12s");
  assert.equal(shellEndWords(shell({ status: "failed", exit_code: 1, ended_at: 104 })), "Shell failed · exit 1 · ran 4s");
  assert.equal(shellEndWords(shell({ status: "stopped", exit_code: null })), "Shell stopped");
  assert.equal(shellEndWords(shell({ status: "ended", exit_code: null })), "Shell ended");
  assert.equal(shellEndWords(shell({ started_at: null })), "Shell finished · exit 0");
  assert.equal(shellMiniWords(shell(), true), "Shell · Run tests · exit 0");
  assert.equal(shellMiniWords(shell({ status: "stopped", exit_code: null }), true), "Shell · Run tests · stopped");
  assert.equal(shellMiniWords(shell({ status: "open", ended_at: null, exit_code: null }), false), "Shell · Run tests");
  assert.equal(shellMiniWords(shell({ description: null, command: null, status: "ended", exit_code: null }), true), "Shell · ended");
  assert.equal(ranWords(7322), "2h 2m");
});

test("the pane's state is running, or how it ended; an open shell that doesn't run has none", () => {
  const open = shell({ status: "open", ended_at: null, exit_code: null });
  assert.equal(shellStateWords(open, true), "running");
  assert.equal(shellStateWords(open, false), null);
  assert.equal(shellStateWords(shell(), false), "finished");
  assert.equal(shellStateWords(shell({ status: "failed" }), false), "failed");
});

test("turns' live tail stands in for sessions' only for a running shell, where it was written later", () => {
  const open = shell({ status: "open", tail: "old", tail_at: 50, tail_cut: true });
  const newer = { id: "t1", tail: "new", tail_cut: true, tail_at: 60 };
  assert.deepEqual(paneTail(open, newer, true), { tail: "new", cut: true, at: 60, live: true });
  assert.equal(paneTail(open, newer, false).tail, "old");
  assert.equal(paneTail(open, { ...newer, tail_at: 40 }, true).tail, "old");
  assert.equal(paneTail(open, { ...newer, tail_at: null }, true).tail, "old");
  assert.equal(paneTail(open, null, true).tail, "old");
  assert.equal(paneTail(shell({ tail: null, tail_at: null }), newer, true).tail, "new");
  assert.equal(LAST_4_KB, "last 4 KB");
});

test("the tail is drawn without the terminal's escapes and control characters, each line after its last carriage return", () => {
  assert.equal(shownTail("\x1b[1;32mPASS\x1b[0m a.ts\r\n"), "PASS a.ts\n");
  assert.equal(shownTail("10%\r50%\r100%\ndone"), "100%\ndone");
  assert.equal(shownTail("\x1b]0;title\x07x\x1b]8;;http://a\x1b\\link\x1b]8;;\x1b\\"), "xlink");
  assert.equal(shownTail("a\tb\x00\x08c\x7f\x1bM\x9b2Kd"), "a\tbcd");
  assert.equal(shownTail("bell\x07 and\x0c form"), "bell and form");
  assert.equal(shownTail("cut \x1b]0;never ends"), "cut ");
});

test("a shell's start and end are Background items in the thread's time order, inside the records' span", () => {
  const rows = [say("person", "user", "go", 100), say("model", "assistant", "started", 150), say("person", "user", "and?", 400)];
  const shells = [
    shell({ id: "a", noted_at: 120, started_at: 120, ended_at: 300 }),
    shell({ id: "b", noted_at: 50, started_at: 50, ended_at: 200 }),
    shell({ id: "c", noted_at: 160, started_at: 160, status: "open", ended_at: null, exit_code: null }),
    shell({ id: "d", noted_at: 310, started_at: null, status: "ended", ended_at: 310, exit_code: null }),
  ];
  const items = threadOf(facts(rows, shells));
  const seen = items.map((item) => (item.type === "shell" ? `${item.shell.id}:${item.ended ? "end" : "start"}` : item.type));
  // b started before the records and is left out there; its end is inside. d's start was
  // never seen, so only its end is drawn. c has no end.
  assert.deepEqual(seen, ["record", "a:start", "record", "c:start", "b:end", "a:end", "d:end", "record"]);
  const a = items.filter((item) => item.type === "shell" && item.shell.id === "a");
  assert.deepEqual(a.map((item) => [item.kind, item.paired]), [["bg", true], ["bg", true]]);
  assert.equal(items.find((item) => item.type === "shell" && item.shell.id === "c").paired, false);
  assert.equal(countsOf(items).bg, 5);
  assert.equal(countsOf(items, { ...DEFAULT_LEVELS, bg: "minimal" }).bg, 4);
  assert.equal(countsOf(items, { ...DEFAULT_LEVELS, bg: "shown" }).bg, 5);
  assert.equal(countsOf(items, { ...DEFAULT_LEVELS, bg: "hidden" }).bg, 5);
  // Unread shells add nothing.
  assert.deepEqual(threadOf(facts(rows, null)).map((item) => item.type), ["record", "record", "record"]);
});

test("a shell's id given again in one session is two shells", () => {
  const rows = [say("person", "user", "go", 100), say("person", "user", "end", 500)];
  const items = threadOf(facts(rows, [shell({ noted_at: 110, started_at: 110, ended_at: 120 }),
                                      shell({ noted_at: 200, started_at: 200, ended_at: 220 })]));
  const keys = items.filter((item) => item.type === "shell").map((item) => item.key);
  assert.equal(new Set(keys).size, 4);
});

test("an older session's shells are read with the key, and a read that left some out says so", () => {
  assert.equal(shellsPath("claude", "s1", true), "api/shells?harness=claude&session=s1&archived=1");
  assert.equal(shellsPath("claude", "s1"), "api/shells?harness=claude&session=s1");
  assert.equal(shellsUnread(200, { entries: [], complete: true }), false);
  assert.equal(shellsUnread(200, { entries: [], complete: false }), true);
  assert.equal(shellsUnread(422, null), true);
  assert.equal(shellsUnread(200, null), true);
  assert.equal(SHELLS_UNREAD, "Moxi couldn't read all of this session's background shells.");
  assert.doesNotMatch(SHELLS_UNREAD, /archiv/i);
});
