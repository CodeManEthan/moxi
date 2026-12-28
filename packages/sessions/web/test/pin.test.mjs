import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import test from "node:test";

import { timesFor } from "../../../ui/web/src/times.ts";

import { listView, NO_FILTERS, queryOf, refresh } from "../src/list.ts";
import {
  LAUNCHED_LIMIT, launchedPath, parseLaunched, PIN_KIND, pinKey, readAnother, takePage,
} from "../src/pin.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const TODAY = "2026-11-08";
const at = (hhmm) => Date.parse(`2026-11-08T${hhmm}:00Z`) / 1000;

const row = (session, over = {}) => ({
  harness: "claude", session, path: null, changed: at("18:00"), size: 1, subagents: 0,
  folder: "/work/atlas-api", started: at("17:00"), by_program: null, name: session, model: null,
  activity: null, prompt: null, recent: false, ...over,
});
const listed = (rows) => refresh(null, {
  shape: 1, now: at("19:00"), today: TODAY, all: rows.length, total: rows.length, unreadable: 0,
  roots: [], harnesses: [],
  groups: [{ key: "recent", count: rows.length, rows, before: null }],
}, queryOf(NO_FILTERS, TODAY, UTC)).state;

const entry = (request, session) => ({
  request_id: request, harness: "claude", session_id: session, name: request, identity: null,
  where: { target: "slot", slot: "3", project_key: "atlas-api", folder: "atlas-api" },
  started_at: "2026-11-08T12:00:00Z", model: null, effort: null, cache: null, waits: null,
  covered: false, activity: null,
});
const running = (sessions) => ({
  value: { state: "up", detail: null, count: sessions.length, sessions }, failure: null,
});

test("the pin key is the launcher's, where its source sits beside sessions'", async () => {
  const theirs = new URL("../../../launcher/web/src/recent-sessions-model.ts", import.meta.url);
  if (!existsSync(theirs)) return;
  const launcher = await import(theirs.href);
  assert.equal(PIN_KIND, launcher.KIND);
  for (const [harness, session] of [["claude", "s-1"], ["codex", "a/b c"], ["grok", "ü"]]) {
    assert.equal(pinKey(harness, session), launcher.pinKey(harness, session));
  }
});

test("the past-sessions read is one page of launches that hold a session, then older pages", () => {
  assert.equal(launchedPath(), `api/sessions?limit=${LAUNCHED_LIMIT}&with_session=true`);
  assert.equal(launchedPath("2026-11-08T12:00:00Z"),
               `api/sessions?limit=${LAUNCHED_LIMIT}&with_session=true&before=2026-11-08T12%3A00%3A00Z`);
  assert.equal(launchedPath(""), `api/sessions?limit=${LAUNCHED_LIMIT}&with_session=true`);
});

test("a page of past sessions is their pin keys and the cursor of the next older page", () => {
  const answer = parseLaunched({ status: 200, data: { state: "up", detail: null, sessions: [
    { harness: "claude", session_id: "new", created_at: "2026-11-08T18:00:00Z", held_by: null },
    { harness: "codex", session_id: "old", created_at: "2026-11-08T12:00:00Z", held_by: "later" },
    { harness: "claude", session_id: "", created_at: "2026-11-08T11:00:00Z" },
    { harness: "", session_id: "none", created_at: "2026-11-08T10:00:00Z" },
  ] } });
  assert.deepEqual(answer, {
    keys: ["claude/new", "codex/old"], before: "2026-11-08T10:00:00Z", full: false,
  });
  assert.equal(parseLaunched({ status: 200, data: { state: "error", detail: "down", sessions: [] } }), null);
  assert.equal(parseLaunched({ status: 0, data: null }), null);
  assert.equal(parseLaunched({ status: 200, data: { state: "up", sessions: "no" } }), null);
  const full = Array.from({ length: LAUNCHED_LIMIT }, (_, index) => ({
    harness: "claude", session_id: `s${index}`, created_at: `2026-11-08T00:00:${String(index % 60).padStart(2, "0")}Z`,
  }));
  assert.equal(parseLaunched({ status: 200, data: { state: "up", sessions: full } }).full, true);
});

test("a launch page covers newer starts and leaves a day for the transcript to start", () => {
  const hand = row("hand");
  const older = row("older", { started: Date.parse("2026-11-07T11:00:00Z") / 1000 });
  const running = new Set(["claude/live"]);
  const walk = { held: new Set(), before: null, done: false };
  assert.equal(readAnother([row("live")], running, walk), false);
  assert.equal(readAnother([hand], running, walk), true);
  takePage(walk, { keys: ["claude/kept"], full: true, before: "2026-11-07T12:00:00Z" });
  assert.equal(readAnother([hand, row("kept"), row("live")], running, walk), false);
  assert.equal(readAnother([hand, older], running, walk), true);
  assert.equal(readAnother([row("edge", { started: at("12:00") })], running, walk), true);
  assert.equal(readAnother([row("unknown", { started: null })], running, walk), true);
});

test("a short page or a repeated cursor ends coverage even for undated rows", () => {
  const before = "2026-11-07T12:00:00Z";
  const missing = [row("missing", { started: null })];
  for (const page of [{ keys: [], full: true, before }, { keys: [], full: false, before: null }]) {
    const walk = { held: new Set(["claude/kept"]), before, done: false };
    takePage(walk, page);
    assert.deepEqual(walk, { held: new Set(["claude/kept"]), before, done: true });
    assert.equal(readAnother(missing, new Set(), walk), false);
  }
});

test("a row carries the pin when a launch holds its session, and a hand-started row does not", () => {
  const state = listed([row("live"), row("kept"), row("hand")]);
  const read = running([entry("r-live", "live"), entry("r-new", null)]);
  const view = listView(state, { times: UTC, launcher: true, running: read, launched: new Set(["claude/kept"]) });
  const runningPins = new Map(view.running.rows.map((one) => [one.session, one.pin]));
  assert.equal(runningPins.get("live"), "claude/live");
  assert.equal(runningPins.get(""), undefined);
  const stored = new Map(view.groups[0].rows.map((one) => [one.session, one.pin ?? null]));
  assert.deepEqual(stored, new Map([["kept", "claude/kept"], ["hand", null]]));
  const without = listView(state, {
    times: UTC, launcher: false, running: read, launched: new Set(["claude/kept", "claude/hand", "claude/live"]),
  });
  assert.equal(without.running, null);
  assert.deepEqual(without.groups[0].rows.map((one) => one.pin ?? null), [null, null, null]);
});
