import assert from "node:assert/strict";
import test from "node:test";

import { askWords as sessionsAskWords } from "../../../sessions/web/src/asks.ts";
import { timesFor } from "../../../ui/web/src/times.ts";

import {
  askTitle, askWords, asksBySession, nextShowAt, parseInteractions, Records, SEVERAL, SHOW_AFTER_S,
  TITLE_MAX_CHARS, WAITING_ON_YOU,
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
const row = (sessions, records, facts = {}, now = NOW, hasSessions = false) =>
  asksRow(list(sessions), records, facts, now, UTC, { hasSessions });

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
  const all = asksBySession(records, sessions);
  assert.deepEqual([...all.keys()], ["grok-a", "grok-b"]);
  assert.deepEqual(all.get("grok-a").map((one) => one.interaction), ["i1", "i2"]);
  const fresh = at("14:10");
  assert.deepEqual([...asksBySession(records, sessions, fresh + 0.5).keys()], ["grok-a"]);
  assert.deepEqual([...asksBySession(records, sessions, fresh + 1).keys()], ["grok-a", "grok-b"]);
  assert.equal(nextShowAt(records, fresh + 0.5), fresh + 1);
  assert.equal(nextShowAt(records, fresh + 1), null);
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
  const found = homeFacts(list([session("grok-a", A), session("grok-b", B)]), records, NOW);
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
  assert.deepEqual(homeFacts(list(sessions), records, NOW).facts.filter((fact) => fact.yours)
    .map((fact) => fact.key), [`grok/${A}`]);
  const unknown = parseInteractions([{ ...owned, session_key: undefined }, { ...owned, session_id: B }]);
  assert.equal(row(sessions, unknown), null);
  assert.equal(homeFacts(list(sessions), unknown, NOW).facts.some((fact) => fact.yours), false);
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
