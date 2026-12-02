import assert from "node:assert/strict";
import test from "node:test";

import {
  allLabel, allPlace, caseOf, clock, factOf, hrefOf, leadOf, openPlace, ordered, parseRunning, rowAttrs, rowReport,
  modelAndWhere, sessionName, sessionTitle, shownSessions, SHOWN, WAITING, whereText, withoutStamp,
} from "../src/running-model.ts";

const SID = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f";
const hhmm = (at) => new Date(Date.parse(at)).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

/** One entry as `/api/running` sends it, with nothing joined unless `more` says. */
const entry = (request, more = {}) => ({
  request_id: request, harness: "claude", session_id: SID, name: `${request}-name`, identity: null,
  where: { target: "slot", slot: "3", project_key: "proj-a", folder: "proj-a" },
  started_at: "2026-03-01T10:00:00.000000Z", cache: null, waits: null, covered: false, activity: null,
  ...more,
});
const warm = (until, estimated = false) => ({ state: "warm", until, estimated });
const subagents = (count) => ({ kind: "subagents", count });
const agents = (count) => ({ kind: "agents", count });
const holds = (count) => ({ kind: "holds", count });
const answer = (sessions, count = sessions.length) => parseRunning({ state: "up", detail: null, count, sessions });

const UNTIL = "2026-03-01T19:22:00Z";
const uncovered = (request, until = UNTIL, more = {}) =>
  entry(request, { cache: warm(until), waits: agents(2), covered: false, ...more });

// --- reading the answer ------------------------------------------------------------------------

test("an answer that is not the route's shape reads as nothing", () => {
  assert.equal(parseRunning(null), null);
  assert.equal(parseRunning({ state: "up" }), null);
  assert.equal(parseRunning({ state: "maybe", sessions: [] }), null);
});

test("an entry that is not one is left out, and a wait of none reads as no wait", () => {
  const value = parseRunning({ state: "up", detail: null, count: 2,
                               sessions: [entry("r1", { waits: subagents(0) }), { name: 3 }] });
  assert.equal(value.sessions.length, 1);
  assert.equal(value.sessions[0].waits, null);
  assert.equal(value.count, 2);
});

test("a wait on open holds is read, and a kind it does not know is no wait", () => {
  const value = answer([entry("r1", { waits: holds(2) }), entry("r2", { waits: { kind: "shells", count: 1 } })]);
  assert.deepEqual(value.sessions[0].waits, { kind: "holds", count: 2 });
  assert.equal(value.sessions[1].waits, null);
});

// --- the three cases ---------------------------------------------------------------------------

test("a session with no wait, no cache fact or a cold cache is ordinary", () => {
  assert.equal(caseOf(entry("r1")), "ordinary");
  assert.equal(caseOf(entry("r1", { cache: warm(UNTIL) })), "ordinary");
  assert.equal(caseOf(entry("r1", { waits: agents(2) })), "ordinary");
  assert.equal(caseOf(entry("r1", { waits: agents(2), cache: { state: "cold", until: null, estimated: false } })),
               "ordinary");
});

test("a waiting session with a warm cache is covered or uncovered as keep-warm covers it", () => {
  assert.equal(caseOf(entry("r1", { waits: agents(2), cache: warm(UNTIL), covered: true })), "covered");
  assert.equal(caseOf(uncovered("r1")), "uncovered");
});

test("an ordinary session's fact is its warm time, cold, or nothing, all dim", () => {
  assert.equal(factOf(entry("r1")), null);
  assert.deepEqual(factOf(entry("r1", { cache: warm(UNTIL) })), { text: `warm until ${hhmm(UNTIL)}`, heavy: false });
  assert.deepEqual(factOf(entry("r1", { cache: warm(UNTIL, true) })),
                   { text: `warm until ${hhmm(UNTIL)}, est.`, heavy: false });
  assert.deepEqual(factOf(entry("r1", { cache: { state: "cold", until: null, estimated: false } })),
                   { text: "cold", heavy: false });
  assert.equal(leadOf(entry("r1", { cache: warm(UNTIL) })), null);
});

test("a covered session says what keeps it warm, dim, singular for one", () => {
  const covered = (waits) => entry("r1", { waits, cache: warm(UNTIL), covered: true });
  assert.deepEqual(factOf(covered(agents(2))), { text: "kept warm while 2 agents work", heavy: false });
  assert.deepEqual(factOf(covered(agents(1))), { text: "kept warm while 1 agent works", heavy: false });
  assert.deepEqual(factOf(covered(subagents(3))), { text: "kept warm while 3 subagents run", heavy: false });
  assert.deepEqual(factOf(covered(subagents(1))), { text: "kept warm while 1 subagent runs", heavy: false });
  assert.deepEqual(factOf(covered(holds(2))), { text: "kept warm while 2 holds are open", heavy: false });
  assert.deepEqual(factOf(covered(holds(1))), { text: "kept warm while 1 hold is open", heavy: false });
  assert.deepEqual(factOf(covered(holds(1)), true), { text: "kept warm", heavy: false });
  assert.equal(leadOf(covered(agents(2))), null);
});

test("an uncovered session says when it goes cold and what it waits on, both heavy", () => {
  assert.deepEqual(factOf(uncovered("r1")), { text: `goes cold at ${hhmm(UNTIL)}`, heavy: true });
  assert.deepEqual(factOf(uncovered("r1", UNTIL, { cache: warm(UNTIL, true) })),
                   { text: `goes cold at ${hhmm(UNTIL)}, est.`, heavy: true });
  assert.equal(leadOf(uncovered("r1")), "waiting on 2 agents");
  assert.equal(leadOf(uncovered("r1", UNTIL, { waits: agents(1) })), "waiting on 1 agent");
  assert.equal(leadOf(uncovered("r1", UNTIL, { waits: subagents(3) })), "waiting on 3 subagents");
  assert.equal(leadOf(uncovered("r1", UNTIL, { waits: subagents(1) })), "waiting on 1 subagent");
  assert.equal(leadOf(uncovered("r1", UNTIL, { waits: holds(1) })), "waiting on 1 open hold");
  assert.equal(leadOf(uncovered("r1", UNTIL, { waits: holds(2) })), "waiting on 2 open holds");
});

test("a session at its cap with only holds open is the loud case", () => {
  const capped = uncovered("r1", UNTIL, { waits: holds(1) });
  assert.equal(caseOf(capped), "uncovered");
  assert.deepEqual(factOf(capped), { text: `goes cold at ${hhmm(UNTIL)}`, heavy: true });
  assert.equal(leadOf(capped), "waiting on 1 open hold");
});

// --- the row's report --------------------------------------------------------------------------

const DESK = { desk: true, open: false };

test("nothing running, a read that failed or no answer yet is no row", () => {
  assert.equal(rowReport(null, DESK), null);
  assert.equal(rowReport(answer([]), DESK), null);
  assert.equal(rowReport(parseRunning({ state: "error", detail: "no", count: 0, sessions: [] }), DESK), null);
});

test("at the desk with no uncovered session the row says the count and needs nothing", () => {
  const value = answer([entry("r1"), entry("r2", { waits: agents(1), cache: warm(UNTIL), covered: true })]);
  assert.deepEqual(rowReport(value, DESK), { parts: [{ text: "2 running" }], needs: 0, opens: true });
});

test("closed at the desk, the soonest cold uncovered session leads the row, heavy, with the count at the end", () => {
  const value = answer([
    entry("r1"),
    uncovered("late", "2026-03-01T19:40:00Z", { identity: "captain" }),
    uncovered("soon", "2026-03-01T19:22:00Z", { identity: "mate" }),
  ]);
  assert.deepEqual(rowReport(value, DESK), {
    parts: [{ text: `mate goes cold at ${hhmm("2026-03-01T19:22:00Z")}`, heavy: true }],
    time: "3 running", needs: WAITING, opens: true,
  });
});

test("the uncovered session's who is its comms name, else its name", () => {
  const report = rowReport(answer([uncovered("r1")]), DESK);
  assert.equal(report.parts[0].text, `r1-name goes cold at ${hhmm(UNTIL)}`);
});

test("opened at the desk the row says the count alone and keeps its need", () => {
  const value = answer([entry("r1"), uncovered("r2")]);
  assert.deepEqual(rowReport(value, { desk: true, open: true }), {
    parts: [{ text: "2 running" }], needs: WAITING, opens: true,
  });
});

test("on the phone the row is open, the count on the label's line and the fact empty", () => {
  assert.deepEqual(rowReport(answer([entry("r1")]), { desk: false, open: false }), {
    parts: [], time: "1 running", needs: 0, opens: true, open: true,
  });
  assert.deepEqual(rowReport(answer([uncovered("r1")]), { desk: false, open: true }), {
    parts: [], time: "1 running", needs: WAITING, opens: true, open: true,
  });
});

test("the count is the answer's, not the entries it carries", () => {
  assert.equal(rowReport(answer([entry("r1")], 7), DESK).parts[0].text, "7 running");
});

// --- the list ------------------------------------------------------------------------------------

test("the uncovered come first, soonest cold first, then the latest activity first", () => {
  const sessions = [
    entry("old", { started_at: "2026-03-01T09:00:00Z" }),
    entry("said", { activity: { at: "2026-03-01T18:00:00Z", by: "agent", text: "Done." } }),
    uncovered("cold-late", "2026-03-01T19:50:00Z"),
    entry("new", { started_at: "2026-03-01T17:00:00Z" }),
    uncovered("cold-soon", "2026-03-01T19:10:00Z"),
    entry("covered", { waits: agents(1), cache: warm(UNTIL), covered: true,
                       activity: { at: "2026-03-01T18:30:00Z", by: "you", text: "Go on." } }),
  ];
  assert.deepEqual(ordered(sessions).map((e) => e.request_id),
                   ["cold-soon", "cold-late", "covered", "said", "new", "old"]);
});

test("the opened list shows four, and the link counts every one", () => {
  const value = answer(Array.from({ length: 6 }, (_, at) => entry(`r${at}`)), 6);
  assert.equal(SHOWN, 4);
  assert.equal(shownSessions(value).length, 4);
  assert.equal(allLabel(value), "All sessions (6)");
  assert.deepEqual(shownSessions(null), []);
});

test("where a session runs: the slot, terminal or headless, then the project, else the folder", () => {
  assert.equal(whereText({ target: "slot", slot: "3", project_key: "proj-a", folder: "work" }), "slot 3 · proj-a");
  assert.equal(whereText({ target: "terminal", slot: null, project_key: null, folder: "proj-b" }),
               "terminal · proj-b");
  assert.equal(whereText({ target: "headless", slot: null, project_key: null, folder: "" }), "headless");
});

test("a desk row with no activity says when it was launched", () => {
  const started = "2026-03-01T10:00:00.000000Z";
  assert.deepEqual(rowAttrs(entry("r1"), true), {
    name: "r1-name", title: "r1-name · launch r1", where: "slot 3 · proj-a", fact: null, factHeavy: false, lead: null, leadHeavy: false,
    time: hhmm(started), saidBy: null, rest: "launched",
  });
});

test("a desk row with activity says its time and text, and You when the user said it", () => {
  const at = "2026-03-01T18:21:00Z";
  const said = entry("r1", { cache: warm(UNTIL), activity: { at, by: "you", text: "Run the suite." } });
  assert.deepEqual(rowAttrs(said, true), {
    name: "r1-name", title: "r1-name · launch r1", where: "slot 3 · proj-a", fact: `warm until ${hhmm(UNTIL)}`, factHeavy: false, lead: null,
    leadHeavy: false, time: hhmm(at), saidBy: "you", rest: "Run the suite.",
  });
  const agent = rowAttrs(entry("r1", { activity: { at, by: "agent", text: "Done." } }), true);
  assert.equal(agent.saidBy, null);
  assert.equal(agent.rest, "Done.");
});

test("an uncovered desk row has its heavy fact and heavy lead", () => {
  const row = rowAttrs(uncovered("r1"), true);
  assert.equal(row.fact, `goes cold at ${hhmm(UNTIL)}`);
  assert.equal(row.factHeavy, true);
  assert.equal(row.lead, "waiting on 2 agents");
  assert.equal(row.leadHeavy, true);
});

test("a phone row has no time, no message and no where, and says where it runs on line two", () => {
  const at = "2026-03-01T18:21:00Z";
  const row = rowAttrs(uncovered("r1", UNTIL, { activity: { at, by: "you", text: null } }), false);
  assert.deepEqual(row, {
    name: "r1-name", title: "r1-name · launch r1", where: null, fact: `goes cold at ${hhmm(UNTIL)}`, factHeavy: true,
    lead: "waiting on 2 agents", leadHeavy: true, time: null, saidBy: null, rest: "slot 3 · proj-a",
  });
  const covered = rowAttrs(entry("r1", { waits: agents(3), cache: warm(UNTIL), covered: true }), false);
  assert.equal(covered.fact, "kept warm");
});

// --- the harness, the model and the name ----------------------------------------------------------

const parsed = (raw) => answer([raw]).sessions[0];

test("an entry keeps its harness's display name, model and effort", () => {
  const [full, bare] = answer([
    entry("r1", { harness_name: "Claude Code", model: "opus", effort: "high" }),
    entry("r2", { harness: "codex", model: "", effort: 3 }),
  ]).sessions;
  assert.deepEqual([full.harness, full.harness_name, full.model, full.effort], ["claude", "Claude Code", "opus", "high"]);
  assert.deepEqual([bare.harness, bare.harness_name, bare.model, bare.effort], ["codex", "codex", null, null],
                   "without a display name the harness stands in, and an empty model is none");
});

test("the model leads where a session runs, on the desk's line one and the phone's line two", () => {
  const withModel = parsed(entry("r1", { model: "gpt-5.6-sol" }));
  assert.equal(modelAndWhere(withModel), "gpt-5.6-sol · slot 3 · proj-a");
  assert.equal(rowAttrs(withModel, true).where, "gpt-5.6-sol · slot 3 · proj-a");
  assert.equal(rowAttrs(withModel, false).rest, "gpt-5.6-sol · slot 3 · proj-a");
  assert.equal(modelAndWhere(parsed(entry("r1"))), "slot 3 · proj-a");
});

test("a launch name loses the date and time it leads with, and nothing else", () => {
  assert.equal(withoutStamp("20261201-1614-hd-draft"), "hd-draft");
  assert.equal(withoutStamp("2026-12-01_0414 review"), "review");
  assert.equal(withoutStamp("1614-hd"), "hd");
  assert.equal(withoutStamp("20261201-1614"), "");
  assert.equal(withoutStamp("hd-draft"), "hd-draft");
  assert.equal(withoutStamp("42-things"), "42-things", "a short number is no date");
  assert.equal(withoutStamp("2026plan"), "2026plan");
});

test("a session is called by its comms name, else its launch name, else its folder and start time", () => {
  const started = "2026-03-01T10:00:00.000000Z";
  const named = (more) => sessionName(parsed(entry("r1", more)));
  assert.equal(named({ identity: "planner", name: "20261201-1614-moxi-x" }), "planner");
  assert.equal(named({ name: "20261201-1614-hd-draft" }), "hd-draft");
  assert.equal(named({ name: "20261201-1614", where: { target: "slot", slot: "3", project_key: "moxi", folder: "moxi" } }),
               `moxi · ${hhmm(started)}`);
  // The launcher's own fallback for a launch with neither (`<folder> HH:MM`) is drawn the same way.
  assert.equal(named({ name: "moxi 16:14", where: { target: "slot", slot: "3", project_key: null, folder: "moxi" } }),
               `moxi · ${hhmm(started)}`);
  assert.equal(named({ name: "moxi review", where: { target: "slot", slot: "3", project_key: null, folder: "moxi" } }),
               "moxi review");
});

test("the row's tooltip is the launch's full name and its request id", () => {
  const raw = parsed(entry("req-7", { name: "20261201-1614-hd-draft" }));
  assert.equal(sessionTitle(raw), "20261201-1614-hd-draft · launch req-7");
  assert.equal(rowAttrs(raw, true).title, "20261201-1614-hd-draft · launch req-7");
  assert.equal(rowAttrs(raw, true).name, "hd-draft");
});

test("closed at the desk, an uncovered session is named as its row names it", () => {
  const report = rowReport(answer([uncovered("r1", UNTIL, { name: "20261201-1614-hd-draft" })]), DESK);
  assert.equal(report.parts[0].text, `hd-draft goes cold at ${hhmm(UNTIL)}`);
});

// --- where the links go -------------------------------------------------------------------------

test("Open goes to the transcript with sessions installed, else to the launcher's page", () => {
  assert.deepEqual(openPlace(entry("r1"), true), { module: "sessions", route: `claude/${SID}` });
  assert.deepEqual(openPlace(entry("r1"), false), { module: "launcher", route: "" });
  assert.deepEqual(openPlace(entry("r1", { session_id: null }), true), { module: "launcher", route: "" });
  assert.equal(hrefOf(openPlace(entry("r1"), true)), `/m/sessions/claude/${SID}`);
});

test("All sessions goes to sessions' list, else to the launcher's page", () => {
  assert.deepEqual(allPlace(true), { module: "sessions", route: "" });
  assert.deepEqual(allPlace(false), { module: "launcher", route: "" });
});

test("times are the time of day, and nothing for no time", () => {
  assert.equal(clock(null), "");
  assert.equal(clock("not a time"), "");
  assert.equal(clock(UNTIL), hhmm(UNTIL));
});

// --- the loud row, with nothing to press ------------------------------------------------------

const one = (raw) => answer([raw]).sessions[0];

test("the loud row says when the session goes cold and what it waits on", () => {
  const row = rowAttrs(one(uncovered("r1")), true);
  assert.deepEqual([row.fact, row.factHeavy, row.lead, row.leadHeavy],
                   [`goes cold at ${hhmm(UNTIL)}`, true, "waiting on 2 agents", true]);
});
