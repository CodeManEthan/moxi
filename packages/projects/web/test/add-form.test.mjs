import assert from "node:assert/strict";
import test from "node:test";

import {
  defaultShown, drawnAsTick, emptyForm, filledLine, folderNameLine, folderNameRefused, keyOf, lastPart, makesLine,
  NAME_RULE, nameRefused, newNameLine, otherNameLine, parentLine, parseNewDir, PARENT_MISSING, PICK_PARENT, rootOf,
  shownForm, wholePath,
} from "../src/views.ts";

const KINDS = {
  found: [{ name: "project", doc: "code", module: "projects", mint: "git" },
          { name: "topic", doc: "a subject", module: "notes", mint: "dir" },
          { name: "shelf", doc: "made elsewhere", module: "shelves", mint: "refuse" }],
  broken: [],
};
const said = (over = {}) => ({ path: "/w/robotics", exists: false, is_empty: null, key: "robotics", taken: false,
                               ...over });
const fresh = (over = {}) => ({ ...emptyForm("project", "~/projects"), ...over });
const had = (over = {}) => ({ ...emptyForm("project"), create: false, ...over });

test("the form opens on a new folder in the parent it is given", () => {
  const form = emptyForm("project", "~/projects");
  assert.equal(form.create, true);
  assert.equal(form.parent, "~/projects");
  assert.equal(emptyForm("project").parent, "");
});

test("rootOf joins the parent and the name with the server's separator, none after one", () => {
  assert.equal(rootOf(fresh({ name: "robotics" }), "/"), "~/projects/robotics");
  assert.equal(rootOf(fresh({ parent: "C:\\Users\\you\\projects", name: "robotics" }), "\\"),
               "C:\\Users\\you\\projects\\robotics");
  assert.equal(rootOf(fresh({ parent: "D:\\", name: "robotics" }), "\\"), "D:\\robotics");
  assert.equal(rootOf(fresh({ parent: "/", name: "robotics" }), "/"), "/robotics");
  assert.equal(rootOf(fresh({ parent: "~/projects/", name: " robotics " }), "/"), "~/projects/robotics");
  assert.equal(rootOf(fresh({ parent: "~\\projects", name: "robotics" }), "\\"), "~\\projects\\robotics");
  assert.equal(rootOf(fresh({ parent: "", name: "robotics" }), "/"), "");
  assert.equal(rootOf(fresh({ name: "  " }), "/"), "");
  assert.equal(rootOf(had({ folder: "~/code/x", name: "robotics" }), "/"), "~/code/x");
});

test("keyOf is the different name, else the new folder's name, else the folder's last part", () => {
  assert.equal(keyOf(fresh({ name: " robotics " })), "robotics");
  assert.equal(keyOf(fresh({ name: "robotics", otherName: " robo " })), "robo");
  assert.equal(keyOf(had({ folder: "~/code/finch-scripts/" })), "finch-scripts");
  assert.equal(keyOf(had({ folder: "C:\\code\\finch" })), "finch");
  assert.equal(keyOf(had({ folder: "" })), "");
  assert.equal(lastPart("/a/b\\c"), "c");
});

test("a kind whose folder can't be made is never a new folder", () => {
  assert.equal(shownForm(fresh({ kind: "shelf" }), KINDS).create, false);
  assert.equal(shownForm(fresh(), KINDS).create, true);
  assert.equal(shownForm(fresh(), null).create, true);
});

test("make this my default shows for a whole path that isn't the saved one", () => {
  assert.equal(defaultShown(fresh({ parent: "~/projects" }), null, "/home/you"), true);
  assert.equal(defaultShown(fresh({ parent: "~/projects" }), "/home/you/projects", "/home/you"), false);
  assert.equal(defaultShown(fresh({ parent: "/home/you/projects" }), "/home/you/projects", "/home/you"), false);
  assert.equal(defaultShown(fresh({ parent: "~/elsewhere" }), "/home/you/projects", "/home/you"), true);
  assert.equal(defaultShown(fresh({ parent: "projects" }), null, "/home/you"), false);
  assert.equal(defaultShown(fresh({ parent: "" }), null, "/home/you"), false);
  assert.equal(defaultShown(had({ parent: "~/projects" }), null, "/home/you"), false);
  for (const path of ["/srv", "~", "~\\code", "D:\\", "d:/work", "\\\\server\\share"]) assert.ok(wholePath(path), path);
  for (const path of ["code", "~you/x", "D:", "./x"]) assert.ok(!wholePath(path), path);
});

test("the parent's line asks for one while it is empty, and says a missing one is made too", () => {
  assert.equal(parentLine(fresh({ parent: " " }), null), PICK_PARENT);
  assert.equal(parentLine(fresh(), said({ exists: false })), PARENT_MISSING);
  assert.equal(parentLine(fresh(), said({ exists: true })), null);
  assert.equal(parentLine(fresh(), said({ exists: null })), null);
  assert.equal(parentLine(fresh(), null), null);
});

test("the second line under the name says what is made, for the kind", () => {
  assert.equal(makesLine(fresh({ name: "robotics" }), KINDS, "/"), "Makes ~/projects/robotics, with a Git repo in it.");
  assert.equal(makesLine(fresh({ name: "robotics", kind: "topic" }), KINDS, "/"), "Makes ~/projects/robotics.");
  assert.equal(makesLine(fresh(), KINDS, "/"), null);
});

test("a new folder there already with files in it holds the add; an empty one or no answer doesn't", () => {
  const form = fresh({ name: "robotics" });
  assert.equal(filledLine(form, said({ exists: true, is_empty: false }), "~/projects/robotics"),
               "~/projects/robotics is there already, with files in it.");
  assert.equal(filledLine(form, said({ exists: true, is_empty: true }), "~/projects/robotics"), null);
  assert.equal(filledLine(form, said({ exists: true, is_empty: null }), "~/projects/robotics"), null);
  assert.equal(filledLine(form, said({ exists: false }), "~/projects/robotics"), null);
});

test("a new folder's name that can't be used, and one that is taken", () => {
  assert.equal(newNameLine(fresh({ name: "my robots" }), null, []), NAME_RULE);
  assert.equal(newNameLine(fresh({ name: "-x" }), null, []), NAME_RULE);
  assert.equal(newNameLine(fresh({ name: "x." }), null, []), NAME_RULE);
  assert.equal(newNameLine(fresh({ name: "con" }), said({ key: null }), []), NAME_RULE);
  assert.equal(newNameLine(fresh({ name: "robotics" }), said({ taken: true }), []), "That name is taken.");
  assert.equal(newNameLine(fresh({ name: "Robotics" }), null, ["robotics"]), "That name is taken.");
  assert.equal(newNameLine(fresh({ name: "robotics", otherName: "robo" }), said({ taken: true }), []), null);
  assert.equal(newNameLine(fresh({ name: "robotics" }), said(), []), null);
  assert.equal(newNameLine(fresh({ name: "" }), null, []), null);
  assert.ok(!nameRefused("a.b_c-1"));
});

test("a folder that exists says what Moxi calls it, or opens a different name when it can't", () => {
  const form = had({ folder: "~/code/finch" });
  assert.equal(folderNameLine(form, said({ key: "finch" }), []), "Moxi will call it finch.");
  assert.equal(folderNameLine(form, said({ key: "finch", taken: true }), []), "That name is taken.");
  const spaced = had({ folder: "~/code/my robots" });
  assert.equal(folderNameRefused(spaced, null), true);
  assert.equal(folderNameLine(spaced, null, []), null);
  assert.equal(otherNameLine(spaced, null, []), "Moxi can't use my robots as a name. Type one here.");
  assert.equal(otherNameLine({ ...spaced, otherName: "robots" }, null, []), null);
  assert.equal(otherNameLine({ ...spaced, otherName: "robots" }, null, ["Robots"]), "That name is taken.");
  assert.equal(otherNameLine({ ...spaced, otherName: "my robots" }, null, []), NAME_RULE);
  assert.equal(folderNameRefused(had({ folder: "~/code/con" }), said({ path: "/c/con", key: null })), true);
  assert.equal(folderNameRefused(had({ folder: "~/code/con" }), said({ path: null, key: null })), false);
});

test("a question asked yes or no with a suggestion is drawn as a tick box", () => {
  const q = (over) => ({ module: "m", key: "k", text: "t?", choices: ["yes", "no"], suggested: "yes", preset: null,
                         after: null, later: "", ...over });
  assert.equal(drawnAsTick(q()), true);
  assert.equal(drawnAsTick(q({ choices: ["no", "yes"], suggested: "no" })), true);
  assert.equal(drawnAsTick(q({ suggested: null })), false);
  assert.equal(drawnAsTick(q({ choices: ["yes", "no", "later"] })), false);
  assert.equal(drawnAsTick(q({ choices: ["20%", "30%"], suggested: "20%" })), false);
});

test("the new-folder answer parses, and one out of shape doesn't", () => {
  assert.deepEqual(parseNewDir({ parent: "/w", home: "/home/you", separator: "/" }),
                   { parent: "/w", home: "/home/you", separator: "/" });
  assert.deepEqual(parseNewDir({ parent: null, home: null, separator: "\\" }), { parent: null, home: null, separator: "\\" });
  for (const bad of [null, {}, { parent: 1, home: null, separator: "/" }, { parent: null, home: null, separator: "" }]) {
    assert.equal(parseNewDir(bad), null);
  }
});
