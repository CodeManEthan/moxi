import assert from "node:assert/strict";
import test from "node:test";

import { readBoxRoute } from "../../../ui/web/src/box-address.ts";
import {
  ACT_WORDS, actOf, AGENTS_MAX, allLabel, bounded, NAME_AND_PLACE, NAME_ONLY, editable, editOf, filtered, firstWhere, fitting,
  folderProblem, HELPER_SHADOWS, helperActs, helpersOf, helperWords, lateWords, markOf, nameProblem, NEW_HELPER,
  NEW_PROJECT_PRESET, newAgentBody, newAgentOutcome, newAgentPost, newAgentStart, ordered, parseAgents, parseAgentsDir,
  PIN_IT, PIN_KIND, pinFailedWords, placeWords, presetOutcome, projectChoices, rowOrder, rowReport, savingWords,
  settingsWords, stateWord, twinLines, WHERE_LABELS, whereChoices, whereLine, whereWords, widerRead,
} from "../src/agents-model.ts";
import { SHADOWS } from "../src/sheet-model.ts";

/** One agent as `/api/agents` sends it. */
function agent(name, fields = {}) {
  return {
    name, settings: "log", sources: ["log"], seat: null, seats: [], presets: [], project_key: null, cwd: null, works: null,
    folder_missing: false, harness: "claude", running: 0, open: null, session: null, last_started: null,
    last_request: null, again: null, ...fields,
  };
}

/** An act that opens an address under Home. */
function act(kind, route, label, title = null) {
  return { kind, route, label, title };
}

/** A line's words with each act's word, route and name: what a reader and a screen reader get. */
function drawn(lines) {
  return lines.map((line) => [line.words, ...line.acts.map((one) => `${ACT_WORDS[one.kind]} ${one.route} (${one.label})`)]);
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

test("the link names every agent, and has no number while there is none to count", () => {
  assert.equal(allLabel(14), "All 14 agents");
  assert.equal(allLabel(1), "All 1 agent");
  assert.equal(allLabel(0), "All agents");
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

const SEAT = { seat: "planner", seats: ["planner"], settings: "seat", sources: ["seat"] };
const CREW = { settings: "preset", sources: ["preset"], presets: [{ name: "crew", project: "proj-a" }] };

test("a running agent opens its newest launch, a folder gone offers only Edit, the rest start on the name", () => {
  assert.deepEqual(actOf(agent("a b", { running: 1, open: "r-1" })), { kind: "open", hash: "#launch-r-1", label: "Open a b" });
  // A seat starts through its seat preset and is edited in its side sheet, also when its
  // comms name is not the preset's.
  assert.deepEqual(actOf(agent("planner", SEAT)), act("start", "box/seat/planner", "Start planner"));
  assert.deepEqual(editOf(agent("planner", SEAT)), act("edit", "box/edit-seat/planner", "Edit planner"));
  const named = agent("lead", { ...SEAT, seat: "planner-codex", seats: ["planner-codex"] });
  assert.deepEqual(actOf(named), act("start", "box/seat/planner-codex", "Start lead"));
  assert.deepEqual(editOf(named), act("edit", "box/edit-seat/planner-codex", "Edit lead"));
  // Its folder gone: Edit and no Start.
  assert.deepEqual(actOf(agent("planner", { ...SEAT, folder_missing: true })), act("edit", "box/edit-seat/planner", "Edit planner"));
  // Running, a seat keeps Edit beside Open.
  assert.equal(actOf(agent("planner", { ...SEAT, running: 1, open: "r-2" })).kind, "open");
  assert.equal(editOf(agent("planner", { ...SEAT, running: 1, open: "r-2" })).route, "box/edit-seat/planner");
  assert.equal(editable(agent("planner", SEAT)), true);
  assert.equal(editable(agent("planner")), false);
  assert.equal(editOf(agent("planner")), null);
});

test("a name only a project preset starts goes through that preset under its own name, and is edited there", () => {
  const lead = agent("proj-a-lead", CREW);
  assert.deepEqual(actOf(lead), act("start", "box/preset/crew:proj-a-lead", "Start proj-a-lead"));
  assert.deepEqual(readBoxRoute(actOf(lead).route), { state: "preset", id: "crew", name: "proj-a-lead" });
  assert.deepEqual(editOf(lead), act("edit", "box/edit-preset/crew", "Edit proj-a-lead"));
  assert.equal(editable(lead), true);
  // Its folder gone: Edit, which it had not, and no Start.
  assert.deepEqual(actOf({ ...lead, folder_missing: true }), act("edit", "box/edit-preset/crew", "Edit proj-a-lead"));
  assert.deepEqual(twinLines(lead), []);
});

test("a name only the log knows runs its launch again, and with none starts on the name alone and says so", () => {
  const logged = agent("drifter", { last_request: "r-9", again: "r-4" });
  // Not its newest launch: the newest that can run again.
  assert.deepEqual(actOf(logged), act("again", "box/again/r-4", "Run again drifter"));
  assert.equal(ACT_WORDS.again, "Run again");
  assert.equal(editOf(logged), null);
  assert.equal(settingsWords(logged), "its newest launch that can run again");
  // `again` null: the box with the name alone, as its title says.
  const bare = agent("drifter", { last_request: "r-9" });
  assert.deepEqual(actOf(bare), act("start", "box/name/drifter", "Start drifter", NAME_ONLY));
  assert.match(NAME_ONLY, /name only/);
  assert.equal(settingsWords(bare), "the box, with this name alone");
  assert.equal(parseAgents(answer([{ name: "drifter" }])).agents[0].again, null);
  assert.equal(parseAgents(answer([{ name: "drifter", again: "r-4" }])).agents[0].again, "r-4");
  // An agent project with no preset and no launch starts on its name, which puts its place on.
  const own = agent("scribe", { settings: "agent", sources: ["agent"], project_key: "scribe", works: "own" });
  assert.deepEqual(actOf(own), act("start", "box/name/scribe", "Start scribe", NAME_AND_PLACE));
  // A seat or a project preset is started through it, whatever launch could run again.
  assert.equal(actOf(agent("planner", { ...SEAT, again: "r-4" })).route, "box/seat/planner");
  assert.equal(actOf(agent("proj-a-lead", { ...CREW, again: "r-4" })).route, "box/preset/crew:proj-a-lead");
});

test("a name with a slash, a colon or a space is written whole in every address and read back", () => {
  for (const name of ["ops/night", "ops:2", "night shift", "a~b%c", ".."]) {
    for (const [one, state] of [[agent(name, { seat: name, seats: [name], settings: "seat", sources: ["seat"] }), "seat"],
                                [agent(name, { last_request: "r", again: name }), "again"], [agent(name), "name"]]) {
      const route = actOf(one).route;
      assert.doesNotMatch(route, /[%: ]/);
      assert.equal(route.split("/").length, 3);
      assert.deepEqual(readBoxRoute(route), { state, id: name });
    }
    const preset = agent(name, { settings: "preset", sources: ["preset"], presets: [{ name: "crew", project: null }] });
    assert.deepEqual(readBoxRoute(actOf(preset).route), { state: "preset", id: "crew", name });
    assert.deepEqual(readBoxRoute(editOf(agent(name, { seat: name, seats: [name] })).route), { state: "edit-seat", id: name });
    const helper = { name, origin: "moxi-x", user: false, shadows: null, from: null, attachments: 0 };
    assert.deepEqual(helperActs(helper).map((one) => readBoxRoute(one.route)),
                     [{ state: "new", id: "helper", from: name }, { state: "edit-helper", id: name }]);
  }
});

test("a row with a twin says where its settings come from, with no act of its own while one preset starts it", () => {
  assert.deepEqual(twinLines(agent("solo", { sources: ["seat"], settings: "seat", seat: "solo", seats: ["solo"] })), []);
  const logged = agent("ui-lead", { settings: "seat", sources: ["seat", "log"], seat: "ui-lead", seats: ["ui-lead"] });
  assert.deepEqual(twinLines(logged), [{ words: "settings from seat preset ui-lead", acts: [] }]);
  const preset = agent("billing-lead", {
    settings: "preset", sources: ["preset", "log"], presets: [{ name: "billing", project: "billing" }],
  });
  assert.deepEqual(twinLines(preset), [{ words: "settings from project preset billing in billing", acts: [] }]);
});

test("a seat beside a project preset has a line for each, each with its own Start and Edit", () => {
  const twin = agent("ui-lead", {
    settings: "seat", sources: ["seat", "preset", "log"], seat: "ui-lead", seats: ["ui-lead"],
    presets: [{ name: "ui", project: "moxi" }], again: "r-1",
  });
  assert.deepEqual(drawn(twinLines(twin)), [
    ["settings from seat preset ui-lead", "Start box/seat/ui-lead (Start ui-lead from seat preset ui-lead)",
     "Edit box/edit-seat/ui-lead (Edit seat preset ui-lead)"],
    // The project preset's line starts under the row's name, not the preset's next free one.
    ["also the project preset ui in moxi", "Start box/preset/ui:ui-lead (Start ui-lead from project preset ui)",
     "Edit box/edit-preset/ui (Edit project preset ui)"],
  ]);
  // The row's own acts are its seat's, and no two acts of the row have one name.
  assert.equal(actOf(twin).route, "box/seat/ui-lead");
  const names = [actOf(twin), editOf(twin), ...twinLines(twin).flatMap((line) => line.acts)].map((one) => one.label);
  assert.deepEqual(names, ["Start ui-lead", "Edit ui-lead", "Start ui-lead from seat preset ui-lead", "Edit seat preset ui-lead",
                           "Start ui-lead from project preset ui", "Edit project preset ui"]);
  assert.equal(new Set(names).size, names.length);
  // A project preset that names no project is named alone.
  const bare = { ...twin, presets: [{ name: "kestrel", project: null }] };
  assert.equal(twinLines(bare)[1].words, "also the project preset kestrel");
});

test("a name several seats share is one row with a line for each seat", () => {
  const twins = agent("planner", {
    settings: "seat", sources: ["seat"], seat: "planner-claude", seats: ["planner", "planner-claude", "planner-codex"],
  });
  assert.deepEqual(drawn(twinLines(twins)), [
    ["settings from seat preset planner-claude", "Start box/seat/planner-claude (Start planner from seat preset planner-claude)",
     "Edit box/edit-seat/planner-claude (Edit seat preset planner-claude)"],
    ["also the seat preset planner", "Start box/seat/planner (Start planner from seat preset planner)",
     "Edit box/edit-seat/planner (Edit seat preset planner)"],
    ["also the seat preset planner-codex", "Start box/seat/planner-codex (Start planner from seat preset planner-codex)",
     "Edit box/edit-seat/planner-codex (Edit seat preset planner-codex)"],
  ]);
  assert.deepEqual(filtered([twins, agent("other")], "all", "codex").map((one) => one.name), ["planner"]);
  assert.equal(nameProblem("planner-codex", [twins]), "planner already has a seat preset.");
  assert.equal(nameProblem("Planner-Claude", [twins]), "planner already has a seat preset.");
  assert.equal(parseAgents(answer([twins])).agents[0].seats.length, 3);
  assert.deepEqual(parseAgents(answer([{ name: "bare" }])).agents[0].seats, []);
});

test("two project presets with one name have a line each, both under the row's name", () => {
  const two = agent("night shift", {
    settings: "preset", sources: ["preset"],
    presets: [{ name: "crew", project: "proj-a" }, { name: "late", project: null }],
  });
  assert.deepEqual(actOf(two), act("start", "box/preset/crew:night~20shift", "Start night shift"));
  assert.deepEqual(drawn(twinLines(two)), [
    ["settings from project preset crew in proj-a", "Start box/preset/crew:night~20shift (Start night shift from project preset crew)",
     "Edit box/edit-preset/crew (Edit project preset crew)"],
    ["also the project preset late", "Start box/preset/late:night~20shift (Start night shift from project preset late)",
     "Edit box/edit-preset/late (Edit project preset late)"],
  ]);
});

test("while a name runs its presets' lines have Edit alone, and its folder gone takes only its own preset's Start", () => {
  const twin = agent("planner", {
    settings: "seat", sources: ["seat", "preset"], seat: "planner", seats: ["planner", "planner-codex"],
    presets: [{ name: "crew", project: "proj-a" }],
  });
  const live = { ...twin, running: 1, open: "r-7" };
  assert.equal(actOf(live).kind, "open");
  assert.deepEqual(twinLines(live).map((line) => line.acts.map((one) => one.label)),
                   [["Edit seat preset planner"], ["Edit seat preset planner-codex"], ["Edit project preset crew"]]);
  const gone = { ...twin, folder_missing: true };
  assert.deepEqual(actOf(gone), act("edit", "box/edit-seat/planner", "Edit planner"));
  assert.deepEqual(twinLines(gone).map((line) => line.acts.map((one) => one.label)),
                   [["Edit seat preset planner"],
                    ["Start planner from seat preset planner-codex", "Edit seat preset planner-codex"],
                    ["Start planner from project preset crew", "Edit project preset crew"]]);
});

test("an agent project whose folder is gone has no act and says where its settings come from; a project preset has Edit", () => {
  const project = agent("scribe", { settings: "agent", sources: ["agent"], project_key: "scribe", works: "own",
                                    folder_missing: true });
  assert.equal(actOf(project), null);
  assert.equal(editable(project), false);
  assert.deepEqual(twinLines(project), [{ words: "settings from agent project scribe", acts: [] }]);
  // Running, it still opens its launch.
  assert.equal(actOf({ ...project, running: 1, open: "r-9" }).kind, "open");
  const preset = agent("kestrel-lead", { settings: "preset", sources: ["preset"], folder_missing: true,
                                         presets: [{ name: "kestrel", project: null }] });
  assert.deepEqual(actOf(preset), act("edit", "box/edit-preset/kestrel", "Edit kestrel-lead"));
  assert.deepEqual(twinLines(preset), []);
  // A name only the log knows whose agent project's folder is gone can't be run again either.
  assert.equal(actOf(agent("scribe", { sources: ["log", "agent"], again: "r-1", folder_missing: true })), null);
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

test("the helpers are the child presets by name, and an answer that lists none could not be read", () => {
  assert.deepEqual(helpersOf({ state: "up", children: [{ name: "zed", attachments: 2 }, { name: "abe", origin: "user", user: true }] }),
                   [{ name: "abe", origin: "user", user: true, shadows: null, from: null, attachments: 0 },
                    { name: "zed", origin: "", user: false, shadows: null, from: null, attachments: 2 }]);
  assert.deepEqual(helpersOf({ state: "up", children: [] }), []);
  for (const unread of [null, { state: "error", detail: "boom", children: [] }, { state: "up" }]) {
    assert.equal(helpersOf(unread), null);
  }
});

test("a helper has the words the box's list has for it, and its acts: Edit on your own, Copy and Edit on a shipped one", () => {
  const [conflict, shipped, own] = helpersOf({ state: "up", children: [
    { name: "tidy", origin: "user", user: true, shadows: "moxi-x", from: "fixture", attachments: 2 },
    { name: "fixture", origin: "moxi-x", user: false, shadows: null, from: null, attachments: 0 },
    { name: "clash", origin: "conflict: moxi-x, moxi-y", user: false, shadows: null, from: null, attachments: 0 },
  ] });
  assert.equal(HELPER_SHADOWS, SHADOWS);
  assert.deepEqual(helperWords(own), ["user", "replaces the shipped moxi-x", "from fixture", "attached to 2"]);
  assert.deepEqual(helperWords(shipped), ["moxi-x", "not attached"]);
  assert.deepEqual(helperActs(own), [act("edit", "box/edit-helper/tidy", "Edit helper tidy")]);
  assert.deepEqual(helperActs(shipped), [act("copy", "box/new/helper/fixture", "Copy helper fixture"),
                                         act("edit", "box/edit-helper/fixture", "Edit helper fixture")]);
  // A name two modules ship has no act; its origin says why.
  assert.deepEqual(helperActs(conflict), []);
  assert.deepEqual(helperWords(conflict), ["conflict: moxi-x, moxi-y", "not attached"]);
  assert.equal(ACT_WORDS.copy, "Copy");
});

test("New helper and New project preset are addresses that open an empty sheet", () => {
  assert.deepEqual(NEW_HELPER, act("new", "box/new/helper", "New helper"));
  assert.deepEqual(NEW_PROJECT_PRESET, act("new", "box/new/project-preset", "New project preset"));
  assert.deepEqual(readBoxRoute(NEW_HELPER.route), { state: "new", id: "helper" });
  assert.deepEqual(readBoxRoute(NEW_PROJECT_PRESET.route), { state: "new", id: "project-preset" });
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
