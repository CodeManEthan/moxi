import assert from "node:assert/strict";
import test from "node:test";

import { placedView } from "../src/placed-model.ts";
import { globalCells, keptView, rowCells, shelf, shelfTables, summaryOf } from "../src/shelf-model.ts";
import { bothWays, fullView, HARNESSES, item, OVERRULED, partlyView, row, rowsFor, ruleRows, withRow } from "./fixtures.mjs";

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

test("the shelf's tables: Yours with the global instructions, a group per module and per project, the strays", () => {
  const data = fullView();
  data.items.push({ ...data.items[0], name: "module-skill", module: "memory" });
  data.items.push({ ...data.items[0], name: "other-skill", module: "comms" });
  data.items.push({ ...data.items[0], name: "second", module: "memory" });
  data.items.push({ ...data.items[0], scope: "beta", name: "held" });
  const facts = { problem: null, items: [], strays: [{ harness: "codex", kind: "skill", name: "loose", path: "/x/loose",
    description: "Loose.", description_chars: 6 }] };
  const tables = shelfTables(shelf(data, facts));
  const drawn = tables.map((table) => [table.key, table.label, table.count, table.global,
    table.groups.map((group) => [group.key, group.name, group.rows.map((row) => row.name)])]);
  assert.deepEqual(drawn, [
    ["yours", "Yours", 8, true, [["yours", null, ["code-reviewer", "git-reads", "guard-rm", "release-checklist",
                                                  "review-diff", "tidy-notes", "write-changelog"]]]],
    ["modules", "From modules", 3, false, [["module:memory", "memory", ["module-skill", "second"]],
                                           ["module:comms", "comms", ["other-skill"]]]],
    ["projects", "Held by projects", 3, false, [["project:atlas-api", "atlas-api", ["api-lead", "release-checklist"]],
                                                ["project:beta", "beta", ["held"]]]],
    ["strays", "Loaded, but not in your loadout", 1, false, [["strays", null, ["loose"]]]],
  ]);
  // A find that matches nothing leaves Yours, with the global instructions alone.
  assert.deepEqual(shelfTables(shelf(data, facts, { find: "nothing-matches" })).map((table) => [table.key, table.count]),
                   [["yours", 1]]);
});

test("a row's cells for each kind: its name, its kind for a skill too, what it does, its note and its change", () => {
  const data = fullView();
  data.items[0].harnesses = ["claude"];
  const facts = { problem: null, strays: [], items: data.items.map((item) => ({ scope: item.scope, kind: item.kind,
    name: item.name, description: `What ${item.name} does, in a sentence.`, description_chars: 20,
    changed_at: item.name === "tidy-notes" ? "2026-11-02T10:00:00Z" : null, uncommitted: item.name === "tidy-notes" })) };
  const rows = shelf(data, facts).rows;
  const cells = (name, kind) => rowCells(rows.find((row) => row.name === name && row.kind === kind));
  assert.deepEqual(cells("tidy-notes", "skill"), { name: "tidy-notes", kind: "skill",
    does: "What tidy-notes does, in a sentence.", note: "Claude Code only · Not committed yet", changed: "2026-11-02T10:00:00Z" });
  assert.deepEqual(cells("code-reviewer", "agent"), { name: "code-reviewer", kind: "agent",
    does: "What code-reviewer does, in a sentence.", note: "", changed: null });
  assert.deepEqual([cells("guard-rm", "hook").kind, cells("git-reads", "permissions").kind], ["hook", "permission rule"]);
  assert.equal(cells("write-changelog", "skill").note, "Off for Codex");
  // A row with no description says nothing in its cell.
  assert.equal(rowCells(shelf(data, null).rows.find((row) => row.name === "tidy-notes")).does, "");
  assert.deepEqual(globalCells(data), { name: "Global instructions", kind: "", does: "3 harness forms", note: "",
                                        changed: null });
  assert.equal(globalCells({ global: { ...data.global, mode: "off" } }).does, "Off");
});

test("the header's summary: the items, the placements that need you and the items for Claude alone", () => {
  const data = fullView();
  const calm = placedView(data);
  assert.equal(summaryOf(data, calm.problems.length, shelf(data, null).claude_only), "9 items");
  data.items[0].harnesses = ["claude"];
  const short = ["claude", "codex"].reduce((view, harness) => withRow(view, { name: "release-checklist", scope: "user",
    harness }, { state: "missing" }), data);
  const placed = placedView(short);
  assert.equal(placed.problems.length > 0, true);
  assert.equal(summaryOf(short, placed.problems.length, shelf(short, null).claude_only),
               "9 items · 2 placements need you · 1 for Claude Code alone");
  const one = withRow(fullView(), { name: "tidy-notes", scope: "user", harness: "codex" }, { state: "missing" });
  assert.equal(summaryOf(one, placedView(one).problems.length, 0), "9 items · 1 placement needs you");
});

test("a harness with no place for an item doesn't get it, and one it holds partly in does", () => {
  const find = (view, name, show = null) => shelf(view, null, { show }).rows.find((row) => row.name === name);
  const hook = find(fullView(), "guard-rm", "opencode");
  assert.deepEqual([hook.gets, hook.note, hook.dimmed], [["claude", "codex"], "Not for OpenCode", true]);
  for (const mendable of [true, false]) {
    const rule = find(partlyView(mendable), "git-reads", "opencode");
    assert.deepEqual([rule.gets.length, rule.note, rule.dimmed], [3, "Holds only partly for OpenCode", false]);
  }
  assert.match(summaryOf(partlyView(true), 1, 0), /1 placement needs you/);
  assert.doesNotMatch(summaryOf(partlyView(false), 0, 0), /need/);
});

test("a skill whose module isn't there or is broken: the shelf never says it isn't for a harness", () => {
  const listed = [[null, HARNESSES, null], [["claude", "codex"], ["claude", "codex"], "Claude Code and Codex only"],
                  [["codex", "claude"], ["codex", "claude"], "Codex and Claude Code only"]];
  for (const reason of ["memory is not installed", "memory is broken"]) {
    for (const [harnesses, given, note] of listed) {
      const view = fullView();
      view.items.push(item({ name: "memory/recall", module: "memory", harnesses }));
      view.rows.push(...given.map((harness) => row({ name: "memory/recall", harness, state: "off", reason })));
      const find = (show) => shelf(view, null, { show }).rows.find((one) => one.name === "memory/recall");
      assert.deepEqual([find("claude").gets, find("claude").note, find("claude").dimmed], [given, note, false]);
      assert.equal(find("opencode").dimmed, harnesses !== null);
      // Switched off as well: that is said, of that harness alone, and the only half drops it.
      view.items.at(-1).disabled = ["codex"];
      assert.equal(find("codex").note, harnesses === null ? "Off for Codex" : "Claude Code only · Off for Codex");
      assert.equal(find("codex").dimmed, true);
    }
  }
});

test("the only half of a note leaves out each harness another half names", () => {
  const noteOf = (harnesses, { disabled = [], unsupported = [] } = {}) => {
    const view = fullView();
    view.items.push(item({ kind: "hook", name: "guard-server", harnesses, disabled }));
    view.rows.push(...harnesses.map((harness) => unsupported.includes(harness)
      ? row({ kind: "hook", name: "guard-server", harness, state: "off", unsupported: true })
      : row({ kind: "hook", name: "guard-server", harness })));
    return shelf(view, null).rows.find((one) => one.name === "guard-server").note;
  };
  assert.equal(noteOf(["codex"]), "Codex only");
  assert.equal(noteOf(["codex"], { unsupported: ["codex"] }), "Not for Codex");
  assert.equal(noteOf(["codex"], { disabled: ["codex"] }), "Off for Codex");
  assert.equal(noteOf(["claude", "codex"], { unsupported: ["codex"] }), "Claude Code only · not for Codex");
  assert.equal(noteOf(["claude", "codex"], { disabled: ["claude"], unsupported: ["codex"] }),
    "Off for Claude Code · not for Codex");
  assert.equal(noteOf(HARNESSES, { unsupported: ["codex"] }), "Not for Codex");
});

test("an agent of a form a harness doesn't read isn't for it, while an install has yet to take the old one out", () => {
  const off = { state: "off", reason: "it doesn't read loadout agent files", unsupported: true };
  const old = { kind: "agent", name: "code-reviewer", harness: "opencode", state: "stale" };
  for (const beside of [[], [row(old)]]) {
    const view = withRow(fullView(), { name: "code-reviewer", harness: "opencode" }, off);
    view.rows.push(...beside);
    const agent = shelf(view, null, { show: "opencode" }).rows.find((one) => one.name === "code-reviewer");
    assert.deepEqual([agent.gets, agent.note, agent.dimmed], [["claude", "codex"], "Not for OpenCode", true]);
  }
});

test("an allow in place beside a deny that holds partly: the shelf says so in either order", () => {
  for (const rows of bothWays({ state: "ok" }, { state: "partly", mendable: true, reason: OVERRULED })) {
    const rule = shelf(ruleRows(fullView(), ...rows), null, { show: "opencode" }).rows.find((one) => one.name === "git-reads");
    assert.deepEqual([rule.gets.length, rule.note, rule.dimmed], [3, "Holds only partly for OpenCode", false]);
  }
});
