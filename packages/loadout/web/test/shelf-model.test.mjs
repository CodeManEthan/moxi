import assert from "node:assert/strict";
import test from "node:test";

import { keptView, shelf } from "../src/shelf-model.ts";
import { fullView } from "./fixtures.mjs";

test("the shelf groups yours, module, project and stray items", () => {
  const data = fullView();
  data.items.push({ ...data.items[0], name: "module-skill", module: "memory" });
  data.items.push({ ...data.items[0], scope: "alpha", name: "held" });
  const facts = {
    problem: null,
    items: data.items.map((item, at) => ({ scope: item.scope, kind: item.kind, name: item.name,
      description: `Description ${at}.`, description_chars: 14, changed_at: null,
      uncommitted: at === 0 })),
    strays: [{ harness: "codex", kind: "skill", name: "loose", path: "/x/loose",
      description: "Loose.", description_chars: 6 }],
  };
  const shown = shelf(data, facts);
  assert.deepEqual([...new Set(shown.sections.map((section) => section.label))],
    ["Yours", "From modules", "Held by projects", "Loaded, but not in your loadout"]);
  assert.equal(shown.rows.find((row) => row.name === data.items[0].name).uncommitted, true);
});

test("the harness lens dims what it does not get and Claude only filters", () => {
  const data = fullView();
  data.items[0].harnesses = ["claude"];
  data.items.push({ ...data.items[0], name: "codex-too", harnesses: null });
  const shown = shelf(data, null, { show: "codex" });
  assert.equal(shown.rows.find((row) => row.name === data.items[0].name).dimmed, true);
  assert.equal(shown.rows.find((row) => row.name === data.items[0].name).note, "Claude Code only");
  assert.deepEqual(shelf(data, null, { only: "claude" }).rows.map((row) => row.name),
    [data.items[0].name]);
});

test("find reads the name, description and project", () => {
  const data = fullView();
  data.items.push({ ...data.items[0], scope: "alpha", name: "held" });
  const facts = { problem: null, items: [{ scope: "alpha", kind: data.items[0].kind,
    name: "held", description: "Release safely.", description_chars: 15,
    changed_at: null, uncommitted: false }], strays: [] };
  assert.deepEqual(shelf(data, facts, { find: "safely" }).rows.map((row) => row.name), ["held"]);
  assert.deepEqual(shelf(data, facts, { find: "alpha" }).rows.map((row) => row.name), ["held"]);
});

test("the Changed sort orders stamps by instant across zones, and a row with none last", () => {
  const data = fullView();
  const base = data.items[0];
  data.items = ["utc", "chicago", "never"].map((name) => ({ ...base, name }));
  const stamps = { utc: "2026-12-08T21:40:56Z", chicago: "2026-12-08T15:41:00-06:00", never: null };
  const facts = { problem: null, strays: [], items: data.items.map((item) => ({
    scope: item.scope, kind: item.kind, name: item.name, description: null,
    description_chars: 0, changed_at: stamps[item.name], uncommitted: false })) };
  assert.deepEqual(shelf(data, facts, { sort: "changed" }).rows.map((row) => row.name),
    ["chicago", "utc", "never"]);
});

test("an item turned off for a harness reads Off for it, not Not read by it", () => {
  const data = fullView();
  const note = (name) => shelf(data, null).rows.find((row) => row.name === name).note;
  assert.equal(note("write-changelog"), "Off for Codex");
  assert.equal(note("review-diff"), "Claude Code and Codex only");
  assert.equal(note("tidy-notes"), null);
  data.items.push({ ...data.items[0], name: "all-off", disabled: ["*"] });
  assert.equal(note("all-off"), "Off for every harness");
});

test("Codex's agents switch off: the agent reads not read by Codex and the Codex lens dims it", () => {
  const data = fullView();
  data.item_notes.push({ kind: "agent", name: "code-reviewer", harness: "codex", code: "agents-off" });
  const shown = shelf(data, null, { show: "codex" });
  const agent = shown.rows.find((row) => row.name === "code-reviewer");
  assert.equal(agent.note, "Not read by Codex");
  assert.equal(agent.gets.includes("codex"), false);
  assert.equal(agent.dimmed, true);
  assert.equal(shelf(data, null, { show: "claude" }).rows.find((row) => row.name === "code-reviewer").dimmed, false);
});

test("the lens counts Your skills its harness gets", () => {
  const data = fullView();
  assert.deepEqual(shelf(data, null, { show: "codex" }).lens, { given: 3, of: 4 });
  assert.deepEqual(shelf(data, null, { show: "opencode" }).lens, { given: 3, of: 4 });
  assert.equal(shelf(data, null).lens, null);
});

test("a kept line names the edit, the copy and the way back, and the harness it was kept for", () => {
  const [line] = keptView([{ target: "/home/me/.codex/agents/code-reviewer.toml",
    copy: "/home/me/.local/share/moxi/displaced/1/code-reviewer.toml", how: "replaced",
    id: "agent:code-reviewer@codex", back: "mv a b" }], "/home/me");
  assert.equal(line.text, "Your edit to ~/.codex/agents/code-reviewer.toml is kept at "
    + "~/.local/share/moxi/displaced/1/code-reviewer.toml");
  assert.equal(line.back, "mv a b");
  assert.deepEqual([line.kind, line.name, line.harness], ["agent", "code-reviewer", "codex"]);
  const [file] = keptView([{ target: "/t", copy: "/c", how: "copied", id: null, back: "cp /c /t" }], null);
  assert.equal(file.harness, null);
  // Copy your edit keeps the folder's file as it was: that line names no edit.
  const [folder] = keptView([{ target: "/home/me/my-loadout/skills/tidy/SKILL.md",
    copy: "/home/me/.local/share/moxi/displaced/1/folder/SKILL.md", how: "copied", id: null,
    back: "cp a b" }], "/home/me", "/home/me/my-loadout/");
  assert.equal(folder.text, "~/my-loadout/skills/tidy/SKILL.md as it was is kept at "
    + "~/.local/share/moxi/displaced/1/folder/SKILL.md");
  const [outside] = keptView([{ target: "/home/me/my-loadout-old/x", copy: "/c", how: "copied", id: null,
    back: "cp /c /t" }], "/home/me", "/home/me/my-loadout");
  assert.match(outside.text, /^Your edit to /);
});
