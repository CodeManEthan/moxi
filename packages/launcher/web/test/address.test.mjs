import assert from "node:assert/strict";
import test from "node:test";

import {
  boxAddress, boxPath, boxRoute, NOTHING_TO_RESUME, PAST_LABEL, pastLine, resumePlace, resumeWords, sessionRead,
} from "../src/address-model.ts";
import { timesFor } from "../../../ui/web/src/times.ts";
const TIMES = timesFor({ zone: "UTC", clock: "24-hour" });


test("an address is a path under Home, one encoded segment after the state", () => {
  assert.deepEqual(boxAddress("/m/ui/box/resume/sess-1"), { state: "resume", id: "sess-1" });
  assert.deepEqual(boxAddress("/m/ui/box/name/planner"), { state: "name", id: "planner" });
  assert.deepEqual(boxAddress("/m/ui/box/project/billing-export/"), { state: "project", id: "billing-export" });
  const slashed = boxPath("resume", "a/b");
  assert.equal(slashed, "/m/ui/box/resume/a%2Fb");
  assert.deepEqual(boxAddress(slashed), { state: "resume", id: "a/b" });
  assert.equal(boxRoute("name", "a b"), "box/name/a%20b");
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
