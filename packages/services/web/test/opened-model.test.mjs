import assert from "node:assert/strict";
import test from "node:test";

import { noRawTimes, timesFor } from "../../../ui/web/src/times.ts";

import {
  APPROVAL_WORDS, approving, BLOCK_LONG, puttingBack, BLOCK_UNREAD, footLinks, KNOWN, NO_MARK, lengthWords, needsIt, NOT_KNOWN, openedLines, runsAgain, runWords, TASK_JUDGED, TASK_KNOWN, TASK_NOT_KNOWN,
} from "../src/opened-model.ts";
import { moduleRow, row, timer, triggered } from "./fixtures.mjs";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const WHEN = { now: Date.parse("2026-11-03T12:00:00Z") / 1000, times: UTC };
const DESK = { phone: false, usage: true, modulePage: null };
const PHONE = { phone: true, usage: false, modulePage: null };
const verdict = (state, cause, more = {}) => ({ state, reason: "r", fix: null, unknown: false, cause, ...more });
const one = (more = {}) => ({ runs: [], log: null, unit: null, units: [], today: null, ...more });
const labels = (lines) => lines.map((l) => l.label);
const line = (lines, label) => lines.find((l) => l.label === label);

test("his running daemon's lines, in the drawing's order", () => {
  const r = row({ verdict: verdict("ok", "running"), since: "2026-11-03T08:19:00Z", cwd: "/home/me/docs",
                  health: ["/usr/bin/curl", "-f", "localhost"], checked: { state: "ok", line: "200", at: "2026-11-03T11:59:00Z" } });
  const lines = openedLines(r, one({ log: "journalctl --user -u moxi-web.service", unit: "moxi-web.service",
                                    units: ["moxi-web.service"] }), null, WHEN, DESK);
  assert.deepEqual(labels(lines), ["For", "State", "Health", "Log", "Command", "Unit", "Details"]);
  assert.deepEqual(line(lines, "State"), { label: "State", text: "Running since 08:19.", dim: "pid 4242", mono: null, copy: false,
                                           more: [] });
  assert.equal(line(lines, "Log").copy, true);
  assert.equal(line(lines, "Unit").copy, true);
  assert.equal(line(lines, "Health").text, "ok: 200");
  assert.equal(line(lines, "Health").dim, "checked 11:59 · your own check, run every 30 s while this page is open");
  assert.equal(line(lines, "Health").mono, "/usr/bin/curl -f localhost");
  assert.deepEqual(line(lines, "Command"), { label: "Command", text: null, mono: "/usr/bin/python3 -m http.server",
                                             dim: "keeps running · on at login", more: ["Folder /home/me/docs"] });
  assert.equal(line(lines, "Unit").dim, "a command you added; Moxi wrote the unit");
  assert.deepEqual(line(lines, "Details").more, ["r", "services/web", "moxi-web.service"]);
});

test("a triggered row's Unit line says another unit's run starts it", () => {
  const lines = openedLines(triggered(), one({ unit: "note@tick.service", units: ["note@tick.service"] }), null, WHEN, DESK);
  assert.equal(line(lines, "Unit").mono, "note@tick.service");
  assert.equal(line(lines, "Unit").dim, "triggered; it runs when another unit's run ends");
});

test("a down row's State is its sentence, and a fix that isn't a foot act shows as a command", () => {
  const down = row({ verdict: verdict("fail", "not-running", { fix: "moxi services start web" }), state: "failed" });
  const state = line(openedLines(down, null, null, WHEN, DESK), "State");
  assert.equal(state.text, "It failed and is not running.");
  assert.equal(state.dim, null);
  assert.equal(state.mono, null);
  const missing = moduleRow({ verdict: verdict("fail", "missing", { fix: "moxi install cache" }) });
  assert.equal(line(openedLines(missing, null, null, WHEN, DESK), "State").mono, "moxi install cache");
  assert.equal(line(openedLines(missing, null, null, WHEN, DESK), "State").copy, true);
});

test("a timer's State, Last runs and Usage", () => {
  const t = timer({ verdict: verdict("ok", "armed"), launches_session: true });
  const runs = [{ at: "2026-11-03T02:00:00Z", result: "ran", exit: 1, seconds: 12.4 },
                { at: "2026-11-03T03:00:00Z", result: "off", exit: null, seconds: null },
                { at: "2026-11-03T04:00:00Z", result: "not-started", exit: null, seconds: null },
                { at: "2026-11-03T05:00:00Z", result: "ran", exit: 0, seconds: 432 }];
  const lines = openedLines(t, one({ runs, today: { runs: 5, failed: 1, more: false } }), null, WHEN, DESK);
  assert.deepEqual(line(lines, "State").more, ["On schedule: every 5 minutes", "5 runs today, 1 failed"]);
  assert.deepEqual(line(lines, "Last runs").more,
                   ["05:00 ok · 7 min 12 s", "04:00 did not start", "03:00 held off by its switch", "02:00 exit 1 · 12.4 s"]);
  assert.deepEqual(line(lines, "Usage").link, { text: "Usage", module: "usage", route: "" });
  assert.equal(line(openedLines(t, null, null, WHEN, { ...DESK, usage: false }), "Usage").link, null);
  const openRuns = [
    { at: "2026-11-03T02:00:00Z", result: "ran", exit: 0, seconds: 10 },
    { at: "2026-11-03T05:00:00Z", result: "ran", exit: null, seconds: null },
  ];
  const start = Date.parse("2026-11-03T05:00:00Z") / 1000;
  const launches = [
    { runUnit: t.id, started: start + 1, name: "Week notes", harness: "claude", sessionId: "s-week" },
    { runUnit: t.id, started: start + 20, name: "later", harness: "claude", sessionId: "s-later" },
    { runUnit: "services/other", started: start + 1, name: "elsewhere", harness: "claude", sessionId: "s-else" },
  ];
  const named = openedLines(t, one({ runs: openRuns }), null, WHEN, { ...DESK, sessions: true, launches });
  assert.deepEqual(line(named, "Last runs").more, [
    { text: "05:00 ok", name: "later", tail: ", and 1 more",
      link: { text: "later", module: "sessions", route: "claude/s-later" } },
    "02:00 ok · 10 s",
  ]);
  const phone = openedLines(t, one({ runs: openRuns }), null, WHEN, { ...PHONE, sessions: true, launches });
  assert.deepEqual(line(phone, "Last runs").more,
                   line(openedLines(t, one({ runs: openRuns }), null, WHEN, PHONE), "Last runs").more);
  const more = openedLines(t, one({ today: { runs: 500, failed: 0, more: true } }), null, WHEN, DESK);
  assert.equal(line(more, "State").more[1], "500+ runs today, none failed");
  assert.equal(lengthWords(1.94), "1.9 s");
  assert.equal(lengthWords(7500), "2 h 5 min");
  assert.equal(runWords({ at: null, result: "unreadable", exit: null, seconds: null }, WHEN), "can't be read");
});

test("close runs of a timer each name their own session once", () => {
  const t = timer({ launches_session: true });
  const runs = [
    { at: "2026-11-03T10:00:00Z", result: "ran", exit: 0, seconds: 0.4 },
    { at: "2026-11-03T10:00:01Z", result: "ran", exit: 0, seconds: 0.4 },
  ];
  const start = Date.parse(runs[0].at) / 1000;
  const launches = [
    { runUnit: t.id, started: start + 0.9, name: "First notes", harness: null, sessionId: null },
    { runUnit: t.id, started: start + 1.2, name: "Second notes", harness: null, sessionId: null },
  ];
  const lines = openedLines(t, one({ runs }), null, WHEN, { ...DESK, launches });
  assert.deepEqual(line(lines, "Last runs").more.map(({ name, tail }) => [name, tail]),
                   [["Second notes", ""], ["First notes", ""]]);
});

test("Moxi's row: its check, Switch, Unit, and the foot's links", () => {
  const m = moduleRow({ verdict: verdict("ok", "running"), has_settings: true, flag: true,
                        checked: { state: "ok", line: "watching 3 caches", at: "2026-11-03T11:58:00Z" } });
  const lines = openedLines(m, one({ unit: "moxi-cache-watch.service" }), null, WHEN, DESK);
  assert.deepEqual(labels(lines), ["For", "State", "Switch", "Unit", "Details"]);
  assert.deepEqual(line(lines, "State").more, ["healthy: watching 3 caches, checked 11:58"]);
  assert.deepEqual(line(lines, "Switch"), { label: "Switch", text: "on", dim: "cache.watch.enabled",
                                            link: { text: "Settings › cache", module: "ui", route: "settings/cache" } });
  assert.equal(line(lines, "Unit").dim, "comes with cache");
  // A setting with a label leads with it at the desk, its key dim after it; the phone,
  // which gets no label, shows the line as without one.
  const labelled = one({ unit: "moxi-cache-watch.service", switch_label: "Watch the caches" });
  assert.deepEqual(line(openedLines(m, labelled, null, WHEN, DESK), "Switch"),
                   { label: "Switch", text: "Watch the caches: on", dim: "cache.watch.enabled",
                     link: { text: "Settings › cache", module: "ui", route: "settings/cache" } });
  assert.equal(line(openedLines(moduleRow({ flag: false }), labelled, null, WHEN, DESK), "Switch").text,
               "Watch the caches: off");
  assert.equal(line(openedLines(moduleRow({ flag: null }), labelled, null, WHEN, DESK), "Switch").text,
               "Watch the caches: can't be read");
  assert.deepEqual(line(openedLines(m, labelled, null, WHEN, PHONE), "Switch"), line(lines, "Switch"));
  assert.deepEqual(line(openedLines(m, one({ switch_label: null }), null, WHEN, DESK), "Switch"), line(lines, "Switch"));
  assert.deepEqual(line(openedLines(m, null, null, WHEN, DESK), "Switch"), line(lines, "Switch"));
  const bare = moduleRow({ switch: null, has_switch: false, verdict: verdict("ok", "running") });
  assert.equal(line(openedLines(bare, one({ unit: "u" }), null, WHEN, DESK), "Unit").dim,
               "comes with cache · on while cache is installed");
  assert.deepEqual(footLinks(m, DESK), [{ text: "Modules", module: "ui", route: "modules" },
                                        { text: "Settings › cache", module: "ui", route: "settings/cache" }]);
  assert.deepEqual(footLinks(m, { ...DESK, modulePage: "cache" })[0], { text: "cache", module: "cache", route: "" });
  assert.deepEqual(footLinks(row(), DESK), []);
});

test("Needs it on slots' server: sessions, nothing, unread absent, the phone's count", () => {
  const ends = { read: true, why: null, sessions: [{ slot: 1, label: "fix the tests" }, { slot: 3, label: null }], open: 1, jobs: 2 };
  assert.equal(needsIt(ends, false),
               "2 sessions are running in its slots: fix the tests in slot 1, slot 3. Stopping or restarting it ends them. · 1 open slot · 2 jobs");
  assert.equal(needsIt(ends, true), "2 sessions are running in its slots. Stopping or restarting it ends them. · 1 open slot · 2 jobs");
  assert.equal(needsIt({ ...ends, sessions: [], open: 0, jobs: 0 }, false), "Nothing is running in its slots.");
  assert.equal(needsIt({ read: false, why: "x", sessions: null, open: null, jobs: null }, false), null);
  assert.equal(needsIt(null, false), null);
  const server = moduleRow({ id: "slots/server", module: "slots", name: "server", ends_slots: true,
                             verdict: verdict("ok", "running") });
  assert.ok(labels(openedLines(server, null, ends, WHEN, DESK)).includes("Needs it"));
  assert.ok(!labels(openedLines(server, null, null, WHEN, DESK)).includes("Needs it"));
});

test("the phone gets only the lines whose facts reach it", () => {
  const r = row({ doc: null, argv: null, health: null, detail: null, verdict: verdict("ok", "running", { reason: null }),
                  launches_session: true });
  const lines = openedLines(r, one({ log: null, unit: "moxi-web.service" }), null, WHEN, PHONE);
  assert.deepEqual(labels(lines), ["State", "Usage", "Unit"]);
});

test("an adopted Windows timer says what Task Scheduler keeps and what it doesn't, before its Unit", () => {
  const task = timer({ form: "adopted", platform: "win32", argv: null, doc: null, unit: "\\Backup\\PhotoSync",
                       verdict: verdict("ok", "armed") });
  const lines = openedLines(task, one({ unit: "\\Backup\\PhotoSync" }), null, WHEN, DESK);
  assert.deepEqual(labels(lines), ["State", KNOWN, NOT_KNOWN, "Unit", "Details"]);
  assert.equal(line(lines, KNOWN).text, "whether the task is enabled, when it last ran, and that run's result code");
  assert.equal(TASK_KNOWN, line(lines, KNOWN).text);
  assert.equal(line(lines, NOT_KNOWN).text, TASK_NOT_KNOWN);
  assert.ok(TASK_NOT_KNOWN.endsWith("Task Scheduler keeps neither."));
  assert.deepEqual(line(lines, NOT_KNOWN).more, [TASK_JUDGED]);
  assert.equal(line(lines, "Unit").dim, "adopted; Moxi never writes its file");
  // Not on another system, not for a daemon, and not for his written timer there.
  for (const other of [{ platform: "linux" }, { kind: "daemon" }, { form: "written" }]) {
    assert.ok(!labels(openedLines({ ...task, ...other }, null, null, WHEN, DESK)).includes(KNOWN), JSON.stringify(other));
  }
});

test("ui's shell says its Stop is done at the terminal, with the command to copy, before its Unit", () => {
  const shell = moduleRow({ id: "ui/shell", module: "ui", name: "shell", has_switch: false, switch: null,
                            verdict: verdict("ok", "running") });
  const lines = openedLines(shell, one({ unit: "moxi-ui-shell.service" }), null, WHEN, DESK);
  assert.deepEqual(labels(lines).slice(-3), ["Stop", "Unit", "Details"]);
  assert.deepEqual(line(lines, "Stop"), { label: "Stop", text: "Stopping it closes this page, so it is done at the terminal:",
                                          mono: "moxi services stop ui/shell", copy: true });
  assert.equal(line(openedLines(shell, one(), null, WHEN, PHONE), "Stop"), undefined);
  assert.equal(line(openedLines(moduleRow({ verdict: verdict("ok", "running") }), one(), null, WHEN, DESK), "Stop"), undefined);
});

const WAITING = { state: "waiting", reason: null, request: "r-1", digest: "d".repeat(64) };
const BLOCK = { block: ["services/backup runs:", "  /usr/bin/true"], code: "K7Q", request: "r-1",
                digest: WAITING.digest, why: null };
const NO_BLOCK = (why) => ({ block: null, code: null, request: null, digest: null, why });

test("the Approval line follows State, with the state's words and why it ended", () => {
  const waiting = openedLines(timer({ approval: WAITING }), one(), null, WHEN, DESK);
  assert.deepEqual(labels(waiting).slice(0, 3), ["For", "State", "Approval"]);
  assert.equal(line(waiting, "Approval").text, "waiting for your approval");
  const ended = openedLines(timer({ approval: { ...WAITING, state: "ended", reason: "revoked" } }), one(), null, WHEN, PHONE);
  assert.deepEqual([line(ended, "Approval").text, line(ended, "Approval").dim], [APPROVAL_WORDS.ended, "revoked"]);
  // A state services adds later is shown as it comes; a row with no approval has no line.
  const later = openedLines(timer({ approval: { ...WAITING, state: "held" } }), one(), null, WHEN, DESK);
  assert.equal(line(later, "Approval").text, "held");
  assert.equal(line(openedLines(timer(), one(), null, WHEN, DESK), "Approval"), undefined);
});

test("the approve part: the block whole with its code, or why there is no Approve", () => {
  const waiting = timer({ approval: WAITING });
  assert.deepEqual(approving(waiting, BLOCK), { block: BLOCK.block, code: "K7Q", note: null, command: null });
  assert.deepEqual(approving(waiting, NO_BLOCK("mark")), { block: null, code: null, note: NO_MARK, command: null });
  assert.equal(approving(waiting, NO_BLOCK("unread")).note, BLOCK_UNREAD);
  assert.deepEqual(approving(waiting, NO_BLOCK("long")),
                   { block: null, code: null, note: BLOCK_LONG, command: "moxi services approve backup" });
  assert.equal(approving(moduleRow({ approval: WAITING }), NO_BLOCK("long")).command,
               "moxi services approve cache/watch");
  // Nothing to say: already approved, no read yet, or a row with no approval of its own.
  assert.equal(approving(waiting, NO_BLOCK("approved")), null);
  assert.equal(approving(waiting, null), null);
  assert.equal(approving(timer(), BLOCK), null);
});

test("the put-back part: the lines that go and come back, by file, the approved ones marked, and the notes", () => {
  const changed = moduleRow({ approval: { state: "changed since approved", reason: null, request: null, digest: "d".repeat(64) } });
  const drawn = { digest: "e".repeat(64), notes: ["a note"], why: null, lines: [
    { file: "/u/a.service", text: "Environment=MODE=fast", goes: true, approved: true },
    { file: "/u/a.service", text: "Environment=MODE=slow", goes: false, approved: false },
    { file: "/u/a.service.d/limit.conf", text: "MemoryMax=1G", goes: true, approved: false },
  ] };
  assert.deepEqual(puttingBack(changed, drawn), { notes: ["a note"], files: [
    { file: "/u/a.service", goes: [{ text: "Environment=MODE=fast", approved: true }], back: ["Environment=MODE=slow"] },
    { file: "/u/a.service.d/limit.conf", goes: [{ text: "MemoryMax=1G", approved: false }], back: [] },
  ] });
  // No mark (the approve part says why), nothing to put back, no approval of its own.
  assert.equal(puttingBack(changed, { digest: null, lines: null, notes: [], why: "mark" }), null);
  assert.equal(puttingBack(changed, null), null);
  assert.equal(puttingBack(moduleRow(), drawn), null);
});

test("a failed timer's State says when it runs again, only when that is known and ahead", () => {
  const failing = (fields = {}) => timer({ verdict: verdict("warn", "last-run"), state: "active",
    last_run: { failed: true, text: "exit 1", at: "2026-11-03T02:00:00Z", exit: 1 }, ...fields });
  assert.deepEqual(line(openedLines(failing({ next_run: "2026-11-03T13:00:00Z" }), null, null, WHEN, DESK), "State").more,
                   ["It runs again at 13:00.", "On schedule: every 5 minutes"]);
  assert.deepEqual(line(openedLines(failing({ next_run: "2026-11-04T00:00:00Z" }), null, null, WHEN, PHONE), "State").more,
                   ["It runs again tomorrow 00:00.", "On schedule: every 5 minutes"]);
  for (const next of [null, "2026-11-03T11:00:00Z"]) {
    assert.deepEqual(line(openedLines(failing({ next_run: next }), null, null, WHEN, DESK), "State").more,
                     ["On schedule: every 5 minutes"]);
  }
  const fine = timer({ verdict: verdict("ok", "armed"), state: "active", next_run: "2026-11-03T13:00:00Z" });
  assert.equal(line(openedLines(fine, null, null, WHEN, DESK), "State").text, "Last ran 10:00 · next 13:00.");
  assert.equal(runsAgain("3:15 AM"), "It runs again at 3:15 AM.");
});

test("a down daemon's State is its exit code's sentence", () => {
  const down = row({ verdict: verdict("fail", "not-running"), state: "failed", pid: null, since: null,
                     ended: "2026-11-03T08:19:00Z", exit: 2 });
  assert.equal(line(openedLines(down, null, null, WHEN, DESK), "State").text, "It exited with code 2 and is not running.");
});
