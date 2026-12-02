import assert from "node:assert/strict";
import test from "node:test";

import {
  addressPath, addressRoute, addressWrite, addsHistoryEntry, FIXED_TABS, historyView, limitAddress, NOTHING_OPEN,
  parseAddress, projectAddress, sameAddress, sessionAddress, sessionOfTab, sessionTabKey, SESSIONS, settled, tabAddress,
  tabOf, UNKNOWN_ADDRESS, withoutTab, withTab,
} from "../src/address-model.ts";

/** Every address the page has, with the piece it opens. */
const KNOWN = [
  ["", { piece: "none" }],
  ["limit/claude/plan/300", { piece: "limit", harness: "claude", limit: "plan", minutes: 300 }],
  ["limit/codex/codex/10080", { piece: "limit", harness: "codex", limit: "codex", minutes: 10080 }],
  ["limit/claude/opus/10080", { piece: "limit", harness: "claude", limit: "opus", minutes: 10080 }],
  ["sessions", { piece: "sessions", harness: null, session: null, agent: null }],
  ["sessions/claude/0190b000-0000-7000-8000-0000000000e1",
   { piece: "sessions", harness: "claude", session: "0190b000-0000-7000-8000-0000000000e1", agent: null }],
  ["sessions/codex/thread-1/a0190b00000000e1",
   { piece: "sessions", harness: "codex", session: "thread-1", agent: "a0190b00000000e1" }],
  ["windows", { piece: "windows" }],
  ["projects", { piece: "projects" }],
  ["folders", { piece: "folders" }],
  ["models", { piece: "models" }],
  ["kinds", { piece: "kinds" }],
  ["prices", { piece: "prices" }],
  ["project/atlas-api", { piece: "project", key: "atlas-api" }],
  ["project/kestrel.web_2", { piece: "project", key: "kestrel.web_2" }],
  ["compare/claude/s1/codex/thread-2",
   { piece: "compare", a: { harness: "claude", session: "s1" }, b: { harness: "codex", session: "thread-2" } }],
];

test("every address opens one piece and is written back as the same address", () => {
  for (const [route, address] of KNOWN) {
    assert.deepEqual(parseAddress(route), address, route);
    assert.equal(addressRoute(address), route);
    assert.equal(addressPath(address), `/m/usage/${route}`);
  }
});

test("slashes around a route, a query and a fragment are not part of it", () => {
  assert.deepEqual(parseAddress("/sessions/"), SESSIONS);
  assert.deepEqual(parseAddress("models?x=1"), { piece: "models" });
  assert.deepEqual(parseAddress("prices#top"), { piece: "prices" });
  assert.deepEqual(parseAddress("/"), NOTHING_OPEN);
});

test("a name with a slash, a space or a percent sign survives the address", () => {
  for (const address of [limitAddress("codex", "a/b c%", 300), sessionAddress("claude", "s/1 %41", "sub agent/2"),
                         sessionAddress("claude", "é", null)]) {
    const route = addressRoute(address);
    assert.deepEqual(parseAddress(route), address, route);
    assert.equal(addressRoute(parseAddress(route)), route);
  }
  assert.equal(addressRoute(limitAddress("codex", "a/b", 300)), "limit/codex/a%2Fb/300");
});

test("a route the page does not have is unknown and opens nothing", () => {
  const unknown = [
    "nope", "limit", "limit/claude", "limit/claude/plan", "limit/claude/plan/0", "limit/claude/plan/0300",
    "limit/claude/plan/5h", "limit/claude/plan/-300", "limit/claude/plan/3e2", "limit/claude/plan/300/more",
    "limit/claude//300", "limit/claude/plan/99999999999999999999",
    "sessions/claude", "sessions/claude/s1/agent/more", "sessions//s1", "sessions/claude/%E0%A4%A",
    "projects/proj-a", "project", "project/a/b", "project//", "models/m-a", "kinds/x", "prices/x", "folders/x", "Sessions", "session",
    "windows/x", "compare", "compare/claude/s1", "compare/claude/s1/codex", "compare/claude/s1/codex/t2/more", "overview",
  ];
  for (const route of unknown) {
    assert.deepEqual(parseAddress(route), { piece: "unknown" }, route);
    assert.equal(addressRoute(parseAddress(route)), "");
  }
});

test("the views the page had before its sections have no address", () => {
  for (const route of ["daily", "terms", "session/0190b000-0000-7000-8000-0000000000e1", "session/s1/agent-1"]) {
    assert.deepEqual(parseAddress(route), { piece: "unknown" }, route);
  }
});

test("projects and folders are one section, named as the install has it", () => {
  assert.deepEqual(settled({ piece: "projects" }, true), { piece: "folders" });
  assert.deepEqual(settled({ piece: "folders" }, true), { piece: "folders" });
  assert.deepEqual(settled({ piece: "folders" }, false), { piece: "projects" });
  assert.deepEqual(settled({ piece: "projects" }, false), { piece: "projects" });
  assert.deepEqual(settled({ piece: "models" }, true), { piece: "models" });
  assert.deepEqual(settled(SESSIONS, true), SESSIONS);
});

test("two addresses are the same when they open the same piece", () => {
  assert.equal(sameAddress(limitAddress("claude", "plan", 300), parseAddress("limit/claude/plan/300")), true);
  assert.equal(sameAddress(limitAddress("claude", "plan", 300), limitAddress("claude", "plan", 10080)), false);
  assert.equal(sameAddress(SESSIONS, sessionAddress("claude", "s1")), false);
  assert.equal(sameAddress({ piece: "none" }, { piece: "unknown" }), false);
});

test("the page rewrites the entry it is on, only when the address is another, only on its own page", () => {
  assert.equal(addressWrite(limitAddress("claude", "plan", 300), "/m/usage/"), "/m/usage/limit/claude/plan/300");
  assert.equal(addressWrite(NOTHING_OPEN, "/m/usage/limit/claude/plan/300"), "/m/usage/");
  assert.equal(addressWrite(SESSIONS, "/m/usage/sessions"), null);
  assert.equal(addressWrite(NOTHING_OPEN, "/m/usage/"), null);
  assert.equal(addressWrite(NOTHING_OPEN, "/m/usage"), "/m/usage/");
  assert.equal(addressWrite(SESSIONS, "/m/ui/"), null);
  assert.equal(addressWrite(SESSIONS, "/m/usagex/"), null);
  assert.equal(addressWrite(SESSIONS, "/"), null);
});

test("each address shows one tab, and each fixed tab opens an address that shows it", () => {
  const shows = [
    [NOTHING_OPEN, "overview"], [limitAddress("claude", "plan", 300), "overview"], [{ piece: "kinds" }, "overview"],
    [UNKNOWN_ADDRESS, "overview"], [{ piece: "windows" }, "windows"], [SESSIONS, "sessions"],
    [projectAddress("atlas-api"), "sessions"], [{ piece: "projects" }, "projects"], [{ piece: "folders" }, "projects"],
    [{ piece: "prices" }, "prices"], [{ piece: "models" }, "prices"],
    [sessionAddress("claude", "s1"), "session:claude/s1"], [sessionAddress("claude", "s1", "a1"), "session:claude/s1"],
    [parseAddress("compare/claude/s1/codex/t2"), "compare"],
  ];
  for (const [address, tab] of shows) assert.equal(tabOf(address), tab, addressRoute(address));
  assert.deepEqual([...FIXED_TABS], ["overview", "windows", "sessions", "projects", "prices"]);
  for (const tab of FIXED_TABS) {
    assert.equal(tabOf(tabAddress(tab, false)), tab);
    assert.equal(tabOf(tabAddress(tab, true)), tab);
  }
  assert.deepEqual(tabAddress("projects", true), { piece: "folders" });
  assert.deepEqual(tabAddress("projects", false), { piece: "projects" });
  assert.deepEqual(tabAddress("overview", false), NOTHING_OPEN);
});

test("a session tab's key names its session, and is read back as it", () => {
  for (const key of [{ harness: "claude", session: "s1" }, { harness: "codex", session: "thread/2 x" }]) {
    assert.deepEqual(sessionOfTab(sessionTabKey(key)), key);
  }
  for (const other of ["overview", "sessions", "compare", "session:", "session:claude", "session:claude/"]) {
    assert.equal(sessionOfTab(other), null, other);
  }
});

test("the open session tabs: a tab opens once at the end, and a closed one gives its place to the next", () => {
  const a = { harness: "claude", session: "a" };
  const b = { harness: "codex", session: "b" };
  const c = { harness: "claude", session: "c" };
  const tabs = withTab(withTab(withTab([], a), b), c);
  assert.deepEqual(tabs, [a, b, c]);
  assert.deepEqual(withTab(tabs, { ...b }), tabs, "an open tab is not added again");
  assert.deepEqual(withoutTab(tabs, b), { tabs: [a, c], next: c });
  assert.deepEqual(withoutTab(tabs, c), { tabs: [a, b], next: b });
  assert.deepEqual(withoutTab([a], a), { tabs: [], next: null });
  assert.deepEqual(withoutTab(tabs, { harness: "claude", session: "z" }), { tabs, next: null });
});

test("a move adds a history entry only from one tab to another, or into a session's subagents", () => {
  const five = limitAddress("claude", "plan", 300);
  const opus = limitAddress("claude", "opus", 10080);
  const first = sessionAddress("claude", "s1");
  const second = sessionAddress("claude", "s2");
  const agent = sessionAddress("claude", "s1", "a1");
  const other = sessionAddress("claude", "s1", "a2");
  const overview = [NOTHING_OPEN, five, opus, { piece: "unknown" }, { piece: "kinds" }];
  // Overview: nothing open, a window's working, Kinds, an address it does not have.
  for (const a of overview) {
    assert.equal(historyView(a), "overview");
    for (const b of overview) assert.equal(addsHistoryEntry(a, b), false, `${addressRoute(a)} -> ${addressRoute(b)}`);
  }
  // Projects and Folders are one tab, Prices and Models one, and a subagent and another
  // of the same session one view.
  assert.equal(addsHistoryEntry({ piece: "projects" }, { piece: "folders" }), false);
  assert.equal(addsHistoryEntry({ piece: "prices" }, { piece: "models" }), false);
  assert.equal(addsHistoryEntry(agent, other), false);
  // Every other move is to another view.
  const views = [NOTHING_OPEN, { piece: "windows" }, SESSIONS, first, agent, second, { piece: "projects" },
                 { piece: "prices" }];
  for (const a of views) {
    for (const b of views) assert.equal(addsHistoryEntry(a, b), a !== b, `${addressRoute(a)} -> ${addressRoute(b)}`);
  }
  for (const a of [five, { piece: "kinds" }]) {
    assert.equal(addsHistoryEntry(a, SESSIONS), true);
    assert.equal(addsHistoryEntry(first, a), true);
    assert.equal(addsHistoryEntry({ piece: "prices" }, a), true);
  }
});

test("a project's address opens Sessions: it is Sessions in history", () => {
  const atlas = projectAddress("atlas-api");
  assert.deepEqual(atlas, { piece: "project", key: "atlas-api" });
  assert.equal(addressPath(atlas), "/m/usage/project/atlas-api");
  assert.equal(historyView(atlas), "sessions");
  assert.equal(addsHistoryEntry(atlas, SESSIONS), false);
  assert.equal(addsHistoryEntry(atlas, NOTHING_OPEN), true);
  assert.equal(sameAddress(atlas, projectAddress("kestrel-web")), false);
  assert.deepEqual(settled(atlas, true), atlas, "only Projects and Folders are settled");
  assert.deepEqual(parseAddress("project/a%2Fb"), { piece: "project", key: "a/b" });
  assert.equal(addressRoute(projectAddress("a/b")), "project/a%2Fb");
  assert.deepEqual(UNKNOWN_ADDRESS, { piece: "unknown" });
});
