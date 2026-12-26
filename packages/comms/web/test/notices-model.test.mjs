import assert from "node:assert/strict";
import test from "node:test";
import { timesFor } from "../../../ui/web/src/times.ts";

import { noticeGroups, noticeRow, parseNotices } from "../src/notices-model.ts";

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

test("notices are framed by kind: refused copies fail, the rest wait, each a line of the detail", () => {
  const rows = [notice({ message_id: "104", state: "refused", reason: "credential missing" }), notice(),
    notice({ message_id: "102", state: "pending", owner: null, delivery: null })];
  const groups = noticeGroups(rows, UTC);
  assert.deepEqual(groups.map((group) => [group.kind, group.summary, group.more]), [
    ["failure", "1 message copy expired and couldn't be handed to an owner", "Show the copy"],
    ["waiting", "2 message copies expired undelivered", "Show the 2 copies"],
  ]);
  assert.deepEqual(groups[0].lines, [{
    key: "104:reviewer@proj-a",
    text: "reviewer@proj-a · message 104 · from planner@proj-a · refused · queue-lead · unbound"
      + " · Expired 2027-01-15 08:00 · credential missing",
  }]);
  assert.deepEqual(groups[1].lines.map((line) => line.key), ["101:reviewer@proj-a", "102:reviewer@proj-a"]);
  assert.match(groups[1].cause, /moxi comms notices --resolve/);
});

test("a kind with no copy draws no notice", () => {
  assert.deepEqual(noticeGroups([notice()], UTC).map((group) => group.kind), ["waiting"]);
  assert.deepEqual(noticeGroups([notice({ state: "refused" })], UTC).map((group) => group.kind), ["failure"]);
  assert.deepEqual(noticeGroups([], UTC), []);
});
