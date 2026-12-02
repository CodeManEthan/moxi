import assert from "node:assert/strict";
import test from "node:test";

import {
  addressOf, endedFromRunning, hasMore, homeLaunch, keptOlder, launchTime, olderSessionsPath, onePath, oneSessionPath,
  PAGE, pastByRequest, requestOf, resumeSession, rowReport, SHOWN, shownLaunches, stateWord, stateWords, todayWords,
  unseenLaunches, withoutRequests,
} from "../src/launches-model.ts";
import { launchesView, olderLaunchesPath } from "../src/panel.ts";

// Every time here is made from this machine's own calendar, so each test holds at any local
// time and in any zone.
const NOW = new Date(2026, 10, 26, 12, 0);
const at = (day, hour = 9, minute = 30) => new Date(2026, 10, day, hour, minute).toISOString();
const hhmm = (stamp) => new Date(Date.parse(stamp)).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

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
const item = (more = {}, states = null) => launchesView(up([row("r1", more)]), states).rows[0];

// --- each launch ---------------------------------------------------------------------------

test("a launch reads its time, name, preset, harness, model and effort", () => {
  const shown = homeLaunch(item(), NOW);
  assert.deepEqual([shown.time, shown.name, shown.how], [hhmm(at(26)), "kestrel-lead", "project preset kestrel · claude · opus · high"]);
  assert.equal(shown.where, "slot 3 · kestrel-lead");
  assert.equal(shown.cwd, "/work/kestrel");
  // What it doesn't set is left out.
  const bare = homeLaunch(item({ preset_kind: null, preset_name: null, model: null, effort: null, identity: null,
                                 target: "headless", slot: null, name: "kestrel 09:30" }), NOW);
  assert.deepEqual([bare.how, bare.where, bare.name], ["claude", "headless", `kestrel · ${hhmm(at(26))}`]);
  assert.equal(homeLaunch(item({ preset_kind: "seat", preset_name: "ui lead" }), NOW).how, "seat preset ui lead · claude · opus · high");
});

test("a launch names its harness as the route sends it, and is named as a running session is", () => {
  const shown = homeLaunch(item({ harness_name: "Claude Code", identity: null, name: "20261201-1614-hd-draft" }), NOW);
  assert.deepEqual([shown.harness, shown.harnessName, shown.model], ["claude", "Claude Code", "opus"]);
  assert.equal(shown.how, "project preset kestrel · Claude Code · opus · high");
  assert.equal(shown.name, "hd-draft");
  assert.equal(shown.title, "20261201-1614-hd-draft · launch r1");
  // A comms name comes first; a launch name that is only a date and time gives the folder and time.
  assert.equal(homeLaunch(item({ name: "20261201-1614-x" }), NOW).name, "kestrel-lead");
  assert.equal(homeLaunch(item({ identity: null, name: "20261201-1614", cwd: "C:\\work\\moxi" }), NOW).name,
               `moxi · ${hhmm(at(26))}`);
  assert.equal(homeLaunch(item({ model: null }), NOW).model, null);
});

test("a launch made before today shows its date, with the year when that isn't this one", () => {
  const then = at(24, 16, 21);
  assert.equal(launchTime(then, NOW), new Date(Date.parse(then)).toLocaleDateString([], { month: "short", day: "numeric" }));
  const lastYear = new Date(2025, 11, 31, 23, 59).toISOString();
  assert.equal(launchTime(lastYear, NOW),
               new Date(Date.parse(lastYear)).toLocaleDateString([], { year: "numeric", month: "short", day: "numeric" }));
  // A minute after midnight today is today; a minute before it is not.
  assert.equal(launchTime(new Date(2026, 10, 26, 0, 1).toISOString(), NOW), hhmm(new Date(2026, 10, 26, 0, 1).toISOString()));
  assert.notEqual(launchTime(new Date(2026, 10, 25, 23, 59).toISOString(), NOW), hhmm(new Date(2026, 10, 25, 23, 59).toISOString()));
  assert.equal(launchTime("not a time", NOW), "");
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
  const failed = homeLaunch(item({ state: "failed", reason: "slots refused the slot" }), NOW);
  assert.deepEqual([failed.failed, failed.reason, failed.session], [true, "slots refused the slot", null]);
  const running = homeLaunch(item({}, live("r1")), NOW);
  assert.deepEqual([running.failed, running.session], [false, "s-r1"]);
  assert.equal(homeLaunch(item(), NOW).session, null);
});

// --- the row's line -------------------------------------------------------------------------

test("the count says today's launches, and the row is held open and bare", () => {
  const rows = [row("r1"), row("r2", { created_at: at(26, 0, 5) }), row("r3", { created_at: at(25, 23, 55) })];
  assert.deepEqual(rowReport(launchesView(up(rows), null), false, NOW),
                   { parts: [{ text: "2 today" }], needs: 0, opens: true, open: true, bare: true });
  assert.equal(rowReport(launchesView(up([row("r3", { created_at: at(20) })]), null), false, NOW).parts[0].text, "none today");
  // Every row read is today's and an older page may hold more.
  const view = launchesView(up([row("r1"), row("r2")]), null);
  assert.equal(todayWords(view.rows, true, NOW), "2+ today");
  assert.equal(todayWords(view.rows, false, NOW), "2 today");
});

test("nothing launched, the log not read yet or gone report no row; a log that can't be read says so", () => {
  assert.equal(rowReport(launchesView(up([]), null), false, NOW), null);
  assert.equal(rowReport(launchesView(feed(null, { loading: true }), null), false, NOW), null);
  assert.equal(rowReport(launchesView(feed(null, { gone: true }), null), false, NOW), null);
  assert.deepEqual(rowReport(launchesView(feed({ state: "error", detail: "x", launches: [] }), null), false, NOW).parts,
                   [{ text: "can't be read" }]);
  // The page server out of reach keeps the rows read, and their count.
  const kept = launchesView(up([row("r1")]), null);
  const failed = launchesView({ ...up([row("r1")]), failure: { status: 0, why: "no answer" } }, null);
  assert.deepEqual(rowReport(failed, false, NOW), rowReport(kept, false, NOW));
});

// --- the list -------------------------------------------------------------------------------

test("the list shows the newest launches, an addressed one, and with All launches every one read", () => {
  const rows = Array.from({ length: SHOWN + 3 }, (_, n) => row(`r${n}`));
  const view = launchesView(up(rows), null);
  assert.deepEqual(shownLaunches(view, false).map((r) => r.request), ["r0", "r1", "r2", "r3", "r4"]);
  assert.deepEqual(shownLaunches(view, false, new Set(["r7"])).map((r) => r.request), ["r0", "r1", "r2", "r3", "r4", "r7"]);
  assert.equal(shownLaunches(view, true).length, SHOWN + 3);
  assert.equal(hasMore(view, false, false), true);
  assert.equal(hasMore(view, true, false), false);
  assert.equal(hasMore(view, true, true), true);
  const few = launchesView(up(rows.slice(0, SHOWN)), null);
  assert.equal(hasMore(few, false, false), false);
  assert.equal(hasMore(launchesView(feed({ state: "error", detail: "x", launches: [] }), null), false, true), false);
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
  assert.equal(oneSessionPath("a b"), "api/sessions?request=a%20b");
});

// --- resume join ----------------------------------------------------------------------------

/** One past-session entry as `/api/sessions` sends it. */
const past = (request, more = {}) => ({
  request_id: request, created_at: at(26), harness: "claude", target: "slot", slot: "3", cwd: "/work/kestrel",
  project_key: "kestrel", actor: "operator", identity: "kestrel-lead", state: "first-sent",
  session_id: `s-${request}`, live: false, resumable: true, why: null, hint: null, unread: null, held_by: null,
  resume_of: null, relaunch_of: null, ...more,
});

test("Resume shows only on an ended launch whose joined entry says resumable", () => {
  const joined = pastByRequest([
    past("r1", { session_id: "s-newest" }),
    past("live", { live: true, resumable: false, why: "live" }),
    past("headless", { target: "headless", slot: null, resumable: false, why: "headless" }),
    past("held", { held_by: "r2", resumable: false, why: "held" }),
    past("unread", { live: null, unread: "turns failed", resumable: false, why: "unread" }),
    past("nosid", { session_id: null, resumable: false, why: "no session id" }),
    // Even if a stale entry says resumable, a live or failed row never offers Resume.
    past("stale-live", { resumable: true }),
    past("failed", { state: "failed", resumable: true }),
  ]);
  const ended = homeLaunch(item({ request_id: "r1", session_id: "s-old" }), NOW, joined);
  assert.equal(ended.resume, "s-newest");
  assert.equal(homeLaunch(item({ request_id: "live" }, live("live")), NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "live" }), NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "headless", target: "headless", slot: null }), NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "held" }), NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "unread" }), NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "nosid", session_id: null }), NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "stale-live" }, live("stale-live")), NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "failed", state: "failed", reason: "occupied" }), NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "spawning", state: "spawning" }), NOW,
                          pastByRequest([past("spawning")])).resume, null);
  // No joined entry (not yet read, or `/api/sessions` failed).
  assert.equal(homeLaunch(item({ request_id: "unjoined" }), NOW, joined).resume, null);
  assert.equal(resumeSession(item({ request_id: "r1" }), undefined), null);
});

test("older pages pair launches and sessions on the same before and keep earlier joins", () => {
  const newest = [row("n2", { created_at: at(26, 10, 0) }), row("n1", { created_at: at(26, 9, 0) })];
  const older = [row("o2", { created_at: at(25, 18, 0) }), row("o1", { created_at: at(25, 17, 0) })];
  assert.equal(olderLaunchesPath(newest)?.replace("api/launches?", ""),
               olderSessionsPath(newest)?.replace("api/sessions?", ""));
  assert.equal(olderSessionsPath([]), null);

  const firstPage = pastByRequest([past("n2"), past("n1")]);
  const bothPages = pastByRequest([past("o2", { session_id: "s-o2" }), past("o1", { resumable: false })], firstPage);
  const view = launchesView(up(newest), null, new Set(), older);
  const shown = view.rows.map((entry) => [entry.request, homeLaunch(entry, NOW, bothPages).resume]);
  assert.deepEqual(shown, [["n2", "s-n2"], ["n1", "s-n1"], ["o2", "s-o2"], ["o1", null]]);

  // A failed newest-page re-read drops only that page's entries and keeps older pages.
  const afterFailure = withoutRequests(bothPages, newest.map((r) => r.request_id));
  assert.equal(afterFailure.has("n1"), false);
  assert.equal(afterFailure.get("o2")?.session_id, "s-o2");
});

test("state transitions from running to ended and unseen launches trigger re-reads", () => {
  const beforeView = launchesView(up([row("r1"), row("r2"), row("r3", { state: "spawning" })]), live("r1"));
  const before = stateWords(beforeView.rows);
  const afterView = launchesView(up([row("r1"), row("r2"), row("r3", { state: "failed" })]), live("r2"));
  // r1 went running -> ended; r2 went ended -> running; r3 went spawning -> failed.
  assert.deepEqual(endedFromRunning(before, afterView.rows), ["r1"]);

  const seen = new Set(["r1", "r2"]);
  const arrived = unseenLaunches(seen, [row("r4", { resume_of: "r1" }), row("r2"), row("r1")]);
  assert.deepEqual(arrived.map((r) => r.request_id), ["r4"]);
});
