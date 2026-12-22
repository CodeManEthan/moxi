import assert from "node:assert/strict";
import test from "node:test";

import {
  allLabel, allPlace, caseOf, claimOf, clock, countText, factFor, factOf, hrefOf, leadOf, markOf, modelAndWhere, onHome,
  openPlace, ordered, parseRunning, readHanded, rowAttrs, rowReport, sessionName, sessionTitle, shownSessions, SHOWN,
  WAITING, whereText, withoutStamp, workingCount,
} from "../src/running-model.ts";

const SID = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f";
import { noRawTimes, timesFor } from "../../../ui/web/src/times.ts";

const TIMES = timesFor({ zone: "UTC", clock: "24-hour" });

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
  assert.equal(factOf(entry("r1"), TIMES), null);
  assert.deepEqual(factOf(entry("r1", { cache: warm(UNTIL) }), TIMES), { text: `warm until 19:22`, heavy: false });
  assert.deepEqual(factOf(entry("r1", { cache: warm(UNTIL, true) }), TIMES),
                   { text: `warm until 19:22, est.`, heavy: false });
  assert.deepEqual(factOf(entry("r1", { cache: { state: "cold", until: null, estimated: false } }), TIMES),
                   { text: "cold", heavy: false });
  assert.equal(leadOf(entry("r1", { cache: warm(UNTIL) })), null);
});

test("a covered session says what keeps it warm, dim, singular for one", () => {
  const covered = (waits) => entry("r1", { waits, cache: warm(UNTIL), covered: true });
  assert.deepEqual(factOf(covered(agents(2)), TIMES), { text: "kept warm while 2 agents work", heavy: false });
  assert.deepEqual(factOf(covered(agents(1)), TIMES), { text: "kept warm while 1 agent works", heavy: false });
  assert.deepEqual(factOf(covered(subagents(3)), TIMES), { text: "kept warm while 3 subagents run", heavy: false });
  assert.deepEqual(factOf(covered(subagents(1)), TIMES), { text: "kept warm while 1 subagent runs", heavy: false });
  assert.deepEqual(factOf(covered(holds(2)), TIMES), { text: "kept warm while 2 holds are open", heavy: false });
  assert.deepEqual(factOf(covered(holds(1)), TIMES), { text: "kept warm while 1 hold is open", heavy: false });
  assert.deepEqual(factOf(covered(holds(1)), TIMES, true), { text: "kept warm", heavy: false });
  assert.equal(leadOf(covered(agents(2))), null);
});

test("an uncovered session says when it goes cold and what it waits on, both heavy", () => {
  assert.deepEqual(factOf(uncovered("r1"), TIMES), { text: `goes cold at 19:22`, heavy: true });
  assert.deepEqual(factOf(uncovered("r1", UNTIL, { cache: warm(UNTIL, true) }), TIMES),
                   { text: `goes cold at 19:22, est.`, heavy: true });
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
  assert.deepEqual(factOf(capped, TIMES), { text: `goes cold at 19:22`, heavy: true });
  assert.equal(leadOf(capped), "waiting on 1 open hold");
});

// --- the row's report --------------------------------------------------------------------------

const DESK = { desk: true, open: false };
/** A report's line, without its items and figures. */
const line = (report) => {
  const { items, figures, ...rest } = report;
  assert.ok(Array.isArray(items) && Array.isArray(figures));
  return rest;
};

test("nothing running, a read that failed or no answer yet is no row", () => {
  assert.equal(rowReport(null, TIMES, DESK), null);
  assert.equal(rowReport(answer([]), TIMES, DESK), null);
  assert.equal(rowReport(parseRunning({ state: "error", detail: "no", count: 0, sessions: [] }), TIMES, DESK), null);
});

test("at the desk with no uncovered session the row says the count and needs nothing", () => {
  const value = answer([entry("r1"), entry("r2", { waits: agents(1), cache: warm(UNTIL), covered: true })]);
  assert.deepEqual(line(rowReport(value, TIMES, DESK)), { parts: [{ text: "2 running" }], needs: 0, opens: true });
});

test("closed at the desk, the soonest cold uncovered session leads the row, heavy, with the count at the end", () => {
  const value = answer([
    entry("r1"),
    uncovered("late", "2026-03-01T19:40:00Z", { identity: "captain" }),
    uncovered("soon", "2026-03-01T19:22:00Z", { identity: "mate" }),
  ]);
  assert.deepEqual(line(rowReport(value, TIMES, DESK)), {
    parts: [{ text: `mate goes cold at 19:22`, heavy: true }],
    time: "3 running", needs: WAITING, opens: true,
  });
});

test("the uncovered session's who is its comms name, else its name", () => {
  const report = rowReport(answer([uncovered("r1")]), TIMES, DESK);
  assert.equal(report.parts[0].text, `r1-name goes cold at 19:22`);
});

test("opened at the desk the row says the count alone and keeps its need", () => {
  const value = answer([entry("r1"), uncovered("r2")]);
  assert.deepEqual(line(rowReport(value, TIMES, { desk: true, open: true })), {
    parts: [{ text: "2 running" }], needs: WAITING, opens: true,
  });
});

test("on the phone the row is open, the count on the label's line and the fact empty", () => {
  assert.deepEqual(line(rowReport(answer([entry("r1")]), TIMES, { desk: false, open: false })), {
    parts: [], time: "1 running", needs: 0, opens: true, open: true,
  });
  assert.deepEqual(line(rowReport(answer([uncovered("r1")]), TIMES, { desk: false, open: true })), {
    parts: [], time: "1 running", needs: WAITING, opens: true, open: true,
  });
});

test("the count is the answer's, not the entries it carries", () => {
  assert.equal(rowReport(answer([entry("r1")], 7), TIMES, DESK).parts[0].text, "7 running");
});

// --- the report's items and figures -------------------------------------------------------------

test("each uncovered session is an item, soonest cold first, keyed by its launch id", () => {
  const value = answer([
    entry("r1"),
    uncovered("late", "2026-03-01T19:40:00Z", { identity: "captain", model: "opus", harness_name: "Claude Code",
                                                where: { target: "slot", slot: "4", project_key: "p", folder: "p" } }),
    uncovered("soon", "2026-03-01T19:22:00Z", { name: "20261201-1614-hd-draft", harness: "codex",
                                                session_id: null, where: { target: "terminal", folder: "p" } }),
    entry("kept", { waits: agents(1), cache: warm(UNTIL), covered: true }),
  ]);
  assert.deepEqual(rowReport(value, TIMES, { ...DESK, sessions: true }).items, [
    { key: "soon", title: "hd-draft", words: "goes cold at 19:22", harness: "codex", harness_label: "codex",
      detail: "terminal", href: "/m/ui/#launch-soon" },
    { key: "late", title: "captain", words: "goes cold at 19:40", harness: "claude", harness_label: "Claude Code",
      model: "opus", detail: "slot 4", href: `/m/sessions/claude/${SID}` },
  ]);
});

test("an item's words say an estimated cold time, and with no time only that it goes cold", () => {
  const value = answer([uncovered("a", UNTIL, { cache: warm(UNTIL, true) }), uncovered("b", "not a time")]);
  assert.deepEqual(rowReport(value, TIMES, DESK).items.map((item) => item.words),
                   ["goes cold at 19:22, est.", "goes cold"]);
});

test("an item links where its Open goes at the desk, and nowhere on the phone", () => {
  const value = answer([uncovered("r1")]);
  assert.equal(rowReport(value, TIMES, DESK).items[0].href, "/m/ui/#launch-r1");
  assert.equal(rowReport(value, TIMES, { ...DESK, sessions: true }).items[0].href, `/m/sessions/claude/${SID}`);
  const phone = rowReport(value, TIMES, { desk: false, open: true }).items[0];
  assert.equal("href" in phone, false);
  assert.equal(phone.title, "r1-name");
});

test("with no uncovered session the report has no item and needs nothing", () => {
  const report = rowReport(answer([entry("r1"), entry("r2", { cache: { state: "cold", until: null } })]), TIMES, DESK);
  assert.deepEqual(report.items, []);
  assert.equal(report.needs, 0);
});

test("the figures count the sessions of each harness, the most first, by its display name", () => {
  const value = answer([
    entry("a", { harness: "codex", harness_name: "Codex" }),
    entry("b", { harness_name: "Claude Code" }),
    uncovered("c", UNTIL, { harness_name: "Claude Code" }),
    entry("d", { harness: "grok" }),
  ]);
  const figures = [
    { label: "Claude Code", value: 2, harness: "claude", harness_label: "Claude Code" },
    { label: "Codex", value: 1, harness: "codex", harness_label: "Codex" },
    { label: "grok", value: 1, harness: "grok", harness_label: "grok" },
  ];
  assert.deepEqual(rowReport(value, TIMES, DESK).figures, figures);
  assert.deepEqual(rowReport(value, TIMES, { desk: false, open: true }).figures, figures);
});

// --- facts Home hands the row --------------------------------------------------------------------

const claim = (request) => `claude/${SID.slice(0, -2)}${request.slice(-2)}`;
/** An entry whose session id is its own, so its claim differs from every other's. */
const own = (request, more = {}) => entry(request, { session_id: `${SID.slice(0, -2)}${request.slice(-2)}`, ...more });

test("the handed facts are read field by field, and anything else is no fact", () => {
  assert.deepEqual({ ...readHanded(null) }, {});
  assert.deepEqual({ ...readHanded([1]) }, {});
  const facts = readHanded({
    "claude/a": { name: "typed", mark: "working", words: "in a turn" },
    "claude/b": { name: "two\nlines", mark: "busy", words: 3 },
    "claude/c": "not a fact",
  });
  assert.deepEqual({ ...facts["claude/a"] }, { name: "typed", mark: "working", words: "in a turn" });
  assert.deepEqual({ ...facts["claude/b"] }, {});
  assert.equal(facts["claude/c"], undefined);
  assert.equal(Object.getPrototypeOf(facts), null);
});

test("a session's fact is found by its claim, never by its launch id, and none without a session id", () => {
  const facts = readHanded({ [claim("r1")]: { name: "by claim" }, r2: { name: "by launch id" } });
  assert.equal(claimOf(own("r1")), claim("r1"));
  assert.deepEqual({ ...factFor(own("r1"), facts) }, { name: "by claim" });
  assert.equal(factFor(own("r2"), facts), undefined);
  const unknown = own("r1", { session_id: null });
  assert.equal(claimOf(unknown), "request/r1");
  assert.equal(factFor(unknown, readHanded({ "request/r1": { name: "x" } })), undefined);
});

test("a typed name takes the place of the launcher's on the row, the line and the item", () => {
  const facts = readHanded({ [claim("r1")]: { name: "typed planner" } });
  const loud = uncovered("r1", UNTIL, { session_id: own("r1").session_id, identity: "mate" });
  assert.equal(sessionName(loud, TIMES, factFor(loud, facts)), "typed planner");
  assert.equal(sessionName(loud, TIMES), "mate");
  const value = answer([loud]);
  const report = rowReport(value, TIMES, { ...DESK, facts });
  assert.equal(report.parts[0].text, "typed planner goes cold at 19:22");
  assert.equal(report.items[0].title, "typed planner");
  assert.equal(report.items[0].key, "r1");
  assert.equal(rowAttrs(loud, TIMES, true, factFor(loud, facts)).name, "typed planner");
});

test("a mark shows only on a session with no state of the launcher's own", () => {
  const working = { mark: "working", words: "in a turn" };
  assert.deepEqual(markOf(own("r1"), working), { mark: "working", words: "in a turn" });
  assert.deepEqual(markOf(own("r1", { cache: warm(UNTIL) }), { mark: "idle" }), { mark: "idle", words: "idle" });
  assert.equal(markOf(own("r1")), null);
  assert.equal(markOf(own("r1"), { name: "x" }), null);
  // Needs you, kept warm and cold are the launcher's own and win.
  assert.equal(markOf(uncovered("r1"), working), null);
  assert.equal(markOf(own("r1", { waits: agents(1), cache: warm(UNTIL), covered: true }), working), null);
  assert.equal(markOf(own("r1", { cache: { state: "cold", until: null } }), working), null);
});

test("a marked session's row leads its second line with the mark's words, dim", () => {
  const fact = { mark: "working", words: "in a turn" };
  const row = rowAttrs(own("r1"), TIMES, true, fact);
  assert.equal(row.lead, "in a turn");
  assert.equal(row.leadHeavy, false);
  assert.equal(rowAttrs(uncovered("r1"), TIMES, true, fact).lead, "waiting on 2 agents");
  assert.equal(rowAttrs(own("r1"), TIMES, true).lead, null);
});

test("the line counts the sessions a fact says are working, and says nothing of none", () => {
  const value = answer([own("r1"), own("r2"), own("r3")]);
  const facts = readHanded({ [claim("r1")]: { mark: "working" }, [claim("r2")]: { mark: "idle" },
                             [claim("r3")]: { mark: "working" } });
  assert.equal(workingCount(value, facts), 2);
  assert.deepEqual(line(rowReport(value, TIMES, { ...DESK, facts })), {
    parts: [{ text: "3 running · 2 working" }], needs: 0, opens: true });
  assert.equal(rowReport(value, TIMES, { desk: false, open: true, facts }).time, "3 running · 2 working");
  assert.equal(countText(value, readHanded({ [claim("r2")]: { mark: "idle" } }), false), "3 running");
});

test("with needs-drawn the line leaves out the uncovered session and says how many Home draws", () => {
  const value = answer([own("r1"), uncovered("r2"), uncovered("r3", "2026-03-01T19:40:00Z")]);
  const drawn = rowReport(value, TIMES, { ...DESK, drawn: true });
  assert.deepEqual(line(drawn), { parts: [{ text: "3 running · 2 in Needs you above" }], needs: WAITING, opens: true });
  assert.deepEqual(drawn.items.map((item) => item.key), ["r2", "r3"]);
  assert.equal(rowReport(value, TIMES, { desk: false, open: true, drawn: true }).time,
               "3 running · 2 in Needs you above");
  // With nothing uncovered there is nothing to say.
  assert.equal(countText(answer([own("r1")]), {}, true), "1 running");
});

test("with needs-drawn the opened list leaves out the uncovered sessions", () => {
  const value = answer([own("r1"), uncovered("r2"), own("r3"), own("r4"), own("r5"), uncovered("r6")]);
  assert.deepEqual(shownSessions(value, { drawn: true }).map((one) => one.request_id), ["r1", "r3", "r4", "r5"]);
  assert.deepEqual(shownSessions(value).map((one) => one.request_id).slice(0, 2), ["r2", "r6"]);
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
  assert.deepEqual(rowAttrs(entry("r1"), TIMES, true), {
    name: "r1-name", title: "r1-name · launch r1", where: "slot 3 · proj-a", fact: null, factHeavy: false, lead: null,
    leadHeavy: false, time: "10:00", saidBy: null, rest: "launched",
  });
});

test("a desk row with activity says its time and text, and You when the user said it", () => {
  const at = "2026-03-01T18:21:00Z";
  const said = entry("r1", { cache: warm(UNTIL), activity: { at, by: "you", text: "Run the suite." } });
  assert.deepEqual(rowAttrs(said, TIMES, true), {
    name: "r1-name", title: "r1-name · launch r1", where: "slot 3 · proj-a", fact: `warm until 19:22`, factHeavy: false,
    lead: null, leadHeavy: false, time: "18:21", saidBy: "you", rest: "Run the suite.",
  });
  const agent = rowAttrs(entry("r1", { activity: { at, by: "agent", text: "Done." } }), TIMES, true);
  assert.equal(agent.saidBy, null);
  assert.equal(agent.rest, "Done.");
});

test("an uncovered desk row has its heavy fact and heavy lead", () => {
  const row = rowAttrs(uncovered("r1"), TIMES, true);
  assert.equal(row.fact, `goes cold at 19:22`);
  assert.equal(row.factHeavy, true);
  assert.equal(row.lead, "waiting on 2 agents");
  assert.equal(row.leadHeavy, true);
});

test("a phone row has no time, no message and no where, and says where it runs on line two", () => {
  const at = "2026-03-01T18:21:00Z";
  const row = rowAttrs(uncovered("r1", UNTIL, { activity: { at, by: "you", text: null } }), TIMES, false);
  assert.deepEqual(row, {
    name: "r1-name", title: "r1-name · launch r1", where: null, fact: `goes cold at 19:22`, factHeavy: true,
    lead: "waiting on 2 agents", leadHeavy: true, time: null, saidBy: null, rest: "slot 3 · proj-a",
  });
  const covered = rowAttrs(entry("r1", { waits: agents(3), cache: warm(UNTIL), covered: true }), TIMES, false);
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
  assert.equal(rowAttrs(withModel, TIMES, true).where, "gpt-5.6-sol · slot 3 · proj-a");
  assert.equal(rowAttrs(withModel, TIMES, false).rest, "gpt-5.6-sol · slot 3 · proj-a");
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
  const named = (more) => sessionName(parsed(entry("r1", more)), TIMES);
  assert.equal(named({ identity: "planner", name: "20261201-1614-moxi-x" }), "planner");
  assert.equal(named({ name: "20261201-1614-hd-draft" }), "hd-draft");
  assert.equal(named({ name: "20261201-1614", where: { target: "slot", slot: "3", project_key: "moxi", folder: "moxi" } }),
               "moxi · 10:00");
  // The launcher's own fallback for a launch with neither (`<folder> HH:MM`) is drawn the same way.
  assert.equal(named({ name: "moxi 16:14", where: { target: "slot", slot: "3", project_key: null, folder: "moxi" } }),
               "moxi · 10:00");
  assert.equal(named({ name: "moxi review", where: { target: "slot", slot: "3", project_key: null, folder: "moxi" } }),
               "moxi review");
});

test("the row's tooltip is the launch's full name and its request id", () => {
  const raw = parsed(entry("req-7", { name: "20261201-1614-hd-draft" }));
  assert.equal(sessionTitle(raw), "20261201-1614-hd-draft · launch req-7");
  assert.equal(rowAttrs(raw, TIMES, true).title, "20261201-1614-hd-draft · launch req-7");
  assert.equal(rowAttrs(raw, TIMES, true).name, "hd-draft");
});

test("closed at the desk, an uncovered session is named as its row names it", () => {
  const report = rowReport(answer([uncovered("r1", UNTIL, { name: "20261201-1614-hd-draft" })]), TIMES, DESK);
  assert.equal(report.parts[0].text, "hd-draft goes cold at 19:22");
});

// --- where the links go -------------------------------------------------------------------------

test("Open goes to the transcript with sessions installed, else to the launch's row on Home", () => {
  assert.deepEqual(openPlace(entry("r1"), true), { module: "sessions", route: `claude/${SID}` });
  assert.deepEqual(openPlace(entry("r1"), false), { module: "ui", route: "#launch-r1" });
  assert.deepEqual(openPlace(entry("r1", { session_id: null }), true), { module: "ui", route: "#launch-r1" });
  assert.deepEqual(openPlace(entry("a b"), false), { module: "ui", route: "#launch-a%20b" });
  assert.equal(hrefOf(openPlace(entry("r1"), true)), `/m/sessions/claude/${SID}`);
  assert.equal(hrefOf(openPlace(entry("r1"), false)), "/m/ui/#launch-r1");
  assert.equal(onHome(openPlace(entry("r1"), false)), true);
  assert.equal(onHome(openPlace(entry("r1"), true)), false);
});

test("All sessions goes to sessions' list, else turns' Live sessions, else Home's Launches list", () => {
  assert.deepEqual(allPlace(true, true), { module: "sessions", route: "" });
  assert.deepEqual(allPlace(true, false), { module: "sessions", route: "" });
  assert.deepEqual(allPlace(false, true), { module: "turns", route: "" });
  assert.deepEqual(allPlace(false, false), { module: "ui", route: "#launches" });
  assert.equal(hrefOf(allPlace(false, false)), "/m/ui/#launches");
  assert.equal(onHome(allPlace(false, false)), true);
  assert.equal(onHome(allPlace(false, true)), false);
  // A page of another module is never on Home, whatever its route.
  assert.equal(onHome({ module: "sessions", route: "#x" }), false);
  assert.equal(onHome({ module: "ui", route: "box/resume/x" }), false);
});

test("times are the time of day, and nothing for no time", () => {
  assert.equal(clock(null, TIMES), "");
  assert.equal(clock("not a time", TIMES), "");
  assert.equal(clock(UNTIL, TIMES), "19:22");
});

// --- the loud row, with nothing to press ------------------------------------------------------

const one = (raw) => answer([raw]).sessions[0];

test("the loud row says when the session goes cold and what it waits on", () => {
  const row = rowAttrs(one(uncovered("r1")), TIMES, true);
  assert.deepEqual([row.fact, row.factHeavy, row.lead, row.leadHeavy],
                   [`goes cold at 19:22`, true, "waiting on 2 agents", true]);
});

test("the shown zone and clock are the ones given, away from this machine's own", () => {
  const kolkata = timesFor({ zone: "Asia/Kolkata", clock: "12-hour" });
  // 19:22 UTC is 00:52 the next day in Kolkata.
  assert.equal(clock(UNTIL, kolkata), "12:52 AM");
  assert.deepEqual(factOf(entry("r1", { cache: warm(UNTIL) }), kolkata),
                   { text: "warm until 12:52 AM", heavy: false });
  noRawTimes(`warm until ${clock(UNTIL, kolkata)}`, "12-hour");
});
