import assert from "node:assert/strict";
import test from "node:test";

import { timesFor } from "../../../ui/web/src/times.ts";

import {
  ADDRESS_FAILURES, ADDRESS_GONE, ALREADY_REVOKED, CHECK_PASSED, CHECK_REFUSALS, CHECKING, checkOutcome,
  NO_LONGER_KEPT, outcomePlace, RETURN_KEY, RETURN_SIGNIN, revokeConfirm, revokeOutcome, STOPS_AT_NEXT_CALL, unsignedWords, ADDRESS_NONE, AGENTS_UNTOUCHED, APPS_KEEP_IT, DONE_WORDS, GRANTS_UNREADABLE,
  jobId, joined, MAYBE_DONE, parseStatus, RECORD_UNREADABLE, REMOVES_ADDRESS, reportLines, REVOKES_EVERY, Runner,
  RUNNING_WORDS, SIGN_IN_AGAIN, shutConfirm, shutOffered, STATUS_FAILS_FOR_S, SWITCH_HELD, SWITCH_SLOW_S,
  TERMINAL_VERB, TURNS_OFF, TYPED_ADDRESS,
} from "../src/acts.ts";
import { parseSignins } from "../src/signins.ts";
import { parseDoor } from "../src/words.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const at = (text) => Date.parse(`${text}Z`) / 1000;

function door(parts = {}) {
  return parseDoor({
    state: "up", detail: null, today: "2026-11-10", elsewhere: null, switch: true, server: "answers",
    served: "https://door.example.net", address: "https://door.example.net", source: "tunnel", edge: "tailscale",
    port: 443, reached_ports: [443], local_port: 8411, tunnel: "entry", tunnel_state: "on", last_use: null,
    last_check: null, tools: [], withheld: [], gates: ["terminal"], faults: [], ...parts,
  });
}

function signins(live) {
  return parseSignins({ state: "up", detail: null, today: "2026-11-10", live, ended: [] });
}

const grant = (id, parts = {}) => ({
  id, label: null, app: "claude", client_name: null, kind: "sign-in", identity: null, made: at("2026-11-09T10:00:00"),
  used: null, stale: false, facilitate: false, state: "live", revoked: null, revoked_by: null, ...parts,
});

// -- the runner over seams --------------------------------------------------------------

function rig(answers) {
  const sent = [];
  const timers = [];
  let now = 1000;
  let settled = 0;
  let changed = 0;
  const runner = new Runner({
    send: async (path, body) => {
      sent.push({ path, body });
      const next = answers(path, body, sent.length);
      if (next instanceof Error) throw next;
      return next;
    },
    random: () => Uint8Array.from({ length: 16 }, (_, i) => (i * 17 + sent.length) % 256),
    now: () => now,
    later: (fn, ms) => {
      const timer = { fn, ms };
      timers.push(timer);
      return timer;
    },
    cancel: (timer) => {
      const i = timers.indexOf(timer);
      if (i >= 0) timers.splice(i, 1);
    },
    changed: () => { changed += 1; },
    settled: () => { settled += 1; },
  });
  const flush = () => new Promise((resolve) => setImmediate(resolve));
  return {
    runner, sent, timers,
    get settled() { return settled; },
    get changed() { return changed; },
    advance: (s) => { now += s; },
    /** Fires the one timer set, as a second passes. */
    tick: async (s = 1) => {
      assert.equal(timers.length, 1, "one status read is set at a time");
      now += s;
      timers.shift().fn();
      await flush();
    },
    flush,
  };
}

const status = (phase, steps = [], parts = {}) => ({
  status: 200,
  data: { state: "up", detail: null, today: "2026-11-10", job: "x", act: "shut-off", phase, outcome: null, code: null,
          refusal: null, passed: null, failed: null, unsigned_status: null, steps, ...parts },
});
const step = (name, state, code = null) => ({ step: name, state, code });

test("a job id is 32 lower-case hex characters, new for each press", () => {
  assert.equal(jobId(Uint8Array.from({ length: 16 }, (_, i) => i * 16 + 10)), "0a1a2a3a4a5a6a7a8a9aaabacadaeafa");
  assert.match(jobId(crypto.getRandomValues(new Uint8Array(16))), /^[0-9a-f]{32}$/);
});

test("the status answer is read part by part, and one that isn't a status is none", () => {
  const read = parseStatus(status("running", [step("revoke", "done"), { step: 3 }, step("switch", "running")]).data);
  assert.equal(read.phase, "running");
  assert.deepEqual(read.steps, [step("revoke", "done"), step("switch", "running")]);
  assert.equal(parseStatus({ phase: "later" }), null);
  assert.equal(parseStatus(null), null);
  assert.equal(parseStatus({ phase: "done", unsigned_status: 401.5 }).unsigned_status, null);
});

test("a press sends its act once with a new job, and a second press while it runs sends nothing", async () => {
  const r = rig((path) => (path.startsWith("api/status") ? status("running", [step("revoke", "running")])
    : { status: 202, data: { status: "/api/status?job=x" } }));
  const press = r.runner.press("shut-off");
  assert.equal(press.state, "sending");
  assert.equal(r.runner.press("shut-off"), null);
  await r.flush();
  assert.equal(r.sent.length, 1);
  assert.equal(r.sent[0].path, "api/shut-off");
  assert.match(r.sent[0].body.job, /^[0-9a-f]{32}$/);
  assert.equal(press.state, "running");
  assert.equal(r.runner.press("shut-off"), null);
  await r.tick();
  assert.equal(r.sent[1].path, `api/status?job=${press.job}`);
  assert.equal(r.timers[0].ms, 1000);
  r.runner.close();
  assert.equal(r.timers.length, 0);
});

test("each step's time is when it was first seen ended, and the press settles once the job ends", async () => {
  const answers = [
    status("running", [step("revoke", "running")]),
    status("running", [step("revoke", "done"), step("switch", "running")]),
    status("done", [step("revoke", "done"), step("switch", "done"), step("address", "done")]),
  ];
  const r = rig((path) => (path.startsWith("api/status") ? answers.shift() : { status: 202, data: {} }));
  const press = r.runner.press("shut-off");
  await r.flush();
  await r.tick();
  assert.deepEqual(press.seen, {});
  await r.tick();
  assert.deepEqual(press.seen, { revoke: 1002 });
  assert.equal(r.settled, 0);
  await r.tick();
  assert.equal(press.state, "ended");
  assert.deepEqual(press.seen, { revoke: 1002, switch: 1003, address: 1003 });
  assert.equal(r.settled, 1);
  assert.equal(r.timers.length, 0);
  // A new press after it ended is a new job.
  r.runner.press("shut-off");
  assert.notEqual(r.sent.at(-1).body.job, press.job);
});

test("a 422 shows its sentence and the verb at the terminal; another answer says nothing was done", async () => {
  const r = rig(() => ({ status: 422, data: { refused: "This page server reads another Moxi home." } }));
  const press = r.runner.press("revoke", { grant: "g1" });
  await r.flush();
  assert.deepEqual(r.sent[0].body.grant, "g1");
  assert.equal(press.state, "refused");
  assert.equal(press.refusal, "This page server reads another Moxi home.");
  assert.equal(r.settled, 0);
  assert.equal(TERMINAL_VERB["shut-off"], "moxi connector disable");
  assert.equal(TERMINAL_VERB.check, "moxi connector check");
  const other = rig(() => ({ status: 400, data: null }));
  const refused = other.runner.press("check");
  await other.flush();
  assert.equal(refused.refusal, "The connector's page server answered with status 400, so nothing was done.");
});

test("a 502, a 504 or no answer to the press may have been done, and the page reads again", async () => {
  for (const answer of [{ status: 502, data: null }, { status: 504, data: null }, { status: 0, data: null },
    new Error("gone")]) {
    const r = rig(() => answer);
    const press = r.runner.press("shut-off");
    await r.flush();
    assert.equal(press.state, "maybe");
    assert.equal(r.settled, 1);
    assert.equal(r.timers.length, 0);
  }
  assert.equal(MAYBE_DONE, "It may have been done.");
});

test("an unknown phase may have been done", async () => {
  const r = rig((path) => (path.startsWith("api/status") ? status("unknown") : { status: 202, data: {} }));
  const press = r.runner.press("check");
  await r.flush();
  await r.tick();
  assert.equal(press.state, "maybe");
  assert.equal(r.settled, 1);
});

test("30 s of status reads that fail may have been done; one that answers between starts the 30 s again", async () => {
  let fail = true;
  const r = rig((path) => {
    if (!path.startsWith("api/status")) return { status: 202, data: {} };
    return fail ? { status: 502, data: null } : status("running", [step("revoke", "running")]);
  });
  const press = r.runner.press("shut-off");
  await r.flush();
  for (let i = 0; i < 20; i += 1) await r.tick();
  fail = false;
  await r.tick();
  fail = true;
  for (let i = 0; i < STATUS_FAILS_FOR_S; i += 1) await r.tick();
  assert.equal(press.state, "running");
  await r.tick();
  assert.equal(press.state, "maybe");
  assert.equal(r.settled, 1);
});

// -- Shut off's confirm ------------------------------------------------------------------

test("Shut off is offered unless the door is off, nobody answers and nothing of an address is left", () => {
  assert.equal(shutOffered(door()), true);
  assert.equal(shutOffered(door({ switch: false, server: "answers" })), true);
  assert.equal(shutOffered(door({ switch: false, server: "unknown" })), true);
  assert.equal(shutOffered(door({ switch: false, server: "nobody" })), false);
  for (const kind of ["forwards", "tunnel-record"]) {
    assert.equal(shutOffered(door({ switch: false, server: "nobody",
                                    faults: [{ kind, one: "x", two: "y", fix: null }] })), true);
  }
  assert.equal(shutOffered(door({ elsewhere: "another home" })), false);
  assert.equal(shutOffered(null), false);
});

test("the confirm lists the steps that will run, from the Door and sign-in reads", () => {
  const two = signins([grant("a", { label: "laptop" }), grant("b", { kind: "key", label: "<b>phone</b>" })]);
  const full = shutConfirm(door(), two, UTC, { tunnel: true, comms: true });
  assert.deepEqual(full.lines, ["Revokes laptop and <b>phone</b>", TURNS_OFF, REMOVES_ADDRESS]);
  assert.equal(TURNS_OFF, "Turns off the switch and stops the connector's server");
  assert.deepEqual(full.reopen.map((one) => one.command), ["moxi connector enable", "moxi tunnel add connector/mcp",
                                                            "moxi connector check"]);
  assert.deepEqual(full.after, [SIGN_IN_AGAIN, AGENTS_UNTOUCHED, APPS_KEEP_IT]);
  assert.equal(SIGN_IN_AGAIN, "Each app signs in again with a new code; an app with a key needs a new key.");
  assert.equal(APPS_KEEP_IT, "The apps keep the connector in their lists; its calls fail until you reopen it.");
  // The sign-ins can't be read here: every one is named.
  assert.equal(shutConfirm(door(), null, UTC, { tunnel: true, comms: true }).lines[0], REVOKES_EVERY);
  assert.equal(shutConfirm(door({ faults: [{ kind: "grants", one: "x", two: "y", fix: null }] }), two, UTC,
                           { tunnel: true, comms: true }).lines[0], REVOKES_EVERY);
  // None live: no revoke line.
  assert.deepEqual(shutConfirm(door(), signins([]), UTC, { tunnel: true, comms: true }).lines,
                   [TURNS_OFF, REMOVES_ADDRESS]);
  // Tunnel's record can't be read; a typed address.
  assert.deepEqual(shutConfirm(door({ tunnel: "unreadable" }), signins([]), UTC, { tunnel: true, comms: false }).lines,
                   [TURNS_OFF, RECORD_UNREADABLE]);
  assert.deepEqual(shutConfirm(door({ tunnel: "none", source: "public_url", edge: "typed" }), signins([]), UTC,
                               { tunnel: true, comms: false }).lines, [TURNS_OFF, TYPED_ADDRESS]);
});

test("on core, ui and connector alone the confirm says nothing of tunnel or comms", () => {
  const alone = shutConfirm(door({ tunnel: null, source: "public_url", edge: "typed" }), signins([grant("a")]), UTC,
                            { tunnel: false, comms: false });
  const words = JSON.stringify(alone).toLowerCase();
  assert.ok(!words.includes("tunnel"), words);
  assert.ok(!words.includes("agent"), words);
  assert.ok(!words.includes("mail"), words);
  assert.deepEqual(alone.reopen[1], { command: null, text: "Set its address in Settings › connector" });
});

test("names are joined as a sentence lists them", () => {
  assert.equal(joined(["a"]), "a");
  assert.equal(joined(["a", "b"]), "a and b");
  assert.equal(joined(["a", "b", "c"]), "a, b and c");
});

// -- Shut off's report -------------------------------------------------------------------

function pressOf(steps, { seen = {}, since = {} } = {}) {
  return { act: "shut-off", job: "j", grant: null, state: "running", refusal: null, seen, since,
           status: parseStatus(status("running", steps).data) };
}

test("the report lists only the steps that have started; a running one is dim words, never failed", () => {
  assert.deepEqual(reportLines(pressOf([]), 0, { tunnel: true }), []);
  const lines = reportLines(pressOf([step("revoke", "done"), step("switch", "running")],
                                    { seen: { revoke: at("2026-11-10T15:00:00") }, since: { switch: 100 } }),
                            110, { tunnel: true });
  assert.deepEqual(lines.map((one) => [one.step, one.state, one.text, one.note]), [
    ["revoke", "done", DONE_WORDS.revoke, null],
    ["switch", "running", RUNNING_WORDS.switch, null],
  ]);
  assert.equal(lines[0].at, at("2026-11-10T15:00:00"));
  assert.ok(!/fail/i.test(lines[1].text));
});

test("a switch step still running after 30 s says another command may be holding it up", () => {
  const press = pressOf([step("revoke", "done"), step("switch", "running")], { since: { switch: 100 } });
  assert.equal(reportLines(press, 100 + SWITCH_SLOW_S - 1, { tunnel: true })[1].note, null);
  assert.equal(reportLines(press, 100 + SWITCH_SLOW_S, { tunnel: true })[1].note, SWITCH_HELD);
  assert.equal(SWITCH_HELD, "Another Moxi command, such as an install, may be holding this up. It goes on when that "
    + "ends.");
});

test("each done step's words: the address taken down, no longer held, or none held", () => {
  const words = (address) => reportLines(pressOf([step("revoke", "done"), step("switch", "done"), address]), 0,
                                         { tunnel: true }).map((one) => one.text);
  assert.deepEqual(words(step("address", "done")), ["Every sign-in is revoked", "The connector's server has stopped",
                                                    "Tunnel took the public address down"]);
  assert.equal(words(step("address", "done", "gone"))[2], ADDRESS_GONE);
  assert.equal(ADDRESS_GONE, "Tunnel no longer held an address");
  assert.equal(words(step("address", "skipped"))[2], ADDRESS_NONE);
  assert.equal(ADDRESS_NONE, "Tunnel held no address");
  // Without tunnel the skipped step says nothing.
  assert.deepEqual(reportLines(pressOf([step("address", "skipped")]), 0, { tunnel: false }), []);
});

const failed = (name, code) => reportLines(pressOf([step(name, "failed", code)]), 0, { tunnel: true })[0];
const commands = (line) => line.fixes.map((one) => one.command);

test("a failed revoke step gives disable, or for a file that can't be read the folder to move it out of", () => {
  for (const code of ["write", "raised", null]) {
    const line = failed("revoke", code);
    assert.equal(line.state, "failed");
    assert.equal(line.text, "The sign-ins weren't revoked.");
    assert.deepEqual(commands(line), ["moxi connector disable"]);
  }
  const unreadable = failed("revoke", "unreadable");
  assert.equal(unreadable.text, GRANTS_UNREADABLE);
  assert.match(GRANTS_UNREADABLE, /Move grants\.json out of the connector's grants folder\. With no file there is no sign-in\./);
  assert.deepEqual(commands(unreadable), ["moxi paths connector"]);
});

test("each failed switch step gives the command that works then, or none where the service is off already", () => {
  assert.deepEqual(commands(failed("switch", "locked")), ["moxi connector disable"]);
  assert.deepEqual(commands(failed("switch", "raised")), ["moxi connector disable"]);
  assert.deepEqual(commands(failed("switch", "config")), ["moxi config connector check", "moxi connector disable"]);
  assert.deepEqual(commands(failed("switch", "units")), ["moxi install connector"]);
  assert.deepEqual(commands(failed("switch", "still-on")), []);
  assert.equal(failed("switch", "still-on").text,
               "The switch and the service are off, but a server still answers as the connector.");
  assert.deepEqual(commands(failed("switch", "unknown")), []);
  assert.match(failed("switch", "unknown").text, /This page looks again every 30 s\.$/);
  assert.deepEqual(commands(failed("switch", "a-new-code")), ["moxi connector disable"]);
});

test("each failed address step takes section 5's words and commands", () => {
  const table = {
    record: ["Tunnel's record can't be read, so the address may still be up.", ["moxi doctor tunnel"]],
    unit: ["Tunnel dropped the address, but cloudflared may still serve it.", ["moxi tunnel repair"]],
    locked: ["Another change to tunnel's addresses is under way. This one changed nothing.",
             ["moxi tunnel remove connector/mcp"]],
    busy: ["Another change to tunnel's addresses is under way. This one changed nothing.",
           ["moxi tunnel remove connector/mcp"]],
    half: ["The removal didn't finish, so the address may still be up.", ["moxi tunnel repair"]],
    unread: ["Tailscale couldn't be read, so the address was left as it is. Once Tailscale runs:",
             ["moxi tunnel remove connector/mcp"]],
    kept: ["The removal failed, so the address may still be up.", ["moxi tunnel remove connector/mcp"]],
    refused: ["Tunnel won't take the address down as things stand. The first command says why and what to do; the "
              + "second takes down what is left after that.", ["moxi doctor tunnel", "moxi tunnel remove connector/mcp"]],
    raised: ["The removal failed, so the address may still be up.", ["moxi doctor tunnel"]],
  };
  assert.deepEqual(Object.keys(ADDRESS_FAILURES).sort(), Object.keys(table).sort());
  for (const [code, [words, cmds]] of Object.entries(table)) {
    const line = failed("address", code);
    assert.equal(line.text, words, code);
    assert.deepEqual(commands(line), cmds, code);
  }
  assert.equal(failed("address", "a-new-code").text, table.raised[0]);
});

// -- Revoke and Check again --------------------------------------------------------------

const ended = (act, phase, parts = {}) => ({ act, job: "j", grant: "g", state: "ended", refusal: null, seen: {},
                                             since: {}, status: parseStatus(status(phase, [], parts).data) });

// A day of the clock's year is worded without its year: the tests that word one set the clock
// to the year their data speaks of.
const DATE_NOW = Date.parse("2026-11-10T15:00:00Z");

test("Revoke's confirm names the sign-in, and how a sign-in or a key comes back", (t) => {
  t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW });
  const [code, key] = signins([grant("a", { label: "laptop" }), grant("b", { kind: "key", label: null })]).live;
  assert.deepEqual(revokeConfirm(code, UTC), { question: "Revoke laptop?", lines: [STOPS_AT_NEXT_CALL, RETURN_SIGNIN] });
  const keyed = revokeConfirm(key, UTC);
  assert.equal(keyed.question, "Revoke key, Nov 9?");
  assert.deepEqual(keyed.lines, [STOPS_AT_NEXT_CALL, RETURN_KEY]);
  assert.equal(STOPS_AT_NEXT_CALL, "It stops at its next call. The other sign-ins and the door stay.");
});

test("Revoke's outcomes: the row leaves; already; no longer kept; a failure with grants or the folder", () => {
  assert.equal(revokeOutcome(ended("revoke", "done", { outcome: "revoked" }), "laptop"), null);
  assert.deepEqual(revokeOutcome(ended("revoke", "done", { outcome: "already" }), "laptop"),
                   { state: "done", text: ALREADY_REVOKED, fixes: [] });
  assert.equal(ALREADY_REVOKED, "It was already revoked.");
  assert.deepEqual(revokeOutcome(ended("revoke", "done", { outcome: "unknown" }), "laptop"),
                   { state: "done", text: NO_LONGER_KEPT, fixes: [] });
  assert.equal(NO_LONGER_KEPT, "That sign-in is no longer kept.");
  for (const code of ["write", "raised"]) {
    const failed = revokeOutcome(ended("revoke", "failed", { code }), "laptop");
    assert.equal(failed.state, "failed");
    assert.deepEqual(failed.fixes.map((one) => one.command), ["moxi connector grants"]);
  }
  const unreadable = revokeOutcome(ended("revoke", "failed", { code: "unreadable" }), "laptop");
  assert.equal(unreadable.text, GRANTS_UNREADABLE);
  assert.deepEqual(unreadable.fixes.map((one) => one.command), ["moxi paths connector"]);
  const running = revokeOutcome({ ...ended("revoke", "running"), state: "running" }, "laptop");
  assert.deepEqual(running, { state: "running", text: "Revoking laptop…", fixes: [] });
  assert.equal(revokeOutcome({ ...ended("revoke", "unknown"), state: "maybe" }, "laptop"), null);
});

test("an outcome is drawn under its row while the row is drawn, else apart, so it outlives the row", () => {
  const place = (press, drawn) => outcomePlace(press, revokeOutcome(press, "laptop"), drawn);
  // Already revoked and no longer kept: the re-read drops the row, so the words go apart.
  for (const outcome of ["already", "unknown"]) {
    const press = ended("revoke", "done", { outcome });
    assert.equal(place(press, true), "here");
    assert.equal(place(press, false), "apart");
  }
  // A revoke that took says nothing, wherever its row is.
  assert.equal(place(ended("revoke", "done", { outcome: "revoked" }), false), null);
  assert.equal(place(ended("revoke", "done", { outcome: "revoked" }), true), null);
  // A failure, a refusal and a press that may have been done stay too once the row left.
  assert.equal(place(ended("revoke", "failed", { code: "write" }), false), "apart");
  assert.equal(place({ ...ended("revoke", "unknown"), state: "maybe" }, false), "apart");
  assert.equal(place({ ...ended("revoke", "running"), state: "refused", refusal: "No." }, false), "apart");
  assert.equal(place({ ...ended("revoke", "running"), state: "running" }, true), "here");
  // Check again's outcome likewise outlives its Checked line.
  const check = ended("check", "refused", { refusal: "off" });
  assert.equal(outcomePlace(check, checkOutcome(check), true), "here");
  assert.equal(outcomePlace(check, checkOutcome(check), false), "apart");
});

/** A rig whose status answers the last press with `final`, set per press. */
function settling() {
  let final = null;
  const r = rig((path) => (path.startsWith("api/status") ? final : { status: 202, data: {} }));
  r.settle = async (act, done, body = {}) => {
    final = done;
    const press = r.runner.press(act, body);
    await r.flush();
    await r.tick();
    assert.equal(press.state, "ended");
    return press;
  };
  return r;
}

test("a press of another act ends what Revoke ended in: Revoke, then Check again", async () => {
  const r = settling();
  await r.settle("revoke", status("done", [], { act: "revoke", outcome: "already" }), { grant: "a" });
  assert.ok(r.runner.presses.has("revoke"));
  const check = r.runner.press("check");
  assert.equal(r.runner.presses.has("revoke"), false, "gone in the moment the new press shows that it runs");
  assert.equal(r.runner.presses.get("check"), check);
  assert.equal(check.state, "sending");
  r.runner.close();
});

test("a press of another act ends what Check again ended in: Check again, then Shut off", async () => {
  const r = settling();
  await r.settle("check", status("refused", [], { act: "check", refusal: "off" }));
  const shut = r.runner.press("shut-off");
  assert.equal(r.runner.presses.has("check"), false);
  assert.deepEqual([...r.runner.presses.values()], [shut]);
  r.runner.close();
});

test("Revoke on another row ends what the first Revoke and the other acts ended in", async () => {
  const r = settling();
  await r.settle("check", status("done", [], { act: "check", passed: true }));
  await r.settle("revoke", status("done", [], { act: "revoke", outcome: "unknown" }), { grant: "a" });
  // Revoke on a's row was a press of something else for Check again's outcome.
  assert.deepEqual([...r.runner.presses.keys()], ["revoke"]);
  const second = r.runner.press("revoke", { grant: "b" });
  assert.deepEqual([...r.runner.presses.values()], [second]);
  assert.equal(second.grant, "b");
  r.runner.close();
});

test("a press that still runs stays when another act is pressed; one refused before it starts clears nothing",
     async () => {
  const r = rig((path) => (path.startsWith("api/status") ? status("running", [step("revoke", "running")])
    : { status: 202, data: {} }));
  const shut = r.runner.press("shut-off");
  await r.flush();
  assert.equal(shut.state, "running");
  const check = r.runner.press("check");
  assert.equal(r.runner.presses.get("shut-off"), shut, "a running act's report stays");
  assert.equal(r.runner.presses.get("check"), check);
  // A second Shut off while one runs is refused before it starts, and clears nothing.
  assert.equal(r.runner.press("shut-off"), null);
  assert.equal(r.runner.presses.get("check"), check);
  r.runner.close();
});

test("a refused press, a 422, is settled: the next press of another act ends it", async () => {
  const r = rig((path) => (path === "api/revoke" ? { status: 422, data: { refused: "Another home." } }
    : { status: 202, data: {} }));
  const revoke = r.runner.press("revoke", { grant: "a" });
  await r.flush();
  assert.equal(revoke.state, "refused");
  r.runner.press("check");
  assert.equal(r.runner.presses.has("revoke"), false);
  r.runner.close();
});

test("Check again's refusals, a pass, and each failed step in words", () => {
  assert.deepEqual(checkOutcome({ ...ended("check", "running"), state: "sending" }),
                   { state: "running", text: CHECKING, fixes: [] });
  assert.deepEqual(Object.entries(CHECK_REFUSALS), [
    ["off", "The connector is off."],
    ["no-answer", "The connector's server isn't running."],
    ["unknown", "The connector's server didn't answer in time."],
    ["no-address", "The connector's server has no public address to check."],
  ]);
  for (const [refusal, words] of Object.entries(CHECK_REFUSALS)) {
    assert.equal(checkOutcome(ended("check", "refused", { refusal })).text, words);
  }
  assert.deepEqual(checkOutcome(ended("check", "done", { outcome: "passed", passed: true })),
                   { state: "done", text: CHECK_PASSED, fixes: [] });
  const failed = (parts) => checkOutcome(ended("check", "done", { outcome: "failed", passed: false, ...parts }));
  assert.equal(failed({ failed: "register" }).text, "The check failed: the connector's server didn't take the check.");
  assert.equal(failed({ failed: "reach" }).text, "The check failed: the address didn't reach this connector.");
  assert.equal(failed({ failed: "unsigned", unsigned_status: 200 }).text,
               "The check failed: a call without a sign-in was answered, not refused.");
  assert.equal(failed({ failed: "unsigned", unsigned_status: 500 }).text,
               "The check failed: a call without a sign-in got status 500, not the refusal an app needs.");
  assert.equal(failed({ failed: "unsigned", unsigned_status: null }).text,
               "The check failed: a call without a sign-in didn't connect.");
  assert.deepEqual(failed({ failed: "reach" }).fixes, []);
  assert.equal(unsignedWords(204), "a call without a sign-in was answered, not refused");
});
