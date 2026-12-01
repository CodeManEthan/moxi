import assert from "node:assert/strict";
import test from "node:test";

import { noRawTimes, timesFor } from "../../../ui/web/src/times.ts";

import {
  busyOf, cacheOf, coldCost, coldOf, dollars, headOf, heldWords, launchesOf, launchOf, liveOf, nameOf, nameOfPath, nowWords, parseSenders,
  parseSpans, parseUsage, questionsWords, risen, rosteredOf, sendersPath, turnMark, usagePath, usageWords, workingWords,
} from "../src/thread.ts";

/** The shared formatter in UTC with a 24-hour clock, so the words are the same in any zone. */
const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const at = (text) => Date.parse(`${text.replace(" ", "T")}:00Z`) / 1000;
const TODAY = "2026-11-08";
const ID = "0190b000-0000-7000-8000-000000000001";

const answer = (over = {}) => ({
  shape: 1, harness: "claude", session: ID, path: "/root/one.jsonl", changed: at("2026-11-08 08:55"), size: 100,
  subagents: [], folder: "/home/alice/code/atlas", started: at("2026-11-08 07:40"), by_program: false, name: null,
  model: "model-1", activity: null, prompt: null, recent: false, more: 0, reply: null, resume: null, today: TODAY,
  home: "/home/alice", prompts: 3, start_hooks: [], ...over,
});
const launch = (over = {}) => ({
  request_id: "r1", harness: "claude", session_id: ID, name: "builder-1", identity: null,
  where: { target: "slot", slot: "2", project_key: "atlas", folder: "/home/alice/code/atlas" },
  started_at: "2026-11-08T07:40:00Z", model: "model-2", effort: "high", cache: null, waits: null, covered: false,
  coverable: null, activity: null, ...over,
});
const FALLBACK = { name: "fix-tooltips", where: "atlas" };

test("the name read asks comms for the session's spans", () => {
  assert.equal(nameOfPath("a b"), "api/name-of?session=a+b");
});

test("spans read newest first, and an answer that is not one gives none", () => {
  const spans = parseSpans({ state: "up", detail: null, spans: [
    { qualified: "atlas-lead@atlas", from: 100, until: 200 },
    { qualified: "builder-1@atlas", from: 300, until: null },
  ] });
  assert.deepEqual(spans.map((span) => span.qualified), ["builder-1@atlas", "atlas-lead@atlas"]);
  assert.equal(parseSpans({ state: "error", detail: "down", spans: [] }), null);
  assert.equal(parseSpans({ state: "up", spans: [{ qualified: "", from: 1, until: null }] }), null);
  assert.equal(parseSpans({ state: "up", spans: [{ qualified: "a", from: "x", until: null }] }), null);
  assert.deepEqual(parseSpans({ state: "up", spans: [] }), []);
});

test("the name is the newest span's, bound while that span is open", () => {
  assert.deepEqual(nameOf([{ qualified: "b", from: 3, until: null }, { qualified: "a", from: 1, until: 2 }]),
                   { name: "b", bound: true });
  assert.deepEqual(nameOf([{ qualified: "a", from: 1, until: 2 }]), { name: "a", bound: false });
  assert.equal(nameOf([]), null);
  assert.equal(nameOf(null), null);
});

test("the head's start is in the shown zone and clock", () => {
  const kolkata = timesFor({ zone: "Asia/Kolkata", clock: "12-hour" });
  const { session } = headOf({ answer: answer(), spans: [], launch: null, usage: null }, FALLBACK, kolkata);
  assert.equal(session, "claude · model-1 · started today 1:10 PM · 3 prompts");
  noRawTimes(session, "12-hour");
});

test("a session comms never bound heads with the list's name and where", () => {
  const head = headOf({ answer: answer(), spans: [], launch: null, usage: null }, FALLBACK, UTC);
  assert.equal(head.name, "fix-tooltips");
  assert.equal(head.where, "atlas");
  assert.equal(head.bound, null);
  assert.equal(head.session, "claude · model-1 · started today 07:40 · 3 prompts");
  assert.equal(head.usage, null);
});

test("the Session line counts the prompts a person typed, and leaves the count out where there is none", () => {
  const line = (prompts) => headOf({ answer: answer({ prompts }), spans: [], launch: null, usage: null }, FALLBACK, UTC).session;
  assert.equal(line(1), "claude · model-1 · started today 07:40 · 1 prompt");
  assert.equal(line(0), "claude · model-1 · started today 07:40 · 0 prompts");
  assert.equal(line(1200), "claude · model-1 · started today 07:40 · 1,200 prompts");
  assert.equal(line(null), "claude · model-1 · started today 07:40");
  assert.equal(line(undefined), "claude · model-1 · started today 07:40");
});

test("a bound session heads with comms' name, and a launch's where, model and effort", () => {
  const head = headOf({ answer: answer(), spans: [{ qualified: "builder-1@atlas", from: 1, until: null }],
                        launch: launch(), usage: { cost: 4.125, tokens: 61200, window: 200000 } }, FALLBACK, UTC);
  assert.equal(head.name, "builder-1@atlas");
  assert.deepEqual(head.bound, { now: true });
  assert.equal(head.where, "slot 2 · atlas");
  assert.equal(head.session, "claude · model-2 · effort high · started today 07:40 · 3 prompts");
  assert.equal(head.usage, "$4.13 · context 61,200 of 200,000 tokens");
});

test("a name held once, with no launch, is placed by the folder", () => {
  const head = headOf({ answer: answer({ model: null, started: null }), spans: [{ qualified: "a", from: 1, until: 2 }],
                        launch: null, usage: null }, FALLBACK, UTC);
  assert.deepEqual(head.bound, { now: false });
  assert.equal(head.where, "atlas");
  assert.equal(head.session, "claude · 3 prompts");
});

test("a named session is placed by the project that holds its folder, else by the folder", () => {
  const spans = [{ qualified: "builder-1@atlas", from: 1, until: null }];
  const where = (over, held = null) => headOf({ answer: answer(over), spans, launch: held, usage: null }, FALLBACK, UTC).where;
  assert.equal(where({ project: "kestrel" }), "kestrel");
  assert.equal(where({ project: null }), "atlas");
  assert.equal(where({ project: "" }), "atlas");
  assert.equal(where({ project: "kestrel", folder: null }), "kestrel");
  assert.equal(where({ project: null, folder: null }), null);
  // A running launch's where comes first.
  assert.equal(where({ project: "kestrel" }, launch()), "slot 2 · atlas");
});

test("usage's words leave out what usage does not say", () => {
  assert.equal(usageWords({ cost: null, tokens: 10, window: null }), "context 10 tokens");
  assert.equal(usageWords({ cost: 0.001, tokens: null, window: null }), "<$0.01");
  assert.equal(usageWords({ cost: null, tokens: null, window: null }), null);
  assert.equal(dollars(0), "$0.00");
  assert.equal(usagePath("claude", "x"), "api/session?session=x&harness=claude");
  assert.deepEqual(parseUsage({ total: { cost: 1.5 }, context: { tokens: 5, window: 10 } }),
                   { cost: 1.5, tokens: 5, window: 10, resume: null });
  assert.deepEqual(parseUsage({ total: { requests: 0, cost: 0 }, context: null }),
                   { cost: null, tokens: null, window: null, resume: null });
  assert.deepEqual(parseUsage({ total: { cost: null }, context: null }), { cost: null, tokens: null, window: null, resume: null });
  assert.deepEqual(parseUsage({ total: { cost: 1 }, context: { tokens: 5, window: 10, resume: {
    dollars: 3.25, write: "1h", model: "model-2", reason: null } } }).resume, { dollars: 3.25, write: "1h", model: "model-2" });
  assert.deepEqual(parseUsage({ total: { cost: 1 }, context: { tokens: 5, window: 10, resume: {
    dollars: null, write: "5m", model: null, reason: "the model table does not know x" } } }).resume,
                   { dollars: null, write: "5m", model: null });
  assert.equal(parseUsage({ rows: [] }), null);
});

test("launches carry launcher's model and effort, and a failed read gives none", () => {
  const data = { state: "up", detail: null, count: 1, sessions: [launch()] };
  const [one] = launchesOf({ status: 200, data });
  assert.equal(one.model, "model-2");
  assert.equal(one.effort, "high");
  const [bare] = launchesOf({ status: 200, data: { ...data, sessions: [launch({ model: null, effort: "" })] } });
  assert.equal(bare.model, null);
  assert.equal(bare.effort, null);
  assert.equal(launchesOf({ status: 500, data: null }), null);
  assert.equal(launchesOf({ status: 404, data: null }), null);
});

test("the launch holding a session is found by harness and id", () => {
  assert.equal(launchOf([launch()], "claude", ID).name, "builder-1");
  assert.equal(launchOf([launch()], "codex", ID), null);
  assert.equal(launchOf(null, "claude", ID), null);
});

test("the cache line is launcher's fact, else cache's clock", () => {
  const when = (t) => UTC.clock(t);
  const warm = launch({ cache: { state: "warm", until: "2026-11-08T09:00:00Z", estimated: false } });
  assert.equal(cacheOf(warm, null, at("2026-11-08 08:00"), when).value, "warm until 09:00");
  const clock = { harness: "claude", session: ID, kind: "warm", last_request: at("2026-11-08 08:00"), ttl: 300,
                  warn_before: 60, seen_at: at("2026-11-08 08:00"), stale_after: 3600, code: null };
  assert.equal(cacheOf(null, clock, at("2026-11-08 08:01"), when).value, "warm until 08:05");
  assert.equal(cacheOf(launch(), clock, at("2026-11-08 08:06"), when).value, "cold since 08:05");
  assert.equal(cacheOf(null, null, 0, when), null);
});

test("the cold cost is usage's figure, only while launcher's fact or cache's clock says cold", () => {
  const clock = { harness: "claude", session: ID, kind: "warm", last_request: at("2026-11-08 08:00"), ttl: 300,
                  warn_before: 60, seen_at: at("2026-11-08 08:00"), stale_after: 3600, code: null };
  assert.equal(coldOf(null, clock, at("2026-11-08 08:04")), false);
  assert.equal(coldOf(null, clock, at("2026-11-08 08:05")), true);
  assert.equal(coldOf(null, { ...clock, kind: "unknown" }, at("2026-11-08 09:00")), null);
  assert.equal(coldOf(null, null, 0), null);
  // Launcher's fact wins over cache's clock, as on the Cache line.
  const cold = launch({ cache: { state: "cold", until: "2026-11-08T08:05:00Z", estimated: false } });
  const warm = launch({ cache: { state: "warm", until: "2026-11-08T09:00:00Z", estimated: false } });
  assert.equal(coldOf(cold, clock, at("2026-11-08 08:01")), true);
  assert.equal(coldOf(warm, clock, at("2026-11-08 08:06")), false);
  assert.equal(coldOf(launch(), clock, at("2026-11-08 08:06")), true);

  const usage = (resume) => ({ cost: 1, tokens: 400000, window: 1000000, resume });
  assert.deepEqual(coldCost(true, usage({ dollars: 3.254, write: "1h", model: "model-2" })), {
    text: "cold, about $3.25 to resume",
    title: "The context written again at the 1-hour cache-write price of model-2",
  });
  assert.deepEqual(coldCost(true, usage({ dollars: 0.001, write: "5m", model: null })), {
    text: "cold, about <$0.01 to resume", title: "The context written again at the 5-minute cache-write price",
  });
  assert.equal(coldCost(true, usage({ dollars: 2, write: null, model: "model-2" })).title, null);
  // Warm, or nothing saying cold: no cost.
  assert.equal(coldCost(false, usage({ dollars: 3, write: "1h", model: null })), null);
  assert.equal(coldCost(null, usage({ dollars: 3, write: "1h", model: null })), null);
  // usage sent no figure, could not price it, or was not read: left out.
  assert.equal(coldCost(true, usage(null)), null);
  assert.equal(coldCost(true, usage({ dollars: null, write: "1h", model: "x" })), null);
  assert.equal(coldCost(true, null), null);
});

const live = (over = {}, facts = {}) => ({
  key: "k1", harness: "claude", session_id: ID, capabilities: ["agents"], trouble: null,
  facts: { session_id: ID, turn_number: 2, turn_open: true, turn_started_at: at("2026-11-08 14:29"), agents: 1, draft: null,
           ready: null, live_error: null, ...facts },
  agents: { entries: [{ id: "a1", kind: "subagent", state: "running", final: null, description: "Read the logs" },
                      { id: "a2", kind: "shell", state: "done", final: true, description: null }], complete: true },
  read_error: null, ended_at: null, has_box: false, unread_since: null, ...over,
});

test("Now says turns' turn, then the open questions, which never block it", () => {
  const session = live();
  assert.equal(liveOf({ sessions: [session] }, ID), session);
  assert.equal(liveOf({ sessions: [session, live({ key: "k2" })] }, ID), null);
  assert.equal(liveOf(null, ID), null);
  assert.equal(nowWords(session, 0, UTC.clock), "working on turn 2 since 14:29");
  assert.equal(nowWords(session, 1, UTC.clock), "working on turn 2 since 14:29 · 1 question open, not blocking");
  assert.equal(nowWords(null, 2, UTC.clock), "2 questions open, not blocking");
  assert.equal(nowWords(null, 0, UTC.clock), null);
  assert.equal(nowWords(live({ ended_at: at("2026-11-08 14:31") }, { turn_open: false, turn_started_at: null }), 0, UTC.clock),
               "idle since 14:31 · turn 2");
  assert.equal(questionsWords(0), null);
});

test("a turn's start and end change its mark, and the foot says the session is working while a turn is open", () => {
  assert.equal(turnMark(live()), "2:open");
  assert.equal(turnMark(live({}, { turn_open: false })), "2:idle");
  assert.equal(turnMark(live({ facts: null })), null);
  assert.equal(turnMark(null), null);
  assert.equal(workingWords(live(), "builder-1@atlas"), "builder-1@atlas is working…");
  assert.equal(workingWords(live({}, { turn_open: false }), "builder-1@atlas"), null);
  assert.equal(workingWords(null, "builder-1@atlas"), null);
});

test("the dock's Background strip holds the agents turns says are busy", () => {
  assert.deepEqual(busyOf(live()), [{ id: "a1", kind: "subagent", what: "Read the logs", state: "running" }]);
  assert.deepEqual(busyOf(live({ agents: null })), []);
  assert.deepEqual(busyOf(null), []);
});

test("Mail from reads comms' senders for the span in whole seconds, and a sender's rising count is seen", () => {
  assert.equal(sendersPath({ qualified: "b@atlas", from: 100.7, until: null }), "api/senders?name=b%40atlas&since=100");
  assert.equal(sendersPath({ qualified: "b", from: 100.2, until: 200.2 }), "api/senders?name=b&since=100&until=201");
  const before = parseSenders({ state: "up", senders: [{ qualified: "lead", count: 2, at: 5 }], sent: 1 });
  assert.deepEqual(before, { senders: [{ qualified: "lead", count: 2, at: 5 }], sent: 1 });
  const after = parseSenders({ state: "up", senders: [{ qualified: "lead", count: 3, at: 9 }, { qualified: "ops", count: 1, at: 8 },
                                                      { qualified: "same", count: 1, at: 1 }], sent: 1 });
  assert.deepEqual(risen(before, after), ["lead", "ops", "same"]);
  assert.deepEqual(risen(after, after), []);
  assert.deepEqual(risen(null, after), []);
  assert.equal(parseSenders({ state: "error", senders: [], sent: 0 }), null);
  assert.equal(parseSenders({ state: "up", senders: [{ qualified: "lead" }], sent: 0 }), null);
});

test("the mail held for the name is comms' waiting count, and the name's live row says which session holds it", () => {
  const roster = { state: "up", rows: [{ qualified: "b@atlas", live: true, session_id: ID }, { qualified: "c", live: true, session_id: "x" }],
                   waiting: [{ qualified: "b@atlas", count: 2, since: 1 }] };
  assert.deepEqual(rosteredOf(roster, "b@atlas"), { session: ID, waiting: 2 });
  assert.equal(heldWords(rosteredOf(roster, "b@atlas")), "2 held");
  assert.deepEqual(rosteredOf(roster, "gone"), { session: null, waiting: 0 });
  assert.equal(heldWords(rosteredOf(roster, "gone")), null);
  assert.equal(rosteredOf({ state: "offline", rows: [], waiting: [] }, "b@atlas"), null);
  assert.equal(heldWords(null), null);
});
