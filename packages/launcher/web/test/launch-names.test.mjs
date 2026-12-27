import assert from "node:assert/strict";
import test from "node:test";

import { handedFacts, readFacts } from "../../../ui/web/src/home-model.ts";
import { timesFor } from "../../../ui/web/src/times.ts";
import { stateWord } from "../src/agents-model.ts";
import { HOME_FACTS_EVENT, launchNames, READ_MS, sessionTitles } from "../src/launch-names-model.ts";
import { recordLaunchName } from "../src/reported-launch-names.ts";
import { claimOf, factFor, parseRunning, readHanded, rowAttrs, rowReport, sessionName } from "../src/running-model.ts";
import { deskOf, readFacts as readToolFacts } from "../src/tools-model.ts";

const TIMES = timesFor({ zone: "UTC", clock: "24-hour" });
/** sessions' `order` for its facts, and the launcher's for these. */
const TITLED = 25;
const TYPED = 30;
const LAUNCHED = 50;

/** One launch as `/api/running` sends it, its session its own. */
const entry = (request, more = {}) => ({
  request_id: request, harness: "claude", harness_name: "Claude Code", session_id: `${request}-sid`,
  name: `${request}-name`, has_recorded_name: true, identity: null, title: null,
  where: { target: "slot", slot: "3", project_key: "moxi", folder: "moxi" },
  started_at: "2026-03-01T10:00:00.000000Z", cache: null, waits: null, covered: false, activity: null, ...more,
});
const answer = (sessions, more = {}) =>
  parseRunning({ state: "up", detail: null, count: sessions.length, sessions, ...more });
const facts = (...sessions) => launchNames(answer(sessions)).facts;

test("the event and the time between reads", () => {
  assert.equal(HOME_FACTS_EVENT, "moxi-home-facts");
  assert.equal(READ_MS, 30_000);
});

test("each running launch gives its name by its session's claim, in the answer's order", () => {
  assert.deepEqual(
    facts(entry("r1", { identity: "planner", name: "20261201-1614-moxi-x" }),
          entry("r2", { harness: "codex", name: "20261201-1614-hd-draft" }),
          entry("r3", { name: "queue lead" })),
    [{ key: "claude/r1-sid", name: "planner" }, { key: "codex/r2-sid", name: "hd-draft" },
     { key: "claude/r3-sid", name: "queue lead" }]);
});

test("a launch with no name of its own gives none, whichever clock the launcher wrote its time in", () => {
  const unnamed = { has_recorded_name: false };
  const root = { folder: "" };
  assert.deepEqual(facts(entry("r1", { ...unnamed, name: "moxi 16:14" }),
                         entry("r2", { ...unnamed, name: "moxi 4:14 PM" }),
                         entry("r3", { ...unnamed, where: root, name: "/ 09:00" }),
                         entry("r4", { ...unnamed, where: root, name: "C:\\ 9:00 AM" }),
                         entry("r5", { name: "20261201-1614" })), []);
  assert.deepEqual(facts(entry("r1", { name: "moxi 4:14 PM review" }),
                         entry("r2", { name: "moxi 09:00 AM" }),
                         entry("r3", { name: "moxi 09:00" }),
                         entry("r4", { ...unnamed, identity: "moxi 4:14 PM", name: "moxi 4:14 PM" }))
    .map((one) => one.name), ["moxi 4:14 PM review", "moxi 09:00 AM", "moxi 09:00", "moxi 4:14 PM"]);
});

test("a launch whose session isn't known gives none, nor do two launches of one session", () => {
  assert.deepEqual(facts(entry("r1", { session_id: null }), entry("r2", { session_id: "" }),
                         entry("r3", { harness: "" })), []);
  assert.deepEqual(facts(entry("r1", { session_id: "one" }), entry("r2", { session_id: "one" }), entry("r3")),
                   [{ key: "claude/r3-sid", name: "r3-name" }]);
  // One with no name of its own holds the session as much as one with a name.
  assert.deepEqual(facts(entry("r1", { session_id: "one" }), entry("r2", { session_id: "one", name: "moxi 16:14" })), []);
});

test("nothing read, and a read the launcher couldn't make, report null; nothing running reports no fact", () => {
  assert.equal(launchNames(null), null);
  assert.equal(launchNames(answer([], { state: "error", detail: "the launch log can't be read" })), null);
  assert.deepEqual(launchNames(answer([])), { facts: [] });
});

/** What Home hands on when sessions gives `typed` and the launcher gives its names and titles. */
const handed = (value, typed = []) => {
  const names = launchNames(value);
  const titles = sessionTitles(value);
  for (const report of [names, titles]) {
    for (const { key, name } of report?.facts ?? []) recordLaunchName(key, name);
  }
  return handedFacts([
    { about: ["session"], order: LAUNCHED, facts: readFacts(names) },
    { about: ["session"], order: TITLED, facts: readFacts(titles) },
    { about: ["session"], order: TYPED, facts: readFacts({ facts: typed }) },
  ], "session", []);
};

test("Home takes every fact, and a name typed in the harness wins", () => {
  const value = answer([entry("r1", { identity: "planner" }), entry("r2")]);
  const got = handed(value, [{ key: "claude/r1-sid", name: "typed planner" }]);
  assert.deepEqual({ ...got }, { "claude/r1-sid": { name: "typed planner" }, "claude/r2-sid": { name: "r2-name" } });
});

test("Home ranks a saved title, a typed name and a launch name in that order", () => {
  const key = "claude/orders-sid";
  const named = entry("orders", { name: "planner" });
  const titled = { ...named, title: "Review release notes" };
  for (const [launch, typed, want] of [
    [titled, [{ key, name: "typed name" }], "Review release notes"],
    [titled, [], "Review release notes"],
    [named, [{ key, name: "typed name" }], "typed name"],
    [named, [], "planner"],
  ]) {
    assert.equal(handed(answer([launch]), typed)[key].name, want);
  }
});

test("a title requires a known claim held by exactly one running launch", () => {
  const title = "Review release notes";
  const titled = entry("one", { title });
  assert.equal(sessionTitles(null), null);
  assert.equal(sessionTitles(answer([], { state: "error" })), null);
  assert.deepEqual(sessionTitles(answer([
    entry("unknown", { session_id: null, title }),
    titled, entry("two", { session_id: titled.session_id }),
    entry("three", { has_recorded_name: false, title }),
  ])).facts, [{ key: "claude/three-sid", name: title }]);
});

test("clearing a title lets the running row use its typed or launch name", () => {
  const key = "claude/cleared-sid";
  const named = entry("cleared", { name: "planner" });
  const titled = answer([{ ...named, title: "Review release notes" }]);
  const untitled = answer([named]);
  const running = untitled.sessions[0];
  const stale = factFor(running, handed(titled));
  assert.equal(stale.name, "Review release notes");
  assert.equal(sessionName(running, TIMES, stale), "planner");
  assert.equal(sessionName(running, TIMES, factFor(running, handed(untitled))), "planner");
  assert.equal(sessionName(running, TIMES, factFor(running, handed(
    untitled, [{ key, name: "typed name" }],
  ))), "typed name");
});

test("an unnamed resume keeps its folder and time while the earlier launch's name is handed back", () => {
  const session_id = "unnamed-resume";
  const old = answer([entry("old", { session_id, name: "planner" })]);
  const resumed = answer([entry("new", {
    session_id, name: "kestrel 10:00", has_recorded_name: false, where: { folder: "kestrel" },
  })]).sessions[0];
  assert.equal(sessionName(resumed, TIMES, factFor(resumed, handed(old))), "kestrel · 10:00");
});

test("a typed name matching an earlier report for this claim gives way to the row's own name", () => {
  const session_id = "same-name-resume";
  const old = entry("old", { session_id, name: "planner" });
  const next = entry("new", { session_id, name: "reviewer" });
  const other = entry("other", { session_id, harness: "codex", name: "writer" });
  handed(answer([old]));
  handed(answer([next]));
  const typed = [
    { key: "claude/same-name-resume", name: "planner" },
    { key: "codex/same-name-resume", name: "planner" },
  ];
  // A report with two launches of the same session withdraws its fact, but keeps its history.
  const resumed = answer([next, other]);
  const facts = handed(answer([old, next, other]), typed);
  assert.deepEqual(resumed.sessions.map((one) => sessionName(one, TIMES, factFor(one, facts))),
                   ["reviewer", "planner"]);
  const newTitle = handed(resumed, [{ key: typed[0].key, name: "release notes" }]);
  const one = resumed.sessions[0];
  assert.equal(sessionName(one, TIMES, factFor(one, newTitle)), "release notes");
});

test("the running row shows a saved title over a typed name and a reported launch name", () => {
  const old = answer([entry("old", { session_id: "titled-resume", name: "planner" })]);
  const resumed = answer([entry("new", {
    session_id: "titled-resume", name: "reviewer", title: "Review release notes",
  })]).sessions[0];
  for (const typed of [[], [{ key: claimOf(resumed), name: "typed name" }]]) {
    const fact = factFor(resumed, handed(old, typed));
    assert.equal(fact.name, typed[0]?.name ?? "planner");
    assert.equal(rowAttrs(resumed, TIMES, false, fact).name, "Review release notes");
  }
});

const warmUntil = { state: "warm", until: "2026-03-01T10:50:00Z", estimated: false };
const EVERY = [
  entry("r1", { identity: "planner", name: "20261201-1614-moxi-x" }),
  entry("r2", { name: "20261201-1614-hd-draft" }),
  entry("r3", { name: "queue lead", cache: warmUntil, waits: { kind: "agents", count: 2 } }),
  entry("r4", { name: "moxi 16:14", has_recorded_name: false }),
  entry("r5", { name: "moxi 4:14 PM", has_recorded_name: false }),
  entry("r6", { name: "20261201-1614" }),
  entry("r7", { session_id: null }),
  entry("r8", { session_id: "one", identity: "mate" }), entry("r9", { session_id: "one", identity: "other" }),
];

test("the launcher's own rows, items and tool boxes read the same with these facts as without", () => {
  const value = answer(EVERY);
  const got = handed(value);
  const known = readHanded(got);
  for (const one of value.sessions) {
    assert.equal(sessionName(one, TIMES, factFor(one, known)), sessionName(one, TIMES), one.request_id);
    for (const desk of [true, false]) {
      assert.deepEqual(rowAttrs(one, TIMES, desk, factFor(one, known)), rowAttrs(one, TIMES, desk), one.request_id);
    }
  }
  assert.deepEqual(rowReport(value, TIMES, { facts: known }), rowReport(value, TIMES));
  const desk = (from) => deskOf(value, null, null, {
    facts: readToolFacts(from), fresh: {}, now: Date.parse("2026-03-01T10:30:00Z"), times: TIMES, sessions: true,
  });
  assert.deepEqual(desk(got), desk({}));
});

test("an agent's state on Home reads the same with these facts as without", () => {
  const value = answer(EVERY);
  const got = handed(value);
  const agent = { name: "planner", running: 1, folder_missing: false, session: claimOf(value.sessions[0]) };
  assert.equal(stateWord(agent, got), "running");
});
