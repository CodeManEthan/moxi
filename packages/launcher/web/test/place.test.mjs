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
