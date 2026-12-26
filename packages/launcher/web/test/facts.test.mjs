import assert from "node:assert/strict";
import test from "node:test";

import { agentsAddress, ALL_ADDRESS, parseAgentsAddress, worksInProject } from "../src/agents-address.ts";
import { parseAgents } from "../src/agents-model.ts";
import {
  ACTIVITY, agentLine, AGENTS_HERE, agentsHereSection, agentsOf, ALL_AGENTS, claimOf, clip, epochOf, factsReport,
  lastClause, LINES_MAX, nameLine, nameUp, NO_AGENTS_HERE, NO_PRESET, ORDER, parseGiven, presetClause, runningWhere,
  sessionLine, sessionsSection, staysLine, TEXT_MAX_CHARS, upOnly, VERSION,
} from "../src/facts-model.ts";
import { parseLast } from "../src/fill-model.ts";
import { parseName } from "../src/name-model.ts";
import { parsePresets } from "../src/panel.ts";
import { parseRunning } from "../src/running-model.ts";

import { timesFor } from "../../../ui/web/src/times.ts";

const TIMES = timesFor({ zone: "UTC", clock: "24-hour" });
const NOW = Date.parse("2026-11-19T20:00:00Z") / 1000;
const WHEN = { times: TIMES, now: NOW };
/** A time of day as the shared `clock` writes it, for a session's `last active`. */
const hhmm = (iso) => TIMES.clock(iso);
const local = (h, m, dayOff = 0) => new Date(Date.UTC(2026, 10, 19 + dayOff, h, m)).toISOString();

const SID = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f";
const ROLLOUT = "019a2b3c-4d5e-7f60-8192-a3b4c5d6e7f8";
const GIVEN = [
  { key: "atlas-api", root: "/home/me/code/atlas-api", lead: "builder-1", associated: ["planner", "reviewer"] },
  { key: "kestrel-web", root: "/home/me/code/kestrel-web", lead: "builder-2", associated: ["reviewer"] },
];

/** One entry as `/api/running` sends it, in `project`. */
const entry = (request, project, more = {}) => ({
  request_id: request, harness: "claude", session_id: `${request}-sid`, name: `${request}-name`, identity: null,
  where: { target: "slot", slot: "3", project_key: project, folder: project ?? "loose" },
  started_at: local(18, 0), cache: null, waits: null, covered: false,
  activity: { at: local(18, 52), by: "agent", text: null }, ...more,
});
const running = (sessions, state = "up") =>
  parseRunning({ state, detail: state === "up" ? null : "x", count: sessions.length, sessions });

const preset = (name, project, values = [], harness = "claude") => ({
  kind: "project", name, harness, values: [{ name: "project", value: project, items: null },
                                           ...values.map(([key, value]) => ({ name: key, value, items: null }))],
});
const KESTREL = preset("kestrel-web", "kestrel-web", [["model", "sonnet"], ["effort", "medium"], ["target", "terminal"]]);
const presets = (list, state = "up") =>
  parsePresets({ state, detail: state === "up" ? null : "x", presets: list, problems: [] });

const last = (at, state = "up") =>
  parseLast({ state, detail: state === "up" ? null : "x", at, harness: at === null ? null : "claude", values: [] });
const named = (data) => parseName({ state: "up", detail: null, template: "<project>-<model>-<date>", refused: null,
                                    save: null, ...data }, "the launcher's page server answered 500");
const OWN = named({ name: "kestrel-web-sonnet-Nov-19 20:00", from: "project", project: "kestrel-web" });
const GLOBAL = named({ name: "kestrel-web-opus-Nov-19 20:00", from: "global", project: null });

const agent = (name, more = {}) => ({
  name, settings: "seat", sources: ["seat"], seat: name, seats: [name], presets: [], project_key: null, cwd: null,
  works: null, folder_missing: false, harness: "claude", running: 0, open: null, session: null, last_started: null,
  last_request: null, ...more,
});
const agents = (list, state = "up", more = 0) =>
  parseAgents({ state, detail: state === "up" ? null : "x", agents: list, total: list.length + more, more,
                projects: true, unread: null });

/** Every read good: two running in kestrel-web (one the lead's in slot 4), one in atlas-api. */
const reads = (over = {}) => ({
  running: running([
    entry("r1", "kestrel-web", { identity: "builder-2", where: { target: "slot", slot: "4", project_key: "kestrel-web",
                                                                 folder: "kestrel-web" } }),
    entry("r2", "kestrel-web", { where: { target: "headless", slot: null, project_key: "kestrel-web",
                                          folder: "kestrel-web" }, activity: null }),
    entry("r3", "atlas-api", { activity: { at: local(19, 9), by: "you", text: null } }),
    entry("r4", null),
  ]),
  presets: presets([KESTREL]), last: last(local(18, 45)), name: OWN,
  agents: agents([
    agent("builder-2", { project_key: "kestrel-web", works: "project", running: 1, open: "r1",
                         session: "claude/r1-sid", last_started: local(18, 0) }),
    agent("reviewer", { project_key: "kestrel-web", works: "project", last_started: local(17, 0) }),
    agent("builder-1", { project_key: "atlas-api", works: "project", running: 1, open: "r3",
                         session: "claude/r3-sid", last_started: local(19, 0) }),
  ]), ...over,
});
const report = (over = {}, open = "kestrel-web") => factsReport(reads(over), GIVEN, open, WHEN);
const kestrel = (over = {}, open = "kestrel-web") => report(over, open).projects["kestrel-web"];
const texts = (line) => line.parts.map((part) => part.text);
const section = (facts, label) => facts.sections?.find((found) => found.label === label);

// -- the report's frame ---------------------------------------------------------------------

test("a good read reports version 1, order 10, activity window, and only given projects with a launch", () => {
  const found = report({}, null);
  assert.equal(found.version, VERSION);
  assert.equal(found.order, ORDER);
  assert.equal(found.order, 10);
  assert.equal(found.activity, ACTIVITY);
  assert.equal(found.activity, "window");
  assert.deepEqual(Object.keys(found.projects).sort(), ["atlas-api", "kestrel-web"]);
  assert.equal(found.gathers, undefined);
});

test("closed, a project gets its newest activity as `at` and one counted part claiming its running launches", () => {
  const found = report({}, null);
  assert.deepEqual(found.projects["kestrel-web"], {
    at: Date.parse(local(18, 52)) / 1000,
    parts: [{ text: "", count: { one: "running", many: "running" }, claims: ["claude/r1-sid", "claude/r2-sid"] }],
  });
  assert.equal(found.projects["atlas-api"].at, Date.parse(local(19, 9)) / 1000);
});

test("a project whose running launches have no time that parses gets no `at`, and still its count", () => {
  const list = [entry("a", "atlas-api", { activity: { at: "not a time", by: null, text: null } }),
                entry("b", "atlas-api", { activity: null })];
  const found = factsReport(reads({ running: running(list) }), GIVEN, null, WHEN).projects["atlas-api"];
  assert.equal(found.at, undefined);
  assert.equal(found.parts[0].claims.length, 2);
});

test("nothing running and nothing opened is still a report: launcher can say nothing runs", () => {
  const found = factsReport(reads({ running: running([]) }), GIVEN, null, WHEN);
  assert.deepEqual(found, { version: 1, order: 10, activity: "window", projects: {} });
});

// -- claims ---------------------------------------------------------------------------------

test("a claim names the session as `<harness>/<session id>` for each harness", () => {
  assert.equal(claimOf(entry("a", "x", { harness: "claude", session_id: SID })), `claude/${SID}`);
  assert.equal(claimOf(entry("a", "x", { harness: "codex", session_id: ROLLOUT })), `codex/${ROLLOUT}`);
});

test("a launch with no session id yet claims itself by its request", () => {
  assert.equal(claimOf(entry("req-1", "x", { session_id: null })), "request/req-1");
  assert.equal(claimOf(entry("req-2", "x", { session_id: "" })), "request/req-2");
  assert.equal(claimOf(entry("req-3", "x", { harness: "" })), "request/req-3");
});

// -- times ----------------------------------------------------------------------------------

test("a time that doesn't parse is absent", () => {
  assert.equal(epochOf("2026-11-19T18:52:00Z"), Date.parse("2026-11-19T18:52:00Z") / 1000);
  for (const bad of [null, "", "yesterday", "2026-13-45T99:99:99Z"]) assert.equal(epochOf(bad), null, bad);
  const line = sessionLine(entry("a", "x", { activity: { at: "garbage", by: null, text: null } }), TIMES);
  assert.deepEqual(texts(line), ["a-name", "slot 3"]);
});

test("the last launch's clause says today's time, else the day and the time; none for no launch or a bad time", () => {
  assert.equal(lastClause(last(local(18, 45)), WHEN), "last launched today 18:45");
  assert.equal(lastClause(last(local(9, 5, -1)), WHEN), "last launched Nov 18 09:05");
  assert.equal(lastClause(last(null), WHEN), null);
  assert.equal(lastClause(last("not a time"), WHEN), null);
});

// -- where a launch runs ------------------------------------------------------------------------

test("where a running launch runs, in `agents`", () => {
  const where = (target, slot) => runningWhere({ target, slot, project_key: null, folder: "" });
  assert.equal(where("slot", "4"), "in slot 4");
  assert.equal(where("terminal", null), "in your terminal");
  assert.equal(where("headless", null), "headless");
  assert.equal(where("slot", null), null);
  assert.equal(where("tmux", null), null);
});

test("a running line says how it runs as its Home row does: `slot 3`, `slot`, `headless`, `terminal`", () => {
  const line = (target, slot) => texts(sessionLine(entry("a", "x", { where: { target, slot, project_key: "x", folder: "x" },
                                                                     activity: null }), TIMES));
  assert.deepEqual(line("slot", "3"), ["a-name", "slot 3"]);
  assert.deepEqual(line("slot", null), ["a-name", "slot"]);
  assert.deepEqual(line("headless", null), ["a-name", "headless"]);
  assert.deepEqual(line("terminal", null), ["a-name", "terminal"]);
});

// -- the Launch row ---------------------------------------------------------------------------

test("the Launch row: the project's presets by name, the last launch, and the project's own template", () => {
  const launch = section(kestrel(), "Launch");
  assert.deepEqual(launch.lines.map(texts), [
    ["preset kestrel-web", "last launched today 18:45"],
    ["names sessions like kestrel-web-sonnet-Nov-19 20:00, its own template"],
  ]);
  assert.equal(launch.link, undefined);
});

test("a project's presets are named in the Project palette's order: by name, case folded", () => {
  const review = preset("Kestrel-review", "kestrel-web");
  const alpha = preset("alpha", "kestrel-web", [["model", "haiku"]]);
  assert.equal(presetClause(presets([review, KESTREL, alpha]), "kestrel-web"),
               "presets alpha, Kestrel-review, kestrel-web");
});

test("a project with no project preset of its own says `no preset`; none is named as what a launch applies", () => {
  assert.equal(presetClause(presets([]), "kestrel-web"), NO_PRESET);
  assert.equal(NO_PRESET, "no preset");
  // Another project's preset, a seat whose home is the project and a folder preset are not its.
  const other = preset("atlas", "atlas-api");
  const seat = { kind: "seat", name: "reviewer", harness: "claude", values: [{ name: "home", value: "kestrel-web", items: null }] };
  const folder = { kind: "project", name: "loose", harness: null, values: [{ name: "cwd", value: "/srv/work", items: null }] };
  assert.equal(presetClause(presets([other, seat, folder]), "kestrel-web"), NO_PRESET);
  assert.equal(presetClause(presets([other, seat, KESTREL]), "kestrel-web"), "preset kestrel-web");
});

test("a long list of presets is clipped to the text limit", () => {
  const many = Array.from({ length: 40 }, (_, at) => preset(`kestrel-preset-${String(at).padStart(2, "0")}`, "kestrel-web"));
  const clause = presetClause(presets(many), "kestrel-web");
  assert.ok(clause.startsWith("presets kestrel-preset-00, kestrel-preset-01"));
  assert.equal(clause, clip(clause));
  assert.ok(clause.length <= TEXT_MAX_CHARS);
});

test("the name line: its own template with the name, else the template for every project", () => {
  assert.equal(nameLine(OWN), "names sessions like kestrel-web-sonnet-Nov-19 20:00, its own template");
  assert.equal(nameLine(GLOBAL), "names sessions with the template for every project");
  assert.equal(nameLine(named({ name: null, from: "project", project: "kestrel-web" })), null);
  assert.equal(nameLine(named({ name: "x".repeat(300), from: "project" })).length, TEXT_MAX_CHARS);
});

// -- the Sessions row, agents and stays ---------------------------------------------------------

test("the Sessions row: a line per running launch, newest first, each claiming its session, no link", () => {
  const rows = section(kestrel(), "Sessions");
  assert.deepEqual(rows.lines.map(texts), [
    ["r1-name", "slot 4", `last active ${hhmm(local(18, 52))}`],
    ["r2-name", "headless"],
  ]);
  assert.deepEqual(rows.lines.map((line) => line.claims), [["claude/r1-sid"], ["claude/r2-sid"]]);
  assert.equal(rows.link, undefined);
});

test("past six running launches the last line says how many more and claims them", () => {
  const list = Array.from({ length: 9 }, (_, n) => parseRunning({ state: "up", detail: null, count: 1,
                                                                    sessions: [entry(`s${n}`, "x")] }).sessions[0]);
  const rows = sessionsSection(list, TIMES);
  assert.equal(rows.lines.length, LINES_MAX);
  assert.deepEqual(texts(rows.lines[5]), ["4 more"]);
  assert.deepEqual(rows.lines[5].claims, ["claude/s5-sid", "claude/s6-sid", "claude/s7-sid", "claude/s8-sid"]);
  assert.equal(sessionsSection([], TIMES), null);
});

test("a running line says it runs, and its last-active part holds only while idle; the more line says neither", () => {
  const rows = section(kestrel(), "Sessions");
  assert.deepEqual(rows.lines.map((line) => line.runs), [true, true]);
  assert.deepEqual(rows.lines[0].parts.map((part) => part.idle_only), [undefined, undefined, true]);
  assert.deepEqual(rows.lines[1].parts.map((part) => part.idle_only), [undefined, undefined]);
  const list = Array.from({ length: 9 }, (_, n) => parseRunning({ state: "up", detail: null, count: 1,
                                                                    sessions: [entry(`s${n}`, "x")] }).sessions[0]);
  const more = sessionsSection(list, TIMES).lines[5];
  assert.equal(more.runs, undefined);
  assert.deepEqual(more.parts.map((part) => part.idle_only), [undefined]);
  const bare = sessionLine(entry("a", "x", { activity: null }), TIMES);
  assert.equal(bare.runs, true);
  assert.ok(bare.parts.every((part) => part.idle_only === undefined));
});

test("agents: a running launch under the lead's or an associated name runs now, where it runs; none else", () => {
  assert.deepEqual(kestrel().agents, { "builder-2": { runs: true, state: "running now", where: "in slot 4" } });
  const list = running([
    entry("new", "atlas-api", { identity: "planner", where: { target: "headless", slot: null, project_key: "atlas-api",
                                                              folder: "a" } }),
    entry("old", "atlas-api", { identity: "planner" }),
    entry("odd", "atlas-api", { identity: "builder-1", where: { target: "slot", slot: null, project_key: "atlas-api",
                                                                folder: "a" } }),
    entry("stranger", "atlas-api", { identity: "someone-else" }),
  ]).sessions;
  assert.deepEqual(agentsOf(list, GIVEN[0]), {
    planner: { runs: true, state: "running now", where: "headless" },
    "builder-1": { runs: true, state: "running now" },
  });
  assert.ok(Object.values(agentsOf(list, GIVEN[0])).every((say) => say.runs === true));
});

test("stays: the launches running there keep running", () => {
  assert.equal(staysLine(1), "the one running now keeps running");
  assert.equal(staysLine(3), "the 3 running now keep running");
  assert.deepEqual(kestrel().stays, ["the 2 running now keep running"]);
  assert.equal(kestrel({}, null).stays, undefined);
});

test("sections, agents and stays are the opened project's only", () => {
  const found = report();
  assert.equal(found.projects["atlas-api"].sections, undefined);
  assert.equal(found.projects["atlas-api"].agents, undefined);
  assert.deepEqual(found.projects["kestrel-web"].sections.map((row) => row.label), ["Agents here", "Launch", "Sessions"]);
});

test("an opened project with nothing running gets its Agents here and Launch rows and nothing of running", () => {
  const found = factsReport(reads({ running: running([]) }), GIVEN, "atlas-api", WHEN).projects["atlas-api"];
  assert.deepEqual(Object.keys(found), ["sections"]);
  assert.deepEqual(found.sections.map((row) => row.label), ["Agents here", "Launch"]);
});

// -- the Agents here row and project filter address --------------------------------------------

test("Agents here lists agents that work in the project in All agents' order with their state and filtered link", () => {
  const row = section(kestrel(), AGENTS_HERE);
  assert.deepEqual(row.lines.map(texts), [["builder-2", "running"], ["reviewer", "not running"]]);
  assert.deepEqual(row.link, { text: ALL_AGENTS, module: "ui", route: "#agents?project=kestrel-web" });
  // Lines carry no claims and no runs so they never collide with Sessions' turn join.
  for (const line of row.lines) {
    assert.equal(line.claims, undefined);
    assert.equal(line.runs, undefined);
  }
});

test("Agents here uses stateWord for folder missing, multiple running, running and not running", () => {
  const list = agents([
    agent("missing", { project_key: "kestrel-web", works: "project", folder_missing: true }),
    agent("two", { project_key: "kestrel-web", works: "project", running: 2, last_started: local(19, 0) }),
    agent("one", { project_key: "kestrel-web", works: "project", running: 1, last_started: local(18, 0) }),
    agent("idle", { project_key: "kestrel-web", works: "project", last_started: local(17, 0) }),
    agent("preset-twin", { project_key: "atlas-api", works: "project",
                           presets: [{ name: "kestrel-crew", project: "kestrel-web" }],
                           last_started: local(16, 0) }),
  ]);
  const row = agentsHereSection(list, "kestrel-web");
  assert.deepEqual(row.lines.map(texts), [
    ["two", "2 running"], ["one", "running"], ["idle", "not running"],
    ["preset-twin", "not running"], ["missing", "folder missing"],
  ]);
  assert.equal(agentLine(agent("a".repeat(250))).parts[0].text.length, TEXT_MAX_CHARS);
});

test("Agents here with more 0 keeps no agents work here without a link, and All agents when shown", () => {
  const empty = agentsHereSection(agents([agent("builder-1", { project_key: "atlas-api", works: "project" })],
                                         "up", 0), "kestrel-web");
  assert.deepEqual(empty, { label: AGENTS_HERE, lines: [{ parts: [{ text: NO_AGENTS_HERE }] }] });
  assert.equal(empty.link, undefined);

  const shown = agentsHereSection(agents([agent("builder-2", { project_key: "kestrel-web", works: "project" })],
                                         "up", 0), "kestrel-web");
  assert.deepEqual(shown.lines.map(texts), [["builder-2", "not running"]]);
  assert.deepEqual(shown.link, { text: ALL_AGENTS, module: "ui", route: "#agents?project=kestrel-web" });
});

test("Agents here with more above 0 and none in the project says no running or saved agents here and keeps its link",
     () => {
       const row = agentsHereSection(agents([agent("builder-1", { project_key: "atlas-api", works: "project" })],
                                            "up", 12), "kestrel-web");
       assert.deepEqual(row, {
         label: AGENTS_HERE,
         lines: [{ parts: [{ text: "no running or saved agents here" }] }],
         link: { text: ALL_AGENTS, module: "ui", route: "#agents?project=kestrel-web" },
       });
       const longKey = "p".repeat(TEXT_MAX_CHARS);
       const noLink = agentsHereSection(agents([], "up", 3), longKey);
       assert.deepEqual(noLink, {
         label: AGENTS_HERE,
         lines: [{ parts: [{ text: "no running or saved agents here" }] }],
       });
       assert.equal(noLink.link, undefined);
     });

test("Agents here with more above 0 and shown agents links as Older ones are in All agents with no count", () => {
  const list = agents([agent("builder-2", { project_key: "kestrel-web", works: "project", running: 1 }),
                       agent("reviewer", { project_key: "kestrel-web", works: "project" })], "up", 17);
  const row = agentsHereSection(list, "kestrel-web");
  assert.deepEqual(row.lines.map(texts), [["builder-2", "running"], ["reviewer", "not running"]]);
  assert.deepEqual(row.link, { text: "Older ones are in All agents", module: "ui",
                               route: "#agents?project=kestrel-web" });
  // Even past six shown agents, the row keeps six lines and the older-ones link carries no number from `more`.
  const eight = agents(Array.from({ length: 8 }, (_, n) => agent(`a${n}`, { project_key: "kestrel-web",
                                                                            works: "project",
                                                                            last_started: local(18, 50 - n) })),
                       "up", 42);
  const capped = agentsHereSection(eight, "kestrel-web");
  assert.equal(capped.lines.length, LINES_MAX);
  assert.deepEqual(capped.lines.map(texts)[5], ["3 more"]);
  assert.deepEqual(capped.link, { text: "Older ones are in All agents", module: "ui",
                                  route: "#agents?project=kestrel-web" });
  assert.ok(!capped.link.text.includes("42"));
});

test("Agents here keeps at most six lines: six as given, and past six the first five plus how many more", () => {
  const six = agents(Array.from({ length: 6 }, (_, n) => agent(`a${n}`, { project_key: "kestrel-web", works: "project",
                                                                          last_started: local(18, 50 - n) })));
  assert.equal(agentsHereSection(six, "kestrel-web").lines.length, LINES_MAX);
  assert.deepEqual(agentsHereSection(six, "kestrel-web").lines.map(texts)[5], ["a5", "not running"]);
  const eight = agents(Array.from({ length: 8 }, (_, n) => agent(`a${n}`, { project_key: "kestrel-web", works: "project",
                                                                            last_started: local(18, 50 - n) })));
  const capped = agentsHereSection(eight, "kestrel-web");
  assert.equal(capped.lines.length, LINES_MAX);
  assert.deepEqual(capped.lines.map(texts), [
    ["a0", "not running"], ["a1", "not running"], ["a2", "not running"],
    ["a3", "not running"], ["a4", "not running"], ["3 more"],
  ]);
  assert.deepEqual(capped.link, { text: ALL_AGENTS, module: "ui", route: "#agents?project=kestrel-web" });
});

test("All agents' address carries odd project keys whole and an unknown project matches no agent", () => {
  assert.equal(agentsAddress(), ALL_ADDRESS);
  assert.equal(agentsAddress(null), ALL_ADDRESS);
  assert.deepEqual(parseAgentsAddress("#agents"), { project: null });
  assert.equal(parseAgentsAddress("#launches"), null);
  assert.equal(parseAgentsAddress(""), null);
  for (const key of ["Beta_1.2", "delta.web", "a+b&c=d"]) {
    const hash = agentsAddress(key);
    assert.deepEqual(parseAgentsAddress(hash), { project: key }, key);
    const hit = agent("one", { project_key: key, works: "project" });
    const other = agent("two", { project_key: "other", works: "project" });
    assert.equal(worksInProject(hit, key), true, key);
    assert.equal(worksInProject(hit, key.toLowerCase()), true, key);
    assert.equal(worksInProject(other, key), false, key);
    assert.equal(worksInProject(hit, "no-such-project"), false, key);
  }
  assert.deepEqual(parseAgentsAddress("#agents?project=no-such-project"), { project: "no-such-project" });
  assert.equal(worksInProject(agent("one", { project_key: "kestrel-web" }), ""), false);
});

// -- each route failing in turn ----------------------------------------------------------------

test("`/api/running` failing drops `at`, the count, agents, the Sessions lines, stays and activity", () => {
  const found = report({ running: null });
  assert.equal(found.activity, undefined);
  assert.deepEqual(Object.keys(found.projects), ["kestrel-web"]);
  const facts = found.projects["kestrel-web"];
  assert.deepEqual(Object.keys(facts), ["sections"]);
  assert.deepEqual(facts.sections.map((row) => row.label), ["Agents here", "Launch"]);
  assert.equal(section(facts, "Launch").lines.length, 2);
});

test("`/api/agents` failing drops Agents here, and only it", () => {
  const facts = kestrel({ agents: null });
  assert.equal(section(facts, AGENTS_HERE), undefined);
  assert.deepEqual(facts.sections.map((row) => row.label), ["Launch", "Sessions"]);
  assert.deepEqual(facts.agents, kestrel().agents);
});

test("`/api/running` failing with nothing opened reports null", () => {
  assert.equal(report({ running: null }, null), null);
});

test("`/api/presets` failing drops the preset clause, and only it", () => {
  const facts = kestrel({ presets: null });
  assert.deepEqual(section(facts, "Launch").lines.map(texts), [
    ["last launched today 18:45"], ["names sessions like kestrel-web-sonnet-Nov-19 20:00, its own template"]]);
  assert.deepEqual(facts, { ...kestrel(), sections: facts.sections });
  assert.deepEqual(section(facts, "Sessions"), section(kestrel(), "Sessions"));
});

test("`/api/last` failing drops the last-launch clause, and only it", () => {
  assert.deepEqual(section(kestrel({ last: null }), "Launch").lines.map(texts), [
    ["preset kestrel-web"],
    ["names sessions like kestrel-web-sonnet-Nov-19 20:00, its own template"]]);
  assert.deepEqual(section(kestrel({ last: null }), "Sessions"), section(kestrel(), "Sessions"));
});

test("`/api/name` failing drops the Launch row's second line, and only it", () => {
  assert.deepEqual(section(kestrel({ name: null }), "Launch").lines.map(texts), [
    ["preset kestrel-web", "last launched today 18:45"]]);
  assert.deepEqual(kestrel({ name: null }).agents, kestrel().agents);
});

test("the Launch row is absent with neither of its lines", () => {
  const facts = kestrel({ presets: null, last: null, name: null });
  assert.deepEqual(facts.sections.map((row) => row.label), ["Agents here", "Sessions"]);
  const nothing = factsReport(reads({ running: running([]), presets: null, last: null, name: null, agents: null }),
                              GIVEN, "kestrel-web", WHEN);
  assert.deepEqual(nothing.projects, { "kestrel-web": {} });
});

test("every route failing reports null", () => {
  assert.equal(report({ running: null, presets: null, last: null, name: null, agents: null }), null);
});

// -- the module's judgment ----------------------------------------------------------------------

test("an answer whose `state` isn't `up` counts as a failed read", () => {
  assert.equal(upOnly(running([], "error")), null);
  assert.equal(upOnly(presets([], "error")), null);
  assert.equal(upOnly(last(null, "error")), null);
  assert.ok(upOnly(running([])) !== null);
  assert.equal(nameUp(parseName({ state: "error", detail: "x" }, "500")), null);
  assert.equal(nameUp(parseName(null, "the launcher's page server answered 500")), null);
  assert.equal(nameUp(OWN), OWN);
});

test("a launch outside every given project, or in none, counts nowhere", () => {
  const found = factsReport(reads({ running: running([entry("a", "elsewhere"), entry("b", null)]) }), GIVEN, null, WHEN);
  assert.deepEqual(found.projects, {});
});

test("an opened key the page didn't give is not reported", () => {
  const found = report({}, "not-given");
  assert.deepEqual(Object.keys(found.projects).sort(), ["atlas-api", "kestrel-web"]);
  assert.equal(found.projects["kestrel-web"].sections, undefined);
});

// -- the given projects ------------------------------------------------------------------------

test("the `projects` attribute: projects that aren't one are left out, and a value that isn't a list gives none", () => {
  assert.deepEqual(parseGiven(JSON.stringify([...GIVEN, { key: 3 }, "x", { key: "k", root: "/r", lead: 7 }])),
                   [...GIVEN, { key: "k", root: "/r", lead: null, associated: [] }]);
  assert.deepEqual(parseGiven("{"), []);
  assert.deepEqual(parseGiven(null), []);
  assert.deepEqual(parseGiven("{}"), []);
});

test("text is cut to the contract's longest", () => {
  assert.equal(clip("short"), "short");
  const cut = clip("é".repeat(250));
  assert.equal(Array.from(cut).length, TEXT_MAX_CHARS);
  assert.ok(cut.endsWith("…"));
  const line = sessionLine(entry("a", "x", { name: "n".repeat(260), activity: null }), TIMES);
  assert.equal(line.parts[0].text.length, TEXT_MAX_CHARS);
});
