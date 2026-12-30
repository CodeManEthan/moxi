import assert from "node:assert/strict";
import test from "node:test";

import { timesFor } from "../../../ui/web/src/times.ts";

import {
  CODE_HERE, doorLines, mcpAddress, NO_CODE_HERE, NOT_CHECKED_YET, parseDoor, PASTE_THIS, SET_ADDRESS_BY_HAND,
  stateMark, TURN_ON_FIRST, turnOnSteps,
} from "../src/words.ts";

const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const at = (text) => Date.parse(`${text}Z`) / 1000;
const NOW = at("2026-11-10T15:00:00");
const NEAR = { ...UTC, near: (when, options) => UTC.near(when, { ...options, now: NOW }) };

function door(parts = {}) {
  return parseDoor({
    state: "up", detail: null, today: "2026-11-10", elsewhere: null, switch: true, server: "answers",
    served: "https://door.example.net", address: "https://door.example.net", source: "tunnel", edge: "tailscale",
    port: 443, reached_ports: [443], local_port: 8411, tunnel: "entry", tunnel_state: "on", last_use: null,
    last_check: { at: at("2026-11-10T09:12:00"), passed: true },
    tools: [{ name: "agents", provider: "comms", title: null }, { name: "send", provider: "comms", title: null },
            { name: "notes_read", provider: "notes", title: "Read a note" }],
    withheld: [], gates: ["terminal"], faults: [], ...parts,
  });
}

test("the steps to turn it on, in order, with tunnel and without", () => {
  assert.equal(TURN_ON_FIRST, "Turning it on is done at your terminal. Read the security notes first: anyone on "
    + "the internet can then call the connector's address.");
  assert.deepEqual(turnOnSteps(true), [
    { command: "moxi connector enable", text: null },
    { command: "moxi tunnel add connector/mcp", text: null },
    { command: "moxi connector check", text: null },
  ]);
  assert.deepEqual(turnOnSteps(false)[1], { command: null, text: "Set its address in Settings › connector" });
  assert.equal(SET_ADDRESS_BY_HAND, "Set its address in Settings › connector");
});

test("the Door opened, one line each", () => {
  const lines = doorLines(door(), NEAR, { services: true });
  assert.deepEqual(lines.map((one) => [one.label, one.value]), [
    ["Switch", "on"],
    ["Server", "running"],
    ["Address", "https://door.example.net/mcp"],
    ["Port", "443"],
    ["Checked", "09:12, passed"],
    ["Tools", "3, from comms, notes"],
    ["Codes", CODE_HERE],
    ["Settings", "Settings › connector"],
  ]);
  const address = lines.find((one) => one.key === "address");
  assert.deepEqual([address.copy, address.note], ["https://door.example.net/mcp", PASTE_THIS]);
  assert.equal(PASTE_THIS, "this is what you paste into the app");
  assert.equal(lines.find((one) => one.key === "server").link, "services");
  assert.equal(doorLines(door(), NEAR, { services: false }).find((one) => one.key === "server").link, null);
});

test("the opened Door's lines each only with their fact", () => {
  const off = doorLines(door({ switch: false, server: "nobody", served: null, address: null, port: null,
                               last_check: null, tools: null, withheld: null, gates: null }), NEAR,
                        { services: false });
  assert.deepEqual(off.map((one) => [one.label, one.value]), [
    ["Switch", "off"], ["Server", "not running"], ["Checked", NOT_CHECKED_YET], ["Settings", "Settings › connector"],
  ]);
  const older = doorLines(door({ last_check: undefined }), NEAR, { services: false });
  assert.equal(older.some((one) => one.key === "checked"), false);
  const unknown = doorLines(door({ server: "unknown", tools: null, gates: null }), NEAR, { services: false });
  assert.equal(unknown.find((one) => one.key === "server").value, "didn't answer in time");
  const failed = doorLines(door({ last_check: { at: at("2026-11-09T21:34:00"), passed: false } }), NEAR,
                           { services: false });
  assert.equal(failed.find((one) => one.key === "checked").value, "yesterday 21:34, failed");
  assert.deepEqual(doorLines(door({ elsewhere: "x" }), NEAR, { services: true }), []);
});

test("tools withheld, codes, and a server with no tools", () => {
  const lines = doorLines(door({ tools: [], withheld: ["send", "notes_read"], gates: [] }), NEAR, { services: false });
  assert.deepEqual(lines.find((one) => one.key === "tools").value, "0");
  const kept = lines.find((one) => one.key === "withheld");
  assert.deepEqual([kept.label, kept.value, kept.link], ["Kept from every app", "send, notes_read", "settings"]);
  assert.equal(lines.find((one) => one.key === "codes").value, NO_CODE_HERE);
  assert.equal(NO_CODE_HERE, "no sign-in code can be made on this machine");
});

test("the address an app is given ends in /mcp", () => {
  assert.equal(mcpAddress("https://door.example.net"), "https://door.example.net/mcp");
  assert.equal(mcpAddress("https://door.example.net/"), "https://door.example.net/mcp");
});

test("the state line's mark", () => {
  assert.equal(stateMark(door()), "running");
  assert.equal(stateMark(door({ switch: false, server: "nobody", served: null })), "off");
  assert.equal(stateMark(door({ switch: false, server: "unknown", served: null })), "waiting");
  assert.equal(stateMark(door({ faults: [{ kind: "port", one: "The address uses port 8443", two: "", fix: null }] })),
               "failed");
  assert.equal(stateMark(door({ elsewhere: "x" })), "off");
});
