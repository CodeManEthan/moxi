import assert from "node:assert/strict";
import test from "node:test";

import { timesFor } from "../../../ui/web/src/times.ts";

import {
  AN_APP, appName, faultViews, isOff, NO_CALL_YET, NOT_CHECKED_YET, OFF, OFF_CANT_TELL, OFF_STILL_RUNNING,
  ON_CANT_TELL, ON_CHECK_FAILED, ON_OTHER_ADDRESS, ON_REACHABLE, ON_RUNNING, ON_UNREACHABLE, ON_UNSIGNED,
  parseDoor, proofLine, signinName, stateLine, usedBy,
} from "../src/words.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const at = (text) => Date.parse(`${text}Z`) / 1000;
const NOW = at("2026-11-10T15:00:00");
const NEAR = { ...UTC, near: (when, options) => UTC.near(when, { ...options, now: NOW }) };
const ADDRESS = "https://door.example.net";

/** A door answer as `/api/door` gives one, switched on and served at its address. */
function answer(parts = {}) {
  return {
    state: "up", detail: null, today: "2026-11-10", elsewhere: null, switch: true, server: "answers",
    served: ADDRESS, address: ADDRESS, source: "tunnel", edge: "tailscale", port: 443, reached_ports: [443],
    local_port: 8411, tunnel: "entry", tunnel_state: "on", last_use: null, tools: [], withheld: [], gates: ["terminal"],
    faults: [], ...parts,
  };
}
const door = (parts) => parseDoor(answer(parts));
const fault = (kind, one, two, fix = null) => ({ kind, one, two, fix });

test("an app is named by the connector's word, else its client's name, else an app", () => {
  assert.equal(appName("claude", "Claude"), "Claude");
  assert.equal(appName("chatgpt", null), "ChatGPT");
  assert.equal(appName("gemini", null), "Gemini");
  assert.equal(appName("grok", null), "Grok");
  assert.equal(appName("other", "My <b>tool</b>"), "My <b>tool</b>");
  assert.equal(appName(null, "Client"), "Client");
  assert.equal(appName("other", null), AN_APP);
  assert.equal(appName(null, ""), AN_APP);
  assert.equal(appName("toString", null), AN_APP);
});

// A day of the clock's year is worded without its year: the tests that word one set the clock
// to the year their data speaks of.
const DATE_NOW = Date.parse("2026-11-10T15:00:00Z");

test("a sign-in is named by its label, else its app or key and the date it was made", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const made = at("2026-11-05T09:00:00");
  assert.equal(signinName({ label: "laptop", app: "claude", kind: "sign-in", made }, UTC), "laptop");
  assert.equal(signinName({ label: null, app: "claude", kind: "sign-in", made }, UTC), "Claude, Nov 5");
  assert.equal(signinName({ label: null, app: "other", client_name: "Muse", kind: "sign-in", made }, UTC),
               "Muse, Nov 5");
  assert.equal(signinName({ label: null, app: "gemini", kind: "key", made }, UTC), "key, Nov 5");
  assert.equal(signinName({ label: null, app: null, kind: "sign-in", made: null }, UTC), AN_APP);
  assert.equal(usedBy({ label: null, app: "grok", kind: "sign-in" }), "Grok");
  assert.equal(usedBy({ label: null, app: null, kind: "key" }), "a key");
  assert.equal(usedBy({ label: "phone", app: "claude", kind: "sign-in" }), "phone");
});

test("each state line of the Door, the first that holds", () => {
  const cases = [
    [{ elsewhere: "This page reads another Moxi home." }, "This page reads another Moxi home.", false],
    [{ switch: false, server: "nobody", served: null }, OFF, false],
    [{ switch: false, server: "answers" }, OFF_STILL_RUNNING, true],
    [{ switch: false, server: "unknown", served: null }, OFF_CANT_TELL, true],
    [{ server: "unknown", served: null }, ON_CANT_TELL, true],
    [{ server: "nobody", served: null }, ON_UNREACHABLE, true],
    [{ served: null }, ON_UNREACHABLE, true],
    [{ faults: [fault("unsigned", "A call without a sign-in wasn't refused", "at 14:02")] }, ON_UNSIGNED, true],
    [{ faults: [fault("other-address", "The server isn't at the address that is set", "x")] }, ON_OTHER_ADDRESS,
     true],
    [{ faults: [fault("check", "The last check failed", "x")] }, ON_CHECK_FAILED, true],
    [{ edge: "cloudflare", last_check: { at: NOW, passed: true } }, ON_REACHABLE, false],
    [{ edge: "cloudflare", last_check: { at: NOW, passed: false } }, ON_RUNNING, false],
    [{ edge: "tailscale", last_check: { at: NOW, passed: true } }, ON_RUNNING, false],
    [{ edge: "typed", last_check: { at: NOW, passed: true } }, ON_RUNNING, false],
    [{}, ON_RUNNING, false],
  ];
  for (const [parts, text, heavy] of cases) {
    assert.deepEqual(stateLine(door(parts)), { text, heavy }, JSON.stringify(parts));
  }
  assert.equal(OFF, "Off. The connector answers nobody.");
  assert.equal(OFF_STILL_RUNNING, "The switch is off, but the connector is still running");
  assert.equal(OFF_CANT_TELL, "The switch is off, and Moxi can't tell whether the connector stopped");
  assert.equal(ON_CANT_TELL, "On, but Moxi can't tell whether the server is running");
  assert.equal(ON_UNREACHABLE, "On, but your apps can't reach it");
  assert.equal(ON_UNSIGNED, "On, and a call without a sign-in wasn't refused");
  assert.equal(ON_OTHER_ADDRESS, "On, but not at the address that is set");
  assert.equal(ON_CHECK_FAILED, "On, but the last check failed");
  assert.equal(ON_REACHABLE, "On. Reachable from the internet when last checked.");
  assert.equal(ON_RUNNING, "On. The server is running at the address that is set.");
});

test("an earlier fault wins: unsigned over another address over a failed check", () => {
  const all = [fault("check", "c", ""), fault("other-address", "o", ""), fault("unsigned", "u", "")];
  assert.equal(stateLine(door({ faults: all })).text, ON_UNSIGNED);
  assert.equal(stateLine(door({ faults: all.slice(0, 2) })).text, ON_OTHER_ADDRESS);
});

test("no state line from a Door whose parts weren't read", () => {
  const unread = parseDoor({ state: "error", detail: "The connector's settings can't be read.", today: "2026-11-10",
                             faults: [] });
  assert.equal(stateLine(unread), null);
  assert.equal(stateLine(door({ switch: null })), null);
  assert.equal(stateLine(door({ server: null })), null);
  assert.equal(parseDoor(null), null);
  assert.equal(parseDoor({ state: "maybe" }), null);
  assert.equal(parseDoor([]), null);
});

test("only off with nobody at the socket is the Off state", () => {
  assert.equal(isOff(door({ switch: false, server: "nobody" })), true);
  assert.equal(isOff(door({ switch: false, server: "answers" })), false);
  assert.equal(isOff(door({ switch: true, server: "nobody" })), false);
  assert.equal(isOff(door({ elsewhere: "x", switch: false, server: "nobody" })), false);
});

test("the proof line: the last call and the last check, each only with its fact", () => {
  const used = at("2026-11-10T14:03:00");
  const checked = at("2026-11-09T21:34:00");
  const use = { id: "g1", label: "laptop", app: "claude", client_name: "Claude", kind: "sign-in", used };
  assert.deepEqual(proofLine(door({ last_use: use, last_check: { at: checked, passed: true } }), NEAR),
                   ["last call 14:03, from laptop", "checked yesterday 21:34"]);
  assert.deepEqual(proofLine(door({ edge: "cloudflare", last_use: use, last_check: { at: checked, passed: true } }),
                             NEAR),
                   ["last call 14:03, from laptop", "checked yesterday 21:34 from outside"]);
  assert.deepEqual(proofLine(door({ last_use: null, last_check: null }), NEAR), [NO_CALL_YET, NOT_CHECKED_YET]);
  assert.equal(NO_CALL_YET, "no call yet");
  assert.equal(NOT_CHECKED_YET, "not checked yet");
  // An answer without `last_check` (an older page server) draws no check part.
  const older = answer({ last_use: null });
  delete older.last_check;
  assert.deepEqual(proofLine(parseDoor(older), NEAR), [NO_CALL_YET]);
  // With the sign-ins file unreadable, no call is not known.
  assert.deepEqual(proofLine(door({ last_use: null, last_check: null,
                                    faults: [fault("grants", "The sign-ins file can't be read from this page", "")] }),
                             NEAR), [NOT_CHECKED_YET]);
  const key = { id: "g2", label: null, app: "other", client_name: null, kind: "key", used };
  assert.deepEqual(proofLine(door({ last_use: key }), NEAR).slice(0, 1), ["last call 14:03, from a key"]);
});

test("no proof line while off, elsewhere or unread", () => {
  assert.deepEqual(proofLine(door({ switch: false, server: "nobody", last_use: null, last_check: null }), NEAR), []);
  assert.deepEqual(proofLine(door({ elsewhere: "x" }), NEAR), []);
  assert.deepEqual(proofLine(parseDoor({ state: "error", detail: "d", today: null, faults: [] }), NEAR), []);
});

/** Each fault the Door can give, in its order, worded as the server words it. */
const FAULTS = [
  fault("still-on", "The connector is still running",
        "The switch is off, and its server may still let apps in. If it answers after the fix too, it runs outside "
        + "Moxi's service: end process 4242.", "moxi install connector"),
  fault("unsigned", "A call without a sign-in wasn't refused",
        "At 14:02 the check's call was let in; if you don't know why, shut the door.", "moxi connector check"),
  fault("no-answer", "The connector's server isn't running",
        "The switch is on, so your apps get an error at the address.", "moxi connector enable"),
  fault("unknown", "The connector's server didn't answer in time", "Moxi can't tell whether it is running.",
        "moxi connector enable"),
  fault("tunnel-record", "Tunnel's record can't be read", "Moxi can't tell whether a public address is set.",
        "moxi doctor tunnel"),
  fault("no-address", "The connector has no public address",
        "Your apps have nowhere to call. Set its address in Settings › connector."),
  fault("other-address", "The server isn't at the address that is set",
        "It serves https://old.example.net; it looks again every 30 s.", "moxi services restart connector/server"),
  fault("forwards", "A public address is still set for the connector", "Nothing needs it while the switch is off.",
        "moxi tunnel remove connector/mcp"),
  fault("check", "The last check failed", "At 09:12, the address didn't reach this connector.",
        "moxi connector check"),
  fault("port", "The address uses port 8443", "Chat apps are known to reach only port 443."),
  fault("edge", "Cloudflare stands in front of the address", "The last check passed at 09:12.",
        "moxi connector check"),
  fault("edge", "You typed the address, so Moxi can't see what stands in front of it", "No check has run yet.",
        "moxi connector check"),
  fault("provider", "comms's tools didn't start", "comms isn't running."),
  fault("provider", "notes_read is declared twice, so neither serves it", "notes and memory declare it."),
  fault("no-tools", "It serves no tools", "An app can sign in and find nothing to use."),
  fault("no-gate", "No sign-in code can be made on this machine",
        "Nothing installed can tell your terminal from an agent session."),
  fault("row", "startup", "A provider took 12 s to start."),
  fault("stale", "1 sign-in was made under an old address; 1 key was made under an old address",
        "A sign-in: remove the connector in the app and add it again with the new address. A key: make a new one "
        + "and give it to the app.", "moxi connector key --label 'my key' --identity muse-app"),
  fault("grants", "The sign-ins file can't be read from this page",
        "The server may hold a copy it read earlier, so apps may still get in."),
  fault("burned", "Many wrong sign-in codes were typed, so phone's code was dropped",
        "12 wrong codes over 3 minutes. Nobody got in.", "moxi connector code --label phone"),
  fault("reuse", "laptop's sign-in was used twice, so it was revoked",
        "A token used twice is how a copied one shows; laptop must sign in again. If that wasn't you signing in "
        + "again, shut the door."),
];

test("each notice has three lines, with Copy only for a command", () => {
  const views = faultViews(door({ faults: FAULTS }));
  assert.equal(views.length, FAULTS.length);
  views.forEach((view, i) => {
    const given = FAULTS[i];
    assert.deepEqual(view, { kind: given.kind, what: given.one, why: given.two, fix: given.fix,
                             copy: given.fix !== null, notice: given.kind === "edge" ? "waiting" : "failure" });
  });
  assert.deepEqual(views.filter((view) => !view.copy).map((view) => view.kind),
                   ["no-address", "port", "provider", "provider", "no-tools", "no-gate", "row", "grants", "reuse"]);
});

test("a fault missing its words is dropped, and an unknown kind is drawn as given", () => {
  const views = faultViews(door({ faults: [{ kind: "new-kind", one: "Something new", two: "why", fix: null },
                                            { kind: "x" }, null, "text", { one: "no kind" }] }));
  assert.deepEqual(views.map((view) => view.kind), ["new-kind"]);
  assert.deepEqual(faultViews(door({ elsewhere: "x", faults: FAULTS })), []);
});

test("a fault's text is kept as given, markup and all", () => {
  const [view] = faultViews(door({ faults: [fault("row", "<img src=x>", "<b>bold</b>")] }));
  assert.equal(view.what, "<img src=x>");
  assert.equal(view.why, "<b>bold</b>");
});
