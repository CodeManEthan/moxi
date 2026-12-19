import assert from "node:assert/strict";
import test from "node:test";

import { noRawTimes, timesFor } from "../../../ui/web/src/times.ts";

import {
  DRAFT_NOT_SENT, factOf, folderName, groupOf, groupsOf, harnessName, isBusy, isWaiting,
  isWatchAlone, LIST_NOT_WHOLE, LIVE_READ_FAILED, liveReason, nameOf, newsOf, NO_ANSWER_IN_TIME, ordered,
  problemsOf, READ_ON_TIMER, rowLines, sinceOf, TROUBLE_LEAD, UNREAD_LEAD,
} from "../src/rows-model.ts";
import { setHarnessNames } from "../src/harness-names.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const TODAY = "2026-11-18";
/** Noon on `TODAY`, UTC: the moment the times are worded against. */
const NOW = Date.parse(`${TODAY}T12:00:00Z`) / 1000;
/** 2026-11-18 at hh:mm UTC, in epoch seconds. */
const at = (hhmm, day = TODAY) => Date.parse(`${day}T${hhmm}:00Z`) / 1000;

const ID = "aaaaaaaa-1111-4111-8111-111111111111";

test("harness names come from the page data", () => {
  assert.equal(harnessName("claude"), "claude");
  setHarnessNames({ claude: "Claude Code", codex: "Codex", opencode: "OpenCode",
                    grok: "Grok Build", copilot: "Copilot CLI" });
  assert.deepEqual(["claude", "codex", "opencode", "grok", "copilot", "unlisted", ""].map(harnessName),
                   ["Claude Code", "Codex", "OpenCode", "Grok Build", "Copilot CLI", "unlisted", "unknown harness"]);
});
const facts = (extra) => ({ session_id: ID, turn_number: 4, turn_open: false, turn_started_at: null,
                            agents: 0, draft: false, stale: false,
                            ready: { source: "startup", session_id: ID, at: at("08:20") },
                            at: at("19:00"), ended_at: null, live_error: null, ...extra });
const session = (extra) => ({ key: "claude-n1", harness: "claude", pid: 4321, session_id: ID,
  cwd: "/work/kestrel-web", started: at("08:20"), capabilities: ["agents", "deliver"],
  endpoint_version: "0.2.4", mod_version: "0.1.0", trouble: null, facts: facts(),
  agents: { entries: [], complete: true }, read_error: null, ended_at: null, has_box: true,
  unread_since: null, typed_name: null, ...extra });
const agent = (extra) => ({ id: "a1", kind: "subagent", state: "running", final: false,
                            description: null, parent_id: null, ...extra });

test("day words each side of midnight, the weekday within six days, and the date past them", () => {
  const started = (hhmm, day) => folderName(session({ started: at(hhmm, day) }), NOW, UTC);
  assert.equal(started("00:01"), "kestrel-web · started today 00:01");
  assert.equal(started("23:59", "2026-11-17"), "kestrel-web · started yesterday 23:59");
  assert.equal(started("00:10", "2026-11-19"), "kestrel-web · started tomorrow 00:10");
  assert.equal(started("09:00", "2026-11-13"), "kestrel-web · started Fri 09:00");
  assert.equal(started("09:00", "2026-11-11"), "kestrel-web · started Nov 11 09:00");
  assert.equal(started("09:00", "2025-11-18"), "kestrel-web · started 2025-11-18 09:00");
  const since = (hhmm, day) => factOf(session({ ended_at: at(hhmm, day), facts: facts({ ready: null }) }), "idle", NOW, UTC);
  assert.equal(since("00:01"), "since 00:01");
  assert.equal(since("23:59", "2026-11-17"), "since yesterday 23:59");
});

test("the day and the time are the formatter's zone and clock, not the process's", () => {
  const kolkata = timesFor({ zone: "Asia/Kolkata", clock: "12-hour" });
  // 19:00 UTC on the 17th is 00:30 on the 18th in Kolkata, the day NOW is there too.
  const late = folderName(session({ started: at("19:00", "2026-11-17") }), NOW, kolkata);
  assert.equal(late, "kestrel-web · started today 12:30 AM");
  assert.equal(folderName(session({ started: at("18:00", "2026-11-17") }), NOW, kolkata),
               "kestrel-web · started yesterday 11:30 PM");
  const fact = factOf(session({ ended_at: at("10:05") }), "idle", NOW, kolkata);
  assert.equal(fact, "since 3:35 PM");
  for (const text of [late, fact]) noRawTimes(text, "12-hour");
});

test("names by folder and start, without started, without cwd, without harness", () => {
  assert.equal(folderName(session(), NOW, UTC), "kestrel-web · started today 08:20");
  assert.equal(folderName(session({ cwd: "/work/kestrel-web/" }), NOW, UTC), "kestrel-web · started today 08:20");
  assert.equal(folderName(session({ started: at("21:10", "2026-11-17") }), NOW, UTC),
               "kestrel-web · started yesterday 21:10");
  assert.equal(folderName(session({ started: at("09:00", "2026-11-14") }), NOW, UTC),
               "kestrel-web · started Sat 09:00");
  assert.equal(folderName(session({ started: at("09:00", "2026-10-30") }), NOW, UTC),
               "kestrel-web · started Oct 30 09:00");
  assert.equal(folderName(session({ started: null }), NOW, UTC), "kestrel-web");
  assert.equal(folderName(session({ cwd: null }), NOW, UTC), "Claude Code session");
  assert.equal(folderName(session({ cwd: null, harness: "codex" }), NOW, UTC), "Codex session");
  assert.equal(folderName(session({ cwd: null, harness: "opencode" }), NOW, UTC), "OpenCode session");
  assert.equal(folderName(session({ cwd: null, harness: "fake" }), NOW, UTC), "fake session");
  assert.equal(folderName(session({ cwd: null, harness: "" }), NOW, UTC), "A session");
  assert.equal(harnessName(""), "unknown harness");
});

test("groups by the rule: a problem first, then idle, then working", () => {
  assert.equal(groupOf(session()), "idle");
  assert.equal(groupOf(session({ facts: facts({ turn_open: true }) })), "working");
  assert.equal(groupOf(session({ trouble: "the runner is old" })), "problem");
  assert.equal(groupOf(session({ read_error: "its turn could not be read, so what shows may be old",
                                 unread_since: at("19:09") })), "problem");
  assert.equal(groupOf(session({ facts: facts({ turn_open: true, agents: null }) })), "problem");
  assert.equal(groupOf(session({ facts: null, read_error: "its turn could not be read, so what shows may be old",
                                 unread_since: at("19:09") })), "problem");
  assert.equal(groupOf(session({ facts: null })), null);
});

test("a watch that is down while the reads answer is not a problem", () => {
  const late = session({ read_error: "Moxi can't watch it, so what shows is read every 30 s and may be up to 30 s old" });
  assert.equal(isWatchAlone(late), true);
  assert.deepEqual(problemsOf(late), []);
  assert.equal(groupOf(late), "idle");
  assert.equal(isWatchAlone(session()), false);
  // Before its first read it waits like any other.
  assert.equal(isWaiting({ ...late, facts: null }), true);
  // The watch and a read: unread_since is set, so it is a problem.
  const both = session({ read_error: "Moxi can't watch it or read its turn, and tries again", unread_since: at("19:09") });
  assert.equal(groupOf(both), "problem");
  assert.deepEqual(problemsOf(both), [{ lead: UNREAD_LEAD, reason: "Moxi can't watch it or read its turn, and tries again" }]);
});

test("a session with no facts and no error waits and is left out of every group", () => {
  assert.equal(isWaiting(session({ facts: null })), true);
  assert.equal(isWaiting(session({ facts: null, trouble: "x" })), false);
  assert.equal(isWaiting(session()), false);
  assert.deepEqual(groupsOf([session({ facts: null })]), []);
});

test("each problem case, and a row with two", () => {
  assert.deepEqual(problemsOf(session({ trouble: "the runner is old" })),
                   [{ lead: TROUBLE_LEAD, reason: "the runner is old" }]);
  assert.deepEqual(problemsOf(session({ read_error: "its agents could not be read, so what shows may be old",
                                        unread_since: 1 })),
                   [{ lead: UNREAD_LEAD, reason: "its agents could not be read, so what shows may be old" }]);
  assert.deepEqual(problemsOf(session({ facts: facts({ agents: null }), unread_since: 1 })),
                   [{ lead: UNREAD_LEAD, reason: LIST_NOT_WHOLE }]);
  assert.deepEqual(problemsOf(session({ trouble: "t", facts: facts({ agents: null }), unread_since: 1 })),
                   [{ lead: TROUBLE_LEAD, reason: "t" }, { lead: UNREAD_LEAD, reason: LIST_NOT_WHOLE }]);
  // A failed read gives the reason the page server sends for it.
  assert.deepEqual(problemsOf(session({ read_error: "the session did not answer in time", unread_since: 1 })),
                   [{ lead: UNREAD_LEAD, reason: "the session did not answer in time" }]);
});

test("the live part that did not read says why: no answer in time, a read that failed, a list not whole", () => {
  assert.equal(NO_ANSWER_IN_TIME, "the session did not answer in time");
  // `failed` covers a line to the session that closed, an error answer and one that could
  // not be read: the sentence holds for each.
  assert.equal(LIVE_READ_FAILED, "the session gave no answer Moxi could use");
  assert.equal(liveReason("timeout"), NO_ANSWER_IN_TIME);
  assert.equal(liveReason("failed"), LIVE_READ_FAILED);
  assert.equal(liveReason(null), LIST_NOT_WHOLE);
  assert.equal(liveReason("something new"), LIST_NOT_WHOLE);
  const late = session({ facts: facts({ agents: null, draft: null, live_error: "timeout" }), unread_since: 1 });
  assert.deepEqual(problemsOf(late), [{ lead: UNREAD_LEAD, reason: NO_ANSWER_IN_TIME }]);
  const lines = rowLines(late, "problem", NOW, UTC);
  assert.deepEqual([lines.lead, lines.rest], [UNREAD_LEAD, "the session did not answer in time"]);
  const failed = session({ facts: facts({ agents: null, draft: null, live_error: "failed" }), unread_since: 1 });
  assert.deepEqual(problemsOf(failed), [{ lead: UNREAD_LEAD, reason: LIVE_READ_FAILED }]);
});

test("the name: typed in the harness first, then the launch's, then the folder and start", () => {
  const launch = { name: "planner-Nov-08-2026 12:45", where: "slot 3 · atlas-api" };
  assert.equal(nameOf(session({ typed_name: "orders-skeleton" }), NOW, UTC, launch), "orders-skeleton");
  assert.equal(nameOf(session({ typed_name: "orders-skeleton" }), NOW, UTC), "orders-skeleton");
  assert.equal(nameOf(session(), NOW, UTC, launch), "planner-Nov-08-2026 12:45");
  assert.equal(nameOf(session(), NOW, UTC), "kestrel-web · started today 08:20");
  assert.equal(nameOf(session({ typed_name: "" }), NOW, UTC), "kestrel-web · started today 08:20");
  const lines = rowLines(session({ typed_name: "orders-skeleton" }), "idle", NOW, UTC, launch);
  assert.deepEqual([lines.name, lines.where], ["orders-skeleton", "slot 3 · atlas-api"]);
});

test("since for working, idle with ended_at, turn 0 with a ready of this id or another, and neither", () => {
  assert.equal(sinceOf(session({ facts: facts({ turn_open: true, turn_started_at: at("18:52") }) })), at("18:52"));
  // An open turn held for its tie has no start yet.
  assert.equal(sinceOf(session({ facts: facts({ turn_open: true, turn_started_at: null }) })), null);
  assert.equal(sinceOf(session({ ended_at: at("17:35") })), at("17:35"));
  // The later of the turn's end and a ready of this id.
  const cleared = facts({ ready: { source: "clear", session_id: ID, at: at("17:40") } });
  assert.equal(sinceOf(session({ ended_at: at("17:35"), facts: cleared })), at("17:40"));
  // A ready of another id is no part of it.
  const other = facts({ ready: { source: "clear", session_id: "other", at: at("17:40") } });
  assert.equal(sinceOf(session({ ended_at: at("17:35"), facts: other })), at("17:35"));
  assert.equal(sinceOf(session({ facts: facts({ turn_number: 0 }) })), at("08:20"));
  assert.equal(sinceOf(session({ facts: facts({ turn_number: 0, ready: { source: "startup", session_id: "other", at: at("08:20") } }) })), null);
  assert.equal(sinceOf(session({ facts: facts({ turn_number: 0, ready: { source: "startup", session_id: null, at: at("08:20") } }) })), null);
  assert.equal(sinceOf(session({ facts: facts({ turn_number: 0, session_id: null, ready: { source: "startup", session_id: null, at: at("08:20") } }) })), null);
  assert.equal(sinceOf(session({ facts: facts({ turn_number: 0, ready: null }) })), null);
  assert.equal(sinceOf(session()), null);
  assert.equal(sinceOf(session({ facts: null })), null);
});

test("order: since-time newest first, then started newest first, then key", () => {
  const a = session({ key: "a", ended_at: at("17:00") });
  const b = session({ key: "b", ended_at: at("18:00") });
  const c = session({ key: "c", started: at("09:00") });
  const d = session({ key: "d", started: at("10:00") });
  const e = session({ key: "e", started: null });
  const f = session({ key: "f", started: at("10:00") });
  assert.deepEqual(ordered([e, c, f, a, d, b]).map((s) => s.key), ["b", "a", "d", "f", "c", "e"]);
});

test("groups carry their labels, come problem, waiting, idle, working, and leave out a group with no row", () => {
  const views = groupsOf([
    session({ key: "w", facts: facts({ turn_open: true }) }),
    session({ key: "p1", trouble: "t" }),
    session({ key: "p2", facts: facts({ agents: null }), unread_since: 1 }),
    session({ key: "wait", facts: null }),
  ]);
  assert.deepEqual(views.map((v) => [v.group, v.label, v.sessions.map((s) => s.key)]),
                   [["problem", "2 problems", ["p1", "p2"]], ["working", "1 working", ["w"]]]);
  const all = groupsOf([
    session({ key: "w", facts: facts({ turn_open: true }) }),
    session({ key: "i" }),
    session({ key: "p", trouble: "t" }),
    session({ key: "q", facts: facts({ interactions: 1 }) }),
  ]);
  assert.deepEqual(all.map((v) => [v.group, v.label, v.sessions.map((s) => s.key)]),
                   [["problem", "1 problem", ["p"]], ["waiting", "1 waiting", ["q"]],
                    ["idle", "1 idle", ["i"]], ["working", "1 working", ["w"]]]);
  const waiting = groupsOf([
    session({ key: "w", facts: facts({ turn_open: true }) }),
    session({ key: "q", facts: facts({ interactions: 1 }) }),
  ]);
  assert.deepEqual(waiting.map((v) => [v.group, v.label, v.sessions.map((s) => s.key)]),
                   [["waiting", "1 waiting", ["q"]], ["working", "1 working", ["w"]]]);
  assert.equal(groupsOf([session({ trouble: "t" })])[0].label, "1 problem");
  assert.equal(groupsOf([session(), session({ key: "k2" })])[0].label, "2 idle");
});

test("the fact: since on an idle or working row, the state on a problem row", () => {
  assert.equal(factOf(session({ ended_at: at("17:35") }), "idle", NOW, UTC), "since 17:35");
  assert.equal(factOf(session(), "idle", NOW, UTC), null);
  assert.equal(factOf(session({ ended_at: at("23:10", "2026-11-17"), facts: facts({ ready: null }) }), "idle", NOW, UTC), "since yesterday 23:10");
  const trouble = { trouble: "t" };
  assert.equal(factOf(session({ ...trouble, ended_at: at("17:35") }), "problem", NOW, UTC), "idle since 17:35");
  assert.equal(factOf(session({ ...trouble, facts: facts({ turn_open: true, turn_started_at: at("18:52") }) }),
                      "problem", NOW, UTC), "working since 18:52");
  assert.equal(factOf(session(trouble), "problem", NOW, UTC), "idle");
  assert.equal(factOf(session({ ...trouble, facts: facts({ turn_open: true }) }), "problem", NOW, UTC), "working");
  assert.equal(factOf(session({ ...trouble, facts: null }), "problem", NOW, UTC), null);
});

test("busy is turns' rule: final not true, and a state still going", () => {
  assert.equal(isBusy(agent()), true);
  assert.equal(isBusy(agent({ final: null })), true);
  assert.equal(isBusy(agent({ state: "waiting" })), true);
  assert.equal(isBusy(agent({ state: "pending" })), true);
  assert.equal(isBusy(agent({ final: true })), false);
  assert.equal(isBusy(agent({ state: "completed" })), false);
});

test("each news phrase, one entry's description, and the busy count without a list", () => {
  const list = (entries) => session({ agents: { entries, complete: true } });
  assert.deepEqual(newsOf(list([agent({ description: "Check the plan" })])),
                   [{ text: "1 subagent busy", description: "Check the plan" }]);
  assert.deepEqual(newsOf(list([agent({ id: "1" }), agent({ id: "2", final: null, description: "x" })])),
                   [{ text: "2 subagents busy", description: null }]);
  assert.deepEqual(newsOf(list([
    agent({ id: "s", kind: "shell", description: "npm test" }),
    agent({ id: "t", kind: "teammate" }), agent({ id: "u", kind: "teammate" }),
    agent({ id: "d", final: true }),
  ])), [{ text: "2 teammates busy", description: null }, { text: "1 shell running", description: "npm test" }]);
  assert.deepEqual(newsOf(list([agent({ kind: "shell", id: "1" }), agent({ kind: "shell", id: "2" })])),
                   [{ text: "2 shells running", description: null }]);
  // No list: the count stands in, only above 0.
  assert.deepEqual(newsOf(session({ agents: null, facts: facts({ agents: 3 }) })),
                   [{ text: "3 agents busy", description: null }]);
  assert.deepEqual(newsOf(session({ agents: null, facts: facts({ agents: 0 }) })), []);
  assert.deepEqual(newsOf(session({ agents: null, facts: facts({ agents: null }) })), []);
});

test("the draft cases on the wire: `draft not sent` for a draft read, nothing for an empty box or one not read", () => {
  const cases = [
    ["a draft", facts({ draft: true }), true],
    ["a box that throws", facts({ draft: null }), false],
    ["agents_fail with the box empty", facts({ draft: false, agents: null }), false],
    ["agents_fail with a draft", facts({ draft: true, agents: null }), true],
    ["live_fails", facts({ draft: null, agents: null, live_error: "failed" }), false],
    ["late", facts({ draft: null, agents: null, live_error: "timeout" }), false],
  ];
  for (const [name, read, shown] of cases) {
    const words = newsOf(session({ facts: read })).map((n) => n.text);
    assert.deepEqual(words, shown ? [DRAFT_NOT_SENT] : [], name);
    const all = JSON.stringify(rowLines(session({ facts: read }), groupOf(session({ facts: read })), NOW, UTC));
    assert.doesNotMatch(all, /box|not known|may hold/, name);
  }
  assert.equal(DRAFT_NOT_SENT, "draft not sent");
  // A harness whose box turns doesn't read says nothing of a draft.
  assert.deepEqual(newsOf(session({ has_box: false, facts: facts({ draft: true }) })), []);
});

test("line two and three on a problem row: lead heavy, reason in the text colour, the rest after", () => {
  const two = session({ trouble: "the runner is old", facts: facts({ agents: null }), unread_since: 1,
                        agents: { entries: [agent({ description: "Review" })], complete: false },
                        ended_at: at("17:35") });
  const lines = rowLines(two, "problem", NOW, UTC);
  assert.equal(lines.name, "kestrel-web · started today 08:20");
  assert.equal(lines.fact, "idle since 17:35");
  assert.equal(lines.lead, TROUBLE_LEAD);
  assert.equal(lines.leadHeavy, true);
  assert.equal(lines.rest, "the runner is old");
  assert.equal(lines.restStrong, true);
  assert.equal(lines.tail, null);
  assert.equal(lines.note, `${UNREAD_LEAD} · ${LIST_NOT_WHOLE} · 1 subagent busy · Review`);
  const one = rowLines(session({ trouble: "t" }), "problem", NOW, UTC);
  assert.equal(one.note, null);
});

test("line two on another row: the first phrase leads, its description is the rest, the others the tail", () => {
  const busy = session({ facts: facts({ turn_open: true, turn_started_at: at("18:52"), draft: true }),
                         agents: { entries: [agent({ description: "Check the plan" }),
                                             agent({ id: "s", kind: "shell", description: "npm test" })],
                                   complete: true } });
  const lines = rowLines(busy, "working", NOW, UTC);
  assert.equal(lines.fact, "since 18:52");
  assert.equal(lines.lead, "1 subagent busy");
  assert.equal(lines.leadHeavy, false);
  assert.equal(lines.rest, "Check the plan");
  assert.equal(lines.restStrong, false);
  assert.equal(lines.tail, "1 shell running · npm test · draft not sent");
  assert.equal(lines.note, null);
  const quiet = rowLines(session(), "idle", NOW, UTC);
  assert.deepEqual([quiet.lead, quiet.rest, quiet.tail, quiet.note], [null, null, null, null]);
});

test("a row whose watch alone is down keeps its lines and says on line three it is read every 30 s", () => {
  const late = { read_error: "Moxi can't watch it, so what shows is read every 30 s and may be up to 30 s old" };
  assert.equal(READ_ON_TIMER, "read every 30 s");
  const idle = rowLines(session(late), "idle", NOW, UTC);
  assert.deepEqual([idle.lead, idle.tail, idle.note], [null, null, "read every 30 s"]);
  const busy = session({ ...late, facts: facts({ turn_open: true, turn_started_at: at("18:52") }),
                         agents: { entries: [agent({ description: "Check the plan" })], complete: true } });
  assert.equal(groupOf(busy), "working");
  const working = rowLines(busy, "working", NOW, UTC);
  assert.deepEqual([working.fact, working.lead, working.rest, working.note],
                   ["since 18:52", "1 subagent busy", "Check the plan", "read every 30 s"]);
  // On a problem row it comes after the problems and the news.
  const trouble = rowLines(session({ ...late, trouble: "t" }), "problem", NOW, UTC);
  assert.equal(trouble.note, "read every 30 s");
  // A watch down with a read: a problem, and no timer line.
  const both = session({ read_error: "Moxi can't watch it or read its turn, and tries again", unread_since: at("19:09") });
  assert.equal(rowLines(both, "problem", NOW, UTC).note, null);
});

test("a launch's name and where take the folder's place", () => {
  const lines = rowLines(session(), "idle", NOW, UTC, { name: "planner-Nov-08-2026 12:45", where: "slot 3 · atlas-api" });
  assert.equal(lines.name, "planner-Nov-08-2026 12:45");
  assert.equal(lines.where, "slot 3 · atlas-api");
  assert.equal(rowLines(session(), "idle", NOW, UTC).where, null);
});
