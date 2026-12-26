import assert from "node:assert/strict";
import test from "node:test";

import { askWords as sessionsAskWords } from "../../../sessions/web/src/asks.ts";
import { timesFor } from "../../../ui/web/src/times.ts";

import {
  askKey, AskRecords, askTitle, askWords, nextShowAt, parseAsks, parseInteractions, Records, SEVERAL,
  SHOW_AFTER_S, TITLE_MAX_CHARS, WAITING_ON_YOU, waitsBySession,
} from "../src/ask-words.ts";
import { asksRow, NEEDS } from "../src/asks-model.ts";
import { homeFacts } from "../src/facts-model.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const TODAY = "2026-11-18";
const at = (hhmm) => Date.parse(`${TODAY}T${hhmm}:00Z`) / 1000;
const NOW = at("14:30");
const A = "aaaaaaaa-1111-4111-8111-111111111111";
const B = "bbbbbbbb-2222-4222-8222-222222222222";
const C = "cccccccc-3333-4333-8333-333333333333";
const KEYS = new Map([[A, "grok-a"], [B, "grok-b"], [C, "grok-c"]]);

const ask = (interaction, session_id, opened, own = "git push", title = "Run a command") => ({
  interaction, session_id, session_key: KEYS.get(session_id) ?? null, agent_id: null,
  kind: "permission", title, detail: { title: own, kind: "execute",
  locations: [], rawInput: null }, options: [], schema: null, turn_id: null, opened_at: opened, closed_at: null,
  how: null, by: null });
const session = (key, id, extra = {}) => ({
  key, harness: "grok", pid: 1, session_id: id, cwd: `/work/${key}`, started: at("08:20"), capabilities: ["interactions"],
  endpoint_version: "0.2.4", mod_version: null, trouble: null,
  facts: { session_id: id, turn_number: 1, turn_open: true, turn_started_at: at("14:00"), agents: 0, draft: null,
           stale: false, ready: null, at: NOW, ended_at: null, live_error: null, interactions: 1 },
  agents: null, read_error: null, ended_at: null, has_box: false, unread_since: null, typed_name: null, ...extra });
const list = (sessions) => ({ listed: true, detail: null, home: "/home/you", reach: null, sessions });
/** The reads: `/api/interactions`'s records, `/api/asks`'s, and when each listed ask counts from. */
const reads = (interactions, asks = null, countFrom = undefined) => ({ interactions, asks, countFrom });
/** Home's row; `records` are `/api/interactions`'s, unless they are reads already. */
const row = (sessions, records, facts = {}, now = NOW, hasSessions = false) =>
  asksRow(list(sessions), Array.isArray(records) || records === null ? reads(records) : records, facts, now, UTC,
          { hasSessions });
/** A Claude Code session, which counts no requests in its facts and lists them in `asks`. */
const claude = (key, id, asks, extra = {}) => {
  const base = session(key, id, { harness: "claude", asks, ...extra });
  return { ...base, facts: { ...base.facts, interactions: null } };
};
/** A Claude Code ask as `/api/asks` gives it: `Use a tool`, the command its own title. */
const claudeAsk = (interaction, key, id, opened, own = "git push") => ({
  ...ask(interaction, id, opened, own, "Use a tool"), session_key: key, options: [] });

// -- the words -------------------------------------------------------------------------------

test("one request's words are its agent's own title, first line, cut at 80 characters", () => {
  assert.equal(askWords([ask("i1", A, at("14:02"))]), "asks: git push");
  assert.equal(askWords([ask("i1", A, at("14:02"), "  git push origin\nmain --force")]), "asks: git push origin");
  assert.equal(askWords([ask("i1", A, at("14:02"), null)]), "asks: Run a command");
  assert.equal(askWords([ask("i1", A, at("14:02"), "", "Which colour?")]), "asks: Which colour?");
  const long = "x".repeat(200);
  const cut = askTitle(ask("i1", A, 0, long));
  assert.equal(Array.from(cut).length, TITLE_MAX_CHARS);
  assert.ok(cut.endsWith("…"));
  assert.equal(askTitle(ask("i1", A, 0, "y".repeat(TITLE_MAX_CHARS))), "y".repeat(TITLE_MAX_CHARS));
  assert.equal(askWords([ask("i1", A, 0, null, "")]), WAITING_ON_YOU);
});

test("several requests say so, and none says nothing", () => {
  assert.equal(SEVERAL, "has several requests");
  assert.equal(askWords([ask("i1", A, 1), ask("i2", A, 2)]), SEVERAL);
  assert.equal(askWords([]), null);
});

test("Sessions and turns use the same words for open requests", () => {
  const cases = [
    ["no requests", []],
    ["several requests", [ask("i1", A, 1), ask("i2", A, 2)]],
    ["no title", [ask("i1", A, 1, null, "")]],
    ["missing agent title", [ask("i1", A, 1, null)]],
    ["blank agent title", [ask("i1", A, 1, "  ")]],
    ["first line of the agent title", [ask("i1", A, 1, "  Review the plan  \r\nSecond line")]],
    ["first line of the fallback title", [ask("i1", A, 1, null, "Review the plan\nSecond line")]],
    ["exactly 80 characters", [ask("i1", A, 1, "x".repeat(80))]],
    ["over 80 characters", [ask("i1", A, 1, "x".repeat(81))]],
    ["over 80 Unicode code points", [ask("i1", A, 1, "🧪".repeat(81))]],
  ];
  for (const [label, records] of cases) {
    assert.equal(sessionsAskWords(records), askWords(records), label);
  }
});

test("the route's and the topic's values both parse, and a closed or broken record is dropped", () => {
  const good = ask("i1", A, at("14:02"));
  assert.deepEqual(parseInteractions({ interactions: [good] }), parseInteractions([good]));
  assert.deepEqual(parseInteractions([good, { ...good, interaction: "i2", closed_at: at("14:03") },
                                      { interaction: "", opened_at: 1 }, null, { ...good, interaction: "i3", opened_at: "x" }])
    .map((one) => one.interaction), ["i1"]);
  assert.equal(parseInteractions({ nope: [] }), null);
  assert.equal(parseInteractions(null), null);
});

test("requests group by their endpoint, oldest first; with a time, only those open a second", () => {
  assert.equal(SHOW_AFTER_S, 1);
  const records = [ask("i3", B, at("14:10")), ask("i2", A, at("14:05")), ask("i1", A, at("14:02")),
                   ask("i4", null, at("14:01"))];
  const sessions = [session("grok-a", A), session("grok-b", B)];
  const all = waitsBySession(sessions, reads(records));
  assert.deepEqual([...all.keys()], ["grok-a", "grok-b"]);
  assert.deepEqual(all.get("grok-a").records.map((one) => one.interaction), ["i1", "i2"]);
  assert.deepEqual([all.get("grok-a").since, all.get("grok-a").from], [at("14:02"), at("14:02")]);
  const fresh = at("14:10");
  assert.deepEqual([...waitsBySession(sessions, reads(records), fresh + 0.5).keys()], ["grok-a"]);
  assert.deepEqual([...waitsBySession(sessions, reads(records), fresh + 1).keys()], ["grok-a", "grok-b"]);
  assert.equal(nextShowAt(sessions, reads(records), fresh + 0.5), fresh + 1);
  assert.equal(nextShowAt(sessions, reads(records), fresh + 1), null);
});

test("/api/asks parses its own value, and a closed or broken record is dropped", () => {
  const good = claudeAsk("claude:t1", "claude-a", A, at("14:02"));
  assert.deepEqual(parseAsks({ asks: [good, { ...good, interaction: "claude:t2", closed_at: 1 }, null] })
    .map((one) => [one.interaction, one.session_key]), [["claude:t1", "claude-a"]]);
  assert.equal(parseAsks({ interactions: [good] }), null);
  assert.equal(parseAsks([good]), null);
  assert.equal(parseAsks(null), null);
});

// -- the two ways to read --------------------------------------------------------------------

test("a session whose asks list ids waits on them, joined to /api/asks by id and endpoint", () => {
  const sessions = [claude("claude-a", A, ["claude:t1"])];
  const one = claudeAsk("claude:t1", "claude-a", A, at("14:02"));
  const found = waitsBySession(sessions, reads([], [one]));
  assert.deepEqual(found.get("claude-a"), { records: [one], since: at("14:02"), from: at("14:02") });
  // Another endpoint's ask of the same id is not this one's.
  const theirs = { ...one, session_key: "claude-b" };
  assert.deepEqual(waitsBySession(sessions, reads([], [theirs])).get("claude-a"), { records: [], since: null, from: null });
  // /api/interactions doesn't speak for a session whose asks is a list.
  assert.equal(waitsBySession([claude("claude-a", A, [])], reads([ask("i1", A, 1)], [one])).size, 0);
});

test("asks null is read as an older turns is: by /api/interactions; an empty list is not null", () => {
  const acp = ask("i1", A, at("14:02"));
  for (const asks of [null, undefined]) {
    const one = session("grok-a", A, asks === null ? { asks } : {});
    assert.deepEqual(waitsBySession([one], reads([acp], [])).get("grok-a").records, [acp]);
    assert.equal(row([one], [acp]).items[0].words, "asks: git push");
  }
  const empty = session("grok-a", A, { asks: [] });
  assert.equal(waitsBySession([empty], reads([acp], [])).size, 0);
  assert.equal(row([empty], [acp]), null);
});

test("one ask in another's place: no words until its own record is read, then its own", () => {
  const first = claudeAsk("claude:t1", "claude-a", A, at("14:02"), "git push");
  const second = claudeAsk("claude:t2", "claude-a", A, at("14:10"), "rm -rf build");
  const before = [claude("claude-a", A, ["claude:t1"])];
  assert.equal(row(before, reads([], [first])).items[0].words, "asks: git push");
  const after = [claude("claude-a", A, ["claude:t2"])];
  const seen = new Map([[askKey("claude-a", "claude:t2"), at("14:10")]]);
  const waiting = row(after, reads([], [first], seen));
  assert.deepEqual(waiting.items, [{ key: `claude/${A}`, title: "claude-a · started today 08:20",
                                     words: WAITING_ON_YOU, href: "/m/turns/session/claude-a" }]);
  assert.deepEqual(waiting.parts, [{ text: "claude-a · started today 08:20", heavy: true }, { text: " · waiting on you" }]);
  assert.equal("time" in waiting, false);
  const fact = homeFacts(list(after), reads([], [first], seen), NOW).facts[0];
  assert.deepEqual(fact, { key: `claude/${A}`, mark: "working", words: WAITING_ON_YOU, yours: true });
  const read = row(after, reads([], [first, second], seen));
  assert.deepEqual([read.items[0].words, read.items[0].detail, read.time], ["asks: rm -rf build", "since 14:10", "since 14:10"]);
  assert.equal(homeFacts(list(after), reads([], [second], seen), NOW).facts[0].since, "2026-11-18T14:10:00.000Z");
});

test("a Claude Code session and an ACP one wait side by side, by when each asked", () => {
  const sessions = [claude("claude-a", A, ["claude:t1", "claude:t2"]), session("grok-b", B)];
  const asks = [claudeAsk("claude:t1", "claude-a", A, at("14:05"), "git push"),
                claudeAsk("claude:t2", "claude-a", A, at("14:07"), "npm publish")];
  const found = row(sessions, reads([ask("i1", B, at("14:01"))], asks));
  assert.deepEqual(found.items.map((item) => [item.key, item.words, item.detail]), [
    [`grok/${B}`, "asks: git push", "since 14:01"],
    [`claude/${A}`, SEVERAL, "since 14:05"],
  ]);
  assert.equal(found.time, "since 14:01");
  // While one of them isn't read, the row gives no time; the other item keeps its own.
  const half = row(sessions, reads([ask("i1", B, at("14:01"))], asks.slice(0, 1),
                                   new Map([[askKey("claude-a", "claude:t2"), at("14:08")]])));
  assert.deepEqual(half.items.map((item) => [item.key, item.words, item.detail ?? null]), [
    [`grok/${B}`, "asks: git push", "since 14:01"],
    [`claude/${A}`, WAITING_ON_YOU, null],
  ]);
  assert.equal("time" in half, false);
});

test("a failed refresh keeps an already shown ask in Home's row and facts", async () => {
  const sessions = [claude("claude-a", A, ["claude:t1"])];
  const answers = [{ status: 200, data: { asks: [claudeAsk("claude:t1", "claude-a", A, NOW - 10)] } },
                   { status: 503, data: null }];
  const asks = new AskRecords(async () => answers.shift(), () => {});
  asks.sessions(sessions, NOW);
  await settle();
  const snapshot = () => reads(null, asks.records, asks.countFrom);
  assert.equal(row(sessions, snapshot()).items[0].words, "asks: git push");
  assert.equal(homeFacts(list(sessions), snapshot(), NOW).facts[0].yours, true);

  await asks.refresh();
  const now = NOW + 0.2;
  const found = row(sessions, snapshot(), {}, now);
  assert.ok(found, "Home still counts the listed ask");
  assert.deepEqual([found.items[0].words, found.items[0].detail, found.time],
                   [WAITING_ON_YOU, undefined, undefined]);
  assert.deepEqual(homeFacts(list(sessions), snapshot(), now).facts[0],
                   { key: `claude/${A}`, mark: "working", words: WAITING_ON_YOU, yours: true });
});

test("Home waits a second from when an ask's id was first seen, until its record is read", () => {
  const sessions = [claude("claude-a", A, ["claude:t1"])];
  const seen = new Map([[askKey("claude-a", "claude:t1"), NOW - 0.5]]);
  assert.equal(row(sessions, reads([], [], seen)), null);
  assert.equal(nextShowAt(sessions, reads([], [], seen), NOW), NOW + 0.5);
  assert.notEqual(row(sessions, reads([], [], seen), {}, NOW + 0.5), null);
  // An id with no moment known shows on Live sessions, which gives no time, and not on Home.
  assert.equal(row(sessions, reads([], [])), null);
  assert.equal(waitsBySession(sessions, reads([], [])).size, 1);
  // Once read, it counts from its own opened_at.
  assert.notEqual(row(sessions, reads([], [claudeAsk("claude:t1", "claude-a", A, NOW - 5)], seen)), null);
});

// -- Home's row ------------------------------------------------------------------------------

test("one waiting session: its name heavy, then what it asks, needs 20, its item and the ask's own time", () => {
  const found = row([session("grok-a", A)], [ask("i1", A, at("14:02"))]);
  assert.deepEqual(found, {
    parts: [{ text: "grok-a · started today 08:20", heavy: true }, { text: " · asks: git push" }],
    time: "since 14:02", needs: NEEDS,
    items: [{ key: `grok/${A}`, title: "grok-a · started today 08:20", words: "asks: git push", detail: "since 14:02",
              href: "/m/turns/session/grok-a" }],
  });
  assert.equal(NEEDS, 20);
});

test("several sessions: one item each, however many each holds, oldest ask first", () => {
  const sessions = [session("grok-a", A, { typed_name: "planner" }), session("grok-b", B), session("grok-c", C)];
  const records = [ask("i3", B, at("14:01")), ask("i1", A, at("14:05")), ask("i2", A, at("14:06"))];
  const found = row(sessions, records, { [`grok/${B}`]: { name: "reviewer" } }, NOW, true);
  assert.deepEqual(found.items.map((item) => [item.key, item.title, item.words, item.detail, item.href]), [
    [`grok/${B}`, "reviewer", "asks: git push", "since 14:01", `/m/sessions/grok/${B}`],
    [`grok/${A}`, "planner", SEVERAL, "since 14:05", `/m/sessions/grok/${A}`],
  ]);
  assert.deepEqual(found.parts, [{ text: "2 sessions wait on you", heavy: true }, { text: " · reviewer, planner" }]);
  assert.equal(found.time, "since 14:01");
});

test("a name typed in the harness wins over Home's fact; a fact's name wins over the folder", () => {
  const records = [ask("i1", A, at("14:02"))];
  const named = { [`grok/${A}`]: { name: "from-launch" } };
  assert.equal(row([session("grok-a", A, { typed_name: "typed" })], records, named).items[0].title, "typed");
  assert.equal(row([session("grok-a", A)], records, named).items[0].title, "from-launch");
  assert.equal(row([session("grok-a", A)], records, { [`grok/${A}`]: { name: "two\nlines" } }).items[0].title,
               "grok-a · started today 08:20");
});

test("a request younger than a second, none open, an unread list or unread requests report null", () => {
  const records = [ask("i1", A, NOW - 0.5)];
  assert.equal(row([session("grok-a", A)], records), null);
  assert.notEqual(row([session("grok-a", A)], records, {}, NOW + 0.5), null);
  assert.equal(row([session("grok-a", A)], []), null);
  assert.equal(row([session("grok-a", A)], null), null);
  assert.equal(asksRow(null, records, {}, NOW + 5, UTC, { hasSessions: false }), null);
  assert.equal(asksRow({ ...list([session("grok-a", A)]), listed: false }, records, {}, NOW + 5, UTC,
                       { hasSessions: false }), null);
  // A request of a session turns doesn't list, or of a claim two rows carry, shows nowhere.
  assert.equal(row([session("grok-b", B)], [ask("i1", A, at("14:02"))]), null);
  assert.equal(row([session("grok-a", A), session("grok-a2", A)], [ask("i1", A, at("14:02"))]), null);
});

// -- Home's facts ----------------------------------------------------------------------------

test("a waiting session's fact keeps its mark, says waiting on you since its oldest ask, and is yours", () => {
  const records = [ask("i2", A, at("14:06")), ask("i1", A, at("14:02")), ask("i3", B, NOW - 0.2)];
  const found = homeFacts(list([session("grok-a", A), session("grok-b", B)]), reads(records), NOW);
  assert.deepEqual(found.facts, [
    { key: `grok/${A}`, mark: "working", words: "waiting on you", since: "2026-11-18T14:02:00.000Z", yours: true },
    { key: `grok/${B}`, mark: "working", words: "working", since: "2026-11-18T14:00:00.000Z" },
  ]);
  assert.deepEqual(homeFacts(list([session("grok-a", A)]), null, NOW).facts[0].words, "working");
});

test("the count and facts join only the endpoint that owns a shared session id", () => {
  const sessions = [session("grok-a", A), session("opencode-a", A, { harness: "opencode" })];
  const owned = ask("i1", A, at("14:02"));
  const records = parseInteractions([owned]);
  assert.deepEqual(row(sessions, records).items.map((item) => item.key), [`grok/${A}`]);
  assert.deepEqual(homeFacts(list(sessions), reads(records), NOW).facts.filter((fact) => fact.yours)
    .map((fact) => fact.key), [`grok/${A}`]);
  const unknown = parseInteractions([{ ...owned, session_key: undefined }, { ...owned, session_id: B }]);
  assert.equal(row(sessions, unknown), null);
  assert.equal(homeFacts(list(sessions), reads(unknown), NOW).facts.some((fact) => fact.yours), false);
});

// -- the reader ------------------------------------------------------------------------------

test("the reader keeps the last good read and the topic's list, and a failed read is null", async () => {
  const answers = [{ status: 200, data: { interactions: [ask("i1", A, 1)] } }, { status: 503, data: null }];
  let changes = 0;
  const records = new Records(async () => answers.shift(), () => { changes += 1; });
  assert.equal(records.answered, false);
  await records.refresh();
  assert.deepEqual([records.answered, records.records.map((one) => one.interaction)], [true, ["i1"]]);
  records.topic([ask("i2", B, 2)]);
  assert.deepEqual(records.records.map((one) => one.interaction), ["i2"]);
  await records.refresh();
  assert.equal(records.records, null);
  assert.equal(changes, 3);
  records.close();
  records.topic([ask("i3", B, 3)]);
  assert.equal(records.records, null);
});

for (const staleHasAsk of [true, false]) {
  test(`the topic can ${staleHasAsk ? "close" : "open"} a request while an older HTTP read is held`, async () => {
    const one = ask("i1", A, 1);
    const { promise, resolve } = Promise.withResolvers();
    let changes = 0;
    const records = new Records(() => promise, () => { changes += 1; });
    const pending = records.refresh();
    records.topic(staleHasAsk ? [] : [one]);
    assert.equal(records.answered, true);
    resolve({ status: 200, data: { interactions: staleHasAsk ? [one] : [] } });
    await pending;
    assert.deepEqual(records.records.map((record) => record.interaction), staleHasAsk ? [] : ["i1"]);
    assert.equal(changes, 1);
  });
}

// -- the asks reader -------------------------------------------------------------------------

/** Lets every read already answered run to its end. */
const settle = () => new Promise((done) => setImmediate(done));

test("the asks reader reads nothing while no id is listed, and reads when a listed id isn't held", async () => {
  const answers = [];
  let reads_made = 0;
  let changes = 0;
  const asks = new AskRecords(async () => {
    reads_made += 1;
    return answers.shift();
  }, () => { changes += 1; });
  await asks.refresh();
  asks.sessions([session("grok-a", A)], NOW);
  asks.sessions([session("grok-a", A, { asks: [] })], NOW);
  await asks.refresh();
  assert.deepEqual([reads_made, asks.records], [0, null]);
  answers.push({ status: 200, data: { asks: [claudeAsk("claude:t1", "claude-a", A, 1)] } });
  asks.sessions([claude("claude-a", A, ["claude:t1"])], NOW);
  await settle();
  assert.deepEqual([reads_made, changes, asks.records.map((one) => one.interaction)], [1, 1, ["claude:t1"]]);
  assert.deepEqual([...asks.countFrom], [[askKey("claude-a", "claude:t1"), 1]]);
  // Held, so the next list makes no read; the timer's refresh still reads while it is listed.
  asks.sessions([claude("claude-a", A, ["claude:t1"])], NOW + 1);
  answers.push({ status: 503, data: null });
  await asks.refresh();
  assert.deepEqual([reads_made, changes, asks.records], [2, 2, null]);
  asks.close();
});

test("the asks reader reads once for a set of ids a read came back without, and again for a new set", async () => {
  const answers = [{ status: 200, data: { asks: [] } }, { status: 404, data: null }];
  let reads_made = 0;
  const asks = new AskRecords(async () => {
    reads_made += 1;
    return answers.shift();
  }, () => {});
  const t1 = [claude("claude-a", A, ["claude:t1"])];
  asks.sessions(t1, NOW);
  await settle();
  assert.equal(reads_made, 1);
  asks.sessions(t1, NOW + 1);
  asks.sessions(t1, NOW + 2);
  await settle();
  assert.equal(reads_made, 1);
  assert.deepEqual([...asks.countFrom.values()], [NOW]);
  asks.sessions([claude("claude-a", A, ["claude:t2"])], NOW + 3);
  await settle();
  assert.equal(reads_made, 2);
  // A 404, an older turns' answer, is no records at all.
  assert.equal(asks.records, null);
  assert.deepEqual([...asks.countFrom], [[askKey("claude-a", "claude:t2"), NOW + 3]]);
  asks.close();
});

test("the asks reader takes a list that changes while its read is out, and a failed read is null", async () => {
  const held = [Promise.withResolvers(), Promise.withResolvers()];
  let reads_made = 0;
  const asks = new AskRecords(() => held[reads_made++].promise, () => {});
  asks.sessions([claude("claude-a", A, ["claude:t1"])], NOW);
  asks.sessions([claude("claude-a", A, ["claude:t2"])], NOW);
  held[0].resolve({ status: 200, data: { asks: [claudeAsk("claude:t1", "claude-a", A, 1)] } });
  await settle();
  assert.equal(reads_made, 2);
  held[1].reject(new Error("no answer"));
  await settle();
  assert.deepEqual([reads_made, asks.records], [2, null]);
  asks.close();
});

test("a queued asks read makes no request if the list clears before it starts", async () => {
  const { promise, resolve } = Promise.withResolvers();
  let reads_made = 0;
  const asks = new AskRecords(() => {
    reads_made += 1;
    return promise;
  }, () => {});
  asks.sessions([claude("claude-a", A, ["claude:t1"])], NOW);
  asks.sessions([claude("claude-a", A, ["claude:t2"])], NOW);
  asks.sessions([claude("claude-a", A, [])], NOW);
  resolve({ status: 200, data: { asks: [claudeAsk("claude:t1", "claude-a", A, 1)] } });
  await settle();
  assert.equal(reads_made, 1);
  asks.close();
});
