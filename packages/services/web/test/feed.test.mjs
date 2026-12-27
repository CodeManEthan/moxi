import assert from "node:assert/strict";
import test from "node:test";

import { timesFor } from "../../../ui/web/src/times.ts";

import {
  Feed, parseEnds, parseOne, parseProjects, parseRow, parseRows, parseStatus, RETRIES, serviceName, statusPathOf,
} from "../src/feed.ts";
import { matchesFind } from "../src/list-model.ts";
import { openedLines } from "../src/opened-model.ts";
import { moduleRow, row, rows, timer, triggered } from "./fixtures.mjs";

const settled = () => new Promise((done) => setImmediate(done));

test("module words lead at the desk and the phone keeps the same lines", () => {
  const bare = moduleRow({ title: undefined, purpose: undefined, needed_by: undefined });
  const named = parseRow({ ...bare, title: "Cache watcher", purpose: "Watches caches.", needed_by: "Reports wait." });
  assert.equal(serviceName(named), "Cache watcher");
  assert.equal(serviceName(parseRow(bare)), "watch");
  assert.ok(matchesFind(named, "CACHE WATCHER"));
  assert.ok(matchesFind(named, "cache/watch"));
  const when = { now: 0, times: timesFor({ zone: "UTC", clock: "24-hour" }) };
  const desk = { phone: false, usage: false, modulePage: null };
  const phone = { ...desk, phone: true };
  const lines = openedLines(named, null, null, when, desk);
  assert.equal(lines.find((line) => line.label === "For").text, "Watches caches.");
  assert.equal(lines.find((line) => line.label === "Needs it").text, "Reports wait.");
  assert.equal(openedLines(bare, null, null, when, desk).find((line) => line.label === "For").text, bare.doc);
  assert.deepEqual(openedLines(named, null, null, when, phone), openedLines(bare, null, null, when, phone));
  const slots = openedLines({ ...named, ends_slots: true }, null, null, when, desk);
  assert.equal(slots.find((line) => line.label === "Needs it"), undefined);
});

test("an adopted schedule follows the clock at the desk and stays in machine time", () => {
  const row = timer({ form: "adopted", timing: null });
  const one = { adopted_schedule: { every: null, at: ["15:30"], days: ["mon", "fri"], text: null },
                runs: [], today: null };
  const desk = { phone: false, usage: false, modulePage: null };
  for (const [clock, time] of [["12-hour", "3:30 PM"], ["24-hour", "15:30"]]) {
    const when = { now: 0, times: timesFor({ zone: "UTC", clock }), inMachineZone: false };
    const state = openedLines(row, one, null, when, desk).find((line) => line.label === "State");
    assert.ok(state.more.includes(`On schedule: Mon and Fri at ${time} machine time`));
    const phone = { ...desk, phone: true };
    assert.deepEqual(openedLines(row, one, null, when, phone), openedLines(row, null, null, when, phone));
  }
});

/** A feed over `answers`, read in order. */
function feedOf(answers, parse = parseRows) {
  const reads = [];
  const waits = [];
  let changes = 0;
  const feed = new Feed(async () => { reads.push(1); return answers.shift() ?? { status: 0, data: null }; },
                        parse, () => { changes += 1; }, { wait: async (ms) => { waits.push(ms); } });
  return { feed, reads, waits, changes: () => changes };
}

test("every row form and kind parses, and the value is a copy", () => {
  const failing = timer({ id: "services/report", name: "report",
                          streak: { count: 3, since: "2026-11-03T08:00:00Z", same_exit: true },
                          timing: { every: null, at: ["09:00"], days: ["mon", "fri"] } });
  const data = rows([row(), timer(), failing, moduleRow({ ends_slots: true, has_settings: true }), triggered()]);
  const value = parseRows(data);
  assert.deepEqual(value, data);
  value.rows[0].argv.push("x");
  value.rows[2].timing.days.push("sun");
  assert.equal(data.rows[0].argv.length, 3);
  assert.deepEqual(data.rows[2].timing.days, ["mon", "fri"]);
});

test("the value says whether times are shown in the machine's zone, and an answer that doesn't is", () => {
  assert.equal(parseRows(rows([row()], { in_machine_zone: false })).in_machine_zone, false);
  const { in_machine_zone: _, ...older } = rows([row()]);
  assert.equal(parseRows(older).in_machine_zone, true);
  assert.equal(parseRows(rows([row()], { in_machine_zone: "no" })), null);
});

test("on the phone every redacted text is null, and the rows still parse", () => {
  const phone = row({
    doc: null, detail: null, argv: null, health: null, cwd: "@h/0123456789ab/docs",
    verdict: { state: "fail", reason: null, fix: null, unknown: false, cause: "not-running" },
    checked: { state: "fail", line: null, at: "2026-11-03T10:04:30Z" },
  });
  const value = parseRows(rows([phone, timer({ last_run: { failed: true, text: null, at: null, exit: null } })],
                              { problems: [{ module: "notes", reason: null }] }));
  assert.equal(value.rows[0].verdict.reason, null);
  assert.equal(value.rows[0].verdict.cause, "not-running");
  assert.equal(value.rows[1].last_run.text, null);
  assert.equal(value.rows[0].checked.at, "2026-11-03T10:04:30Z");
  assert.deepEqual(value.problems, [{ module: "notes", reason: null }]);
});

test("a row that isn't one makes the whole list unreadable", () => {
  for (const bad of [
    { ...row(), form: "foreign" },
    { ...row(), kind: "socket" },
    { ...row(), verdict: { state: "bad", reason: "x", fix: null, unknown: false, cause: null } },
    { ...row(), verdict: { state: "fail", reason: "x", fix: null, unknown: false, cause: 3 } },
    { ...row(), verdict: { state: "fail", reason: "x", fix: null, unknown: false } },
    { ...row(), pid: 1.5 },
    { ...row(), argv: "/bin/true" },
    { ...row(), last_run: { failed: "no", text: "ok", at: null } },
    { ...row(), launches_session: null },
    { ...row(), last_run: { failed: true, text: "exit 1", at: null } },
    { ...row(), last_run: { failed: true, text: "exit 1", at: null, exit: "1" } },
    { ...row(), checked: { state: "ok", line: "ok" } },
    { ...row(), streak: { count: 2, since: null } },
    { ...row(), streak: { count: 1.5, since: null, same_exit: true } },
    { ...row(), timing: { every: 5, at: null, days: null } },
    { ...row(), timing: { every: null, at: ["09:00", null], days: null } },
    { ...row(), ends_slots: null },
    { ...row(), has_settings: undefined },
  ]) {
    assert.equal(parseRow(bad), null, JSON.stringify(bad));
    assert.equal(parseRows(rows([row(), bad])), null);
  }
  assert.equal(parseRows({ state: "maybe", detail: null, at: null, rows: [], problems: [] }), null);
  assert.equal(parseRows({ state: "up", detail: null, at: 5, rows: [], problems: [] }), null);
  assert.equal(parseRows(null), null);
});

test("a store that can't be read is the error state with its detail", () => {
  const value = parseRows({ state: "error", detail: "services' store is too new", at: null, rows: [], problems: [] });
  assert.equal(value.state, "error");
  assert.equal(value.detail, "services' store is too new");
});

test("projects and status parse, and each refuses what isn't its shape", () => {
  assert.deepEqual(parseProjects({ projects: [{ key: "alpha", root: "/w/a" }], reason: null }),
                   { projects: [{ key: "alpha", root: "/w/a" }], reason: null });
  assert.equal(parseProjects({ projects: [{ key: "alpha" }], reason: null }), null);
  const status = { job: "k", act: "stop", id: "services/web", state: "done", code: 0, lines: ["stopped"], fix: null };
  assert.deepEqual(parseStatus(status), status);
  assert.deepEqual(parseStatus({ ...status, lines: [null] }).lines, [null]);
  assert.equal(parseStatus({ ...status, state: "removed" }), null);
  assert.equal(parseStatus({ ...status, code: "0" }), null);
});

test("a status link is taken only as services' own status route", () => {
  assert.equal(statusPathOf("/api/status?job=abc_DEF-123"), "api/status?job=abc_DEF-123");
  assert.equal(statusPathOf("api/status?job=abc"), "api/status?job=abc");
  for (const bad of ["/api/other?job=a", "/api/status?job=", "/api/status?job=a&x=1", "//evil/api/status?job=a",
                     "/api/status?job=a/../b", null, 7]) {
    assert.equal(statusPathOf(bad), null, String(bad));
  }
});

test("a 200 gives the value; a 503 is read again after 1 s, and four are a failure", async () => {
  const up = { status: 200, data: rows([row()]) };
  const once = feedOf([up]);
  await once.feed.refresh();
  assert.equal(once.feed.loading, false);
  assert.equal(once.feed.value.rows[0].id, "services/web");
  assert.equal(once.changes(), 1);

  const busy = { status: 503, data: { error: "busy" } };
  const again = feedOf([busy, up]);
  await again.feed.refresh();
  assert.deepEqual(again.waits, [1000]);
  assert.equal(again.feed.failure, null);

  const stuck = feedOf([busy, busy, busy, busy, up]);
  await stuck.feed.refresh();
  assert.equal(stuck.reads.length, RETRIES + 1);
  assert.deepEqual(stuck.feed.failure, { status: 503, why: "services' page server answered 503", said: "busy" });
});

test("a failure keeps the last value, a 422 keeps its refusal, and a 404 is gone", async () => {
  const { feed } = feedOf([{ status: 200, data: rows([row()]) }, { status: 0, data: null },
                           { status: 422, data: { refused: "no row web; fix: moxi services list" } },
                           { status: 404, data: null }]);
  await feed.refresh();
  await feed.refresh();
  assert.equal(feed.value.rows.length, 1);
  assert.deepEqual(feed.failure, { status: 0, why: "no answer from the shell", said: null });
  await feed.refresh();
  assert.equal(feed.failure.said, "no row web; fix: moxi services list");
  await feed.refresh();
  assert.equal(feed.gone, true);
  assert.equal(feed.failure, null);
});

test("a topic event replaces the value at once after a good read", async () => {
  const { feed, reads, changes } = feedOf([{ status: 200, data: rows([row()]) }]);
  await feed.refresh();
  feed.topic(rows([row(), timer()]));
  assert.equal(reads.length, 1);
  assert.equal(feed.value.rows.length, 2);
  assert.equal(changes(), 2);
});

test("a topic event that can't be read, or comes after a failure, reads the route again", async () => {
  const { feed, reads } = feedOf([{ status: 0, data: null }, { status: 200, data: rows([row()]) },
                                  { status: 200, data: rows([]) }]);
  await feed.refresh();
  feed.topic(rows([timer()]));
  await settled();
  assert.equal(reads.length, 2);
  assert.equal(feed.value.rows[0].id, "services/web");
  feed.topic({ nonsense: true });
  await settled();
  assert.equal(reads.length, 3);
  assert.equal(feed.value.rows.length, 0);
});

test("a subscription's first value reads the route again, and each later one is taken at once", async () => {
  const { feed, reads } = feedOf([{ status: 200, data: rows([row()]) }, { status: 200, data: rows([]) }]);
  await feed.refresh();
  const listen = feed.listener();
  listen(rows([row(), timer()]));
  await settled();
  assert.equal(reads.length, 2);
  assert.equal(feed.value.rows.length, 0);
  listen(rows([timer()]));
  assert.equal(reads.length, 2);
  assert.equal(feed.value.rows[0].id, "services/backup");
});

test("a closed feed drops every later answer and event", async () => {
  const { feed, changes } = feedOf([{ status: 200, data: rows([row()]) }]);
  const read = feed.refresh();
  feed.close();
  await read;
  feed.topic(rows([timer()]));
  assert.equal(feed.value, null);
  assert.equal(changes(), 0);
});

test("an opened row's own read and the slots' read parse, and a wrong field refuses the value", () => {
  const value = { row: timer(), log: "journalctl --user -u moxi-backup.service", unit: "moxi-backup.timer",
                  units: ["moxi-backup.timer", "moxi-backup.service"], today: { runs: 3, failed: 1, more: false },
                  runs: [{ at: "2026-11-03T02:00:00Z", result: "ran", exit: 0, seconds: 1.9 },
                         { at: null, result: null, exit: null, seconds: null }] };
  assert.deepEqual(parseOne(value), { adopted_schedule: null, runs: value.runs, log: value.log, unit: value.unit, units: value.units,
                                      today: value.today, approve: null, put_back: null, restarted: null,
                                      switch_label: null });
  assert.equal(parseOne({ ...value, today: null }).today, null);
  assert.equal(parseOne({ ...value, switch_label: "Watch the caches" }).switch_label, "Watch the caches");
  assert.equal(parseOne({ ...value, switch_label: null }).switch_label, null);
  const schedule = { every: null, at: [], days: [], text: "*-*-* 08..11:00:00" };
  assert.deepEqual(parseOne({ ...value, adopted_schedule: schedule }).adopted_schedule, schedule);
  for (const bad of [{ row: {} }, { runs: [{ at: 1 }] }, { units: [null] }, { today: { runs: 1 } }, { log: 3 },
                     { switch_label: 3 }, { adopted_schedule: { ...schedule, text: 3 } }]) {
    assert.equal(parseOne({ ...value, ...bad }), null, JSON.stringify(bad));
  }
  const ends = { read: true, why: null, sessions: [{ slot: 1, label: "fix it" }, { slot: 2, label: null }], open: 1, jobs: 0 };
  assert.deepEqual(parseEnds(ends), ends);
  // Counts the server couldn't read stay null, never 0.
  const unread = { read: false, why: "slots didn't answer", sessions: null, open: null, jobs: null };
  assert.deepEqual(parseEnds(unread), unread);
  for (const bad of [{ read: "yes" }, { sessions: [{ slot: "1" }] }, { open: 1.5 }, { sessions: {} }]) {
    assert.equal(parseEnds({ ...ends, ...bad }), null, JSON.stringify(bad));
  }
});

test("a row's approval and the block a press approves parse, and a wrong field refuses the value", () => {
  const approval = { state: "waiting", reason: null, request: "r-1", digest: "d".repeat(64) };
  assert.deepEqual(parseRow(timer({ approval })).approval, approval);
  assert.equal(parseRow(timer({ approval: null })).approval, null);
  for (const bad of [{ ...approval, state: null }, { ...approval, request: 3 }, "waiting"]) {
    assert.equal(parseRow(timer({ approval: bad })), null, JSON.stringify(bad));
  }
  const approve = { block: ["services/backup runs:", "  /usr/bin/true"], code: "K7Q", request: "r-1",
                    digest: approval.digest, why: null };
  const value = { row: timer({ approval }), runs: [], log: null, unit: null, units: [], today: null, approve };
  assert.deepEqual(parseOne(value).approve, approve);
  const none = { block: null, code: null, request: null, digest: null, why: "mark" };
  assert.deepEqual(parseOne({ ...value, approve: none }).approve, none);
  for (const bad of [{ block: [null] }, { block: "x" }, { why: 1 }]) {
    assert.equal(parseOne({ ...value, approve: { ...approve, ...bad } }), null, JSON.stringify(bad));
  }
});

test("what a press of Put it back changes parses, and a wrong field refuses the value", () => {
  const approval = { state: "changed since approved", reason: null, request: null, digest: "d".repeat(64) };
  const putBack = { digest: "e".repeat(64), notes: ["set outside this unit by /etc/x.conf, which stays."], why: null,
                    lines: [{ file: "/u/moxi-cache-watch.service.d/env.conf", text: "Environment=MODE=fast", goes: true,
                              approved: true }] };
  const value = { row: timer({ approval }), runs: [], log: null, unit: null, units: [], today: null, approve: null,
                  put_back: putBack };
  assert.deepEqual(parseOne(value).put_back, putBack);
  const none = { digest: null, lines: null, notes: [], why: "mark" };
  assert.deepEqual(parseOne({ ...value, put_back: none }).put_back, none);
  for (const bad of [{ lines: "x" }, { lines: [{ file: "/a", text: "b", goes: "yes", approved: false }] },
                     { notes: [1] }, { digest: 3 }]) {
    assert.equal(parseOne({ ...value, put_back: { ...putBack, ...bad } }), null, JSON.stringify(bad));
  }
});

test("how a daemon's last detached restart went parses, and a wrong field refuses the value", () => {
  const restarted = { ok: false, line: "The restart didn't bring it back: Bootstrap failed: 5: Input/output error" };
  const value = { row: timer(), runs: [], log: null, unit: null, units: [], today: null, approve: null,
                  put_back: null, restarted };
  assert.deepEqual(parseOne(value).restarted, restarted);
  assert.equal(parseOne({ ...value, restarted: null }).restarted, null);
  for (const bad of [{ ok: "no" }, { line: null }]) {
    assert.equal(parseOne({ ...value, restarted: { ...restarted, ...bad } }), null, JSON.stringify(bad));
  }
});

test("a row's end, exit code and next run parse; a row without them reads them as null, and a wrong one is no row", () => {
  const known = row({ state: "failed", ended: "2026-11-03T08:19:00Z", exit: 137, next_run: null });
  assert.deepEqual(parseRow(known), known);
  const armed = timer({ next_run: "2026-11-03T13:00:00Z" });
  assert.equal(parseRow(armed).next_run, "2026-11-03T13:00:00Z");
  const { ended: _e, exit: _x, next_run: _n, ...older } = row();
  const parsed = parseRow(older);
  assert.deepEqual([parsed.ended, parsed.exit, parsed.next_run], [null, null, null]);
  assert.equal(parseRow(row({ exit: 1.5 })), null);
  assert.equal(parseRow(row({ ended: 1700000000 })), null);
  assert.equal(parseRow(row({ next_run: false })), null);
});
