import assert from "node:assert/strict";
import test from "node:test";

import { parseForm } from "../src/panel.ts";
import { accountChoices, ACCOUNT_ROW, parseSignins, pickAccount, signinWords } from "../src/options-model.ts";

/** The account row as the form fills it with `value`. */
const row = (value = "") => ({
  name: ACCOUNT_ROW, type: "string", default: "", values: null, doc: "The account.", hidden: false, posture: false,
  group: "config", sub: "Roots", label: "Account", danger: [], carry: true, modes: [], shown: true, typed: true, value,
});

const MAIN = { id: "main", name: "Main", marks: [], chosen: false, folder: null };
const BACKUP = { id: "backup", name: "Backup", marks: ["default"], chosen: true, folder: null };

test("the form's accounts are read from /api/form, and none when it sends none", () => {
  const form = parseForm({ state: "up", detail: null, harness: "claude", rows: [], modes: [], refused: null,
                           accounts: [MAIN, BACKUP, { id: 3 }] });
  assert.deepEqual(form.accounts, [MAIN, BACKUP]);
  const older = parseForm({ state: "up", detail: null, harness: "claude", rows: [], modes: [], refused: null });
  assert.deepEqual(older.accounts, []);
});

test("the picker shows the account the launch gets while the row holds the fill", () => {
  const choices = accountChoices([MAIN, BACKUP], "", "");
  assert.deepEqual(choices.map((choice) => [choice.id, choice.label, choice.picked]),
                   [["main", "Main", false], ["backup", "Backup · default", true]]);
});

test("an unlisted folder a preset pins is shown by its folder and picked", () => {
  const folder = { id: "", name: "", marks: ["unlisted, from preset"], chosen: true, folder: "/home/you/elsewhere" };
  const choices = accountChoices([folder, MAIN, { ...BACKUP, chosen: false }], "", "");
  assert.deepEqual(choices[0], { id: "", label: "/home/you/elsewhere · unlisted, from preset", chosen: true,
                                 picked: true });
  assert.equal(choices.filter((choice) => choice.picked).length, 1);
});

test("picking another account sets the row to its id, and picking the launch's own again sets nothing", () => {
  const field = row("");
  const choices = accountChoices([MAIN, BACKUP], "", "");
  const picked = pickAccount({}, field, choices, "main");
  assert.deepEqual(picked, { account: "main" });
  const after = accountChoices([MAIN, BACKUP], "main", "");
  assert.deepEqual(after.map((choice) => choice.picked), [true, false]);
  assert.deepEqual(pickAccount(picked, field, after, "backup"), {});
});

test("a preset's pin is what the row is filled with, so picking it back sets nothing", () => {
  const pinned = [{ ...MAIN, marks: ["from preset"], chosen: true }, { ...BACKUP, chosen: false }];
  const field = row("main");
  const choices = accountChoices(pinned, "main", "main");
  assert.deepEqual(choices.map((choice) => choice.picked), [true, false]);
  const moved = pickAccount({}, field, choices, "backup");
  assert.deepEqual(moved, { account: "backup" });
  assert.deepEqual(pickAccount(moved, field, accountChoices(pinned, "backup", "main"), "main"), {});
});

test("a value the form offers no account for is shown as not listed", () => {
  const choices = accountChoices([MAIN, BACKUP], "gone", "");
  assert.deepEqual(choices.at(-1), { id: "gone", label: "gone · not listed", chosen: false, picked: true });
});

test("a sign-in state is shown only for an account the page server names one for", () => {
  const signins = parseSignins({ state: "up", accounts: [{ id: "main", signin_state: "signed-out" },
                                                       { id: "backup", signin_state: null }, "junk"] });
  assert.deepEqual(signins, { main: "signed-out" });
  assert.equal(signinWords("signed-out"), "signed out");
  const choices = accountChoices([MAIN, BACKUP], "", "", signins);
  assert.deepEqual(choices.map((choice) => choice.label), ["Main · signed out", "Backup · default"]);
  assert.deepEqual(parseSignins(null), {});
  assert.deepEqual(parseSignins({ error: "not found" }), {});
});
