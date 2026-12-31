// What a launch form sends and what the launcher's views show of presets, launches and
// past sessions, worked out with no DOM so the Node tests can drive it. Home's box, its
// preset sheet, its Launches list and the Projects page's facts draw from it.
//
// The launch form is the UI shell's one form renderer over `/api/catalog`, filled from
// `/api/form`: each field shows the value the shipped defaults, the user's `[defaults]` and
// the one preset chosen give it. Every field is in one of two states, a value or empty, and
// the request carries the whole form: a field with a value goes in `values`, an empty one
// in `leave_out`, and the page server compares each with what the layers give. Nothing the
// form sends is saved back to the preset.
//
// Every string here goes into the page as text.

import type { ApiResult, FieldDescriptor, FormValue, Times } from "/m/ui/client.js";
import { displayName, setHarnessNames } from "./harness-names.ts";

import type { LaunchRow, Launches, Refusal, States } from "./feed.ts";
import { launchLabel, launchWhere, when } from "./views.ts";
import type { FeedState } from "./views.ts";

type Fields = Record<string, unknown>;

function isTable(value: unknown): value is Fields {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function text(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function texts(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

/** `{state, detail}` of a read's answer, or null when it isn't one. */
function standing(data: unknown): { state: "up" | "error"; detail: string | null; fields: Fields } | null {
  if (!isTable(data)) return null;
  const { state, detail } = data;
  if (state !== "up" && state !== "error") return null;
  if (detail !== null && detail !== undefined && typeof detail !== "string") return null;
  return { state, detail: state === "error" ? (detail ?? null) : null, fields: data };
}

function isRefusal(value: unknown): value is Refusal {
  return isTable(value) && typeof value.code === "string" && typeof value.problem === "string";
}

/** A refusal with only its own four fields, each of its type. */
function refusal(value: Refusal): Refusal {
  return { code: value.code, row: text(value.row), problem: value.problem, hint: text(value.hint) ?? "" };
}

/** `value` read as a refusal; null when it is not one. */
export function refusalOf(value: unknown): Refusal | null {
  return isRefusal(value) ? refusal(value) : null;
}

// --- the catalog and the presets -------------------------------------------------------

/** One harness's form: the launcher's rows, then the harness's own. */
export interface Harness {
  name: string;
  fields: FieldDescriptor[];
  /** The generated child form for this harness: null when the catalog sends none. */
  child?: ChildFields | null;
}

/** The fields `/api/catalog` generates for a child of one harness: a definition's keys, an
 * attachment's (a definition's without `from`), the report's, and the catalog rows each
 * start mode accepts. */
export interface ChildFields {
  definition: FieldDescriptor[];
  attachment: FieldDescriptor[];
  report: FieldDescriptor[];
  rowsByStart: { fork: FieldDescriptor[]; fresh: FieldDescriptor[] };
}

function descriptors(value: unknown): FieldDescriptor[] {
  return Array.isArray(value) ? value.filter((field): field is FieldDescriptor =>
    isTable(field) && typeof field.name === "string" && typeof field.type === "string") : [];
}

/** The keys a child preset and its report take, the same for every harness. */
export type ChildKeys = Pick<ChildFields, "definition" | "report">;

function childKeysOf(value: unknown): ChildKeys | null {
  if (!isTable(value)) return null;
  return { definition: descriptors(value.definition_fields), report: descriptors(value.report_fields) };
}

function childFieldsOf(value: unknown): ChildFields | null {
  if (!isTable(value)) return null;
  const rows = isTable(value.rows_by_start) ? value.rows_by_start : {};
  return {
    definition: descriptors(value.definition_fields), attachment: descriptors(value.attachment_fields),
    report: descriptors(value.report_fields),
    rowsByStart: { fork: descriptors(rows.fork), fresh: descriptors(rows.fresh) },
  };
}

/** The value of `/api/catalog`. */
export interface Catalog {
  state: "up" | "error";
  detail: string | null;
  harnesses: Harness[];
  /** The keys a child preset takes, whatever harness it runs on; null when not sent. */
  childKeys?: ChildKeys | null;
}

export function parseCatalog(data: unknown): Catalog | null {
  const read = standing(data);
  if (read === null) return null;
  setHarnessNames(read.fields.harness_names);
  if (read.state === "error") return { state: "error", detail: read.detail, harnesses: [] };
  const { harnesses } = read.fields;
  if (!Array.isArray(harnesses)) return null;
  const out: Harness[] = [];
  for (const item of harnesses) {
    if (!isTable(item) || typeof item.name !== "string" || !Array.isArray(item.fields)) continue;
    out.push({ name: item.name, fields: descriptors(item.fields), child: childFieldsOf(item.child) });
  }
  return { state: "up", detail: null, harnesses: out, childKeys: childKeysOf(read.fields.child_keys) };
}

/** The row that picks the harness. */
export const HARNESS = "harness";

/** One launch target's answer for a row, where it differs from the row's own: whether the
 * row is offered there, whether it is drawn, and the note that says why not. */
export interface TargetAnswer {
  needs_absent: boolean;
  shown: boolean;
  note: string | null;
}

function isAnswer(value: unknown): value is TargetAnswer {
  return isTable(value) && typeof value.needs_absent === "boolean" && typeof value.shown === "boolean"
    && (value.note === null || typeof value.note === "string");
}

/** The answer `field` takes for a launch on `target`: that target's, where `/api/catalog`
 * sends one for it (`targets`), else none, so the row keeps its own. With no target, a row
 * that some target takes counts as taken: the first such target's answer, while its own
 * says it isn't offered. */
export function targetAnswer(field: FieldDescriptor, target?: string): TargetAnswer | null {
  const sent = (field as unknown as Fields).targets;
  const targets: Fields = isTable(sent) ? sent : {};
  if (target !== undefined && target !== "") {
    const there = Object.hasOwn(targets, target) ? targets[target] : undefined;
    return isAnswer(there) ? there : null;
  }
  if (field.needs_absent !== true) return null;
  return Object.values(targets).find((there): there is TargetAnswer => isAnswer(there) && !there.needs_absent) ?? null;
}

/**
 * The fields the form draws for a `harness` launch on `target`, each name once: each row
 * with that target's answer laid over the harness's (`targetAnswer`). With no target, a row
 * some target of the harness takes is offered. The harness row shows `harness` as its
 * value, so the form reads as the launch it describes. Empty when the catalog has no such
 * harness.
 */
export function fieldsFor(catalog: Catalog | null, harness: string, target?: string): FieldDescriptor[] {
  const found = catalog?.harnesses.find((item) => item.name === harness);
  if (found === undefined) return [];
  const seen = new Set<string>();
  const out: FieldDescriptor[] = [];
  for (const field of found.fields) {
    if (seen.has(field.name)) continue;
    seen.add(field.name);
    const answer = targetAnswer(field, target);
    const laid = answer === null ? field
      : { ...field, needs_absent: answer.needs_absent, shown: answer.shown, note: answer.note };
    out.push(field.name === HARNESS ? { ...laid, default: harness } : laid);
  }
  return out;
}

/** One value a preset sets: a list row's in `items`, any other's in `value`. An inline
 * brief or instructions is named with both null. */
export interface PresetValue {
  name: string;
  value: string | null;
  items: string[] | null;
}

export interface Preset {
  kind: string;
  name: string;
  harness: string | null;
  values: PresetValue[];
  /** The preset's own child attachments, each with its override values. */
  children?: ChildAttachment[];
  /** False where `/api/presets` says the lists of agents and setups leave the preset out:
   * a lane of the run queue uses it, or it says `listed = false`. An older server sends
   * none, read as listed. */
  listed?: boolean;
}

/** One child attached under `[defaults]`, a seat or a project preset: its name and the
 * values the attachment overrides, spelled as a preset's values are. */
export interface ChildAttachment {
  name: string;
  values: PresetValue[];
}

/** One child preset `/api/presets` lists: where it comes from (`user` or the module that
 * ships it, or `conflict: a, b`), whether it is the user's own table, the shipped origin a
 * user table of the same name hides, its `from`, how many tables attach it, its saved
 * values, and the seeds Copy and Edit start a user table from. */
export interface ChildSummary {
  name: string;
  origin: string;
  user: boolean;
  shadows: string | null;
  from: string | null;
  attachments: number;
  values: PresetValue[];
  copy: PresetValue[];
  edit: PresetValue[];
}

export interface PresetProblem {
  where: string;
  key: string | null;
  problem: string;
  hint: string;
  code: string;
  level: string;
  /** The child preset at fault, on a child's problem only. */
  child?: string | null;
}

/** The value of `/api/presets`. */
export interface Presets {
  state: "up" | "error";
  detail: string | null;
  presets: Preset[];
  problems: PresetProblem[];
  /** Every child preset a launch can name, shipped and the user's. */
  children?: ChildSummary[];
  /** The children `[defaults]` attaches to every launch. */
  defaultChildren?: ChildAttachment[];
}

function presetValues(value: unknown): PresetValue[] {
  return (Array.isArray(value) ? value : [])
    .filter((row): row is Fields => isTable(row) && typeof row.name === "string")
    .map((row) => ({ name: row.name as string, value: text(row.value),
                     items: Array.isArray(row.items) ? texts(row.items) : null }));
}

function attachmentsOf(value: unknown): ChildAttachment[] {
  return (Array.isArray(value) ? value : [])
    .filter((row): row is Fields => isTable(row) && typeof row.name === "string")
    .map((row) => ({ name: row.name as string, values: presetValues(row.values) }));
}

function summariesOf(value: unknown): ChildSummary[] {
  return (Array.isArray(value) ? value : [])
    .filter((row): row is Fields => isTable(row) && typeof row.name === "string" && typeof row.origin === "string")
    .map((row) => ({
      name: row.name as string, origin: row.origin as string, user: row.user === true,
      shadows: text(row.shadows), from: text(row.from),
      attachments: typeof row.attachments === "number" ? row.attachments : 0,
      values: presetValues(row.values), copy: presetValues(row.copy), edit: presetValues(row.edit),
    }));
}

export function parsePresets(data: unknown): Presets | null {
  const read = standing(data);
  if (read === null) return null;
  if (read.state === "error") {
    return { state: "error", detail: read.detail, presets: [], problems: [], children: [], defaultChildren: [] };
  }
  const { presets, problems } = read.fields;
  if (!Array.isArray(presets)) return null;
  const kept: Preset[] = [];
  for (const item of presets) {
    if (!isTable(item) || typeof item.kind !== "string" || typeof item.name !== "string") continue;
    kept.push({ kind: item.kind, name: item.name, harness: text(item.harness), values: presetValues(item.values),
                children: attachmentsOf(item.children), listed: item.listed !== false });
  }
  const found = (Array.isArray(problems) ? problems : [])
    .filter((row): row is Fields => isTable(row) && typeof row.problem === "string")
    .map((row) => ({ where: text(row.where) ?? "", key: text(row.key), problem: row.problem as string,
                     hint: text(row.hint) ?? "", code: text(row.code) ?? "", level: text(row.level) ?? "error",
                     ...(text(row.child) !== null ? { child: text(row.child) } : {}) }));
  return { state: "up", detail: null, presets: kept, problems: found,
           children: summariesOf(read.fields.children), defaultChildren: attachmentsOf(read.fields.default_children) };
}

/** The presets of one kind (`seat` or `project`), by name. */
export function presetsOf(presets: Presets | null, kind: string): Preset[] {
  return (presets?.presets ?? []).filter((item) => item.kind === kind);
}

/** What a preset sets, one line per value: `model opus`, `add_dir /a, /b`. */
export function presetLines(preset: Preset): string[] {
  return preset.values.map((row) => {
    if (row.items !== null) return `${row.name} ${row.items.join(", ") || "(none)"}`;
    if (row.value === null) return `${row.name} (set, not shown here)`;
    return `${row.name} ${row.value}`;
  });
}

/** The problems a choice of presets meets: the file's, and each chosen preset's. */
export function presetProblems(presets: Presets | null, seat: string, project: string): PresetProblem[] {
  const chosen = new Set([seat ? `seat.${seat}` : "", project ? `project.${project}` : ""]);
  return (presets?.problems ?? []).filter((item) => item.where === "file" || chosen.has(item.where));
}

// --- the preset choice ---------------------------------------------------------------------

/** The one preset a launch starts from: a seat, a project preset, or none (`kind` ""). */
export interface Choice {
  kind: "seat" | "project" | "";
  name: string;
}

export const NO_PRESET: Choice = { kind: "", name: "" };

/** The choice as one select's value: `seat:<name>`, `project:<name>`, or "" for none. */
export function choiceKey(choice: Choice): string {
  return choice.kind && choice.name ? `${choice.kind}:${choice.name}` : "";
}

/** The choice a select's value names; anything else reads as none. */
export function choiceOf(key: string): Choice {
  const at = key.indexOf(":");
  const kind = key.slice(0, at);
  const name = key.slice(at + 1);
  return at > 0 && name && (kind === "seat" || kind === "project") ? { kind, name } : NO_PRESET;
}

/** The chosen preset, when the presets list it. */
export function chosenPreset(presets: Presets | null, choice: Choice): Preset | null {
  return (presets?.presets ?? []).find((item) => item.kind === choice.kind && item.name === choice.name) ?? null;
}

/** "the seat planner", "the project preset app". */
function named(choice: Choice): string {
  return `${choice.kind === "seat" ? "the seat" : "the project preset"} ${choice.name}`;
}

// --- filling the form ------------------------------------------------------------------------

/** One row of `/api/form`: its value after the shipped defaults, `[defaults]` and the
 * preset, spelled as a preset's value is. A withheld text comes with no text. */
export interface FormRow {
  name: string;
  value: string | null;
  items: string[] | null;
  /** `shipped`, `defaults` or `preset`. */
  source: string;
  withheld: boolean;
}

/** One account the form offers for its harness: its id (empty for an unlisted folder a
 * preset pins, which `folder` names), its name, the marks beside it, and whether the launch
 * gets it unless another is picked. */
export interface FormAccount {
  id: string;
  name: string;
  marks: string[];
  chosen: boolean;
  folder: string | null;
}

/** The command a launch composes in one place the `target` row names (null where the
 * resolver refuses a launch there), and any row values that mode fixes for that target. */
export interface FormMode {
  target: string;
  mode: string | null;
  fixed?: PresetValue[];
}

/** The value of `/api/form`: the harness the form is drawn for and its rows, or the
 * resolver's refusal with no rows, and the command each place a launch runs in composes. */
export interface Form {
  state: "up" | "error";
  detail: string | null;
  harness: string;
  rows: FormRow[];
  refused: Refusal | null;
  modes: FormMode[];
  form_version?: string;
  /** The harness's accounts, when it has more than one; else empty. */
  accounts: FormAccount[];
}

function formAccounts(data: unknown): FormAccount[] {
  if (!Array.isArray(data)) return [];
  return data.filter((item): item is Fields => isTable(item) && typeof item.id === "string")
    .map((item) => ({ id: item.id as string, name: text(item.name) ?? "", marks: texts(item.marks),
                      chosen: item.chosen === true, folder: text(item.folder) }));
}

function formModes(data: unknown): FormMode[] {
  if (!Array.isArray(data)) return [];
  return data.filter((item): item is Fields => isTable(item) && typeof item.target === "string")
    .map((item) => ({ target: item.target as string, mode: typeof item.mode === "string" ? item.mode : null,
                      fixed: presetValues(item.fixed) }));
}

export function parseForm(data: unknown): Form | null {
  const read = standing(data);
  if (read === null) return null;
  if (read.state === "error") {
    return { state: "error", detail: read.detail, harness: "", rows: [], refused: null, modes: [], accounts: [] };
  }
  const { harness, rows, refused, modes, accounts } = read.fields;
  if (typeof harness !== "string" || !Array.isArray(rows)) return null;
  const kept = rows.filter((row): row is Fields => isTable(row) && typeof row.name === "string")
    .map((row) => ({ name: row.name as string, value: text(row.value),
                     items: Array.isArray(row.items) ? texts(row.items) : null,
                     source: text(row.source) ?? "shipped", withheld: row.withheld === true }));
  return { state: "up", detail: null, harness, rows: kept, refused: isRefusal(refused) ? refusal(refused) : null,
           modes: formModes(modes), accounts: formAccounts(accounts),
           ...(typeof read.fields.form_version === "string" ? { form_version: read.fields.form_version } : {}) };
}

/** The `/api/form` path for a choice, for `harness` when one is asked, and with the comms
 * name the launch holds, `identity`, when it holds one. */
export function formPath(choice: Choice, harness = "", identity = ""): string {
  const query = new URLSearchParams();
  if (choice.kind === "seat" && choice.name) query.set("seat", choice.name);
  if (choice.kind === "project" && choice.name) query.set("project_preset", choice.name);
  if (harness) query.set(HARNESS, harness);
  if (identity) query.set("identity", identity);
  const said = query.toString();
  return said ? `api/form?${said}` : "api/form";
}

/** Where a row's value came from, as a line under its field; null at the shipped default. */
export function sourceNote(source: string, choice: Choice): string | null {
  if (source === "preset" && choice.kind) return `set by ${named(choice)}`;
  if (source === "defaults") return "set in your [defaults]";
  return null;
}

/** What a withheld text is called. */
function textName(name: string): string {
  return name === "instructions" ? "standing instructions" : "brief";
}

/** The line under a withheld text's field. */
export function withheldNote(row: FormRow, choice: Choice): string {
  return `${sourceNote(row.source, choice) ?? "set"}; its text is not shown here`;
}

/** The keep box beside the form for a withheld text: "Keep the brief the seat planner sets". */
export function keepLabel(row: FormRow, choice: Choice): string {
  const what = textName(row.name);
  return row.source === "defaults" ? `Keep the ${what} your [defaults] set`
    : `Keep the ${what} ${choice.kind ? named(choice) : "the preset"} sets`;
}

/**
 * The choice a word enum adds for its empty state, labelled with the word that then
 * launches: "leave out (launches off)". Null for any other field: `harness` has no empty
 * state, and an enum whose shipped default sets nothing gets a blank choice instead.
 */
export function leaveOutChoice(field: FieldDescriptor | undefined): string | null {
  if (field?.type !== "enum" || field.name === HARNESS || field.repeatable === true || field.optional_value === true) {
    return null;
  }
  return typeof field.default === "string" && field.default !== "" ? `leave out (launches ${field.default})` : null;
}

/** Whether a field is shown off: its module or condition is absent here. */
function isOff(field: FieldDescriptor): boolean {
  return field.needs_absent === true;
}

/** Whether a field is drawn as a list: the `list` type, or a row that may be given more than once. */
export function isListField(field: FieldDescriptor): boolean {
  return field.type === "list" || field.repeatable === true;
}

/** `note` with `line` in front, when the field takes input; an off field's note says why. */
function noted(field: FieldDescriptor, line: string | null): string | null | undefined {
  if (line === null || isOff(field)) return field.note;
  return field.note ? `${line}; ${field.note}` : line;
}

/**
 * The fields for `harness` filled from `/api/form`: each field's `value` (`value_items`
 * for a list) is the row's layered value, with a note naming its source. An enum gets its
 * empty state: a blank choice when its shipped default sets nothing, else the "leave out"
 * choice. A withheld text shows empty with its note. A field the answer has no row for
 * (shown off, or every row of a refused answer) keeps the catalog's default.
 */
export function filledFields(fields: readonly FieldDescriptor[], form: Form | null,
                             choice: Choice): FieldDescriptor[] {
  const rows = new Map((form?.rows ?? []).map((row) => [row.name, row]));
  return fields.map((field) => {
    const out: FieldDescriptor = { ...field };
    if (field.type === "enum" && field.name !== HARNESS && Array.isArray(field.values)) {
      const leave = leaveOutChoice(field);
      out.values = leave !== null ? [...field.values, leave]
        : field.values.includes("") ? [...field.values] : ["", ...field.values];
    }
    if (field.name === HARNESS && form !== null) out.value = form.harness;
    const row = rows.get(field.name);
    if (row === undefined) return out;
    if (field.name === HARNESS) {
      // The row holds the preset's harness, which is the one shown unless another is asked.
      if (row.value === form?.harness) out.note = noted(field, sourceNote(row.source, choice));
      return out;
    }
    if (row.withheld) {
      out.value = "";
      out.note = noted(field, withheldNote(row, choice));
      return out;
    }
    if (isListField(field)) out.value_items = row.items ?? [];
    else if (field.optional_value === true) out.value = row.value === null ? null : row.value === "true" ? true : row.value;
    else out.value = row.value ?? "";
    out.note = noted(field, sourceNote(row.source, choice));
    return out;
  });
}

// --- values fixed by the launch target ------------------------------------------------------

/** The row values `/api/form` fixes for a launch in `target`; empty where it fixes none. */
export function fixedOf(modes: readonly FormMode[], target: string | undefined): PresetValue[] {
  if (target === undefined || target === "") return [];
  return modes.find((item) => item.target === target)?.fixed ?? [];
}

/** A fixed value spelled as the field's control holds it. */
export function fixedFormValue(field: FieldDescriptor, fixed: PresetValue): FormValue {
  if (isListField(field)) return [...(fixed.items ?? [])];
  if (field.optional_value === true) return fixed.value === null ? null : fixed.value === "true" ? "" : fixed.value;
  if (field.type === "bool") return fixed.value === "true" ? "true" : "false";
  return fixed.value === null || fixed.value === "" ? null : fixed.value;
}

/** What a fixed value reads as in a note: `true`, a word, or a list's items. */
function fixedWords(fixed: PresetValue): string {
  if (fixed.items !== null) return fixed.items.join(", ");
  return fixed.value ?? "";
}

/** The line under a field whose value `target` fixes. */
export function fixedNote(target: string): string {
  return `fixed for ${target} launches`;
}

/** Whether a preset sets `field` to a value other than `fixed`: the launch will refuse it
 * unless the user changes it or picks another target, so the form keeps the preset's value
 * open to edit instead of hiding the conflict under the fixed one. */
export function fixedConflict(field: FieldDescriptor, form: Form | null, fixed: PresetValue): boolean {
  const row = form?.rows.find((item) => item.name === field.name);
  if (row === undefined || row.source !== "preset") return false;
  return !same(shownValue(field), fixedFormValue(field, fixed));
}

/**
 * One field as it is drawn for a launch in `target` when `fixed` fixes its value: at the
 * fixed value and off (`needs_absent`) with `fixedNote(target)` when no preset conflicts
 * with it, or at the preset's value still open to edit with a note naming the fixed value
 * when a preset sets another.
 */
export function fixedField(field: FieldDescriptor, form: Form | null, fixed: PresetValue,
                           target: string): FieldDescriptor {
  if (isOff(field)) return field;
  if (fixedConflict(field, form, fixed)) {
    return { ...field, note: noted(field, `fixed at ${fixedWords(fixed)} for ${target} launches`) };
  }
  const out: FieldDescriptor = { ...field, needs_absent: true, note: fixedNote(target) };
  if (isListField(field)) out.value_items = [...(fixed.items ?? [])];
  else if (field.optional_value === true) out.value = fixed.value === null ? null : fixed.value === "true" ? true : fixed.value;
  else out.value = fixed.value ?? "";
  return out;
}

/** The target a form's current values launch in: the selected target, else the `target`
 * row's shipped default (`terminal`). */
export function targetOf(fields: readonly FieldDescriptor[], now: Readonly<Record<string, FormValue>>): string {
  const field = fields.find((item) => item.name === "target");
  const value = field !== undefined && "target" in now ? now.target
    : field !== undefined ? shownValue(field) : null;
  if (typeof value === "string" && value !== "" && value !== leaveOutChoice(field)) return value;
  return typeof field?.default === "string" && field.default !== "" ? field.default : "terminal";
}

/**
 * `fields` updated for the values `form` fixes in `target`: any row `form.modes` fixes
 * in some target is drawn from `base` (with `fixedField` when `target` fixes it, else
 * back to `base` as `/api/form` filled it). Every other row stays as `fields` holds it
 * (so a group's emptied rows stay). Returns `fields` unchanged when no row differs.
 */
export function applyFixed(fields: FieldDescriptor[], base: readonly FieldDescriptor[],
                           form: Form | null, target: string): FieldDescriptor[] {
  const modes = form?.modes ?? [];
  const anyFixed = new Set(modes.flatMap((item) => (item.fixed ?? []).map((row) => row.name)));
  if (anyFixed.size === 0) return fields;
  const byName = new Map(fixedOf(modes, target).map((row) => [row.name, row]));
  let changed = false;
  const out = fields.map((field, index) => {
    if (!anyFixed.has(field.name)) return field;
    const raw = base[index] ?? field;
    const fixed = byName.get(field.name);
    const next = fixed !== undefined ? fixedField(raw, form, fixed, target) : raw;
    if (next.needs_absent === field.needs_absent && next.note === field.note
        && same(shownValue(next), shownValue(field))) {
      return field;
    }
    changed = true;
    return next;
  });
  return changed ? out : fields;
}

// --- the request, from the whole form -----------------------------------------------------

/** A value a launch request may carry: one string, or a list's items. */
export type Sent = string | string[];

/** What a launch request carries from the form: each field with a value in `values`, each
 * empty one in `leave_out`, both by catalog key. */
export interface FormRequest {
  values: Record<string, Sent>;
  leave_out: string[];
}

/**
 * The request from every field the form sends (`<moxi-ui-form>`'s values; a field shown
 * off sends none and is in neither list). Each kind's empty state goes in `leave_out`: an
 * empty text, a list with no items, a switch off, a bool unticked, the blank or "leave
 * out" choice. A bool whose default is true is the exception: left out it would launch
 * ticked, so unticked it sends `"false"`. A switch on is `"true"` with no text, else its
 * text. `harness` always has a value. A withheld text left empty with its keep box ticked is in neither list, so the
 * launch takes the preset's text.
 */
export function requestOf(fields: readonly FieldDescriptor[], values: Record<string, FormValue>,
                          withheld: ReadonlySet<string>, keep: ReadonlySet<string>): FormRequest {
  const byName = new Map(fields.map((field) => [field.name, field]));
  const out: FormRequest = { values: {}, leave_out: [] };
  for (const [name, value] of Object.entries(values)) {
    const field = byName.get(name);
    if (Array.isArray(value)) {
      if (value.length) out.values[name] = [...value];
      else out.leave_out.push(name);
    } else if (field?.optional_value === true) {
      if (value === null) out.leave_out.push(name);
      else out.values[name] = value === "" ? "true" : value;
    } else if (field?.type === "bool" && value === "false" && field.default === "true") {
      out.values[name] = value;
    } else if (value === null || (field?.type === "bool" && value === "false") || value === leaveOutChoice(field)) {
      if (name === HARNESS) continue;
      if (value === null && withheld.has(name) && keep.has(name)) continue;
      out.leave_out.push(name);
    } else {
      out.values[name] = value;
    }
  }
  return out;
}

/** A launch as `/api/preview` and `/api/launch` take it. */
export interface LaunchBody {
  seat?: string;
  project_preset?: string;
  values: Record<string, Sent>;
  leave_out: string[];
  off_posture?: boolean;
  /** The rows the page filled from the last launch and the user left as they were. */
  filled?: string[];
  form_version?: string;
  resolution?: string;
}

export function launchBody(choice: Choice, request: FormRequest, offPosture: boolean): LaunchBody {
  const body: LaunchBody = { values: request.values, leave_out: request.leave_out };
  if (choice.kind === "seat" && choice.name) body.seat = choice.name;
  if (choice.kind === "project" && choice.name) body.project_preset = choice.name;
  if (offPosture) body.off_posture = true;
  return body;
}

// --- rows that exclude each other ----------------------------------------------------------

/** The rows of which a launch takes one: the place rows, and each text's two spellings. */
export const GROUPS: readonly (readonly string[])[] = [
  ["cwd", "project", "scratch", "inbox"], ["brief", "brief_file"], ["instructions", "instructions_file"],
];

/** What a field shows before the user touches it, as the form would send it. */
export function shownValue(field: FieldDescriptor): FormValue {
  if (field.optional_value === true) return field.value === true ? "" : typeof field.value === "string" ? field.value : null;
  if (isListField(field)) {
    const items = Array.isArray(field.value_items) ? field.value_items : Array.isArray(field.value) ? field.value : [];
    return texts(items);
  }
  const said = typeof field.value === "string" ? field.value
    : field.value == null && typeof field.default === "string" ? field.default : "";
  if (field.type === "bool") return said === "true" ? "true" : "false";
  return said === "" ? null : said;
}

/** Whether a value is a field's value state rather than its empty state. */
function isSet(field: FieldDescriptor, value: FormValue | undefined): boolean {
  if (value === undefined || value === null) return false;
  if (Array.isArray(value)) return value.length > 0;
  if (field.optional_value === true) return true;
  if (field.type === "bool") return value === "true";
  return value !== "" && value !== leaveOutChoice(field);
}

/** Whether two values of a field are the same value. */
export function same(a: FormValue | undefined, b: FormValue | undefined): boolean {
  return JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
}

/** The field showing its empty state. */
function emptied(field: FieldDescriptor): FieldDescriptor {
  if (isListField(field)) return { ...field, value: null, value_items: [] };
  if (field.optional_value === true) return { ...field, value: null };
  return { ...field, value: field.type === "bool" ? "false" : "" };
}

/**
 * When the user has set one row of a group (its value differs from what its field shows,
 * and is a value), every other row of the group that still shows its filled value is
 * emptied, and a withheld sibling's keep box is unticked, so the form shows what will
 * launch. A row the user changed stays as the user left it. `fields` comes back as the
 * same array when nothing changed.
 */
export function emptyGroups(fields: FieldDescriptor[], now: Record<string, FormValue>,
                            withheld: ReadonlySet<string>, keep: ReadonlySet<string>):
    { fields: FieldDescriptor[]; keep: Set<string> } {
  const byName = new Map(fields.map((field) => [field.name, field]));
  const replaced = new Map<string, FieldDescriptor>();
  const kept = new Set(keep);
  for (const group of GROUPS) {
    const present = group.filter((name) => byName.has(name) && name in now);
    const set = present.filter((name) => {
      const field = byName.get(name) as FieldDescriptor;
      return isSet(field, now[name]) && !same(now[name], shownValue(field));
    });
    if (set.length === 0) continue;
    for (const name of present) {
      if (set.includes(name)) continue;
      const field = byName.get(name) as FieldDescriptor;
      const shown = shownValue(field);
      if (same(now[name], shown) && isSet(field, shown)) replaced.set(name, emptied(field));
      if (withheld.has(name) && !isSet(field, now[name])) kept.delete(name);
    }
  }
  if (replaced.size === 0) return { fields, keep: kept };
  return { fields: fields.map((field) => replaced.get(field.name) ?? field), keep: kept };
}

// --- the preview ------------------------------------------------------------------------

/** What `/api/preview` answers: what the launch would start, what stops it, and a ticket
 * to launch it when nothing does and it doesn't run in a terminal. */
export interface Preview {
  refused: Refusal[];
  harness: string | null;
  mode: string | null;
  target: string | null;
  /** The comms name the launch binds, as the ticket signs it, null when it binds none. */
  identity: string | null;
  /** The comms scope it binds `identity` in, null for the global scope. */
  scope: string | null;
  /** True when a project preset's name sequence filled `identity`. */
  identity_filled: boolean;
  argv: string[];
  stamps: { name: string; value: string }[];
  first_turn: string | null;
  not_applied: string[];
  warnings: string[];
  /** The rows the request leaves out. */
  left_out: string[];
  /** The environment variables the launch takes out of the harness's environment. */
  removes: string[];
  /** The children the launch records, after saved and typed activation and leave-outs. */
  children?: PreviewChild[];
  /** The `moxi launcher run` command to copy, for a launch in a terminal. */
  command: string | null;
  request_id: string | null;
  ticket: string | null;
  expires_at: string | null;
  resolution?: string;
}

/** One child a previewed launch records: its name, the preset that saved it and where that
 * came from, its start, route, targets, lifetime and report destination, and the catalog
 * rows it sets, each in its TOML spelling. */
export interface PreviewChild {
  name: string;
  preset: string;
  origin: string;
  start: string;
  route: string;
  target: string[];
  lifetime: string;
  report_to: string;
  overrides: { name: string; value: string }[];
}

function previewChildren(value: unknown): PreviewChild[] {
  return (Array.isArray(value) ? value : [])
    .filter((row): row is Fields => isTable(row) && typeof row.name === "string")
    .map((row) => ({
      name: row.name as string, preset: text(row.preset) ?? "", origin: text(row.origin) ?? "",
      start: text(row.start) ?? "", route: text(row.route) ?? "", target: texts(row.target),
      lifetime: text(row.lifetime) ?? "", report_to: text(row.report_to) ?? "",
      overrides: (Array.isArray(row.overrides) ? row.overrides : [])
        .filter((item): item is Fields => isTable(item) && typeof item.name === "string" && typeof item.value === "string")
        .map((item) => ({ name: item.name as string, value: item.value as string })),
    }));
}

export function parsePreview(data: unknown): Preview | null {
  if (!isTable(data) || !Array.isArray(data.refused) || !Array.isArray(data.argv)) return null;
  const stamps = (Array.isArray(data.stamps) ? data.stamps : [])
    .filter((row): row is Fields => isTable(row) && typeof row.name === "string" && typeof row.value === "string")
    .map((row) => ({ name: row.name as string, value: row.value as string }));
  return {
    refused: data.refused.filter(isRefusal).map(refusal),
    harness: text(data.harness), mode: text(data.mode), target: text(data.target),
    identity: text(data.identity), scope: text(data.scope), identity_filled: data.identity_filled === true,
    argv: texts(data.argv), stamps, first_turn: text(data.first_turn),
    not_applied: texts(data.not_applied), warnings: texts(data.warnings), left_out: texts(data.left_out),
    removes: texts(data.removes), children: previewChildren(data.children),
    command: text(data.command), request_id: text(data.request_id), ticket: text(data.ticket),
    expires_at: text(data.expires_at),
    ...(typeof data.resolution === "string" ? { resolution: data.resolution } : {}),
  };
}

/** The launch body `/api/launch` expects for a ticket issued by `preview`: when a project
 * preset's name sequence filled `identity`, the ticket signed `identity` in `values` and
 * `"identity"` in `filled` (never in `leave_out`). */
export function launchBodyForPreview(body: LaunchBody, preview: Preview): LaunchBody {
  if (preview.resolution !== undefined) body = { ...body, resolution: preview.resolution };
  if (!preview.identity_filled || preview.identity === null) return body;
  const filled = [...(body.filled ?? [])];
  if (!filled.includes("identity")) filled.push("identity");
  return {
    ...body,
    values: { ...body.values, identity: preview.identity },
    leave_out: body.leave_out.filter((name) => name !== "identity"),
    filled,
  };
}

/** A word as a POSIX shell reads it back: bare when it is safe, else in single quotes. */
export function quote(word: string): string {
  if (word !== "" && /^[A-Za-z0-9_@%+=:,./-]+$/.test(word)) return word;
  return `'${word.replace(/'/g, `'"'"'`)}'`;
}

/** An argv as one command line to read. */
export function commandLine(argv: readonly string[]): string {
  return argv.map(quote).join(" ");
}

/** Refusals as lines: `code: problem (row) — hint`. */
export function refusalLine(found: Refusal): string {
  const row = found.row ? ` (${found.row})` : "";
  return `${found.problem}${row}${found.hint ? `. ${found.hint}` : ""}`;
}

// --- launching and resuming --------------------------------------------------------------

/** Where a 202's status path points: the path to read, and the request id in it. */
export interface Status {
  path: string;
  request: string;
}

/** The status path of a launch or resume's 202, as `api` takes it, or null when it isn't
 * one of the launch log's. */
export function statusOf(data: unknown): Status | null {
  const raw = isTable(data) ? text(data.status) : null;
  if (raw === null) return null;
  const path = raw.replace(/^\/+/, "");
  const match = /^api\/launches\?request=([^&]+)$/.exec(path);
  if (match === null) return null;
  let request: string;
  try {
    request = decodeURIComponent(match[1]);
  } catch {
    return null;
  }
  return request ? { path, request } : null;
}

/** How a launch or a resume came back. */
export type Outcome =
  /** 202: a job runs it; its row comes by the stream, or a refusal from `status`. */
  | { kind: "started"; status: Status }
  /** Refused before anything ran; a terminal launch's refusal carries its command too. */
  | { kind: "refused"; refusal: Refusal; command: string | null }
  /** A terminal resume: the command to copy, nothing run. */
  | { kind: "command"; command: string }
  /** 409: the ticket or request was used already. */
  | { kind: "used"; text: string }
  /** Any other answer. */
  | { kind: "failed"; text: string };

function answered(result: ApiResult): string {
  if (result.status === 0) return "no answer from the shell";
  const said = isTable(result.data) ? text(result.data.refused) ?? text(result.data.error) ?? text(result.data.conflict) : null;
  return said ?? `the launcher's page server answered ${result.status}`;
}

/** What `/api/launch` or `/api/resume` answered. */
export function outcomeOf(result: ApiResult): Outcome {
  const data = result.data;
  if (result.status === 202) {
    const status = statusOf(data);
    return status ? { kind: "started", status }
      : { kind: "failed", text: "the launcher's page server started a job but sent no status path to follow" };
  }
  if (result.status === 409) {
    return { kind: "used", text: (isTable(data) ? text(data.conflict) : null) ?? "this was sent already" };
  }
  if (result.status === 200 && isTable(data)) {
    const command = text(data.command);
    if (isRefusal(data.refused)) return { kind: "refused", refusal: refusal(data.refused), command };
    if (data.refused === null && command) return { kind: "command", command };
  }
  return { kind: "failed", text: answered(result) };
}

/** Where a started launch or resume stands, read from its status path. `why` is the
 * sentence recorded for a failed row, null or absent where none was read; `slotMade` is
 * true when slots made a new slot for the launch because none was free. */
export type Followed =
  | { kind: "row"; row: LaunchRow; why?: string | null; slotMade?: boolean }
  | { kind: "refused"; refusal: Refusal }
  | { kind: "waiting" }
  | { kind: "failed"; text: string };

/** What a status path (`/api/launches?request=`) answered. */
export function followedOf(result: ApiResult): Followed {
  if (result.status !== 200 || !isTable(result.data)) return { kind: "failed", text: answered(result) };
  const data = result.data;
  if (data.state === "error") return { kind: "failed", text: text(data.detail) ?? "the launcher's page server hit an error" };
  if (Array.isArray(data.launches)) {
    const row = data.launches.find((item) => isTable(item) && typeof item.request_id === "string");
    if (row !== undefined) {
      return { kind: "row", row: row as LaunchRow, why: text(data.why), slotMade: data.slot_made === true };
    }
  }
  if (isRefusal(data.refused)) return { kind: "refused", refusal: refusal(data.refused) };
  return { kind: "waiting" };
}

/** How long a started launch or resume is followed by its status path, and how often. */
export const FOLLOW_MS = 2000;
export const FOLLOW_FOR_MS = 11 * 60 * 1000;

/** `made slot 3: no slot was free`, for a launch slots made a new slot for; null for
 * one it didn't, or whose row names no slot. */
export function slotMadeWords(followed: Followed): string | null {
  if (followed.kind !== "row" || followed.slotMade !== true || !followed.row.slot) return null;
  return `made slot ${followed.row.slot}: no slot was free`;
}

// --- the launch log ----------------------------------------------------------------------

/** One launch as the panel's list and Home's Launches list draw it. */
export interface LaunchItem {
  request: string;
  label: string;
  /** The launch state, with `(stale)` beside a stale one. */
  state: string;
  /** The session started: the state is past `spawning` and not `failed`. */
  started: boolean;
  when: string;
  /** When its row was written, as the log records it. */
  at: string;
  cwd: string;
  preset: string | null;
  reason: string | null;
  /** The session id, when the launch has one. */
  session: string | null;
  /** Its run as the row sends it (`LaunchRow.run`); null when the row says none. */
  run: string | null;
  /** Its run is `running` and the stream's live launches hold it: a state chip goes beside
   * it. */
  live: boolean;
  /** Started from this panel in this visit. */
  mine: boolean;
  name: string;
  harness: string;
  /** The name a person knows the harness by: the row's `harness_name`, else the page's. */
  harnessName: string;
  model: string | null;
  effort: string | null;
  /** Where it ran (`slot 3`, `headless`, `terminal`) and its comms name. */
  where: string;
  identity: string | null;
  /** The title the user gave its session (`LaunchRow.title`); null for none. */
  title: string | null;
  /** The reader may run it again (`LaunchRow.again`); false when the row says none. */
  again: boolean;
}

export interface LaunchesView {
  /** `loading`, `up`, `empty`, `error`, `failed` (the last rows are kept) or `gone`. */
  state: "loading" | "up" | "empty" | "error" | "failed" | "gone";
  rows: LaunchItem[];
  detail: string | null;
}

/** Whether a `launches` topic value leaves out a launch the page shows now. The log only
 * gains launches, and the topic is a snapshot the shell may have kept from before the last
 * read, so such a value is read again from the route rather than drawn: drawing it would
 * take a row away under the reader's press and put it back at the next snapshot. */
export function dropsShown(shown: Launches | null, next: Launches | null): boolean {
  if (shown === null || next === null || shown.state !== "up" || next.state !== "up") return false;
  const kept = new Set(next.launches.map((row) => row.request_id));
  return shown.launches.some((row) => !kept.has(row.request_id));
}

/** The launch log's newest rows, then the `older` pages read after them, each launch once,
 * each with its run as its row says; one whose run is `running` and which the live
 * launches' states hold is marked live, for its state chip. */
export function launchesView(launches: FeedState<Launches>, states: FeedState<States> | null,
                             times: Times,
                             mine: ReadonlySet<string> = new Set(),
                             older: readonly LaunchRow[] = []): LaunchesView {
  const live = new Set(states?.value?.state === "up" ? states.value.sessions.map((entry) => entry.request_id) : []);
  const kept = launches.value?.state === "up" ? launches.value.launches : [];
  const seen = new Set(kept.map((row) => row.request_id));
  const rows = [...kept, ...older.filter((row) => !seen.has(row.request_id))].map((row) => ({
    request: row.request_id,
    label: launchLabel(row),
    state: row.stale ? `${row.state} (stale)` : row.state,
    started: row.state !== "spawning" && row.state !== "failed",
    when: when(row.created_at, times),
    at: row.created_at,
    cwd: row.cwd,
    preset: row.preset_kind && row.preset_name ? `${row.preset_kind} ${row.preset_name}` : null,
    reason: row.reason,
    session: row.session_id,
    run: row.run ?? null,
    live: row.run === "running" && live.has(row.request_id),
    mine: mine.has(row.request_id),
    name: row.name,
    harness: row.harness,
    harnessName: row.harness_name || displayName(row.harness),
    model: row.model,
    effort: row.effort,
    where: launchWhere(row),
    identity: row.identity,
    title: typeof row.title === "string" && row.title !== "" ? row.title : null,
    again: row.again === true,
  }));
  if (launches.gone) return { state: "gone", rows: [], detail: null };
  if (launches.failure !== null) return { state: "failed", rows, detail: launches.failure.why };
  if (launches.loading || launches.value === null) return { state: "loading", rows: [], detail: null };
  if (launches.value.state === "error") {
    return { state: "error", rows: [], detail: launches.value.detail ?? "the launcher's page server hit an error" };
  }
  return { state: rows.length ? "up" : "empty", rows, detail: null };
}

/** The `/api/launches` path for the page after the oldest row of `rows`. */
export function olderLaunchesPath(rows: readonly LaunchRow[]): string | null {
  const last = rows[rows.length - 1];
  return last ? `api/launches?before=${encodeURIComponent(last.created_at)}` : null;
}

// --- the past sessions ---------------------------------------------------------------------

/** One entry of `/api/sessions`. */
export interface Past {
  request_id: string;
  created_at: string;
  harness: string;
  target: string;
  slot: string | null;
  cwd: string;
  /** The project the launch ran in; null for a launch in a folder alone. */
  project_key: string | null;
  /** Who made the launch. */
  actor: string;
  identity: string | null;
  /** The launch's recorded Comms scope. */
  scope?: string | null;
  state: string;
  session_id: string | null;
  live: boolean | null;
  resumable: boolean;
  why: string | null;
  hint: string | null;
  unread: string | null;
  held_by: string | null;
  resume_of: string | null;
  relaunch_of: string | null;
  /** What the launch is called wherever it is listed; absent from an older page server. */
  name?: string;
  /** The title the user gave its session; null for none. */
  title?: string | null;
  /** The name typed in the harness, when the last turn records one. */
  typed_name?: string | null;
  /** When its session's transcript last had a message; null when that can't be read. */
  last_at?: string | null;
}

export interface Pasts {
  state: "up" | "error";
  detail: string | null;
  sessions: Past[];
}

function isPast(value: unknown): value is Past {
  return isTable(value) && typeof value.request_id === "string" && typeof value.harness === "string"
    && typeof value.target === "string" && typeof value.resumable === "boolean";
}

export function parsePasts(data: unknown): Pasts | null {
  const read = standing(data);
  if (read === null) return null;
  if (read.state === "error") return { state: "error", detail: read.detail, sessions: [] };
  const { sessions } = read.fields;
  if (!Array.isArray(sessions)) return null;
  return { state: "up", detail: null, sessions: sessions.filter(isPast) };
}

/** The body of a past session's `POST /api/resume`: its session, and the brief or the
 * brief file typed beside it, each only when it holds more than spaces. Both typed go as
 * they are, and the page server refuses them as a resume of both is refused. */
export interface ResumeBody {
  session: string;
  brief?: string;
  brief_file?: string;
}

export function resumeBody(session: string, brief: string, briefFile: string): ResumeBody {
  const body: ResumeBody = { session };
  if (brief.trim()) body.brief = brief;
  if (briefFile.trim()) body.brief_file = briefFile.trim();
  return body;
}

/** What a past session's resume does: `slot` runs it as a job, `terminal` gives the
 * command to copy, `none` when it can't be resumed now. */
export type ResumeKind = "slot" | "terminal" | "none";

/** One past session as the panel draws it. */
export interface PastItem {
  request: string;
  session: string | null;
  label: string;
  when: string;
  cwd: string;
  /** `live`, `ended`, or `unknown` when liveness could not be read. */
  live: "live" | "ended" | "unknown";
  resume: ResumeKind;
  /** Why it can't be resumed, and what to do instead; or why its liveness is unknown. */
  why: string | null;
}

export function pastItem(past: Past, times: Times): PastItem {
  const where = past.target === "slot" && past.slot ? `slot ${past.slot}` : past.target;
  const why = !past.resumable ? [past.why, past.hint].filter((part) => part).join(". ") || null
    : past.unread;
  return {
    request: past.request_id,
    session: past.session_id,
    label: [past.harness, where, past.identity].filter((part) => part).join(" · "),
    when: when(past.created_at, times),
    cwd: past.cwd,
    live: past.live === null ? "unknown" : past.live ? "live" : "ended",
    resume: !past.resumable || !past.session_id ? "none" : past.target === "slot" ? "slot" : "terminal",
    why,
  };
}

export interface PastView {
  state: "loading" | "up" | "empty" | "error" | "failed" | "gone";
  rows: PastItem[];
  detail: string | null;
}

export function pastView(pasts: FeedState<Pasts>, times: Times, older: readonly Past[] = []): PastView {
  const kept = pasts.value?.state === "up" ? pasts.value.sessions : [];
  const seen = new Set(kept.map((item) => item.request_id));
  const rows = [...kept, ...older.filter((item) => !seen.has(item.request_id))].map((past) => pastItem(past, times));
  if (pasts.gone) return { state: "gone", rows: [], detail: null };
  if (pasts.failure !== null) return { state: "failed", rows, detail: pasts.failure.why };
  if (pasts.loading || pasts.value === null) return { state: "loading", rows: [], detail: null };
  if (pasts.value.state === "error") {
    return { state: "error", rows: [], detail: pasts.value.detail ?? "the launcher's page server hit an error" };
  }
  return { state: rows.length ? "up" : "empty", rows, detail: null };
}

/** The `/api/sessions` path for the page after the oldest row shown. */
export function olderPath(rows: readonly Past[]): string | null {
  const last = rows[rows.length - 1];
  return last ? `api/sessions?before=${encodeURIComponent(last.created_at)}` : null;
}
