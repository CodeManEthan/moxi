import assert from "node:assert/strict";
import test from "node:test";

import {
  againRequest, endedFromRunning, hasMore, headWords, homeLaunch, keptOlder, launchActionLabel, launchTime, listState, olderSessionsPath, onePath,
  oneSessionPath, PAGE, pastByRequest, resumeSession, rowReport, SHOWN, shownLaunches, stateWord, stateWords,
  todayWords, unseenLaunches, withoutRequests,
} from "../src/launches-model.ts";
import { addressOf, requestOf } from "../src/launch-address.ts";
import { launchesView, olderLaunchesPath } from "../src/panel.ts";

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
  relaunch_of: null, resume_of: null, name: "kestrel-lead", model: "opus", effort: "high", run: "ended", ...more,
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
  assert.deepEqual([bare.how, bare.where, bare.name], ["claude", "headless", `kestrel · ${hhmm(at(26))}`]);
  // A kept title names it over its launch's name; the tooltip keeps the launch's name.
  const titled = homeLaunch(item({ title: "Fix the login page" }), TIMES, NOW);
  assert.equal(titled.name, "Fix the login page");
  assert.equal(titled.title, shown.title);
  assert.equal(homeLaunch(item({ title: 7 }), TIMES, NOW).name, "kestrel-lead");
  assert.equal(homeLaunch(item({ preset_kind: "seat", preset_name: "ui lead" }), TIMES, NOW).how, "seat preset ui lead · claude · opus · high");
});

test("a launch names its harness as the route sends it, and is named as a running session is", () => {
  const shown = homeLaunch(item({ harness_name: "Claude Code", identity: null, name: "20261201-1614-hd-draft" }), TIMES, NOW);
  assert.deepEqual([shown.harness, shown.harnessName, shown.model], ["claude", "Claude Code", "opus"]);
  assert.equal(shown.how, "project preset kestrel · Claude Code · opus · high");
  assert.equal(shown.name, "hd-draft");
  assert.equal(shown.title, "20261201-1614-hd-draft · launch r1");
  // A comms name comes first; a launch name that is only a date and time gives the folder and time.
  assert.equal(homeLaunch(item({ name: "20261201-1614-x" }), TIMES, NOW).name, "kestrel-lead");
  assert.equal(homeLaunch(item({ identity: null, name: "20261201-1614", cwd: "C:\\work\\moxi" }), TIMES, NOW).name,
               `moxi · ${hhmm(at(26))}`);
  assert.equal(homeLaunch(item({ model: null }), TIMES, NOW).model, null);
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

test("Resume and Run again name the launch and when it was made in the shown zone and clock", () => {
  const times = timesFor({ zone: "America/Chicago", clock: "12-hour" });
  const labels = (stamp) => {
    const launch = homeLaunch(item({ created_at: stamp }), times, NOW);
    return [launchActionLabel("Resume", launch), launchActionLabel("Run again", launch)];
  };
  assert.deepEqual(labels(at(26, 23, 12)), ["Resume kestrel-lead, launched 5:12 PM", "Run again kestrel-lead, launched 5:12 PM"]);
  // Both of these were made on the previous day in the shown zone.
  assert.deepEqual(labels(at(26, 0, 12)), ["Resume kestrel-lead, launched Nov 25, 6:12 PM", "Run again kestrel-lead, launched Nov 25, 6:12 PM"]);
  assert.deepEqual(labels(at(26, 0, 13)), ["Resume kestrel-lead, launched Nov 25, 6:13 PM", "Run again kestrel-lead, launched Nov 25, 6:13 PM"]);
  assert.deepEqual(labels(""), ["Resume kestrel-lead", "Run again kestrel-lead"]);
});

test("a launch that has not started says its launch state; one that started says its run", () => {
  assert.equal(stateWord(item({ state: "spawning", run: "-" })), "spawning");
  assert.equal(stateWord(item({ state: "spawning", stale: true, run: "gone" })), "spawning (stale)");
  assert.equal(stateWord(item({ state: "failed", reason: "occupied", run: "-" })), "failed");
  assert.equal(stateWord(item({ state: "first-sent", run: "running" }, live("r1"))), "running");
  assert.equal(stateWord(item({ state: "ready", run: "running" })), "running");
  assert.equal(stateWord(item({ state: "first-sent", run: "ended" }, live("r1"))), "ended");
  assert.equal(stateWord(item({ state: "first-sent", run: "gone" })), "ended");
  // A command launch reads its run like any other.
  assert.equal(stateWord(item({ harness: "command", target: "headless", run: "running" })), "running");
  // A stale row that started says running or ended like any other: the mark is for a
  // launch that never started.
  assert.equal(stateWord(item({ state: "sending", stale: true, run: "running" })), "running");
  assert.equal(stateWord(item({ state: "sending", stale: true, run: "ended" })), "ended");
});

test("a started launch whose run is not known reads its launch state, never ended", () => {
  // Before the live launches' states are read, or with them failed, the row's run decides.
  const loading = feed(null, { loading: true });
  const failed = feed(null, { failure: { status: 0, why: "no answer" } });
  for (const states of [null, loading, failed, live()]) {
    assert.equal(stateWord(item({ state: "ready", run: "running" }, states)), "running");
  }
  assert.equal(stateWord(item({ state: "ready", run: null })), "ready");
  assert.equal(stateWord(item({ state: "started", run: undefined })), "started");
  assert.equal(stateWord(item({ state: "first-sent", run: "-" }, live())), "first-sent");
});

test("a failed launch carries its reason and is marked; only a live one has a session for its state cell", () => {
  const failed = homeLaunch(item({ state: "failed", reason: "slots refused the slot" }), TIMES, NOW);
  assert.deepEqual([failed.failed, failed.reason, failed.session], [true, "slots refused the slot", null]);
  const running = homeLaunch(item({ run: "running" }, live("r1")), TIMES, NOW);
  assert.deepEqual([running.failed, running.session], [false, "s-r1"]);
  assert.equal(homeLaunch(item({ run: "running" }), TIMES, NOW).session, null);
  assert.equal(homeLaunch(item({ run: "ended" }, live("r1")), TIMES, NOW).session, null);
});

// --- the heading and the report --------------------------------------------------------------

test("the heading counts today's launches and says the list is the newest that ended", () => {
  const rows = [row("r1"), row("r2", { created_at: at(26, 0, 5) }), row("r3", { created_at: at(25, 23, 55) })];
  const view = launchesView(up(rows), null, TIMES);
  assert.equal(headWords(view, false, false, TIMES, NOW), "2 today, the newest that ended");
  assert.equal(headWords(view, true, false, TIMES, NOW), "2 today");
  assert.equal(headWords(launchesView(up([row("r3", { created_at: at(20) })]), null, TIMES), false, false, TIMES, NOW),
               "none today, the newest that ended");
  // Every launch today counts, running ones too.
  const running = launchesView(up([row("r1", { run: "running" }), row("r2")]), null, TIMES);
  assert.equal(headWords(running, false, false, TIMES, NOW), "2 today, the newest that ended");
  // Every row read is today's and an older page may hold more.
  const two = launchesView(up([row("r1"), row("r2")]), null, TIMES);
  assert.equal(todayWords(two.rows, true, TIMES, NOW), "2+ today");
  assert.equal(todayWords(two.rows, false, TIMES, NOW), "2 today");
});

test("the section reports no parts and no needs, and unread while the log can't be read", () => {
  assert.deepEqual(rowReport(launchesView(up([row("r1")]), null, TIMES)), { parts: [], needs: 0 });
  assert.deepEqual(rowReport(launchesView(up([]), null, TIMES)), { parts: [], needs: 0 });
  assert.equal(rowReport(launchesView(feed(null, { loading: true }), null, TIMES)), null);
  assert.equal(rowReport(launchesView(feed(null, { gone: true }), null, TIMES)), null);
  assert.deepEqual(rowReport(launchesView(feed({ state: "error", detail: "x", launches: [] }), null, TIMES)),
                   { parts: [], needs: 0, unread: true });
  const failed = launchesView({ ...up([row("r1")]), failure: { status: 0, why: "no answer" } }, null, TIMES);
  assert.deepEqual(rowReport(failed), { parts: [], needs: 0, unread: true });
});

// --- the list -------------------------------------------------------------------------------

test("the list shows the newest launches that ended, an addressed one, and with All launches every one read", () => {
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

test("with no press the list leaves out the running and starting launches and keeps every other state", () => {
  const rows = [
    row("running", { run: "running" }),
    row("starting", { state: "spawning", run: "-", session_id: null }),
    row("failed", { state: "failed", reason: "occupied", run: "-", session_id: null }),
    row("stale", { state: "spawning", stale: true, run: "-", session_id: null }),
    row("unknown", { state: "ready", run: null }),
    row("ended", { run: "ended" }),
  ];
  const view = launchesView(up(rows), null, TIMES);
  assert.deepEqual(shownLaunches(view, false).map((r) => r.request), ["failed", "stale", "unknown", "ended"]);
  assert.deepEqual(shownLaunches(view, false).map((r) => stateWord(r)), ["failed", "spawning (stale)", "ready", "ended"]);
  // All launches shows the running and starting ones too, and has them to show.
  assert.deepEqual(shownLaunches(view, true).map((r) => r.request), rows.map((r) => r.request_id));
  assert.equal(hasMore(view, false, false), true);
  // An addressed launch shows whatever its state.
  assert.deepEqual(shownLaunches(view, false, new Set(["running"])).map((r) => r.request),
                   ["running", "failed", "stale", "unknown", "ended"]);
});

test("with no launch that ended the list draws the heading while launches run, else nothing", () => {
  assert.equal(listState(launchesView(up([row("r1")]), null, TIMES), false), "list");
  const running = launchesView(up([row("r1", { run: "running" }), row("r2", { state: "spawning", run: "-" })]), null, TIMES);
  assert.equal(listState(running, false), "none");
  assert.equal(listState(running, true), "list");
  assert.equal(listState(running, false, new Set(["r1"])), "list");
  assert.equal(listState(launchesView(up([]), null, TIMES), false), "nothing");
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
  const ended = homeLaunch(item({ request_id: "r1", session_id: "s-old", run: "ended" }), TIMES, NOW, joined);
  assert.equal(ended.resume, "s-newest");
  assert.equal(homeLaunch(item({ request_id: "live", run: "running" }, live("live")), TIMES, NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "live" }), TIMES, NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "headless", target: "headless", slot: null }), TIMES, NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "held" }), TIMES, NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "unread" }), TIMES, NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "nosid", session_id: null }), TIMES, NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "stale-live", run: "running" }), TIMES, NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "failed", state: "failed", reason: "occupied" }), TIMES, NOW, joined).resume, null);
  assert.equal(homeLaunch(item({ request_id: "spawning", state: "spawning" }), TIMES, NOW,
                          pastByRequest([past("spawning")])).resume, null);
  // No joined entry (not yet read, or `/api/sessions` failed).
  assert.equal(homeLaunch(item({ request_id: "unjoined" }), TIMES, NOW, joined).resume, null);
  assert.equal(resumeSession(item({ request_id: "r1" }), undefined), null);
});

// --- run again -----------------------------------------------------------------------------

test("Run again shows only on an ended launch whose row says it can run again", () => {
  const ended = homeLaunch(item({ again: true }), TIMES, NOW);
  assert.equal(ended.again, "r1");
  assert.equal(againRequest(item({ again: true })), "r1");
  // A gone run reads ended too.
  assert.equal(homeLaunch(item({ again: true, run: "gone" }), TIMES, NOW).again, "r1");
  // The row says no, or says nothing, as an older launcher's does.
  assert.equal(homeLaunch(item({ again: false }), TIMES, NOW).again, null);
  assert.equal(homeLaunch(item(), TIMES, NOW).again, null);
  assert.equal(homeLaunch(item({ again: "yes" }), TIMES, NOW).again, null);
  // A launch that still runs or starts, or whose run isn't known, has none even when it says so.
  assert.equal(homeLaunch(item({ again: true, run: "running" }, live("r1")), TIMES, NOW).again, null);
  assert.equal(homeLaunch(item({ again: true, run: "running" }), TIMES, NOW).again, null);
  assert.equal(homeLaunch(item({ again: true, state: "spawning", run: "-" }), TIMES, NOW).again, null);
  assert.equal(homeLaunch(item({ again: true, state: "ready", run: "-" }), TIMES, NOW).again, null);
  assert.equal(homeLaunch(item({ again: true, run: null }), TIMES, NOW).again, null);
  // Run again stands beside Resume, each by its own facts.
  const joined = pastByRequest([{ request_id: "r1", session_id: "s-r1", resumable: true }]);
  const both = homeLaunch(item({ again: true }), TIMES, NOW, joined);
  assert.deepEqual([both.resume, both.again], ["s-r1", "r1"]);
  const resumeOnly = homeLaunch(item({ again: false }), TIMES, NOW, joined);
  assert.deepEqual([resumeOnly.resume, resumeOnly.again], ["s-r1", null]);
});

test("older pages pair launches and sessions on the same before and keep earlier joins", () => {
  const newest = [row("n2", { created_at: at(26, 10, 0) }), row("n1", { created_at: at(26, 9, 0) })];
  const older = [row("o2", { created_at: at(25, 18, 0) }), row("o1", { created_at: at(25, 17, 0) })];
  assert.equal(olderLaunchesPath(newest)?.replace("api/launches?", ""),
               olderSessionsPath(newest)?.replace("api/sessions?", ""));
  assert.equal(olderSessionsPath([]), null);

  const firstPage = pastByRequest([past("n2"), past("n1")]);
  const bothPages = pastByRequest([past("o2", { session_id: "s-o2" }), past("o1", { resumable: false })], firstPage);
  const view = launchesView(up(newest), null, TIMES, new Set(), older);
  const shown = view.rows.map((entry) => [entry.request, homeLaunch(entry, TIMES, NOW, bothPages).resume]);
  assert.deepEqual(shown, [["n2", "s-n2"], ["n1", "s-n1"], ["o2", "s-o2"], ["o1", null]]);

  // A failed newest-page re-read drops only that page's entries and keeps older pages.
  const afterFailure = withoutRequests(bothPages, newest.map((r) => r.request_id));
  assert.equal(afterFailure.has("n1"), false);
  assert.equal(afterFailure.get("o2")?.session_id, "s-o2");
});

test("state transitions from running to ended and unseen launches trigger re-reads", () => {
  const beforeView = launchesView(up([row("r1", { run: "running" }), row("r2", { run: "ended" }),
                                      row("r3", { state: "spawning" }), row("r5", { run: "running" })]), null, TIMES);
  const before = stateWords(beforeView.rows);
  const afterView = launchesView(up([row("r1", { run: "gone" }), row("r2", { run: "running" }),
                                     row("r3", { state: "failed" }), row("r5", { run: null })]), null, TIMES);
  // r1 went running -> ended; r2 went ended -> running; r3 went spawning -> failed; r5's
  // run is only not known now, which turns nothing.
  assert.deepEqual(endedFromRunning(before, afterView.rows), ["r1"]);
  // It keeps its last word, so a later end still counts.
  const kept = stateWords(afterView.rows, before);
  assert.equal(kept.get("r5"), "running");
  const endedView = launchesView(up([row("r5", { run: "ended" })]), null, TIMES);
  assert.deepEqual(endedFromRunning(kept, endedView.rows), ["r5"]);

  const seen = new Set(["r1", "r2"]);
  const arrived = unseenLaunches(seen, [row("r4", { resume_of: "r1" }), row("r2"), row("r1")]);
  assert.deepEqual(arrived.map((r) => r.request_id), ["r4"]);
});
