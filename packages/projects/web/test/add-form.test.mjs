import assert from "node:assert/strict";
import test from "node:test";

import {
  addBody, createOf, defaultShown, drawnAsTick, emptyForm, filledLine, folderFilled, folderNameLine, folderNameRefused,
  keyOf, lastPart, leadTyped, makesLine, missingLine, NAME_RULE, nameRefused, nameTyped, newNameLine, otherNameLine,
  otherNameTyped, parentLine, parseNewDir, PARENT_MISSING, PICK_PARENT, rootOf, shownForm, wholePath, withLead,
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

test("a folder that exists read as missing holds the add, and Make it marks it to be made", () => {
  const form = had({ folder: "~/projcts/robotics" });
  const gone = said({ path: "/home/you/projcts/robotics", exists: false });
  assert.deepEqual(missingLine(form, gone, KINDS), { line: "That folder doesn't exist. Make it?", make: true, held: true });
  assert.equal(createOf(form, KINDS), false);
  const marked = { ...form, made: form.folder };
  assert.equal(createOf(marked, KINDS), true);
  assert.deepEqual(missingLine(marked, gone, KINDS),
                   { line: "It will be made, with a Git repo in it.", make: false, held: false });
  assert.deepEqual(addBody(marked, { kinds: KINDS, notes: false, separator: "/" }),
                   { key: "robotics", root: "~/projcts/robotics", kind: "project", create: true });
  // A changed path takes the mark off.
  const changed = { ...marked, folder: "~/projects/robotics" };
  assert.equal(createOf(changed, KINDS), false);
  assert.equal(addBody(changed, { kinds: KINDS, notes: false, separator: "/" }).create, undefined);
});

test("a plain folder's line leaves out Git, and a kind Moxi may not make a folder for has no button", () => {
  const gone = said({ exists: false });
  const topic = had({ kind: "topic", folder: "~/t", made: "~/t" });
  assert.equal(missingLine(topic, gone, KINDS).line, "It will be made.");
  const shelf = had({ kind: "shelf", folder: "~/s" });
  assert.deepEqual(missingLine(shelf, gone, KINDS),
                   { line: "That folder doesn't exist. Make it yourself, then add it.", make: false, held: true });
  assert.equal(createOf({ ...shelf, made: "~/s" }, KINDS), false);
});

test("a folder that didn't answer, is there, or can't be read isn't missing", () => {
  const form = had({ folder: "~/slow" });
  assert.equal(missingLine(form, said({ exists: null }), KINDS), null);
  assert.equal(missingLine(form, said({ exists: true }), KINDS), null);
  assert.equal(missingLine(form, said({ path: null, exists: null }), KINDS), null);
  assert.equal(missingLine(form, null, KINDS), null);
  assert.equal(missingLine(fresh({ name: "x" }), said({ exists: false }), KINDS), null);
});

test("the lead follows the name, a different name and the folder until someone types in it", () => {
  let form = fresh();
  assert.equal(form.lead, "");
  form = nameTyped(form, "robotics", KINDS);
  assert.equal(form.lead, "robotics-lead");
  form = nameTyped(form, "robots", KINDS);
  assert.equal(form.lead, "robots-lead");
  form = otherNameTyped(form, "bots", KINDS);
  assert.equal(form.lead, "bots-lead");
  form = otherNameTyped(form, "", KINDS);
  assert.equal(form.lead, "robots-lead");
  form = nameTyped(form, "", KINDS);
  assert.equal(form.lead, "");
  let have = folderFilled(had(), "~/code/finch", KINDS);
  assert.equal(have.lead, "finch-lead");
  have = folderFilled({ ...have, made: "~/code/finch" }, "~/code/wren", KINDS);
  assert.equal(have.lead, "wren-lead");
  assert.equal(have.made, "");
  // A kind whose folder can't be made counts the folder's name, not the new folder's.
  assert.equal(withLead({ ...fresh({ kind: "shelf", name: "n" }), folder: "~/s/shelf-one" }, KINDS).lead,
               "shelf-one-lead");
});

test("a typed lead is kept whatever the name becomes, and a cleared one stays empty", () => {
  let form = nameTyped(fresh(), "robotics", KINDS);
  form = leadTyped(form, "chief");
  form = nameTyped(form, "robots", KINDS);
  assert.equal(form.lead, "chief");
  form = leadTyped(form, "");
  form = nameTyped(form, "robo", KINDS);
  assert.equal(form.lead, "");
  form = otherNameTyped(form, "other", KINDS);
  assert.equal(form.lead, "");
  assert.equal(addBody(form, { kinds: KINDS, notes: false, separator: "/" }).lead, undefined);
  const led = nameTyped(fresh(), "robotics", KINDS);
  assert.equal(addBody(led, { kinds: KINDS, notes: false, separator: "/" }).lead, "robotics-lead");
});
