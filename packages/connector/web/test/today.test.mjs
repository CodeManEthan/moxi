import assert from "node:assert/strict";
import test from "node:test";

import { timesFor } from "../../../ui/web/src/times.ts";
import {
  callerName, callRows, closedLine, CUT_BY_RESTART, dayMark, dayWords, didWords, EARLIER_DAYS, endingWords, failed,
  FAILED_IN_CONNECTOR, HUNG_UP, LISTED_AGENTS, NO_CALL_TODAY, parseCalls, REFUSALS, SEND_MAYBE, SEND_REFUSED,
  SINCE_REMOVED, TODAY_FOOT,
} from "../src/today.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const at = (text) => Date.parse(`${text}Z`) / 1000;
const NOW = at("2026-11-10T15:00:00");
const NEAR = { ...UTC, near: (when, options) => UTC.near(when, { ...options, now: NOW }),
               date: (when, options) => UTC.date(when, { ...options, now: NOW }) };

function call(parts = {}) {
  return { at: at("2026-11-10T14:03:00"), grant: "g1", label: "laptop", app: "claude", client_name: "Claude",
           kind: "sign-in", made: at("2026-11-01T10:00:00"), tool: "agents", title: null, provider: "comms",
           took_ms: 12, ending: "ok", sent: null, refusal: null, fields: {}, ...parts };
}
const answer = (calls, earlier = []) => parseCalls({ state: "up", detail: null, today: "2026-11-10",
                                                     day: "2026-11-10", calls, earlier });
const one = (parts) => answer([call(parts)]).calls[0];

const ENDINGS = ["ok", "refused", "failed", "cut", "hung-up"];
const SENTS = ["yes", "no", "maybe"];

test("a calls answer is read field by field; a row without a time is dropped and a day that isn't one too", () => {
  const got = parseCalls({ state: "up", detail: null, today: "2026-11-10", day: "2026-11-10",
                           calls: [call({ fields: { recipients: ["bob", 3], returned: "2", replied: true,
                                                    identity: "", facilitate: "on" } }), { tool: "x" }, null],
                           earlier: ["2026-11-09", "nov 8", 7] });
  assert.equal(got.calls.length, 1);
  assert.deepEqual(got.calls[0].fields, { recipients: ["bob"], replied: true, facilitate: "on" });
  assert.deepEqual(got.earlier, ["2026-11-09"]);
  assert.equal(parseCalls(null), null);
  assert.equal(parseCalls({ state: "?" }), null);
  assert.deepEqual(parseCalls({ state: "error", detail: "d" }),
                   { state: "error", detail: "d", today: null, day: null, calls: [], earlier: [] });
});

test("a call failed when it didn't end ok, or it is a send that may have gone out", () => {
  for (const ending of ENDINGS) {
    assert.equal(failed(one({ ending })), ending !== "ok", ending);
    for (const sent of SENTS) {
      const row = one({ tool: "send", ending, sent });
      assert.equal(failed(row), ending !== "ok" || sent === "maybe", `${ending} ${sent}`);
    }
  }
});

test("each ending's words, after the call's own", () => {
  assert.equal(endingWords(one({ ending: "ok" })), null);
  assert.equal(endingWords(one({ ending: "failed", refusal: "tool-error" })), FAILED_IN_CONNECTOR);
  assert.equal(FAILED_IN_CONNECTOR, "failed in the connector");
  assert.equal(endingWords(one({ ending: "cut", refusal: "restarting" })), CUT_BY_RESTART);
  assert.equal(CUT_BY_RESTART, "cut by a restart");
  assert.equal(endingWords(one({ ending: "hung-up", refusal: "hung-up" })), HUNG_UP);
  assert.equal(HUNG_UP, "the app hung up before the answer");
  assert.equal(endingWords(one({ ending: "refused", refusal: "busy" })), "refused · busy");
  assert.equal(endingWords(one({ ending: "refused", refusal: "offline" })), "refused · offline");
  assert.equal(endingWords(one({ ending: "refused", refusal: "invalid-arguments" })),
               "refused · arguments that don't fit");
  assert.equal(endingWords(one({ ending: "refused", refusal: "a-new-code" })), "refused · a-new-code");
  assert.equal(endingWords(one({ ending: "refused", refusal: null })), "refused");
  for (const [code, words] of Object.entries(REFUSALS)) {
    assert.equal(endingWords(one({ ending: "refused", refusal: code })), `refused · ${words}`);
  }
});

test("a send is worded from sent alone, whatever its ending, and a cut send may have gone out", () => {
  for (const tool of ["send", "send_and_wait"]) {
    for (const ending of ENDINGS) {
      const fields = { recipients: ["bob", "amy"] };
      assert.equal(didWords(one({ tool, ending, sent: "yes", fields })), "sent to bob, amy", `${tool} ${ending}`);
      assert.equal(didWords(one({ tool, ending, sent: "no", fields })), SEND_REFUSED);
      assert.equal(didWords(one({ tool, ending, sent: "maybe", fields })), SEND_MAYBE);
    }
  }
  assert.equal(SEND_REFUSED, "a send was refused; nothing was sent");
  assert.equal(SEND_MAYBE, "a send that may have gone out");
  const [cut] = callRows(answer([call({ tool: "send", ending: "cut", sent: "maybe", refusal: "restarting" })]), NEAR);
  assert.equal(cut.did, "a send that may have gone out");
  assert.equal(cut.ended, "cut by a restart");
  assert.equal(cut.mark, "waiting");
  const [hung] = callRows(answer([call({ tool: "send_and_wait", ending: "hung-up", sent: "maybe" })]), NEAR);
  assert.equal(`${hung.did} · ${hung.ended}`, "a send that may have gone out · the app hung up before the answer");
  const [no] = callRows(answer([call({ tool: "send", ending: "refused", sent: "no", refusal: "offline" })]), NEAR);
  assert.equal(`${no.did} · ${no.ended}`, "a send was refused; nothing was sent · refused · offline");
  assert.equal(no.mark, "failed");
  assert.ok(!SEND_MAYBE.includes("nothing was sent"));
});

test("a send that went out names its recipients, and send_and_wait how the wait ended", () => {
  assert.equal(didWords(one({ tool: "send", sent: "yes" })), "sent");
  assert.equal(didWords(one({ tool: "send_and_wait", sent: "yes",
                              fields: { recipients: ["bob"], waited: 12.4, replied: true } })),
               "sent to bob and waited: replied in 12 s");
  assert.equal(didWords(one({ tool: "send_and_wait", sent: "yes",
                              fields: { recipients: ["bob"], waited: 300, replied: false } })),
               "sent to bob and waited: no reply in 300 s");
});

test("comms' reads and the facilitate switch say what they did, once they did it", () => {
  assert.equal(didWords(one({ tool: "agents" })), LISTED_AGENTS);
  assert.equal(LISTED_AGENTS, "listed your agents");
  const check = (fields, ending = "ok") => didWords(one({ tool: "check_messages", ending, fields }));
  assert.equal(check({ returned: 3, more_waiting: 2 }), "read 3 new messages, 2 more waiting");
  assert.equal(check({ returned: 3, more_waiting: 0 }), "read 3 new messages, none waiting");
  assert.equal(check({ returned: 1 }), "read 1 new message");
  assert.equal(check({ returned: 0, more_waiting: 0 }), "read no new messages, none waiting");
  assert.equal(check({}), "read new messages");
  assert.equal(check({ cleared: 4 }), "cleared 4");
  assert.equal(check({ returned: 2, more_waiting: 0, cleared: 2 }), "read 2 new messages, none waiting, cleared 2");
  const facilitate = (value, ending = "ok") => didWords(one({ provider: "connector", tool: "facilitate", ending,
                                                              title: "Facilitate mode", fields: { facilitate: value } }));
  assert.equal(facilitate("on"), "turned facilitate mode on");
  assert.equal(facilitate("off"), "turned facilitate mode off");
  assert.equal(didWords(one({ provider: "connector", tool: "facilitate", title: "Facilitate mode",
                              ending: "refused", refusal: "facilitate-unsaved" })), "used Facilitate mode");
  for (const ending of ENDINGS.filter((e) => e !== "ok")) {
    assert.equal(didWords(one({ tool: "agents", ending })), "used agents", ending);
    assert.equal(check({ returned: 3 }, ending), "used check_messages", ending);
  }
});

test("any other tool is used by its title, or its name without one", () => {
  assert.equal(didWords(one({ provider: "notes", tool: "notes_read", title: "Read a note" })), "used Read a note");
  assert.equal(didWords(one({ provider: "notes", tool: "notes_read", title: null })), "used notes_read");
  for (const ending of ENDINGS) {
    const row = callRows(answer([call({ provider: "notes", tool: "notes_read", ending, refusal: null })]), NEAR)[0];
    assert.equal(row.did, "used notes_read");
    assert.equal(row.mark, ending === "ok" ? "idle" : "failed");
  }
});

test("a row: its time, its sign-in, what it did, how it ended, and as whom", () => {
  const [row] = callRows(answer([call({ tool: "send", sent: "yes", fields: { recipients: ["bob"],
                                                                                identity: "claude-app" } })]), NEAR);
  assert.deepEqual(row, { at: at("2026-11-10T14:03:00"), time: "14:03", name: "laptop", did: "sent to bob",
                          ended: null, as: "as claude-app", mark: "idle" });
  const twelve = timesFor({ zone: "UTC", clock: "12-hour" });
  assert.equal(callRows(answer([call()]), twelve)[0].time, "2:03 PM");
});

test("a call names its sign-in, a key by its date, and a grant no longer kept as one since removed", () => {
  assert.equal(callerName(one({}), NEAR), "laptop");
  assert.equal(callerName(one({ label: null }), NEAR), "Claude, Nov 1");
  assert.equal(callerName(one({ label: null, kind: "key", app: "other", client_name: "Muse" }), NEAR), "key, Nov 1");
  assert.equal(callerName(one({ label: null, app: null, client_name: null, kind: null, made: null }), NEAR),
               SINCE_REMOVED);
  assert.equal(SINCE_REMOVED, "a sign-in since removed");
  assert.equal(callerName(one({ label: "<b>x</b>" }), NEAR), "<b>x</b>");
});

test("the closed line counts by sign-in, and says how many failed and when the last did", () => {
  assert.equal(closedLine(answer([call(), call({ at: at("2026-11-10T13:00:00") })]), NEAR),
               "2 calls, all from laptop");
  assert.equal(closedLine(answer([call()]), NEAR), "1 call, from laptop");
  const mixed = answer([
    call({ grant: "g2", label: "phone" }),
    call({ at: at("2026-11-10T12:00:00"), tool: "send", ending: "cut", sent: "maybe" }),
    call({ at: at("2026-11-10T11:00:00"), ending: "refused", refusal: "busy" }),
    call({ at: at("2026-11-10T10:00:00") }),
  ]);
  assert.equal(closedLine(mixed, NEAR), "4 calls: laptop 3, phone 1 · 2 failed, last at 12:00");
  // Two sign-ins with one name stay apart.
  assert.equal(closedLine(answer([call(), call({ grant: "g2" })]), NEAR), "2 calls: laptop 1, laptop 1");
  assert.equal(closedLine(answer([]), NEAR), NO_CALL_TODAY);
  assert.equal(NO_CALL_TODAY, "no call today");
});

test("the closed line's mark: red for a failure, amber for a send that may have gone out", () => {
  assert.equal(dayMark(answer([call()])), "idle");
  assert.equal(dayMark(answer([call(), call({ tool: "send", ending: "cut", sent: "maybe" })])), "waiting");
  assert.equal(dayMark(answer([call({ tool: "send", ending: "cut", sent: "maybe" }),
                               call({ ending: "failed" })])), "failed");
});

test("the foot and the earlier days", () => {
  assert.equal(TODAY_FOOT, "A call names its sign-in. Nothing in it says which device it came from, and the log "
    + "never holds message text.");
  assert.equal(EARLIER_DAYS, "Earlier days");
  assert.equal(dayWords("2026-11-09", NEAR), "yesterday");
  assert.equal(dayWords("2026-11-06", NEAR), "Fri");
  assert.equal(dayWords("2026-10-20", NEAR), "Oct 20");
});
