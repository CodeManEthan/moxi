import assert from "node:assert/strict";
import test from "node:test";

import { fullWords, historyLatest, historyLine, pieceBreaks, pieceRefusals } from "../src/history-model.ts";
import { repoItems } from "../src/items-model.ts";
import { todayLines } from "../src/opened-model.ts";
import { reposView } from "../src/rows-model.ts";
import { AT, T, TODAY, UTC, problem, record, repo, spec, value } from "./fixtures.mjs";

const GATE = "notes/secret-gate";
const RULES = "repo/commit-rules";
const LINT = "demo/prose-check";
const SPEC = "notes/snapshot";
const NAMES = new Map([[GATE, "secret-gate"], [RULES, "commit-rules"], [LINT, "prose-check"]]);
const words = (history, records = []) => historyLatest({ history, records }, NAMES, TODAY, UTC);

function count(piece, over = {}) {
  return { piece, committer: null, refused: 0, refused_at: [], broke: 0, broke_at: [], ...over };
}

function entry(over = {}) {
  return { piece: GATE, ended: "refused", at: T("11:24"), event: "pre-commit", count: 1,
           committer: null, line: null, file: null, reason: null, error: null, ...over };
}

function history(over = {}) {
  return { counts: [], entries: [], earlier: false, full_at: null, more: false, ...over };
}

test("Latest shows each piece's newest three times and counts the rest", () => {
  const times = [T("14:30"), T("14:15"), T("14:00")];
  const gate = count(GATE, { refused: 1, refused_at: times.slice(0, 1) });
  assert.equal(words(history({ counts: [gate] })), "1 refused today: secret-gate 14:30");
  gate.refused = 3;
  gate.refused_at = times;
  assert.equal(words(history({ counts: [gate] })), "3 refused today: secret-gate 14:00, 14:15, 14:30");
  gate.refused = 40;
  const rules = count(RULES, { refused: 1, refused_at: [T("15:47")] });
  assert.equal(words(history({ counts: [rules, gate] })),
    "41 refused today: secret-gate 14:00, 14:15, 14:30 and 37 more; commit-rules 15:47");
});

// A day of the clock's year is worded without its year: the tests that word one set the clock
// to the year their data speaks of.
const DATE_NOW = Date.parse("2026-11-18T12:00:00Z");

test("a full day has separate lower bounds, and names the day the list filled", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const counts = [
    count(GATE, { refused: 3, refused_at: [T("16:40"), T("14:30"), T("13:10")] }),
    count(LINT, { broke: 2, broke_at: [T("16:40"), T("14:30")] }),
  ];
  assert.equal(words(history({ counts, full_at: T("16:40") })),
    "3+ refused today: secret-gate · 2+ broke today: prose-check · the list was full at 16:40");
  const full = history({ full_at: T("23:10", "2026-11-17") });
  assert.equal(words(full), "The list was full at 23:10 yesterday, so today's refusals may be missing");
  assert.equal(fullWords(T("23:10", "2026-11-17"), "2026-11-16", TODAY, UTC),
    "the list was full on Nov 17 at 23:10");
  const all = { ...full, counts };
  assert.equal(pieceRefusals(all, GATE, UTC), "it refused at least 3 today");
  assert.equal(pieceBreaks(all, LINT, UTC), "it broke at least 2 times today");
});

test("folded history uses a supplied line before file and reason, and says how often", () => {
  const row = entry({ count: 12, file: "src/script.ts", reason: "contains a token", line: "a given line" });
  const folded = historyLine(row, false, NAMES, UTC);
  assert.equal(folded.what, "secret-gate refused a commit, 12 times, last at 11:24");
  assert.equal(folded.first, "a given line");
  const full = historyLine({ ...row, line: null }, true, NAMES, UTC);
  assert.equal(full.what, "secret-gate refused a commit, at least 12 times");
  assert.equal(full.first, "src/script.ts · contains a token");
  assert.equal(historyLine(entry({ ended: "broke", error: "RuntimeError" }), false, NAMES, UTC).first, "RuntimeError");
  assert.equal(historyLine(entry(), false, NAMES, UTC).first, null);
});

test("the open break and auto-commit take today's matches by piece or spec", () => {
  const kept = history({
    counts: [
      count(GATE, { committer: SPEC, refused: 3, refused_at: [T("21:00"), T("19:00"), T("18:45")] }),
      count(LINT, { broke: 2, broke_at: [T("19:00"), T("18:45")] }),
      count(GATE, { refused: 1, refused_at: [T("11:24")] }),
    ],
    entries: [
      entry({ at: T("21:00"), count: 3, committer: SPEC }),
      entry({ at: T("19:00"), piece: LINT, ended: "broke", count: 2 }),
      entry(),
    ],
  });
  const records = [
    record({ kind: "commit", spec: SPEC, piece: null, at: AT("18:45"), text: "the commit stopped" }),
    record({ piece: LINT, at: AT("18:46"), text: "the check stopped" }),
  ];
  const open = repo({ specs: [spec({ refused_since: T("18:45") })], records, history: kept });
  assert.equal(words(kept, records), "1 refused today: secret-gate 11:24");
  const lines = todayLines(open, TODAY, UTC);
  assert.deepEqual(lines.map((line) => [line.time, line.what, line.record !== null]), [
    ["21:00", "refused the auto-commit notes/snapshot, 3 times", true],
    ["19:00", "prose-check broke, 2 times", true],
    ["11:24", "secret-gate refused a commit", false],
  ]);
  assert.equal(pieceRefusals(kept, GATE, UTC), "it refused 4 today, last at 21:00");

  const full = { ...kept, full_at: T("21:00") };
  assert.deepEqual(todayLines({ ...open, history: full }, TODAY, UTC).map((line) => [line.time, line.what]), [
    ["18:46", "prose-check broke, at least 2 times"],
    ["18:45", "refused the auto-commit notes/snapshot, at least 3 times"],
    ["11:24", "secret-gate refused a commit, at least 1 time"],
  ]);
  assert.equal(pieceRefusals(full, GATE, UTC), "it refused at least 4 today");

  assert.equal(words(kept),
    "4 refused today: secret-gate 18:45, 19:00, 21:00 and 1 more · 2 broke today: prose-check 18:45, 19:00");
  const passed = { ...open, records: [], specs: [spec()] };
  assert.ok(todayLines(passed, TODAY, UTC).every((line) => line.record === null));
  assert.equal(repoItems(repo({ ...open, records: [], specs: [] }), { times: UTC }).length, 0);
});

test("the missing-module item shows its breaks with the full-day wording when full", () => {
  const counts = [count(LINT, { broke: 12, broke_at: [T("17:55"), T("17:30"), T("16:40")] })];
  const problems = [problem({ code: "no-module", piece: LINT, event: "pre-commit" })];
  const records = [record({ piece: LINT, at: AT("17:48") })];
  const dim = (full_at) => repoItems(repo({ records, problems, history: history({ counts, full_at }) }),
                                    { today: TODAY, times: UTC })[0].dim;
  assert.equal(dim(null).at(-1), "it broke 12 times today, last at 17:55");
  assert.equal(dim(T("17:55")).at(-1), "it broke at least 12 times today");
  assert.equal(pieceBreaks(history({ counts: [{ ...counts[0], broke: 2, broke_at: [T("17:55"), T("16:40")] }] }),
                           LINT, UTC), "it broke at 16:40 and 17:55");
});

test("today's news rises above quiet repos and stays below an open need", () => {
  const rows = [
    repo({ root: "/quiet", project: "a-quiet", history: null }),
    repo({ root: "/refused", project: "z-refused", history: history({
      counts: [count(GATE, { refused: 1, refused_at: [T("11:24")] })] }) }),
    repo({ root: "/needs", project: "needs", records: [record({ piece: LINT })] }),
  ];
  const seen = reposView(value({ repos: rows }), { times: UTC }).rows;
  assert.deepEqual(seen.map((row) => row.key), ["/needs", "/refused", "/quiet"]);
  assert.equal(seen[1].factHeavy, false);
  assert.equal(seen[2].latest, null);
  assert.deepEqual(todayLines(rows[0], TODAY, UTC), []);
});
