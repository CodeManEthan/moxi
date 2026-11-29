// The side sheet for one preset, worked out with no DOM so the Node tests can drive it.
// prompt.ts draws it with the Options panel's frame and the shell's form renderer.
//
// The sheet opens on a preset the palette names, or on a new one of either kind. A Preset
// group comes first: Name, Project where this install shows that row or the preset already
// sets it, Home for a seat, and Identity for a seat where it is shown or already set. A
// new preset also offers Start from, which copies another preset of the same kind, or
// starts from the user's defaults with no rows set. Then every catalog row of the
// preset's harness, in the catalog's groups, including the rows the Options panel leaves
// out (the place, the first turn, the harness's own group). A group or a row the catalog
// gains later arrives here with the others; nothing here is a fixed list of row names.
// The launch's mode does not decide: a preset can set any row the install shows.
//
// A row says where its value came from. Shipped says nothing. The preset's own rows offer
// Clear, and so does a row the user has set in the sheet. Clear, or emptying a text the
// preset holds, takes the row out of the table; the sheet then shows what the layers under
// the preset give. A value the user sets is written even when it equals those layers.
// An inline brief or instructions stays off the page: the row reads "inline text, kept",
// with Replace and Clear, and a save that does neither leaves the text as it is.
//
// Save sends the table the sheet opened on. Create sends no such table: the rows the user
// set, the rows they cleared of the preset they started from, and `start_from` when they
// started from one. A refusal names its row. A name already taken is that refusal under
// Name. A table that changed on disk since the open is `preset-changed`, and Reopen reads
// it again. Rows of which a launch takes one: setting one clears the others the preset holds.
//
// A project preset's agent names are not a row it stores. `projectKey` is the
// project the sheet names now. `namesPath` asks `/api/agent-names` for the names of the
// preset as the sheet has it, saved or not: the project it names now and its name. A new
// preset and an unsaved change of Project or Name are asked again, so the line follows
// them. `sheetNames` is that answer while it is still the sheet's: the project's lead and
// associated agents, the pattern's next name, and on through the name after the next,
// each marked running, taken or next, then `…` for the rest of the sequence.
//
// Every string here goes into the page as text.

import type { FormChange, FormValue } from "/m/ui/client.js";

import type { Refusal } from "./feed.ts";
import { changedValue, isDanger, PANEL_GROUPS, rowLabel, summaryWords } from "./options-model.ts";
import type { PanelField, Word } from "./options-model.ts";
import {
  filledFields, GROUPS, isListField, leaveOutChoice, parsePresets, refusalOf, same, shownValue, sourceNote,
} from "./panel.ts";
import type { Choice, Form, FormRow, Preset, PresetValue } from "./panel.ts";
import type { Kind } from "./preset-model.ts";
import type { AgentNameEntry } from "./prompt-model.ts";

/** The control on a palette's active preset row, and what `e` does there. */
export const EDIT = "Edit";

/** The sheet's save control, for a preset that already exists. */
export const SAVE_PRESET = "Save preset";

/** The sheet's save control, for a preset that does not exist yet. */
export const CREATE_PRESET = "Create preset";

/** The row that copies another preset's own table into a new one. */
export const START_FROM = "Start from";

/** Start from the user's defaults: the new preset holds no row of its own. */
export const YOUR_DEFAULTS = "Your defaults";

/** What a new preset's own rows read as, before it has a saved name. */
export const SET_HERE = "set in this preset";

/** Takes the preset out of the file. The first press asks; the next press does it. */
export const REMOVE = "Remove";

/** The question the first press of Remove shows. */
export const REMOVE_ASK = "Remove this preset?";

/** Reads the preset again after `preset-changed`. */
export const REOPEN = "Reopen";

/** Shows the control for an inline text the page was not sent. */
export const REPLACE = "Replace";

/** What an inline text the page was not sent reads as. */
export const INLINE_KEPT = "inline text, kept";

/** The first group's title. */
export const PRESET_GROUP = "Preset";

/** The catalog's `model` group, titled for what it holds. */
export const HARNESS_GROUP = "Harness";

/** The catalog key of the harness's own group. */
export const MODEL_GROUP = "model";

/** A seat's place when it is not the catalog's project row. */
export const HOME_LABEL = "Home";

/** The preset's name. */
export const NAME_LABEL = "Name";

/** The row name of a seat's home, which is not a catalog row. */
export const HOME = "home";

/** The row name of the name field, which is not a catalog row. */
export const NAME = "name";

/** A save whose table on disk differs from the one the sheet opened on. */
export const CHANGED_CODE = "preset-changed";

/** A new preset, or a rename, whose name that kind already holds. */
export const EXISTS_CODE = "preset-exists";

/** The line that names a project preset's agents. It is not a field. */
export const NAMES_LABEL = "Agent names";

/** Where a project preset's names come from, when it names a project. */
export const FROM_PROJECT = "from the project";

/** What ends the names line: the sequence goes on past the names it lists. */
export const MORE_NAMES = "…";

/** The states the names line marks after a name, as `(running)`; a free name is plain. */
const MARKED = ["running", "taken", "next"];

/** Catalog rows drawn in the Preset group, not again in their own group. */
const LEAD_ROWS = ["project", "identity"] as const;

/** Where a row's value came from, as the form names it. */
export type Source = "preset" | "defaults" | "shipped";

/** One problem a save's answer reports. */
export interface SheetProblem {
  key: string | null;
  problem: string;
  hint: string;
  code: string;
  level: string;
}

/** The sheet, open on one preset. */
export interface Sheet {
  kind: Kind;
  /** The name the sheet opened on. */
  named: string;
  /** The name in the Name field. */
  name: string;
  /** The harness's catalog rows, filled from the preset's form. */
  fields: PanelField[];
  /** The form read for the preset; null until it arrives. */
  form: Form | null;
  /** The same harness's form with no preset, for what a cleared row shows. */
  base: Form | null;
  /** The preset as `/api/presets` listed it when the sheet opened, or when it was reopened. */
  held: Preset;
  /** Values the user set, by row, `home` among them. */
  edited: Record<string, FormValue>;
  /** Rows taken out of the preset. */
  cleared: readonly string[];
  /** Withheld rows whose control the user asked to see. */
  replacing: readonly string[];
  /** The find field. */
  query: string;
  /** Open groups, and open subgroups as `<group>/<sub>`. */
  opened: readonly string[];
  /** The last save's refusal; null when the last save was not refused, or none was made. */
  refusal: Refusal | null;
  /** The rows a `preset-changed` refusal names. */
  differ: readonly string[];
  /** The problems the last refused save reported. */
  problems: readonly SheetProblem[];
  /** A save is in flight. */
  saving: boolean;
  /** The sheet is making a preset, rather than editing one. */
  creating: boolean;
  /** `seat.NAME` or `project.NAME` to copy, or "" for the user's defaults. */
  startFrom: string;
  /** Remove has been pressed once and is waiting for the press that does it. */
  asking: boolean;
}

/** One row as the sheet draws it. */
export interface SheetLine {
  name: string;
  label: string;
  field: PanelField;
  value: FormValue;
  withheld: boolean;
  /** The source line under the row; null at the shipped value. */
  sourceText: string | null;
  /** The row offers Clear. */
  clear: boolean;
  danger: boolean;
  hidden: boolean;
  /** Where a find hit sits; "" otherwise. */
  where: string;
}

/** One subgroup. `name` is "" for the rows that have none, drawn under the group. */
export interface SheetSub {
  name: string;
  lines: SheetLine[];
  words: Word[];
}

/** One group, Preset first and the catalog's groups after it. */
export interface SheetBlock {
  key: string;
  title: string;
  subs: SheetSub[];
  words: Word[];
}

/** What a save's answer holds. `preset` is null when the save was refused. */
export interface Saved {
  refused: Refusal | null;
  rows: string[];
  changed: boolean;
  preset: Preset | null;
  problems: SheetProblem[];
}

function said(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function isTable(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** A sheet open on `preset`, with the Preset group open and nothing else read yet. */
export function openSheet(preset: Preset): Sheet {
  const kind: Kind = preset.kind === "project" ? "project" : "seat";
  return {
    kind, named: preset.name, name: preset.name, fields: [], form: null, base: null, held: preset,
    edited: {}, cleared: [], replacing: [], query: "", opened: [PRESET_GROUP.toLowerCase()],
    refusal: null, differ: [], problems: [], saving: false, creating: false, startFrom: "",
    asking: false,
  };
}

/** A sheet for a new preset of `kind`, started from the user's defaults. */
export function openNew(kind: Kind): Sheet {
  return {
    kind, named: "", name: "", fields: [], form: null, base: null,
    held: { kind, name: "", harness: null, values: [] },
    edited: {}, cleared: [], replacing: [], query: "", opened: [PRESET_GROUP.toLowerCase()],
    refusal: null, differ: [], problems: [], saving: false, creating: true, startFrom: "",
    asking: false,
  };
}

/**
 * The new preset starts from `preset`, or from the user's defaults when `preset` is null
 * or of another kind. Edits are dropped. The typed name, the find field and which groups
 * are open stay. The form is unread, so the next read is not taken as a harness change.
 */
export function setStart(sheet: Sheet, preset: Preset | null): Sheet {
  const same = preset !== null && preset.kind === sheet.kind && preset.name !== "" ? preset : null;
  return {
    ...sheet,
    startFrom: same === null ? "" : `${same.kind}.${same.name}`,
    held: same ?? { kind: sheet.kind, name: "", harness: null, values: [] },
    fields: [], form: null, base: null, edited: {}, cleared: [], replacing: [],
    refusal: null, differ: [], problems: [], saving: false,
  };
}

/**
 * `form` (read with no preset) with `held`'s own table keys laid on it. A copied row reads
 * as this preset's, and an inline text stays withheld. Rows `held` does not set keep the
 * layers under it, so the sheet does not show those as if the new preset set them.
 */
export function overlayOwn(form: Form, held: Preset): Form {
  if (held.values.length === 0) return form;
  const own = new Map(held.values.map((row) => [row.name, row]));
  const rows = form.rows.map((row) => {
    const mine = own.get(row.name);
    if (mine === undefined) return row;
    return {
      ...row, value: mine.value, items: mine.items === null ? null : [...mine.items],
      source: "preset", withheld: mine.value === null && mine.items === null,
    };
  });
  return { ...form, rows };
}

/** Whether `e` edits the active preset: the find field is empty and no modifier is down.
 * Any other `e` is typed into the find field, so a search for a name that contains e works. */
export function editsOnKey(key: string, finding: string, shift: boolean, alt: boolean, ctrl: boolean, meta: boolean): boolean {
  return key === "e" && finding.trim() === "" && !shift && !alt && !ctrl && !meta;
}

/** A row the sheet can draw: the install shows it and it takes input. The place a launch
 * runs in does not matter, and neither does which rows the Options panel keeps. */
export function inSheet(field: PanelField): boolean {
  return field.shown !== false && field.needs_absent !== true && field.owned !== true;
}

/** The catalog rows filled from `form` for the sheet, keeping each row's own note. The
 * source is drawn under the row, not in the note. */
export function presentFields(fields: readonly PanelField[], form: Form | null, choice: Choice): PanelField[] {
  return filledFields(fields, form, choice).map((field, index) => ({ ...field, note: fields[index]?.note }));
}

function heldRow(preset: Preset, name: string): PresetValue | undefined {
  return preset.values.find((row) => row.name === name);
}

function heldHas(sheet: Sheet, name: string): boolean {
  return heldRow(sheet.held, name) !== undefined;
}

function formRow(form: Form | null, name: string): FormRow | undefined {
  return form?.rows.find((row) => row.name === name);
}

function blankOf(field: PanelField | undefined): FormValue {
  if (field === undefined) return "";
  if (field.optional_value === true) return null;
  if (isListField(field)) return [];
  if (field.type === "bool") return "false";
  return null;
}

/** A form row's value as the control spells it. */
function valueFromRow(field: PanelField, row: FormRow): FormValue {
  if (row.withheld) return blankOf(field);
  if (isListField(field)) return row.items ?? [];
  if (field.optional_value === true) {
    if (row.value === null) return null;
    return row.value === "true" ? "" : row.value;
  }
  if (field.type === "bool") return row.value === "true" ? "true" : "false";
  return row.value === null || row.value === "" ? null : row.value;
}

/** What a cleared row shows: the form with no preset, else the row's empty state. */
function underValue(sheet: Sheet, field: PanelField): FormValue {
  const row = formRow(sheet.base, field.name);
  return row === undefined ? blankOf(field) : valueFromRow(field, row);
}

/** The value the row shows now. */
export function fieldValue(sheet: Sheet, field: PanelField): FormValue {
  if (field.name === NAME) return sheet.name;
  if (Object.hasOwn(sheet.edited, field.name)) return sheet.edited[field.name];
  if (sheet.cleared.includes(field.name)) return underValue(sheet, field);
  if (field.name === HOME) return heldRow(sheet.held, HOME)?.value ?? "";
  return shownValue(field);
}

/** Where the row's value came from, as the sheet shows it. A value the user set reads as
 * the preset's own, before it is saved. */
export function sheetSource(sheet: Sheet, name: string): Source {
  if (sheet.cleared.includes(name)) {
    return formRow(sheet.base, name)?.source === "defaults" ? "defaults" : "shipped";
  }
  if (Object.hasOwn(sheet.edited, name) || sheet.replacing.includes(name)) return "preset";
  if (name === HOME) return heldHas(sheet, HOME) ? "preset" : "shipped";
  if (name === NAME) return "preset";
  const source = formRow(sheet.form, name)?.source;
  return source === "preset" || source === "defaults" ? source : "shipped";
}

function namedKey(value: unknown): string {
  return typeof value === "string" ? value.trim() : "";
}

/** The project the sheet names now: a value set here, else the preset's own, else none. */
export function projectKey(sheet: Sheet): string {
  if (Object.hasOwn(sheet.edited, "project")) return namedKey(sheet.edited.project);
  if (sheet.cleared.includes("project")) return "";
  return namedKey(heldRow(sheet.held, "project")?.value);
}

/** The names `/api/agent-names` gives a project preset as the sheet had it when it asked:
 * `path` is what it asked, and `project` the key of the project the names come from, null
 * when the preset names none or projects doesn't know it. */
export interface SheetNames {
  path: string;
  project: string | null;
  names: AgentNameEntry[];
}

/** The read of the names line for the sheet as it is now: the project it names and its
 * name. Null for a seat, and for a project preset with neither. */
export function namesPath(sheet: Sheet): string | null {
  if (sheet.kind !== "project") return null;
  const query = new URLSearchParams();
  const project = projectKey(sheet);
  const name = sheet.name.trim() || sheet.named;
  if (project !== "") query.set("project", project);
  if (name !== "") query.set(NAME, name);
  const said = query.toString();
  return said === "" ? null : `api/agent-names?${said}`;
}

/** `/api/agent-names`'s answer to `path`, or null when it has no names: no comms, a preset
 * that sets `identity`, or an answer that can't be read. */
export function parseSheetNames(path: string, data: unknown): SheetNames | null {
  if (typeof data !== "object" || data === null) return null;
  const asked = (data as Record<string, unknown>).asked;
  if (typeof asked !== "object" || asked === null) return null;
  const { project, names } = asked as Record<string, unknown>;
  if (!Array.isArray(names)) return null;
  const rows = names.filter((row): row is AgentNameEntry => typeof row === "object" && row !== null
    && typeof row.name === "string" && typeof row.state === "string" && typeof row.source === "string");
  if (rows.length === 0) return null;
  return { path, project: typeof project === "string" && project !== "" ? project : null, names: rows };
}

/**
 * The names line of a project preset's sheet: the names `read` gives, while it answers
 * the sheet as it is now. Null for a seat, for no read, and while a read for the sheet's
 * Project or Name as they are now has not come back.
 */
export function sheetNames(sheet: Sheet, read: SheetNames | null): SheetNames | null {
  if (read === null) return null;
  const path = namesPath(sheet);
  return path !== null && path === read.path ? read : null;
}

/** The mark the names line puts after `entry`'s name, as `(running)`; null for none. */
export function nameMark(entry: AgentNameEntry): string | null {
  return MARKED.includes(entry.state) ? entry.state : null;
}

/** The line under a row; null when the value is the shipped one. */
export function sourceLine(sheet: Sheet, name: string): string | null {
  const source = sheetSource(sheet, name);
  if (source === "shipped" || name === NAME) return null;
  if (sheet.creating && source === "preset") return SET_HERE;
  const choice: Choice = { kind: sheet.kind, name: sheet.name.trim() || sheet.named };
  return sourceNote(source, source === "preset" ? choice : { kind: "", name: "" });
}

/** Whether the row is an inline text the page was not sent, still kept. */
export function isWithheld(sheet: Sheet, name: string): boolean {
  if (sheet.cleared.includes(name) || sheet.replacing.includes(name) || Object.hasOwn(sheet.edited, name)) return false;
  return formRow(sheet.form, name)?.withheld === true;
}

function textField(name: string, label: string): PanelField {
  return { name, type: "string", label };
}

function leadField(sheet: Sheet, name: string, label: string): PanelField | null {
  const found = sheet.fields.find((field) => field.name === name);
  if (found !== undefined && (inSheet(found) || heldHas(sheet, name))) return found;
  return null;
}

/** Name, then Project, Home for a seat, and Identity for a seat. */
export function leadLines(sheet: Sheet): SheetLine[] {
  const lines: SheetLine[] = [lineFor(sheet, textField(NAME, NAME_LABEL))];
  const project = leadField(sheet, "project", "Project");
  if (project !== null) lines.push(lineFor(sheet, project));
  if (sheet.kind === "seat") lines.push(lineFor(sheet, textField(HOME, HOME_LABEL)));
  if (sheet.kind === "seat") {
    const identity = leadField(sheet, "identity", "Identity");
    if (identity !== null) lines.push(lineFor(sheet, identity));
  }
  return lines;
}

function looseFields(sheet: Sheet): PanelField[] {
  return sheet.fields.filter((field) => inSheet(field) && said(field.group) === ""
    && !(LEAD_ROWS as readonly string[]).includes(field.name));
}

function lineFor(sheet: Sheet, field: PanelField, where = ""): SheetLine {
  const value = fieldValue(sheet, field);
  return {
    name: field.name, label: rowLabel(field), field, value, where,
    withheld: isWithheld(sheet, field.name),
    sourceText: sourceLine(sheet, field.name),
    clear: field.name !== NAME && sheetSource(sheet, field.name) === "preset",
    danger: isDanger(field, value),
    hidden: field.hidden === true,
  };
}

function wordsOf(lines: readonly SheetLine[]): Word[] {
  const fields = lines.filter((line) => line.name !== NAME && line.name !== HOME).map((line) => line.field);
  const set = Object.fromEntries(lines.map((line) => [line.name, line.value]));
  return summaryWords(fields, set);
}

function subOf(name: string, lines: SheetLine[]): SheetSub {
  return { name, lines, words: wordsOf(lines) };
}

/** The Preset group, then the harness's group, then the Options panel's groups, then any
 * group those lists lack. A subgroup a listed group lacks follows the listed ones. */
export function sheetBlocks(sheet: Sheet): SheetBlock[] {
  const loose = looseFields(sheet).map((field) => lineFor(sheet, field));
  const lead = leadLines(sheet);
  const presetLines = [...lead, ...loose];
  const blocks: SheetBlock[] = [{
    key: "preset", title: PRESET_GROUP, subs: [subOf("", presetLines)], words: wordsOf(presetLines),
  }];
  const grouped = new Map<string, PanelField[]>();
  for (const field of sheet.fields) {
    if (!inSheet(field) || (LEAD_ROWS as readonly string[]).includes(field.name)) continue;
    const key = said(field.group);
    if (key === "") continue;
    const list = grouped.get(key);
    if (list === undefined) grouped.set(key, [field]);
    else list.push(field);
  }
  const order = [MODEL_GROUP, ...PANEL_GROUPS.map((group) => group.key)];
  for (const key of grouped.keys()) {
    if (!order.includes(key)) order.push(key);
  }
  for (const key of order) {
    const mine = grouped.get(key);
    if (mine === undefined) continue;
    const known = PANEL_GROUPS.find((group) => group.key === key);
    const subNames = known === undefined ? [] : [...known.subs];
    for (const field of mine) {
      const sub = said(field.sub);
      if (sub !== "" && !subNames.includes(sub)) subNames.push(sub);
    }
    const subs: SheetSub[] = [];
    for (const name of [...subNames, ""]) {
      const rows = mine.filter((field) => said(field.sub) === name);
      if (rows.length === 0) continue;
      subs.push(subOf(name, rows.map((field) => lineFor(sheet, field))));
    }
    const lines = subs.flatMap((sub) => sub.lines);
    const title = key === MODEL_GROUP ? HARNESS_GROUP : known?.title ?? titled(key);
    blocks.push({ key, title, subs, words: wordsOf(lines) });
  }
  return blocks;
}

function titled(key: string): string {
  const words = key.replace(/-/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** The rows the find field matches, in the sheet's order. An empty query matches nothing. */
export function sheetMatches(sheet: Sheet, query: string): SheetLine[] {
  const asked = query.trim().toLowerCase();
  if (asked === "") return [];
  const out: SheetLine[] = [];
  for (const block of sheetBlocks(sheet)) {
    for (const sub of block.subs) {
      for (const line of sub.lines) {
        const texts = [line.label, line.name, said(line.field.doc)];
        if (!texts.some((text) => text.toLowerCase().includes(asked))) continue;
        const where = sub.name === "" ? block.title : `${block.title} › ${sub.name}`;
        out.push({ ...line, where });
      }
    }
  }
  return out;
}

function dropRefusal(sheet: Sheet): Pick<Sheet, "refusal" | "differ" | "problems" | "asking"> {
  return { refusal: null, differ: [], problems: [], asking: false };
}

/** The name field takes `name`. */
export function editName(sheet: Sheet, name: string): Sheet {
  return { ...sheet, name, ...dropRefusal(sheet) };
}

function groupMates(name: string): readonly string[] {
  return (GROUPS.find((group) => group.includes(name)) ?? []).filter((item) => item !== name);
}

/** Whether `value` sets nothing the table would hold. */
function isEmpty(field: PanelField, value: FormValue): boolean {
  return sendValue(field, value) === null;
}

/** The value the row held when the sheet opened, as the control spells the form's fill.
 * Home is the preset's own text. */
function originalValue(sheet: Sheet, field: PanelField): FormValue {
  if (field.name === HOME) return heldRow(sheet.held, HOME)?.value ?? "";
  const found = sheet.fields.find((item) => item.name === field.name);
  return shownValue(found ?? field);
}

/**
 * One change of a row. A value put back to what the form filled shows as untouched. Setting
 * one row of a group clears the others the preset holds, so the sheet shows one of them.
 */
export function editField(sheet: Sheet, field: PanelField, change: FormChange): Sheet {
  if (field.name === NAME) return editName(sheet, typeof change.value === "string" ? change.value : sheet.name);
  const next = changedValue(field, fieldValue(sheet, field), change);
  const edited = { ...sheet.edited };
  let cleared = [...sheet.cleared];
  let replacing = sheet.replacing.filter((name) => name !== field.name);
  // A value put back to the one the preset itself filled is untouched. A value the user
  // sets equal to the layers under the preset is still theirs: it holds if those layers change.
  const pinned = formRow(sheet.form, field.name)?.source === "preset" || (field.name === HOME && heldHas(sheet, HOME));
  if (same(next, originalValue(sheet, field)) && pinned) {
    delete edited[field.name];
    cleared = cleared.filter((item) => item !== field.name);
  } else {
    edited[field.name] = next;
    cleared = cleared.filter((item) => item !== field.name);
  }
  if (!isEmpty(field, next)) {
    for (const name of groupMates(field.name)) {
      const other = sheet.fields.find((item) => item.name === name);
      if (other === undefined || !inSheet(other)) continue;
      delete edited[name];
      replacing = replacing.filter((item) => item !== name);
      if (heldHas(sheet, name)) {
        if (!cleared.includes(name)) cleared.push(name);
      } else {
        cleared = cleared.filter((item) => item !== name);
      }
    }
  }
  return { ...sheet, edited, cleared, replacing, ...dropRefusal(sheet) };
}

/** Takes `name` out of the preset. A row the preset does not hold just loses the user's edit. */
export function clearRow(sheet: Sheet, name: string): Sheet {
  const edited = { ...sheet.edited };
  delete edited[name];
  const replacing = sheet.replacing.filter((item) => item !== name);
  const cleared = heldHas(sheet, name) && !sheet.cleared.includes(name)
    ? [...sheet.cleared, name]
    : sheet.cleared.filter((item) => item !== name);
  return { ...sheet, edited, replacing, cleared, ...dropRefusal(sheet) };
}

/** Reveals the control for a withheld text. The text stays until the user sets or clears it. */
export function replaceRow(sheet: Sheet, name: string): Sheet {
  if (sheet.replacing.includes(name)) return sheet;
  return { ...sheet, replacing: [...sheet.replacing, name], ...dropRefusal(sheet) };
}

/** The find field takes `query`. */
export function setQuery(sheet: Sheet, query: string): Sheet {
  return { ...sheet, query };
}

/** Opens or closes a group or a subgroup. */
export function toggleOpen(sheet: Sheet, key: string): Sheet {
  const opened = new Set(sheet.opened);
  if (!opened.delete(key)) opened.add(key);
  return { ...sheet, opened: [...opened] };
}

/**
 * The form read for the sheet. When the harness changed, a row the preset holds that the
 * new harness does not offer is cleared, home aside: the table cannot keep another
 * harness's row.
 */
export function adoptForms(sheet: Sheet, fields: readonly PanelField[], form: Form, base: Form,
                           harnessChanged: boolean): Sheet {
  const names = new Set(fields.map((field) => field.name));
  const edited = Object.fromEntries(Object.entries(sheet.edited).filter(([name]) =>
    name === HOME || name === NAME || names.has(name)));
  const cleared = [...sheet.cleared];
  if (harnessChanged) {
    for (const row of sheet.held.values) {
      if (row.name === HOME || names.has(row.name) || cleared.includes(row.name)) continue;
      cleared.push(row.name);
    }
  }
  const replacing = sheet.replacing.filter((name) => names.has(name) && !cleared.includes(name));
  return { ...sheet, fields: [...fields], form, base, edited, cleared, replacing };
}

/** The sheet reads `preset` again and lets go of every unsaved edit. The find field and
 * which groups are open stay. */
export function reopenSheet(sheet: Sheet, preset: Preset): Sheet {
  const fresh = openSheet(preset);
  return { ...fresh, query: sheet.query, opened: sheet.opened };
}

/** The first press of Remove: the sheet asks, and the next press is the one that does it.
 * An edit of a row lets the question go. */
export function askRemove(sheet: Sheet): Sheet {
  return sheet.creating ? sheet : { ...sheet, asking: true };
}

/** The body of `POST /api/preset-remove` for the preset the sheet opened on, or null
 * while creating. `was` is that preset's table. */
export function presetRemove(sheet: Sheet): Record<string, unknown> | null {
  if (sheet.creating || sheet.named === "") return null;
  return { kind: sheet.kind, name: sheet.named, ...wasOf(sheet.held) };
}

/** Whether Save can be pressed: the form has arrived, a save is not already in flight, and
 * the name is not empty. */
export function canSave(sheet: Sheet): boolean {
  return sheet.form !== null && !sheet.saving && sheet.name.trim() !== "";
}

/** A value as the save spells it; null when the row sets nothing. */
function sendValue(field: PanelField | undefined, value: FormValue): string | string[] | null {
  if (Array.isArray(value)) return value.length > 0 ? [...value] : null;
  if (field?.optional_value === true) {
    if (value === null) return null;
    // An optional switch left on with no text is the row's on state, spelled `true`.
    if (value === "") return "true";
    return String(value);
  }
  if (field?.type === "bool") return value === "true" || value === "false" ? value : null;
  if (typeof value === "string" && field !== undefined && value === leaveOutChoice(field)) return null;
  if (value === null || value === "") return null;
  if (typeof value === "string") return value;
  return null;
}

function wasOf(preset: Preset): { was: Record<string, string | string[]>; was_rows: string[] } {
  const was: Record<string, string | string[]> = {};
  const was_rows: string[] = [];
  for (const row of preset.values) {
    was_rows.push(row.name);
    was[row.name] = row.items !== null ? [...row.items] : row.value ?? "";
  }
  return { was, was_rows };
}

/**
 * The body of `POST /api/preset`, or null when the control cannot be pressed. For a preset
 * that exists, `values` holds each row whose source is the preset, as shown, and each row
 * the user set, and `was` is the table the sheet opened on. For a new preset, `values`
 * holds only rows the user set: rows copied from Start from stay out, so their bytes,
 * an inline text among them, are copied. `start_from` names that preset when there is
 * one. A withheld text the user neither replaced nor cleared is absent. A row the user
 * cleared, or emptied, is named in `cleared` and not sent empty.
 */
export function presetSave(sheet: Sheet): Record<string, unknown> | null {
  if (!canSave(sheet)) return null;
  const values: Record<string, string | string[]> = {};
  const cleared = new Set<string>();
  const creating = sheet.creating;
  const consider = (name: string, field: PanelField | undefined): void => {
    if (name === NAME) return;
    const held = heldHas(sheet, name);
    const touched = Object.hasOwn(sheet.edited, name) || sheet.cleared.includes(name)
      || sheet.replacing.includes(name);
    if (sheet.replacing.includes(name) && !Object.hasOwn(sheet.edited, name) && !sheet.cleared.includes(name)) return;
    if (isWithheld(sheet, name)) return;
    if (creating && !touched) return;
    if (sheet.cleared.includes(name)) {
      if (held) cleared.add(name);
      return;
    }
    const current = field === undefined ? fieldValue(sheet, textField(name, name)) : fieldValue(sheet, field);
    const sent = sendValue(field, current);
    if (sent === null) {
      if (held && (touched || (!creating && sheetSource(sheet, name) === "preset"))) cleared.add(name);
      return;
    }
    if (creating || sheetSource(sheet, name) === "preset" || touched) values[name] = sent;
  };
  for (const field of sheet.fields) {
    if (inSheet(field)) consider(field.name, field);
  }
  if (sheet.kind === "seat" || heldHas(sheet, HOME) || Object.hasOwn(sheet.edited, HOME) || sheet.cleared.includes(HOME)) {
    consider(HOME, textField(HOME, HOME_LABEL));
  }
  // A row the new harness does not offer was cleared without a field left to draw.
  for (const name of sheet.cleared) {
    if (heldHas(sheet, name)) cleared.add(name);
  }
  const name = sheet.name.trim();
  const body: Record<string, unknown> = { kind: sheet.kind, name, values, cleared: [...cleared] };
  if (creating) {
    if (sheet.startFrom !== "") body.start_from = sheet.startFrom;
    return body;
  }
  Object.assign(body, wasOf(sheet.held));
  if (name !== sheet.named) body.old_name = sheet.named;
  return body;
}

function problemsOf(data: unknown): SheetProblem[] {
  if (!Array.isArray(data)) return [];
  return data.filter((item): item is Record<string, unknown> => isTable(item) && typeof item.problem === "string")
    .map((item) => ({
      key: typeof item.key === "string" ? item.key : null,
      problem: item.problem as string,
      hint: typeof item.hint === "string" ? item.hint : "",
      code: typeof item.code === "string" ? item.code : "",
      level: typeof item.level === "string" ? item.level : "error",
    }));
}

/** A save's answer; null when `data` is not one. */
export function parseSaved(data: unknown): Saved | null {
  if (!isTable(data) || !("refused" in data)) return null;
  const preset = data.preset == null ? null : parsePresets({
    state: "up", detail: null, presets: [data.preset], problems: [],
  })?.presets[0] ?? null;
  return {
    refused: refusalOf(data.refused),
    rows: Array.isArray(data.rows) ? data.rows.filter((item): item is string => typeof item === "string") : [],
    changed: data.changed === true,
    preset,
    problems: problemsOf(data.problems),
  };
}

/**
 * The sheet after a save's answer. Null means the save was accepted and the sheet closes.
 * `preset-changed` keeps the edits and names the rows; any other refusal stays, under the
 * row it names.
 */
export function applyAnswer(sheet: Sheet, saved: Saved): Sheet | null {
  if (saved.refused === null) return null;
  if (saved.refused.code === CHANGED_CODE) {
    return { ...sheet, saving: false, refusal: saved.refused, differ: saved.rows, problems: saved.problems };
  }
  return { ...sheet, saving: false, refusal: saved.refused, differ: [], problems: saved.problems };
}

/** The words a refusal with no row shows at the top of the sheet; null when the refusal
 * belongs under a row, or there is none. `preset-changed` is this line, with Reopen. */
export function bannerText(sheet: Sheet): string | null {
  const refusal = sheet.refusal;
  if (refusal === null || refusal.code === EXISTS_CODE) return null;
  if (refusal.code !== CHANGED_CODE && refusal.row) return null;
  if (refusal.code !== CHANGED_CODE && sheet.problems.some((problem) => problem.key && problem.level === "error")) {
    return null;
  }
  return [refusal.problem, refusal.hint].filter((text) => text !== "").join(" ");
}

/** The words under the row `name`, from the save's problems or its refusal; null for none. */
export function problemText(sheet: Sheet, name: string): string | null {
  if (sheet.refusal?.code === CHANGED_CODE) return null;
  if (sheet.refusal?.code === EXISTS_CODE) {
    if (name !== NAME) return null;
    const hint = sheet.refusal.hint;
    return hint === "" ? sheet.refusal.problem : `${sheet.refusal.problem} ${sheet.refusal.hint}`;
  }
  const found = sheet.problems.find((problem) => problem.key === name && problem.level === "error");
  const refusal = found === undefined && sheet.refusal?.row === name ? sheet.refusal : null;
  const problem = found?.problem ?? refusal?.problem;
  if (problem === undefined) return null;
  const hint = found?.hint ?? refusal?.hint ?? "";
  return hint === "" ? problem : `${problem} ${hint}`;
}

/** The sheet's title: `Seat preset <name>`, or `New seat preset` while creating. */
export function sheetTitle(sheet: Sheet): string {
  const kind = sheet.kind === "seat" ? "Seat preset" : "Project preset";
  if (sheet.creating) return `New ${kind.toLowerCase()}`;
  return `${kind} ${sheet.name.trim() || sheet.named}`;
}

/** The line under the title. */
export function sheetSub(sheet: Sheet): string {
  return sheet.kind === "seat" ? "a named agent, with its project" : "where to work, by project";
}
