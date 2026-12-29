import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  countWords, EMPTY_WORDS, emptyLine, INBOX_SLUG, inboxSlug, menuRows, missLine, newInboxWords, nextTab, placeLine, slugDate, tabCounts,
  tabOf, tabOfPick, tabRows, tabsShown,
} from "../src/place-model.ts";
import { timesFor } from "../../../ui/web/src/times.ts";
const TIMES = timesFor({ zone: "UTC", clock: "24-hour" });

const HOME = "/home/alice";
const NOW = Date.parse("2026-11-26T18:00:00Z") / 1000;
const at = (day, hour = 9) => new Date(2026, 10, day, hour, 0).toISOString();
const LISTED = [
  { key: "kestrel", kind: "project", root: "/home/alice/code/kestrel" },
  { key: "atlas", kind: "project", root: "/srv/atlas" },
  { key: "site", kind: "website", root: "/srv/site" },
  { key: "career-strategist", kind: "agent", root: "/home/alice/agents/career-strategist" },
  { key: "desk-agent", kind: "agent", root: "/home/alice/agents/desk-agent" },
  { key: "gardening", kind: "topic", root: "/home/alice/notes/topics/gardening" },
];
const INBOX = [
  { slug: "2026-11-20-tax-forms", path: "/home/alice/notes/inbox/2026-11-20-tax-forms", modified: "2026-11-21T10:00:00Z" },
  { slug: "2026-11-25-paint", path: "/home/alice/notes/inbox/2026-11-25-paint", modified: "2026-11-25T10:00:00Z" },
];
const PLACES = [
  { project_key: "atlas", cwd: "/srv/atlas", at: at(26, 10) },
  { project_key: null, cwd: "/home/alice/notes/inbox/2026-11-20-tax-forms", at: at(25) },
  { project_key: null, cwd: "/home/alice/scratchpad", at: at(24) },
  { project_key: "desk-agent", cwd: "/home/alice/agents/desk-agent", at: at(23) },
];
const running = (identity) => ({ request_id: "r1", harness: "claude", session_id: "s1", name: "n", identity, seat: null,
                                 where: { target: "slot", slot: "2" }, started_at: "", cache: null, waits: null, covered: false,
                                 activity: null });
const facts = (more = {}) => ({ places: PLACES, listed: LISTED, inbox: INBOX, running: [], scratch: true, newInbox: true,
                                slug: "2026-11-26-paint-the-fence", home: HOME, ...more });
const CHOOSE = { kind: "choose" };
const ids = (rows) => rows.map((row) => row.id);

// --- which rows fall in which tab --------------------------------------------------------------

test("each projects row falls in the tab of its kind, every other kind in Projects", () => {
  assert.deepEqual(["project", "website", "agent", "topic", ""].map(tabOf), ["project", "project", "agent", "topic", "project"]);
  const rows = menuRows(facts(), CHOOSE, TIMES, NOW);
  assert.deepEqual(ids(tabRows(rows, "project", "", CHOOSE, HOME)), ["key:atlas", "key:kestrel", "key:site"]);
  assert.deepEqual(ids(tabRows(rows, "agent", "", CHOOSE, HOME)), ["key:desk-agent", "key:career-strategist"]);
  assert.deepEqual(ids(tabRows(rows, "topic", "", CHOOSE, HOME)), ["key:gardening"]);
});

test("One-offs holds Scratch, a new inbox folder, the kept ones newest changed first, then folders no project holds", () => {
  const rows = menuRows(facts(), CHOOSE, TIMES, NOW);
  assert.deepEqual(ids(tabRows(rows, "oneoff", "", CHOOSE, HOME)),
                   ["scratch", "new-inbox", "inbox:2026-11-25-paint", "inbox:2026-11-20-tax-forms", "folder:~/scratchpad"]);
  const fresh = rows.find((row) => row.id === "new-inbox");
  assert.equal(fresh.detail, newInboxWords("2026-11-26-paint-the-fence"));
  assert.equal(fresh.detail, "notes makes inbox/2026-11-26-paint-the-fence at launch");
  assert.deepEqual(fresh.pick, { kind: "inbox" });
  const kept = rows.find((row) => row.id === "inbox:2026-11-20-tax-forms");
  assert.deepEqual([kept.dim, kept.name, kept.pick], ["inbox/", "2026-11-20-tax-forms",
                                                      { kind: "folder", path: "/home/alice/notes/inbox/2026-11-20-tax-forms" }]);
});

test("without notes there is no inbox row, and without the scratch row no Scratch", () => {
  const rows = menuRows(facts({ inbox: null, scratch: false }), CHOOSE, TIMES, NOW);
  assert.deepEqual(ids(tabRows(rows, "oneoff", "", CHOOSE, HOME)), ["folder:~/notes/inbox/2026-11-20-tax-forms", "folder:~/scratchpad"]);
  const noRow = menuRows(facts({ newInbox: false }), CHOOSE, TIMES, NOW);
  assert.ok(!ids(noRow).includes("new-inbox"));
});

test("without projects every place is a folder on One-offs", () => {
  const rows = menuRows(facts({ listed: null, inbox: null }), CHOOSE, TIMES, NOW);
  assert.ok(rows.every((row) => row.tab === "oneoff"));
  assert.deepEqual(ids(rows), ["scratch", "folder:/srv/atlas", "folder:~/notes/inbox/2026-11-20-tax-forms", "folder:~/scratchpad",
                               "folder:~/agents/desk-agent"]);
});

test("the place picked carries the tick, and a running agent home its holder", () => {
  const holder = running("desk-agent@moxi");
  const pick = { kind: "project", key: "atlas" };
  const rows = menuRows(facts({ running: [holder, running("someone-else")] }), pick, TIMES, NOW);
  assert.deepEqual(rows.filter((row) => row.current).map((row) => row.id), ["key:atlas"]);
  assert.equal(rows.find((row) => row.id === "key:desk-agent").holder, holder);
  assert.equal(rows.find((row) => row.id === "key:career-strategist").holder, null);
  assert.equal(rows.find((row) => row.id === "key:atlas").holder, null);
});

// --- the tabs ----------------------------------------------------------------------------------

test("the tabs drawn follow the modules there", () => {
  assert.deepEqual(tabsShown(LISTED, INBOX), ["oneoff", "project", "topic", "agent"]);
  assert.deepEqual(tabsShown(LISTED.filter((row) => row.kind !== "topic"), null), ["oneoff", "project", "agent"]);
  assert.deepEqual(tabsShown(LISTED, null), ["oneoff", "project", "topic", "agent"]);
  assert.deepEqual(tabsShown([], []), ["oneoff", "project", "topic", "agent"]);
  assert.deepEqual(tabsShown(null, INBOX), ["oneoff"]);
});

test("the menu opens on the tab of the place picked", () => {
  const shown = tabsShown(LISTED, INBOX);
  assert.equal(tabOfPick({ kind: "project", key: "desk-agent" }, LISTED, shown), "agent");
  assert.equal(tabOfPick({ kind: "project", key: "gardening" }, LISTED, shown), "topic");
  assert.equal(tabOfPick({ kind: "project", key: "atlas" }, LISTED, shown), "project");
  assert.equal(tabOfPick({ kind: "project", key: "unknown" }, LISTED, shown), "project");
  assert.equal(tabOfPick(CHOOSE, LISTED, shown), "project");
  assert.equal(tabOfPick({ kind: "folder", path: "~" }, LISTED, shown), "oneoff");
  assert.equal(tabOfPick({ kind: "scratch" }, LISTED, shown), "oneoff");
  assert.equal(tabOfPick({ kind: "inbox" }, LISTED, shown), "oneoff");
  assert.equal(tabOfPick(CHOOSE, null, ["oneoff"]), "oneoff");
});

test("Tab moves round the tabs drawn, both ways", () => {
  const shown = ["oneoff", "project", "agent"];
  assert.equal(nextTab("oneoff", shown, 1), "project");
  assert.equal(nextTab("agent", shown, 1), "oneoff");
  assert.equal(nextTab("oneoff", shown, -1), "agent");
});

// --- search, counts and the miss line ----------------------------------------------------------

test("a search reads the open tab by key, root or slug, case folded, and each tab counts its matches", () => {
  const rows = menuRows(facts(), CHOOSE, TIMES, NOW);
  const shown = tabsShown(LISTED, INBOX);
  assert.deepEqual(ids(tabRows(rows, "project", "KEST", CHOOSE, HOME)), ["key:kestrel"]);
  assert.deepEqual(ids(tabRows(rows, "project", "/srv", CHOOSE, HOME)), ["key:atlas", "key:site"]);
  assert.deepEqual(ids(tabRows(rows, "oneoff", "paint", CHOOSE, HOME)), ["inbox:2026-11-25-paint"]);
  assert.deepEqual(tabCounts(rows, shown, "", CHOOSE, HOME), { oneoff: 5, project: 3, topic: 1, agent: 2 });
  assert.deepEqual(tabCounts(rows, shown, "agent", CHOOSE, HOME), { oneoff: 0, project: 0, topic: 0, agent: 2 });
  assert.equal(countWords("project", 3, 3, ""), "3 projects");
  assert.equal(countWords("project", 1, 3, "kes"), "1 of 3");
});

test("a typed folder path is offered first on One-offs", () => {
  const rows = menuRows(facts(), CHOOSE, TIMES, NOW);
  const found = tabRows(rows, "oneoff", "~/code/new", CHOOSE, HOME);
  assert.equal(found[0].id, "typed:~/code/new");
  assert.deepEqual(found[0].pick, { kind: "folder", path: "~/code/new" });
  assert.equal(tabRows(rows, "project", "~/code/new", CHOOSE, HOME).length, 0);
});

test("a search with no match on the open tab names the tabs that have one", () => {
  const rows = menuRows(facts(), CHOOSE, TIMES, NOW);
  const shown = tabsShown(LISTED, INBOX);
  const counts = tabCounts(rows, shown, "paint", CHOOSE, HOME);
  assert.deepEqual(missLine("project", counts, shown, "paint"),
                   { said: "No projects match “paint”.", others: [{ tab: "oneoff", count: 1 }] });
  assert.equal(missLine("oneoff", counts, shown, "paint"), null);
  assert.equal(missLine("project", counts, shown, ""), null);
  const none = missLine("project", tabCounts(rows, shown, "zzz", CHOOSE, HOME), shown, "zzz");
  assert.deepEqual(none.others, []);
  assert.match(none.said, /^Nothing matches “zzz”\. Type a folder path/);
});

test("an empty Topics or Agents tab names how to add one", () => {
  assert.match(EMPTY_WORDS.topic, /moxi projects add KEY --kind topic --create/);
  assert.match(EMPTY_WORDS.agent, /moxi projects add KEY --kind agent/);
});

test("an empty tab of projects rows says only that they can't be read, when they can't", () => {
  const why = "projects can't be read: the projects store is locked";
  for (const tab of ["project", "topic", "agent"]) {
    assert.equal(emptyLine(tab, 0, "", ""), EMPTY_WORDS[tab]);
    assert.equal(emptyLine(tab, 0, "", why), undefined);
    assert.equal(emptyLine(tab, 0, "", `${why}; notes' inbox can't be read: gone`), undefined);
    assert.equal(emptyLine(tab, 0, "", "notes' inbox can't be read: gone"), EMPTY_WORDS[tab]);
    assert.equal(emptyLine(tab, 2, "", ""), undefined);
    assert.equal(emptyLine(tab, 0, "zzz", ""), undefined);
  }
});

// --- a new inbox folder's slug -----------------------------------------------------------------

// The same cases the launcher's Python test checks against notes' own slug rule.
const CASES = JSON.parse(readFileSync(new URL("./inbox-slugs.json", import.meta.url), "utf8"));

test("the box's slug rule takes what notes takes and refuses what notes refuses", () => {
  for (const slug of CASES.valid) assert.ok(INBOX_SLUG.test(slug), slug);
  for (const slug of CASES.invalid) assert.ok(!INBOX_SLUG.test(slug), slug);
});

test("a new inbox folder is named from the date and the brief's first three words", () => {
  for (const one of CASES.made) {
    const slug = inboxSlug(one.brief, one.date, one.taken);
    assert.equal(slug, one.slug, one.brief);
    assert.ok(INBOX_SLUG.test(slug), slug);
  }
});

test("a slug's date is the shown zone's day", () => {
  assert.equal(slugDate(TIMES, Date.parse("2026-01-05T23:59:00Z") / 1000), "2026-01-05");
  assert.equal(slugDate(TIMES, Date.parse("2026-12-31T00:00:00Z") / 1000), "2026-12-31");
});

// --- the line under the box for the place picked ----------------------------------------------

test("a new inbox folder's line names the slug notes makes at launch", () => {
  const line = placeLine({ kind: "inbox" }, LISTED, [], "2026-11-26-paint-the-fence");
  assert.deepEqual(line, { word: "Inbox", name: "", said: "notes makes inbox/2026-11-26-paint-the-fence at launch",
                           holder: null });
});

test("a running agent home's line says where it runs and holds the launch Open goes to", () => {
  const holder = running("desk-agent@moxi");
  const line = placeLine({ kind: "project", key: "desk-agent" }, LISTED, [running("other"), holder], "");
  assert.deepEqual(line, { word: "Agent", name: "desk-agent", said: "running in slot 2", holder });
});

test("no line for an agent home not running, a project, a topic, a folder or scratch", () => {
  const held = [running("desk-agent"), running("atlas"), running("gardening")];
  for (const pick of [{ kind: "project", key: "career-strategist" }, { kind: "project", key: "atlas" },
                      { kind: "project", key: "gardening" }, { kind: "project", key: "unknown" },
                      { kind: "folder", path: "/srv/atlas" }, { kind: "scratch" }]) {
    assert.equal(placeLine(pick, LISTED, held, "x"), null, JSON.stringify(pick));
  }
  assert.equal(placeLine({ kind: "project", key: "desk-agent" }, null, held, ""), null);
});

// --- the one menu ------------------------------------------------------------------------------

import {
  AGENT_CUT, FOLDER_MISSING, GROUPS, groupsShown, moreWords, NEEDS_FIX, NO_AGENT_ON, nothingMatches, oneGroups, oneMiss, oneOrder,
  oneRows, PLACE_CUT,
} from "../src/place-model.ts";
import { AGENTS_UNREAD } from "../src/agents-model.ts";

const agent = (name, more = {}) => ({
  name, settings: "log", sources: ["log"], seat: null, seats: [], presets: [], project_key: null, cwd: null, works: null,
  folder_missing: false, harness: "claude", running: 0, open: null, session: null, last_started: null, last_request: null,
  again: null, ...more,
});
const answer = (agents, more = {}) => ({ agents, total: agents.length, more: 0, projects: true, unread: "", ...more });
const one = (more = {}) => ({ ...facts(), agents: answer([]), agentsFailed: false, problems: [], on: NO_AGENT_ON, unread: "",
                               ...more });
const groups = (f, query = "", whole = new Set(), pick = CHOOSE) => oneGroups(oneRows(f, pick, TIMES, NOW), f, query, whole, pick);
const byGroup = (views) => Object.fromEntries(views.map((view) => [view.group, ids(view.rows)]));

test("the one menu's groups come in their order, each only where it can be filled", () => {
  assert.deepEqual(GROUPS, ["agent", "project", "topic", "inbox", "neither"]);
  assert.deepEqual(groupsShown(one()), ["agent", "project", "topic", "inbox", "neither"]);
  assert.deepEqual(groupsShown(one({ listed: null, inbox: null, agents: answer([]) })), ["neither"]);
  assert.deepEqual(groupsShown(one({ listed: null, inbox: null, agents: answer([agent("planner")]) })), ["agent", "neither"]);
  assert.deepEqual(groupsShown(one({ inbox: null, listed: LISTED.filter((row) => row.kind !== "topic") })),
                   ["agent", "project", "neither"]);
  assert.deepEqual(groupsShown(one({ newInbox: false, inbox: [] })), ["agent", "project", "topic", "neither"]);
  assert.deepEqual(groupsShown(one({ listed: [], agents: null, agentsFailed: true })),
                   ["agent", "project", "topic", "inbox", "neither"]);
});

test("each group holds its own kind of place, Neither holding Scratch and the folders no project holds", () => {
  assert.deepEqual(byGroup(groups(one(), "", new Set(GROUPS))), {
    agent: ["key:desk-agent", "key:career-strategist"],
    project: ["key:atlas", "key:kestrel", "key:site"],
    topic: ["key:gardening"],
    inbox: ["new-inbox", "inbox:2026-11-25-paint", "inbox:2026-11-20-tax-forms"],
    neither: ["scratch", "folder:~/scratchpad"],
  });
  const fresh = oneRows(one(), CHOOSE, TIMES, NOW).find((row) => row.id === "new-inbox");
  assert.deepEqual([fresh.name, fresh.group, fresh.pick], ["New inbox folder", "inbox", { kind: "inbox" }]);
  const views = groups(one({ listed: null, inbox: null }), "", new Set(GROUPS));
  assert.deepEqual(byGroup(views), { neither: ["scratch", "folder:/srv/atlas", "folder:~/notes/inbox/2026-11-20-tax-forms",
                                              "folder:~/scratchpad", "folder:~/agents/desk-agent"] });
});

test("Agents cuts after its first four names, the rows of one name never parted, and counts the names left out", () => {
  const names = Array.from({ length: 14 }, (_, at) => agent(`a${String(at).padStart(2, "0")}`,
    { last_started: new Date(Date.UTC(2026, 10, 20, 23 - at)).toISOString() }));
  names[3] = { ...names[3], seats: ["s1", "s2"] };
  const f = one({ agents: answer(names), listed: [] });
  const [view] = groups(f);
  assert.equal(AGENT_CUT, 4);
  assert.deepEqual(ids(view.rows), ["agent:a00", "agent:a01", "agent:a02", "agent:a03:seat:s1", "agent:a03:seat:s2"]);
  assert.equal(view.more, 10);
  assert.equal(moreWords("agent", view.more), "10 more agents");
  assert.equal(groups(f, "", new Set(["agent"]))[0].rows.length, 15);
  assert.equal(view.older, false);
  assert.equal(groups(one({ agents: answer(names, { more: 3 }), listed: [] }))[0].older, true);
});

test("each other group cuts after three rows, keeps the row in force past the cut, and counts the rest", () => {
  const listed = Array.from({ length: 9 }, (_, at) => ({ key: `p${at}`, kind: "project", root: `/srv/p${at}` }));
  const f = one({ listed, places: [], agents: answer([]) });
  const view = groups(f).find((one) => one.group === "project");
  assert.equal(PLACE_CUT, 3);
  assert.deepEqual(ids(view.rows), ["key:p0", "key:p1", "key:p2"]);
  assert.equal(moreWords("project", view.more), "6 more projects");
  const picked = { kind: "project", key: "p7" };
  const kept = groups(f, "", new Set(), picked).find((one) => one.group === "project");
  assert.deepEqual(ids(kept.rows), ["key:p0", "key:p1", "key:p2", "key:p7"]);
  assert.equal(kept.more, 5);
  assert.equal(kept.rows[3].current, true);
});

test("a search reads every group at once and shows every match, with no cut", () => {
  const f = one({ agents: answer([agent("atlas-helper"), agent("planner")]) });
  const views = groups(f, "ATL");
  assert.deepEqual(byGroup(views), { agent: ["agent:atlas-helper"], project: ["key:atlas"] });
  assert.ok(views.every((view) => view.more === 0));
  assert.deepEqual(byGroup(groups(f, "paint")), { inbox: ["inbox:2026-11-25-paint"] });
  assert.equal(oneMiss(groups(f, "zzz"), "zzz"), nothingMatches("zzz"));
  assert.equal(nothingMatches(" zzz "), "Nothing matches “zzz”. Type a folder path to start in that folder.");
  assert.equal(oneMiss(groups(f, "atl"), "atl"), null);
});

test("a typed path is offered first, under Neither, with /, ~ or a Windows drive", () => {
  for (const path of ["/srv/new", "~/work/new", "C:\\work\\new", "D:/work"]) {
    const views = groups(one(), path);
    assert.equal(views[0].group, "neither", path);
    assert.deepEqual(views[0].rows[0].pick, { kind: "folder", path });
    assert.equal(oneOrder(views)[0].id, `typed:${path}`);
  }
  assert.ok(groups(one(), "work").every((view) => view.rows.every((row) => !row.id.startsWith("typed:"))));
});

test("an agent folder is reached through its agent, stands by itself without one, and stays with no agents answer", () => {
  const owner = agent("desk-agent", { project_key: "desk-agent", works: "own", sources: ["agent"] });
  const held = groups(one({ agents: answer([owner]) }), "", new Set(GROUPS))[0];
  assert.deepEqual(ids(held.rows), ["agent:desk-agent", "key:career-strategist"]);
  assert.deepEqual(held.rows[0].agent, { kind: "own", key: "desk-agent", name: "desk-agent" });
  assert.equal(held.rows[0].detail, "own folder");
  assert.deepEqual(held.rows[1].pick, { kind: "project", key: "career-strategist" });
  const failed = groups(one({ agents: null, agentsFailed: true }), "", new Set(GROUPS))[0];
  assert.deepEqual(ids(failed.rows), ["key:desk-agent", "key:career-strategist"]);
  assert.equal(failed.unread, AGENTS_UNREAD);
  assert.equal(groups(one({ agents: null, agentsFailed: false }), "", new Set(GROUPS))[0].rows.length, 2);
});

test("each preset under one name is a row of its own that says which", () => {
  const twoSeats = agent("planner", { seat: "planner", seats: ["planner", "planner-codex"] });
  const twoPresets = agent("crew", { presets: [{ name: "kestrel", project: "kestrel" }, { name: "atlas", project: "atlas" }] });
  const mixed = agent("scout", { seat: "scout", seats: ["scout"], presets: [{ name: "kestrel", project: "kestrel" }] });
  const rows = oneRows(one({ agents: answer([twoSeats, twoPresets, mixed]), listed: [] }), CHOOSE, TIMES, NOW);
  const said = rows.filter((row) => row.group === "agent").map((row) => [row.id, row.which, row.agent]);
  assert.deepEqual(said, [
    ["agent:planner:seat:planner", "seat preset planner", { kind: "seat", seat: "planner", name: "planner" }],
    ["agent:planner:seat:planner-codex", "seat preset planner-codex", { kind: "seat", seat: "planner-codex", name: "planner" }],
    ["agent:crew:project:kestrel", "project preset kestrel in kestrel", { kind: "preset", preset: "kestrel", name: "crew" }],
    ["agent:crew:project:atlas", "project preset atlas in atlas", { kind: "preset", preset: "atlas", name: "crew" }],
    ["agent:scout:seat:scout", "seat preset scout", { kind: "seat", seat: "scout", name: "scout" }],
    ["agent:scout:project:kestrel", "project preset kestrel in kestrel", { kind: "preset", preset: "kestrel", name: "scout" }],
  ]);
  const single = oneRows(one({ agents: answer([agent("solo", { seat: "solo", seats: ["solo"] })]), listed: [] }), CHOOSE, TIMES, NOW);
  assert.deepEqual(single.filter((row) => row.group === "agent").map((row) => [row.id, row.which]), [["agent:solo", ""]]);
});

test("an agent row picks what All agents would start, says a fix or a missing folder, and ticks what the box has on", () => {
  const rows = oneRows(one({
    agents: answer([agent("old", { again: "r9" }), agent("bare"), agent("gone", { seat: "gone", seats: ["gone"], folder_missing: true }),
                    agent("broken", { seat: "broken", seats: ["broken"] }),
                    agent("crew", { presets: [{ name: "kestrel", project: "kestrel" }] })]),
    listed: [], problems: [{ where: "seat.broken", key: null, problem: "bad", hint: "", code: "x", level: "error" }],
    on: { seat: null, preset: "kestrel", name: "crew" },
  }), CHOOSE, TIMES, NOW);
  const of = (id) => rows.find((row) => row.id === id);
  assert.deepEqual(of("agent:old").agent, { kind: "again", request: "r9", name: "old" });
  assert.deepEqual(of("agent:bare").agent, { kind: "name", name: "bare" });
  assert.deepEqual([of("agent:gone").note, of("agent:gone").off], [FOLDER_MISSING, true]);
  assert.deepEqual([of("agent:broken").note, of("agent:broken").off], [NEEDS_FIX, false]);
  assert.deepEqual(rows.filter((row) => row.current).map((row) => row.id), ["agent:crew"]);
});

test("a running agent says so, with the launch Open goes to", () => {
  const holder = running("planner");
  const rows = oneRows(one({ agents: answer([agent("planner", { running: 1, open: "r1" })]), listed: [], running: [holder] }),
                       CHOOSE, TIMES, NOW);
  assert.deepEqual([rows[0].running, rows[0].holder, rows[0].open, rows[0].time], [true, holder, "r1", ""]);
});
