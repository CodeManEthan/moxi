// What the two chips beside the harness and model in Home's launch box say, worked out with
// no DOM so the Node tests can drive it. prompt.ts draws them.
//
// The Permissions chip says, in a phrase, whether the agent asks before it acts. Each
// harness has one or two main rows the phrase is read from (`MAIN_ROWS`); a value the table
// has no phrase for shows the row's own label and value, so a new value is never told
// wrongly. Every other row the catalog marks as posture counts when it is off its shipped
// value (`Asks first, 2 more`), and the chip's menu names each with its value. Only rows the
// launch takes in the place the button points to count: Codex takes no `approval` under
// Headless, so there the chip says the sandbox alone. A harness with no main row in that
// place has no chip.
//
// The Tools chip says which tools the agent may use, from the launcher's tool limit. Only
// the harnesses in `LIMIT_COMPOSES` can run a limit today, so the chip is drawn there
// alone; the rows listed beside each are the ones a limit composes, which a launch can't
// also set, so picking a limit lets go of them.
//
// Every string here goes into the page as text.

import type { FormValue } from "/m/ui/client.js";

import { differs, isDanger, panelFields, rowLabel, valueNow } from "./options-model.ts";
import type { Mode, PanelField } from "./options-model.ts";
import { launchedValue } from "./prompt-model.ts";

/** The chips' names, for a screen reader: `Permissions: Asks first`. */
export const PERMISSIONS = "Permissions";
export const TOOLS = "Tools";

/** The menu's line that opens the panel at Access. */
export const ALL_IN_OPTIONS = "All of them in Options";

/** The main row's phrases, by value as the launch takes it: `true` and `false` for a switch,
 * "" for an empty value. A row that `wins` decides the phrase alone where it has one for its
 * value, else gives way to the rows after it. */
export interface MainRow {
  name: string;
  phrases: Readonly<Record<string, string>>;
  wins?: boolean;
}

const MODE_PHRASES: Readonly<Record<string, string>> = {
  default: "Asks first",
  manual: "Asks first",
  acceptEdits: "Edits without asking",
  auto: "Judges by itself",
  dontAsk: "Only what's allowed",
  plan: "Plans only",
  bypassPermissions: "Doesn't ask",
};

/** Each harness's main rows, in the order the phrase reads them. */
export const MAIN_ROWS: Readonly<Record<string, readonly MainRow[]>> = {
  antigravity: [
    { name: "skip_permissions", phrases: { true: "Doesn't ask" }, wins: true },
    { name: "mode", phrases: { "": "Asks first", "accept-edits": "Edits without asking", auto: "Judges by itself",
                               plan: "Plans only" } },
  ],
  claude: [{ name: "permission_mode", phrases: MODE_PHRASES }],
  codex: [
    { name: "approval", phrases: { "on-request": "Asks first", never: "Doesn't ask" } },
    { name: "sandbox", phrases: { "read-only": "only reads", "workspace-write": "can write here",
                                  "danger-full-access": "can write anywhere" } },
  ],
  grok: [{ name: "permission_mode", phrases: MODE_PHRASES }],
  muse: [
    { name: "disable_approval", phrases: { true: "Doesn't ask" }, wins: true },
    { name: "approval_mode", phrases: { "on-request": "Asks first", never: "Doesn't ask" } },
  ],
  opencode: [{ name: "auto_approve", phrases: { false: "Asks first", true: "Auto-approves" } }],
};

function capital(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** A row's value as the launch takes it, as a key of its phrases. */
function keyOf(field: PanelField, value: FormValue): string {
  const now = launchedValue(field, value);
  if (Array.isArray(now)) return now.join(", ");
  return now ?? "";
}

/** A value as the catalog writes it, for the menu's dim word. */
export function catalogWord(field: PanelField, key: string): string {
  if (field.type === "bool") return key === "true" ? "on" : "off";
  return key === "" ? "empty" : key;
}

/** A value's phrase on a main row, else the row's label and its value. */
function phraseOf(row: MainRow, field: PanelField, key: string): string {
  return row.phrases[key] ?? `${rowLabel(field)}: ${catalogWord(field, key)}`;
}

/** One choice of a main row in the menu. `value` is what the row is set to. */
export interface PermChoice {
  value: string;
  phrase: string;
  /** The catalog's own value, dim beside the phrase. */
  word: string;
  current: boolean;
  danger: boolean;
}

/** One main row in the menu: its choices, and whether the place the launch runs in fixes it. */
export interface PermList {
  name: string;
  label: string;
  field: PanelField;
  choices: PermChoice[];
  fixed: boolean;
}

/** A posture row off its shipped value, named in the menu with its value. */
export interface PermCounted {
  name: string;
  label: string;
  value: string;
  danger: boolean;
}

/** What the Permissions chip says and its menu holds. */
export interface PermWords {
  text: string;
  danger: boolean;
  rows: PermList[];
  counted: PermCounted[];
}

/** The values a main row offers: a switch's two, else its values, its empty value first when
 * that is its shipped one and not among them. A value this launcher can't run yet is left out. */
function choicesOf(field: PanelField): string[] {
  if (field.type === "bool") return ["false", "true"];
  const values = (Array.isArray(field.values) ? field.values : []).filter((value): value is string =>
    typeof value === "string" && !(field.not_yet ?? []).includes(value));
  const empty = field.default === "" || field.default == null;
  return empty && !values.includes("") ? ["", ...values] : values;
}

/** A posture row's value in a few words: its value, or `on`/`off`, or its list's items. */
function countedWord(field: PanelField, value: FormValue): string {
  const now = launchedValue(field, value);
  if (Array.isArray(now)) return now.length === 0 ? "none" : now.join(", ");
  return catalogWord(field, now ?? "");
}

/**
 * The Permissions chip for `harness`: its phrase, whether a value in force can do harm, the
 * main rows' choices and the other posture rows off their shipped value. `fields` are the
 * form's, `values` each row's value now (the fixed ones included), `mode` the command mode of
 * the place the button launches in, `fixed` the rows that place fixes. Null where no main
 * row of the harness is taken there.
 */
export function permWords(harness: string, fields: readonly PanelField[], values: Readonly<Record<string, FormValue>>,
                          mode: Mode, fixed: ReadonlySet<string> = new Set()): PermWords | null {
  const shown = panelFields(fields, mode);
  const mains = (MAIN_ROWS[harness] ?? []).flatMap((row) => {
    const field = shown.find((item) => item.name === row.name);
    return field === undefined ? [] : [{ row, field }];
  });
  if (mains.length === 0) return null;
  let danger = false;
  const parts: string[] = [];
  let won = "";
  for (const { row, field } of mains) {
    const value = valueNow(field, values);
    const key = keyOf(field, value);
    if (isDanger(field, key)) danger = true;
    if (won !== "") continue;
    if (row.wins === true) {
      if (Object.hasOwn(row.phrases, key)) won = row.phrases[key];
      continue;
    }
    parts.push(phraseOf(row, field, key));
  }
  if (won === "" && parts.length === 0) {
    const { row, field } = mains[0];
    parts.push(phraseOf(row, field, keyOf(field, valueNow(field, values))));
  }
  const names = new Set(mains.map(({ field }) => field.name));
  const counted = shown.filter((field) => field.posture === true && !names.has(field.name)
                               && differs(field, valueNow(field, values))).map((field) => {
    const value = valueNow(field, values);
    return { name: field.name, label: rowLabel(field), value: countedWord(field, value),
             danger: isDanger(field, launchedValue(field, value)) };
  });
  if (counted.some((row) => row.danger)) danger = true;
  const said = won !== "" ? won : capital(parts.join(", "));
  const rows = mains.map(({ row, field }) => {
    const now = keyOf(field, valueNow(field, values));
    // A value that launches what an earlier one launches, as the panel's `leave out
    // (launches default)` does, is that value again: the menu lists it once.
    const seen = new Set<string>();
    const choices = choicesOf(field).flatMap((value) => {
      const key = keyOf(field, value === "" ? null : value);
      if (seen.has(key)) return [];
      seen.add(key);
      return [{ value, phrase: phraseOf(row, field, key), word: catalogWord(field, key), current: key === now,
                danger: isDanger(field, key) }];
    });
    return { name: field.name, label: rowLabel(field), field, fixed: fixed.has(field.name), choices };
  });
  return { text: counted.length === 0 ? said : `${said}, ${counted.length} more`, danger, rows, counted };
}

// --- the Tools chip --------------------------------------------------------------------------

/** The launcher's tool limit rows. */
export const LIMIT = "tool_limit";
export const LIMIT_LIST = "tool_limit_list";

/** The harnesses that can run a tool limit today, each with the rows a limit composes there:
 * a launch that sets one of those beside a limit is refused, so picking a limit lets go of
 * them. A Python test holds this equal to what the launcher's `tool_limit` composes. */
export const LIMIT_COMPOSES: Readonly<Record<string, readonly string[]>> = {
  claude: ["permission_mode", "allowed_tools"],
  pi: ["tools"],
};

/** The rows besides a limit that narrow the tools: a built-in set of its own, a tool not
 * allowed. */
export const NARROWING: readonly string[] = ["disallowed_tools", "exclude_tools", "tools"];

export const ALL_TOOLS = "All tools";
export const READ_ONLY = "Read-only";
export const SOME_TOOLS = "Some tools";
export const A_LIST = "A list…";

/** `6 tools`, `1 tool`. */
export function toolsCount(count: number): string {
  return `${count} ${count === 1 ? "tool" : "tools"}`;
}

/** What the Tools chip says and its menu holds. */
export interface ToolsWords {
  text: string;
  /** The limit in force: `none`, `read-only` or `listed`. */
  limit: string;
  /** The rows that narrow the tools with no limit, with their values. */
  narrowing: PermCounted[];
  /** The rows a limit composes on this harness, which a pick of one lets go of. */
  composes: string[];
  /** What the menu says of them: `Permission mode and Allowed tools go with it`. */
  goes: string;
}

/** `A and B go with it`, `A goes with it`; "" for none. */
function goesWith(labels: readonly string[]): string {
  if (labels.length === 0) return "";
  const said = labels.length === 1 ? labels[0] : `${labels.slice(0, -1).join(", ")} and ${labels[labels.length - 1]}`;
  return `${said} ${labels.length === 1 ? "goes" : "go"} with it`;
}

/** The Tools chip for `harness`, or null where it can't run a limit or the limit row is not
 * offered in this place (its module is missing). */
export function toolsWords(harness: string, fields: readonly PanelField[], values: Readonly<Record<string, FormValue>>,
                           mode: Mode): ToolsWords | null {
  if (!Object.hasOwn(LIMIT_COMPOSES, harness)) return null;
  const shown = panelFields(fields, mode);
  const limitRow = shown.find((field) => field.name === LIMIT);
  if (limitRow === undefined) return null;
  const limit = keyOf(limitRow, valueNow(limitRow, values)) || "none";
  const listRow = shown.find((field) => field.name === LIMIT_LIST);
  const listed = listRow === undefined ? [] : launchedValue(listRow, valueNow(listRow, values));
  const narrowing = shown.filter((field) => NARROWING.includes(field.name) && differs(field, valueNow(field, values)))
    .map((field) => ({ name: field.name, label: rowLabel(field), value: countedWord(field, valueNow(field, values)),
                       danger: false }));
  const composes = LIMIT_COMPOSES[harness].filter((name) => shown.some((field) => field.name === name));
  const labels = composes.map((name) => rowLabel(shown.find((field) => field.name === name) as PanelField));
  const text = limit === "read-only" ? READ_ONLY
    : limit === "listed" ? toolsCount(Array.isArray(listed) ? listed.length : 0)
    : narrowing.length > 0 ? SOME_TOOLS : ALL_TOOLS;
  return { text, limit, narrowing, composes, goes: goesWith(labels) };
}

/** Whether the Permissions chip stands aside for the Tools chip: on a harness where a limit
 * composes the permission mode, while one is on. */
export function limitTakesPermissions(harness: string, tools: ToolsWords | null): boolean {
  return tools !== null && tools.limit !== "none" && (LIMIT_COMPOSES[harness] ?? []).includes("permission_mode");
}
