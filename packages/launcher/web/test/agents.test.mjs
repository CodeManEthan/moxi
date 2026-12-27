import assert from "node:assert/strict";
import test from "node:test";

import {
  actOf, AGENTS_MAX, allLabel, bounded, NAME_ONLY, editable, filtered, firstWhere, fitting, folderProblem, helpersOf, lateWords, markOf,
  nameProblem, newAgentBody, newAgentOutcome, newAgentPost, newAgentStart, ordered, parseAgents, parseAgentsDir, PIN_IT, PIN_KIND,
  pinFailedWords, placeWords, presetOutcome, projectChoices, rowOrder, rowReport, savingWords, stateWord, twinLines,
  WHERE_LABELS, whereChoices, whereLine, whereWords, widerRead,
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

/** A pin of `kind` and `key`, as the shell gives it. */
function pinOf(key, kind = "agent") {
  return { kind, key, label: key, at: "2026-12-24T10:00:00Z" };
}

/** The agents of the row's order test: today's order is live-new, live-old, new, old, never. */
const ROW = [
  agent("never"),
  agent("old", { last_started: "2026-12-01T10:00:00Z" }),
  agent("live-old", { running: 1, last_started: "2026-12-20T10:00:00Z" }),
  agent("new", { last_started: "2026-12-23T10:00:00Z" }),
  agent("live-new", { running: 2, last_started: "2026-12-24T10:00:00Z" }),
];

test("with no pin the row's order is today's", () => {
  assert.equal(PIN_KIND, "agent");
  assert.deepEqual(rowOrder(ROW, []).map((one) => one.name), ordered(ROW).map((one) => one.name));
  assert.deepEqual(rowOrder(ROW, []).map((one) => one.name), ["live-new", "live-old", "new", "old", "never"]);
});

test("a pinned agent stands first, then the rest as today", () => {
  assert.deepEqual(rowOrder(ROW, [pinOf("old")]).map((one) => one.name), ["old", "live-new", "live-old", "new", "never"]);
});

test("several pinned agents stand first in the pins' order, not today's", () => {
  const pins = [pinOf("never"), pinOf("live-old"), pinOf("new")];
  assert.deepEqual(rowOrder(ROW, pins).map((one) => one.name), ["never", "live-old", "new", "live-new", "old"]);
});

test("a pin of an agent the answer doesn't hold, or of another kind, or written otherwise, is passed over", () => {
  const pins = [pinOf("gone"), pinOf("old", "project"), pinOf("Never"), pinOf("new")];
  assert.deepEqual(rowOrder(ROW, pins).map((one) => one.name), ["new", "live-new", "live-old", "old", "never"]);
});

test("more pins than fit: the row shows the first pinned as far as it fits", () => {
  const pins = [pinOf("never"), pinOf("old"), pinOf("new")];
  const fit = fitting(500, 176, 8, 120);
  assert.equal(fit, 2);
  assert.deepEqual(rowOrder(ROW, pins).slice(0, fit).map((one) => one.name), ["never", "old"]);
});

test("a pinned name the read left out asks for one wider read that takes in every name left out", () => {
  const read = parseAgents(answer([agent("planner"), agent("coder")], { total: 302, more: 300 }));
  // Every pinned name is there, or no name is left out: no second read.
  assert.equal(widerRead(read, [pinOf("planner")], 200, null), null);
  assert.equal(widerRead(read, [], 200, null), null);
  assert.equal(widerRead(read, [pinOf("far", "project")], 200, null), null);
  assert.equal(widerRead({ ...read, more: 0 }, [pinOf("far")], 200, null), null);
  // A pinned name the answer doesn't hold, with names left out: the limit takes them all in.
  const wider = widerRead(read, [pinOf("planner"), pinOf("far")], 200, null);
  assert.equal(wider.limit, 500);
  // Asked once for these pins: not again, though the name is still missing.
  assert.equal(widerRead(read, [pinOf("far"), pinOf("planner")], 500, wider.pins), null);
  // A new set of pins may ask once more.
  assert.equal(widerRead(read, [pinOf("planner"), pinOf("far"), pinOf("farther")], 500, wider.pins).limit, 800);
});

test("a wider read never asks for more names than the server gives in one read", () => {
  assert.equal(AGENTS_MAX, 100_000);
  const read = parseAgents(answer([agent("planner")], { total: 100_200, more: 100_000 }));
  // Widened past the most, the limit is the most.
  assert.equal(widerRead(read, [pinOf("far")], 200, null).limit, AGENTS_MAX);
  // Read with the most already, a missing name asks for no wider read, for any pins.
  assert.equal(widerRead(read, [pinOf("far")], AGENTS_MAX, null), null);
  assert.equal(widerRead(read, [pinOf("farther")], AGENTS_MAX, "[\"far\"]"), null);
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

test("a tile whose newest session asks takes its words with the waiting-on-you mark, the words under its name first", () => {
  const facts = { "claude/s1": { mark: "working", words: "waiting on you", yours: true }, "claude/s2": { mark: "idle", words: "idle" } };
  const asks = agent("a", { running: 1, session: "claude/s1" });
  assert.equal(stateWord(asks, facts), "waiting on you");
  assert.equal(markOf(asks, facts), "yours");
  assert.equal(stateWord(agent("a", { running: 2, session: "claude/s1" }), facts), "2 running, newest waiting on you");
  assert.equal(markOf(agent("a", { running: 2, session: "claude/s1" }), facts), "yours");
  // The words under its name stay first.
  const named = { ...facts, "@a": { words: "has a question" } };
  assert.equal(stateWord(asks, named), "has a question");
  assert.equal(markOf(asks, named), "yours");
  // Not running or its folder gone: no ask shows.
  assert.equal(markOf(agent("a", { session: "claude/s1" }), facts), null);
  assert.equal(stateWord(agent("a", { running: 1, session: "claude/s1", folder_missing: true }), facts), "folder missing");
  // Another session's fact, yours other than true, or none handed: as before.
  assert.equal(markOf(agent("a", { running: 1, session: "claude/s2" }), facts), "idle");
  assert.equal(markOf(agent("a", { running: 1, session: "claude/s1" }), { "claude/s1": { mark: "working", words: "working", yours: "yes" } }),
               "working");
  assert.equal(markOf(agent("a", { running: 1, session: "claude/s1" }), { "claude/s1": { mark: "idle", words: " ", yours: true } }),
               "idle");
  assert.equal(stateWord(asks, {}), "running");
  assert.equal(markOf(asks, {}), null);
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

/** `/api/agents-dir`'s answer. */
function agentsDir(fields = {}) {
  return { state: "up", detail: null, own_folder: true, path: "/home/you/agents", exists: true, problem: null, hint: null,
           ...fields };
}

const PROJECTS = [{ key: "billing", root: "/b" }];

test("its own folder is offered and picked while the agents folder can be used, a project beside it when there is one", () => {
  const usable = parseAgentsDir(agentsDir());
  assert.deepEqual(whereChoices(usable, PROJECTS), ["own", "project"]);
  assert.deepEqual(whereChoices(usable, []), ["own"]);
  assert.deepEqual(whereChoices(usable, null), ["own"]);
  assert.equal(firstWhere(usable), "own");
  assert.deepEqual(whereChoices(usable, PROJECTS).map((one) => WHERE_LABELS[one]), ["Its own folder", "In one of my projects"]);
  assert.equal(folderProblem(usable), null);
  assert.equal(whereLine("own", null, usable), "Moxi makes a folder with its name in /home/you/agents, and each launch starts there.");
  assert.equal(whereLine("own", null, parseAgentsDir(agentsDir({ exists: false }))),
               "Moxi makes /home/you/agents and in it a folder with its name, and each launch starts there.");
  assert.equal(whereLine("project", "billing", usable), "It works in billing: each launch starts in that project's folder.");
});

test("an agents folder that can't be used keeps today's choices and says why under them", () => {
  const unset = parseAgentsDir(agentsDir({ path: null, exists: false,
    problem: "No agents folder is set, so Moxi has no place for this agent's folder.",
    hint: "Name one in Settings, under Projects." }));
  assert.deepEqual(whereChoices(unset, PROJECTS), ["none", "project"]);
  assert.deepEqual(whereChoices(unset, []), []);
  assert.equal(firstWhere(unset), "none");
  assert.equal(whereLine("none", null, unset), whereWords(null));
  assert.equal(folderProblem(unset),
               "No agents folder is set, so Moxi has no place for this agent's folder. Name one in Settings, under Projects.");
});

test("without projects at the interface, or a read that failed, the form is today's with no line about folders", () => {
  for (const dir of [parseAgentsDir({ state: "up", own_folder: false, path: null }), parseAgentsDir(null),
                     parseAgentsDir({ state: "error", detail: "boom" })]) {
    assert.equal(dir.ownFolder, false);
    assert.deepEqual(whereChoices(dir, PROJECTS), ["none", "project"]);
    assert.deepEqual(whereChoices(dir, null), []);
    assert.equal(firstWhere(dir), "none");
    assert.equal(folderProblem(dir), null);
    assert.equal(whereLine("none", null, dir), "It has no folder of its own: each launch starts where the box's place says.");
  }
});

test("its own folder posts the name to api/new-agent, every other choice a seat preset to api/preset", () => {
  assert.deepEqual(newAgentPost("scout", "own", null, null), { route: "api/new-agent", body: { name: "scout" } });
  assert.deepEqual(newAgentPost("scout", "none", null, null),
                   { route: "api/preset", body: { kind: "seat", name: "scout", values: { identity: "scout" } } });
  assert.deepEqual(newAgentPost("scout", "project", "billing", null),
                   { route: "api/preset", body: { kind: "seat", name: "scout", values: { identity: "scout", project: "billing" } } });
  assert.deepEqual(newAgentPost("scout", "own", null, []),
                   { route: "api/new-agent", body: { name: "scout", start_text_off: [] } });
  assert.deepEqual(newAgentPost("scout", "none", null, ["memory"]),
                   { route: "api/preset", body: { kind: "seat", name: "scout", values: { identity: "scout", start_text_off: ["memory"] } } });
  assert.deepEqual(newAgentPost("scout", "project", "billing", []),
                   { route: "api/preset", body: { kind: "seat", name: "scout", values: { identity: "scout", project: "billing", start_text_off: [] } } });
});

test("New agent counts a launch in its chosen place and uses a temporary name while needed", () => {
  for (const name of ["", "new agent", "-scout", "helper/one"]) {
    assert.deepEqual(newAgentStart(name, "own", null), {
      launch: { launch: { values: { identity: "new-agent" } }, own_folder: true }, newName: true,
    });
  }
  assert.deepEqual(newAgentStart("  Scout-2.a_b  ", "project", "billing"), {
    launch: { launch: { values: { identity: "Scout-2.a_b", project: "billing" } }, own_folder: false }, newName: false,
  });
  assert.deepEqual(newAgentStart("scout", "none", null), {
    launch: { launch: { values: { identity: "scout" } }, own_folder: false }, newName: false,
  });
});

test("a refusal says its problem, its hint and what stays; no answer says it isn't known; a save names the folder", () => {
  const refused = { refused: { code: "agent-not-made", row: null, problem: "The name scout is taken by the project Scout.",
                               hint: "Pick another name." }, name: "scout", path: null, left: [], warnings: [] };
  assert.deepEqual(newAgentOutcome("scout", 200, refused),
                   { kind: "refused", words: "The name scout is taken by the project Scout. Pick another name." });
  const left = { ...refused, refused: { ...refused.refused, code: "busy", problem: "The agent's settings could not be saved: the presets file is locked by another process.", hint: "try again in a moment" },
                 left: ["The folder /home/you/agents/scout is still there: it isn't empty. Remove it yourself if you don't need it."] };
  assert.equal(newAgentOutcome("scout", 200, left).words,
               "The agent's settings could not be saved: the presets file is locked by another process. try again in a moment "
               + "The folder /home/you/agents/scout is still there: it isn't empty. Remove it yourself if you don't need it.");
  for (const [status, data] of [[0, null], [502, { refused: null }], [200, null]]) {
    assert.deepEqual(newAgentOutcome("scout", status, data), { kind: "unknown",
      words: "Moxi didn't answer, so it isn't known whether scout was saved. Look in All agents before you try again." });
  }
  const saved = { refused: null, name: "scout", path: "/home/you/agents/scout", left: [],
                  warnings: ["skipped helper, which won't load"] };
  assert.deepEqual(newAgentOutcome("scout", 200, saved), { kind: "saved",
    words: "Saved scout. Its folder is /home/you/agents/scout. Start it from its tile. skipped helper, which won't load" });
  assert.equal(newAgentOutcome("scout", 200, { ...saved, warnings: [] }).words,
               "Saved scout. Its folder is /home/you/agents/scout. Start it from its tile.");
});

test("a preset's save says saved, refused or failed, and once its form is gone the words name the agent", () => {
  const saved = presetOutcome("scout", 200, { refused: null });
  assert.deepEqual(saved, { kind: "saved", words: "Saved scout. Start it from its tile." });
  const refused = presetOutcome("scout", 200, { refused: { problem: "a seat named 'scout' already exists", hint: "pick another name" } });
  assert.deepEqual(refused, { kind: "refused", words: "a seat named 'scout' already exists: pick another name" });
  assert.deepEqual(presetOutcome("scout", 200, { refused: {} }), { kind: "refused", words: "The agent was not saved." });
  for (const [status, data] of [[0, null], [502, { refused: null }], [200, null]]) {
    assert.deepEqual(presetOutcome("scout", status, data), { kind: "failed", words: "The agent was not saved. Try again." });
  }
  assert.equal(lateWords("scout", saved), "Saved scout. Start it from its tile.");
  assert.equal(lateWords("scout", refused), "scout was not saved. a seat named 'scout' already exists: pick another name");
  assert.equal(lateWords("scout", presetOutcome("scout", 0, null)), "scout was not saved. Try again.");
  const own = newAgentOutcome("scout", 200, { refused: { problem: "The name scout is taken by the project Scout.", hint: "Pick another name." },
                                             left: [] });
  assert.equal(lateWords("scout", own), "scout was not saved. The name scout is taken by the project Scout. Pick another name.");
  const unknown = newAgentOutcome("scout", 0, null);
  assert.equal(lateWords("scout", unknown), unknown.words);
  assert.equal(savingWords("scout"), "Still saving scout. Cancel closes this form, and the save goes on.");
});

test("New agent's box pins the saved agent, and a refused pin leaves the agent saved", () => {
  assert.equal(PIN_IT, "Pin it to Home");
  assert.equal(pinFailedWords("Saved scout. Start it from its tile.", "The pins file can't be read or written. Nothing was changed."),
    "Saved scout. Start it from its tile. The pins file can't be read or written. Nothing was changed.");
});

test("a bounded read gives its answer in time, and null when it fails or once its limit has passed", async () => {
  assert.equal(await bounded(Promise.resolve("read"), 1_000), "read");
  assert.equal(await bounded(Promise.reject(new Error("dropped")), 1_000), null);
  let answer;
  const late = new Promise((resolve) => { answer = resolve; });
  const started = Date.now();
  assert.equal(await bounded(late, 30), null);
  assert.ok(Date.now() - started < 1_000);
  answer("too late");
});
