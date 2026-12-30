import assert from "node:assert/strict";
import test from "node:test";

import { duration } from "../../../ui/web/src/times.ts";
import { parseBoard, soFarData } from "../src/feed.ts";
import {
  barWords, buildBars, buildWords, NOT_KNOWN, NOT_RECORDED_NOTE, roundBar, timeAddress, TOO_FEW, usualBox,
} from "../src/time-model.ts";

const columns = [
  { id: "design", part: "round" },
  { id: "verify-design", part: "round" },
  { id: "commission", part: "stage" },
  { id: "build", part: "stage" },
  { id: "finish", part: "stage" },
  { id: "close", part: "end" },
];
const START = Date.parse("2026-06-01T00:00:00Z") / 1000;
const HOUR = 3600;
/** The moment `hours` after the start, as the board writes it. */
const at = (hours) => (hours === null ? null : new Date((START + hours * HOUR) * 1000).toISOString());
const s = (hours) => START + hours * HOUR;
const cell = (state) => ({ state, settled: state === "done" });
const done = cell("done");
/** A build's stretches from `[part, from, to]`, in hours. */
const stretches = (...given) => given.map(([part, from, to]) => ({ part, from_at: at(from), to_at: at(to) }));
const line = (stage, times = [], { landed = false, started = times.length > 0, ...props } = {}) => ({
  kind: "stage", stage, branch: `work-${stage.toLowerCase()}`, after: [], times,
  cells: columns.map(({ id, part }) => (part !== "stage" ? null
    : id === "commission" ? (started ? done : cell("todo")) : landed ? done : cell("todo"))),
  ...props,
});
const own = (settled = true) => ({
  kind: "round", stage: null, branch: null,
  cells: columns.map(({ part }) => (part === "round" ? (settled ? done : cell("owed")) : null)),
});
const design = (to, from = 0) => ({ part: "design", id: null, from_at: at(from), to_at: at(to), blocks: [] });
const ask = (id, from, to, blocks = ["all"]) => ({ part: "question", id, from_at: at(from), to_at: at(to), blocks });
const round = (lines, { spans = [design(1)], settled = true, ...props } = {}) => ({
  name: "kestrel/parent", project: "kestrel", slug: "parent", opened_at: at(0), spans,
  lines: [own(settled), ...lines], ...props,
});
const board = (rounds, props) => ({ rounds, columns, doing: [], closed: [], unreadable: [], ...props });
const lengths = (hours) => ({ now: s(hours), duration });
const names = (bar) => bar.things.map((one) => [one.name, (one.from - START) / HOUR, (one.to - START) / HOUR]);

/** Fails unless the tiles cut `[from, to]` with no gap and no overlap. */
function assertTiled(bar) {
  let reached = bar.from;
  for (const tile of bar.tiles) {
    assert.equal(tile.from, reached, "a tile starts where the one before it ends");
    assert.ok(tile.to > tile.from, "a tile has a length");
    assert.ok(tile.thing.from <= tile.from && tile.thing.to >= tile.to, "a tile lies inside its thing");
    reached = tile.to;
  }
  assert.equal(reached, bar.to, "the tiles reach the bar's end");
}

/** A generator of numbers from a seed, the same in every run. */
function seeded(seed) {
  let state = seed;
  return () => {
    state = (state * 1103515245 + 12345) % 2147483648;
    return state / 2147483648;
  };
}

function shuffled(list, random) {
  const copy = [...list];
  for (let at_ = copy.length - 1; at_ > 0; at_ -= 1) {
    const other = Math.floor(random() * (at_ + 1));
    [copy[at_], copy[other]] = [copy[other], copy[at_]];
  }
  return copy;
}

test("a round with work left runs to now, and its things are the design, each build and what lies between", () => {
  const made = round([
    line("B1", stretches(["building", 3, 5], ["merging", 5, 6]), { landed: true }),
    line("B2", stretches(["building", 4, 9], ["to-check", 9, null])),
    line("B3"),
  ]);
  const bar = roundBar(made, board([made]), s(12));
  assert.deepEqual([bar.from, bar.to, bar.done], [s(0), s(12), false]);
  assert.deepEqual(names(bar), [
    ["the design", 0, 1], ["no build was running", 1, 3], ["work-b1", 3, 6], ["work-b2", 4, 12],
  ]);
  assertTiled(bar);
  // Where two builds run together the moment is the one's that began first.
  assert.deepEqual(bar.tiles.map((tile) => [tile.thing.name, (tile.from - START) / HOUR, (tile.to - START) / HOUR]), [
    ["the design", 0, 1], ["no build was running", 1, 3], ["work-b1", 3, 6], ["work-b2", 6, 12],
  ]);
  assert.equal(bar.longest.name, "work-b2");
  assert.deepEqual(barWords(bar, lengths(12)), {
    took: "Has taken 12h so far", longest: "work-b2, 8h", read: "12h. Longest: work-b2, 8h.",
  });
});

test("once every build is done the bar ends at the last landing, and the time since is no part of it", () => {
  const made = round([
    line("B1", stretches(["building", 2, 4], ["merging", 4, 5]), { landed: true }),
    line("B2", stretches(["building", 2, 3], ["merging", 3, 8]), { landed: true }),
  ]);
  const bar = roundBar(made, board([made]), s(100));
  assert.deepEqual([bar.from, bar.to, bar.done], [s(0), s(8), true]);
  assert.equal(barWords(bar, lengths(100)).took, "Took 8h, done 3d 20h ago");
  assertTiled(bar);
  // A build left, or a design that is unfinished again, runs it to now.
  const again = round(made.lines.slice(1), { settled: false });
  assert.equal(roundBar(again, board([again], { doing: [{ round: again.name, stage: null, place: "running" }] }),
    s(100)).to, s(100));
  const left = round([...made.lines.slice(1), line("B3")]);
  assert.equal(roundBar(left, board([left]), s(100)).to, s(100));
});

test("the longest single thing is marked, and of equals the earliest", () => {
  const made = round([
    line("B1", stretches(["building", 1, 5]), { landed: true }),
    line("B2", stretches(["building", 9, 13]), { landed: true }),
  ]);
  const bar = roundBar(made, board([made]), s(50));
  // B1, the gap between the builds and B2 are each four hours long.
  assert.deepEqual(names(bar).map(([name, from, to]) => [name, to - from]), [
    ["the design", 1], ["work-b1", 4], ["no build was running", 4], ["work-b2", 4],
  ]);
  assert.equal(bar.longest.name, "work-b1");
  const quiet = round([line("B1", stretches(["building", 1, 2]), { landed: true }),
                       line("B2", stretches(["building", 50, 51]), { landed: true })]);
  assert.equal(barWords(roundBar(quiet, board([quiet]), s(60)), lengths(60)).longest, "no build was running for 2d");
});

test("time with nothing going on is waiting for your answer while an ask holds builds up, cut where it opens and closes", () => {
  const made = round([
    line("B1", stretches(["building", 2, 4]), { landed: true }),
    line("B2", stretches(["building", 20, null])),
  ], { spans: [design(1), ask("Q1", 3, 10), ask("Q2", 8, 12, ["B2"]), ask("Q3", 13, 15, []),
               { part: "decision", id: "B1.M1", from_at: at(5), to_at: null, blocks: [] }] });
  const bar = roundBar(made, board([made]), s(30));
  assert.deepEqual(names(bar), [
    ["the design", 0, 1], ["no build was running", 1, 2], ["work-b1", 2, 4],
    // The asks that hold builds up overlap, so they are one wait; one that holds nothing isn't a wait.
    ["waiting for your answer", 4, 12], ["no build was running", 12, 20], ["work-b2", 20, 30],
  ]);
  assertTiled(bar);
  assert.equal(barWords(bar, lengths(30)).longest, "work-b2, 10h");
  const waiting = round([made.lines[1], line("B3")], { spans: [design(1), ask("Q1", 4, null)] });
  assert.equal(barWords(roundBar(waiting, board([waiting]), s(40)), lengths(40)).longest,
    "waiting for your answer for 1d 12h");
});

test("a round whose flow has no design step has no design in its bar", () => {
  const plain = { ...round([line("B1", stretches(["building", 3, 5]), { landed: true }), line("B2")]) };
  const noDesign = columns.filter((one) => one.id !== "design" && one.id !== "verify-design");
  plain.lines = plain.lines.map((one) => ({ ...one, cells: one.cells.slice(2) }));
  const bar = roundBar(plain, board([plain], { columns: noDesign }), s(9));
  assert.deepEqual(names(bar), [
    ["no build was running", 0, 3], ["work-b1", 3, 5], ["no build was running", 5, 9],
  ]);
  assert.deepEqual(buildBars(plain, board([plain], { columns: noDesign }), s(9)).map((one) => one.name), ["work-b1"]);
});

test("a stage that is a round of its own is a thing from that round's start to its last landing, or to now", () => {
  const child = (lines) => ({ ...round(lines, { spans: [design(5, 4)] }), name: "kestrel/child", slug: "child", opened_at: at(4) });
  const parent = (state) => round([line("B1", [], { round: "kestrel/child", branch: null, started: false, ...state })]);
  // Open with a build left: it runs to now.
  let own_ = child([line("B1", stretches(["building", 6, null]))]);
  let made = parent();
  let bar = roundBar(made, board([made, own_]), s(10));
  assert.deepEqual(names(bar), [["the design", 0, 1], ["no build was running", 1, 4], ["kestrel/child", 4, 10]]);
  assert.equal(bar.done, false);
  // Open and done: its last landing is this round's own.
  own_ = child([line("B1", stretches(["building", 6, 7]), { landed: true })]);
  bar = roundBar(made, board([made, own_]), s(10));
  assert.deepEqual([bar.done, bar.to], [true, s(7)]);
  // Ended: by the ends the board keeps for it.
  bar = roundBar(made, board([made], { closed: [{ name: "kestrel/child", how: "closed", from_at: at(2), to_at: at(6) }] }), s(10));
  assert.deepEqual(names(bar).at(-1), ["kestrel/child", 2, 6]);
  assert.equal(bar.to, s(6));
  // Two rounds that name each other are each followed once.
  const looped = { ...parent(), name: "kestrel/child", slug: "child" };
  looped.lines[1] = { ...looped.lines[1], round: made.name };
  assert.doesNotThrow(() => roundBar(made, board([made, looped]), s(10)));
  // One nobody opened yet is no thing.
  assert.deepEqual(names(roundBar(made, board([made]), s(10))), [["the design", 0, 1], ["no build was running", 1, 10]]);
});

test("every moment of a round is in exactly one thing, with no gap and no overlap, for any order of records", () => {
  const random = seeded(20260601);
  for (let run = 0; run < 300; run += 1) {
    const hours = () => Math.floor(random() * 40);
    const lines = [];
    for (let n = 1; n <= 1 + Math.floor(random() * 6); n += 1) {
      if (random() < 0.15) { lines.push(line(`B${n}`)); continue; }
      const cuts = [hours(), hours(), hours()].sort((a, b) => a - b);
      const open = random() < 0.4;
      lines.push(line(`B${n}`, stretches(["to-build", cuts[0], cuts[1]], ["building", cuts[1], cuts[2]],
        ["to-check", cuts[2], open ? null : cuts[2] + Math.floor(random() * 5)]), { landed: !open }));
    }
    const spans = [design(Math.floor(random() * 6))];
    for (let n = 1; n <= Math.floor(random() * 4); n += 1) {
      const from = hours();
      spans.push(ask(`Q${n}`, from, random() < 0.3 ? null : from + Math.floor(random() * 12),
        random() < 0.7 ? ["all"] : []));
    }
    const made = round(lines, { spans });
    const now = s(45);
    const bar = roundBar(made, board([made]), now);
    assertTiled(bar);
    // The waits are exactly what the design and the builds leave, and never overlap them.
    const going = bar.things.filter((one) => one.kind === "design" || one.kind === "build");
    const waits = bar.things.filter((one) => one.kind === "idle" || one.kind === "ask");
    for (const wait of waits) {
      assert.ok(going.every((one) => one.to <= wait.from || one.from >= wait.to));
      assert.ok(waits.every((one) => one === wait || one.to <= wait.from || one.from >= wait.to));
    }
    const held = bar.tiles.reduce((sum, tile) => sum + tile.to - tile.from, 0);
    assert.equal(held, bar.to - bar.from);
    // The same records in any order give the same bar.
    const mixed = round(shuffled(lines, random), { spans: shuffled(spans, random) });
    mixed.lines.forEach((one) => { if (one.times) one.times = shuffled(one.times, random); });
    assert.deepEqual(roundBar(mixed, board([mixed]), now), bar);
  }
});

test("a round the board gives no start or no end has no bar", () => {
  const made = round([line("B1", stretches(["building", 3, null]))]);
  // Work is left and the time now is not read yet.
  assert.equal(roundBar(made, board([made]), null), null);
  // An older board, with no opening, spans or times.
  const old = round([line("B1", undefined, { started: true })], { spans: [], opened_at: undefined });
  assert.equal(roundBar(old, board([old]), s(5)), null);
  assert.deepEqual(buildBars(old, board([old]), s(5)), []);
  // Done, with no end of any build on the board.
  const ended = round([line("B1", undefined, { started: true, landed: true })], { spans: [] });
  assert.equal(roundBar(ended, board([ended]), s(5)), null);
});

test("each build's time is a bar for the design and each started build, longest first, on one scale", () => {
  const made = round([
    line("B1", stretches(["to-build", 1, 2], ["building", 2, 4], ["to-check", 4, 9], ["checking", 9, 10],
      ["merging", 10, 11]), { landed: true }),
    line("B2", stretches(["building", 2, 4], ["to-check", 4, 5], ["to-check", 5, 6], ["merging", 6, null])),
    line("B3"),
  ], { spans: [design(2)] });
  const bars = buildBars(made, board([made]), s(22));
  assert.deepEqual(bars.map((one) => [one.name, (one.to - one.from) / HOUR, one.share]), [
    ["work-b2", 20, 1], ["work-b1", 10, 0.5], ["the design", 2, 0.1],
  ]);
  // Neighbours of one part are one stretch.
  assert.deepEqual(bars[0].pieces.map((one) => [one.part, (one.to - one.from) / HOUR]),
    [["building", 2], ["to-check", 2], ["merging", 16]]);
  assert.deepEqual(buildWords(bars[0], lengths(22)), {
    took: "20h", longest: "waiting to be merged, 16h", read: "work-b2: 20h. Longest: waiting to be merged, 16h.",
  });
  assert.equal(buildWords(bars[1], lengths(22)).longest, "waiting for its check, 5h");
  // The design has no stretches, so no longest one.
  assert.deepEqual([bars[2].pieces, buildWords(bars[2], lengths(22)).read], [[], "the design: 2h."]);
});

test("a stuck build's time since its last record is a stretch apart, and can be the longest", () => {
  const made = round([line("B1", stretches(["building", 1, 3], ["to-fix", 3, null]))]);
  const doing = (place) => [{ round: made.name, stage: "B1", place, step: "to-fix", last_at: at(5), held_by: [] }];
  const [stuck] = buildBars(made, board([made], { doing: doing("stuck") }), s(30));
  assert.deepEqual(stuck.pieces.map((one) => [one.part, one.words, (one.from - START) / HOUR, (one.to - START) / HOUR]), [
    ["building", "being built", 1, 3], ["to-fix", "to be fixed", 3, 5], ["quiet", "nothing has happened", 5, 30],
  ]);
  assert.equal(buildWords(stuck, lengths(30)).longest, "nothing has happened, 1d 1h");
  // A build that runs has none.
  const [running] = buildBars(made, board([made], { doing: doing("running") }), s(30));
  assert.deepEqual(running.pieces.map((one) => one.part), ["building", "to-fix"]);
});

test("a stretch whose step the log does not name in full is drawn with the words served, and a longest one nobody recorded isn't named", () => {
  const made = round([
    line("B1", stretches(["not recorded", 1, 9], ["being built and checked", 9, 10], ["merging", 10, 11]), { landed: true }),
    line("B2", stretches(["not recorded", 2, 3], ["being fixed or waiting for its check", 3, 8], ["merging", 8, 9]),
      { landed: true }),
  ]);
  const [first, second] = buildBars(made, board([made]), s(20));
  assert.deepEqual(first.pieces.map((one) => one.words), ["not recorded", "being built and checked", "waiting to be merged"]);
  assert.deepEqual([first.longest, first.note], [null, NOT_RECORDED_NOTE]);
  assert.equal(buildWords(first, lengths(20)).read, "work-b1: 10h. Its steps weren't recorded.");
  assert.equal(buildWords(second, lengths(20)).longest, "being fixed or waiting for its check, 5h");
  // Such a stretch counts in no usual time: the box shows only what the server counted.
  const served = { all: { builds: 6, needed: 5, took_s: 9 * HOUR, parts: [
    { part: "building", s: null, builds: 0 }, { part: "merging", s: HOUR, builds: 6 }] }, by_project: {} };
  assert.deepEqual(usualBox(served, null, lengths(20)).rows.map((row) => [row.label, row.value]),
    [["Being built", NOT_KNOWN], ["Waiting to be merged", "1h"]]);
});

const part = (name, seconds, builds) => ({ part: name, s: seconds, builds });
const USUAL = {
  all: { builds: 40, needed: 5, took_s: 5.5 * HOUR, parts: [
    part("building", 48 * 60, 29), part("to-check", 17 * 60, 40), part("checking", 30 * 60, 40),
    part("fixing", HOUR, 9), part("merging", 2 * HOUR, 40)] },
  by_project: {
    kestrel: { builds: 7, needed: 5, took_s: 3 * HOUR, parts: [
      part("building", HOUR, 7), part("to-check", 2 * HOUR, 6), part("checking", 600, 5),
      part("fixing", null, 3), part("merging", 2 * HOUR, 7)] },
    osprey: { builds: 4, needed: 5, took_s: null, parts: [part("building", null, 4)] },
  },
};

test("the box gives the middle value the server took from the newest landed builds, and the slowest part", () => {
  const box = usualBox(USUAL, null, lengths(0));
  assert.equal(box.state, "known");
  assert.equal(box.lead, "A build usually takes about 5h 30m. The slowest part is waiting to be merged.");
  assert.deepEqual(box.rows.map((row) => [row.label, row.value, row.slowest]), [
    ["Being built", "48m", false], ["Waiting for its check", "17m", false], ["Being checked", "30m", false],
    ["Being fixed", "1h, when it is sent back (9 of 40)", false], ["Waiting to be merged", "2h", true],
  ]);
  assert.deepEqual(box.rows.map((row) => row.share), [0.4, 17 / 120, 0.25, 0.5, 1]);
  // It says how many builds the values are from and that each is a middle value; it draws no sum.
  assert.match(box.from, /^From the newest 40 builds that landed\. Each time is the middle one: half took less and half took more/);
  assert.ok(!/\d+h|\d+m/.test(box.from));
});

test("the box follows the project picker, a step below five builds is not known yet, and equals mark the first", () => {
  const box = usualBox(USUAL, "kestrel", lengths(0));
  assert.equal(box.lead, "A build usually takes about 3h. The slowest part is waiting for its check.");
  assert.deepEqual(box.rows.map((row) => [row.part, row.value, row.known, row.slowest]), [
    ["building", "1h", true, false], ["to-check", "2h", true, true], ["checking", "10m", true, false],
    ["fixing", NOT_KNOWN, false, false], ["merging", "2h", true, false],
  ]);
  assert.match(box.from, /^From the newest 7 builds/);
});

test("with fewer than five landed builds the box says only that, and nothing else is shown", () => {
  for (const project of ["osprey", "nobody"]) {
    assert.deepEqual(usualBox(USUAL, project, lengths(0)), { state: "few", lead: TOO_FEW, rows: [], from: "" });
  }
  const four = { all: { builds: 4, needed: 5, took_s: null, parts: USUAL.all.parts }, by_project: {} };
  assert.deepEqual(usualBox(four, null, lengths(0)), { state: "few", lead: TOO_FEW, rows: [], from: "" });
  // Five is enough.
  const five = { all: { ...USUAL.all, builds: 5 }, by_project: {} };
  assert.equal(usualBox(five, null, lengths(0)).state, "known");
});

test("a board still being read never says too few builds, and its rounds get no number", () => {
  const soFar = parseBoard(soFarData({ today: "2026-06-01", columns, waiting: {}, rounds: [], closed: [] }));
  assert.equal(soFar.usual_parts, undefined);
  const box = usualBox(soFar.usual_parts, null, lengths(0), { reading: true });
  assert.deepEqual(box, { state: "reading", lead: "still reading", rows: [], from: "" });
  assert.ok(!/\b0\b|few/i.test(box.lead));
  // A whole board from a server that sends no usual parts says too few, as with none landed.
  assert.equal(usualBox(null, null, lengths(0)).state, "few");
});

test("the board's usual parts are read as served, and an entry that doesn't read is left out", () => {
  const data = { today: "2026-06-01", state: "up", columns, waiting: {}, rounds: [], usual_parts: {
    all: USUAL.all, by_project: { kestrel: USUAL.by_project.kestrel, broken: { builds: "many" } } } };
  const read = parseBoard(data).usual_parts;
  assert.deepEqual(read.all, USUAL.all);
  assert.deepEqual(Object.keys(read.by_project), ["kestrel"]);
  assert.ok(!("usual_parts" in parseBoard({ ...data, usual_parts: undefined })));
  assert.ok(!("usual_parts" in parseBoard({ ...data, usual_parts: { all: null } })));
});

test("the time parts have addresses of their own, and every other address is left to the page", () => {
  assert.deepEqual(timeAddress("usual"), { kind: "usual", project: null });
  assert.deepEqual(timeAddress("usual/kestrel"), { kind: "usual", project: "kestrel" });
  assert.deepEqual(timeAddress("/times/kestrel/billing-export/"), { kind: "times", round: "kestrel/billing-export" });
  assert.deepEqual(timeAddress("times/kestrel/a%20b"), { kind: "times", round: "kestrel/a b" });
  for (const other of ["", "round/kestrel/x", "times/kestrel", "times/kestrel/-", "times/kestrel/x/y", "usual/x/y", "times/%E0/x"]) {
    assert.equal(timeAddress(other), null);
  }
});
