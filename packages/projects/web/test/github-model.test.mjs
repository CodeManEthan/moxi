import assert from "node:assert/strict";
import test from "node:test";

import {
  boxShown, CHECK_MAYBE, CHECK_OFF, checkShown, createBody, emptyPick, githubNameRoute, githubSaid, madeLine,
  NOT_CONNECTED, parseCreated, parseGithubAccount, parseGithubName, PUBLIC_UNMARKED, repoLine, shellWord, takenLine,
} from "../src/github-model.ts";

const ACCOUNT = { account: "someone", publicCheck: true };
const where = { asked: false, account: "someone", root: "/home/you/projects/robotics", separator: "/" };
const created = (over = {}) => ({ outcome: "done", value: {
  state: "made", repo: "someone/robotics", url: "https://github.com/someone/robotics", line: "", command: null,
  marked: null, enable: null, lines: [], ...over } });

test("the account's read is parsed, and an empty name is none", () => {
  assert.deepEqual(parseGithubAccount({ account: "someone", public_check: false }),
                   { account: "someone", publicCheck: false });
  assert.deepEqual(parseGithubAccount({ account: null, public_check: true }), { account: null, publicCheck: true });
  assert.equal(parseGithubAccount({ account: "someone" }), null);
  assert.equal(parseGithubAccount(null), null);
});

test("the name's read counts only for the name it was asked for", () => {
  assert.equal(parseGithubName({ name: "robotics", state: "yes" }, "robotics"), "yes");
  assert.equal(parseGithubName({ name: "other", state: "yes" }, "robotics"), null);
  assert.equal(parseGithubName({ name: "robotics", state: "maybe" }, "robotics"), null);
  assert.equal(githubNameRoute("a b"), "api/github-name?name=a+b");
});

test("the box shows only with an account and a Git repo to connect", () => {
  assert.equal(boxShown(ACCOUNT, { create: true, mint: "git", hasGit: null }), true);
  assert.equal(boxShown(ACCOUNT, { create: true, mint: "dir", hasGit: null }), false);
  assert.equal(boxShown(ACCOUNT, { create: false, mint: "git", hasGit: true }), true);
  assert.equal(boxShown(ACCOUNT, { create: false, mint: "git", hasGit: false }), false);
  assert.equal(boxShown(ACCOUNT, { create: false, mint: "git", hasGit: null }), false);
  assert.equal(boxShown({ account: null, publicCheck: true }, { create: true, mint: "git", hasGit: null }), false);
  assert.equal(boxShown(null, { create: true, mint: "git", hasGit: null }), false);
});

test("the box starts off, with Private picked and the check on", () => {
  assert.deepEqual(emptyPick(), { ticked: false, visibility: "private", check: true });
});

test("the check's line shows with Public alone, and only when a package offers it", () => {
  const ticked = { ...emptyPick(), ticked: true };
  assert.equal(checkShown(ACCOUNT, ticked), false);
  assert.equal(checkShown(ACCOUNT, { ...ticked, visibility: "public" }), true);
  assert.equal(checkShown({ ...ACCOUNT, publicCheck: false }, { ...ticked, visibility: "public" }), false);
  assert.equal(checkShown(ACCOUNT, { ...emptyPick(), visibility: "public" }), false);
});

test("the body asks for the check only with Public, the check ticked and offered", () => {
  const ticked = { ...emptyPick(), ticked: true };
  assert.equal(createBody("robotics", emptyPick(), ACCOUNT), null);
  assert.deepEqual(createBody("robotics", ticked, ACCOUNT), { key: "robotics", visibility: "private" });
  assert.deepEqual(createBody("robotics", { ...ticked, visibility: "public" }, ACCOUNT),
                   { key: "robotics", visibility: "public", public_check: true });
  assert.deepEqual(createBody("robotics", { ...ticked, visibility: "public", check: false }, ACCOUNT),
                   { key: "robotics", visibility: "public", public_check: false });
  assert.deepEqual(createBody("robotics", { ...ticked, visibility: "public" }, { ...ACCOUNT, publicCheck: false }),
                   { key: "robotics", visibility: "public", public_check: false });
});

test("the box's lines", () => {
  assert.equal(repoLine("someone", "robotics"), "Makes someone/robotics on GitHub and connects the folder.");
  assert.equal(takenLine("robotics", "yes"),
               "You already have a GitHub repo named robotics. Pick another name, or untick this.");
  assert.equal(takenLine("robotics", "no"), null);
  assert.equal(takenLine("robotics", "unknown"), null);
  assert.equal(takenLine("robotics", null), null);
});

test("an answer out of shape is no answer", () => {
  assert.equal(parseCreated(created().value) !== null, true);
  assert.equal(parseCreated({ ...created().value, lines: [1] }), null);
  assert.equal(parseCreated({ ...created().value, marked: "yes" }), null);
});

test("a repo made with nothing to read is no notice; the mark's lines are", () => {
  assert.deepEqual(githubSaid(created(), "robotics", where), { tone: "ok", lines: [madeLine("robotics")], notices: false });
  const marked = githubSaid(created({ marked: true, lines: ["the list of private names is empty"] }), "robotics",
                            { ...where, asked: true });
  assert.deepEqual(marked.lines, [madeLine("robotics"), "the list of private names is empty"]);
  assert.equal(marked.notices, true);
});

test("each row of what can go wrong, in the form's words", () => {
  const refused = githubSaid(created({ state: "refused", line: "GraphQL: Name already exists on this account",
                                       command: "gh repo create someone/robotics --private" }), "robotics", where);
  assert.deepEqual(refused.lines, [
    "Added robotics. Its GitHub repo wasn't made: GraphQL: Name already exists on this account",
    "To try again: gh repo create someone/robotics --private"]);
  assert.equal(refused.tone, "error");
  const loose = githubSaid(created({ state: "not_connected", command: "git -C /r remote add origin URL" }), "robotics",
                           where);
  assert.deepEqual(loose.lines, [NOT_CONNECTED, "To connect it: git -C /r remote add origin URL"]);
  const late = githubSaid(created({ state: "timeout" }), "robotics", where);
  assert.deepEqual(late.lines, ["Added robotics. GitHub didn't answer in time, so its repo may or may not be there.",
                                "Look at https://github.com/someone/robotics"]);
  const unmarked = githubSaid(created({ marked: false, enable: "moxi publishing enable /r --github someone/robotics" }),
                              "robotics", { ...where, asked: true });
  assert.deepEqual(unmarked.lines, [madeLine("robotics"), PUBLIC_UNMARKED,
                                    "To switch it on: moxi publishing enable /r --github someone/robotics"]);
  const held = githubSaid(created({ state: "connected_already", repo: "owner/name" }), "robotics", where);
  assert.deepEqual(held.lines, ["This folder is connected to owner/name already, so no repo was made."]);
  for (const one of [refused, loose, late, unmarked, held]) assert.equal(one.notices, true);
});

test("a ticked check on a repo not connected or not answered says it isn't on", () => {
  const enable = "moxi publishing enable /r --github someone/robotics";
  for (const state of ["not_connected", "timeout"]) {
    const said = githubSaid(created({ state, marked: false, enable }), "robotics", { ...where, asked: true });
    assert.deepEqual(said.lines.slice(-2), [CHECK_OFF, `To switch it on: ${enable}`]);
  }
});

test("a lost answer may have acted, and the check may or may not be on", () => {
  const lost = githubSaid({ outcome: "unknown", text: "No answer came back" }, "robotics", { ...where, asked: true });
  assert.deepEqual(lost.lines, [
    "Added robotics. GitHub didn't answer in time, so its repo may or may not be there.",
    "Look at https://github.com/someone/robotics", CHECK_MAYBE,
    "To see whether it is on: git -C /home/you/projects/robotics config --get moxi-publishing.public"]);
  assert.equal(lost.notices, true);
  assert.equal(githubSaid({ outcome: "unknown", text: "x" }, "robotics", where).lines.length, 2);
  const refused = githubSaid({ outcome: "refused", code: 422, text: "no such project" }, "robotics", where);
  assert.deepEqual(refused.lines, ["Added robotics. Its GitHub repo wasn't made: no such project"]);
});

test("a path is one word in either shell", () => {
  assert.equal(shellWord("/home/you/x", false), "/home/you/x");
  assert.equal(shellWord("/home/you/my x", false), "'/home/you/my x'");
  assert.equal(shellWord("/home/you/it's", false), "'/home/you/it'\\''s'");
  assert.equal(shellWord("C:\\Users\\you\\it's", true), "'C:\\Users\\you\\it''s'");
  // PowerShell ends a single-quoted string at a typographic quote too: each is doubled.
  assert.equal(shellWord("C:\\Users\\you\\it\u2019s \u2018a\u2019 \u201a\u201b", true),
               "'C:\\Users\\you\\it\u2019\u2019s \u2018\u2018a\u2019\u2019 \u201a\u201a\u201b\u201b'");
  assert.equal(shellWord("/home/you/it\u2019s", false), "'/home/you/it\u2019s'");
});
