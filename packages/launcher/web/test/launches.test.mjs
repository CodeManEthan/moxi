import assert from "node:assert/strict";
import test from "node:test";

import {
  addressOf, hasMore, homeLaunch, keptOlder, launchTime, onePath, PAGE, requestOf, rowReport, SHOWN, shownLaunches, stateWord,
  todayWords,
} from "../src/launches-model.ts";
import { launchesView } from "../src/panel.ts";

import { timesFor } from "../../../ui/web/src/times.ts";

// Every time here is in UTC on the 24-hour clock, so each test holds at any local time.
const TIMES = timesFor({ zone: "UTC", clock: "24-hour" });
const NOW = Date.parse("2026-11-26T12:00:00Z") / 1000;
const at = (day, hour = 9, minute = 30) => new Date(Date.UTC(2026, 10, day, hour, minute)).toISOString();
const hhmm = (stamp) => TIMES.clock(stamp);

/** One launch log row as `/api/launches` sends it. */
const row = (request, more = {}) => ({
  request_id: request, created_at: at(26), updated_at: at(26), actor: "operator", harness: "claude", target: "slot",
  state: "first-sent", reason: null, posture: "operator", stale: false, preset_kind: "project", preset_name: "kestrel",
  slot: "3", cwd: "/work/kestrel", project_key: "kestrel", identity: "kestrel-lead", scope: null, session_id: `s-${request}`,
  relaunch_of: null, resume_of: null, name: "kestrel-lead", model: "opus", effort: "high", ...more,
});
const feed = (value, extra = {}) => ({ loading: false, gone: false, failure: null, value, ...extra });
const up = (rows) => feed({ state: "up", detail: null, launches: rows });
const live = (...requests) => feed({
  state: "up", detail: null, refused: null,
  sessions: requests.map((request) => ({ session_id: `s-${request}`, request_id: request, relaunch: null, recycle: null,
                                         keep_warm: null, red: false, since: null, why: null, word: null, run_id: null,
                                         unreadable: null })),
});
const item = (more = {}, states = null) => launchesView(up([row("r1", more)]), states, TIMES).rows[0];

// --- each launch ---------------------------------------------------------------------------

test("a launch reads its time, name, preset, harness, model and effort", () => {
  const shown = homeLaunch(item(), TIMES, NOW);
  assert.deepEqual([shown.time, shown.name, shown.how], [hhmm(at(26)), "kestrel-lead", "project preset kestrel · claude · opus · high"]);
  assert.equal(shown.where, "slot 3 · kestrel-lead");
  assert.equal(shown.cwd, "/work/kestrel");
  // What it doesn't set is left out.
  const bare = homeLaunch(item({ preset_kind: null, preset_name: null, model: null, effort: null, identity: null,
                                 target: "headless", slot: null, name: "kestrel 09:30" }), TIMES, NOW);
  assert.deepEqual([bare.how, bare.where, bare.name], ["claude", "headless", "kestrel 09:30"]);
  assert.equal(homeLaunch(item({ preset_kind: "seat", preset_name: "ui lead" }), TIMES, NOW).how, "seat preset ui lead · claude · opus · high");
});

test("a launch made before today shows its date, with the year when that isn't this one", () => {
  const then = at(24, 16, 21);
  assert.equal(launchTime(then, TIMES, NOW), "Nov 24");
  const lastYear = new Date(Date.UTC(2025, 11, 31, 23, 59)).toISOString();
  assert.equal(launchTime(lastYear, TIMES, NOW), "2025-12-31");
  // A minute after midnight today is today; a minute before it is not.
  assert.equal(launchTime(new Date(Date.UTC(2026, 10, 26, 0, 1)).toISOString(), TIMES, NOW), "00:01");
  assert.notEqual(launchTime(new Date(Date.UTC(2026, 10, 25, 23, 59)).toISOString(), TIMES, NOW), "23:59");
  assert.equal(launchTime("not a time", TIMES, NOW), "");
});

test("a launch that has not started says its launch state; one that started says running or ended", () => {
  assert.equal(stateWord(item({ state: "spawning" })), "spawning");
  assert.equal(stateWord(item({ state: "spawning", stale: true })), "spawning (stale)");
  assert.equal(stateWord(item({ state: "failed", reason: "occupied" })), "failed");
  assert.equal(stateWord(item({ state: "first-sent" }, live("r1"))), "running");
  assert.equal(stateWord(item({ state: "ready" }, live("r1"))), "running");
  assert.equal(stateWord(item({ state: "first-sent" }, live("r2"))), "ended");
  assert.equal(stateWord(item({ state: "first-sent" })), "ended");
  // A stale row that started says running or ended like any other: the mark is for a
  // launch that never started.
  assert.equal(stateWord(item({ state: "sending", stale: true }, live("r1"))), "running");
  assert.equal(stateWord(item({ state: "sending", stale: true })), "ended");
});

test("a failed launch carries its reason and is marked; only a live one has a session for its state cell", () => {
  const failed = homeLaunch(item({ state: "failed", reason: "slots refused the slot" }), TIMES, NOW);
  assert.deepEqual([failed.failed, failed.reason, failed.session], [true, "slots refused the slot", null]);
  const running = homeLaunch(item({}, live("r1")), TIMES, NOW);
  assert.deepEqual([running.failed, running.session], [false, "s-r1"]);
  assert.equal(homeLaunch(item(), TIMES, NOW).session, null);
});

// --- the row's line -------------------------------------------------------------------------

test("the count says today's launches, and the row is held open and bare", () => {
  const rows = [row("r1"), row("r2", { created_at: at(26, 0, 5) }), row("r3", { created_at: at(25, 23, 55) })];
  assert.deepEqual(rowReport(launchesView(up(rows), null, TIMES), false, TIMES, NOW),
                   { parts: [{ text: "2 today" }], needs: 0, opens: true, open: true, bare: true });
  assert.equal(rowReport(launchesView(up([row("r3", { created_at: at(20) })]), null, TIMES), false, TIMES, NOW).parts[0].text, "none today");
  // Every row read is today's and an older page may hold more.
  const view = launchesView(up([row("r1"), row("r2")]), null, TIMES);
  assert.equal(todayWords(view.rows, true, TIMES, NOW), "2+ today");
  assert.equal(todayWords(view.rows, false, TIMES, NOW), "2 today");
});

test("nothing launched, the log not read yet or gone report no row; a log that can't be read says so", () => {
  assert.equal(rowReport(launchesView(up([]), null, TIMES), false, TIMES, NOW), null);
  assert.equal(rowReport(launchesView(feed(null, { loading: true }), null, TIMES), false, TIMES, NOW), null);
  assert.equal(rowReport(launchesView(feed(null, { gone: true }), null, TIMES), false, TIMES, NOW), null);
  assert.deepEqual(rowReport(launchesView(feed({ state: "error", detail: "x", launches: [] }), null, TIMES), false, TIMES, NOW).parts,
                   [{ text: "can't be read" }]);
  // The page server out of reach keeps the rows read, and their count.
  const kept = launchesView(up([row("r1")]), null, TIMES);
  const failed = launchesView({ ...up([row("r1")]), failure: { status: 0, why: "no answer" } }, null, TIMES);
  assert.deepEqual(rowReport(failed, false, TIMES, NOW), rowReport(kept, false, TIMES, NOW));
});

// --- the list -------------------------------------------------------------------------------

test("the list shows the newest launches, an addressed one, and with All launches every one read", () => {
  const rows = Array.from({ length: SHOWN + 3 }, (_, n) => row(`r${n}`));
  const view = launchesView(up(rows), null, TIMES);
  assert.deepEqual(shownLaunches(view, false).map((r) => r.request), ["r0", "r1", "r2", "r3", "r4"]);
  assert.deepEqual(shownLaunches(view, false, new Set(["r7"])).map((r) => r.request), ["r0", "r1", "r2", "r3", "r4", "r7"]);
  assert.equal(shownLaunches(view, true).length, SHOWN + 3);
  assert.equal(hasMore(view, false, false), true);
  assert.equal(hasMore(view, true, false), false);
  assert.equal(hasMore(view, true, true), true);
  const few = launchesView(up(rows.slice(0, SHOWN)), null, TIMES);
  assert.equal(hasMore(few, false, false), false);
  assert.equal(hasMore(launchesView(feed({ state: "error", detail: "x", launches: [] }), null, TIMES), false, true), false);
  assert.equal(PAGE, 50);
});

test("a row a new launch pushes off the newest page is kept ahead of the older pages read", () => {
  const ids = (rows) => rows.map((item) => item.request_id);
  const [n3, n2, n1, o1, o2] = ["n3", "n2", "n1", "o1", "o2"].map((request) => row(request));
  // The newest page held n2 and n1, an older page o1 and o2; a new launch n3 pushes n1 off.
  assert.deepEqual(ids(keptOlder([n2, n1], [n3, n2], [o1, o2])), ["n1", "o1", "o2"]);
  // Nothing lost, nothing added; a lost row an older page already holds is held once.
  assert.deepEqual(ids(keptOlder([n2, n1], [n3, n2, n1], [o1])), ["o1"]);
  assert.deepEqual(ids(keptOlder([n2, n1], [n3, n2], [n1, o1])), ["n1", "o1"]);
  // Before the first read there is nothing to lose.
  assert.deepEqual(ids(keptOlder([], [n3, n2], [])), []);
});

test("a launch's address names its request id, and only an address of that shape names one", () => {
  assert.equal(addressOf("4f1c-ab"), "#launch-4f1c-ab");
  assert.equal(addressOf("a b"), "#launch-a%20b");
  assert.equal(requestOf(addressOf("a b")), "a b");
  assert.equal(requestOf("#launch-4f1c-ab"), "4f1c-ab");
  for (const hash of ["", "#", "#launch-", "#launches", "#other-4f1c", "#launch-%E0%A4%A"]) assert.equal(requestOf(hash), null, hash);
  assert.equal(onePath("a b"), "api/launches?request=a%20b");
});
