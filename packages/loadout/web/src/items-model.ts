// The item grid as the page draws it, from `/api/view`: a group per section (and per
// module whose skills the user section took over), a row per item with a cell per harness
// of the harness table, the global file as the last row of Your items, and past twelve
// items a section folded by kind. No DOM, so the Node tests read it.

import type { View, ViewItem, ViewRow, ViewSection } from "./feed.ts";
import { needsYou } from "./feed.ts";
import {
  counted, harnessWord, kindFolded, KIND_WORDS, kindWord, sectionWord, stateWord, WORD_ORDER, wordRank,
  YOUR_ITEMS,
} from "./words.ts";

/** A section folds by kind when it lists more items than this. */
export const FOLD_PAST = 12;

/** How a cell's word is drawn: `plain` (in place, with nothing for the user to do), `dim`
 * (off) or `heavy` (weight 600: it needs the user). */
export type Tone = "plain" | "dim" | "heavy";

/** One item for one harness of the table. */
export interface CellView {
  harness: string;
  /** `placed`, `off`, the state word, or null for a blank cell (the item isn't listed for
   * that harness, or loadout places nothing for it there). */
  word: string | null;
  tone: Tone;
  /** Every row the item has there, the one that gives the cell its word first
   * (`leadFirst`): its own, and for a permission item's Codex cell the Codex rules file's
   * row that holds it. Empty for a blank cell, and for one off with no row. */
  rows: ViewRow[];
}

/** One item's row in the grid. */
export interface ItemRow {
  /** `[section, kind, name]` as JSON: one key per item. */
  key: string;
  kind: string;
  name: string;
  /** The kind as the row says it. */
  kindWord: string;
  item: ViewItem;
  cells: CellView[];
}

/** One kind of a folded section. */
export interface KindRow {
  kind: string;
  /** `Skills 34`. */
  label: string;
  cells: Array<{ harness: string; text: string | null; tone: Tone }>;
  rows: ItemRow[];
}

/** The global file's row, the last of Your items. */
export interface GlobalRow {
  label: string;
  /** `managed`, `only where absent` or `off`. */
  mode: string;
  cells: CellView[];
}

/** One group of the grid: a section, or the skills a module took over. */
export interface GroupView {
  /** The section's name, or `module:<name>` for a module's group. */
  key: string;
  label: string;
  /** `8 items`: the global file counts as one in Your items. */
  count: string;
  section: ViewSection;
  module: string | null;
  rows: ItemRow[];
  /** The kinds, when the group lists more than `FOLD_PAST` items; else null. */
  kinds: KindRow[] | null;
  global: GlobalRow | null;
  /** `It lists no item.` for a group with no item and no global file row, else null. */
  empty: string | null;
}

export interface ItemsView {
  /** The harness table's names: one column each. */
  harnesses: string[];
  groups: GroupView[];
}

/** The key of one item: its section (`user` or a project section's name), kind and name. */
export const itemKey = (scope: string | null, kind: string | null, name: string | null): string =>
  JSON.stringify([scope, kind, name]);

/** A row is the Codex rules file's: the one that holds permission items. */
export const isRulesRow = (row: ViewRow): boolean => row.covers !== null;

/** The section an item or row belongs to, as rows name it: `user` or the section's name. */
export const scopeOf = (section: ViewSection): string => section.where === "user" ? "user" : section.name;

/** The rows of each listed item, by `itemKey`, with each Codex rules file row filed under
 * every permission item it holds. */
export interface RowIndex {
  own: Map<string, ViewRow[]>;
  /** The rules file's row that holds each permission item, by `itemKey`. */
  rules: Map<string, ViewRow>;
}

export function indexRows(rows: readonly ViewRow[]): RowIndex {
  const own = new Map<string, ViewRow[]>();
  const rules = new Map<string, ViewRow>();
  for (const row of rows) {
    if (isRulesRow(row)) {
      for (const name of row.covers ?? []) rules.set(itemKey(row.scope, "permissions", name), row);
      continue;
    }
    const key = itemKey(row.scope, row.kind, row.name);
    const list = own.get(key);
    if (list) list.push(row);
    else own.set(key, [row]);
  }
  return { own, rules };
}

/** The sections that can't be placed this run, by name. */
export function refusedNames(view: Pick<View, "sections">): Set<string> {
  return new Set(view.sections.filter((s) => s.where !== "user" && s.refused !== null).map((s) => s.name));
}

/** `rows`, one item's rows for one harness, with the row whose word speaks for the item
 * there first: one that needs the user, by its word's place in `WORD_ORDER`, then one that
 * holds partly, then one in place, then one that is off. Everything the page says or counts
 * of an item for a harness reads this order. */
export function leadFirst(rows: readonly ViewRow[]): ViewRow[] {
  const fine = ["partly", "ok", "off"];
  const turn = (row: ViewRow): number =>
    needsYou(row) ? wordRank(stateWord(row)) : WORD_ORDER.length + 1 + fine.indexOf(row.state);
  return [...rows].sort((a, b) => turn(a) - turn(b));
}

function cellOf(harness: string, found: readonly ViewRow[], refused: boolean): CellView {
  const rows = leadFirst(found);
  if (rows.length === 0) return { harness, word: null, tone: "plain", rows };
  const word = stateWord(rows[0], { refused });
  const tone: Tone = word === "off" ? "dim" : needsYou(rows[0]) ? "heavy" : "plain";
  return { harness, word, tone, rows };
}

/** Whether a cell's item is in place there with nothing for the user to do: `placed`, or
 * `holds partly` where they can't mend it. */
const inPlace = (cell: Pick<CellView, "word" | "tone">): boolean =>
  cell.word === "placed" || (cell.word === "holds partly" && cell.tone !== "heavy");

/** The item's cells, one per harness of the table. A harness the item has no row for is
 * blank, or `off` when the item is listed for it and switched off there. */
export function cellsOf(item: ViewItem, harnesses: readonly string[], index: RowIndex,
                        refused: boolean): CellView[] {
  const key = itemKey(item.scope, item.kind, item.name);
  const own = index.own.get(key) ?? [];
  return harnesses.map((harness) => {
    const rows = own.filter((r) => r.harness === harness);
    const rules = item.kind === "permissions" ? index.rules.get(key) : undefined;
    if (rules !== undefined && rules.harness === harness) rows.push(rules);
    const listed = item.harnesses === null || item.harnesses.includes(harness);
    if (rows.length === 0 && listed && (item.disabled.includes("*") || item.disabled.includes(harness))) {
      return { harness, word: "off", tone: "dim", rows };
    }
    // What still stands of an item that is off, a run takes out in a refused section too.
    return cellOf(harness, rows, refused && !restsOff(rows));
  });
}

/** Whether `rows`, an item's rows for one harness, say that it is off there and nothing of
 * it is in place. What reads `stale` beside that, an install takes out. */
export const restsOff = (rows: readonly ViewRow[]): boolean =>
  rows.some((row) => row.state === "off") && !rows.some((row) => row.state === "ok" || row.state === "partly");

/** Whether an item is off where `cell` is, whatever of it an install has yet to take out. */
export const isOff = (cell: CellView): boolean => cell.word === "off" || restsOff(cell.rows);

/** The borrowing detail after the status reader's plain disabled reason. */
export function disabledDetail(row: Pick<ViewRow, "state" | "reason">): string | null {
  const prefix = "disabled. ";
  return row.state === "off" && row.reason.startsWith(prefix) ? row.reason.slice(prefix.length) : null;
}

/** Whether an item is off where `cell` is because the harness takes none of its kind or form. */
export const isUnsupported = (cell: CellView): boolean =>
  restsOff(cell.rows) && cell.rows.some((row) => row.unsupported);

function itemRow(item: ViewItem, view: View, index: RowIndex, refused: boolean): ItemRow {
  return { key: itemKey(item.scope, item.kind, item.name), kind: item.kind, name: item.name,
           kindWord: kindWord(item.kind), item, cells: cellsOf(item, view.harnesses, index, refused) };
}

/** One harness's cell of a folded kind: `<n> placed`, `<n> · <k> off`, or `<placed> of
 * <n>` at weight 600; null when no item of the kind is listed for the harness. */
export function kindCell(cells: readonly CellView[]): { text: string | null; tone: Tone } {
  const off = cells.filter((cell) => cell.word === "off").length;
  const on = cells.filter((cell) => cell.word !== null && cell.word !== "off");
  const placed = on.filter(inPlace).length;
  if (on.length === 0) return off === 0 ? { text: null, tone: "plain" } : { text: `${off} off`, tone: "dim" };
  if (placed < on.length) return { text: `${placed} of ${on.length}`, tone: "heavy" };
  return { text: off === 0 ? `${on.length} placed` : `${on.length} · ${off} off`, tone: "plain" };
}

/** The kinds of a folded group, in `KIND_WORDS`' order, each with its rows. */
export function foldKinds(rows: readonly ItemRow[], harnesses: readonly string[]): KindRow[] {
  const kinds = [...Object.keys(KIND_WORDS), ...rows.map((row) => row.kind)];
  const out: KindRow[] = [];
  for (const kind of new Set(kinds)) {
    const own = rows.filter((row) => row.kind === kind);
    if (own.length === 0) continue;
    const cells = harnesses.map((harness, at) => ({ harness, ...kindCell(own.map((row) => row.cells[at])) }));
    out.push({ kind, label: `${kindFolded(kind)} ${own.length}`, cells, rows: own });
  }
  return out;
}

/** The global file's mode as its row says it. */
export function modeWord(mode: string, chosen: boolean): string {
  if (!chosen || mode === "off") return "off";
  return mode === "if-absent" ? "only where absent" : mode;
}

/** The global file's row: its mode and a cell per harness it has a row for. */
export function globalRow(view: View): GlobalRow {
  const rows = view.rows.filter((row) => row.kind === "global");
  const cells = view.harnesses.map((harness) => cellOf(harness, rows.filter((row) => row.harness === harness), false));
  return { label: "Global file", mode: modeWord(view.global.mode, view.global.chosen), cells };
}

const USER_SECTION: ViewSection = { name: "user", where: "user", root: null, project: null, refused: null };

function group(key: string, label: string, section: ViewSection, module: string | null,
               rows: ItemRow[], global: GlobalRow | null, harnesses: readonly string[]): GroupView {
  const kinds = rows.length > FOLD_PAST ? foldKinds(rows, harnesses) : null;
  const count = counted(rows.length + (global === null ? 0 : 1), "item");
  return { key, label, count, section, module, rows, kinds, global,
           empty: rows.length === 0 && global === null ? "It lists no item." : null };
}

/**
 * The grid: Your items (the folder's own items, then the global file), a group per module
 * whose skills the user section took over, by module name, then each project section in
 * the manifest's order. Within a group, items keep the view's order.
 */
export function itemsView(view: View): ItemsView {
  const index = indexRows(view.rows);
  const refused = refusedNames(view);
  const user = view.sections.find((s) => s.where === "user") ?? USER_SECTION;
  const groups: GroupView[] = [];
  const mine = view.items.filter((item) => item.scope === "user");
  const folder = mine.filter((item) => item.module === null).map((item) => itemRow(item, view, index, false));
  groups.push(group("user", YOUR_ITEMS, user, null, folder, globalRow(view), view.harnesses));
  const modules = [...new Set(mine.map((item) => item.module).filter((m): m is string => m !== null))].sort();
  for (const module of modules) {
    const rows = mine.filter((item) => item.module === module).map((item) => itemRow(item, view, index, false));
    groups.push(group(`module:${module}`, module, user, module, rows, null, view.harnesses));
  }
  for (const section of view.sections) {
    if (section.where === "user") continue;
    const scope = scopeOf(section);
    const rows = view.items.filter((item) => item.scope === scope)
      .map((item) => itemRow(item, view, index, refused.has(section.name)));
    groups.push(group(section.name, sectionWord(section, view.home), section, null, rows, null, view.harnesses));
  }
  return { harnesses: [...view.harnesses], groups };
}

/** Whether a cell's item needs the user there: one that is off when a change of theirs would
 * bring it calls, any other when it isn't in place. */
const isShort = (cell: CellView): boolean =>
  cell.word === "off" ? cell.rows.some(needsYou) : cell.word !== null && !inPlace(cell);

/** One harness's counts: items listed for it and not off (the global file as one), of those
 * the ones in place with nothing for the user to do, and every item that needs the user
 * there, one that is off too. */
export interface HarnessCount {
  harness: string;
  listed: number;
  placed: number;
  short: number;
}

/** How many placements need the user, over every harness: what each count the page shows
 * of them says. */
export const shortOf = (counts: readonly HarnessCount[]): number =>
  counts.reduce((sum, count) => sum + count.short, 0);

/** The counts per harness, in the table's order, over every group's items and the global
 * file. A harness nothing is listed for, or only what is off for good, is left out. */
export function harnessCounts(items: ItemsView): HarnessCount[] {
  const out: HarnessCount[] = [];
  items.harnesses.forEach((harness, at) => {
    let listed = 0;
    let placed = 0;
    let short = 0;
    for (const g of items.groups) {
      const cells = [...g.rows.map((row) => row.cells[at]), ...(g.global === null ? [] : [g.global.cells[at]])];
      for (const cell of cells) {
        if (isShort(cell)) short += 1;
        if (cell.word === null || cell.word === "off") continue;
        listed += 1;
        if (inPlace(cell)) placed += 1;
      }
    }
    if (listed + short > 0) out.push({ harness, listed, placed, short });
  });
  return out;
}

