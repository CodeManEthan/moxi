import assert from "node:assert/strict";
import test from "node:test";

import {
  ago, aloneOn, contextOf, deskOf, EXCERPT_CHARS, EXCERPT_NARROW_CHARS, excerpt, footOf, isNew, jobFigures, jobLines,
  jobsLine, JOBS_SHOWN, limitOf, NEW_MS, orderedLines, readFacts, readNew, sessionFacts, sessionLine, shortLabel,
  splitJobs, startingLaunches, stateOf, stepWords, timeOf, toolsReport, workOf,
} from "../src/tools-model.ts";
import { parseLaunches } from "../src/feed.ts";
import { parseQueueData } from "../src/queue-model.ts";
import { parseRunning } from "../src/running-model.ts";

import { timesFor } from "../../../ui/web/src/times.ts";

// Every time here is in UTC on the 24-hour clock, so each test holds at any local time.
const TIMES = timesFor({ zone: "UTC", clock: "24-hour" });
const NOW = Date.parse("2026-12-24T16:00:00Z");
const before = (ms) => new Date(NOW - ms).toISOString();
const MIN = 60_000;
const HOUR = 60 * MIN;
const SID = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f";

/** One entry as `/api/running` sends it, with nothing joined unless `more` says. */
const entry = (request, more = {}) => ({
  request_id: request, harness: "claude", harness_name: "Claude Code", session_id: `${SID}-${request}`,
  name: `${request}-name`, has_recorded_name: false, identity: null, title: null,
  where: { target: "slot", slot: "3", project_key: "kestrel", folder: "kestrel" },
  started_at: before(HOUR), model: "opus", effort: null, cache: null, waits: null, covered: false, activity: null,
  round_step: null, warn_at: null, ...more,
});
const INSTALLED = [{ harness: "claude", harness_name: "Claude Code" }, { harness: "codex", harness_name: "Codex" },
                   { harness: "grok", harness_name: "Grok" }];
const running = (sessions, installed = INSTALLED) =>
  parseRunning({ state: "up", detail: null, count: sessions.length, sessions, installed_harnesses: installed });
const one = (more = {}) => running([entry("r1", more)]).sessions[0];

/** One job as `/api/queue` sends it. */
let seq = 400;
const job = (more = {}) => {
  seq += 1;
  return { seq, job_id: `j${seq}`, group: "waiting", state: "queued", reason: null, work: "build", harness: "any",
           harnesses: ["claude"], cwd: "/work/kestrel", created_at: before(HOUR), updated_at: before(HOUR), ...more };
};
const queue = (jobs) => parseQueueData({ state: "up", detail: null, entries: [], walked: 0, jobs });

/** One launch row as `/api/launches` sends it. */
const launch = (request, more = {}) => ({
  request_id: request, created_at: before(MIN), updated_at: before(MIN), actor: "operator", harness: "claude",
  harness_name: "Claude Code", target: "slot", state: "spawning", reason: null, posture: "operator", stale: false,
  preset_kind: null, preset_name: null, slot: "3", cwd: "/work/kestrel-web", project_key: null, identity: "web-lead",
  scope: null, session_id: null, relaunch_of: null, resume_of: null, name: "web-lead", model: null, effort: null,
  run: "-", ...more,
});
const launches = (rows) => parseLaunches({ state: "up", detail: null, launches: rows });

const context = (more = {}) => ({ facts: {}, fresh: {}, now: NOW, times: TIMES, sessions: true, ...more });
const meter = (label, value, more = {}) => ({ label, value, max: 100, unit: "%", ...more });

// --- facts ---------------------------------------------------------------------------------

test("the facts Home hands are read by key, a field of the wrong type as absent", () => {
  const read = readFacts({
    [`claude/${SID}`]: { name: "bill run", mark: "busy", words: 3, figures: [{ label: "context", value: 5, max: 10 }, { label: "" }],
                         work: { text: "billing", href: 4 }, since: "not a time" },
    claude: { figures: [{ label: "Claude 5-hour", value: 18, max: 100 }], notes: [{ title: "Claude weekly", words: "limit near" }] },
    broken: "x",
  });
  assert.deepEqual(read[`claude/${SID}`], { name: "bill run", figures: [{ label: "context", value: 5, max: 10, tick: null,
                                                                          harness: null, harness_label: null }],
                                             work: { text: "billing", href: null } });
  assert.deepEqual(read.claude.notes, [{ key: "Claude weekly", title: "Claude weekly", words: "limit near", detail: null }]);
  assert.equal("broken" in read, false);
  assert.deepEqual(Object.keys(readFacts(null)), []);
});

test("a session's facts are its claim's first, the name's filling what the claim lacks, the name's words winning", () => {
  const facts = readFacts({
    [`claude/${SID}-r1`]: { mark: "working", words: "working", name: "billing" },
    "@lead": { words: "waiting on you", name: "other", since: before(MIN) },
  });
  const known = sessionFacts(one({ identity: "lead" }), facts);
  assert.equal(known.joined.name, "billing");
  assert.equal(known.joined.since, before(MIN));
  assert.equal(known.joined.words, "waiting on you");
  // No identity, no session id: nothing is joined.
  assert.deepEqual(sessionFacts(one({ session_id: null }), facts).joined, {});
});

// --- time ----------------------------------------------------------------------------------

test("a time says how long ago, rounded down, with its whole words in the tooltip", () => {
  assert.deepEqual(ago(NOW - 59_000, NOW), { short: "now", long: "less than a minute ago" });
  assert.deepEqual(ago(NOW - 60_000, NOW), { short: "1m ago", long: "1 minute ago" });
  assert.deepEqual(ago(NOW - 59 * MIN, NOW), { short: "59m ago", long: "59 minutes ago" });
  assert.deepEqual(ago(NOW - 24 * HOUR, NOW), { short: "1d ago", long: "1 day ago" });
  assert.deepEqual(ago(NOW - 3 * HOUR - 59 * MIN, NOW), { short: "3h ago", long: "3 hours ago" });
  assert.deepEqual(ago(NOW + 5 * MIN, NOW), { short: "now", long: "less than a minute ago" });
});

test("a line's time is now while working, else since its last turn, else its last message, else a dash", () => {
  const time = (more, facts = {}) => timeOf(one(more), sessionFacts(one(more), readFacts(facts)), NOW, TIMES);
  const claim = `claude/${SID}-r1`;
  assert.deepEqual(time({}, { [claim]: { mark: "working", since: "2026-12-24T15:52:00Z" } }),
                   { text: "now", title: "working since 15:52" });
  assert.deepEqual(time({}, { [claim]: { mark: "idle", since: before(4 * MIN) } }),
                   { text: "4m ago", title: "last turn ended 4 minutes ago" });
  assert.deepEqual(time({ activity: { at: before(4 * MIN), by: "agent", text: "done" } }),
                   { text: "4m ago", title: "last message 4 minutes ago" });
  assert.deepEqual(time({ activity: { at: before(59_000), by: "agent", text: "done" } }),
                   { text: "now", title: "last message less than a minute ago" });
  assert.deepEqual(time({}), { text: "—", title: "No message read yet" });
});

// --- context and its limit -----------------------------------------------------------------

test("a launch's limit is its warning mark: the 1x tick, usage's 1.5x and 2x figures, a share of the window, or none", () => {
  const figures = readFacts({ k: { figures: [{ label: "context", value: 50, max: 200, tick: 100 },
                                             { label: "context 1.5x", value: 150 }, { label: "context 2x", value: 190 }] } }).k.figures;
  assert.equal(limitOf(null, figures), 100);
  assert.equal(limitOf("1x", figures), 100);
  assert.equal(limitOf("1.5x", figures), 150);
  assert.equal(limitOf("2x", figures), 190);
  assert.equal(limitOf("30%", figures), 60);
  assert.equal(limitOf("off", figures), null);
  // A mark it has no figure for names no limit; the tick is never multiplied.
  const tickOnly = figures.slice(0, 1);
  assert.equal(limitOf("1.5x", tickOnly), null);
  assert.equal(limitOf("2x", tickOnly), null);
  assert.equal(limitOf("anything", figures), null);
  assert.equal(limitOf(null, undefined), null);
});

test("a line's context is how full, rounded down, past its limit at the mark and not one token under", () => {
  const claim = `claude/${SID}-r1`;
  const at = (value, warnAt, more = {}) => {
    const facts = readFacts({ [claim]: { figures: [{ label: "context", value, max: 1000, tick: 400 },
                                                   { label: "context 1.5x", value: 600 }, { label: "context 2x", value: 800 }],
                                         ...more } });
    const entry = one({ warn_at: warnAt });
    return contextOf(entry, sessionFacts(entry, facts));
  };
  for (const [warnAt, mark] of [[null, 400], ["1x", 400], ["1.5x", 600], ["2x", 800], ["30%", 300]]) {
    assert.deepEqual(at(mark - 1, warnAt), { text: `${Math.floor(((mark - 1) / 1000) * 100)}% full`, past: false }, `${warnAt} under`);
    assert.deepEqual(at(mark, warnAt), { text: `${Math.floor((mark / 1000) * 100)}% full`, past: true }, `${warnAt} at`);
  }
  assert.deepEqual(at(999, "off"), { text: "99% full", past: false });
  // No context figure: no context at all.
  const bare = one();
  assert.equal(contextOf(bare, sessionFacts(bare, {})), null);
  // A figure under `@<name>` alone is no context: the claim's fact gives it.
  const named = one({ identity: "lead" });
  assert.equal(contextOf(named, sessionFacts(named, readFacts({ "@lead": { figures: [{ label: "context", value: 5, max: 10 }] } }))), null);
});

// --- work ----------------------------------------------------------------------------------

test("a line's work is the fact's link, else the round step, else the last thing said, else nothing", () => {
  const work = (more, facts = {}) => workOf(one(more), sessionFacts(one(more), readFacts(facts)));
  const claim = `claude/${SID}-r1`;
  assert.deepEqual(work({ round_step: { round: "moxi/billing-export", stage: "B3", step: "build" } },
                        { [claim]: { work: { text: "billing export", href: "/m/rounds/x" } } }),
                   { kind: "link", text: "billing export", href: "/m/rounds/x" });
  assert.deepEqual(work({ round_step: { round: "moxi/billing-export", stage: "B3", step: "build" } }),
                   { kind: "step", text: "billing-export B3" });
  assert.deepEqual(work({ round_step: { round: "solo", stage: null, step: "plan" } }), { kind: "step", text: "solo" });
  assert.deepEqual(work({ activity: { at: before(MIN), by: "you", text: "ship it\nand more" } }),
                   { kind: "said", wide: "you: ship it", narrow: "you: ship it", title: "you: ship it\nand more" });
  assert.deepEqual(work({}), { kind: "none" });
  assert.equal(stepWords({ round: "a/b/c", stage: "S1" }), "c S1");
});

test("the one excerpt is the first line cut at a word boundary, whole in its title", () => {
  const long = "Reading the billing export tests and the fixtures they use before changing anything at all here";
  const wide = excerpt(long, EXCERPT_CHARS);
  assert.ok(wide.endsWith("…"));
  assert.ok(wide.length <= EXCERPT_CHARS + 1);
  assert.ok(long.startsWith(wide.slice(0, -1)));
  assert.equal(long[wide.length - 1], " ");
  const narrow = excerpt(long, EXCERPT_NARROW_CHARS);
  assert.ok(narrow.length <= EXCERPT_NARROW_CHARS + 1);
  assert.equal(excerpt("short", EXCERPT_CHARS), "short");
  assert.equal(excerpt("x".repeat(70), EXCERPT_CHARS), `${"x".repeat(EXCERPT_CHARS)}…`);
  const said = workOf(one({ activity: { at: before(MIN), by: "agent", text: long } }), sessionFacts(one(), {}));
  assert.equal(said.title, long);
});

// --- state ---------------------------------------------------------------------------------

test("a line's state is the first that holds, each with a word and a mark", () => {
  const claim = `claude/${SID}-r1`;
  const state = (more, facts = {}) => {
    const entry = one(more);
    const { mark, words, heavy, title } = stateOf(entry, sessionFacts(entry, readFacts(facts)), TIMES);
    return { mark, words, heavy, title };
  };
  const warm = { state: "warm", until: "2026-12-24T16:12:00Z", estimated: true };
  const waits = { kind: "agents", count: 3 };
  assert.deepEqual(state({ identity: "lead", waits, cache: warm }, { "@lead": { words: "waiting on you" } }),
                   { mark: "yours", words: "waiting on you", heavy: true, title: "" });
  assert.deepEqual(state({ waits, cache: warm }), { mark: "yours", words: "goes cold 16:12", heavy: true,
                                                    title: "waiting on 3 agents, est." });
  assert.deepEqual(state({ waits, cache: { ...warm, until: null, estimated: false } }),
                   { mark: "yours", words: "goes cold", heavy: true, title: "waiting on 3 agents" });
  assert.deepEqual(state({ waits, cache: warm, covered: true }),
                   { mark: "yours", words: "waiting", heavy: true, title: "waiting on 3 agents, kept warm" });
  assert.deepEqual(state({ waits: { kind: "subagents", count: 1 } }),
                   { mark: "yours", words: "waiting", heavy: true, title: "waiting on 1 subagent" });
  assert.deepEqual(state({}, { [claim]: { mark: "working", words: "working" } }),
                   { mark: "running", words: "working", heavy: false, title: "" });
  assert.deepEqual(state({}, { [claim]: { mark: "idle", words: "idle" } }),
                   { mark: "idle", words: "idle", heavy: false, title: "" });
  assert.deepEqual(state({ cache: { state: "cold", until: null, estimated: false } }),
                   { mark: "idle", words: "cold", heavy: false, title: "" });
  assert.deepEqual(state({}), { mark: "running", words: "running", heavy: false, title: "" });
});

test("a session that asks its person draws the claim's words as the words under its name, which still win", () => {
  const claim = `claude/${SID}-r1`;
  const asks = { [claim]: { mark: "working", words: "waiting on you", yours: true, since: before(MIN) } };
  const state = (more, facts) => {
    const entry = one(more);
    return stateOf(entry, sessionFacts(entry, readFacts(facts)), TIMES);
  };
  const warm = { state: "warm", until: "2026-12-24T16:12:00Z", estimated: true };
  const waits = { kind: "agents", count: 3 };
  const yours = { mark: "yours", words: "waiting on you", heavy: true, title: "", kind: "asks" };
  assert.deepEqual(state({}, asks), yours);
  // Ahead of going cold and waiting.
  assert.deepEqual(state({ waits, cache: warm }, asks), yours);
  assert.deepEqual(state({ waits, cache: warm, covered: true }, asks), yours);
  // The words under its name stay first.
  assert.deepEqual(state({ identity: "lead" }, { ...asks, "@lead": { words: "has a question" } }),
                   { mark: "yours", words: "has a question", heavy: true, title: "", kind: "named" });
  // yours only as true, and only beside words; with no ask the line reads as before.
  assert.deepEqual(state({}, { [claim]: { mark: "working", words: "working", yours: "yes" } }),
                   { mark: "running", words: "working", heavy: false, title: "", kind: "rest" });
  assert.deepEqual(state({}, { [claim]: { mark: "idle", yours: true } }),
                   { mark: "idle", words: "idle", heavy: false, title: "", kind: "rest" });
  assert.deepEqual(state({ waits, cache: warm }, {}).kind, "cold-soon");
  // The session's fact under another claim is not this one's.
  assert.equal(state({ session_id: "other" }, asks).kind, "rest");
});

test("the joined facts keep yours only beside the words it came with", () => {
  const entry = one({ identity: "lead" });
  const claim = `claude/${SID}-r1`;
  const both = sessionFacts(entry, readFacts({ [claim]: { words: "waiting on you", yours: true },
                                               "@lead": { words: "has a question" } }));
  assert.deepEqual([both.joined.words, both.joined.yours], ["has a question", undefined]);
  const alone = sessionFacts(entry, readFacts({ [claim]: { words: "waiting on you", yours: true } }));
  assert.deepEqual([alone.joined.words, alone.joined.yours], ["waiting on you", true]);
});

// --- lines ---------------------------------------------------------------------------------

test("a running line is named by its facts, links to its place and says New for a launch made here", () => {
  const facts = readFacts({ [`claude/${SID}-r1`]: { name: "billing run" } });
  const line = sessionLine(one(), context({ facts, fresh: { r1: NOW - MIN } }));
  assert.equal(line.name, "billing run");
  assert.equal(line.title, "r1-name · launch r1 · opus · slot 3 · kestrel");
  assert.ok(line.href.startsWith("/m/sessions/"));
  assert.equal(line.isNew, true);
  // With sessions not installed the name goes to its launch in the Launches list.
  assert.equal(sessionLine(one(), context({ sessions: false })).href, "/m/ui/#launch-r1");
});

test("a kept title names a running line over its facts and opens its edit, and a starting line has none", () => {
  const facts = readFacts({ [`claude/${SID}-r1`]: { name: "billing run" } });
  const titled = sessionLine(one({ title: "Fix the login page" }), context({ facts }));
  assert.deepEqual([titled.name, titled.rename], ["Fix the login page", "Fix the login page"]);
  assert.equal(titled.title, "r1-name · launch r1 · opus · slot 3 · kestrel", "the tooltip keeps the launch's name");
  assert.equal(sessionLine(one(), context({ facts })).rename, "");
  const desk = deskOf(running([]), null, launches([launch("s1", { title: "Draft" })]), context());
  const [starting] = desk.boxes[0].lines;
  assert.deepEqual([starting.name, starting.rename], ["Draft", null]);
});

test("New lasts ten minutes from the launch, and broken storage is none", () => {
  const stored = JSON.stringify({ a: NOW - 9 * MIN, b: NOW - 10 * MIN, c: "x" });
  const fresh = readNew(stored, NOW);
  assert.deepEqual(Object.keys(fresh), ["a"]);
  assert.equal(isNew(fresh, "a", NOW), true);
  assert.equal(isNew(fresh, "a", NOW + MIN), false);
  assert.equal(isNew({ b: NOW - NEW_MS }, "b", NOW), false);
  for (const broken of [null, "", "{", "[1,2]", "3", "null"]) assert.deepEqual(Object.keys(readNew(broken, NOW)), [], String(broken));
});

test("a starting launch is a line of its own until its session runs, and a stale or failed one is gone", () => {
  const rows = launches([launch("s1"), launch("s2", { stale: true }), launch("s3", { state: "failed" }),
                         launch("s4", { harness: "command" }), launch("r1")]);
  const value = running([entry("r1")]);
  assert.deepEqual(startingLaunches(rows, value).map((row) => row.request_id), ["s1"]);
  const desk = deskOf(value, null, rows, context());
  const lines = desk.boxes[0].lines;
  assert.deepEqual(lines.map((line) => [line.key, line.state.words]), [["s1", "starting"], ["r1", "running"]]);
  const start = lines[0];
  assert.deepEqual([start.time.text, start.name, start.href, start.context, start.work],
                   ["now", "web-lead", null, null, { kind: "step", text: "kestrel-web" }]);
  assert.equal(start.state.mark, "scheduled");
  assert.equal(desk.boxes[0].sub, "1 running · 1 starting");
  // Once it runs, the same key is a running line.
  const ran = deskOf(running([entry("r1"), entry("s1")]), null, rows, context());
  assert.deepEqual(ran.boxes[0].lines.map((line) => [line.key, line.starting]).sort(), [["r1", false], ["s1", false]]);
  assert.equal(ran.boxes[0].sub, "2 running");
});

test("lines stand New and starting first, then waiting on you, waiting, going cold soonest, then the latest turn", () => {
  const facts = readFacts({
    "@lead": { words: "waiting on you" },
    [`claude/${SID}-work`]: { mark: "working" },
    [`claude/${SID}-old`]: { mark: "idle", since: before(3 * HOUR) },
    [`claude/${SID}-recent`]: { mark: "idle", since: before(4 * MIN) },
  });
  const cold = (until) => ({ cache: { state: "warm", until, estimated: false }, waits: { kind: "agents", count: 1 } });
  const value = running([
    entry("old"), entry("recent"), entry("work"), entry("none", { session_id: null }),
    entry("later", cold("2026-12-24T16:30:00Z")), entry("sooner", cold("2026-12-24T16:10:00Z")),
    entry("wait", { waits: { kind: "agents", count: 1 }, cache: { state: "warm", until: null, estimated: false }, covered: true }),
    entry("you", { identity: "lead" }), entry("fresh", { started_at: before(2 * MIN) }),
  ]);
  const desk = deskOf(value, null, launches([launch("s1")]), context({ facts, fresh: { fresh: NOW - 2 * MIN } }));
  assert.deepEqual(desk.boxes[0].lines.map((line) => line.key),
                   ["s1", "fresh", "you", "wait", "sooner", "later", "work", "recent", "old", "none"]);
  assert.equal(orderedLines([]).length, 0);
});

test("a session that asks stands with the words under a name, after New and before waiting and going cold", () => {
  const facts = readFacts({
    "@lead": { words: "waiting on you" },
    [`claude/${SID}-asks`]: { mark: "idle", words: "waiting on you", yours: true, since: before(MIN) },
    [`claude/${SID}-work`]: { mark: "working" },
  });
  const cold = { cache: { state: "warm", until: "2026-12-24T16:10:00Z", estimated: false }, waits: { kind: "agents", count: 1 } };
  const value = running([
    entry("work"), entry("sooner", cold),
    entry("wait", { waits: { kind: "agents", count: 1 }, cache: { state: "warm", until: null, estimated: false }, covered: true }),
    entry("asks", { started_at: before(30 * MIN) }), entry("you", { identity: "lead", started_at: before(40 * MIN) }),
    entry("fresh", { started_at: before(2 * MIN) }),
  ]);
  const desk = deskOf(value, null, null, context({ facts, fresh: { fresh: NOW - 2 * MIN } }));
  const lines = desk.boxes[0].lines;
  assert.deepEqual(lines.map((line) => line.key), ["fresh", "asks", "you", "wait", "sooner", "work"]);
  assert.deepEqual(lines.slice(1, 3).map(({ state }) => [state.mark, state.words, state.heavy]),
                   [["yours", "waiting on you", true], ["yours", "waiting on you", true]]);
  // Once it is answered the line goes back to its own state and place.
  const answered = readFacts({ ...facts, [`claude/${SID}-asks`]: { mark: "idle", since: before(MIN) } });
  const after = deskOf(value, null, null, context({ facts: answered, fresh: { fresh: NOW - 2 * MIN } })).boxes[0].lines;
  assert.deepEqual(after.map((line) => line.key), ["fresh", "you", "wait", "sooner", "work", "asks"]);
  assert.deepEqual(after.at(-1).state, { mark: "idle", words: "idle", heavy: false, title: "", kind: "rest" });
});

// --- boxes ---------------------------------------------------------------------------------

test("a tool has a box while it runs, starts, has a meter or a note, or a job only it can run; a count is no meter", () => {
  const facts = readFacts({
    codex: { figures: [meter("Codex weekly", 40)] },
    grok: { figures: [{ label: "running", value: 2, harness: "grok" }] },
    copilot: { notes: [{ title: "Copilot monthly", words: "limit near", detail: "resets Jan 1" }],
               figures: [{ label: "x", value: 1, harness_label: "Copilot" }] },
  });
  const desk = deskOf(running([entry("r1")]), queue([job({ harnesses: ["pi"] })]), null, context({ facts }));
  assert.deepEqual(desk.boxes.map((box) => box.harness), ["claude", "codex", "copilot", "pi"]);
  assert.deepEqual(desk.boxes.map((box) => box.sub), ["1 running", "Nothing running", "Nothing running", "Nothing running"]);
  assert.deepEqual(desk.boxes[1].meters, [{ label: "weekly", value: 40, max: 100, tick: null, figure: "40%" }]);
  assert.deepEqual(desk.boxes[2].notes, [{ key: "Copilot monthly", label: "monthly", words: "limit near, resets Jan 1" }]);
  assert.equal(desk.boxes[2].name, "Copilot");
  // Grok's count figure gives it no box: it is named among the tools with nothing running.
  assert.deepEqual(desk.idle, [{ harness: "grok", name: "Grok" }]);
});

test("the boxes stand by how many run and start, then the harnesses' order, then by name", () => {
  const value = running([entry("a", { harness: "codex", harness_name: "Codex" }), entry("b", { harness: "codex", harness_name: "Codex" }),
                         entry("c"), entry("d", { harness: "muse", harness_name: "Muse" })]);
  const facts = readFacts({ grok: { figures: [meter("Grok daily", 5)] }, zed: { figures: [meter("Zed", 5)] },
                            aider: { figures: [meter("Aider", 5)] } });
  const desk = deskOf(value, null, null, context({ facts }));
  assert.deepEqual(desk.boxes.map((box) => box.harness), ["codex", "claude", "muse", "grok", "aider", "zed"]);
});

test("with no box the first tool found has one that says Nothing running; with none found there is no box", () => {
  const desk = deskOf(running([]), null, null, context());
  assert.deepEqual(desk.boxes.map((box) => [box.harness, box.sub]), [["claude", "Nothing running"]]);
  assert.deepEqual(desk.idle.map((one) => one.name), ["Codex", "Grok"]);
  const none = deskOf(running([], []), null, null, context());
  assert.deepEqual([none.boxes, none.idle], [[], []]);
});

test("a window's label drops the tool's name or its first word", () => {
  assert.equal(shortLabel("Claude 5-hour", "Claude Code"), "5-hour");
  assert.equal(shortLabel("Claude Code weekly", "Claude Code"), "weekly");
  assert.equal(shortLabel("Codex weekly", "Codex"), "weekly");
  assert.equal(shortLabel("Monthly", "Codex"), "Monthly");
  assert.equal(shortLabel("Codex", "Codex"), "Codex");
});

// --- jobs ----------------------------------------------------------------------------------

test("a job is a tool's alone when it waits, is no command, isn't held and names that tool alone", () => {
  const [solo, two, any, command, held, runs] = queue([
    job({ harnesses: ["codex"] }), job({ harnesses: ["claude", "codex"] }), job({ harnesses: null }),
    job({ harness: "command", harnesses: ["claude"], work: "command" }), job({ state: "held", harnesses: ["codex"] }),
    job({ group: "running", state: "running", harnesses: ["codex"] }),
  ]).jobs;
  assert.deepEqual([solo, two, any, command, held, runs].map(aloneOn), ["codex", null, null, null, null, null]);
});

test("every waiting or held job is in exactly one place: a tool's foot or the jobs line", () => {
  const jobs = [job({ harnesses: ["codex"], work: "check" }), job({ harnesses: ["codex"] }), job({ harnesses: ["claude", "codex"] }),
                job({ harness: "command", work: "command", harnesses: null }), job({ state: "held", harnesses: ["codex"] }),
                job({ group: "running", state: "running" }), job({ group: "ended", state: "done" })];
  const value = queue(jobs);
  const { alone, others } = splitJobs(value);
  const placed = [...[...alone.values()].flat(), ...others].map((one) => one.job_id).sort();
  const waiting = value.jobs.filter((one) => one.group === "waiting").map((one) => one.job_id).sort();
  assert.deepEqual(placed, waiting);
  assert.equal(new Set(placed).size, placed.length);
  const desk = deskOf(running([]), value, null, context());
  const codex = desk.boxes.find((box) => box.harness === "codex");
  assert.deepEqual(codex.foot, { count: 2, words: `2 jobs waiting. Next: check job ${jobs[0].seq}` });
  assert.equal(footOf([value.jobs[1]]).words, `1 job waiting. Next: build job ${jobs[1].seq}`);
  assert.equal(footOf([]), null);
  assert.equal(desk.others.length, 3);
});

test("the jobs line counts the queued, each kind of work in order, and the held, the kinds adding to the first", () => {
  const jobs = queue([job({ work: "check" }), job({ work: "build" }), job({ work: "build", state: "held" }),
                      job({ work: "command", harness: "command" }), job({ work: "survey" }), job({ work: "bookkeeping" })]).jobs;
  const line = jobsLine(jobs);
  assert.equal(line.text, "6 queued · 2 builds · 1 check · 1 bookkeeping · 1 command · 1 other · 1 held");
  assert.equal(line.kinds.reduce((sum, kind) => sum + kind.count, 0), line.queued);
  assert.equal(jobsLine([]), null);
  assert.equal(jobsLine(jobs.slice(0, 1)).text, "1 queued · 1 check");
});

test("the opened jobs line lists the first ten with each one's mark, name, kind and reason", () => {
  const jobs = queue(Array.from({ length: 12 }, (_, at) => job(at === 0
    ? { harness: "command", work: "command", reason: "waits on a free slot for a long while" }
    : { harnesses: at === 1 ? ["claude", "codex"] : ["codex"] }))).jobs;
  const lines = jobLines(jobs);
  assert.equal(lines.length, JOBS_SHOWN);
  assert.equal(lines[0].harness, "command");
  assert.equal(lines[0].reason, "waits on a free slot for a long while");
  assert.equal(lines[1].harness, "claude,codex");
  assert.equal(lines[2].name, `build job ${jobs[2].seq}`);
  assert.equal(typeof lines[2].kind, "string");
});

// --- the report ----------------------------------------------------------------------------

test("the report counts the jobs first, then each tool's running sessions, with no items", () => {
  const value = running([entry("r1"), entry("r2"), entry("r3", { harness: "codex", harness_name: "Codex" })]);
  assert.deepEqual(toolsReport(value, queue([]), false), { parts: [], needs: 0, figures: [
    { label: "Claude Code", value: 2, harness: "claude", harness_label: "Claude Code" },
    { label: "Codex", value: 1, harness: "codex", harness_label: "Codex" },
  ] });
  assert.deepEqual(jobFigures(queue([job({ group: "running", state: "running" })])), [{ label: "job running", value: 1 }]);
  assert.deepEqual(jobFigures(queue([job(), job(), job({ state: "held" }), job({ group: "running", state: "running" }),
                                     job({ group: "running", state: "running" })])),
                   [{ label: "jobs running", value: 2 }, { label: "waiting", value: 2 }, { label: "held", value: 1 }]);
  assert.deepEqual(jobFigures(queue([job()])), [{ label: "job waiting", value: 1 }]);
  assert.deepEqual(jobFigures(queue([job({ state: "held" })])), [{ label: "job held", value: 1 }]);
  const report = toolsReport(value, queue([job()]), true);
  assert.equal(report.unread, true);
  assert.equal(report.figures[0].label, "job waiting");
  assert.equal("items" in report, false);
  // A starting launch is not counted.
  assert.deepEqual(toolsReport(running([]), null, false), { parts: [], needs: 0, figures: [] });
});
