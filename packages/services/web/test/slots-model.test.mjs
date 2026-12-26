import assert from "node:assert/strict";
import test from "node:test";

import { timesFor } from "../../../ui/web/src/times.ts";

import { actsOf, slotsConfirm } from "../src/acts-model.ts";
import { parseInSlots, parseTurns, slotNames, slotWords } from "../src/slots-model.ts";
import { moduleRow } from "./fixtures.mjs";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const WHEN = { now: Date.parse("2026-11-03T12:00:00Z") / 1000, times: UTC };
const SERVER = moduleRow({ id: "slots/server", module: "slots", name: "server", ends_slots: true,
                           verdict: { state: "ok", reason: "r", fix: null, unknown: false, cause: "running" } });
const [RESTART, STOP] = actsOf(SERVER).foot;

/** One running launch as launcher's `/api/running` gives it. */
const launch = (slot, fields = {}) => ({
  request_id: `r-${slot}`, harness: "claude", session_id: `s-${slot}`, name: `builder-${slot}`,
  where: { target: "slot", slot: String(slot), project_key: null, folder: "moxi" },
  waits: null, activity: { at: "2026-11-03T11:52:00Z", by: "agent", text: null }, ...fields,
});
const running = (sessions, state = "up") => ({ state, count: sessions.length, sessions, installed_harnesses: [] });

/** One session as turns' `/api/sessions` gives it, its facts trusted unless `fields` say. */
const session = (slot, turnOpen, fields = {}, facts = {}) => ({
  key: `claude-${slot}`, harness: "claude", session_id: `s-${slot}`, unread_since: null,
  facts: { session_id: `s-${slot}`, turn_open: turnOpen, stale: false, ...facts }, ...fields,
});
const listed = (sessions, more = {}) => ({ listed: true, detail: null, sessions, ...more });

/** What `/api/ends` gives: sessions in slots 1, 4 and 6, one open slot and one job. */
const ENDS = { read: true, why: null, open: 1, jobs: 1,
               sessions: [{ slot: 1, label: "kestrel-web" }, { slot: 4, label: "planner" }, { slot: 6, label: null }] };

/** The warning's `Ends now` line for what launcher and turns answered. */
const endsNow = (runningData, sessionsData, phone = false) => {
  const names = slotNames(runningData === null ? null : parseInSlots(runningData),
                          sessionsData === null ? null : parseTurns(sessionsData), WHEN);
  return slotsConfirm(STOP, ENDS, phone, names);
};
const TODAY = "kestrel-web in slot 1, planner in slot 4, slot 6, 1 open slot, 1 job";

test("an open parent turn reads working", () => {
  const found = endsNow(running([launch(1)]), listed([session(1, true)]));
  assert.equal(found.lines[0].text, "builder-1 in slot 1, working, planner in slot 4, slot 6, 1 open slot, 1 job");
});

test("a closed parent turn reads last active when known and lists busy subagents", () => {
  const found = endsNow(running([launch(1), launch(4, { activity: null, waits: { kind: "subagents", count: 1 } }),
                                 launch(6, { waits: { kind: "subagents", count: 2 } })]),
                        listed([session(1, false), session(4, false), session(6, false)]));
  assert.equal(found.lines[0].text,
               "builder-1 in slot 1, last active 11:52, builder-4 in slot 4, 1 subagent busy, "
               + "builder-6 in slot 6, last active 11:52, 2 subagents busy, 1 open slot, 1 job");
  // Waits of another kind, or none busy, add nothing.
  const other = { name: "n", harness: "claude", session: "s-1", busy: 0, at: null };
  assert.equal(slotWords(4, other, new Map([["claude/s-1", true]]), WHEN), "n in slot 4, working");
  assert.equal(parseInSlots(running([launch(4, { waits: { kind: "agents", count: 2 } })])).get(4).busy, 0);
});

test("launcher reports busy subagents even when turns gives no parent state", () => {
  const found = endsNow(running([launch(4, { waits: { kind: "subagents", count: 2 } })]), null);
  assert.equal(found.lines[0].text, "kestrel-web in slot 1, builder-4 in slot 4, 2 subagents busy, slot 6, 1 open slot, 1 job");
});

test("without turns' word a matched session reads by its launch's name alone", () => {
  // turns not installed, its read failed or came late (null), or a body that isn't its list.
  for (const sessionsData of [null, { error: "down" }]) {
    assert.equal(endsNow(running([launch(1), launch(4)]), sessionsData).lines[0].text,
                 "builder-1 in slot 1, builder-4 in slot 4, slot 6, 1 open slot, 1 job");
  }
  // A list whose first scan hasn't finished says of none.
  assert.equal(endsNow(running([launch(4)]), listed([session(4, true)], { listed: false })).lines[0].text,
               "kestrel-web in slot 1, builder-4 in slot 4, slot 6, 1 open slot, 1 job");
});

test("facts that can't be trusted say nothing of the turn", () => {
  const untrusted = [
    session(4, true, {}, { stale: true }),
    session(4, true, {}, { session_id: "s-other" }),
    session(4, true, { unread_since: 1_762_171_000 }),
    session(4, true, { facts: null }),
    session(4, true, {}, { turn_open: null }),
  ];
  for (const one of untrusted) {
    assert.equal(endsNow(running([launch(4)]), listed([one])).lines[0].text,
                 "kestrel-web in slot 1, builder-4 in slot 4, slot 6, 1 open slot, 1 job", JSON.stringify(one));
  }
  // Two sessions with one claim: neither is read.
  assert.equal(endsNow(running([launch(4)]), listed([session(4, true), session(4, true, { key: "claude-x" })]))
    .lines[0].text, "kestrel-web in slot 1, builder-4 in slot 4, slot 6, 1 open slot, 1 job");
  // Another harness's session with the same id is another session.
  assert.equal(endsNow(running([launch(4)]), listed([session(4, true, { harness: "codex" })])).lines[0].text,
               "kestrel-web in slot 1, builder-4 in slot 4, slot 6, 1 open slot, 1 job");
});

test("an entry with no session id names its slot but takes no turn", () => {
  assert.equal(endsNow(running([launch(4, { session_id: null })]), listed([session(4, true)])).lines[0].text,
               "kestrel-web in slot 1, builder-4 in slot 4, slot 6, 1 open slot, 1 job");
});

test("two entries on one slot name neither; a slot no launch holds reads as today", () => {
  assert.equal(endsNow(running([launch(4), launch(4, { request_id: "r-x", session_id: "s-x", name: "other" })]),
                       listed([session(4, true)])).lines[0].text, TODAY);
  // An entry with no name still claims the slot.
  assert.equal(endsNow(running([launch(4), launch(4, { name: "" })]), null).lines[0].text, TODAY);
  // Not in a slot, or in another slot than the session's.
  assert.equal(endsNow(running([launch(4, { where: { target: "terminal", slot: null, project_key: null, folder: "m" } }),
                                launch(5)]), null).lines[0].text, TODAY);
  assert.equal(endsNow(running([launch(4, { where: { target: "slot", slot: "four", project_key: null, folder: "m" } })]),
                       null).lines[0].text, TODAY);
});

test("launcher absent, its read failed or not up, or its body not a list: today's words", () => {
  for (const runningData of [null, { error: "down" }, running([launch(4)], "error"), running([launch(4)], "busy")]) {
    assert.equal(endsNow(runningData, listed([session(4, true)])).lines[0].text, TODAY, JSON.stringify(runningData));
  }
  assert.equal(parseInSlots({ sessions: "x" }), null);
  assert.equal(parseTurns({ listed: true }), null);
});

test("the count, the question and what is sent are /api/ends' alone, whatever names come", () => {
  const cases = [
    [null, null],
    [{ error: "down" }, null],
    [running([launch(1), launch(4), launch(6)]), listed([session(1, true), session(4, false), session(6, true)])],
    [running([launch(4), launch(4, { name: "other" })]), { error: "down" }],
    [running([launch(4, { session_id: null })]), listed([session(4, true, {}, { stale: true })])],
    [running([launch(9)]), listed([])],
  ];
  const plain = slotsConfirm(STOP, ENDS, false);
  for (const [runningData, sessionsData] of cases) {
    const found = endsNow(runningData, sessionsData);
    assert.equal(found.ask, plain.ask);
    assert.equal(found.go, plain.go);
    assert.deepEqual(found.sends, { ends: 5 });
    assert.deepEqual(found.lines.slice(1), plain.lines.slice(1));
    const restart = slotsConfirm(RESTART, ENDS, false, slotNames(
      runningData === null ? null : parseInSlots(runningData), sessionsData === null ? null : parseTurns(sessionsData), WHEN));
    assert.deepEqual(restart.sends, { ends: 5 });
  }
  // The phone drops the names, as it drops slots' labels.
  const phone = endsNow(running([launch(1)]), listed([session(1, true)]), true);
  assert.equal(phone.lines[0].text, "3 sessions, 1 open slot, 1 job");
  assert.deepEqual(phone.sends, { ends: 5 });
  // Unread slots: no count and no names, whatever launcher says.
  const unread = slotsConfirm(STOP, { read: false, why: "x", sessions: null, open: null, jobs: null }, false,
                              slotNames(parseInSlots(running([launch(1)])), null, WHEN));
  assert.deepEqual(unread.lines, []);
  assert.deepEqual(unread.sends, { ends_unread: true });
});
