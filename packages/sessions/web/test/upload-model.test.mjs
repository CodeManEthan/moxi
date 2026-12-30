import assert from "node:assert/strict";
import test from "node:test";

import {
  countWords, fileLines, nameOf, parseFormats, parseRuns, runLine, shownRun, sizeWords, unfinished,
} from "../src/upload-model.ts";

const ZERO = { added: 0, updated: 0, unchanged: 0, kept: 0, here: 0, skipped: 0, refused: 0 };
const FILE = { n: 1, formats: ["claude-code"], counts: { ...ZERO, added: 1 }, members: 1, skipped: 0, refused: 0,
               reasons: [] };
const DONE = { run: "a".repeat(32), state: "done", opened: 1, at: 2, why: null, counts: { ...ZERO, added: 1 },
               files: [FILE, { ...FILE, n: 2, counts: ZERO, formats: [], skipped: 1 }] };

test("the formats and the runs of shape 1 are read, and anything else is not", () => {
  const formats = { shape: 1, formats: [{ name: "codex", line: "Codex rollouts" }], max_file_bytes: 10 };
  assert.deepEqual(parseFormats(formats), { formats: [{ name: "codex", line: "Codex rollouts" }], maxFileBytes: 10 });
  assert.equal(parseFormats({ ...formats, shape: 2 }), null);
  assert.equal(parseFormats({ ...formats, formats: [{ name: 1 }] }), null);
  assert.deepEqual(parseRuns({ shape: 1, runs: [DONE] }), [DONE]);
  assert.deepEqual(parseRuns({ shape: 1, runs: [{ ...DONE, counts: null, state: "open" }] })[0].counts, null);
  assert.equal(parseRuns({ shape: 1, runs: [{ ...DONE, files: [{ n: 1 }] }] }), null);
  assert.equal(parseRuns({ shape: 2, runs: [] }), null);
});

test("a file is named by its path in the folder, else by its name", () => {
  assert.equal(nameOf({ name: "a.jsonl", webkitRelativePath: "proj/s/a.jsonl" }), "proj/s/a.jsonl");
  assert.equal(nameOf({ name: "a.jsonl", webkitRelativePath: "" }), "a.jsonl");
  assert.equal(nameOf({ name: "a.jsonl" }, "/drop/a.jsonl"), "drop/a.jsonl");
});

test("the panel reads again while a run is open, queued or running", () => {
  assert.deepEqual(["open", "queued", "running", "done", "failed", null].map(unfinished),
                   [true, true, true, false, false, false]);
});

test("the run shown is the panel's own, else the newest unfinished one", () => {
  const open = { ...DONE, run: "b".repeat(32), state: "running", counts: null };
  assert.equal(shownRun([DONE, open], DONE.run), DONE);
  assert.equal(shownRun([open, DONE], null), open);
  assert.equal(shownRun([DONE], null), null);
});

test("each file's line is by its position, named only where the panel holds the names", () => {
  assert.deepEqual(fileLines(["s.jsonl", "notes.txt"], null, DONE), [
    { n: 1, name: "s.jsonl", detail: "1 added" }, { n: 2, name: "notes.txt", detail: "1 skipped" }]);
  assert.deepEqual(fileLines(null, null, DONE).map((line) => line.name), ["file 1", "file 2"]);
  const sending = fileLines(["a", "b", "c"], [{ sent: 2048, total: 4096, refused: null },
                                              { sent: 10, total: 10, refused: null },
                                              { sent: 0, total: 5, refused: "file 3's name is too long" }], null);
  assert.deepEqual(sending.map((line) => line.detail), ["2 KB of 4 KB", "10 B sent", "not sent: file 3's name is too long"]);
});

test("the run's line says its state, its counts, or why it failed", () => {
  assert.equal(runLine(DONE), "Done: 1 added");
  assert.equal(runLine({ ...DONE, counts: ZERO }), "Done: no session read");
  assert.equal(runLine({ ...DONE, state: "failed", why: "the upload failed" }), "Failed: the upload failed");
  assert.equal(runLine({ ...DONE, state: "queued", counts: null }), "Waiting to start");
  assert.equal(countWords({ ...ZERO, added: 2, unchanged: 1 }), "2 added, 1 unchanged");
  assert.deepEqual([500, 2048, 3.4 * 1024 * 1024, 40 * 1024 * 1024].map(sizeWords), ["500 B", "2 KB", "3.4 MB", "40 MB"]);
});
