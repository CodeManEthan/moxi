import assert from "node:assert/strict";
import test from "node:test";

import { ago, failurePanel, homeBlocks, homeFacts, homeRows, homeSections, mainPiece, pinKinds, refusedSeats, serverView, serverViews } from "../src/views.ts";

const NOW = Date.parse("2026-10-30T12:00:00Z");

const row = (extra) => ({
  module: "fixture", state: "idle", server_id: null, version: null, transport: null, pid: null,
  child: false, log: "/state/ui/log/shell.log", starts: 0, failed_starts: 0, failed_in_row: 0,
  crashes: 0, last_exit: null, last_exit_at: null, last_crash_at: null, reason: null, ...extra,
});

test("times read as how long ago", () => {
  assert.equal(ago("2026-10-30T11:59:30Z", NOW), "just now");
  assert.equal(ago("2026-10-30T11:45:00Z", NOW), "15 min ago");
  assert.equal(ago("2026-10-30T09:00:00Z", NOW), "3 h ago");
  assert.equal(ago(null, NOW), "");
});

test("a running server: its pid, version and transport", () => {
  const view = serverView(row({ state: "running", pid: 41, version: "0.1.0", transport: "unix", child: true, starts: 1 }), NOW);
  assert.equal(view.tone, "ok");
  assert.equal(view.state, "running");
  assert.deepEqual(view.lines.map((line) => line.text),
                   ["pid 41, version 0.1.0, over a private socket", "1 start since the shell started"]);
});

test("an idle server, and one that crashed within the hour", () => {
  assert.equal(serverView(row({}), NOW).tone, "off");
  const view = serverView(row({ starts: 2, crashes: 1, last_exit: -9, last_exit_at: "2026-10-30T11:50:00Z",
                                last_crash_at: "2026-10-30T11:50:00Z" }), NOW);
  assert.equal(view.tone, "warn");
  const text = view.lines.map((line) => line.text);
  assert.ok(text.includes("2 starts, 1 crash since the shell started"));
  assert.ok(text.includes("last exited with code -9, 10 min ago"));
  assert.ok(text.includes("crashed 10 min ago"));
  assert.ok(text.includes("log: /state/ui/log/shell.log"));
  // An hour later the crash is no longer a warning.
  assert.equal(serverView(row({ crashes: 1, last_crash_at: "2026-10-30T10:30:00Z" }), NOW).tone, "off");
});

test("one or two failed starts are no warning, and three in a row fail, as the doctor reads them", () => {
  for (const n of [1, 2]) {
    // Inside the 10 s wait before the next try, and after it.
    const failed = serverView(row({ state: "failed", reason: "exited 3 before ready", failed_starts: n, failed_in_row: n, starts: n }), NOW);
    assert.equal(failed.tone, "off");
    assert.equal(failed.state, "not running");
    assert.equal(failed.lines[0].text, "The last start failed: exited 3 before ready");
    assert.ok(failed.lines.every((line) => line.tone === null));
    const later = serverView(row({ failed_starts: n, failed_in_row: n, starts: n }), NOW);
    assert.equal(later.tone, "off");
    assert.equal(later.state, "not running");
  }
  assert.equal(serverView(row({ state: "failed", failed_starts: 1, failed_in_row: 1, starts: 1 }), NOW).lines[0].text,
               "The last start failed.");
  const thrice = serverView(row({ failed_starts: 3, failed_in_row: 3, starts: 3 }), NOW);
  assert.equal(thrice.tone, "fail");
  assert.ok(thrice.lines.some((line) => line.text === "the last 3 starts failed"));
  const failing = serverView(row({ state: "failed", reason: "exited 3 before ready", failed_starts: 3, failed_in_row: 3, starts: 3 }), NOW);
  assert.equal(failing.tone, "fail");
});

test("a server draining for another version says it restarts", () => {
  const view = serverView(row({ state: "draining", pid: 5, version: "0.1.0" }), NOW);
  assert.equal(view.tone, "warn");
  assert.equal(view.state, "restarting");
});

test("the servers block's rows come by module name, and a bad value gives none", () => {
  const views = serverViews({ servers: [row({ module: "zeta" }), row({ module: "alpha" }), { nope: 1 }] }, NOW);
  assert.deepEqual(views.map((view) => view.module), ["alpha", "zeta"]);
  assert.deepEqual(serverViews(null, NOW), []);
  assert.deepEqual(serverViews({ servers: "x" }, NOW), []);
});

const mod = (name, extra = {}) => ({
  name, state: "present", reason: "", version: "0.1.0", summary: "", page: true, mounted: true,
  export_error: null, components: [], refused: [], ...extra,
});

const block = (name, extra = {}) => ({ name, title: name, doc: "", place: "block", home: true, contract: 1,
                                      home_as: null, order: null, ...extra });

test("a module's blocks: those that ask for home and have no seat on Home, by name", () => {
  const blocks = homeBlocks([
    mod("fixture", { components: [block("page", { home: false, place: "page" }), block("today"), block("later"),
                                  block("one", { place: "inline" }), block("line", { home_as: "row", order: 100 }),
                                  block("box", { home_as: "main", order: 10 }),
                                  block("facts", { home_as: "facts", about: "session" })] }),
    mod("gone", { state: "broken", components: [block("x")] }),
  ]);
  assert.deepEqual(blocks.map((item) => `${item.module}.${item.name}`), ["fixture.later", "fixture.today"]);
});

test("a block that announces a kind of pin is no block of the Modules page", () => {
  const blocks = homeBlocks([mod("fixture", { components: [block("today"), block("rounds", { pin_kind: "round" })] })]);
  assert.deepEqual(blocks.map((item) => `${item.module}.${item.name}`), ["fixture.today"]);
});

test("the kinds of pin: present modules' blocks by module, then name, the first of a kind standing", () => {
  const pin = (name, kind, extra = {}) => block(name, { home: false, pin_kind: kind, ...extra });
  const kinds = pinKinds([
    mod("zeta", { components: [pin("b-rows", "round", { icon: "start" }), pin("a-rows", "note")] }),
    mod("alpha", { components: [pin("work", "work-session", { title: "Work sessions", icon: "Not An Icon" }),
                                block("plain"), pin("inline", "lane", { place: "inline" }), pin("empty", "")] }),
    mod("gone", { state: "broken", components: [pin("x", "ghost")] }),
    mod("beta", { components: [pin("again", "round", { icon: "done" })] }),
  ]);
  assert.deepEqual(kinds, [
    { kind: "work-session", module: "alpha", name: "work", title: "Work sessions", icon: "" },
    { kind: "round", module: "beta", name: "again", title: "again", icon: "done" },
    { kind: "note", module: "zeta", name: "a-rows", title: "a-rows", icon: "" },
  ]);
  assert.deepEqual(pinKinds([]), []);
});

test("Home's rows: present modules' row components by order, then module and name", () => {
  const row = (name, order) => block(name, { home_as: "row", order });
  const rows = homeRows([
    mod("zeta", { components: [row("b", 100), row("a", 100), block("plain")] }),
    mod("alpha", { components: [row("late", 900), row("tie", 100), row("unranked", null)] }),
    mod("gone", { state: "broken", components: [row("x", 1)] }),
    mod("odd", { components: [block("inline", { home_as: "row", order: 1, place: "inline" }),
                              block("shy", { home_as: "row", order: 1, home: false })] }),
  ]);
  assert.deepEqual(rows.map((item) => `${item.module}.${item.name}:${item.order}`),
                   ["alpha.tie:100", "zeta.a:100", "zeta.b:100", "alpha.unranked:500", "alpha.late:900"]);
  assert.equal(rows[0].title, "tie");
});

test("a row keeps the kind of thing it takes facts about, and a main piece never has one", () => {
  const rows = homeRows([mod("one", { components: [
    block("sessions", { home_as: "row", order: 1, about: "session" }), block("lanes", { home_as: "row", order: 2, about: "harness" }),
    block("plain", { home_as: "row", order: 3 }), block("odd", { home_as: "row", order: 4, about: "project" }),
  ] })]);
  assert.deepEqual(rows.map((item) => [item.name, item.about]),
                   [["sessions", ["session"]], ["lanes", ["harness"]], ["plain", []], ["odd", []]]);
  assert.deepEqual(mainPiece([mod("one", { components: [block("box", { home_as: "main", about: "session" })] })]).about, []);
});

test("about as a list keeps its kinds of key in order, once each, and nothing else", () => {
  const rows = homeRows([mod("one", { components: [
    block("both", { home_as: "row", order: 1, about: ["session", "harness"] }),
    block("odd", { home_as: "row", order: 2, about: ["harness", "project", "harness"] }),
  ] })]);
  assert.deepEqual(rows.map((item) => item.about), [["session", "harness"], ["harness"]]);
});

test("the desk's sections: present modules' section components by order, each with its section", () => {
  const sections = homeSections([
    mod("launcher", { components: [block("boxes", { home_as: "tools", order: 10, about: ["harness", "session"] }),
                                   block("log", { home_as: "log", order: 999 }), block("line", { home_as: "row", order: 1 })] }),
    mod("agents", { components: [block("pins", { home_as: "agents", order: 10 })] }),
    mod("gone", { state: "broken", components: [block("x", { home_as: "projects", order: 1 })] }),
  ]);
  assert.deepEqual(sections.map((item) => `${item.module}.${item.name}:${item.as}:${item.about.join("+")}`),
                   ["agents.pins:agents:", "launcher.boxes:tools:harness+session", "launcher.log:log:"]);
  assert.deepEqual(homeRows([mod("launcher", { components: [block("boxes", { home_as: "tools" })] })]), []);
});

test("refused seats: the refused rows and sections of present modules, by their title or their module", () => {
  const refused = (name, home_as, title = null) => ({ name, reason: "no", title, home_as });
  assert.deepEqual(refusedSeats([
    mod("comms", { refused: [refused("mail", "row", "Comms"), refused("boxes", "tools"), refused("facts", "facts", "F"),
                             refused("plain", null, "Plain"), { name: "old", reason: "no" }] }),
    mod("gone", { state: "broken", refused: [refused("x", "row", "X")] }),
  ]), [{ key: "comms.mail", module: "comms", title: "Comms" }, { key: "comms.boxes", module: "comms", title: "comms" }]);
});

test("Home's facts components: present modules' by order, then module and name, each with what it is about", () => {
  const facts = (name, order, about = "session") => block(name, { home_as: "facts", order, about });
  const seats = homeFacts([
    mod("turns", { components: [facts("session-facts", 100), block("row", { home_as: "row", about: "session" })] }),
    mod("sessions", { components: [facts("session-facts", 100), facts("unsaid", 1, null), facts("odd", 1, "project")] }),
    mod("lanes", { components: [facts("harness-facts", 50, "harness"), facts("shy", 1, "harness")] }),
    mod("gone", { state: "broken", components: [facts("x", 1)] }),
  ].map((one) => (one.name === "lanes"
    ? { ...one, components: one.components.map((comp) => (comp.name === "shy" ? { ...comp, home: false } : comp)) } : one)));
  assert.deepEqual(seats.map((item) => `${item.module}.${item.name}:${item.order}:${item.about}`),
                   ["lanes.harness-facts:50:harness", "sessions.session-facts:100:session", "turns.session-facts:100:session"]);
  assert.deepEqual(homeRows([mod("turns", { components: [facts("session-facts", 1)] })]), []);
});

test("the main piece: the lowest order among present modules, ties by module name", () => {
  const main = (name, order) => block(name, { home_as: "main", order });
  assert.equal(mainPiece([mod("ui", { components: [block("servers")] })]), null);
  const piece = mainPiece([
    mod("zeta", { components: [main("box", 10)] }),
    mod("alpha", { components: [main("box", 10), main("big", 40)] }),
    mod("gone", { state: "broken", components: [main("first", 1)] }),
  ]);
  assert.deepEqual([piece.module, piece.name, piece.order], ["alpha", "box", 10]);
});


test("the error panel for a start that failed names the exit and the log", () => {
  const panel = failurePanel("fixture", 502, { error: "start", module: "fixture", exit: 3, log: "/state/ui/log/shell.log" });
  assert.equal(panel.title, "fixture's page server did not start");
  assert.deepEqual(panel.lines, ["It exited with code 3.", "Its log: /state/ui/log/shell.log",
                                 "The next try is at the first request after 10 s."]);
  const silent = failurePanel("fixture", 502, { error: "start", module: "fixture", exit: null, log: "/l" });
  assert.equal(silent.lines[0], "It gave no ready line within 10 s and was stopped.");
  assert.equal(failurePanel("fixture", 504, { error: "timeout", module: "fixture" }).title,
               "fixture's page server is not answering");
  assert.equal(failurePanel("fixture", 0, null).title, "No answer from the shell");
  assert.equal(failurePanel("fixture", 404, null), null);
});
