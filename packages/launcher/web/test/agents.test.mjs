import assert from "node:assert/strict";
import test from "node:test";

import {
  actOf, allLabel, NAME_ONLY, editable, filtered, fitting, helpersOf, markOf, nameProblem, newAgentBody, ordered, parseAgents,
  placeWords, projectChoices, rowReport, stateWord, twinLines, whereWords,
} from "../src/agents-model.ts";

/** One agent as `/api/agents` sends it. */
function agent(name, fields = {}) {
  return {
    name, settings: "log", sources: ["log"], seat: null, seats: [], presets: [], project_key: null, cwd: null, works: null,
    folder_missing: false, harness: "claude", running: 0, open: null, session: null, last_started: null,
    last_request: null, ...fields,
  };
}

function answer(agents, fields = {}) {
  return { state: "up", detail: null, agents, total: agents.length, more: 0, projects: true, unread: null, ...fields };
}

test("a read that failed or is no answer parses to null, and a good one keeps every agent", () => {
  assert.equal(parseAgents({ state: "error", detail: "boom" }), null);
  assert.equal(parseAgents(null), null);
  const read = parseAgents(answer([agent("planner"), { name: "" }, agent("coder")], { total: 9, more: 7 }));
  assert.deepEqual(read.agents.map((one) => one.name), ["planner", "coder"]);
  assert.equal(read.total, 9);
  assert.equal(read.more, 7);
  assert.equal(read.unread, "");
});

test("running agents come first, newest start first, then the rest by last start, never started last", () => {
  const list = [
    agent("never"),
    agent("old", { last_started: "2026-12-01T10:00:00Z" }),
    agent("live-old", { running: 1, last_started: "2026-12-20T10:00:00Z" }),
    agent("new", { last_started: "2026-12-23T10:00:00Z" }),
    agent("live-new", { running: 2, last_started: "2026-12-24T10:00:00Z" }),
  ];
  assert.deepEqual(ordered(list).map((one) => one.name), ["live-new", "live-old", "new", "old", "never"]);
});

test("as many tiles fit as the row's width holds beside All agents and New agent", () => {
  // 176 px tiles, 8 px apart, beside 120 px of links: 680 px holds three.
  assert.equal(fitting(680, 176, 8, 120), 3);
  assert.equal(fitting(1120, 176, 8, 120), 5);
  assert.equal(fitting(200, 176, 8, 120), 0);
  assert.equal(fitting(0, 176, 8, 120), 0);
});

test("the link names every agent", () => {
  assert.equal(allLabel(14), "All 14 agents");
  assert.equal(allLabel(1), "All 1 agent");
});

test("a tile's state is its session's word while it runs, folder missing over everything", () => {
  const facts = { "claude/s1": { mark: "idle", words: "waiting on you" } };
  assert.equal(stateWord(agent("a"), facts), "not running");
  assert.equal(stateWord(agent("a", { running: 1, session: "claude/s9" }), facts), "running");
  assert.equal(stateWord(agent("a", { running: 1, session: "claude/s1" }), facts), "waiting on you");
  assert.equal(stateWord(agent("a", { running: 2, session: "claude/s1" }), facts), "2 running, newest waiting on you");
  assert.equal(stateWord(agent("a", { running: 1, folder_missing: true }), facts), "folder missing");
  assert.equal(markOf(agent("a", { running: 1, session: "claude/s1" }), facts), "idle");
  assert.equal(markOf(agent("a", { session: "claude/s1" }), facts), null);
});

test("a tile takes the words under its name first while it runs, with the waiting-on-you mark", () => {
  const facts = { "claude/s1": { mark: "working", words: "working" }, "@lead": { words: "waiting on you" } };
  assert.equal(stateWord(agent("lead", { running: 1, session: "claude/s1" }), facts), "waiting on you");
  assert.equal(markOf(agent("lead", { running: 1, session: "claude/s1" }), facts), "yours");
  assert.equal(stateWord(agent("lead", { running: 2, session: "claude/s1" }), facts), "2 running, newest waiting on you");
  // With no session of its own read, the words under its name still say it.
  assert.equal(stateWord(agent("lead", { running: 1, session: null }), facts), "waiting on you");
  // Not running, or its folder gone: those words say nothing.
  assert.equal(stateWord(agent("lead"), facts), "not running");
  assert.equal(markOf(agent("lead"), facts), null);
  assert.equal(stateWord(agent("lead", { running: 1, folder_missing: true }), facts), "folder missing");
  // Another name's words are not this one's.
  assert.equal(stateWord(agent("other", { running: 1, session: "claude/s1" }), facts), "working");
  assert.equal(markOf(agent("other", { running: 1, session: "claude/s1" }), facts), "working");
});

test("where it works reads as its own folder, its project, its folder's name or no set place", () => {
  assert.equal(placeWords(agent("a", { works: "own", project_key: "a" })), "own folder");
  assert.equal(placeWords(agent("a", { works: "project", project_key: "billing" })), "billing");
  assert.equal(placeWords(agent("a", { works: "folder", cwd: "/work/tools/" })), "tools");
  assert.equal(placeWords(agent("a")), "no set place");
});

test("a running agent opens its newest launch, a folder gone offers only Edit, the rest start on the name", () => {
  assert.deepEqual(actOf(agent("a b", { running: 1, open: "r-1" })), { kind: "open", hash: "#launch-r-1" });
  const seat = { seat: "planner", seats: ["planner"], settings: "seat", sources: ["seat"] };
  assert.deepEqual(actOf(agent("planner", { ...seat, folder_missing: true })), { kind: "edit", route: "box/name/planner" });
  assert.deepEqual(actOf(agent("planner", seat)), { kind: "start", route: "box/name/planner", title: null });
  // Start on a name that is no seat's says it fills only the box's comms name.
  assert.deepEqual(actOf(agent("a b")), { kind: "start", route: "box/name/a%20b", title: NAME_ONLY });
  assert.match(NAME_ONLY, /name only/);
  assert.equal(editable(agent("planner", { seat: "planner" })), true);
  assert.equal(editable(agent("planner")), false);
});

test("a row with a twin says where its settings come from and the project preset that also starts it", () => {
  assert.deepEqual(twinLines(agent("solo", { sources: ["seat"], settings: "seat", seat: "solo" })), []);
  const twin = agent("ui-lead", {
    settings: "seat", sources: ["seat", "preset", "log"], seat: "ui-lead",
    presets: [{ name: "ui", project: "moxi" }],
  });
  assert.deepEqual(twinLines(twin), ["settings from seat preset ui-lead", "also a project preset in moxi"]);
  const preset = agent("billing-lead", {
    settings: "preset", sources: ["preset", "log"], presets: [{ name: "billing", project: "billing" }],
  });
  assert.deepEqual(twinLines(preset), ["settings from project preset billing in billing"]);
});

test("a name several seats share is one row that names each other seat", () => {
  const twins = agent("planner", {
    settings: "seat", sources: ["seat"], seat: "planner-claude", seats: ["planner-claude", "planner-codex"],
  });
  assert.deepEqual(twinLines(twins), ["settings from seat preset planner-claude", "also the seat preset planner-codex"]);
  assert.deepEqual(filtered([twins, agent("other")], "all", "codex").map((one) => one.name), ["planner"]);
  assert.equal(nameProblem("planner-codex", [twins]), "planner already has a seat preset.");
  assert.equal(nameProblem("Planner-Claude", [twins]), "planner already has a seat preset.");
  assert.equal(parseAgents(answer([twins])).agents[0].seats.length, 2);
  assert.deepEqual(parseAgents(answer([{ name: "bare" }])).agents[0].seats, []);
});

test("a row that is no seat whose folder is gone has no act and says where its settings come from", () => {
  const project = agent("scribe", { settings: "agent", sources: ["agent"], project_key: "scribe", works: "own",
                                    folder_missing: true });
  const preset = agent("kestrel-lead", { settings: "preset", sources: ["preset"], folder_missing: true,
                                         presets: [{ name: "kestrel", project: null }] });
  for (const gone of [project, preset]) {
    assert.equal(actOf(gone), null);
    assert.equal(editable(gone), false);
  }
  assert.deepEqual(twinLines(project), ["settings from agent project scribe"]);
  assert.deepEqual(twinLines(preset), ["settings from project preset kestrel"]);
  // Running, it still opens its launch.
  assert.equal(actOf({ ...project, running: 1, open: "r-9" }).kind, "open");
});

test("All agents' filters and search keep the order given", () => {
  const list = [
    agent("alpha", { works: "own", project_key: "alpha", running: 1 }),
    agent("beta", { works: "project", project_key: "billing" }),
    agent("gamma", { works: "folder", cwd: "/work/Gamma" }),
    agent("Alpha"),
  ];
  assert.deepEqual(filtered(list, "all", "").map((one) => one.name), ["alpha", "beta", "gamma", "Alpha"]);
  assert.deepEqual(filtered(list, "running", "").map((one) => one.name), ["alpha"]);
  assert.deepEqual(filtered(list, "own", "").map((one) => one.name), ["alpha"]);
  assert.deepEqual(filtered(list, "project", "").map((one) => one.name), ["beta"]);
  assert.deepEqual(filtered(list, "all", "ALPHA").map((one) => one.name), ["alpha", "Alpha"]);
  assert.deepEqual(filtered(list, "all", "bill").map((one) => one.name), ["beta"]);
  assert.deepEqual(filtered(list, "all", "work gamma").map((one) => one.name), ["gamma"]);
});

test("the row reports nothing to Home unless a read or a source failed", () => {
  assert.equal(rowReport("pending", null), null);
  assert.equal(rowReport("up", parseAgents(answer([]))), null);
  assert.equal(rowReport("failed", null).unread, true);
  const partial = rowReport("up", parseAgents(answer([], { unread: "the presets file could not be read" })));
  assert.deepEqual(partial, { parts: [{ text: "the presets file could not be read" }], unread: true });
});

test("New agent offers the projects but agent and topic rows, and saves a seat under the name", () => {
  assert.equal(projectChoices({ state: "up", listed: null }), null);
  assert.deepEqual(projectChoices({ state: "up", listed: [
    { key: "notes", kind: "topic", root: "/n" }, { key: "zeta", kind: "project", root: "/z" },
    { key: "helper", kind: "agent", root: "/h" }, { key: "alpha", kind: "", root: "/a" },
  ] }), [{ key: "alpha", root: "/a" }, { key: "zeta", root: "/z" }]);
  assert.deepEqual(newAgentBody("scout", null), { kind: "seat", name: "scout", values: { identity: "scout" } });
  assert.deepEqual(newAgentBody("scout", "billing"),
                   { kind: "seat", name: "scout", values: { identity: "scout", project: "billing" } });
  assert.match(whereWords(null), /no folder of its own/);
  assert.equal(whereWords("billing"), "It works in billing: each launch starts in that project's folder.");
});

test("a new agent needs a name with no spaces that no seat holds yet, in any case", () => {
  const list = [agent("Planner", { seat: "planner" }), agent("logged")];
  assert.equal(nameProblem("  ", list), "Give it a name.");
  assert.equal(nameProblem("a b", list), "A name has no spaces.");
  assert.equal(nameProblem("planner", list), "Planner already has a seat preset.");
  assert.equal(nameProblem("logged", list), null);
});

test("the helpers are the child presets by name", () => {
  assert.deepEqual(helpersOf({ children: [{ name: "zed", attachments: 2 }, { name: "abe" }] }),
                   [{ name: "abe", attachments: 0 }, { name: "zed", attachments: 2 }]);
  assert.deepEqual(helpersOf(null), []);
});
