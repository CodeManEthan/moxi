import assert from "node:assert/strict";
import test from "node:test";

import {
  agentPlace, boxAddress, boxPath, boxRoute, COPY_OWN, conflictWords, isSheetAddress, launchRead, missingWords,
  NOTHING_TO_RESUME, PAST_LABEL, pastLine, pastRan, presetsWhy, resumePlace, resumeWords, sessionRead, sheetOf,
  unreadWords,
} from "../src/address-model.ts";
import { againRun, againWords, parseRecent, RUN_AGAIN, sameAnswer } from "../src/recent-model.ts";
import { timesFor } from "../../../ui/web/src/times.ts";
const TIMES = timesFor({ zone: "UTC", clock: "24-hour" });


test("an address is a path under Home with tilde escapes", () => {
  assert.deepEqual(boxAddress("/m/ui/box/resume/sess-1"), { state: "resume", id: "sess-1" });
  assert.deepEqual(boxAddress("/m/ui/box/name/planner"), { state: "name", id: "planner" });
  assert.deepEqual(boxAddress("/m/ui/box/project/billing-export/"), { state: "project", id: "billing-export" });
  const slashed = boxPath("resume", "a/b");
  assert.equal(slashed, "/m/ui/box/resume/a~2Fb");
  assert.deepEqual(boxAddress(slashed), { state: "resume", id: "a/b" });
  assert.equal(boxRoute("name", "a b"), "box/name/a~20b");
  assert.equal(boxAddress("/m/ui/"), null);
  assert.equal(boxAddress("/m/ui/box/resume"), null);
  assert.equal(boxAddress("/m/ui/box/other/sess-1"), null);
  assert.equal(boxAddress("/m/ui/box/resume/a/b"), null);
  assert.equal(boxAddress("/m/ui/box/resume/%"), null);
  assert.equal(boxAddress("/m/launcher/box/resume/sess-1"), null);
});

test("a resume address reads that one session, and its button says where the resume runs", () => {
  assert.equal(sessionRead("a/b"), "api/sessions?session=a%2Fb");
  assert.equal(NOTHING_TO_RESUME, "Nothing to resume");
  assert.equal(resumeWords("slot", "3"), "Resume in slot 3");
  assert.equal(resumeWords("slot", null), "Resume in a slot");
  assert.equal(resumeWords("terminal", null), "Copy resume");
  assert.equal(resumeWords("headless", null), "Resume");
});

test("a resume address puts the line on the session's project, or its folder, and applies no preset", () => {
  const project = { project_key: "billing-export", cwd: "/work/billing-export/docs" };
  assert.deepEqual(resumePlace(project, true), { kind: "project", key: "billing-export" });
  assert.deepEqual(resumePlace(project, false), { kind: "folder", path: "/work/billing-export/docs" });
  assert.deepEqual(resumePlace({ project_key: null, cwd: "/work/notes" }, true),
                   { kind: "folder", path: "/work/notes" });
  assert.deepEqual(resumePlace({ project_key: null, cwd: "" }, false), { kind: "folder", path: "~" });
});

test("the box on a resume address names its session: harness, where, name, place and when it last ran", () => {
  const now = Date.parse("2026-11-08T12:00:00Z") / 1000;
  const entry = { harness: "claude", target: "slot", slot: "3", identity: "planner", project_key: "billing-export",
                  cwd: "/home/you/work/billing-export", created_at: "2026-11-08T07:40:00Z" };
  const words = (past, projects = true) => pastLine("sess-1", past, { projects, home: "/home/you", times: TIMES, now });
  assert.equal(PAST_LABEL, "Session");
  assert.equal(words(entry), "claude · slot 3 · planner · billing-export · ran 07:40");
  assert.equal(words(entry, false), "claude · slot 3 · planner · ~/work/billing-export · ran 07:40");
  assert.equal(words({ ...entry, target: "terminal", slot: null, identity: null, project_key: null,
                       created_at: "2026-11-01T07:40:00Z" }),
               "claude · terminal · ~/work/billing-export · ran Nov 1");
  assert.equal(words({ ...entry, cwd: "", project_key: null, created_at: "" }), "claude · slot 3 · planner");
  assert.equal(words(null), "sess-1");
});

test("every state parses and builds back to the same address", () => {
  const cases = [
    ["again", "req-1", null], ["edit-helper", "tidy", null], ["edit-preset", "crew", null],
    ["edit-seat", "planner", null], ["name", "planner", null], ["new", "helper", null],
    ["new", "helper", "tidy"], ["new", "project-preset", null], ["preset", "crew", null],
    ["preset", "crew", "planner"], ["project", "billing-export", null], ["resume", "sess-1", null],
    ["seat", "planner", null],
  ];
  for (const [state, id, more] of cases) {
    const path = boxPath(state, id, more);
    assert.equal(path, `/m/ui/${boxRoute(state, id, more)}`);
    const read = boxAddress(path);
    assert.equal(read.state, state, path);
    assert.equal(read.id, id, path);
    const back = state === "preset" ? read.name ?? null : state === "new" ? read.from ?? null : null;
    assert.equal(back, more, path);
    assert.equal(boxPath(read.state, read.id, back), path);
    assert.deepEqual(boxAddress(`${path}/`), read, `${path}/`);
  }
  assert.equal(boxRoute("new", "helper", "tidy"), "box/new/helper/tidy");
  assert.equal(boxRoute("seat", "planner", "ignored"), "box/seat/planner");
});

test("each part of a box address escapes UTF-8 bytes and round-trips", () => {
  const id = "A_Z-9.0:/ ~%é";
  const escaped = "A_Z-9.0~3A~2F~20~7E~25~C3~A9";
  const seat = boxPath("seat", id);
  assert.equal(seat, `/m/ui/box/seat/${escaped}`);
  assert.deepEqual(boxAddress(seat), { state: "seat", id });
  const preset = boxPath("preset", id, "ops:2 ~3A");
  assert.equal(preset, `/m/ui/box/preset/${escaped}:ops~3A2~20~7E3A`);
  assert.deepEqual(boxAddress(preset), { state: "preset", id, name: "ops:2 ~3A" });
  assert.deepEqual(boxAddress(boxPath("preset", id)), { state: "preset", id });
  const copy = boxPath("new", "helper", id);
  assert.equal(copy, `/m/ui/box/new/helper/${escaped}`);
  assert.deepEqual(boxAddress(copy), { state: "new", id: "helper", from: id });
  assert.equal(boxRoute("name", "!'()*"), "box/name/~21~27~28~29~2A");
  for (const dot of [".", ".."]) {
    const path = new URL(boxPath("seat", dot), "http://localhost").pathname;
    assert.deepEqual(boxAddress(path), { state: "seat", id: dot });
  }
});

test("box addresses read legacy percent escapes and a tilde without two hex digits", () => {
  for (const state of ["name", "project", "resume"]) {
    assert.deepEqual(boxAddress(`/m/ui/box/${state}/caf%C3%A9%2Fa~xy`), { state, id: "café/a~xy" });
  }
  assert.deepEqual(boxAddress("/m/ui/box/preset/crew:ops%3A2"), { state: "preset", id: "crew", name: "ops:2" });
  assert.deepEqual(boxAddress("/m/ui/box/preset/crew:ops:2"), { state: "preset", id: "crew", name: "ops:2" });
});

test("an address that does not decode, or is cut wrong, is no address", () => {
  for (const path of ["/m/ui/box/seat/%", "/m/ui/box/again/%E0%A4%A", "/m/ui/box/new/helper/%",
                      "/m/ui/box/seat", "/m/ui/box/seat/a/b", "/m/ui/box/new/seat", "/m/ui/box/new/project-preset/x",
                      "/m/ui/box/new", "/m/ui/box/new/helper//", "/m/ui/box/seat/~FF",
                      "/m/ui/box/preset/crew:~C3", "/m/ui/box/new/helper/~C0~AF", "/m/ui/box/seat?id=a",
                      "/m/ui/box/preset/:x", "/m/ui/box/preset/crew:", "/m/ui/box/nope/x"]) {
    assert.equal(boxAddress(path), null, path);
  }
});

test("a preset address that can't be followed says why", () => {
  assert.equal(missingWords("seat", "planner"), "No seat preset is named planner.");
  assert.equal(missingWords("project", "crew"), "No project preset is named crew.");
  assert.equal(missingWords("helper", "tidy"), "No helper is named tidy.");
  assert.equal(unreadWords("line 3: bad value."), "The presets could not be read: line 3: bad value.");
  const up = { state: "up", detail: null, presets: [], problems: [] };
  assert.equal(presetsWhy(200, up), null);
  assert.equal(presetsWhy(500, null), "the page server answered 500");
  assert.equal(presetsWhy(200, { ...up, state: "error", detail: "no file" }), "no file");
  const file = { where: "file", key: null, problem: "the file is not TOML", hint: "", code: "toml", level: "error" };
  const other = { ...file, where: "seat.a", problem: "a bad row" };
  assert.equal(presetsWhy(200, { ...up, problems: [other] }), null);
  assert.equal(presetsWhy(200, { ...up, problems: [other, file] }), "the file is not TOML");
});

test("a name no seat has, held by an agent's project, puts the line on that project", () => {
  const listed = [{ key: "scout", kind: "agent", root: "/work/scout" }, { key: "kestrel", kind: "project", root: "/work/k" }];
  assert.deepEqual(agentPlace(listed, "scout"), { kind: "project", key: "scout" });
  assert.equal(agentPlace(listed, "kestrel"), null);
  assert.equal(agentPlace(null, "scout"), null);
});

const child = (name, extra = {}) => ({
  name, origin: "launcher", user: false, shadows: null, from: null, attachments: 0, values: [], copy: [], edit: [],
  ...extra,
});
const PRESETS = [{ kind: "seat", name: "planner", harness: null, values: [] },
                 { kind: "project", name: "crew", harness: null, values: [] }];
const CHILDREN = [child("tidy"), child("mine", { origin: "user", user: true }),
                  child("twice", { origin: "conflict: alpha, beta" })];

test("a sheet address opens the sheet it names, the box beside it applying nothing", () => {
  const open = (path) => sheetOf(boxAddress(path), PRESETS, CHILDREN);
  assert.deepEqual(open("/m/ui/box/edit-seat/planner"), { open: "edit", kind: "seat", name: "planner" });
  assert.deepEqual(open("/m/ui/box/edit-preset/crew"), { open: "edit", kind: "project", name: "crew" });
  assert.deepEqual(open("/m/ui/box/new/project-preset"), { open: "new" });
  assert.deepEqual(open("/m/ui/box/new/helper"), { open: "new-child" });
  assert.deepEqual(open("/m/ui/box/edit-helper/tidy"), { open: "child", summary: CHILDREN[0], mode: "edit" });
  assert.deepEqual(open("/m/ui/box/edit-helper/mine"), { open: "child", summary: CHILDREN[1], mode: null });
  assert.deepEqual(open("/m/ui/box/new/helper/tidy"), { open: "child", summary: CHILDREN[0], mode: "copy" });
  for (const path of ["/m/ui/box/edit-seat/x", "/m/ui/box/new/helper/x", "/m/ui/box/new/project-preset"]) {
    assert.equal(isSheetAddress(boxAddress(path)), true, path);
  }
  for (const path of ["/m/ui/box/seat/planner", "/m/ui/box/again/req-1", "/m/ui/box/name/x"]) {
    assert.equal(isSheetAddress(boxAddress(path)), false, path);
    assert.equal(sheetOf(boxAddress(path), PRESETS, CHILDREN), null, path);
  }
  assert.equal(isSheetAddress(null), false);
});

test("a sheet address whose preset or helper is not there, or can't be opened, says why", () => {
  const open = (path) => sheetOf(boxAddress(path), PRESETS, CHILDREN);
  assert.deepEqual(open("/m/ui/box/edit-seat/crew"), { open: "none", note: "No seat preset is named crew." });
  assert.deepEqual(open("/m/ui/box/edit-preset/planner"), { open: "none", note: "No project preset is named planner." });
  assert.deepEqual(open("/m/ui/box/edit-helper/gone"), { open: "none", note: "No helper is named gone." });
  assert.deepEqual(open("/m/ui/box/new/helper/gone"), { open: "none", note: "No helper is named gone." });
  assert.deepEqual(open("/m/ui/box/edit-helper/twice"),
                   { open: "none", note: "The helper twice can't be opened: conflict: alpha, beta." });
  assert.equal(conflictWords("twice", "conflict: alpha, beta."), "The helper twice can't be opened: conflict: alpha, beta.");
  assert.deepEqual(open("/m/ui/box/new/helper/twice").open, "none");
  assert.deepEqual(open("/m/ui/box/new/helper/mine"), { open: "none", note: COPY_OWN });
  assert.equal(COPY_OWN, "Only a helper that comes with a module can be copied.");
});

test("an earlier launch's address reads that launch's entry, and its button says where a press runs it", () => {
  assert.equal(launchRead("req/1 a:b"), "api/sessions?request=req%2F1%20a%3Ab");
  assert.deepEqual(pastRan({ target: "slot", slot: "3" }), { target: "slot", slot: 3 });
  assert.deepEqual(pastRan({ target: "headless", slot: null }), { target: "headless", slot: null });
  const request = { seat: null, project_preset: null, values: [], leave_out: [], off_posture: false };
  const words = (run) => againWords(againRun(run, request));
  assert.equal(words({ target: "slot", slot: 3 }), `${RUN_AGAIN} in slot 3`);
  assert.equal(words({ target: "slot", slot: null }), "Run again in a new slot");
  assert.equal(words({ target: "headless" }), "Run again headless");
  assert.equal(words({ target: "terminal" }), "Copy command");
  const onAcp = { ...request, values: [{ name: "target", value: "acp", items: null }] };
  assert.equal(againWords(againRun({ target: "slot", slot: 3 }, onAcp)), "Run again on the Sessions page");
});

test("an answer read again is the one drawn only when it says the same", () => {
  const up = (prompt) => ({
    state: "up", refused: null,
    request: { seat: "planner", project_preset: null, values: [{ name: "prompt", value: prompt }], leave_out: [],
               off_posture: false },
    shows: { harness: "claude", model: "opus", effort: null, prompt, cwd: "/home/you/w", project_key: null,
             off_posture: [], danger: [], not_offered: [] },
  });
  assert.equal(sameAnswer(parseRecent(up("tidy")), parseRecent(up("tidy"))), true);
  assert.equal(sameAnswer(parseRecent(up("tidy")), parseRecent(up("tidy up"))), false);
  const refused = parseRecent({ state: "up", refused: { problem: "gone", hint: "" } });
  assert.equal(sameAnswer(refused, parseRecent(up("tidy"))), false);
});
