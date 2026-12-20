import assert from "node:assert/strict";
import test from "node:test";
import { timesFor } from "../../../ui/web/src/times.ts";

import { noticeRow, parseNotices } from "../src/notices-model.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });

const notice = (fields = {}) => ({
  message_id: "101", expired_recipient: "reviewer@proj-a", source_author: "planner@proj-a",
  source_sent_at: "2027-01-14T08:00:00Z", expired_at: "2027-01-15T08:00:00Z", state: "queued",
  owner: "queue-lead", attempted_at: "2027-01-15T08:01:00Z", delivery: "unbound", reason: null,
  resolved_at: null, resolved_by: null, ...fields,
});

test("the page parses every owner state and drops malformed rows", () => {
  const rows = [notice(), notice({ message_id: "102", state: "pending" }),
    notice({ message_id: "103", state: "delivered" }), notice({ message_id: "104", state: "refused" }),
    notice({ message_id: 105 })];
  const got = parseNotices({ state: "up", detail: null, notices: rows });
  assert.deepEqual(got.notices.map((row) => [row.message_id, row.state]), [
    ["101", "queued"], ["102", "pending"], ["103", "delivered"], ["104", "refused"],
  ]);
  assert.deepEqual(parseNotices({ state: "error", detail: "unreadable", notices: rows }),
                   { state: "error", detail: "unreadable", notices: [] });
  assert.equal(parseNotices({ state: "unknown", notices: [] }), null);
});

test("a notice row says the message, recipient and owner outcome", () => {
  assert.deepEqual(noticeRow(notice({ reason: "owner is offline" }), UTC), {
    key: "101:reviewer@proj-a",
    name: "reviewer@proj-a",
    where: "message 101 · from planner@proj-a",
    fact: "queued · queue-lead · unbound",
    lead: "Expired 2027-01-15 08:00 · owner is offline",
  });
  const pending = noticeRow(notice({ source_author: null, state: "pending", owner: null, delivery: null }), UTC);
  assert.deepEqual([pending.where, pending.fact], ["message 101 · sender unknown", "pending · no queue owner"]);
});

test("the expiry moment follows the shown zone and clock", () => {
  const kolkata = timesFor({ zone: "Asia/Kolkata", clock: "12-hour" });
  assert.equal(noticeRow(notice(), kolkata).lead, "Expired 2027-01-15 1:30 PM");
});
