import assert from "node:assert/strict";
import test from "node:test";

import {
  byModule, closedLine, identities, offered, onComms, OWN_NAME, parseRoster, parseRosterNames, ROSTER_UNREADABLE,
} from "../src/offers.ts";
import { Reader } from "../src/frame.ts";
import { parseSignins } from "../src/signins.ts";
import { parseCalls } from "../src/today.ts";
import { parseDoor } from "../src/words.ts";

const TOOLS = [
  { name: "agents", provider: "comms", title: "List agents" },
  { name: "send", provider: "comms", title: null },
  { name: "facilitate", provider: "connector", title: "Facilitate mode" },
  { name: "notes_read", provider: "notes", title: "Read a note" },
];

function door(parts = {}) {
  return parseDoor({
    state: "up", detail: null, today: "2026-11-10", elsewhere: null, switch: true, server: "answers",
    served: "https://door.example.net", address: "https://door.example.net", source: "tunnel", edge: "tailscale",
    port: 443, reached_ports: [443], local_port: 8411, tunnel: "entry", tunnel_state: "on", last_use: null,
    last_check: null, tools: TOOLS, withheld: [], gates: ["terminal"], faults: [], ...parts,
  });
}

function grant(parts) {
  return { id: "g", label: null, app: "claude", client_name: "Claude", kind: "sign-in", identity: null, made: 1,
           used: null, stale: false, facilitate: false, state: "live", revoked: null, revoked_by: null, ...parts };
}
const signins = (live, ended = []) => parseSignins({ state: "up", detail: null, today: "2026-11-10", live, ended });
const calls = (rows) => parseCalls({ state: "up", detail: null, today: "2026-11-10", day: "2026-11-10",
                                     earlier: [], calls: rows.map((row) => ({
                                       at: 1, grant: "g", tool: "send", provider: "comms", ending: "ok", sent: "yes",
                                       fields: {}, ...row })) });

test("Offers shows while the server answers and serves a tool", () => {
  assert.equal(offered(door()), true);
  assert.equal(offered(door({ server: "nobody" })), false);
  assert.equal(offered(door({ server: "unknown" })), false);
  assert.equal(offered(door({ tools: [] })), false);
  assert.equal(offered(door({ tools: null })), false);
  assert.equal(offered(door({ elsewhere: "This page reads another Moxi home." })), false);
  assert.equal(offered(null), false);
});

test("closed, the count of tools and modules; opened, a heading per module with its tools", () => {
  assert.equal(closedLine(door()), "4 tools from 3 modules");
  assert.equal(closedLine(door({ tools: [TOOLS[0]] })), "1 tool from 1 module");
  assert.deepEqual(byModule(door().tools), [
    { module: "comms", tools: [{ name: "agents", title: "List agents" }, { name: "send", title: null }] },
    { module: "connector", tools: [{ name: "facilitate", title: "Facilitate mode" }] },
    { module: "notes", tools: [{ name: "notes_read", title: "Read a note" }] },
  ]);
});

test("the names the sign-ins act as: their own, and a call's for one that names none", () => {
  const live = signins([grant({ id: "g1", identity: "muse-app", kind: "key" }), grant({ id: "g2" }),
                        grant({ id: "g3" })]);
  const today = calls([{ grant: "g2", fields: { identity: "claude-app" } }, { grant: "g1", fields: { identity: "x" } },
                       { grant: "gone", fields: { identity: "old-app" } }]);
  assert.deepEqual(identities(live, [today, null]), ["claude-app", "muse-app"]);
  assert.deepEqual(identities(live, []), ["muse-app"]);
  assert.deepEqual(identities(null, [today]), []);
  // An ended sign-in's identity isn't one the connector sends under now.
  assert.deepEqual(identities(signins([], [grant({ id: "g9", identity: "old", state: "revoked" })]), []), []);
});

test("with comms, each name its roster lists, opening that agent; the rest are left out", () => {
  const roster = parseRosterNames({ state: "up", detail: null, rows: [{ qualified: "claude-app", name: "claude-app" },
                                                                        { qualified: "bob@proj" }, { name: 3 }] });
  assert.deepEqual([...roster], ["claude-app", "bob@proj"]);
  assert.deepEqual(onComms(["claude-app", "muse-app"], roster),
                   [{ name: "claude-app", text: "claude-app on Comms", route: "agent/claude-app" }]);
  assert.equal(parseRosterNames({ state: "error", detail: "x", rows: [] }), null);
  assert.equal(parseRosterNames(null), null);
  assert.equal(OWN_NAME, "Messages go out under a name of the connector's own, never yours.");
  assert.ok(ROSTER_UNREADABLE.includes("can't be read"));
});

test("a roster comms answers offline can't be read, so its line is drawn and no name is", async () => {
  const offline = { state: "offline", detail: "comms' daemon isn't running", rows: [] };
  assert.equal(parseRoster(offline), null);
  assert.equal(parseRoster({ state: "error", detail: "x", rows: [] }), null);
  assert.deepEqual([...parseRoster({ state: "up", detail: null, rows: [{ qualified: "claude-app" }] }).names],
                   ["claude-app"]);
  const reader = new Reader(async () => ({ status: 200, data: offline }), parseRoster, () => {});
  await reader.refresh();
  // The page draws ROSTER_UNREADABLE for a roster read with an error, and no `on Comms` name.
  assert.notEqual(reader.error, null);
  assert.equal(reader.value, null);
  const { readFileSync } = await import("node:fs");
  const page = readFileSync(new URL("../src/page.ts", import.meta.url), "utf8");
  assert.match(page, /new Reader\(\(\) => api\(COMMS, "api\/roster"\), parseRoster,/);
  assert.match(page, /this\.#roster\?\.error != null \? html`<p class="dim" data-line="roster">\$\{ROSTER_UNREADABLE\}/);
  assert.doesNotMatch(page, /function parseRoster/);
});

test("without comms nothing says a word about Comms", async () => {
  const { readFileSync } = await import("node:fs");
  const page = readFileSync(new URL("../src/page.ts", import.meta.url), "utf8");
  // The roster is read, and the comms lines drawn, only while comms is installed.
  assert.match(page, /if \(installed\(COMMS\)\) this\.#roster = new Reader/);
  assert.match(page, /this\.#roster !== null \? this\.#comms\(\) : nothing/);
  const words = [closedLine(door()), ...byModule(door({ tools: [TOOLS[3]] }).tools).map((one) => one.module)];
  assert.ok(words.every((one) => !one.includes("Comms")));
});
