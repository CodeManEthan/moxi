import assert from "node:assert/strict";
import test from "node:test";

import { timesFor } from "../../../ui/web/src/times.ts";
import { parseLaunches, parseQueue } from "../src/feed.ts";
import { dayWindow, panelFeed, parseEnds } from "../src/panel-feed-model.ts";

const times = timesFor({ zone: "America/Chicago" });
const at = "2026-12-14T05:58:00Z";
const row = {
  at, harness: "claude", name: "Invoice totals", request_id: "request-1", session_id: "session-1",
};

test("zero is a count, while a failed read leaves the figure blank", () => {
  const empty = parseEnds({ count: 0, items: [] });
  assert.deepEqual(panelFeed(empty, empty, null, null, true, times), {
    tiles: [{ key: "ended", label: "Ended today", count: 0, words: "sessions", opens: "/m/sessions/" }],
    items: [],
  });
  assert.equal(parseEnds({ count: 1, items: [{ ...row, at: "invalid" }] }), null);
  const unread = panelFeed(parseEnds({ refused: "Can't read the launch log" }),
                           empty, null, null, true, times);
  assert.equal(unread.tiles[0].count, null);
  assert.equal(unread.tiles[0].words, "Count unavailable");
});

test("the ended tile counts all sessions even with only the newest hundred ends", () => {
  const one = parseEnds({ count: 1, items: [row] });
  const report = panelFeed(one, one, null, null, true, times);
  assert.equal(report.tiles[0].count, 1);
  assert.equal(report.tiles[0].words, "session");
  assert.deepEqual(report.items, [{
    key: "ended/session-1", kind: "ended", at, title: "Invoice totals",
    words: "ended", href: "/m/sessions/claude/session-1",
  }]);
  const many = parseEnds({
    count: 120,
    items: Array.from({ length: 100 }, (_, n) => ({
      ...row, request_id: `request-${n}`, session_id: `session-${n}`,
    })),
  });
  const fallback = panelFeed(many, many, null, null, false, times);
  assert.equal(fallback.tiles[0].count, 120);
  assert.equal(fallback.tiles[0].words, "sessions");
  assert.equal(fallback.tiles[0].opens, "/m/ui/#launches");
  assert.equal(fallback.items.length, 100);
  assert.equal(fallback.items[0].href, "/m/ui/#launch-request-0");
});

test("launch and queue items use record times, with stable keys as a job changes state", () => {
  const launches = parseLaunches({ state: "up", launches: [{
    ...row, state: "started", created_at: at, cwd: "C:\\work\\invoices", name: row.name,
    target: "slot", slot: "3", identity: null,
  }] });
  const job = {
    seq: 41, job_id: "invoice-job", work: "Invoice check", harness: "claude",
    since: at, state: "running", request_id: row.request_id, session_id: row.session_id,
  };
  const queue = parseQueue({ state: "up", jobs: [job] });
  const report = panelFeed(undefined, null, launches, queue, true, times);
  assert.deepEqual(report.items, [
    { key: "launch/request-1", kind: "launch", at, title: row.name,
      words: "slot 3 · invoices", harness: "claude", href: "/m/sessions/claude/session-1" },
    { key: "job/41", kind: "job", at, title: job.work, words: "running",
      href: "/m/sessions/claude/session-1" },
  ]);
  const finished = parseQueue({ state: "up", jobs: [{
    ...job, state: "done", since: null, updated_at: "2026-12-14T05:59:00Z",
  }] });
  const item = panelFeed(undefined, null, launches, finished, true, times).items[1];
  assert.equal(item.key, report.items[1].key);
  assert.equal(item.words, "done");
  assert.equal(item.at, "2026-12-14T05:59:00Z");
});

test("midnight starts a new count while the previous day's end stays in the feed", () => {
  const edge = Date.parse("2026-12-14T06:00:00Z");
  const before = dayWindow(edge - 1, times);
  const after = dayWindow(edge, times);
  assert.equal(before.nextMs, edge);
  assert.equal(after.sinceMs, edge);
  const ended = parseEnds({ count: 1, items: [row] });
  const empty = parseEnds({ count: 0, items: [] });
  assert.equal(panelFeed(ended, ended, null, null, true, times).tiles[0].count, 1);
  const next = panelFeed(empty, ended, null, null, true, times);
  assert.equal(next.tiles[0].count, 0);
  assert.equal(next.items[0].key, "ended/session-1");
});

test("the next midnight uses the zone's offset on a clock change", () => {
  const spring = dayWindow(Date.parse("2026-03-08T15:00:00Z"), times);
  assert.equal(spring.sinceMs, Date.parse("2026-03-08T06:00:00Z"));
  assert.equal(spring.nextMs, Date.parse("2026-03-09T05:00:00Z"));
  const fall = dayWindow(Date.parse("2026-11-01T15:00:00Z"), times);
  assert.equal(fall.sinceMs, Date.parse("2026-11-01T05:00:00Z"));
  assert.equal(fall.nextMs, Date.parse("2026-11-02T06:00:00Z"));
});
