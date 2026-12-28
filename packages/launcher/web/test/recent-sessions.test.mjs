import assert from "node:assert/strict";
import test from "node:test";

import { homeLaunch } from "../src/launches-model.ts";
import { launchesView } from "../src/panel.ts";
import {
  askingNames, parseKey, pinKey, pinnedKeys, pinOptions, pinState, recentRow, recentRows, sectionReport,
  sessionRows, sessionsPath, SHOWN,
} from "../src/recent-sessions-model.ts";
import { stateOf } from "../src/tools-model.ts";

import { timesFor } from "../../../ui/web/src/times.ts";

// Every time here is in UTC on the 24-hour clock, so each test holds at any local time.
const TIMES = timesFor({ zone: "UTC", clock: "24-hour" });
const NOW = Date.parse("2026-11-26T12:00:00Z") / 1000;
const at = (day, hour = 9, minute = 30) => new Date(Date.UTC(2026, 10, day, hour, minute)).toISOString();

/** One `/api/sessions` entry, ended and resumable unless `more` says otherwise. */
const past = (request, more = {}) => ({
  request_id: request, created_at: at(20), harness: "claude", target: "slot", slot: "3", cwd: "/work/kestrel",
  project_key: "kestrel", actor: "operator", identity: null, state: "first-sent", session_id: `s-${request}`,
  live: false, resumable: true, why: null, hint: null, unread: null, held_by: null, resume_of: null,
  relaunch_of: null, name: `name ${request}`, title: null, last_at: at(26, 11), ...more,
});

test("rows go newest activity first, and one with no activity read goes by when it was made", () => {
  const rows = sessionRows([
    past("a", { last_at: at(25) }),
    past("b", { last_at: null, created_at: at(26, 8) }),
    past("c", { last_at: at(26, 11, 50) }),
  ], TIMES, NOW);
  assert.deepEqual(rows.map((row) => row.request), ["c", "b", "a"]);
  // No made-up activity time: the row with none read shows none.
  assert.equal(rows[1].time, "");
  assert.equal(rows[0].time, "11:50");
  assert.equal(rows[2].time, TIMES.date(at(25), { now: NOW }));
});

test("the section shows ten rows and leaves out a pinned session", () => {
  const pasts = Array.from({ length: 14 }, (_, n) => past(`r${n}`, { last_at: at(26, 11, 59 - n) }));
  const shown = recentRows(pasts, new Set(), TIMES, NOW);
  assert.equal(shown.length, SHOWN);
  assert.equal(SHOWN, 10);
  const pinned = pinnedKeys([{ kind: "session", key: "claude/s-r0" }, { kind: "round", key: "claude/s-r1" }]);
  assert.deepEqual([...pinned], ["claude/s-r0"]);
  const without = recentRows(pasts, pinned, TIMES, NOW);
  assert.equal(without.length, SHOWN);
  assert.ok(!without.some((row) => row.key === "claude/s-r0"));
  assert.equal(without[0].request, "r1");
});

test("an entry whose session a later launch holds, and one with no session, are left out", () => {
  const rows = sessionRows([
    past("old", { session_id: "s-x", held_by: "new" }),
    past("new", { session_id: "s-x" }),
    past("none", { session_id: null }),
  ], TIMES, NOW);
  assert.deepEqual(rows.map((row) => row.request), ["new"]);
});

test("an ended row has Resume where it can be resumed, else the launcher's reason", () => {
  const can = recentRow(past("a"), TIMES, NOW);
  assert.deepEqual([can.mark, can.words, can.ended, can.resume, can.why], ["off", "ended", true, "s-a", null]);
  const cannot = recentRow(past("b", { resumable: false, why: "its transcript is gone" }), TIMES, NOW);
  assert.deepEqual([cannot.resume, cannot.why], [null, "its transcript is gone"]);
  // A live row is never offered Resume, and never shows a reason.
  const live = recentRow(past("c", { live: true, resumable: false, why: "it is live" }), TIMES, NOW);
  assert.deepEqual([live.resume, live.why, live.live], [null, null, true]);
});

test("a live row reads working, then idle, and a row whose liveness isn't read has no mark", () => {
  const working = recentRow(past("a", { live: true, last_at: at(26, 11, 59) }), TIMES, NOW);
  assert.deepEqual([working.mark, working.words], ["running", "working"]);
  const idle = recentRow(past("a", { live: true, last_at: at(26, 10) }), TIMES, NOW);
  assert.deepEqual([idle.mark, idle.words], ["idle", "idle"]);
  const unread = recentRow(past("a", { live: null }), TIMES, NOW);
  assert.deepEqual([unread.mark, unread.words], ["", ""]);
  assert.match(unread.facts, /state not read$/);
});

test("without comms no row says it waits on you; with an ask to the operator it does", () => {
  const entry = past("a", { live: true, identity: "builder", scope: "kestrel" });
  assert.equal(recentRow(entry, TIMES, NOW).mark, "idle");
  assert.deepEqual([...askingNames(null)], []);
  assert.deepEqual([...askingNames({ state: "error" })], []);
  const asking = askingNames({
    state: "up", operator_names: ["operator", "ann"],
    owed: [{ author: "builder@kestrel" }],
    asks: [{ asker: "planner", awaited: "ann" }, { asker: "checker", awaited: "builder" }],
  });
  assert.deepEqual([...asking].sort(), ["builder@kestrel", "planner"]);
  const waiting = recentRow(entry, TIMES, NOW, asking);
  assert.deepEqual([waiting.mark, waiting.words], ["yours", "waiting on you"]);
  assert.deepEqual(sectionReport([waiting, recentRow(past("b"), TIMES, NOW)]), { count: 2, needs: 1 });
  assert.equal(recentRow({ ...entry, scope: "orchard" }, TIMES, NOW, asking).mark, "idle");
  assert.equal(recentRow({ ...entry, scope: "" }, TIMES, NOW, asking).mark, "idle");
  const global = new Set(["builder"]);
  assert.equal(recentRow({ ...entry, scope: "global" }, TIMES, NOW, global).mark, "yours");
  assert.equal(recentRow(entry, TIMES, NOW, global).mark, "idle");
  // An ended session asks no one.
  assert.equal(recentRow(past("b", { identity: "builder" }), TIMES, NOW, asking).mark, "off");
});

test("a row takes its saved title, harness name or launch name in order", () => {
  const entry = past("a", { title: "Login rework", typed_name: "Typed in Claude", slot: "4" });
  const row = recentRow(entry, TIMES, NOW);
  assert.equal(row.name, "Login rework");
  assert.equal(recentRow({ ...entry, title: null }, TIMES, NOW).name, "Typed in Claude");
  assert.equal(row.title, "name a · launch a");
  assert.equal(row.facts, "kestrel · slot 4 · ended");
  const plain = recentRow(past("b", { project_key: null, target: "headless", slot: null }), TIMES, NOW);
  assert.deepEqual([plain.name, plain.facts], ["name b", "kestrel · headless · ended"]);
  // A live row opens the session on the Sessions page, else its row in Home's Launches.
  assert.deepEqual(recentRow(past("c"), TIMES, NOW, new Set(), true).opens, { module: "sessions", route: "claude/s-c" });
  assert.deepEqual(recentRow(past("c"), TIMES, NOW).opens, { module: "ui", route: "#launch-c" });
});

test("a live row uses the box's cold and waiting words for its current session", () => {
  const entry = past("a", { live: true, identity: "builder" });
  const running = { session_id: entry.session_id, cache: { state: "warm", until: at(26, 12, 5) },
                    waits: { kind: "agents", count: 2 }, covered: false };
  const show = (facts, asking = new Set()) => recentRow(entry, TIMES, NOW, asking, false, facts);
  for (const facts of [running, { ...running, covered: true }]) {
    const row = show(facts);
    const line = stateOf(facts, { named: {}, claim: {}, joined: {} }, TIMES);
    assert.deepEqual([row.mark, row.words], [line.mark, line.words]);
    assert.deepEqual(sectionReport([row]), { count: 1, needs: 0 });
    assert.equal(pinState(row, false).waits, false);
  }
  assert.equal(show(running).words, "goes cold 12:05");
  assert.equal(show(running, new Set(["builder"])).words, "waiting on you");
  assert.equal(show({ ...running, session_id: "previous" }).words, "idle");
});

test("a pin's key is the harness and the session id, and reads back", () => {
  assert.equal(pinKey("codex", "019a-b"), "codex/019a-b");
  assert.deepEqual(parseKey("codex/019a-b"), { harness: "codex", session: "019a-b" });
  assert.deepEqual(parseKey("claude/a/b"), { harness: "claude", session: "a/b" });
  assert.equal(parseKey("codex"), null);
  assert.equal(parseKey("/x"), null);
  assert.equal(parseKey("codex/"), null);
});

test("a pin's state names it now, stays for an ended session and is gone when no launch holds it", () => {
  const ended = recentRow(past("a"), TIMES, NOW);
  assert.deepEqual(pinState(ended, false), { label: "name a", mark: "off", count: 0, waits: false, words: "ended", gone: false });
  assert.deepEqual(pinState(null, true), { mark: "", count: 0, waits: false, words: "", gone: true });
});

test("the finder's options hold every word typed, whatever the case", () => {
  const rows = sessionRows([past("a", { title: "Login rework" }), past("b", { project_key: "orchard" })], TIMES, NOW);
  assert.deepEqual(pinOptions(rows, "").map((item) => item.key), ["claude/s-a", "claude/s-b"]);
  assert.deepEqual(pinOptions(rows, "LOGIN  rework").map((item) => item.label), ["Login rework"]);
  assert.deepEqual(pinOptions(rows, "orchard"), [
    { key: "claude/s-b", label: "name b", words: "orchard · slot 3 · ended", mark: "off", harness: "claude" }]);
});

test("the section asks the server to rank recent sessions in both modes and skip its pins", () => {
  const pins = new Set(["claude/pinned", "pi/pin+&name"]);
  const query = (actor, all) => new URL(sessionsPath(actor, all, pins), "http://localhost/").searchParams;
  assert.equal(query("ann b", false).get("actor"), "ann b");
  assert.equal(query("ann b", true).has("actor"), false);
  assert.equal(query(null, false).has("actor"), false);
  assert.equal(query("ann", false).get("recent"), "true");
  assert.deepEqual(JSON.parse(query("ann", false).get("exclude")), [...pins]);
});

test("a Launches row known by a session id carries its pin key, one with none carries none", () => {
  const row = (more) => ({
    request_id: "r1", created_at: at(26), updated_at: at(26), actor: "operator", harness: "codex", target: "slot",
    state: "first-sent", reason: null, posture: "operator", stale: false, preset_kind: null, preset_name: null,
    slot: "3", cwd: "/work", project_key: null, identity: null, scope: null, session_id: "s-1",
    relaunch_of: null, resume_of: null, name: "work 09:30", model: null, effort: null, run: "ended", ...more,
  });
  const view = (more) => launchesView({ loading: false, gone: false, failure: null,
                                        value: { state: "up", detail: null, launches: [row(more)] } }, null, TIMES);
  assert.equal(homeLaunch(view({}).rows[0], TIMES, NOW).pin, "codex/s-1");
  assert.equal(homeLaunch(view({ session_id: null }).rows[0], TIMES, NOW).pin, null);
});
