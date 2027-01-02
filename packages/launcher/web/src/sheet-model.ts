// The side sheet for one preset, worked out with no DOM so the Node tests can drive it.
// prompt.ts draws it with the Options panel's frame and the shell's form renderer.
//
// The sheet opens on a preset the palette names, or on a new one of either kind. A Preset
// group comes first: Name, Project where this install shows that row or the preset already
// sets it, Home for a seat, Identity for a seat where it is shown or already set, and
// Listed. Listed is no catalog row and no launch setting: `Not set` leaves `listed` out of
// the table, so the lists follow the run queue's lanes, and `Yes` and `No` write it true or
// false. Like any row the preset holds, another edit sends it again as it is. A
// new preset also offers Start from, which copies another preset of the same kind, or
// starts from the user's defaults with no rows set. Then every catalog row of the
// preset's harness, in the catalog's groups, including the rows the Options panel leaves
// out (the place, the first turn, the harness's own group), except `start_text_off`.
// The page draws the start-cost part in that row's place, so the groups and their
// summaries leave it out. A subgroup or a group that then holds nothing is left out.
// The find field still matches that row's label, name and doc, as that one row. A group
// or a row the catalog gains later arrives here with the others; nothing here is a fixed
// list of row names.
// The launch's mode does not decide: a preset can set any row the install shows.
//
// A row says where its value came from. Shipped says nothing. The preset's own rows offer
// Clear, and so does a row the user has set in the sheet. Clear, or emptying a text the
// preset holds, takes the row out of the table; the sheet then shows what the layers under
// the preset give. A value the user sets is written even when it equals those layers.
// Emptying `start_text_off` where `[defaults]` gives it a list writes it empty instead,
// since there an empty list says that nothing is off; emptying any other list clears it.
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
// The start-cost part reads `startOff` and tells `takeStartOff`. What it told comes back
// in that order. Until it tells, the list is the one set here, null where the row is
// cleared or the preset has none, and `[]` where the preset holds the row empty. Null
// does what Clear does. The saved names in any order leave the row as it was, so a save
// writes nothing new; any other list, a name with no row among it, is the person's.
//
// `sheetCount` is the launch to count for the sheet as it stands: the preset it opened
// on, or the one under Start from, and each row set here. A cleared row is the value the
// form with no preset gives, or left out where that form gives none. A row emptied by
// hand is left out. `start_text_off` and the name are not in it; the part sends the list.
// `home` is not a launch row. Set here, a path (`/`, `\`, or starting with `~` or `.`)
// is `cwd` and any other text is `project`. Cleared or emptied, it is left out of the
// count: the route refuses `home` in `leave_out`, so the count keeps the saved home until
// the save. `off_posture` is set only when a permission row is set here. Nothing of
// `form_version`, `resolution` or `filled` is sent. While the harness set here is not the
// form's yet, the launch is the one without that change. An attachment added or taken out
// here is not in it: the launch names the saved preset, and the route reads that preset's
// children. The find field, which groups are open and a refusal do not change it.
//
// Every string here goes into the page as text.

import type { FormChange, FormValue } from "/m/ui/client.js";

import type { Refusal } from "./feed.ts";
import { refusalNote } from "./fill-model.ts";
import { childLeaveOutFlag } from "./fill-model.ts";
import {
  changedValue, childForm, DEFAULT_START, isDanger, isNotYet, PANEL_GROUPS, REPORT_PREFIX, rowLabel, summaryWords,
} from "./options-model.ts";
import type { ChildFormKind, PanelField, Word } from "./options-model.ts";
import {
  filledFields, GROUPS, isListField, leaveOutChoice, parsePresets, refusalOf, same, shownValue, sourceNote,
} from "./panel.ts";
import type {
  ChildAttachment, ChildFields, ChildKeys, ChildSummary, Choice, Form, FormRow, Preset, PresetValue,
} from "./panel.ts";
import type { Kind } from "./preset-model.ts";
import type { OffList } from "./start-cost-model.ts";
import type { AgentNameEntry } from "./prompt-model.ts";

/** The control on a palette's active preset row, and what `e` does there. */
export const EDIT = "Edit";

/** The row a preset may hold as an empty list over the list `[defaults]` gives. */
export const START_TEXT_OFF = "start_text_off";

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

/** The row name of whether the lists of agents and setups show the preset, which is not a
 * catalog row and no launch setting. */
export const LISTED = "listed";

/** The Listed line's label. */
export const LISTED_LABEL = "Listed";

/** The Listed line's three choices: the file leaves the row out, `listed = true`, and
 * `listed = false`. */
export const LISTED_UNSET = "Not set";
export const LISTED_YES = "Yes";
export const LISTED_NO = "No";

/** A save whose table on disk differs from the one the sheet opened on. */
export const CHANGED_CODE = "preset-changed";

/** A new preset, or a rename, whose name that kind already holds. */
export const EXISTS_CODE = "preset-exists";

/** The line that names a project preset's agents. It is not a field. */
export const NAMES_LABEL = "Agent names";

/** Where a project preset's names come from, when they come from a project projects knows. */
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
  /** The start-cost part has told its list. Until then the list is the row's. */
  partTold: boolean;
  /** The list the part told, in its order. Null is Clear. */
  toldOff: OffList;
  /** Remove has been pressed once and is waiting for the press that does it. */
  asking: boolean;
  /** Attachments added or edited here, each as its complete table of override rows. */
  attach: Record<string, Record<string, FormValue>>;
  /** Attachments of the preset to take out. */
  detach: readonly string[];
  /** Attachments whose overrides are drawn open. */
  childOpen: readonly string[];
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
    partTold: false, toldOff: null,
    asking: false, attach: {}, detach: [], childOpen: [],
  };
}

/** A sheet for a new preset of `kind`, started from the user's defaults. */
export function openNew(kind: Kind): Sheet {
  return {
    kind, named: "", name: "", fields: [], form: null, base: null,
    held: { kind, name: "", harness: null, values: [] },
    edited: {}, cleared: [], replacing: [], query: "", opened: [PRESET_GROUP.toLowerCase()],
    refusal: null, differ: [], problems: [], saving: false, creating: true, startFrom: "",
    partTold: false, toldOff: null,
    asking: false, attach: {}, detach: [], childOpen: [],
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
    refusal: null, differ: [], problems: [], saving: false, attach: {}, detach: [], childOpen: [],
    partTold: false, toldOff: null,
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

/** Whether the preset holds row `name` spelled as no value and no items. */
function heldEmpty(sheet: Sheet, name: string): boolean {
  const held = heldRow(sheet.held, name);
  return held !== undefined && held.value === null && (held.items === null || held.items.length === 0);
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
  if (field.name === LISTED) return sheet.cleared.includes(LISTED) ? LISTED_UNSET : listedWord(heldRow(sheet.held, LISTED));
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
  if (name === HOME || name === LISTED) return heldHas(sheet, name) ? "preset" : "shipped";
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

/** The Listed line's field: a pick of its three choices. */
export function listedField(): PanelField {
  return { name: LISTED, type: "enum", label: LISTED_LABEL, values: [LISTED_UNSET, LISTED_YES, LISTED_NO] };
}

/** The Listed choice the preset's own `listed` reads as. */
function listedWord(row: PresetValue | undefined): string {
  if (row?.value === "true") return LISTED_YES;
  if (row?.value === "false") return LISTED_NO;
  return LISTED_UNSET;
}

function leadField(sheet: Sheet, name: string, label: string): PanelField | null {
  const found = sheet.fields.find((field) => field.name === name);
  if (found !== undefined && (inSheet(found) || heldHas(sheet, name))) return found;
  return null;
}

/** Name, then Project, Home for a seat, Identity for a seat, and Listed. */
export function leadLines(sheet: Sheet): SheetLine[] {
  const lines: SheetLine[] = [lineFor(sheet, textField(NAME, NAME_LABEL))];
  const project = leadField(sheet, "project", "Project");
  if (project !== null) lines.push(lineFor(sheet, project));
  if (sheet.kind === "seat") lines.push(lineFor(sheet, textField(HOME, HOME_LABEL)));
  if (sheet.kind === "seat") {
    const identity = leadField(sheet, "identity", "Identity");
    if (identity !== null) lines.push(lineFor(sheet, identity));
  }
  lines.push(lineFor(sheet, listedField()));
  return lines;
}

function looseFields(fields: readonly PanelField[]): PanelField[] {
  return fields.filter((field) => inSheet(field) && said(field.group) === ""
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
  const fields = lines.filter((line) => line.name !== NAME && line.name !== HOME && line.name !== LISTED)
    .map((line) => line.field);
  const set = Object.fromEntries(lines.map((line) => [line.name, line.value]));
  return summaryWords(fields, set);
}

function subOf(name: string, lines: SheetLine[]): SheetSub {
  return { name, lines, words: wordsOf(lines) };
}

/** The Preset group, then the harness's group, then the Options panel's groups, then any
 * group those lists lack. A subgroup a listed group lacks follows the listed ones.
 * `drawStart` keeps `start_text_off` for the find field. Otherwise that row is left out,
 * and a subgroup or a group that then holds nothing is left out with it. */
function blocksOf(sheet: Sheet, drawStart: boolean): SheetBlock[] {
  const fields = drawStart ? sheet.fields : sheet.fields.filter((field) => field.name !== START_TEXT_OFF);
  const loose = looseFields(fields).map((field) => lineFor(sheet, field));
  const lead = leadLines(sheet);
  const presetLines = [...lead, ...loose];
  const blocks: SheetBlock[] = [{
    key: "preset", title: PRESET_GROUP, subs: [subOf("", presetLines)], words: wordsOf(presetLines),
  }];
  const grouped = new Map<string, PanelField[]>();
  for (const field of fields) {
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
    if (subs.length === 0) continue;
    const lines = subs.flatMap((sub) => sub.lines);
    const title = key === MODEL_GROUP ? HARNESS_GROUP : known?.title ?? titled(key);
    blocks.push({ key, title, subs, words: wordsOf(lines) });
  }
  return blocks;
}

/** The Preset group, then the harness's group, then the Options panel's groups, then any
 * group those lists lack. `start_text_off` is left out: the page draws the part there. */
export function sheetBlocks(sheet: Sheet): SheetBlock[] {
  return blocksOf(sheet, false);
}

function titled(key: string): string {
  const words = key.replace(/-/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** The rows the find field matches, in the sheet's order. An empty query matches nothing.
 * `start_text_off` matches on its label, its name or its doc, as one row. */
export function sheetMatches(sheet: Sheet, query: string): SheetLine[] {
  const asked = query.trim().toLowerCase();
  if (asked === "") return [];
  const out: SheetLine[] = [];
  for (const block of blocksOf(sheet, true)) {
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
  if (field.name === LISTED) return listedWord(heldRow(sheet.held, LISTED));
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
  const pinned = formRow(sheet.form, field.name)?.source === "preset"
    || ((field.name === HOME || field.name === LISTED) && heldHas(sheet, field.name));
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
  const out: Sheet = { ...sheet, edited, cleared, replacing, ...dropRefusal(sheet) };
  return field.name === START_TEXT_OFF ? { ...out, partTold: false, toldOff: null } : out;
}

/** Takes `name` out of the preset. A row the preset does not hold just loses the user's edit. */
export function clearRow(sheet: Sheet, name: string): Sheet {
  const edited = { ...sheet.edited };
  delete edited[name];
  const replacing = sheet.replacing.filter((item) => item !== name);
  const cleared = heldHas(sheet, name) && !sheet.cleared.includes(name)
    ? [...sheet.cleared, name]
    : sheet.cleared.filter((item) => item !== name);
  const next: Sheet = { ...sheet, edited, replacing, cleared, ...dropRefusal(sheet) };
  return name === START_TEXT_OFF ? { ...next, partTold: false, toldOff: null } : next;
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
    name === HOME || name === NAME || name === LISTED || names.has(name)));
  const cleared = [...sheet.cleared];
  if (harnessChanged) {
    for (const row of sheet.held.values) {
      if (row.name === HOME || row.name === LISTED || names.has(row.name) || cleared.includes(row.name)) continue;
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
  return { ...fresh, query: sheet.query, opened: sheet.opened, childOpen: sheet.childOpen };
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
  return { kind: sheet.kind, name: sheet.named, ...wasOf(sheet.held, sheet.fields) };
}

/** Whether Save can be pressed: the form has arrived, a save is not already in flight, and
 * the name is not empty. */
export function canSave(sheet: Sheet): boolean {
  return sheet.form !== null && !sheet.saving && sheet.name.trim() !== "";
}

/** A value as the save spells it; null when the row sets nothing. */
function sendValue(field: PanelField | undefined, value: FormValue): string | string[] | null {
  if (field?.name === LISTED) return value === LISTED_YES ? "true" : value === LISTED_NO ? "false" : null;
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

/**
 * The table the sheet opened on, as a save or a removal sends it: each row in `was_rows`,
 * and in `was` as `/api/presets` spelled it. A row spelled with no value and no items is
 * an empty list where its field is a list, sent `[]`, and a withheld text where it is
 * another field, sent `""`; one whose field `fields` does not hold goes in `was_rows` alone.
 */
function wasOf(preset: Preset, fields: readonly PanelField[]): { was: Record<string, string | string[]>; was_rows: string[] } {
  const was: Record<string, string | string[]> = {};
  const was_rows: string[] = [];
  for (const row of preset.values) {
    was_rows.push(row.name);
    if (row.items !== null) {
      was[row.name] = [...row.items];
    } else if (row.value !== null) {
      was[row.name] = row.value;
    } else {
      const field = fields.find((item) => item.name === row.name);
      if (field !== undefined) was[row.name] = isListField(field) ? [] : "";
    }
  }
  return { was, was_rows };
}

/** Whether the form with no preset gives `name` a list from `[defaults]` that is not empty. */
function defaultsList(sheet: Sheet, name: string): boolean {
  const row = formRow(sheet.base, name);
  return row !== undefined && row.source === "defaults" && row.items !== null && row.items.length > 0;
}

/**
 * The body of `POST /api/preset`, or null when the control cannot be pressed. For a preset
 * that exists, `values` holds each row whose source is the preset, as shown, and each row
 * the user set, and `was` is the table the sheet opened on. For a new preset, `values`
 * holds only rows the user set: rows copied from Start from stay out, so their bytes,
 * an inline text among them, are copied. `start_from` names that preset when there is
 * one. A withheld text the user neither replaced nor cleared is absent. A row the user
 * cleared, or emptied, is named in `cleared` and not sent empty; an empty list the preset
 * holds that the user left alone is neither sent nor cleared, so the file keeps it. The
 * one list sent empty is `start_text_off` the user emptied over a list `[defaults]` gives
 * (`START_TEXT_OFF`): `[]` there says that nothing is off.
 */
export function presetSave(sheet: Sheet, child: ChildFields | null = null): Record<string, unknown> | null {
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
      // An empty list the file holds (spelled with no value and no items) that the user
      // left alone stays as it is: the save keeps every row it is not given, and
      // `skills = []` is a value of its own.
      if (!touched && field !== undefined && isListField(field) && heldEmpty(sheet, name)) return;
      if (touched && name === START_TEXT_OFF && Array.isArray(current) && defaultsList(sheet, name)) {
        values[name] = [];
        return;
      }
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
  consider(LISTED, listedField());
  // A row the new harness does not offer was cleared without a field left to draw.
  for (const name of sheet.cleared) {
    if (heldHas(sheet, name)) cleared.add(name);
  }
  const name = sheet.name.trim();
  const body: Record<string, unknown> = { kind: sheet.kind, name, values, cleared: [...cleared] };
  Object.assign(body, attachmentSave(sheet, child));
  if (creating) {
    if (sheet.startFrom !== "") body.start_from = sheet.startFrom;
    return body;
  }
  Object.assign(body, wasOf(sheet.held, sheet.fields));
  if (name !== sheet.named) body.old_name = sheet.named;
  return body;
}

/** The preset's own `start_text_off`: a copy of its items, `[]` where it holds the row
 * empty, or null where it holds none. */
function heldOff(sheet: Sheet): OffList {
  const held = heldRow(sheet.held, START_TEXT_OFF);
  if (held === undefined) return null;
  if (held.items !== null && held.items.length > 0) return [...held.items];
  return held.value === null ? [] : null;
}

/** Whether two lists hold the same names, order aside. A repeated name counts. */
function sameNames(left: readonly string[], right: readonly string[]): boolean {
  if (left.length !== right.length) return false;
  const rest = [...right];
  for (const name of left) {
    const at = rest.indexOf(name);
    if (at < 0) return false;
    rest.splice(at, 1);
  }
  return true;
}

/** The list the start-cost part shows: the one it told, in that order, else the one set
 * here, else the preset's. */
export function startOff(sheet: Sheet): OffList {
  if (sheet.partTold) return sheet.toldOff === null ? null : [...sheet.toldOff];
  if (sheet.cleared.includes(START_TEXT_OFF)) return null;
  if (Object.hasOwn(sheet.edited, START_TEXT_OFF)) {
    const value = sheet.edited[START_TEXT_OFF];
    return Array.isArray(value) ? [...value] : null;
  }
  return heldOff(sheet);
}

/** The sheet after the part tells `off`. Null clears the row. The saved names in any
 * order leave the row untouched. Any other list is kept as told, in that order. */
export function takeStartOff(sheet: Sheet, off: OffList): Sheet {
  if (off === null) return { ...clearRow(sheet, START_TEXT_OFF), partTold: true, toldOff: null };
  const told = [...off];
  const saved = heldOff(sheet);
  const drop = sheet.cleared.filter((name) => name !== START_TEXT_OFF);
  if (saved !== null && sameNames(told, saved)) {
    const edited = { ...sheet.edited };
    delete edited[START_TEXT_OFF];
    return { ...sheet, edited, cleared: drop, partTold: true, toldOff: told, ...dropRefusal(sheet) };
  }
  return {
    ...sheet, edited: { ...sheet.edited, [START_TEXT_OFF]: told }, cleared: drop,
    partTold: true, toldOff: told, ...dropRefusal(sheet),
  };
}

/** Whether `home` is a path, by the rule for a seat's home: it holds `/` or `\`, or
 * starts with `~` or `.`. Any other text is a project key. */
function homeIsPath(text: string): boolean {
  return text.includes("/") || text.includes("\\") || text.startsWith("~") || text.startsWith(".");
}

/** The preset the count names: the one the sheet opened on, or, for a new one, the preset
 * under Start from. None when a new preset starts from the user's defaults. */
function countPreset(sheet: Sheet): { key: "seat" | "project_preset"; name: string } | null {
  if (sheet.creating) {
    const dot = sheet.startFrom.indexOf(".");
    if (dot <= 0) return null;
    const kind = sheet.startFrom.slice(0, dot);
    const name = sheet.startFrom.slice(dot + 1);
    if (name === "" || (kind !== "seat" && kind !== "project")) return null;
    return { key: kind === "project" ? "project_preset" : "seat", name };
  }
  if (sheet.named === "") return null;
  return { key: sheet.kind === "project" ? "project_preset" : "seat", name: sheet.named };
}

/** The value `base` gives `field`, as a launch spells it; null where it gives none. */
function baseSent(sheet: Sheet, field: PanelField): string | string[] | null {
  const row = formRow(sheet.base, field.name);
  return row === undefined ? null : sendValue(field, valueFromRow(field, row));
}

/** The sheet whose harness edit is set aside while the form still belongs to the previous
 * tool, so the count stays the last one until that form is in. */
function countingSheet(sheet: Sheet): Sheet {
  const harness = sheet.edited.harness;
  if (typeof harness !== "string" || harness === "" || sheet.form === null
      || harness === sheet.form.harness) {
    return sheet;
  }
  const edited = { ...sheet.edited };
  delete edited.harness;
  return { ...sheet, edited };
}

/** A home set here, written as `cwd` or `project`. A cleared or emptied home is omitted:
 * `home` cannot be left out, so the count keeps the saved one. A place this also names is
 * taken out of `leave_out`, since a row cannot be both given and left out. */
function placeHome(sheet: Sheet, values: Record<string, string | string[]>, leaveOut: string[]): void {
  if (!Object.hasOwn(sheet.edited, HOME)) return;
  const value = sheet.edited[HOME];
  if (typeof value !== "string" || value === "") return;
  const key = homeIsPath(value) ? "cwd" : "project";
  values[key] = value;
  const at = leaveOut.indexOf(key);
  if (at >= 0) leaveOut.splice(at, 1);
}

/** The launch to count, for the sheet as it stands, or null before its form is in.
 * `own_folder` is false: the sheet counts the preset, not a new agent's folder. */
export function sheetCount(sheet: Sheet): { launch: Record<string, unknown>; own_folder: false } | null {
  if (sheet.form === null) return null;
  const counting = countingSheet(sheet);
  const values: Record<string, string | string[]> = {};
  const leaveOut: string[] = [];
  for (const field of counting.fields) {
    if (!inSheet(field) || field.name === NAME || field.name === START_TEXT_OFF || field.name === HOME) continue;
    const edited = Object.hasOwn(counting.edited, field.name);
    const cleared = counting.cleared.includes(field.name);
    if (!edited && !cleared) continue;
    if (edited) {
      const sent = sendValue(field, counting.edited[field.name]);
      if (sent === null) leaveOut.push(field.name);
      else values[field.name] = sent;
    } else {
      const sent = baseSent(counting, field);
      if (sent === null) leaveOut.push(field.name);
      else values[field.name] = sent;
    }
  }
  placeHome(counting, values, leaveOut);
  const launch: Record<string, unknown> = {};
  const preset = countPreset(counting);
  if (preset !== null) launch[preset.key] = preset.name;
  launch.values = values;
  launch.leave_out = leaveOut;
  launch.off_posture = counting.fields.some((field) =>
    field.posture === true && Object.hasOwn(counting.edited, field.name));
  return { launch, own_folder: false };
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
  return refusalNote(refusal);
}

/** The words under the row `name`, from the save's problems or its refusal; null for none. */
export function problemText(sheet: Sheet, name: string): string | null {
  if (sheet.refusal?.code === CHANGED_CODE) return null;
  if (sheet.refusal?.code === EXISTS_CODE) {
    return name === NAME ? refusalNote(sheet.refusal) : null;
  }
  const found = sheet.problems.find((problem) => problem.key === name && problem.level === "error");
  const refusal = found === undefined && sheet.refusal?.row === name ? sheet.refusal : null;
  const problem = found?.problem ?? refusal?.problem;
  if (problem === undefined) return null;
  return refusalNote({ problem, hint: found?.hint ?? refusal?.hint ?? "" });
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

// --- child presets -------------------------------------------------------------------------
//
// A child preset opens in the same side sheet. The Child presets palette lists every child
// a launch can name, with where it comes from as `/api/presets` says it, never guessed from
// its name. The user's own table opens to edit, and Remove takes it out; where it hides a
// shipped child of the same name, removing it shows the shipped one again. A shipped child
// offers Copy and Edit: Copy asks for a new name and starts from the seed `/api/presets`
// gives for it (`from` the shipped child, or a snapshot of a derived one), and Edit saves
// the user's own table under the shipped name from its snapshot seed, which then hides the
// shipped one whole. The form is the generated child fields for the start mode the table
// resolves to. A save sends the typed table to `/api/child-preset`; an existing user table
// sends its rows as read as `was`, and a table that changed on disk is `preset-changed`.
// A save the checker refuses shows each problem in its own words.
//
// A seat or project sheet lists the children it starts: the ones `[defaults]` attaches,
// marked inherited, then the preset's own. Attach child picks any child; a local row can be
// detached or opened for overrides; an inherited row can be overridden by a local row of
// the same name, and taken out of one launch with `--leave-out child.NAME`, but not
// removed here. The preset's save carries its attachments in the same locked edit, so its
// identity and a reporting child are saved together. A child that reports to its parent
// through comms needs the parent's comms identity: the seat's Identity row is drawn again
// beside it, the same value, and with none the row says the launch will refuse.

/** The palette's title and the words of its acts. */
export const CHILD_PALETTE = "Child presets";
export const COPY = "Copy";
export const NEW_CHILD = "New child preset";
export const SAVE_CHILD = "Save child preset";
export const CREATE_CHILD = "Create child preset";
export const REMOVE_CHILD_ASK = "Remove this child preset?";
/** What a user row says when it hides a shipped child of the same name. */
export const SHADOWS = "replaces the shipped";
/** What the attachment section is titled, and its act. */
export const CHILDREN_GROUP = "Children";
export const ATTACH = "Attach child";
export const DETACH = "Detach";
export const OVERRIDE = "Override here";
export const OVERRIDES = "Overrides";
/** How a row from `[defaults]` reads, and a local one over it. */
export const INHERITED = "from your defaults";
export const OVERRIDES_INHERITED = "over your defaults";
/** The identity callout, and what it says with no identity. */
export const NEEDS_IDENTITY = "reports to its parent through comms, so the parent needs a comms identity";
export const LAUNCH_REFUSES = "launch will refuse";
/** A project or defaults row's word for an identity the parent has now. */
export const IDENTITY_SET = "identity set";

/** The values a child row takes in a save: a child key's or a report key's own type, a
 * catalog row's text, which the page server reads as that row's type. */
export type ChildSent = string | number | boolean | string[];
export type ChildTable = Record<string, ChildSent | Record<string, ChildSent>>;

/** How a child sheet opened: a new table, the user's own, a copy of a shipped one under a
 * new name, or the user's own table under a shipped name. */
export type ChildMode = "new" | "own" | "copy" | "edit";

/** The side sheet, open on one child preset. */
export interface ChildSheet {
  mode: ChildMode;
  /** The child the sheet opened on; "" for a new one. */
  source: string;
  /** The table's name on disk, or "" while it has none. */
  named: string;
  /** The name in the Name field. */
  name: string;
  /** Where the child the sheet opened on came from; "" for a new one. */
  origin: string;
  /** The shipped origin the user's table hides, if any. */
  shadows: string | null;
  /** The rows the table starts with: its own as read, or the seed it is made from. */
  seed: PresetValue[];
  /** The user's table as read, sent as `was`; null while the save creates one. */
  held: PresetValue[] | null;
  edited: Record<string, FormValue>;
  cleared: readonly string[];
  refusal: Refusal | null;
  differ: readonly string[];
  problems: readonly SheetProblem[];
  saving: boolean;
  asking: boolean;
}

function rowsOf(values: readonly PresetValue[]): Record<string, FormValue> {
  return Object.fromEntries(values.map((row) => [row.name, row.items !== null ? [...row.items] : row.value]));
}

function isSet(value: FormValue | undefined): boolean {
  if (value === undefined || value === null) return false;
  if (Array.isArray(value)) return value.length > 0;
  return value !== "";
}

/** A sheet on `summary`: the user's own table, or a shipped one under Copy or Edit. */
export function openChild(summary: ChildSummary, mode: "copy" | "edit" | null = null): ChildSheet {
  const base: ChildSheet = {
    mode: "own", source: summary.name, named: summary.name, name: summary.name, origin: summary.origin, shadows: summary.shadows,
    seed: summary.values, held: summary.values, edited: {}, cleared: [], refusal: null, differ: [], problems: [],
    saving: false, asking: false,
  };
  if (summary.user) return base;
  if (mode === "copy") return { ...base, mode, named: "", name: "", seed: summary.copy, held: null };
  return { ...base, mode: "edit", seed: summary.edit, held: null };
}

/** A sheet for a new child preset with no row set. */
export function openNewChild(): ChildSheet {
  return {
    mode: "new", source: "", named: "", name: "", origin: "", shadows: null, seed: [], held: null, edited: {}, cleared: [],
    refusal: null, differ: [], problems: [], saving: false, asking: false,
  };
}

/** Whether the save makes a table rather than editing the user's own. */
export function childCreating(sheet: ChildSheet): boolean {
  return sheet.held === null;
}

/** The table's rows now: the seed, less what was cleared, with the edits over it. */
export function childRows(sheet: ChildSheet): Record<string, FormValue> {
  const rows = rowsOf(sheet.seed);
  for (const name of sheet.cleared) delete rows[name];
  for (const [name, value] of Object.entries(sheet.edited)) {
    if (isSet(value)) rows[name] = value;
    else delete rows[name];
  }
  return rows;
}

/** The child `from` names now, else null. */
export function childFrom(sheet: ChildSheet): string | null {
  const from = childRows(sheet).from;
  return typeof from === "string" && from !== "" ? from : null;
}

/** The rows the table's base gives: the saved rows of the child its `from` names. */
export function childBase(sheet: ChildSheet, summaries: readonly ChildSummary[]): Record<string, FormValue> {
  const from = childFrom(sheet);
  const base = from === null ? undefined : summaries.find((item) => item.name === from);
  return base === undefined ? {} : rowsOf(base.values);
}

function defaultOf(fields: readonly PanelField[], name: string): string | null {
  const found = fields.find((field) => field.name === name);
  return typeof found?.default === "string" && found.default !== "" ? found.default : null;
}

/** The start mode the table resolves to: its own, else its base's, else the spec's. */
export function childStart(sheet: ChildSheet, summaries: readonly ChildSummary[], child: ChildFields): string {
  const own = childRows(sheet).start ?? childBase(sheet, summaries).start;
  return typeof own === "string" && own !== "" ? own : defaultOf(child.definition, "start") ?? DEFAULT_START;
}

/** The fields the child sheet draws, for the start mode the table resolves to. */
export function childSheetFields(sheet: ChildSheet, summaries: readonly ChildSummary[], child: ChildFields): PanelField[] {
  return childForm(child, "definition", childStart(sheet, summaries, child));
}

/** Where a row of the child sheet gets its value: the table, its base, or the spec. */
export type ChildSource = "table" | "base" | "default";

/** One row of the child sheet as it is drawn. */
export interface ChildLine {
  name: string;
  label: string;
  field: PanelField;
  /** The value the table sets, else what its base or the spec gives. */
  value: FormValue;
  source: ChildSource;
  /** The words under the row: `from <base>`, `default`, or none for the table's own. */
  sourceText: string | null;
  /** The row offers Clear. */
  clear: boolean;
  /** The value is one this launcher can't run yet. */
  notYet: boolean;
}

/** Each row the child sheet draws, in the form's order. */
export function childLines(sheet: ChildSheet, summaries: readonly ChildSummary[], child: ChildFields): ChildLine[] {
  const rows = childRows(sheet);
  const base = childBase(sheet, summaries);
  const from = childFrom(sheet);
  return childSheetFields(sheet, summaries, child).map((field) => {
    const name = field.name;
    const own = rows[name];
    const fromBase = name !== "from" ? base[name] : undefined;
    const source: ChildSource = isSet(own) ? "table" : isSet(fromBase) ? "base" : "default";
    const value: FormValue = source === "table" ? own ?? null : source === "base" ? fromBase ?? null : shownValue(field);
    return {
      name, label: rowLabel(field), field, value, source,
      sourceText: source === "base" ? `from ${from}` : null,
      clear: source === "table", notYet: isNotYet(field, value),
    };
  });
}

/** The child sheet after one change of a row. A list changes from what the row shows,
 * `shown`, while the table sets none of it. A value put back to the one the table holds is
 * untouched. */
export function editChild(sheet: ChildSheet, field: PanelField, change: FormChange, shown: FormValue = null): ChildSheet {
  const now = Object.hasOwn(sheet.edited, field.name) ? sheet.edited[field.name]
    : sheet.cleared.includes(field.name) ? shown : rowsOf(sheet.seed)[field.name] ?? shown;
  const next = changedValue(field, now, change);
  const edited = { ...sheet.edited };
  const held = rowsOf(sheet.seed)[field.name];
  if (held !== undefined && same(next, held) && !sheet.cleared.includes(field.name)) delete edited[field.name];
  else edited[field.name] = next;
  return { ...sheet, edited, cleared: sheet.cleared.filter((name) => name !== field.name), ...dropChildRefusal() };
}

/** The child sheet with an enum row set to `value`, "" leaving it unset. */
export function pickChild(sheet: ChildSheet, field: PanelField, value: string): ChildSheet {
  if (value === "") return clearChild(sheet, field.name);
  return editChild(sheet, field, { name: field.name, value } as FormChange);
}

/** Takes `name` out of the table: the row then shows what the base or the spec gives. */
export function clearChild(sheet: ChildSheet, name: string): ChildSheet {
  const edited = { ...sheet.edited };
  delete edited[name];
  const seeded = sheet.seed.some((row) => row.name === name);
  const cleared = seeded && !sheet.cleared.includes(name) ? [...sheet.cleared, name] : sheet.cleared;
  return { ...sheet, edited, cleared, ...dropChildRefusal() };
}

/** The Name field takes `name`. */
export function editChildName(sheet: ChildSheet, name: string): ChildSheet {
  return { ...sheet, name, ...dropChildRefusal() };
}

function dropChildRefusal(): Pick<ChildSheet, "refusal" | "differ" | "problems" | "asking"> {
  return { refusal: null, differ: [], problems: [], asking: false };
}

function childKeyField(child: ChildKeys, name: string): PanelField | undefined {
  if (name.startsWith(REPORT_PREFIX)) {
    return child.report.find((field) => field.name === name.slice(REPORT_PREFIX.length));
  }
  return child.definition.find((field) => field.name === name);
}

/** One row as a save types it: a child or report key by its spec's type, a catalog row as
 * its text or items; null for a row that sets nothing. A number the user typed that is not
 * one is sent as typed, so the page server's refusal names it. */
function typedRow(spec: PanelField | undefined, value: FormValue): ChildSent | null {
  if (!isSet(value)) return null;
  if (Array.isArray(value)) return [...value];
  const said = String(value);
  if (spec?.type === "int") return /^-?\d+$/.test(said.trim()) ? Number(said.trim()) : said;
  if (spec?.type === "bool") return said === "true";
  return said;
}

/** `rows` as the structured table `/api/child-preset` and an attachment save take: child and
 * report keys typed by their specs, report keys in a nested `report` table. */
export function childTable(child: ChildKeys, rows: Readonly<Record<string, FormValue>>): ChildTable {
  const out: ChildTable = {};
  const report: Record<string, ChildSent> = {};
  for (const [name, value] of Object.entries(rows)) {
    const typed = typedRow(childKeyField(child, name), value);
    if (typed === null) continue;
    if (name.startsWith(REPORT_PREFIX)) report[name.slice(REPORT_PREFIX.length)] = typed;
    else out[name] = typed;
  }
  if (Object.keys(report).length > 0) out.report = report;
  return out;
}

/** Whether Save can be pressed: a name, no save in flight, and no row at a value this
 * launcher can't run yet. */
export function canSaveChild(sheet: ChildSheet, summaries: readonly ChildSummary[], child: ChildFields): boolean {
  if (sheet.saving || sheet.name.trim() === "") return false;
  return !childLines(sheet, summaries, child).some((line) => line.notYet && line.source === "table");
}

/**
 * The body of `POST /api/child-preset`, or null when Save can't be pressed. Creating sends
 * every row the table holds and no `was`, so a name already taken is refused. The user's
 * own table sends the rows set here, the rows cleared, and its rows as read as `was`.
 */
export function childSave(sheet: ChildSheet, summaries: readonly ChildSummary[], child: ChildFields): Record<string, unknown> | null {
  if (!canSaveChild(sheet, summaries, child)) return null;
  const name = sheet.name.trim();
  if (sheet.held === null) return { name, values: childTable(child, childRows(sheet)), cleared: [] };
  const edited = Object.fromEntries(Object.entries(sheet.edited).filter(([, value]) => isSet(value)));
  const emptied = Object.entries(sheet.edited).filter(([, value]) => !isSet(value)).map(([row]) => row);
  const held = new Set(sheet.held.map((row) => row.name));
  const cleared = [...new Set([...sheet.cleared, ...emptied])].filter((row) => held.has(row));
  return { name, values: childTable(child, edited), cleared, was: childTable(child, rowsOf(sheet.held)) };
}

/** The body of `POST /api/child-preset-remove` for the user's own table; null otherwise.
 * `keys` are the catalog's child keys, which type the table as read whatever harness a
 * launch takes. */
export function childRemove(sheet: ChildSheet, keys: ChildKeys): Record<string, unknown> | null {
  if (sheet.held === null) return null;
  return { name: sheet.named, was: childTable(keys, rowsOf(sheet.held)) };
}

/** The child sheet after a save's or a removal's answer; null when it was taken and the
 * sheet closes. */
export function applyChildAnswer(sheet: ChildSheet, saved: Saved): ChildSheet | null {
  if (saved.refused === null) return null;
  const changed = saved.refused.code === CHANGED_CODE;
  return { ...sheet, saving: false, asking: false, refusal: saved.refused, differ: changed ? saved.rows : [],
           problems: saved.problems };
}

/** What the child sheet says at its top: the refusal, then each problem the check met, each
 * in the words the page server gave. */
export function childProblemLines(sheet: ChildSheet): string[] {
  const lines: string[] = [];
  if (sheet.refusal !== null) lines.push(refusalNote(sheet.refusal));
  for (const problem of sheet.problems) {
    const line = refusalNote(problem);
    if (!lines.includes(line)) lines.push(line);
  }
  return lines;
}

/** The child sheet's title. */
export function childTitle(sheet: ChildSheet): string {
  if (sheet.mode === "new") return NEW_CHILD;
  if (sheet.mode === "copy") return `Copy of child preset ${sheet.source}`;
  return `Child preset ${sheet.name.trim() || sheet.named}`;
}

/** The line under the child sheet's title: where the table comes from and what it does. */
export function childSub(sheet: ChildSheet): string {
  if (sheet.mode === "copy") return "a new child preset of your own, with its own name";
  if (sheet.mode === "edit") return `your own table under this name replaces the one ${sheet.origin} ships`;
  if (sheet.shadows !== null) return `your own table, which replaces the one ${sheet.shadows} ships`;
  return sheet.mode === "new" ? "a child a seat or project can start" : "your own child preset";
}

// --- the children a seat or project starts --------------------------------------------------

/** One row of the attachment section. */
export interface AttachmentRow {
  name: string;
  /** `defaults` for a row `[defaults]` attaches, `local` for the preset's own. */
  layer: "defaults" | "local";
  /** The override rows the attachment sets now. */
  values: Record<string, FormValue>;
  /** A local row over a `[defaults]` row of the same name, or a defaults row such a local
   * row overrides. */
  overridden: boolean;
  /** Where the child comes from, as `/api/presets` lists it; "" when it lists no such child. */
  origin: string;
  /** The resolved child reports to its parent through comms. */
  needsIdentity: boolean;
  /** The one-shot escape hatch, as the command line spells it. */
  leaveOut: string;
  /** The row's overrides are drawn open. */
  open: boolean;
}

function heldAttachments(sheet: Sheet): ChildAttachment[] {
  return sheet.held.children ?? [];
}

/** The local attachments now: the preset's own less those detached, then those added. */
function localTables(sheet: Sheet): Map<string, Record<string, FormValue>> {
  const out = new Map<string, Record<string, FormValue>>();
  for (const row of heldAttachments(sheet)) {
    if (sheet.detach.includes(row.name)) continue;
    out.set(row.name, sheet.attach[row.name] ?? rowsOf(row.values));
  }
  for (const [name, values] of Object.entries(sheet.attach)) {
    if (!out.has(name)) out.set(name, values);
  }
  return out;
}

/**
 * Whether child `name` reports to its parent through comms once resolved: its saved rows
 * over the rows of the child its `from` names, then each attachment layer's, read for
 * `route` and `report.to` with the specs' defaults under them.
 */
export function childNeedsIdentity(name: string, summaries: readonly ChildSummary[], child: ChildFields | null,
                                   layers: readonly Readonly<Record<string, FormValue>>[]): boolean {
  const own = summaries.find((item) => item.name === name);
  const from = own?.values.find((row) => row.name === "from")?.value ?? null;
  const base = from === null ? undefined : summaries.find((item) => item.name === from);
  const merged: Record<string, FormValue> = {
    ...(base === undefined ? {} : rowsOf(base.values)), ...(own === undefined ? {} : rowsOf(own.values)),
  };
  for (const layer of layers) Object.assign(merged, layer);
  const route = isSet(merged.route) ? merged.route : defaultOf(child?.definition ?? [], "route");
  const to = isSet(merged[`${REPORT_PREFIX}to`]) ? merged[`${REPORT_PREFIX}to`] : defaultOf(child?.report ?? [], "to");
  return route === "session" && to === "parent";
}

/** The attachment section's rows: `[defaults]`'s, then the preset's own. */
export function attachmentRows(sheet: Sheet, defaults: readonly ChildAttachment[], summaries: readonly ChildSummary[],
                               child: ChildFields | null): AttachmentRow[] {
  const local = localTables(sheet);
  const inherited = new Map(defaults.map((row) => [row.name, rowsOf(row.values)]));
  const originOf = (name: string): string => summaries.find((item) => item.name === name)?.origin ?? "";
  const out: AttachmentRow[] = [];
  for (const [name, values] of inherited) {
    const layers = [values, ...(local.has(name) ? [local.get(name) ?? {}] : [])];
    out.push({
      name, layer: "defaults", values, overridden: local.has(name), origin: originOf(name),
      needsIdentity: childNeedsIdentity(name, summaries, child, layers), leaveOut: childLeaveOutFlag(name),
      open: false,
    });
  }
  for (const [name, values] of local) {
    const layers = [...(inherited.has(name) ? [inherited.get(name) ?? {}] : []), values];
    out.push({
      name, layer: "local", values, overridden: inherited.has(name), origin: originOf(name),
      needsIdentity: childNeedsIdentity(name, summaries, child, layers), leaveOut: childLeaveOutFlag(name),
      open: sheet.childOpen.includes(name),
    });
  }
  return out;
}

/** The children Attach child offers: every child a launch can name that is not already
 * attached here. */
export function attachChoices(sheet: Sheet, summaries: readonly ChildSummary[]): string[] {
  const local = localTables(sheet);
  return summaries.filter((item) => !local.has(item.name) && !item.origin.startsWith("conflict")).map((item) => item.name);
}

/** The sheet with child `name` attached here, with no override: the saved child as it is.
 * A row detached in this sheet comes back as it was. Overriding a `[defaults]` row is the
 * same act. */
export function attachChild(sheet: Sheet, name: string): Sheet {
  if (sheet.detach.includes(name)) {
    return { ...sheet, detach: sheet.detach.filter((item) => item !== name), ...dropRefusal(sheet) };
  }
  if (localTables(sheet).has(name)) return sheet;
  return { ...sheet, attach: { ...sheet.attach, [name]: {} }, ...dropRefusal(sheet) };
}

/** The sheet with the local attachment `name` taken out. The child's own table stays. */
export function detachChild(sheet: Sheet, name: string): Sheet {
  const attach = { ...sheet.attach };
  delete attach[name];
  const held = heldAttachments(sheet).some((row) => row.name === name);
  const detach = held && !sheet.detach.includes(name) ? [...sheet.detach, name] : sheet.detach;
  return { ...sheet, attach, detach, childOpen: sheet.childOpen.filter((item) => item !== name), ...dropRefusal(sheet) };
}

/** Opens or closes a local attachment's overrides. */
export function toggleAttachment(sheet: Sheet, name: string): Sheet {
  const open = sheet.childOpen.includes(name);
  return { ...sheet, childOpen: open ? sheet.childOpen.filter((item) => item !== name) : [...sheet.childOpen, name] };
}

/** The fields an attachment's overrides are drawn with: an attachment's keys (no `from`),
 * the report's, and the catalog rows its resolved start mode accepts. */
export function attachmentFields(row: AttachmentRow, summaries: readonly ChildSummary[], child: ChildFields,
                                 kind: ChildFormKind = "attachment"): PanelField[] {
  const own = summaries.find((item) => item.name === row.name);
  const from = own?.values.find((value) => value.name === "from")?.value ?? null;
  const base = from === null ? undefined : summaries.find((item) => item.name === from);
  const rows = { ...(base === undefined ? {} : rowsOf(base.values)), ...(own === undefined ? {} : rowsOf(own.values)),
                 ...row.values };
  const start = typeof rows.start === "string" && rows.start !== "" ? rows.start
    : defaultOf(child.definition, "start") ?? DEFAULT_START;
  return childForm(child, kind, start);
}

/** The sheet after one change of an attachment's override row. */
export function editAttachment(sheet: Sheet, name: string, field: PanelField, change: FormChange): Sheet {
  const table = { ...(localTables(sheet).get(name) ?? {}) };
  const next = changedValue(field, table[field.name] ?? null, change);
  if (isSet(next)) table[field.name] = next;
  else delete table[field.name];
  return { ...sheet, attach: { ...sheet.attach, [name]: table }, ...dropRefusal(sheet) };
}

/** The sheet with an attachment's enum row set to `value`, "" taking it out. */
export function pickAttachment(sheet: Sheet, name: string, field: PanelField, value: string): Sheet {
  if (value !== "") return editAttachment(sheet, name, field, { name: field.name, value } as FormChange);
  return clearAttachment(sheet, name, field.name);
}

/** The sheet with one override row of an attachment taken out. */
export function clearAttachment(sheet: Sheet, name: string, row: string): Sheet {
  const table = { ...(localTables(sheet).get(name) ?? {}) };
  delete table[row];
  return { ...sheet, attach: { ...sheet.attach, [name]: table }, ...dropRefusal(sheet) };
}

/** The harness the preset runs on as the sheet has it: the one set here, else the preset's
 * own while it is not cleared, else the form's. A form for a harness only the person may
 * start is refused and read for another harness, so the form's alone can't say. */
export function sheetHarness(sheet: Sheet): string {
  const edited = sheet.edited.harness;
  if (typeof edited === "string" && edited !== "") return edited;
  const own = sheet.held.harness;
  if (!sheet.cleared.includes("harness") && typeof own === "string" && own !== "") return own;
  return sheet.form?.harness ?? "";
}

/** The identity row the attachment section draws beside a child that needs it: the very
 * row the Preset group draws, so both edit one value. Null for a project preset, and where
 * the sheet has no identity row. */
export function identityLine(sheet: Sheet): SheetLine | null {
  if (sheet.kind !== "seat") return null;
  return leadLines(sheet).find((line) => line.name === "identity") ?? null;
}

/** Whether the parent as the sheet has it now gives the launch a comms identity: the
 * identity field the sheet holds, else, on a project sheet, the preset's name sequence,
 * which names the launch with its next name. `names` is the names read the sheet holds
 * (`sheetNames`), taken only while it answers the sheet as it is now. */
export function identitySupplied(sheet: Sheet, names: SheetNames | null = null): boolean {
  const field = sheet.fields.find((item) => item.name === "identity");
  if (field !== undefined && isSet(fieldValue(sheet, field))) return true;
  if (sheet.kind !== "project") return false;
  return sheetNames(sheet, names)?.names.some((entry) => entry.state === "next") ?? false;
}

/** What a row that needs an identity says: null for a row that needs none, `identity set`
 * where the parent has one, else that the launch will refuse. */
export function identityNote(sheet: Sheet, row: AttachmentRow, names: SheetNames | null = null): string | null {
  if (!row.needsIdentity) return null;
  return identitySupplied(sheet, names) ? IDENTITY_SET : LAUNCH_REFUSES;
}

/** The problems a refused save met that no row of the sheet draws, each in the page
 * server's words: a child's among them. */
export function attachmentProblems(sheet: Sheet): string[] {
  const lines: string[] = [];
  for (const problem of sheet.problems) {
    if (problem.key !== null || problem.level !== "error") continue;
    const line = refusalNote(problem);
    if (!lines.includes(line)) lines.push(line);
  }
  return lines;
}

/** The attachment fields of the preset save: each attachment added or changed here as its
 * complete table, the detached names, and, for a preset that exists, every attachment as
 * the sheet read it (`was_children`), each map as JSON text. Empty with no change. */
export function attachmentSave(sheet: Sheet, child: ChildFields | null): Record<string, unknown> {
  const names = Object.keys(sheet.attach).filter((name) => !sheet.detach.includes(name));
  if (child === null || (names.length === 0 && sheet.detach.length === 0)) return {};
  const out: Record<string, unknown> = {};
  if (names.length > 0) {
    out.children = JSON.stringify(Object.fromEntries(names.map((name) => [name, childTable(child, sheet.attach[name])])));
  }
  if (sheet.detach.length > 0) out.detached_children = [...sheet.detach];
  if (!sheet.creating) {
    out.was_children = JSON.stringify(Object.fromEntries(heldAttachments(sheet).map((row) =>
      [row.name, childTable(child, rowsOf(row.values))])));
  }
  return out;
}
