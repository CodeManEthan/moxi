import assert from "node:assert/strict";
import test from "node:test";

import { shelf } from "../src/shelf-model.ts";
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
