import assert from "node:assert/strict";
import test from "node:test";

import { timesFor } from "../../../ui/web/src/times.ts";
import {
  ADD_CALLBACK, ALL_REFUSED, closedLine, droppedWords, holdsAny, isEarlier, kindRowWords, kindWords, KINDS,
  lineWords, NOTHING_REFUSED, parseRefused, REFUSED_FOOT, refusedLines, wrongCodes,
} from "../src/refused.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const at = (text) => Date.parse(`${text}Z`) / 1000;
const NOW = at("2026-11-10T15:00:00");
const NEAR = { ...UTC, near: (when, options) => UTC.near(when, { ...options, now: NOW }),
               date: (when, options) => UTC.date(when, { ...options, now: NOW }) };

const NONE = { "no-sign-in": 0, "bad-sign-in": 0, "turned-away": 0, slowed: 0 };

function refused(parts = {}) {
  return parseRefused({ state: "up", detail: null, today: "2026-11-10", day: "2026-11-10", kinds: { ...NONE },
                        ended_calls: 0, busiest: null, codes: [], burns: [], callbacks: [], earlier: [], ...parts });
}
const earlier = (parts) => refused({ day: "2026-11-08", ...parts });
const texts = (answer) => refusedLines(answer, NEAR).map((one) => one.text);

test("a refused answer is read field by field; a part not read is null and a bad row is dropped", () => {
  const got = parseRefused({ state: "up", detail: null, today: "2026-11-10", day: "2026-11-10",
                             kinds: { "no-sign-in": 3, slowed: "x" }, ended_calls: 2,
                             busiest: { at: 60, count: 12 },
                             codes: [{ client_name: "Claude", registered: null, signed_in: true, misses: 2, first: 1,
                                       last: 2 }, { client_name: "x" }],
                             burns: [{ at: 5, dropped: ["a", null] }, { at: 6, dropped: [] }],
                             callbacks: [{ client_name: null, app_address: "https://a.example/cb", at: 7 },
                                         { client_name: "y" }],
                             earlier: ["2026-11-09"] });
  assert.deepEqual(got.kinds, { "no-sign-in": 3 });
  assert.deepEqual(got.busiest, { at: 60, count: 12 });
  assert.equal(got.codes.length, 1);
  assert.deepEqual(got.burns, [{ at: 5, dropped: ["a", null] }]);
  assert.deepEqual(got.callbacks, [{ client_name: null, app_address: "https://a.example/cb", at: 7 }]);
  assert.equal(parseRefused(null), null);
  assert.equal(parseRefused({ state: "?" }), null);
  const error = parseRefused({ state: "error", detail: "The sign-ins file can't be read.", kinds: null,
                               ended_calls: null });
  assert.equal(error.kinds, null);
  assert.equal(error.ended_calls, null);
});

test("each kind refused has its words, one and many", () => {
  assert.deepEqual(KINDS, ["no-sign-in", "bad-sign-in", "turned-away", "slowed"]);
  assert.equal(kindWords("no-sign-in", 1), "1 request without a sign-in");
  assert.equal(kindWords("no-sign-in", 25), "25 requests without a sign-in");
  assert.equal(kindRowWords("no-sign-in", 1), "1 request with no sign-in");
  assert.equal(kindRowWords("no-sign-in", 20), "20 requests with no sign-in");
  assert.equal(kindWords("bad-sign-in", 1), "1 bad sign-in request");
  assert.equal(kindWords("bad-sign-in", 3), "3 bad sign-in requests");
  assert.equal(kindWords("turned-away", 1), "1 registration turned away");
  assert.equal(kindWords("turned-away", 2), "2 registrations turned away");
  assert.equal(kindWords("slowed", 1), "1 request slowed for asking too often");
  assert.equal(kindWords("slowed", 5), "5 requests slowed for asking too often");
  for (const kind of ["bad-sign-in", "turned-away", "slowed"]) {
    assert.equal(kindRowWords(kind, 2), kindWords(kind, 2));
  }
  assert.equal(wrongCodes(1), "1 wrong code");
  assert.equal(wrongCodes(20), "20 wrong codes");
});

test("closed, the kinds are joined and all refused", () => {
  assert.equal(closedLine(refused({ kinds: { ...NONE, "no-sign-in": 40, "bad-sign-in": 3, slowed: 2 } })),
               "40 requests without a sign-in, 3 bad sign-in requests, 2 requests slowed for asking too often "
               + "all refused");
  assert.equal(closedLine(refused({ kinds: { ...NONE, "turned-away": 1 } })), "1 registration turned away all refused");
  assert.equal(ALL_REFUSED, "all refused");
  const codes = [{ client_name: "Claude", registered: null, signed_in: false, misses: 20, first: 1, last: 2 }];
  assert.equal(closedLine(refused({ kinds: { ...NONE, "no-sign-in": 25 }, codes })),
               "25 requests without a sign-in, 20 wrong codes all refused");
  assert.equal(closedLine(refused({ codes: [{ ...codes[0], misses: 1 }] })), "1 wrong code all refused");
  assert.equal(closedLine(refused({ ended_calls: 3 })), "3 calls from sign-ins that had ended all refused");
  assert.equal(closedLine(refused()), NOTHING_REFUSED);
  assert.equal(NOTHING_REFUSED, "nothing refused today");
});

test("opened, a row per kind, the first with its busiest minute", () => {
  const answer = refused({ kinds: { ...NONE, "no-sign-in": 20, "turned-away": 1, "bad-sign-in": 3 },
                           busiest: { at: at("2026-11-10T03:14:00"), count: 14 } });
  const lines = refusedLines(answer, NEAR);
  assert.deepEqual(lines.map((one) => [one.text, one.note]), [
    ["20 requests with no sign-in", "14 of them in one minute at 03:14"],
    ["3 bad sign-in requests", null],
    ["1 registration turned away", null],
  ]);
  assert.deepEqual(lines.map(lineWords), [
    "20 requests with no sign-in · 14 of them in one minute at 03:14",
    "3 bad sign-in requests",
    "1 registration turned away",
  ]);
  // No busiest minute without one, and none on a kind that isn't calls without a sign-in.
  assert.equal(refusedLines(refused({ kinds: { ...NONE, "no-sign-in": 4 } }), NEAR)[0].note, null);
  assert.equal(refusedLines(refused({ kinds: { ...NONE, slowed: 4 }, busiest: { at: 0, count: 10 } }), NEAR)[0].note,
               null);
});

const typed = (parts) => ({ client_name: "mcp-relay", registered: null, signed_in: false, misses: 1, first: 1,
                             last: 1, ...parts });

test("wrong codes by one client: all typed by it, when it registered and whether it holds a sign-in", () => {
  const one = (parts) => refusedLines(refused({ codes: [typed(parts)] }), NEAR).map((line) => [line.text, line.note]);
  assert.deepEqual(one({ misses: 20, registered: at("2026-11-10T14:03:00") }),
                   [["20 wrong codes, all typed by mcp-relay", "it registered at 14:03 and holds no sign-in"]]);
  assert.deepEqual(refusedLines(refused({ codes: [typed({ misses: 20, registered: at("2026-11-10T14:03:00") })] }),
                                NEAR).map(lineWords),
                   ["20 wrong codes, all typed by mcp-relay · it registered at 14:03 and holds no sign-in"]);
  assert.deepEqual(one({ misses: 1, signed_in: true, registered: at("2026-11-10T09:00:00") }),
                   [["1 wrong code, typed by mcp-relay", "it registered at 09:00 and holds a sign-in"]]);
  // A registration on another day says its day; one not known leaves that half out.
  assert.deepEqual(one({ misses: 2, registered: at("2026-11-09T22:15:00") }),
                   [["2 wrong codes, all typed by mcp-relay", "it registered yesterday at 22:15 and holds no sign-in"]]);
  assert.deepEqual(one({ misses: 2, client_name: null }), [["2 wrong codes, all typed by an app", "it holds no sign-in"]]);
  assert.deepEqual(one({ misses: 2, signed_in: true }), [["2 wrong codes, all typed by mcp-relay", "it holds a sign-in"]]);
});

test("wrong codes by several clients: a row for each, none of them all", () => {
  const answer = refused({ codes: [
    typed({ client_name: "Claude", registered: at("2026-11-10T09:00:00"), signed_in: true, misses: 3 }),
    typed({ client_name: null, misses: 1 }),
  ] });
  assert.deepEqual(refusedLines(answer, NEAR).map(lineWords), [
    "3 wrong codes typed by Claude · it registered at 09:00 and holds a sign-in",
    "1 wrong code typed by an app · it holds no sign-in",
  ]);
});

test("a burn's line joins the codes it dropped, the labels first: one label, several, and a null", () => {
  assert.equal(droppedWords(["laptop"]), "laptop's code was dropped after many wrong codes");
  assert.equal(droppedWords(["phone", "laptop"]), "the codes of phone and laptop were dropped after many wrong codes");
  assert.equal(droppedWords(["a", "b", "c"]), "the codes of a, b and c were dropped after many wrong codes");
  assert.equal(droppedWords([null]), "a code without a label was dropped after many wrong codes");
  assert.equal(droppedWords([null, "laptop"]),
               "laptop's code and a code without a label were dropped after many wrong codes");
  assert.equal(droppedWords([null, null]), "2 codes without a label were dropped after many wrong codes");
  assert.equal(droppedWords(["k", null, "l", null]),
               "the codes of k and l and 2 codes without a label were dropped after many wrong codes");
});

test("burns stand on an earlier day alone; today's is the Door's", () => {
  const burns = [{ at: at("2026-11-08T21:40:00"), dropped: ["laptop"] },
                 { at: at("2026-11-08T20:10:00"), dropped: ["k", "l"] },
                 { at: at("2026-11-08T19:00:00"), dropped: [null] }];
  assert.deepEqual(texts(earlier({ burns })), [
    "21:40 · laptop's code was dropped after many wrong codes",
    "20:10 · the codes of k and l were dropped after many wrong codes",
    "19:00 · a code without a label was dropped after many wrong codes",
  ]);
  assert.equal(isEarlier(earlier({})), true);
  assert.deepEqual(texts(refused({ burns })), []);
  assert.equal(isEarlier(refused()), false);
  assert.equal(holdsAny(refused({ burns })), false);
  assert.equal(holdsAny(earlier({ burns })), true);
});

test("calls from sign-ins that had ended, only when there are any", () => {
  assert.deepEqual(texts(refused({ ended_calls: 1 })), ["1 call from a sign-in that had ended"]);
  assert.deepEqual(texts(refused({ ended_calls: 6 })), ["6 calls from sign-ins that had ended"]);
  assert.deepEqual(texts(refused({ ended_calls: 0 })), []);
  assert.deepEqual(texts(refused({ ended_calls: null })), []);
});

test("a callback refused names the app as it calls itself and the address, drawn as text", () => {
  const callbacks = [{ client_name: "<b>Grok</b>", app_address: "https://grok.example/cb?a=1&b=<i>",
                       at: at("2026-11-10T08:05:00") },
                     { client_name: null, app_address: "https://x.example/cb", at: at("2026-11-10T07:00:00") }];
  const lines = refusedLines(refused({ callbacks }), NEAR);
  assert.deepEqual(lines.map((one) => [one.text, one.note]), [
    ["08:05 · an app that calls itself <b>Grok</b> asked to be sent to https://grok.example/cb?a=1&b=<i>, which "
     + "isn't on your list", ADD_CALLBACK],
    ["07:00 · an app asked to be sent to https://x.example/cb, which isn't on your list", ADD_CALLBACK],
  ]);
  assert.equal(ADD_CALLBACK, "Add it in Settings › connector only if you were signing that app in at that time.");
});

test("the opened lines keep their order, and the foot", () => {
  const answer = earlier({ kinds: { ...NONE, "no-sign-in": 2 }, ended_calls: 1,
                           codes: [{ client_name: "Claude", registered: null, signed_in: false, misses: 2, first: 1,
                                     last: 1 }],
                           burns: [{ at: 2, dropped: ["x"] }],
                           callbacks: [{ client_name: "y", app_address: "https://y.example", at: 3 }] });
  assert.deepEqual(refusedLines(answer, NEAR).map((one) => one.key.split(":")[0]),
                   ["kind", "codes", "burn", "ended", "callback"]);
  assert.equal(REFUSED_FOOT, "Anyone on the internet can knock. None of these reached a tool.");
  assert.equal(holdsAny(refused()), false);
});
