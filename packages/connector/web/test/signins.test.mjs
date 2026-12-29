import assert from "node:assert/strict";
import test from "node:test";

import { timesFor } from "../../../ui/web/src/times.ts";
import {
  ADD_A_SIGNIN, addOffered, addWays, AN_APP_THAT_SIGNS_IN, AN_APP_THAT_TAKES_A_KEY, CODE_COMMAND, endedRows,
  FACILITATE_ON, foldLine, KEY_COMMAND, liveRows, NOT_USED_YET, OLD_ADDRESS, parseSignins, SHOWN_ONCE,
} from "../src/signins.ts";
import { parseDoor } from "../src/words.ts";

test("a sign-ins answer is read field by field, and a row without an id is dropped", () => {
  const got = parseSignins({
    state: "up", detail: null, today: "2026-11-10",
    live: [{ id: "g1", label: "laptop", app: "claude", client_name: "Claude", kind: "sign-in", identity: null,
             made: 1, used: 2, stale: false, facilitate: true, state: "live", revoked: null, revoked_by: null },
           { label: "no id" }, null],
    ended: [{ id: "g2", kind: "key", state: "revoked", revoked: 3, revoked_by: "page" }],
  });
  assert.equal(got.live.length, 1);
  assert.equal(got.live[0].facilitate, true);
  assert.deepEqual(got.ended[0], { id: "g2", label: null, app: null, client_name: null, kind: "key", identity: null,
                                   made: null, used: null, stale: null, facilitate: false, state: "revoked",
                                   revoked: 3, revoked_by: "page" });
  assert.equal(parseSignins(null), null);
  assert.equal(parseSignins({ state: "?" }), null);
  assert.deepEqual(parseSignins({ state: "error", detail: "d" }),
                   { state: "error", detail: "d", today: null, live: [], ended: [] });
});

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const at = (text) => Date.parse(`${text}Z`) / 1000;
const NOW = at("2026-11-10T15:00:00");
const NEAR = { ...UTC, near: (when, options) => UTC.near(when, { ...options, now: NOW }),
               date: (when, options) => UTC.date(when, { ...options, now: NOW }) };

function grant(parts) {
  return { id: "g", label: null, app: "claude", client_name: "Claude", kind: "sign-in", identity: null,
           made: at("2026-11-01T10:00:00"), used: null, stale: false, facilitate: false, state: "live", revoked: null,
           revoked_by: null, ...parts };
}
const answer = (live, ended = []) => parseSignins({ state: "up", detail: null, today: "2026-11-10", live, ended });

test("a sign-in's row: its name, the app, when it signed in, and when it was last used", () => {
  const [row] = liveRows(answer([grant({ id: "g1", label: "laptop", used: at("2026-11-10T14:03:00") })]), NEAR);
  assert.deepEqual(row, { id: "g1", name: "laptop", phrases: ["Claude", "signed in Nov 1"],
                          fact: "last used 14:03", mark: "idle" });
});

test("a key's row names its app and identity, and a key never used says so", () => {
  const [row] = liveRows(answer([grant({ id: "g2", app: "other", client_name: "Muse", kind: "key",
                                         identity: "muse-app" })]), NEAR);
  assert.deepEqual(row, { id: "g2", name: "key, Nov 1", phrases: ["Muse", "key · made Nov 1", "acts as muse-app"],
                          fact: NOT_USED_YET, mark: "idle" });
  assert.equal(NOT_USED_YET, "not used yet");
});

test("a stale sign-in is marked amber and says it was made under an old address", () => {
  const [row] = liveRows(answer([grant({ id: "g3", app: "chatgpt", client_name: null, stale: true, facilitate: true,
                                         used: at("2026-11-09T21:34:00") })]), NEAR);
  assert.deepEqual(row.phrases, ["ChatGPT", "signed in Nov 1", FACILITATE_ON, OLD_ADDRESS]);
  assert.equal(row.mark, "waiting");
  assert.equal(row.fact, "last used yesterday 21:34");
  assert.equal(OLD_ADDRESS, "made under an old address");
  assert.equal(FACILITATE_ON, "facilitate mode on");
  // An address that can't be read leaves `stale` unknown: no mark and no phrase.
  const [unknown] = liveRows(answer([grant({ stale: null })]), NEAR);
  assert.equal(unknown.mark, "idle");
  assert.equal(unknown.phrases.includes(OLD_ADDRESS), false);
});

test("newest use first; one never used sorts by when it was made", () => {
  const rows = liveRows(answer([
    grant({ id: "old-use", used: at("2026-11-05T00:00:00") }),
    grant({ id: "new-made", made: at("2026-11-09T00:00:00") }),
    grant({ id: "new-use", used: at("2026-11-10T12:00:00") }),
    grant({ id: "old-made", made: at("2026-10-01T00:00:00") }),
  ]), NEAR);
  assert.deepEqual(rows.map((row) => row.id), ["new-use", "new-made", "old-use", "old-made"]);
});

test("an app's name holding markup is kept as text", () => {
  const [row] = liveRows(answer([grant({ app: "other", client_name: "<img src=x onerror=alert(1)>" })]), NEAR);
  assert.equal(row.phrases[0], "<img src=x onerror=alert(1)>");
  assert.equal(row.name, "<img src=x onerror=alert(1)>, Nov 1");
});

test("the ended ones fold to their counts, each with when and by what", () => {
  const revoked = at("2026-11-09T08:00:00");
  const ended = [
    grant({ id: "a", label: "a", state: "revoked", revoked, revoked_by: "cli" }),
    grant({ id: "b", label: "b", state: "revoked", revoked, revoked_by: "disable" }),
    grant({ id: "c", label: "c", state: "revoked", revoked, revoked_by: "stop" }),
    grant({ id: "d", label: "d", state: "revoked", revoked, revoked_by: "client" }),
    grant({ id: "e", label: "e", state: "revoked", revoked, revoked_by: "refresh-reuse" }),
    grant({ id: "f", label: "f", state: "revoked", revoked, revoked_by: "page" }),
    grant({ id: "g", label: "g", state: "expired" }),
  ];
  const signins = answer([], ended);
  assert.equal(foldLine(signins), "6 revoked, 1 expired");
  assert.deepEqual(endedRows(signins, NEAR).map((row) => row.ended), [
    "revoked yesterday 08:00 at the terminal",
    "revoked yesterday 08:00 when the connector was turned off",
    "revoked yesterday 08:00 when the connector was turned off",
    "revoked yesterday 08:00 by the app",
    "revoked yesterday 08:00 because its token was used twice",
    "revoked yesterday 08:00 on this page",
    "expired",
  ]);
  assert.equal(foldLine(answer([], [ended[6]])), "1 expired");
  assert.equal(foldLine(answer([], [ended[0]])), "1 revoked");
  assert.equal(foldLine(answer([grant({})])), null);
});

function door(parts = {}) {
  return parseDoor({ state: "up", detail: null, today: "2026-11-10", elsewhere: null, switch: true, server: "answers",
                     served: "https://door.example.net", address: "https://door.example.net", gates: ["terminal"],
                     faults: [], ...parts });
}

test("Add a sign-in shows only while on, with an address read and a gate loaded", () => {
  assert.equal(ADD_A_SIGNIN, "Add a sign-in");
  assert.equal(addOffered(door()), true);
  assert.equal(addOffered(door({ switch: false })), false);
  assert.equal(addOffered(door({ address: null })), false);
  assert.equal(addOffered(door({ gates: [] })), false);
  assert.equal(addOffered(door({ gates: null })), false);
  assert.equal(addOffered(door({ elsewhere: "x" })), false);
  assert.equal(addOffered(null), false);
});

test("Add a sign-in's two ways", () => {
  const [signs, key] = addWays("https://door.example.net");
  assert.equal(signs.title, AN_APP_THAT_SIGNS_IN);
  assert.deepEqual(signs.steps.map((step) => [step.before, step.copy, step.after]), [
    ["In the app, add a custom connector and paste", "https://door.example.net/mcp", "."],
    ["It opens the sign-in page. At your own terminal:", "moxi connector code --label NAME", ""],
    ["Type the code into that page.", null, ""],
  ]);
  assert.equal(key.title, AN_APP_THAT_TAKES_A_KEY);
  assert.deepEqual(key.steps.map((step) => [step.copy, step.after]),
                   [["moxi connector key --label NAME --identity NAME", ", then give the app the address and the key."]]);
  assert.equal(CODE_COMMAND, "moxi connector code --label NAME");
  assert.equal(KEY_COMMAND, "moxi connector key --label NAME --identity NAME");
  assert.equal(SHOWN_ONCE, "A code or a key is shown once, in that terminal. This page makes neither and shows "
    + "neither.");
});
