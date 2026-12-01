// The shelf's sections and rows, from `/api/view` and `/api/items`. No DOM.

import type { ItemSummary, ItemsRead, StraySummary, View, ViewItem } from "./feed.ts";
import { harnessWord, kindWord } from "./words.ts";

export type ShelfSort = "az" | "changed";
export type ShelfOnly = "claude" | null;

export interface ShelfRow {
  key: string;
  scope: string;
  kind: string;
  name: string;
  kind_word: string | null;
  description: string | null;
  description_chars: number;
  changed_at: string | null;
  uncommitted: boolean;
  gets: string[];
  note: string | null;
  dimmed: boolean;
  project: string | null;
  stray: StraySummary | null;
}

export interface ShelfSection {
  key: string;
  label: string;
  sublabel: string | null;
  rows: ShelfRow[];
}

export interface Shelf {
  sections: ShelfSection[];
  rows: ShelfRow[];
  claude_only: number;
}

export interface ShelfOptions {
  find?: string;
  show?: string | null;
  only?: ShelfOnly;
  sort?: ShelfSort;
}

const keyOf = (scope: string, kind: string, name: string): string => JSON.stringify([scope, kind, name]);

function gets(item: ViewItem, view: View): string[] {
  const listed = item.harnesses === null ? view.harnesses : item.harnesses;
  if (item.disabled.includes("*")) return [];
  return listed.filter((harness) => !item.disabled.includes(harness));
}

function limitNote(given: string[], view: View): string | null {
  const missing = view.shown.filter((harness) => !given.includes(harness));
  if (missing.length === 0) return null;
  if (given.length === 1) return `${harnessWord(given[0])} only`;
  return `Not read by ${missing.map(harnessWord).join(", ")}`;
}

function rowOf(item: ViewItem, summary: ItemSummary | undefined, view: View,
               show: string | null): ShelfRow {
  const given = gets(item, view);
  const project = item.scope === "user" ? null : item.scope;
  return {
    key: keyOf(item.scope, item.kind, item.name), scope: item.scope, kind: item.kind,
    name: item.name, kind_word: item.kind === "skill" ? null : kindWord(item.kind),
    description: summary?.description ?? null,
    description_chars: summary?.description_chars ?? 0,
    changed_at: summary?.changed_at ?? null, uncommitted: summary?.uncommitted ?? false,
    gets: given, note: limitNote(given, view),
    dimmed: show !== null && !given.includes(show), project, stray: null,
  };
}

function strayRow(stray: StraySummary, show: string | null): ShelfRow {
  return {
    key: JSON.stringify(["stray", stray.harness, stray.kind, stray.name]), scope: "stray",
    kind: stray.kind, name: stray.name, kind_word: stray.kind === "skill" ? null : kindWord(stray.kind),
    description: stray.description, description_chars: stray.description_chars,
    changed_at: null, uncommitted: false, gets: [stray.harness],
    note: `${harnessWord(stray.harness)} only`,
    dimmed: show !== null && show !== stray.harness, project: null, stray,
  };
}

function matches(row: ShelfRow, find: string): boolean {
  if (!find) return true;
  const text = [row.name, row.description ?? "", row.project ?? ""].join(" ").toLowerCase();
  return text.includes(find);
}

function ordered(rows: ShelfRow[], sort: ShelfSort): ShelfRow[] {
  const out = [...rows];
  if (sort === "changed") {
    out.sort((a, b) => (b.changed_at ?? "").localeCompare(a.changed_at ?? "")
      || a.name.localeCompare(b.name));
  } else {
    out.sort((a, b) => a.name.localeCompare(b.name));
  }
  return out;
}

/** The shelf, including empty sections only when they contain the global item. */
export function shelf(view: View, facts: ItemsRead | null, options: ShelfOptions = {}): Shelf {
  const find = (options.find ?? "").trim().toLowerCase();
  const show = options.show ?? null;
  const only = options.only ?? null;
  const sort = options.sort ?? "az";
  const summaries = new Map((facts?.items ?? []).map((item) => [keyOf(item.scope, item.kind, item.name), item]));
  let rows = view.items.map((item) => rowOf(item, summaries.get(keyOf(item.scope, item.kind, item.name)), view, show));
  const claudeOnly = rows.filter((row) => row.gets.length === 1 && row.gets[0] === "claude").length;
  if (only === "claude") rows = rows.filter((row) => row.gets.length === 1 && row.gets[0] === "claude");
  rows = rows.filter((row) => matches(row, find));

  const own = rows.filter((row) => row.scope === "user"
    && !view.items.find((item) => item.scope === row.scope && item.kind === row.kind
      && item.name === row.name)?.module);
  const modules = new Map<string, ShelfRow[]>();
  for (const row of rows.filter((candidate) => candidate.scope === "user")) {
    const item = view.items.find((candidate) => candidate.scope === row.scope
      && candidate.kind === row.kind && candidate.name === row.name);
    if (item?.module) modules.set(item.module, [...(modules.get(item.module) ?? []), row]);
  }
  const projects = new Map<string, ShelfRow[]>();
  for (const row of rows.filter((candidate) => candidate.scope !== "user")) {
    projects.set(row.scope, [...(projects.get(row.scope) ?? []), row]);
  }
  const strays = (facts?.strays ?? []).map((stray) => strayRow(stray, show))
    .filter((row) => only !== "claude" || row.gets[0] === "claude")
    .filter((row) => matches(row, find));
  const sections: ShelfSection[] = [{ key: "yours", label: "Yours", sublabel: null,
    rows: ordered(own, sort) }];
  for (const [module, moduleRows] of modules) sections.push({ key: `module:${module}`,
    label: "From modules", sublabel: module, rows: ordered(moduleRows, sort) });
  for (const [project, projectRows] of projects) sections.push({ key: `project:${project}`,
    label: "Held by projects", sublabel: project, rows: ordered(projectRows, sort) });
  if (strays.length > 0) sections.push({ key: "strays", label: "Loaded, but not in your loadout",
    sublabel: null, rows: ordered(strays, sort) });
  return { sections, rows: sections.flatMap((section) => section.rows), claude_only: claudeOnly };
}
