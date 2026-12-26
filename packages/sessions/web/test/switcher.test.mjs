import assert from "node:assert/strict";
import test from "node:test";

import {
  arrivals, askGroups, askWords, boundOf, heldOf, openCount, pickWords, questionCounts, questionsLine, questionWords,
  switchRows,
} from "../src/switcher.ts";

const ID = "0190b000-0000-7000-8000-000000000001";
const OTHER = "0190b000-0000-7000-8000-000000000002";
const THIRD = "0190b000-0000-7000-8000-000000000003";
const clock = (epoch) => new Date(epoch * 1000).toISOString().slice(11, 16);
const iso = (hm) => `2026-11-08T${hm}:00Z`;

const launch = (request, over = {}) => ({
  request_id: request, harness: "claude", session_id: null, name: request, identity: null,
  where: { target: "slot", slot: "2", project_key: "atlas", folder: "atlas" }, started_at: iso("07:40"),
  model: null, effort: null, cache: null, waits: null, covered: false, activity: null, ...over,
});
const facts = (over = {}) => ({ session_id: null, turn_number: 2, turn_open: false, turn_started_at: null, agents: 0,
                                draft: null, ready: null, live_error: null, ...over });
const live = (session, over = {}) => ({
  key: session, harness: "claude", session_id: session, capabilities: [], trouble: null, facts: facts(), agents: null,
  read_error: null, ended_at: null, has_box: false, unread_since: null, ...over,
});
const roster = (rows, waiting = []) => ({ state: "up", detail: null, rows, waiting });
const bound = (qualified, session, over = {}) => ({ qualified, live: true, session_id: session, bound_at: 100, ...over });

test("a session's held mail is the waiting count of the name comms' live binding gives it", () => {
  const value = roster([bound("builder-1@atlas", ID), bound("lead@atlas", OTHER, { live: false })],
                       [{ qualified: "builder-1@atlas", count: 2, since: 90 }, { qualified: "lead@atlas", count: 4, since: 90 }]);
  assert.deepEqual(boundOf(value, ID), { qualified: "builder-1@atlas", waiting: 2 });
  assert.equal(heldOf(value, ID), "2 held");
  assert.equal(boundOf(value, OTHER), null, "a row that is not live holds no session");
  assert.equal(heldOf(roster([bound("builder-1@atlas", ID)]), ID), null, "nothing waiting says nothing");
  assert.equal(heldOf({ state: "offline", detail: null, rows: [], waiting: [] }, ID), null);
  assert.equal(heldOf(null, ID), null);
});

test("questions never block", () => {
  assert.equal(questionWords(0), null);
  assert.equal(questionWords(1), "1 question · not blocking");
  assert.equal(questionWords(3), "3 questions · not blocking");
});

test("the rows are launcher's launches in the list's order, each with turns', comms' and rounds' facts", () => {
  const launches = [
    launch("kestrel", { session_id: OTHER, name: "kestrel", activity: { at: iso("08:00"), by: "agent", text: "x" } }),
    launch("builder-1", { session_id: ID, name: "builder-1", activity: { at: iso("09:00"), by: "agent", text: "y" } }),
    launch("pending", { activity: { at: iso("07:00"), by: null, text: null } }),
  ];
  const rows = switchRows({
    launches, harness: "claude", session: ID,
    live: { sessions: [
      live(ID, { facts: facts({ turn_open: true, turn_started_at: 1000 }),
                 agents: { complete: true, entries: [{ id: "a", kind: "subagent", state: "running", final: null, description: "x" }] } }),
      live(OTHER, { ended_at: 3600 }),
    ] },
    roster: roster([bound("builder-1@atlas", ID)], [{ qualified: "builder-1@atlas", count: 1, since: 90 }]),
    questions: new Map([[ID, 1]]),
  }, clock);
  assert.deepEqual(rows.map((row) => row.key), ["builder-1", "kestrel", "pending"]);
  assert.deepEqual(rows[0], {
    key: "builder-1", route: `claude/${ID}`, session: ID, name: "builder-1", where: "slot 2 · atlas",
    busy: "working · 1 subagent busy", waiting: null, held: "1 held", questions: "1 question · not blocking", current: true,
  });
  assert.equal(rows[1].busy, "idle since 01:00");
  assert.equal(rows[1].current, false);
  assert.equal(rows[1].held, null);
  assert.equal(rows[1].questions, null);
  assert.equal(rows[2].route, null, "a launch with no session yet opens nothing");
  assert.equal(rows[2].session, null);
  assert.equal(rows[2].busy, null);
  assert.equal(pickWords(rows[0]), "builder-1 · slot 2 · atlas · question");
  assert.equal(pickWords(rows[1]), "kestrel · slot 2 · atlas");
});

test("a fact whose module was not read is left out, and no launches read draws no row", () => {
  const rows = switchRows({ launches: [launch("a", { session_id: ID })], harness: "claude", session: OTHER,
                            live: null, roster: null, questions: null }, clock);
  assert.deepEqual([rows[0].busy, rows[0].held, rows[0].questions, rows[0].current], [null, null, null, false]);
  assert.equal(switchRows({ launches: [launch("a", { session_id: ID })], harness: "codex", session: ID,
                            live: null, roster: null, questions: null }, clock)[0].current, false);
  assert.deepEqual(switchRows({ launches: null, harness: "claude", session: ID, live: null, roster: null,
                                questions: null }, clock), []);
  const idle = switchRows({ launches: [launch("a", { session_id: ID })], harness: "claude", session: ID,
                            live: { sessions: [live(ID)] }, roster: null, questions: null }, clock);
  assert.equal(idle[0].busy, "idle", "an idle session with no time says idle alone");
});

test("a waiting summary only leads the launch with the owning harness and session", () => {
  const rows = switchRows({
    launches: [launch("opencode", { harness: "opencode", session_id: ID }),
               launch("grok", { harness: "grok", session_id: ID })],
    harness: "opencode", session: ID, live: null, roster: null, questions: null,
    asks: new Map([[`grok/${ID}`, { words: "asks: Verify the release", since: 3600 }]]),
  }, clock);
  assert.deepEqual(rows.map(({ key, waiting, current }) => [key, waiting, current]), [
    ["grok", { state: "waiting on you", detail: "asks: Verify the release · since 01:00" }, false],
    ["opencode", null, true],
  ]);
});

const asked = (qualified, ids, since = 100) => ({
  qualified, since, questions: ids.map((id) => ({ holder: "atlas/tooltips", id, text: "Which page?", at: 200 })),
});

test("the one answer place groups each running session's open questions in the running group's order", () => {
  const launches = [launch("req-1", { session_id: ID, name: "builder-1", activity: { at: iso("07:50"), by: "agent", text: "" } }),
                    launch("req-2", { session_id: OTHER, name: "kestrel", activity: { at: iso("07:55"), by: "agent", text: "" } }),
                    launch("req-3", { name: "starting" })];
  const map = new Map([[ID, asked("builder-1@atlas", ["Q1"])], [OTHER, asked("kestrel@atlas", ["Q2", "Q3"], 150)]]);
  const groups = askGroups(launches, map, { harness: "claude", session: ID });
  assert.deepEqual(groups.map((group) => [group.name, group.qualified, group.since, group.current, group.route]), [
    ["kestrel", "kestrel@atlas", 150, false, `claude/${OTHER}`],
    ["builder-1", "builder-1@atlas", 100, true, `claude/${ID}`],
  ]);
  assert.equal(groups[0].where, "slot 2 · atlas");
  assert.equal(openCount(map), 3);
  assert.deepEqual([...questionCounts(map)], [[ID, 1], [OTHER, 2]]);
  assert.equal(questionsLine(3), "3 open. Pick answers, then send each session's together. No session waits on them.");
  assert.equal(questionsLine(0), "No running session has an open question.");
  // A session that holds none has no group; nothing read draws none.
  assert.deepEqual(askGroups(launches, new Map([[ID, asked("builder-1@atlas", [])]]), { harness: "claude", session: ID }), []);
  assert.deepEqual(askGroups(null, map, { harness: "claude", session: ID }), []);
  assert.deepEqual(askGroups(launches, null, { harness: "claude", session: ID }), []);
});

test("a question that arrives in another session is said once, and the first read says none", () => {
  const launches = [launch("req-1", { session_id: ID, name: "builder-1" }), launch("req-2", { session_id: OTHER, name: "kestrel" })];
  const shown = { harness: "claude", session: ID };
  const first = new Map([[ID, asked("builder-1@atlas", ["Q1"])], [OTHER, asked("kestrel@atlas", ["Q2"])]]);
  assert.deepEqual(arrivals(null, first, launches, shown), [], "the first read only says what is open");
  const next = new Map([[ID, asked("builder-1@atlas", ["Q1", "Q5"])], [OTHER, asked("kestrel@atlas", ["Q2", "Q3"])]]);
  const found = arrivals(first, next, launches, shown);
  assert.deepEqual(found, [{ name: "kestrel", id: "Q3" }], "the shown session's own question is in its thread");
  assert.equal(askWords(found[0]), "kestrel asks a question, Q3");
  assert.deepEqual(arrivals(next, next, launches, shown), []);
  // A session the last read did not read raises none: what it holds open may be old.
  assert.deepEqual(arrivals(new Map([[ID, asked("builder-1@atlas", [])]]), next, launches, shown), []);
  assert.deepEqual(arrivals(first, next, null, shown), []);
});

test("a question listed under two names is said in the other session once, whichever is read first", () => {
  const launches = [launch("req-1", { session_id: ID, name: "builder-1" }), launch("req-2", { session_id: OTHER, name: "kestrel" }),
                    launch("req-3", { session_id: THIRD, name: "lead" })];
  const shown = { harness: "claude", session: ID };
  const first = new Map([[ID, asked("builder-1@atlas", ["Q1"])], [OTHER, asked("kestrel@atlas", ["Q1"])]]);
  // Read for the session shown after Q2 arrived and for kestrel before it.
  const split = new Map([[ID, asked("builder-1@atlas", ["Q1", "Q2"])], [OTHER, asked("kestrel@atlas", ["Q1"])]]);
  assert.deepEqual(arrivals(first, split, launches, shown), []);
  const both = new Map([[ID, asked("builder-1@atlas", ["Q1", "Q2"])], [OTHER, asked("kestrel@atlas", ["Q1", "Q2"])]]);
  assert.deepEqual(arrivals(split, both, launches, shown), [{ name: "kestrel", id: "Q2" }]);
  assert.deepEqual(arrivals(first, both, launches, shown), [{ name: "kestrel", id: "Q2" }], "read in one go, the same");
  // Under two names neither of them shown: said in the first read that holds it, and not again.
  const three = new Map([...first, [THIRD, asked("lead@atlas", ["Q1"])]]);
  const lead = new Map([...first, [THIRD, asked("lead@atlas", ["Q1", "Q2"])]]);
  assert.deepEqual(arrivals(three, lead, launches, shown), [{ name: "lead", id: "Q2" }]);
  assert.deepEqual(arrivals(lead, new Map([...both, [THIRD, asked("lead@atlas", ["Q1", "Q2"])]]), launches, shown), []);
});
