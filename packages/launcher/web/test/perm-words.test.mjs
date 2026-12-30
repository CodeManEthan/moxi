import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  ALL_TOOLS, LIMIT_COMPOSES, limitTakesPermissions, MAIN_ROWS, permWords, READ_ONLY, SOME_TOOLS, toolsCount, toolsWords,
} from "../src/perm-words-model.ts";

const CATALOG = new URL("../../src/moxi_launcher/catalog/", import.meta.url);

/** A TOML value of one line as the catalog files write them: a string, a switch, a list of
 *  strings, or an inline table, of which only the keys are kept. */
function valueOf(text) {
  const said = text.trim();
  if (said.startsWith("{")) {
    const inner = said.slice(1, -1).replace(/\{[^{}]*\}/g, "");
    return Object.fromEntries([...inner.matchAll(/([A-Za-z0-9_]+)\s*=/g)].map((match) => [match[1], true]));
  }
  try {
    return JSON.parse(said);
  } catch {
    // A value written over several lines, or in a form no row here needs.
    return undefined;
  }
}

/** The rows of one shipped catalog file as the page server sends them, filled with their
 *  shipped values. */
function catalogFields(harness) {
  const rows = {};
  let row = "";
  for (const line of readFileSync(new URL(`${harness}.toml`, CATALOG), "utf8").split(/\r?\n/)) {
    const head = /^\[([A-Za-z0-9_]+)\]\s*$/.exec(line);
    if (head !== null) {
      row = head[1];
      rows[row] = {};
      continue;
    }
    if (line.startsWith("[")) row = "";
    const pair = /^(type|default|values|posture|modes|label|danger|group|sub|hidden)\s*=\s*(.+)$/.exec(line);
    if (row !== "" && pair !== null) rows[row][pair[1]] = valueOf(pair[2]);
  }
  return Object.entries(rows).filter(([name]) => name !== "catalog").map(([name, spec]) => {
    const modes = Array.isArray(spec.modes) ? spec.modes : spec.modes ? Object.keys(spec.modes) : [];
    const shipped = spec.type === "bool" ? String(spec.default === true) : spec.default;
    return {
      name, type: spec.type ?? "string", default: Array.isArray(shipped) ? null : shipped ?? "",
      value_items: Array.isArray(shipped) ? shipped : undefined, values: spec.values ?? null,
      posture: spec.posture === true, modes, label: spec.label ?? null, danger: spec.danger ?? [],
      group: spec.group ?? null, sub: spec.sub ?? null, hidden: spec.hidden === true, shown: true,
      needs_absent: false, doc: "",
    };
  });
}

/** A harness's form: its own rows and the launcher's. */
const formOf = (harness) => [...catalogFields(harness), ...catalogFields("launcher")];

// The phrases the box says, by harness, row and value: a value missing here and in the catalog
// would pass unseen, so the catalog's values are held equal to these keys below.
const WORDS = {
  claude: { permission_mode: { default: "Asks first", manual: "Asks first", acceptEdits: "Edits without asking",
                               auto: "Judges by itself", dontAsk: "Only what's allowed", plan: "Plans only",
                               bypassPermissions: "Doesn't ask" } },
  grok: { permission_mode: { default: "Asks first", acceptEdits: "Edits without asking", auto: "Judges by itself",
                             dontAsk: "Only what's allowed", plan: "Plans only", bypassPermissions: "Doesn't ask" } },
  codex: {
    approval: { "on-request": "Asks first, can write here", never: "Doesn't ask, can write here" },
    sandbox: { "read-only": "Asks first, only reads", "workspace-write": "Asks first, can write here",
               "danger-full-access": "Asks first, can write anywhere" },
  },
  opencode: { auto_approve: { false: "Asks first", true: "Auto-approves" } },
  muse: {
    disable_approval: { false: "Asks first", true: "Doesn't ask" },
    approval_mode: { "on-request": "Asks first", never: "Doesn't ask", untrusted: "Approval mode: untrusted" },
  },
  antigravity: {
    skip_permissions: { false: "Asks first", true: "Doesn't ask" },
    mode: { "": "Asks first", "accept-edits": "Edits without asking", auto: "Judges by itself", plan: "Plans only" },
  },
};

/** A catalog row's values as the launch takes them: a switch's two, an enum's, with its
 *  empty value where that is its shipped one. */
function catalogValues(field) {
  if (field.type === "bool") return ["false", "true"];
  return [...(field.default === "" ? [""] : []), ...field.values];
}

test("every value of every main row in the shipped catalogs has its phrase", () => {
  assert.deepEqual(Object.keys(MAIN_ROWS).sort(), Object.keys(WORDS).sort());
  for (const [harness, rows] of Object.entries(WORDS)) {
    const fields = formOf(harness);
    assert.deepEqual(MAIN_ROWS[harness].map((row) => row.name), Object.keys(rows), harness);
    for (const [name, words] of Object.entries(rows)) {
      const field = fields.find((item) => item.name === name);
      assert.ok(field !== undefined && field.posture, `${harness} ${name}`);
      // A new value in the catalog fails here until the table has it.
      assert.deepEqual(catalogValues(field).sort(), Object.keys(words).sort(), `${harness} ${name}`);
      for (const [value, said] of Object.entries(words)) {
        const read = permWords(harness, fields, { [name]: value }, "interactive");
        assert.equal(read.text, said, `${harness} ${name}=${value}`);
        const list = read.rows.find((item) => item.name === name);
        assert.deepEqual(list.choices.filter((choice) => choice.current).map((choice) => choice.value), [value]);
      }
    }
  }
});

test("a value with no phrase shows the row's own label and value", () => {
  const read = permWords("muse", formOf("muse"), { approval_mode: "untrusted" }, "interactive");
  assert.equal(read.text, "Approval mode: untrusted");
  const choice = read.rows[1].choices.find((item) => item.value === "untrusted");
  assert.deepEqual([choice.phrase, choice.word], ["Approval mode: untrusted", "untrusted"]);
  // A value a catalog grows later reads the same way.
  const fields = formOf("claude").map((field) => field.name === "permission_mode"
    ? { ...field, values: [...field.values, "sometimes"] } : field);
  assert.equal(permWords("claude", fields, { permission_mode: "sometimes" }, "interactive").text,
               "Permission mode: sometimes");
});

test("a harness with no main row in the place has no chip", () => {
  assert.equal(permWords("pi", formOf("pi"), {}, "interactive"), null);
  assert.equal(permWords("copilot", formOf("copilot"), {}, "acp"), null);
  assert.equal(permWords("someday", formOf("claude"), {}, "interactive"), null);
  // OpenCode over ACP takes no auto-approve.
  assert.equal(permWords("opencode", formOf("opencode"), {}, "acp"), null);
  // Where no launch is possible no row is taken.
  assert.equal(permWords("claude", formOf("claude"), {}, null), null);
});

test("Codex says its approval, then its sandbox, and the sandbox alone where no approval is taken", () => {
  const fields = formOf("codex");
  assert.equal(permWords("codex", fields, {}, "interactive").text, "Asks first, can write here");
  const headless = permWords("codex", fields, {}, "exec");
  assert.equal(headless.text, "Can write here");
  assert.deepEqual(headless.rows.map((row) => row.name), ["sandbox"]);
  assert.equal(permWords("codex", fields, { sandbox: "read-only" }, "host").text, "Only reads");
  const wide = permWords("codex", fields, { sandbox: "danger-full-access" }, "exec");
  assert.deepEqual([wide.text, wide.danger], ["Can write anywhere", true]);
  assert.equal(wide.rows[0].choices.find((choice) => choice.value === "danger-full-access").danger, true);
});

test("a row that wins decides the phrase alone while it is on", () => {
  const muse = permWords("muse", formOf("muse"), { disable_approval: "true", approval_mode: "never" }, "interactive");
  assert.equal(muse.text, "Doesn't ask");
  const agy = permWords("antigravity", formOf("antigravity"), { skip_permissions: "true", mode: "plan" }, "interactive");
  assert.equal(agy.text, "Doesn't ask");
  // Over ACP Antigravity takes its mode alone.
  const acp = permWords("antigravity", formOf("antigravity"), { mode: "auto" }, "acp");
  assert.deepEqual([acp.text, acp.rows.map((row) => row.name)], ["Judges by itself", ["mode"]]);
});

test("every other posture row off its shipped value is counted and named with its value", () => {
  const fields = formOf("claude");
  const read = permWords("claude", fields, { allowed_tools: ["Bash", "Read"], settings: "team.json" }, "interactive");
  assert.equal(read.text, "Asks first, 2 more");
  assert.deepEqual(read.counted.map((row) => [row.label, row.value]),
                   [["Allowed tools", "Bash, Read"], ["Settings file or JSON", "team.json"]]);
  assert.equal(read.danger, false);
  // A row back at its shipped value is not counted; a built-in tool set is no posture row.
  assert.equal(permWords("claude", fields, { allowed_tools: [], tools: ["Read"] }, "interactive").text, "Asks first");
  // Only rows the place takes count: Muse's judge is passed in its own modes alone.
  const muse = formOf("muse");
  assert.equal(permWords("muse", muse, { approval_judge: "off", sandbox_network: "enabled" }, "exec").text,
               "Asks first, 2 more");
  assert.equal(permWords("muse", muse, { session_mode: "allow-all" }, "interactive").text, "Asks first");
});

test("a value that can do harm puts the chip in the warning colour, a main one or a counted one", () => {
  const fields = formOf("claude");
  assert.equal(permWords("claude", fields, { permission_mode: "bypassPermissions" }, "interactive").danger, true);
  assert.equal(permWords("claude", fields, { permission_mode: "plan" }, "interactive").danger, false);
  const risky = fields.map((field) => field.name === "settings" ? { ...field, danger: ["wide.json"] } : field);
  const read = permWords("claude", risky, { settings: "wide.json" }, "interactive");
  assert.deepEqual([read.text, read.danger, read.counted[0].danger], ["Asks first, 1 more", true, true]);
});

test("a row the place fixes is marked so", () => {
  const read = permWords("claude", formOf("claude"), {}, "interactive", new Set(["permission_mode"]));
  assert.equal(read.rows[0].fixed, true);
});

test("a value that launches what another does is listed once, as the panel's leave-out choice", () => {
  const fields = formOf("claude").map((field) => field.name === "permission_mode"
    ? { ...field, values: [...field.values, "leave out (launches default)"] } : field);
  const read = permWords("claude", fields, {}, "interactive");
  const words = read.rows[0].choices.map((choice) => choice.word);
  assert.deepEqual(words, ["default", "acceptEdits", "auto", "bypassPermissions", "manual", "dontAsk", "plan"]);
  assert.equal(read.rows[0].choices.filter((choice) => choice.current).length, 1);
});

test("the tools chip says all, read-only or how many, and some where another row narrows them", () => {
  const fields = formOf("claude");
  assert.equal(toolsWords("claude", fields, {}, "interactive").text, ALL_TOOLS);
  assert.equal(toolsWords("claude", fields, { tool_limit: "read-only" }, "interactive").text, READ_ONLY);
  const six = ["read", "search", "edit", "codemode", "command:git", "command:npm"];
  assert.equal(toolsWords("claude", fields, { tool_limit: "listed", tool_limit_list: six }, "interactive").text,
               "6 tools");
  assert.equal(toolsWords("claude", fields, { tool_limit: "listed", tool_limit_list: ["read"] }, "interactive").text,
               "1 tool");
  assert.deepEqual([toolsCount(1), toolsCount(6)], ["1 tool", "6 tools"]);
  const some = toolsWords("claude", fields, { tools: ["Read"], disallowed_tools: ["Bash"] }, "interactive");
  assert.equal(some.text, SOME_TOOLS);
  assert.deepEqual(some.narrowing.map((row) => [row.label, row.value]),
                   [["Built-in tool set", "Read"], ["Disallowed tools", "Bash"]]);
  assert.equal(toolsWords("pi", formOf("pi"), { exclude_tools: ["bash"] }, "interactive").text, SOME_TOOLS);
});

test("a limit lets go of the rows it composes, and stands the permissions chip aside on Claude Code", () => {
  const claude = toolsWords("claude", formOf("claude"), { tool_limit: "read-only" }, "interactive");
  assert.deepEqual(claude.composes, ["permission_mode", "allowed_tools"]);
  assert.equal(claude.goes, "Permission mode and Allowed tools go with it");
  assert.equal(limitTakesPermissions("claude", claude), true);
  assert.equal(limitTakesPermissions("claude", toolsWords("claude", formOf("claude"), {}, "interactive")), false);
  const pi = toolsWords("pi", formOf("pi"), { tool_limit: "read-only" }, "interactive");
  assert.deepEqual([pi.composes, pi.goes], [["tools"], "Built-in tool set goes with it"]);
  assert.equal(limitTakesPermissions("pi", pi), false);
  assert.deepEqual(Object.keys(LIMIT_COMPOSES), ["claude", "pi"]);
});

test("the tools chip is drawn only where a limit runs and its row is offered", () => {
  for (const harness of ["codex", "grok", "opencode", "muse", "antigravity", "copilot"]) {
    assert.equal(toolsWords(harness, formOf(harness), {}, "interactive"), null, harness);
  }
  const noTurns = formOf("claude").map((field) => field.name.startsWith("tool_limit") ? { ...field, shown: false } : field);
  assert.equal(toolsWords("claude", noTurns, {}, "interactive"), null);
});
