import assert from "node:assert/strict";
import test from "node:test";

import { noRawTimes, timesFor } from "../../../ui/web/src/times.ts";

import { openedStatus, OPENED_WAITING } from "../src/opened.ts";
import { setHarnessNames } from "../src/harness-names.ts";
import { notLaunched, statePath } from "../src/running.ts";
import { boxAddress, boxRoute } from "../../../launcher/web/src/address-model.ts";
import { boxResumeRoute } from "../src/opened.ts";
import { BACK, DETAILS, detailFields, headPath, headView, REFRESH, startedLine } from "../src/transcript.ts";

setHarnessNames({ claude: "Claude Code", codex: "Codex", opencode: "OpenCode" });

// -- fixtures -----------------------------------------------------------------------------------

/** The shared formatter in UTC with a 24-hour clock, so the words are the same in any zone. */
const UTC = timesFor({ zone: "UTC", clock: "24-hour" });
const at = (text) => Date.parse(`${text.replace(" ", "T")}:00Z`) / 1000;

const TODAY = "2026-11-08";
const ID = "0190b000-0000-7000-8000-000000000001";
const TARGET = { harness: "claude", session: ID, agent: null };

const row = (over = {}) => ({
  harness: "claude", session: ID, path: "/root/one.jsonl", changed: at("2026-11-08 08:55"), size: 100, subagents: 2,
  folder: "/home/alice/code/proj-a", started: at("2026-11-08 07:40"), by_program: null, name: null, model: "model-1",
  activity: null, prompt: null, recent: false, ...over,
});
/** `/api/session`'s answer for `fields`' session: its row and what an opened row adds. */
const answer = (fields, over = {}) => ({
  shape: 1, ...fields, subagents: [], more: 0, reply: null, resume: null, today: TODAY, home: "/home/alice", ...over,
});
const read = (value, over = {}) => ({ loading: false, gone: false, failure: null, refused: null, value, ...over });
const head = (value, target = TARGET, over = {}) => headView(target, read(value, over), { times: UTC });
const WINDOW = {
  shape: 1, harness: "claude", session: ID, agent: null, path: "/home/alice/.claude/projects/p/one.jsonl",
  header: { cwd: "/home/alice/code/proj-a", title: "a title the harness made", version: "2.1.314", unknown: [] },
  last_activity: at("2026-11-08 08:55"), turns: 5, has_earlier: false, before: null, ended: "start", records: [],
};

// -- the request --------------------------------------------------------------------------------

test("the header asks for the route's one session as an opened row does, and for no other", () => {
  assert.equal(headPath(TARGET), `api/session?harness=claude&session=${ID}`);
  assert.equal(headPath({ harness: "opencode", session: "ses 1", agent: null }), "api/session?harness=opencode&session=ses+1");
  assert.equal(headPath({ ...TARGET, agent: "a1" }), null);
});

test("an answer for another session does not name this one", () => {
  assert.equal(head(answer(row({ session: `${ID}-fork`, name: "theirs" }))).mode, "plain");
  assert.equal(head(answer(row({ harness: "codex", name: "theirs" }))).name, null);
});

// -- the two lines ------------------------------------------------------------------------------

test("an unnamed session is named by its folder and start, with its harness, model and span under it", () => {
  assert.deepEqual(head(answer(row())), {
    mode: "lines",
    back: { text: "Sessions", route: "" },
    name: "proj-a · started today 07:40",
    where: null,
    facts: "claude · model-1 · today 07:40 to 08:55",
    details: "Details",
    refresh: "Refresh",
    box: null,
    home: "/home/alice",
  });
  assert.deepEqual([BACK, DETAILS, REFRESH], ["Sessions", "Details", "Refresh"]);
});

test("a session with a typed name is named by it, with its folder's last segment beside it", () => {
  const view = head(answer(row({ name: "fix-tooltips" })));
  assert.equal(view.name, "fix-tooltips");
  assert.equal(view.where, "proj-a");
});

test("the name is never the id and never a title the harness made", () => {
  const bare = head(answer(row({ folder: null, started: null, model: null, changed: null })));
  assert.equal(bare.name, "Claude Code session");
  assert.equal(bare.facts, "claude");
  for (const view of [bare, head(answer(row()))]) {
    assert.ok(!JSON.stringify(view).includes(ID));
    assert.ok(!JSON.stringify(view).includes("a title the harness made"));
  }
});

test("the span says each end's day, and a part that was not read is left out", () => {
  const over = (o) => head(answer(row(o))).facts;
  assert.equal(over({ started: at("2026-11-07 22:25"), changed: at("2026-11-08 00:10") }),
               "claude · model-1 · yesterday 22:25 to today 00:10");
  assert.equal(over({ started: at("2026-11-06 21:30"), changed: at("2026-11-06 22:10") }),
               "claude · model-1 · Fri 21:30 to 22:10");
  assert.equal(over({ started: at("2026-10-30 21:30"), changed: at("2026-10-30 22:10") }),
               "claude · model-1 · Oct 30 21:30 to 22:10");
  assert.equal(over({ model: null }), "claude · today 07:40 to 08:55");
  assert.equal(over({ changed: null }), "claude · model-1 · started today 07:40");
  assert.equal(over({ started: null }), "claude · model-1 · last change today 08:55");
});

// -- sessions the list does not hold, and the list on its way --------------------------------------

test("where launcher can resume it a session's transcript links Home's box, and a subagent's does not", () => {
  const view = headView(TARGET, read(answer(row())), { times: UTC, resumable: true });
  assert.deepEqual(view.box, { text: "Resume", route: boxRoute("resume", ID) });
  assert.equal(view.box.route, boxResumeRoute(ID));
  const session = "a/b c";
  const encoded = headView({ ...TARGET, session }, read(answer(row({ session }))), { times: UTC, resumable: true });
  assert.deepEqual(boxAddress(`/m/ui/${encoded.box.route}`), { state: "resume", id: session });
  assert.equal(head(answer(row())).box, null);
  assert.equal(headView({ ...TARGET, agent: "a1" }, read(answer(row())), { times: UTC, resumable: true }).box, null);
  assert.equal(headView(TARGET, null, { times: UTC, resumable: true }).box.route, boxRoute("resume", ID));
});

test("a subagent keeps the viewer's own header, whatever the list holds", () => {
  const view = head(answer(row()), { ...TARGET, agent: "a1" });
  assert.equal(view.mode, "plain");
  assert.deepEqual([view.name, view.facts, view.details], [null, null, null]);
  assert.deepEqual(view.back, { text: "Sessions", route: "" });
});

test("a session the list does not hold keeps the viewer's own header", () => {
  const view = head(null, TARGET, { refused: "the list holds no claude session: a subagent is not in the list" });
  assert.equal(view.mode, "plain");
  assert.deepEqual([view.name, view.facts, view.details], [null, null, null]);
});

test("while the session's facts are on their way neither header is drawn", () => {
  assert.equal(head(null, TARGET, { loading: true }).mode, "waiting");
  assert.equal(head(null).mode, "waiting");
  assert.equal(head(null).back.text, "Sessions");
});

test("facts that could not be read leave the viewer's own header", () => {
  assert.equal(head(null, TARGET, { failure: { status: 500, why: "sessions' page server answered 500" } }).mode, "plain");
  assert.equal(head(null, TARGET, { refused: "sessions' config cannot be read" }).mode, "plain");
  assert.equal(head(null, TARGET, { gone: true }).mode, "plain");
  assert.equal(headView(TARGET, null, { times: UTC }).mode, "plain");
});

test("facts read before a failure still name the session", () => {
  const view = head(answer(row()), TARGET, { failure: { status: 0, why: "no answer from the shell" } });
  assert.equal(view.mode, "lines");
  assert.equal(view.name, "proj-a · started today 07:40");
});

// -- the read of the turns ------------------------------------------------------------------------

test("the turns' read says it is on its way, why it was refused or failed, and nothing once read", () => {
  assert.deepEqual(openedStatus(read(null, { loading: true })), { state: "waiting", line: OPENED_WAITING });
  assert.deepEqual(openedStatus(read(null, { refused: "no claude session nosuch was found (/root: miss)" })),
                   { state: "refused", line: "Moxi couldn't read the session: no claude session nosuch was found (/root: miss)" });
  assert.deepEqual(openedStatus(read(WINDOW, { failure: { status: 500, why: "sessions' page server answered 500" } })),
                   { state: "failed", line: "Moxi couldn't read the session: sessions' page server answered 500" });
  assert.deepEqual(openedStatus(read(null, { gone: true })), { state: "gone", line: "sessions is no longer installed." });
  assert.equal(openedStatus(read(WINDOW)), null);
});

// -- Details --------------------------------------------------------------------------------------

test("Details lists every fact the viewer's header has, the folder worded against the home folder", () => {
  const fields = detailFields(WINDOW, UTC, "/home/alice");
  assert.deepEqual(fields.map((one) => one.name),
                   ["harness", "session", "title", "cwd", "last_activity", "version", "path"]);
  const value = (name) => fields.find((one) => one.name === name).value;
  assert.equal(value("harness"), "Claude Code");
  assert.equal(value("session"), ID);
  assert.equal(value("title"), "a title the harness made");
  assert.equal(value("cwd"), "~/code/proj-a");
  assert.equal(value("version"), "2.1.314");
  assert.equal(value("path"), "/home/alice/.claude/projects/p/one.jsonl");
});

test("Details shows a folder that is not under the home folder, or with no home folder known, as it is", () => {
  const cwd = (answer, home) => detailFields(answer, UTC, home).find((one) => one.name === "cwd").value;
  assert.equal(cwd(WINDOW, "/home/bob"), "/home/alice/code/proj-a");
  assert.equal(cwd(WINDOW, null), "/home/alice/code/proj-a");
  assert.equal(cwd(WINDOW), "/home/alice/code/proj-a");
  assert.equal(cwd({ ...WINDOW, header: { ...WINDOW.header, cwd: null } }, "/home/alice"), "(hidden)");
});

test("Details names a subagent and its parent", () => {
  const fields = detailFields({ ...WINDOW, agent: "a1", header: { ...WINDOW.header, parent: "s0", entrypoint: "cli" } }, UTC, null);
  assert.deepEqual(fields.map((one) => one.name),
                   ["harness", "session", "agent", "title", "cwd", "last_activity", "version", "parent", "entrypoint", "path"]);
});

// -- started by hand ----------------------------------------------------------------------------

test("launcher is asked once for the session, and only its not-launched refusal says by hand", () => {
  assert.equal(statePath("ses 1"), "api/state?session=ses+1");
  const refused = (code) => ({ state: "up", detail: null, sessions: [], refused: { code, row: null, problem: "p", hint: "h" } });
  assert.equal(notLaunched({ status: 200, data: refused("not-launched") }), true);
  for (const answer of [{ status: 200, data: refused("slot-busy") }, { status: 200, data: { state: "up", sessions: [{}], refused: null } },
                        { status: 200, data: { state: "error", detail: "x", sessions: [], refused: null } },
                        { status: 404, data: null }, { status: 0, data: null }, { status: 200, data: "x" }]) {
    assert.equal(notLaunched(answer), false, JSON.stringify(answer));
  }
});

test("the transcript's head and its by-hand line are in the shown zone and clock", () => {
  const kolkata = timesFor({ zone: "Asia/Kolkata", clock: "12-hour" });
  const facts = headView(TARGET, read(answer(row())), { times: kolkata }).facts;
  assert.equal(facts, "claude · model-1 · today 1:10 PM to 2:25 PM");
  noRawTimes(facts, "12-hour");
  const line = startedLine(TARGET, answer(row({ by_program: false })), true, kolkata);
  assert.equal(line, "Started today 1:10 PM in proj-a, by hand");
  noRawTimes(line, "12-hour");
});

test("a session started by hand says when and where at its start, and nothing else does", () => {
  const value = answer(row({ by_program: false }));
  assert.equal(startedLine(TARGET, value, true, UTC), "Started today 07:40 in proj-a, by hand");
  assert.equal(startedLine(TARGET, answer(row({ by_program: false, started: at("2026-11-07 23:10") })), true, UTC),
               "Started yesterday 23:10 in proj-a, by hand");
  assert.equal(startedLine(TARGET, answer(row({ by_program: false, folder: null })), true, UTC), "Started today 07:40, by hand");
  assert.equal(startedLine(TARGET, answer(row({ by_program: false, started: null })), true, UTC), "Started in proj-a, by hand");
  assert.equal(startedLine(TARGET, answer(row({ by_program: false, started: null, folder: "" })), true, UTC), "Started by hand");
  // Launched, not read, a program's, another session's, a subagent: no line.
  assert.equal(startedLine(TARGET, value, false, UTC), null);
  assert.equal(startedLine(TARGET, null, true, UTC), null);
  assert.equal(startedLine(TARGET, answer(row({ by_program: true })), true, UTC), null);
  assert.equal(startedLine(TARGET, answer(row({ by_program: false, session: `${ID}-fork` })), true, UTC), null);
  assert.equal(startedLine({ ...TARGET, agent: "a1" }, value, true, UTC), null);
});

test("a Claude Code session whose head says a person started it gets the by-hand line", () => {
  assert.equal(startedLine(TARGET, answer(row({ by_program: false })), true, UTC), "Started today 07:40 in proj-a, by hand");
});

test("a Claude Code session a program started gets no by-hand line", () => {
  assert.equal(startedLine(TARGET, answer(row({ by_program: true })), true, UTC), null);
});

test("a Claude Code session whose head was not read gets no by-hand line", () => {
  assert.equal(startedLine(TARGET, answer(row({ by_program: null })), true, UTC), null);
});

test("a Codex session launcher refuses gets no by-hand line", () => {
  const target = { harness: "codex", session: ID, agent: null };
  assert.equal(startedLine(target, answer(row({ harness: "codex", by_program: null })), true, UTC), null);
  // Not even if an answer said false: Codex's record says nothing of who started it.
  assert.equal(startedLine(target, answer(row({ harness: "codex", by_program: false })), true, UTC), null);
});

test("an OpenCode session launcher refuses gets no by-hand line", () => {
  const target = { harness: "opencode", session: "ses_1", agent: null };
  assert.equal(startedLine(target, answer(row({ harness: "opencode", session: "ses_1", by_program: null })), true, UTC),
               null);
});

test("an older session's facts are read with the key", () => {
  assert.equal(headPath(TARGET, true), `api/session?harness=claude&session=${ID}&archived=1`);
  assert.equal(headPath({ ...TARGET, agent: "a1" }, true), null);
});
