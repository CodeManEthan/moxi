import assert from "node:assert/strict";
import test from "node:test";

import {
  goesWords, instantOf, pick, pickedOf, questionRef, questionsFor, sendAnswersWords, sendDrafts, spanOf, toSend,
  waitingDraft, wordsOf, write,
} from "../src/answers-model.ts";
import { EACH, sharedTray, Tray } from "../src/tray.ts";

let n = 0;
const mint = () => `a${String(n++).padStart(42, "0")}`;

const question = (holder, id, more = {}) => ({
  holder, id, text: `Question ${id}?`, state: "open", by: null, at: "2026-11-21T10:00:00Z",
  options: [{ key: "a", text: "keep" }, { key: "b", text: "rename" }], ...more,
});

const round = (name, lead) => ({ name, project: name.split("/")[0], lead: lead ? { name: lead, from: "round" } : null });

function board(questions) {
  return {
    today: "2026-11-21", home: null, read_at: "2026-11-21T12:00:00Z", state: "up", detail: null, columns: [],
    waiting: { questions, decisions: [], waits: [], parked: 0 },
    recent: [], rounds: [round("kestrel/billing-export", "atlas"), round("kestrel/ledger", "orion")],
    closed: [], unreadable: [],
  };
}

const Q1 = question("kestrel/billing-export", "Q1");
const Q2 = question("kestrel/ledger", "Q2", { by: "atlas", at: "2026-11-21T11:30:00+00:00" });
const Q3 = question("kestrel/ledger", "Q3", { at: "2026-11-21T09:00:00Z" });
const Q4 = question("kestrel", "Q4", { at: "2026-11-21T10:30:00Z" });
const BOARD = board([Q1, Q2, Q3, Q4]);
const NO_SPAN = { since: null, until: null };

test("a question is named as its holder, then its id after the last slash", () => {
  assert.deepEqual(questionRef("kestrel/billing-export/Q1"), { holder: "kestrel/billing-export", id: "Q1" });
  assert.deepEqual(questionRef("kestrel/Q4"), { holder: "kestrel", id: "Q4" });
  assert.equal(questionRef("Q1"), null);
  assert.equal(questionRef("kestrel/"), null);
  assert.equal(questionRef(""), null);
});

test("a span is read as instants, each bound left out for none, and a bad time is no span", () => {
  assert.deepEqual(spanOf(null, null), NO_SPAN);
  assert.deepEqual(spanOf("2026-11-21T10:00:00Z", null), { since: Date.parse("2026-11-21T10:00:00Z"), until: null });
  assert.equal(spanOf("yesterday", null), null);
  assert.equal(spanOf(null, "soon"), null);
});

test("a time is read as rounds' server reads it: ISO, and UTC when it names no zone", () => {
  const zone = process.env.TZ;
  // A zone far from UTC, so a time read as the browser's own would land hours away.
  process.env.TZ = "America/New_York";
  try {
    const at = Date.parse("2026-11-04T10:44:00Z");
    assert.equal(instantOf("2026-11-04T10:44:00"), at);
    assert.equal(instantOf("2026-11-04 10:44"), at);
    assert.equal(instantOf("2026-11-04T10:44:00+00:00"), at);
    assert.equal(instantOf("2026-11-04T05:44:00-05:00"), at);
    assert.equal(instantOf("2026-11-04T16:14:00+0530"), at);
    assert.equal(instantOf("2026-11-04T10:44:00.250Z"), at + 250);
    assert.equal(instantOf("2026-11-04"), Date.parse("2026-11-04T00:00:00Z"));
    for (const text of ["yesterday", "Nov 4 2026", "2026-11-31", "2026-11-04T24:00", "2026-11-04T10:44:00+24:00",
      "2026-11-04Z", " 2026-11-04"]) {
      assert.ok(Number.isNaN(instantOf(text)), text);
    }
    // One span bounds the block as it bounds the name read: a zone-less bound is UTC.
    const span = spanOf("2026-11-21T10:00:00", "2026-11-21T10:00:00");
    assert.deepEqual(span, { since: Date.parse("2026-11-21T10:00:00Z"), until: Date.parse("2026-11-21T10:00:00Z") });
    assert.deepEqual(questionsFor(BOARD, { name: "atlas", question: null, span }).map((one) => one.id), ["Q1"]);
    const asked = board([{ ...Q1, at: "2026-11-21T10:00:00" }]);
    assert.deepEqual(questionsFor(asked, { name: "atlas", question: null, span }).map((one) => one.id), ["Q1"]);
  } finally {
    if (zone === undefined) delete process.env.TZ;
    else process.env.TZ = zone;
  }
});

test("a name holds the questions it asked and those of the rounds it leads", () => {
  const found = questionsFor(BOARD, { name: "atlas", question: null, span: NO_SPAN });
  assert.deepEqual(found.map((one) => one.id), ["Q1", "Q2"]);
  // A project's question is the name's only when the name asked it.
  assert.deepEqual(questionsFor(BOARD, { name: "nobody", question: null, span: NO_SPAN }), []);
  assert.deepEqual(questionsFor(BOARD, { name: "orion", question: null, span: NO_SPAN }).map((one) => one.id),
                   ["Q2", "Q3"]);
});

test("a span holds only the questions asked in it, both ends included, Z and +00:00 one time", () => {
  const span = spanOf("2026-11-21T10:00:00Z", "2026-11-21T11:30:00Z");
  const found = questionsFor(BOARD, { name: "atlas", question: null, span });
  assert.deepEqual(found.map((one) => one.id), ["Q1", "Q2"]);
  const later = questionsFor(BOARD, { name: "atlas", question: null, span: spanOf("2026-11-21T10:00:01Z", null) });
  assert.deepEqual(later.map((one) => one.id), ["Q2"]);
  const earlier = questionsFor(BOARD, { name: "atlas", question: null, span: spanOf(null, "2026-11-21T11:00:00Z") });
  assert.deepEqual(earlier.map((one) => one.id), ["Q1"]);
  const unread = board([{ ...Q1, at: null }]);
  assert.deepEqual(questionsFor(unread, { name: "atlas", question: null, span }), []);
  assert.deepEqual(questionsFor(unread, { name: "atlas", question: null, span: NO_SPAN }).map((one) => one.id), [Q1.id]);
});

test("a question placed alone is held while it is open", () => {
  const placed = { name: null, question: { holder: "kestrel", id: "Q4" }, span: NO_SPAN };
  assert.deepEqual(questionsFor(BOARD, placed).map((one) => one.id), ["Q4"]);
  assert.deepEqual(questionsFor(board(BOARD.waiting.questions.slice(0, 1)), placed), []);
});

test("a pick goes into the tray, another pick replaces it, and the same pick takes it out", () => {
  const tray = new Tray(null, "k");
  pick(tray, Q1, "a", mint);
  assert.equal(pickedOf(tray, Q1), "a");
  pick(tray, Q1, "b", mint);
  assert.equal(pickedOf(tray, Q1), "b");
  assert.equal(tray.drafts.length, 1);
  pick(tray, Q1, "b", mint);
  assert.equal(pickedOf(tray, Q1), null);
  assert.equal(tray.drafts.length, 0);
});

test("own words go into the tray as typed, replace a pick, and wiped out leave nothing", () => {
  const tray = new Tray(null, "k");
  pick(tray, Q1, "a", mint);
  write(tray, Q1, "k", mint);
  assert.equal(pickedOf(tray, Q1), null);
  assert.equal(wordsOf(tray, Q1), "k");
  const act = waitingDraft(tray, Q1).act;
  write(tray, Q1, "keep it ", mint);
  assert.equal(waitingDraft(tray, Q1).act, act, "typing keeps one draft");
  assert.equal(wordsOf(tray, Q1), "keep it");
  write(tray, Q1, "  ", mint);
  assert.equal(tray.drafts.length, 0);
});

test("a send carries only the block's questions' drafts, and leaves every other draft", () => {
  const tray = new Tray(null, "k");
  pick(tray, Q1, "a", mint);
  pick(tray, Q3, "b", mint);
  write(tray, Q2, "rename it", mint);
  const reach = { comms: true, to: "atlas", leadOf: () => "atlas" };
  const going = toSend(tray, [Q1, Q2], reach);
  assert.deepEqual(going.map((one) => one.item), ["Q1", "Q2"]);
  // With no comms, a pick and own words are both recorded.
  assert.deepEqual(toSend(tray, [Q1, Q2], { ...reach, comms: false }).map((one) => one.item), ["Q1", "Q2"]);
  // With no lead, own words still go, so the asker can be told or the page records them.
  const noLead = { comms: true, to: "each", leadOf: () => null };
  assert.deepEqual(toSend(tray, [Q1, Q2], noLead).map((one) => one.item), ["Q2"]);
});

test("the Send button counts the answers, and says Record with no comms", () => {
  assert.equal(sendAnswersWords(2, { comms: true }), "Send 2 answers");
  assert.equal(sendAnswersWords(1, { comms: true }), "Send 1 answer");
  assert.equal(sendAnswersWords(0, { comms: false }), "Record 0 answers");
  assert.match(goesWords("atlas@kestrel"), /^Answers go to atlas@kestrel, in whichever session holds that name/);
});

test("a send posts the drafts with to, takes the receipts and leaves the rest", async () => {
  const tray = new Tray(null, "k");
  pick(tray, Q1, "a", mint);
  pick(tray, Q3, "b", mint);
  const one = waitingDraft(tray, Q1);
  const bodies = [];
  const taken = [];
  const note = await sendDrafts(tray, [one], "atlas@kestrel", async (body) => {
    bodies.push(body);
    return { status: 200, data: { receipts: [{ act: one.act, holder: one.holder, item: "Q1", kind: "pick", state: "recorded" }],
                                  messages: [] } };
  }, (sent) => taken.push(sent.map((draft) => draft.item)));
  assert.equal(note, null);
  assert.equal(bodies.length, 1);
  assert.equal(bodies[0].to, "atlas@kestrel");
  assert.deepEqual(bodies[0].item, ["Q1"]);
  assert.deepEqual(taken, [["Q1"]]);
  assert.deepEqual(tray.sent.map((draft) => draft.item), ["Q1"]);
  assert.deepEqual(tray.drafts.map((draft) => draft.item), ["Q3"]);
});

test("a send with no answer leaves the drafts and says why", async () => {
  const tray = new Tray(null, "k");
  pick(tray, Q1, "a", mint);
  const note = await sendDrafts(tray, tray.drafts, EACH, async () => ({ status: 0, data: null }));
  assert.match(note, /^Not sent: no answer from the shell\./);
  assert.equal(tray.drafts.length, 1);
  assert.equal(tray.sent.length, 0);
});

test("every caller in a document gets the one tray, which tells each listener of a change", () => {
  const key = `shared-${mint()}`;
  const one = sharedTray(null, key);
  const other = sharedTray(null, key);
  assert.equal(one, other);
  assert.notEqual(sharedTray(null, `${key}-else`), one);
  let told = 0;
  const stop = other.listen(() => { told += 1; });
  pick(one, Q1, "a", mint);
  write(one, Q2, "words", mint);
  assert.equal(told, 2);
  stop();
  pick(one, Q1, "b", mint);
  assert.equal(told, 2);
});
