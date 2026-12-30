// The shelf's sections and rows, from `/api/view` and `/api/items`, with each skill's use
// from `use-model.ts`, and the kept lines from `/api/kept`; the shelf's tables, the cells
// of a row and the page header's summary. No DOM.

import type { ItemSummary, ItemsRead, KeptCopy, StraySummary, View, ViewItem } from "./feed.ts";
import { cellsOf, disabledDetail, harnessCounts, indexRows, isUnsupported, itemsView, shortOf } from "./items-model.ts";
import type { CellView, RowIndex } from "./items-model.ts";
import { keptLines, parseId } from "./job-model.ts";
import { itemUseKey, strayUseKey } from "./use-model.ts";
import type { SkillUse, Uses } from "./use-model.ts";
import { counted, harnessWord, homeForm, joinAnd, kindWord } from "./words.ts";

export type ShelfSort = "az" | "changed" | "used";
export type ShelfOnly = "claude" | "unused" | null;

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
  /** A skill's loads over the last 30 days; null where they aren't known. */
  use: SkillUse | null;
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
  /** With a lens: how many of Your skills its harness gets, of how many; else null. */
  lens: { given: number; of: number } | null;
  /** The skills no harness loaded in the last 30 days, and the characters of their
   * descriptions together; null while the count can't say a skill went unused. */
  unused: { count: number; description_chars: number } | null;
}

export interface ShelfOptions {
  find?: string;
  show?: string | null;
  only?: ShelfOnly;
  sort?: ShelfSort;
  /** Each skill's loads; null without usage, or before they are read. */
  uses?: Uses | null;
}

const keyOf = itemUseKey;

/** The harnesses that list an item but can't read it: Codex while its agents switch is off,
 * as the view's `agents-off` notes say. */
function unread(item: ViewItem, view: View): string[] {
  return view.item_notes.filter((note) => note.code === "agents-off" && note.kind === item.kind
    && note.name === item.name).map((note) => note.harness);
}

/** The item's cells on the harnesses it is listed for, as the opened item reads them. */
function listedCells(item: ViewItem, view: View, index: RowIndex): CellView[] {
  return cellsOf(item, item.harnesses === null ? view.harnesses : item.harnesses, index, false);
}

/** The harnesses that take the item, as the note and the lens have it: not one it is
 * switched off for, one that can't read it, or one that takes none of its kind or form. A
 * skill whose module isn't installed or is broken has its reason in the opened item alone. */
function gets(item: ViewItem, view: View, cells: readonly CellView[]): string[] {
  if (item.disabled.includes("*")) return [];
  const notRead = unread(item, view);
  return cells.filter((cell) => !item.disabled.includes(cell.harness) && !notRead.includes(cell.harness)
    && !isUnsupported(cell)).map((cell) => cell.harness);
}

/** The note on a row only where a shown harness doesn't get the item: `Claude Code only`
 * (listed for it alone), `Off for Codex` (turned off there), `not read by Codex` (listed
 * and on, but Codex's agents are off), `not for Pi` (loadout has no place for it there).
 * The `only` half leaves out each harness another half names, and is left out with none. */
function limitNote(item: ViewItem, given: string[], view: View): string | null {
  const missing = view.shown.filter((harness) => !given.includes(harness));
  if (missing.length === 0) return null;
  if (item.disabled.includes("*")) return "Off for every harness";
  const listed = item.harnesses === null ? view.harnesses : item.harnesses;
  const notRead = unread(item, view);
  const off = missing.filter((harness) => listed.includes(harness) && item.disabled.includes(harness));
  const unreadShown = missing.filter((harness) => listed.includes(harness) && notRead.includes(harness));
  const noPlace = missing.filter((harness) => listed.includes(harness) && !off.includes(harness)
    && !notRead.includes(harness));
  const only = listed.filter((harness) => !off.includes(harness) && !unreadShown.includes(harness)
    && !noPlace.includes(harness));
  const parts: string[] = [];
  if (only.length > 0 && missing.some((harness) => !listed.includes(harness))) {
    parts.push(`${joinAnd(only.map(harnessWord))} only`);
  }
  if (off.length > 0) parts.push(`Off for ${joinAnd(off.map(harnessWord))}`);
  if (unreadShown.length > 0) parts.push(`not read by ${joinAnd(unreadShown.map(harnessWord))}`);
  if (noPlace.length > 0) parts.push(`not for ${joinAnd(noPlace.map(harnessWord))}`);
  if (parts.length === 0) return null;
  const note = parts.join(" · ");
  return note.charAt(0).toUpperCase() + note.slice(1);
}

/** The note on a row where the item is in place and part of it doesn't hold: `Holds only
 * partly for OpenCode`. */
function partlyNote(cells: readonly CellView[], view: View): string | null {
  const names = cells.filter((cell) => cell.rows.some((row) => row.state === "partly"))
    .map((cell) => cell.harness).filter((harness) => view.shown.includes(harness));
  return names.length === 0 ? null : `Holds only partly for ${joinAnd(names.map(harnessWord))}`;
}

function rowOf(item: ViewItem, summary: ItemSummary | undefined, view: View,
               index: RowIndex, show: string | null): ShelfRow {
  const cells = listedCells(item, view, index);
  const given = gets(item, view, cells);
  const project = item.scope === "user" ? null : item.scope;
  const details = cells.filter((cell) => view.shown.includes(cell.harness))
    .flatMap((cell) => cell.rows.map(disabledDetail));
  const notes = new Set([limitNote(item, given, view), ...details, partlyNote(cells, view)]
    .filter((note) => note !== null));
  return {
    key: keyOf(item.scope, item.kind, item.name), scope: item.scope, kind: item.kind,
    name: item.name, kind_word: item.kind === "skill" ? null : kindWord(item.kind),
    description: summary?.description ?? null,
    description_chars: summary?.description_chars ?? 0,
    changed_at: summary?.changed_at ?? null, uncommitted: summary?.uncommitted ?? false,
    gets: given, note: notes.size === 0 ? null : [...notes].join(" · "),
    dimmed: show !== null && !given.includes(show), project, stray: null, use: null,
  };
}

function strayRow(stray: StraySummary, show: string | null): ShelfRow {
  return {
    key: strayUseKey(stray.harness, stray.kind, stray.name), scope: "stray",
    kind: stray.kind, name: stray.name, kind_word: stray.kind === "skill" ? null : kindWord(stray.kind),
    description: stray.description, description_chars: stray.description_chars,
    changed_at: null, uncommitted: false, gets: [stray.harness],
    note: `${harnessWord(stray.harness)} only`,
    dimmed: show !== null && show !== stray.harness, project: null, stray, use: null,
  };
}

function matches(row: ShelfRow, find: string): boolean {
  if (!find) return true;
  const text = [row.name, row.description ?? "", row.project ?? ""].join(" ").toLowerCase();
  return text.includes(find);
}

// A stamp's instant in ms, or -Infinity for none, so a row with no stamp sorts last.
// Stamps carry their committer's zone (Z or an offset), so they compare as instants.
function instantOf(stamp: string | null): number {
  const at = stamp === null ? Number.NaN : Date.parse(stamp);
  return Number.isNaN(at) ? -Infinity : at;
}

function ordered(rows: ShelfRow[], sort: ShelfSort): ShelfRow[] {
  const out = [...rows];
  if (sort === "changed") {
    out.sort((a, b) => {
      const newer = instantOf(b.changed_at);
      const older = instantOf(a.changed_at);
      return (newer === older ? 0 : newer > older ? 1 : -1) || a.name.localeCompare(b.name);
    });
  } else if (sort === "used") {
    const loads = (row: ShelfRow): number => row.use?.loads ?? -1;
    out.sort((a, b) => loads(b) - loads(a) || a.name.localeCompare(b.name));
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
  const uses = options.uses ?? null;
  const sort = options.sort === "used" && uses === null ? "az" : options.sort ?? "az";
  const used = (row: ShelfRow): ShelfRow => ({ ...row, use: uses?.skills.get(row.key) ?? null });
  const summaries = new Map((facts?.items ?? []).map((item) => [keyOf(item.scope, item.kind, item.name), item]));
  const index = indexRows(view.rows);
  let rows = view.items.map((item) => rowOf(item, summaries.get(keyOf(item.scope, item.kind, item.name)), view, index,
                                            show)).map(used);
  const looseRows = (facts?.strays ?? []).map((stray) => used(strayRow(stray, show)));
  const unusedRows = [...rows, ...looseRows].filter((row) => row.use?.unused === true);
  const unused = uses === null || !uses.complete ? null : { count: unusedRows.length,
    description_chars: unusedRows.reduce((sum, row) => sum + row.description_chars, 0) };
  const onlyUnused = only === "unused" && unused !== null;
  const claudeOnly = rows.filter((row) => row.gets.length === 1 && row.gets[0] === "claude").length;
  if (only === "claude") rows = rows.filter((row) => row.gets.length === 1 && row.gets[0] === "claude");
  if (onlyUnused) rows = rows.filter((row) => row.use?.unused === true);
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
  const strays = looseRows
    .filter((row) => !onlyUnused || row.use?.unused === true)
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
  const skills = view.items.filter((item) => item.scope === "user" && item.kind === "skill");
  const lens = show === null ? null
    : { given: skills.filter((item) => gets(item, view, listedCells(item, view, index)).includes(show)).length, of: skills.length };
  return { sections, rows: sections.flatMap((section) => section.rows), claude_only: claudeOnly, lens, unused };
}

/** One group of a shelf table's rows: what `data-shelf-section` names it (`yours`,
 * `module:<name>`, `project:<key>`, `strays`), the words of its heading row (its module or
 * project; null for the table's one group, which has none), and its rows. */
export interface ShelfGroup {
  key: string;
  name: string | null;
  rows: ShelfRow[];
}

/** One section of the shelf, drawn as one box with one table: its key, its heading, how
 * many rows it holds, and its groups. Yours holds the global instructions too, first. */
export interface ShelfTable {
  key: "yours" | "modules" | "projects" | "strays";
  label: string;
  count: number;
  global: boolean;
  groups: ShelfGroup[];
}

/** The shelf's sections as tables, in its order: Yours, always, with the global
 * instructions; From modules, with a group per module; Held by projects, with a group per
 * project; and Loaded, but not in your loadout. A section with no row is left out, but
 * Yours. */
export function shelfTables(shown: Pick<Shelf, "sections">): ShelfTable[] {
  const of = (prefix: string) => shown.sections.filter((section) => section.key.startsWith(prefix));
  const grouped = (sections: ShelfSection[]): ShelfGroup[] =>
    sections.map((section) => ({ key: section.key, name: section.sublabel, rows: section.rows }));
  const table = (key: ShelfTable["key"], sections: ShelfSection[], global = false): ShelfTable | null => {
    const groups = key === "yours" || key === "strays"
      ? sections.map((section) => ({ key: section.key, name: null, rows: section.rows })) : grouped(sections);
    const count = groups.reduce((sum, group) => sum + group.rows.length, 0) + (global ? 1 : 0);
    if (count === 0) return null;
    return { key, label: sections[0]?.label ?? YOURS, count, global, groups };
  };
  const yours = shown.sections.filter((section) => section.key === "yours");
  return [
    table("yours", yours.length > 0 ? yours : [{ key: "yours", label: YOURS, sublabel: null, rows: [] }], true),
    table("modules", of("module:")), table("projects", of("project:")),
    table("strays", shown.sections.filter((section) => section.key === "strays")),
  ].filter((one): one is ShelfTable => one !== null);
}

/** The Yours section's heading. */
export const YOURS = "Yours";

/** A shelf row's cells, the Loads column's apart: its name, its kind's word (for a skill
 * too), what it does (the description's first sentence, whole), its note (who doesn't get
 * it, where it holds only partly, and `Not committed yet`, joined ` · `), and when it changed (its stamp, which the
 * page words), each "" or null for none. */
export interface RowCells {
  name: string;
  kind: string;
  does: string;
  note: string;
  changed: string | null;
}

export function rowCells(row: ShelfRow): RowCells {
  const note = [row.note, row.uncommitted ? NOT_COMMITTED : null].filter((part): part is string => part !== null);
  return { name: row.name, kind: kindWord(row.kind), does: row.description ?? "", note: note.join(" · "),
           changed: row.changed_at };
}

/** The note of an item git hasn't committed in the loadout folder. */
export const NOT_COMMITTED = "Not committed yet";

/** The global instructions' row: what it does says `Off`, or how many harness forms. */
export function globalCells(view: Pick<View, "global">): RowCells {
  return { name: GLOBAL, kind: "", does: view.global.mode === "off" ? "Off" : `${view.global.files.length} harness forms`,
           note: "", changed: null };
}

/** The global instructions' name on the shelf. */
export const GLOBAL = "Global instructions";

/** The page header's summary line: how many items the loadout lists, how many placements
 * need the user (left out with none, or while no problem stands), and how many items are
 * for Claude Code alone (left out with none). `problems` counts what needs the user. */
export function summaryOf(view: View, problems: number, claudeOnly: number): string {
  const short = problems === 0 ? 0 : shortOf(harnessCounts(itemsView(view)));
  const parts = [counted(view.items.length, "item")];
  if (short > 0) parts.push(`${counted(short, "placement")} ${short === 1 ? "needs" : "need"} you`);
  if (claudeOnly > 0) parts.push(`${claudeOnly} for ${harnessWord("claude")} alone`);
  return parts.join(" · ");
}

/** One kept line: `Your edit to <target> is kept at <copy>`, with the way back as a command
 * to copy, and the item and harness its copy was kept for (null for a harness file, which
 * holds several entries). */
export interface KeptView {
  text: string;
  /** The copy's path, as `/api/kept-dismiss` names the line. */
  copy: string;
  /** How to put it back, dim, around `back`. */
  before: string | null;
  back: string;
  after: string;
  kind: string | null;
  name: string | null;
  harness: string | null;
}

/** Whether `path` is the loadout folder `folder` or lies in it. */
function inFolder(path: string, folder: string | null): boolean {
  if (folder === null || folder === "") return false;
  const base = folder.replace(/[\\/]+$/, "");
  return path === base || path.startsWith(`${base}/`) || path.startsWith(`${base}\\`);
}

/** Each kept copy's line. A copy of a file in the loadout folder `folder` is the folder's
 * version that Copy your edit wrote over, so it reads `<file> as it was is kept at <copy>`;
 * any other copy is the user's edit in a harness's file. */
export function keptView(kept: readonly KeptCopy[], home: string | null, folder: string | null = null): KeptView[] {
  const lines = keptLines(kept, home);
  return kept.map((copy, at) => {
    const id = parseId(copy.id);
    const text = inFolder(copy.target, folder)
      ? `${homeForm(copy.target, home)} as it was is kept at ${homeForm(copy.copy, home)}`
      : `Your edit to ${homeForm(copy.target, home)} is kept at ${homeForm(copy.copy, home)}`;
    return { ...lines[at], text,
             kind: id?.kind ?? null, name: id?.name ?? null, harness: id?.harness ?? null };
  });
}
