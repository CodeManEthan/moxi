import assert from "node:assert/strict";
import test from "node:test";

import { noRawTimes, timesFor } from "../../../ui/web/src/times.ts";

import { parseQueue } from "../src/feed.ts";
import {
  entryRoomText, groupJobs, jobKindText, parseQueueAct, parseQueueDetail, parseQueueTick,
  placeHref, positionText, queueCounts, queueReport, runBoundText, sessionLink, shortStamp, wallClockText,
} from "../src/queue-model.ts";
import { countsText } from "../src/queue-model.ts";

test("parseQueue preserves rotation entry order and waiting job order without sorting", () => {
  const parsed = parseQueue({
    state: "up",
    detail: null,
    presets_error: null,
    walked: 3,
    entries: [
      { name: "z-codex", harness: "codex", in_rotation: true, max_running: 4, running: 1,
        wall_clock_s: 14400, target: "headless", accepts: ["build"], has_rule: true, pulled: true,
        answer: { has_room: false, wrap: false, reason: "at-mark", why: "5h at 93%",
                  window: "5h", used_percent: 93, room_at: "14:20", room_expected: "2026-12-01 14:20Z",
                  at: "2026-12-01T10:00:00Z" },
        refused: [], warnings: [], wrap_marks_note: null },
      { name: "a-grok", harness: "grok", in_rotation: false, max_running: 1, running: 0,
        wall_clock_s: 10800, target: "headless", accepts: ["trial"], has_rule: false, pulled: false,
        answer: null, refused: ["bad preset"], warnings: [],
        wrap_marks_note: "wrap_marks can't reach its runs: grok runs without turns" },
    ],
    jobs: [
      { seq: 5, job_id: "z-run", group: "running", state: "running", reason: null, work: "build",
        harness: "codex", harnesses: ["codex"], summary: null, cwd: "/w/r", entry: "z-codex",
        position: null, moved_first: false, model: "gpt-5.6-sol", run_harness: "codex",
        since: "2026-12-01T10:00:00Z", ends_by: "2026-12-01T14:00:00Z", bound_s: 14400,
        bound_from: "entry", request_id: "req-1", session_id: "sess-1", ended_by_hand: false,
        created_at: "2026-12-01T09:50:00Z", updated_at: "2026-12-01T10:00:00Z", ended_at: null },
      { seq: 9, job_id: "b-first", group: "waiting", state: "waiting", reason: "full z-codex",
        work: "build", harness: "claude,codex", harnesses: ["claude", "codex"], summary: null,
        cwd: "/w/b", entry: null, position: 1, moved_first: true, model: null, run_harness: null,
        since: null, ends_by: null, bound_s: null, bound_from: null, request_id: null,
        session_id: null, ended_by_hand: false,
        created_at: "2026-12-01T09:55:00Z", updated_at: "2026-12-01T09:56:00Z", ended_at: null },
      { seq: 2, job_id: "a-second", group: "waiting", state: "waiting", reason: null, work: "build",
        harness: "any", harnesses: null, summary: null, cwd: "/w/a", entry: null, position: 2,
        moved_first: false, model: null, run_harness: null, since: null, ends_by: null,
        bound_s: null, bound_from: null, request_id: null, session_id: null, ended_by_hand: false,
        created_at: "2026-12-01T09:40:00Z", updated_at: "2026-12-01T09:40:00Z", ended_at: null },
      { seq: 3, job_id: "h-held", group: "waiting", state: "held", reason: "paused by hand",
        work: "build", harness: "any", harnesses: null, summary: null, cwd: "/w/h", entry: null,
        position: null, moved_first: false, model: null, run_harness: null, since: null,
        ends_by: null, bound_s: null, bound_from: null, request_id: null, session_id: null,
        ended_by_hand: false,
        created_at: "2026-12-01T09:45:00Z", updated_at: "2026-12-01T09:45:00Z", ended_at: null },
      { seq: 1, job_id: "old-done", group: "ended", state: "done", reason: "done", work: "check",
        harness: "claude", harnesses: ["claude"], summary: null, cwd: "/w/d", entry: "claude",
        position: null, moved_first: false, model: null, run_harness: null, since: null,
        ends_by: null, bound_s: null, bound_from: null, request_id: null, session_id: null,
        ended_by_hand: false,
        created_at: "2026-12-01T08:00:00Z", updated_at: "2026-12-01T08:10:00Z",
        ended_at: "2026-12-01T08:10:00Z" },
    ],
  });

  assert.ok(parsed !== null && parsed.state === "up");
  assert.deepEqual(parsed.entries.map((entry) => entry.name), ["z-codex", "a-grok"]);
  const grouped = groupJobs(parsed.jobs);
  assert.deepEqual(grouped.running.map((job) => job.job_id), ["z-run"]);
  assert.deepEqual(grouped.waiting.map((job) => job.job_id), ["b-first", "a-second", "h-held"]);
  assert.deepEqual(grouped.ended.map((job) => job.job_id), ["old-done"]);
  assert.equal(grouped.waiting[0].moved_first, true);
  assert.equal(positionText(grouped.waiting[0], parsed.walked), "position 1 of 3");
  assert.equal(positionText(grouped.waiting[2], parsed.walked), "no position");
});

test("entryRoomText shows unread, room, no room, room expected and early-clear note", () => {
  const base = {
    name: "e", harness: "grok", in_rotation: true, preset: null, max_running: 1, running: 0,
    wall_clock_s: 10800, target: "headless", accepts: null, has_rule: true, pulled: false,
    answer: null, refused: [], warnings: [], wrap_marks_note: null,
  };
  assert.equal(entryRoomText(base), "unread");
  assert.equal(
    entryRoomText({
      ...base,
      answer: { has_room: true, wrap: false, reason: "under", why: "7d at 20%",
                window: "7d", used_percent: 20, room_at: null, room_expected: null, at: null },
    }),
    "room · 7d at 20%",
  );
  assert.equal(
    entryRoomText({
      ...base,
      pulled: false,
      answer: { has_room: false, wrap: false, reason: "pace", why: "7d above its pace line",
                window: "7d", used_percent: 45, room_at: "14:20", room_expected: "2026-12-01 14:20Z",
                at: null },
    }),
    "no room: 7d above its pace line, room expected 2026-12-01 14:20Z (early clear shows after a run by hand)",
  );
  assert.equal(
    entryRoomText({
      ...base,
      harness: "codex",
      pulled: true,
      answer: { has_room: false, wrap: false, reason: "at-mark", why: "5h at 93%",
                window: "5h", used_percent: 93, room_at: "14:20", room_expected: "2026-12-01 14:20Z",
                at: null },
    }),
    "no room: 5h at 93%, room expected 2026-12-01 14:20Z",
  );
});

const KOLKATA_12 = timesFor({ zone: "Asia/Kolkata", clock: "12-hour" });

for (const [clock, endsBy, stamp] of [
  ["12-hour", "2026-12-01 7:30 PM", "2026-12-01 7:50 PM"],
  ["24-hour", "2026-12-01 19:30", "2026-12-01 19:50"],
]) {
  test(`the queue's stored times show in the setting's zone and clock (${clock})`, () => {
    const times = timesFor({ zone: "Asia/Kolkata", clock });
    const bound = runBoundText(
      { ends_by: "2026-12-01T14:00:00Z", bound_s: 14400, bound_from: "entry" }, times);
    assert.equal(bound, `ends by ${endsBy} (4h (14400 s) from entry)`);
    noRawTimes(bound, clock);
    assert.equal(runBoundText({ ends_by: "2026-12-01T14:00:00Z", bound_s: null, bound_from: null }, times),
                 `ends by ${endsBy}`);
    assert.equal(shortStamp("2026-12-01T14:20:33.123Z", times), stamp);
    assert.equal(shortStamp(null, times), "");
    assert.equal(shortStamp("not a time", times), "not a time");
  });
}

test("jobKindText, wallClockText, shortStamp and sessionLink format cleanly", () => {
  assert.equal(jobKindText({ harness: "command", harnesses: null, summary: "python check.py" }),
               "command · python check.py");
  assert.equal(jobKindText({ harness: "claude,codex", harnesses: ["claude", "codex"], summary: null }),
               "claude, codex");
  assert.equal(jobKindText({ harness: "any", harnesses: null, summary: null }), "any");
  assert.equal(wallClockText(14400), "4h (14400 s)");
  assert.equal(wallClockText(180), "3m (180 s)");
  assert.equal(wallClockText(95), "95 s");
  assert.equal(
    runBoundText({ ends_by: null, bound_s: 3600, bound_from: "job" }, KOLKATA_12),
    "wall clock 1h (3600 s) from job",
  );
  assert.equal(runBoundText({ ends_by: null, bound_s: null, bound_from: null }, KOLKATA_12), "");

  const withSessions = sessionLink({ request_id: "r1", session_id: "s1", harness: "codex" }, true);
  assert.deepEqual(withSessions, { module: "sessions", route: "codex/s1", label: "Open session" });
  assert.equal(placeHref(withSessions), "/m/sessions/codex/s1");

  const withoutSessions = sessionLink({ request_id: "r1", session_id: "s1", harness: "codex" }, false);
  assert.deepEqual(withoutSessions, { module: "ui", route: "#launch-r1", label: "Open launch" });
  assert.equal(placeHref(withoutSessions), "/m/ui/#launch-r1");
});

test("parseQueueDetail parses settings, brief, runs, hand-offs and events", () => {
  const parsed = parseQueueDetail({
    state: "up",
    detail: null,
    refused: null,
    item: {
      seq: 7, job_id: "j7", state: "done", reason: "done", work: "build", harness: "claude",
      harnesses: ["claude"], chain: "c7", notify: "lead", cwd: "/w/j7", actor: "ann",
      entry: "claude", created_at: "2026-12-01T10:00:00Z", updated_at: "2026-12-01T10:30:00Z",
      ended_at: "2026-12-01T10:30:00Z", position: null, walked: 0, moved_first: false,
      first_rank: null, wall_clock_note: "3600 s, the job's own", argv: null,
      settings: [{ name: "effort", value: "high" }],
      brief: "Do the work.",
      runs: [{ n: 1, request_id: "r7", session_id: "s7", entry: "claude", harness: "claude",
               model: "opus", target: "headless", bound_s: 3600, bound_from: "job",
               ends_by: "2026-12-01T11:00:00Z", bound_words: "wall clock 3600 s from its job",
               outcome: "done", end_reason: null, exit_status: "exit 0", ended_by_hand: false,
               run_log: null, handoff_path: "/state/queue/j7/1.md",
               handoff_first_line: "state: done", handoff_note: null }],
      events: [{ id: 1, at: "2026-12-01T10:00:00Z", kind: "added", line: "added", detail: "{}" }],
    },
  });
  assert.ok(parsed !== null && parsed.item !== null);
  assert.equal(parsed.item.brief, "Do the work.");
  assert.equal(parsed.item.runs[0].handoff_first_line, "state: done");
  assert.equal(parsed.item.events[0].kind, "added");
});

test("parseQueueAct and parseQueueTick parse success and refusals", () => {
  const ok = parseQueueAct({ refused: null, lines: ["held j1: held by hand"] });
  assert.deepEqual(ok, { refused: null, lines: ["held j1: held by hand"] });

  const bad = parseQueueAct({
    refused: { code: "running", row: null, problem: "job j1 is running", hint: "end it first" },
    lines: [],
  });
  assert.equal(bad.refused.code, "running");

  const ticked = parseQueueTick({ refused: null, outcome: "ticked", enabled: false,
                                  lines: ["the queue is off (queue.enabled): nothing launched"] });
  assert.equal(ticked.outcome, "ticked");
  assert.equal(ticked.enabled, false);
  assert.equal(parseQueueTick({ lines: [] }), null);
});

// --- Home's Queue row ----------------------------------------------------------------------------

/** A queue answer holding one job per `[group, state]`. */
const queueOf = (jobs) => parseQueue({
  state: "up", detail: null, presets_error: null, walked: 0, entries: [],
  jobs: jobs.map(([group, state], seq) => ({
    seq, job_id: `job-${seq}`, group, state, reason: null, work: "build", harness: "claude", harnesses: null,
    summary: null, cwd: "/w", entry: null, position: null, moved_first: false, model: null, run_harness: null,
    since: null, ends_by: null, bound_s: null, bound_from: null, request_id: null, session_id: null,
    ended_by_hand: false, created_at: "2026-12-01T09:00:00Z", updated_at: "2026-12-01T09:00:00Z", ended_at: null,
  })),
});

test("the Queue row counts running, waiting and held jobs, a held one only as held, and never an ended one", () => {
  const value = queueOf([["running", "running"], ["running", "launching"], ["waiting", "waiting"],
                         ["waiting", "continuing"], ["waiting", "held"], ["ended", "done"]]);
  assert.deepEqual(queueCounts(value.jobs), { running: 2, waiting: 2, held: 1 });
  assert.deepEqual(queueReport(value), {
    parts: [{ text: "2 running · 2 waiting · 1 held" }], needs: 0,
    figures: [{ label: "running", value: 2 }, { label: "waiting", value: 2 }, { label: "held", value: 1 }],
  });
});

test("the Queue row's line leaves out a count of none, and its figures keep all three", () => {
  assert.deepEqual(queueReport(queueOf([["waiting", "held"]])), {
    parts: [{ text: "1 held" }], needs: 0,
    figures: [{ label: "running", value: 0 }, { label: "waiting", value: 0 }, { label: "held", value: 1 }],
  });
});

test("an empty queue, one with only ended jobs, an unread or a failed one is no Queue row", () => {
  assert.equal(queueReport(queueOf([])), null);
  assert.equal(queueReport(queueOf([["ended", "failed"]])), null);
  assert.equal(queueReport(null), null);
  assert.equal(queueReport(parseQueue({ state: "error", detail: "no", entries: [], jobs: [], walked: 0 })), null);
});

// --- the command count ---------------------------------------------------------------------------

/** The command count's numbers, with `changes` laid over a count where all caps are set. */
const countsOf = (changes = {}) => ({
  in_count: 6, commands_max: 8, counted_waiting: 1, out: 3, run_waits_max: 8, wanting_in: 1,
  watchers: 2, watchers_max: 4, ...changes,
});

/** A queue answer whose one running job carries `fields`, and whose whole carries `whole`. */
const countedQueue = (fields, whole = {}) => parseQueue({
  ...queueOf([["running", "running"]]),
  ...whole,
  jobs: [{ ...queueOf([["running", "running"]]).jobs[0], harness: "command", ...fields }],
});

test("parseQueue reads each job's count words and watcher mark, and the count's numbers", () => {
  const words = "outside the command count: waits for the check lock since 10:00:00 (pid 42)";
  const parsed = countedQueue({ count: words, watcher: true }, { counts: countsOf() });
  assert.equal(parsed.jobs[0].count, words);
  assert.equal(parsed.jobs[0].watcher, true);
  assert.deepEqual(parsed.counts, countsOf());
  const plain = countedQueue({ count: null, watcher: false }, { counts: countsOf() });
  assert.equal(plain.jobs[0].count, null);
  assert.equal(plain.jobs[0].watcher, false);
});

test("an answer without the count's fields still parses, with no count, no watcher and no counts", () => {
  const parsed = parseQueue({
    state: "up", detail: null, presets_error: null, walked: 0, entries: [],
    jobs: [{ seq: 1, job_id: "old", group: "running", state: "running", harness: "command" }],
  });
  assert.ok(parsed !== null && parsed.state === "up");
  assert.equal(parsed.jobs[0].count, null);
  assert.equal(parsed.jobs[0].watcher, false);
  assert.equal(parsed.counts, null);
  assert.equal(countsText(parsed.counts), "");
});

test("malformed count fields leave the answer readable, with no count, no watcher and no counts", () => {
  for (const counts of [null, "6 of 8", [6, 8], { ...countsOf(), out: "3" }, { ...countsOf(), watchers: 1.5 },
                        { in_count: 6, commands_max: 8 }]) {
    const parsed = countedQueue({ count: 7, watcher: "yes" }, { counts });
    assert.ok(parsed !== null && parsed.state === "up", JSON.stringify(counts));
    assert.equal(parsed.jobs.length, 1);
    assert.equal(parsed.jobs[0].count, null);
    assert.equal(parsed.jobs[0].watcher, false);
    assert.equal(parsed.counts, null);
  }
});

test("a failed read has no counts", () => {
  const parsed = parseQueue({ state: "error", detail: "no", entries: [], jobs: [], walked: 0, counts: null });
  assert.equal(parsed.counts, null);
  assert.equal(countsText(parsed.counts), "");
});

test("the Running header counts the command count, the waiting runs and the watchers, each of its cap", () => {
  assert.equal(countsText(countsOf()), "6 of 8 in the count · 3 of 8 waiting runs · 2 of 4 watchers");
});

test("the Running header leaves out a part whose cap is 0 and which counts nothing", () => {
  assert.equal(countsText(countsOf({ out: 0, wanting_in: 0, run_waits_max: 0 })),
               "6 of 8 in the count · 2 of 4 watchers");
  assert.equal(countsText(countsOf({ watchers: 0, watchers_max: 0 })),
               "6 of 8 in the count · 3 of 8 waiting runs");
});

test("the Running header keeps a part whose cap is 0 while it still counts a job", () => {
  assert.equal(countsText(countsOf({ out: 1, wanting_in: 0, run_waits_max: 0 })),
               "6 of 8 in the count · 1 of 0 waiting runs · 2 of 4 watchers");
  assert.equal(countsText(countsOf({ watchers: 1, watchers_max: 0 })),
               "6 of 8 in the count · 3 of 8 waiting runs · 1 of 0 watchers");
});

test("with both new caps at 0 the Running header shows the command count alone, also with nothing running", () => {
  const off = { out: 0, wanting_in: 0, run_waits_max: 0, watchers: 0, watchers_max: 0 };
  assert.equal(countsText(countsOf(off)), "6 of 8 in the count");
  assert.equal(countsText(countsOf({ ...off, in_count: 0, counted_waiting: 0 })), "0 of 8 in the count");
});

test("the Running header says nothing of the counted waits or the runs wanting back in", () => {
  assert.equal(countsText(countsOf({ counted_waiting: 5, wanting_in: 3 })), countsText(countsOf()));
});

test("with no counts the Running header has no text", () => {
  assert.equal(countsText(null), "");
});

test("a lane names its setup with Edit to that setup's side sheet, and says no setup for none", async () => {
  const { EDIT_SETUP, LANES_UNLISTED, laneSetup, NO_SETUP } = await import("../src/queue-model.ts");
  assert.deepEqual(laneSetup({ preset: "project.codex-queue" }),
                   { where: "project.codex-queue", route: "box/edit-preset/codex-queue" });
  assert.deepEqual(laneSetup({ preset: "seat.runner" }), { where: "seat.runner", route: "box/edit-seat/runner" });
  // A preset's name may hold a dot of its own.
  assert.equal(laneSetup({ preset: "project.v1.2" }).route, "box/edit-preset/v1.2");
  for (const preset of [null, "", "codex-queue", "child.x", "project."]) {
    assert.equal(laneSetup({ preset }), null, String(preset));
  }
  assert.equal(NO_SETUP, "no setup");
  assert.equal(EDIT_SETUP, "Edit");
  assert.equal(LANES_UNLISTED, "Home doesn't list a setup a lane uses. To list one, set Listed to Yes in it.");
});
