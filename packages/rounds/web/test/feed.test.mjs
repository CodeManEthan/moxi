import assert from "node:assert/strict";
import test from "node:test";

import { BEHIND_AGAIN_MS, Feed, parseBoard, READING_AGAIN_MS, readRecord, RETRIES, soFarData } from "../src/feed.ts";

const settled = () => new Promise((done) => setImmediate(done));

const ROUND = { name: "kestrel/a", project: "kestrel", slug: "a", group: "moving", phrase: [], mine: 0, rev: "r1",
                lines: [{ kind: "round", stage: null, branch: null, fold: null, phrase: [], cells: [] }],
                folds: { more: 0, landed: 0, not_started: { n: 0, ready: 0, held: 0, child: 0 } } };
const BOARD = {
  today: "2026-11-21", home: "/home/u", read_at: "2026-11-21T12:00:00Z", state: "up", detail: null,
  columns: [{ id: "design", label: "design", part: "round" }],
  waiting: { questions: [{ holder: "kestrel/a", id: "Q1", text: "Which?" }], parked_questions: [], decisions: [], waits: [],
             switches: [], parked: 1 },
  recent: [], rounds: [ROUND], closed: [], unreadable: [], notices: [],
  doing: [],
  usual: { kestrel: { low_s: 600, high_s: 9000, builds: 40, needed: 20, guess: false } },
};
const MARK = "a1b2c3d4.7";
const UP = { now: 1000, ...BOARD, mark: MARK, behind: false, reading: null };
const READ_AT = Date.parse(BOARD.read_at) / 1000;
const READING = { now: 1000, mark: "a1b2c3d4.0", behind: false, reading: { done: 120, of: 222 } };
const event = (mark, read_at = BOARD.read_at, reading = null) => ({ mark, read_at, reading });

/** A feed over `answers`, read in order; the clock reads 400. */
function feedOf(answers) {
  const reads = [];
  const waits = [];
  let changes = 0;
  const feed = new Feed(async () => { reads.push(1); return answers.shift() ?? { status: 0, data: null }; },
                        parseBoard, () => { changes += 1; },
                        { wait: async (ms) => { waits.push(ms); }, clock: () => 400 });
  return { feed, reads, waits, changes: () => changes };
}

test("parseBoard takes the route's and the topic's value", () => {
  assert.deepEqual(parseBoard(BOARD), BOARD);
  assert.deepEqual(parseBoard(UP), BOARD);
  assert.equal(parseBoard({ ...BOARD, home: "" }).home, null);
  assert.equal(parseBoard({ ...BOARD, detail: 3 }).detail, null);
});

test("parseBoard keeps the usage words it can read, and reads an older board's none as empty", () => {
  const words = { text: "usual usage not known yet", title: "" };
  assert.equal(parseBoard(BOARD).usual_usage, undefined);
  assert.equal(parseBoard(BOARD).build_usage, undefined);
  const read = parseBoard({ ...BOARD, usual_usage: { kestrel: words, osprey: null, wren: { text: 3, title: "" },
                                                     heron: { text: "", title: "" } },
                            build_usage: { "kestrel/a:B1": { ...words, size: 12 } } });
  assert.deepEqual(read.usual_usage, { kestrel: words });
  assert.deepEqual(read.build_usage, { "kestrel/a:B1": words });
  const wrong = parseBoard({ ...BOARD, usual_usage: [words], build_usage: "x" });
  assert.deepEqual([wrong.usual_usage, wrong.build_usage], [undefined, undefined]);
});

test("parseBoard keeps a landed build's usage words, and an older board's none is left out", () => {
  const words = { text: "inside its usual range: about 0.3 of the 100 points of Acct A's week, if it had all run there",
                  title: "Judged by its size." };
  assert.equal(parseBoard(BOARD).landed_usage, undefined);
  const read = parseBoard({ ...BOARD, landed_usage: { "kestrel/a:B1:3": { ...words, size: 12 }, "kestrel/a:B2:9": 4,
                                                      "kestrel/a:B3:11": { text: "", title: "" } } });
  assert.deepEqual(read.landed_usage, { "kestrel/a:B1:3": words });
  assert.equal(parseBoard({ ...BOARD, landed_usage: [words] }).landed_usage, undefined);
  // A newer board's key an older page does not know is read past; the rest reads as before.
  assert.deepEqual(parseBoard({ ...BOARD, landed_usage: { "kestrel/a:B1:3": words } }).rounds, parseBoard(BOARD).rounds);
});

test("parseBoard keeps each repo's usual time it can read, and reads an older board's none as empty", () => {
  const { usual, ...older } = BOARD;
  assert.deepEqual(parseBoard(older).usual, {});
  assert.deepEqual(parseBoard({ ...BOARD, usual: [] }).usual, {});
  assert.deepEqual(parseBoard({ ...BOARD, usual: { ...usual, osprey: null, wren: { builds: "3" } } }).usual, usual);
});

test("parseBoard refuses what isn't the shape, and drops rows it can't draw", () => {
  for (const bad of [null, 5, "x", [], { ...BOARD, today: 1 }, { ...BOARD, rounds: {} }, { ...BOARD, waiting: [] },
                     { ...BOARD, columns: null }, { ...BOARD, state: null }]) {
    assert.equal(parseBoard(bad), null, JSON.stringify(bad));
  }
  const kept = parseBoard({ ...BOARD, rounds: [ROUND, { name: "kestrel/b", lines: [] }, { lines: ROUND.lines }, null, 7],
                            waiting: { ...BOARD.waiting, questions: [{ holder: "x" }, ...BOARD.waiting.questions] } });
  assert.deepEqual(kept.rounds, [ROUND]);
  assert.deepEqual(kept.waiting.questions, BOARD.waiting.questions);
  assert.deepEqual(parseBoard({ ...BOARD, recent: undefined, closed: "x", unreadable: [{ reason: "r" }] }).closed, []);
});

test("a 200 gives the value and the server clock's offset", async () => {
  const { feed, changes } = feedOf([{ status: 200, data: UP }]);
  assert.equal(feed.loading, true);
  await feed.refresh();
  assert.equal(feed.loading, false);
  assert.deepEqual(feed.value, BOARD);
  assert.equal(feed.offset, 600);
  // The foot's time is the board's own read, not the answer's.
  assert.equal(feed.readAt, READ_AT);
  assert.equal(feed.mark, MARK);
  assert.equal(feed.behind, false);
  assert.equal(feed.now(), 1000);
  assert.equal(feed.failure, null);
  assert.equal(changes(), 1);
});

test("a 503 is read again after 1 s; four 503s are a failure", async () => {
  const once = feedOf([{ status: 503, data: null }, { status: 200, data: UP }]);
  await once.feed.refresh();
  assert.equal(once.reads.length, 2);
  assert.deepEqual(once.waits, [1000]);
  assert.equal(once.feed.failure, null);
  const busy = { status: 503, data: null };
  const always = feedOf([busy, busy, busy, busy, { status: 200, data: UP }]);
  await always.feed.refresh();
  assert.equal(always.reads.length, RETRIES + 1);
  assert.deepEqual(always.feed.failure, { status: 503, why: "rounds' page server answered 503" });
});

test("every other answer is a failure, and the last value is kept", async () => {
  for (const [answer, why] of [
    [{ status: 500, data: null }, "rounds' page server answered 500"],
    [{ status: 0, data: null }, "no answer from the shell"],
    [{ status: 200, data: null }, "rounds' page server sent an answer that can't be read"],
    [{ status: 200, data: BOARD }, "rounds' page server sent an answer that can't be read"],
  ]) {
    const { feed } = feedOf([{ status: 200, data: UP }, answer]);
    await feed.refresh();
    await feed.refresh();
    assert.equal(feed.failure?.why, why, JSON.stringify(answer));
    assert.equal(feed.value.rounds.length, 1);
  }
});

test("a 404 means the module went away", async () => {
  const { feed } = feedOf([{ status: 404, data: null }]);
  await feed.refresh();
  assert.equal(feed.gone, true);
  assert.equal(feed.failure, null);
});

test("a topic event with the mark shown reads nothing; another mark, or one it can't read, reads the route", async () => {
  const same = feedOf([{ status: 200, data: UP }]);
  await same.feed.refresh();
  same.feed.topic(event(MARK, "2026-11-21T12:00:20Z"));
  assert.equal(same.reads.length, 1);
  assert.equal(same.feed.readAt, READ_AT + 20);
  assert.equal(same.changes(), 2);

  // Another server start: the same count, another word.
  for (const data of [event("a1b2c3d4.8"), event("ffff0000.7"), { nope: true }, { ...BOARD }]) {
    const other = feedOf([{ status: 200, data: UP }, { status: 200, data: UP }]);
    await other.feed.refresh();
    other.feed.topic(data);
    await settled();
    assert.equal(other.reads.length, 2, JSON.stringify(data));
  }

  const failed = feedOf([{ status: 500, data: null }, { status: 200, data: UP }]);
  await failed.feed.refresh();
  failed.feed.topic(event(MARK));
  await settled();
  assert.equal(failed.reads.length, 2);
  assert.equal(failed.feed.failure, null);
});

test("each value taken counts, a read's or an event's with the mark shown, also at the same read_at; a failure does not", async () => {
  const { feed } = feedOf([{ status: 200, data: UP }, { status: 500, data: null }, { status: 200, data: UP }]);
  assert.equal(feed.taken, 0);
  await feed.refresh();
  assert.equal(feed.taken, 1);
  // The same second's gather: read_at is as it was, and the value is still a new one.
  feed.topic(event(MARK));
  assert.equal(feed.taken, 2);
  await feed.refresh();
  assert.equal(feed.taken, 2);
  // After the failure an event with the same mark reads again.
  feed.topic(event(MARK));
  await settled();
  assert.equal(feed.taken, 3);
});

/** A feed whose waits stay pending until `release` lets them go; `shown` says whether
 * the page is shown. */
function heldFeed(answers, shown = { now: true }) {
  const reads = [];
  const pending = [];
  const feed = new Feed(async () => { reads.push(1); return answers.shift() ?? { status: 0, data: null }; },
                        parseBoard, () => {},
                        { wait: (ms) => new Promise((done) => pending.push({ ms, done })), clock: () => 400,
                          shown: () => shown.now });
  const release = async (ms) => {
    for (const one of pending.splice(0).filter((wait) => wait.ms === ms)) one.done();
    await settled();
    await settled();
  };
  return { feed, reads, pending, release };
}

test("a board behind waits for the next mark, or reads by itself after 30 s while the page is shown", async () => {
  const behind = { status: 200, data: { ...UP, behind: true } };
  const marked = heldFeed([behind, { status: 200, data: UP }]);
  await marked.feed.refresh();
  assert.equal(marked.feed.behind, true);
  assert.deepEqual(marked.pending.map((one) => one.ms), [BEHIND_AGAIN_MS]);
  marked.feed.topic(event("a1b2c3d4.8"));
  await settled();
  assert.equal(marked.reads.length, 2);
  assert.equal(marked.feed.behind, false);
  // The timer of the older answer reads nothing.
  await marked.release(BEHIND_AGAIN_MS);
  assert.equal(marked.reads.length, 2);

  const alone = heldFeed([behind, { status: 200, data: UP }]);
  await alone.feed.refresh();
  await alone.release(BEHIND_AGAIN_MS);
  assert.equal(alone.reads.length, 2);

  const shown = { now: false };
  const hidden = heldFeed([behind], shown);
  await hidden.feed.refresh();
  await hidden.release(BEHIND_AGAIN_MS);
  assert.equal(hidden.reads.length, 1);

  // The gather done with nothing changed: the same mark, read later, is no longer behind.
  const caught = heldFeed([behind]);
  await caught.feed.refresh();
  caught.feed.topic(event(MARK, "2026-11-21T12:00:20Z"));
  assert.equal(caught.feed.behind, false);
  assert.equal(caught.reads.length, 1);
});

test("what the first reading has read so far is kept beside the count, and goes with the board", async () => {
  const soFar = { today: BOARD.today, columns: BOARD.columns, waiting: BOARD.waiting,
                  counted: { questions: [{ holder: "kestrel/a", id: "Q1" }], decisions: [], jobs: 0, switches: 0 },
                  closed: [], notices: [], rounds: [ROUND] };
  const { feed, reads, release } = heldFeed([{ status: 200, data: { ...READING, so_far: soFar } },
                                             { status: 200, data: READING }, { status: 200, data: UP }]);
  await feed.refresh();
  // No board yet: the page alone draws what is read so far, as a board with no strip.
  assert.equal(feed.value, null);
  const drawn = parseBoard(feed.soFar);
  assert.deepEqual(drawn.rounds, [ROUND]);
  assert.deepEqual(drawn.waiting, BOARD.waiting);
  assert.deepEqual([drawn.recent, drawn.unreadable, drawn.usual, drawn.read_at], [[], [], {}, ""]);
  // Where each build stands isn't worked out yet, so the lists that need it say so.
  assert.equal(drawn.doing, null);
  assert.deepEqual(feed.soFar.counted, soFar.counted);
  // A reading answer before what every row shares is read has none.
  await release(READING_AGAIN_MS);
  assert.equal(feed.value, null);
  assert.equal(feed.soFar, null);
  await release(READING_AGAIN_MS);
  assert.equal(reads.length, 3);
  assert.deepEqual(feed.value, BOARD);
  assert.equal(feed.soFar, null);
  assert.equal(soFarData("not one"), null);
});

test("a reading answer is no value and no failure, counts, and reads again after 2 s", async () => {
  const { feed, reads, pending, release } = heldFeed([{ status: 200, data: READING }, { status: 200, data: UP }]);
  await feed.refresh();
  assert.equal(feed.value, null);
  assert.equal(feed.failure, null);
  assert.equal(feed.loading, true);
  assert.deepEqual(feed.reading, { done: 120, of: 222 });
  assert.deepEqual(pending.map((one) => one.ms), [READING_AGAIN_MS]);
  // An event of the same reading moves the count with no read.
  feed.topic(event("a1b2c3d4.0", null, { done: 150, of: 222 }));
  assert.deepEqual(feed.reading, { done: 150, of: 222 });
  assert.equal(reads.length, 1);
  await release(READING_AGAIN_MS);
  assert.equal(reads.length, 2);
  assert.deepEqual(feed.value, BOARD);
  assert.equal(feed.reading, null);
  assert.equal(feed.loading, false);
});

test("a count never goes down for one start of the server; another start's is taken as it is", async () => {
  const START = "a1b2c3d4.0";
  const count = (done, of = 222) => ({ done, of });
  const answer = (done, of) => ({ status: 200, data: { ...READING, reading: count(done, of) } });
  const { feed, reads, release } = heldFeed([answer(120), answer(100), answer(0, 0), answer(180)]);
  await feed.refresh();
  // The topic's stored count, older than the route's.
  feed.topic(event(START, null, count(90)));
  assert.deepEqual(feed.reading, count(120));
  feed.topic(event(START, null, count(150)));
  assert.deepEqual(feed.reading, count(150));
  // The route's answers, older than the topic's.
  await release(READING_AGAIN_MS);
  assert.equal(reads.length, 2);
  assert.deepEqual(feed.reading, count(150));
  await release(READING_AGAIN_MS);
  assert.deepEqual(feed.reading, count(150));
  await release(READING_AGAIN_MS);
  assert.deepEqual(feed.reading, count(180));
  // Another start of the server begins at nothing.
  feed.topic(event("0f0f0f0f.0", null, count(3)));
  assert.deepEqual(feed.reading, count(3));
  const zero = heldFeed([answer(0, 0)]);
  const first = zero.feed.refresh();
  zero.feed.topic(event(START, null, count(0)));
  await first;
  assert.deepEqual(zero.feed.reading, count(0));
});

test("an event during the first read shows its count at once, or waits for that read's own board", async () => {
  const during = async (told, answers = [{ status: 200, data: UP }]) => {
    const made = heldFeed(answers);
    const first = made.feed.refresh();
    made.feed.topic(told);
    const early = made.feed.reading;
    await first;
    return { ...made, early };
  };
  const counted = await during(event("a1b2c3d4.0", null, { done: 7, of: 222 }));
  assert.deepEqual(counted.early, { done: 7, of: 222 });
  assert.equal(counted.reads.length, 1);
  assert.equal(counted.feed.reading, null);
  // The board the read gave: no second read of the whole board.
  const same = await during(event(MARK));
  assert.equal(same.reads.length, 1);
  assert.deepEqual(same.feed.value, BOARD);
  // The same board read again later, told before the read's answer came.
  const later = await during(event(MARK, "2026-11-21T12:00:05Z"), [{ status: 200, data: { ...UP, behind: true } }]);
  assert.equal(later.reads.length, 1);
  assert.equal(later.feed.readAt, READ_AT + 5);
  assert.equal(later.feed.behind, false);
  // An event no newer than a board behind leaves it behind.
  const behind = await during(event(MARK), [{ status: 200, data: { ...UP, behind: true } }, { status: 200, data: UP }]);
  assert.equal(behind.feed.behind, true);
  // Another board, a reading answer or a failure: one more read.
  const NEXT = { status: 200, data: { ...UP, mark: "a1b2c3d4.8" } };
  for (const answer of [{ status: 200, data: UP }, { status: 200, data: READING }, { status: 500, data: null }]) {
    const other = await during(event("a1b2c3d4.8"), [answer, NEXT]);
    assert.equal(other.reads.length, 2);
    assert.equal(other.feed.mark, "a1b2c3d4.8");
    assert.deepEqual(other.feed.value, BOARD);
  }
});

test("a server started again under an open page keeps the board shown until the new one", async () => {
  const { feed, reads, release } = heldFeed([{ status: 200, data: UP }, { status: 200, data: READING },
                                             { status: 200, data: { ...UP, mark: "a1b2c3d4.1" } }]);
  await feed.refresh();
  feed.topic(event("a1b2c3d4.0", null, { done: 0, of: 222 }));
  await settled();
  assert.equal(reads.length, 2);
  assert.deepEqual(feed.value, BOARD);
  assert.deepEqual(feed.reading, { done: 120, of: 222 });
  await release(READING_AGAIN_MS);
  assert.equal(feed.reading, null);
  assert.equal(feed.mark, "a1b2c3d4.1");
});

test("an older page's parser reads the route at a new event and refuses a reading answer", () => {
  // parseBoard is the parser an older page has: a new event and a reading answer are no board.
  assert.equal(parseBoard(event(MARK)), null);
  assert.equal(parseBoard(READING), null);
  assert.deepEqual(parseBoard(UP), BOARD);
});

test("a refresh during a read makes one more read; a closed feed drops what comes after", async () => {
  const { feed, reads } = feedOf([{ status: 200, data: UP }, { status: 200, data: UP }, { status: 200, data: UP }]);
  const first = feed.refresh();
  feed.refresh();
  feed.refresh();
  await first;
  assert.equal(reads.length, 2);
  const closing = feedOf([{ status: 200, data: UP }]);
  const pending = closing.feed.refresh();
  closing.feed.close();
  await pending;
  closing.feed.topic(BOARD);
  assert.equal(closing.changes(), 0);
});

test("a record read: the record, gone, reading, or the failure, with the 503 retries", async () => {
  const answers = (list) => async () => list.shift();
  const record = { round: "kestrel/a", column: "design" };
  assert.deepEqual(await readRecord(answers([{ status: 200, data: { gone: false, record } }])), { kind: "record", record });
  assert.deepEqual(await readRecord(answers([{ status: 200, data: { gone: true, record: null } }])), { kind: "gone" });
  // While the first board is read, what is asked is kept: never "not an open round".
  assert.deepEqual(await readRecord(answers([{ status: 200, data: { gone: false, reading: true, record: null } }])),
                   { kind: "reading" });
  assert.deepEqual(await readRecord(answers([{ status: 503, data: null }, { status: 200, data: { gone: true, record: null } }]),
                                    { wait: async () => {} }), { kind: "gone" });
  assert.deepEqual(await readRecord(answers([{ status: 400, data: { error: "x" } }])),
                   { kind: "failed", failure: { status: 400, why: "rounds' page server answered 400" } });
  assert.deepEqual(await readRecord(answers([{ status: 200, data: { record } }])),
                   { kind: "failed", failure: { status: 200, why: "rounds' page server sent an answer that can't be read" } });
});

test("the board keeps the parked questions, apart from what waits", () => {
  const parked = { holder: "kestrel/a", id: "Q2", text: "Later?", until: "B1 finished" };
  const value = parseBoard({ ...BOARD, waiting: { ...BOARD.waiting, parked_questions: [parked, { id: 3 }] } });
  assert.deepEqual(value.waiting.parked_questions, [parked]);
  assert.deepEqual(parseBoard(BOARD).waiting.parked_questions, []);
});
