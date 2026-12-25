// The Settings page's rows with no DOM: which of a module's keys are drawn, each drawn
// key's row (its label, its control by type, the dim lines under it, `default ... · Reset`),
// the keys before and behind `More`, and the counts of changed keys in the list.
//
// A key is `GET /api/settings`' descriptor: `moxi.config.Key`'s fields, its value as JSON
// text (`json`), its default as JSON text (`default_json`), `changed`, and the page fields
// a module's schema may fill. A key with no page fields is drawn on its own facts: its
// dotted key in the label's place, its doc as the line, and no `More`.
//
// One set of drawn keys per module serves the pane, the counts, Find and the changed
// view: every key but one whose `needs` module is absent and one edited on another page
// (`elsewhere`). ui's `gateway.*` keys are drawn by the Phone group, not among the pane's
// rows, and are drawn keys only while that group shows. The read's `count` leaves them
// out; the page adds them here.
//
// A module's table keys (rows of a table it keeps in a file of its own, `table_title` set)
// are drawn after its other keys and their `More` line, one open block per table under
// its title and line. A table whose file can't be read is one item holding `table_error`
// in place of its rows: it is no key, so it is never drawn as a row or counted. When the
// module's own config file can't be read, its section holds the error and its tables'
// keys alone, which stay editable (`readKeys`, `readonlyKey`).
//
// A key that is one of the module's install questions carries `install`: the question,
// whether it is answered, and whether it is suggested on. The pane opens with them, in
// schema order (`installChoices`), and leaves them out of its other rows; Find and the
// changed view reach them as any key.

import type { FieldDescriptor } from "./client.ts";

/** The core's name in the list and the read. */
export const CORE = "moxi";
/** The module whose `gateway.*` keys the Phone group draws. */
export const PHONE_MODULE = "ui";
const PHONE_PREFIX = "gateway.";

/** The mark of a key whose change applies at once: it gets no sentence. */
export const MARK_NOW = "applies now";
/** The sentences for the marks the shell gives, where the mark's own words don't read as one. */
const MARK_SENTENCES: Record<string, string> = {
  "applies at next start": "Applies at the next start.",
  "turns the daemon on or off now": "Turns its daemon on or off.",
};

export const LOCKED = "Locked for this run of the shell.";
/** The hint in an empty path field. */
export const PATH_HINT = "an absolute path";

/** A string longer than this, or one holding a line break, is drawn as its first line and Edit. */
export const LONG_TEXT = 80;
/** A list whose items are all at most this long, and hold no space, is drawn as boxes. */
export const SHORT_ITEM = 24;
/** An enum with this many values or more is drawn as a pick list. */
export const PICK_FROM = 5;

/** An enum value and the words the page shows for it. */
export interface Choice {
  value: string;
  words: string;
}

/** `hurts`: the change that can hurt, and what the page says about it. */
export interface Hurts {
  /** `on` or `off` on a bool, `add` or `remove` on a list. */
  when: string;
  says: string;
  confirm: string;
  /** The warning stays while the value held equals `when`. */
  stays: boolean;
}

/** An install question's mark, from `moxi config <module> show --json`. */
export interface Install {
  /** The question as `moxi install` asks it, with no question mark. */
  question: string;
  /** An install recorded it, or the config file sets it. */
  answered: boolean;
  /** The answer the page selects until a person confirms one. */
  suggested: boolean;
}

/** One key of the read, with its page fields. */
export interface Setting extends FieldDescriptor {
  label?: string | null;
  line?: string | null;
  common?: boolean;
  group?: string | null;
  unit?: string | null;
  choices?: Choice[] | null;
  pick?: boolean;
  hurts?: Hurts | null;
  terminal?: { on: string; off: string } | null;
  elsewhere?: string | null;
  /** The value as JSON text. */
  json?: string;
  /** The default as JSON text. */
  default_json?: string;
  /** The value is not the default (a switch table: an entry is on). */
  changed?: boolean;
  /** A table key: its table's title, line and file (the home folder written `~`). */
  table_title?: string | null;
  table_line?: string | null;
  table_file?: string | null;
  /** The module's words for a value some of its uses refuse or leave out. */
  warning?: string | null;
  /** The module's words for a value every use refuses. */
  refused?: string | null;
  /** The key can only be removed: its value is a word and Reset its only control. */
  clear_only?: boolean;
  /** The one item of a table whose file can't be read: why, and the fix. */
  table_error?: string | null;
  table_fix?: string | null;
  /** The install question's mark; null on every other key. */
  install?: Install | null;
}

/** One module's section of the read. */
export interface Section {
  module: string;
  keys: Setting[];
  error: string | null;
  fix: string | null;
  readonly: boolean;
  /** The module's config file, the home folder written `~`. */
  file: string | null;
  /** Its drawn keys, ui's `gateway.*` left out. */
  count: number;
}

/** `text` parsed as JSON, or undefined when it is none. */
export function parsed(text: unknown): unknown {
  if (typeof text !== "string") return undefined;
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

/** The key's value, from its JSON text. */
export function valueOf(key: Setting): unknown {
  return parsed(key.json);
}

/** The key's default, from its JSON text. */
export function defaultOf(key: Setting): unknown {
  return parsed(key.default_json);
}

function words(text: unknown): string | null {
  return typeof text === "string" && text !== "" ? text : null;
}

/** Whether `key` is one of ui's keys the Phone group draws. */
export function isPhoneKey(module: string, key: Setting): boolean {
  return module === PHONE_MODULE && key.name.startsWith(PHONE_PREFIX);
}

/** Whether `key` is a row of a table the module keeps in a file of its own, or the item of
 * one that can't be read. */
export function isTableKey(key: Setting): boolean {
  return words(key.table_title) !== null;
}

/** Whether `key` is the item that stands for a table whose file can't be read. */
export function isTableError(key: Setting): boolean {
  return words(key.table_error) !== null;
}

/** Whether `key` is one of its module's install questions. */
export function isInstall(key: Setting): boolean {
  const install = key.install;
  return install !== null && typeof install === "object" && typeof install.question === "string";
}

/** The module's install choices, in schema order: its pane's keys that are install questions. */
export function installChoices(module: string, keys: readonly Setting[]): Setting[] {
  return paneKeys(module, keys).filter(isInstall);
}

/** The sub-head over a module's install choices, and the line under it. */
export const INSTALL_HEAD = "Install choices";
export const INSTALL_LINE = "Asked once when the module is installed. One not answered yet shows the suggested answer "
  + "until you confirm it or pick the other.";

/** The question as the page asks it: as `moxi install` asks it, first letter raised. */
export function questionWords(install: Install): string {
  const text = install.question.trim();
  return `${text.charAt(0).toUpperCase()}${text.slice(1)}?`; // noqa: MX7 -- charAt reads a character position
}

/** The line under an unanswered choice: its value now, and what the page suggests. */
export function unansweredWords(install: Install, on: boolean): string {
  return `Not answered yet · now ${on ? "on" : "off"} · suggested ${install.suggested ? "on" : "off"}`;
}

/** The words beside a choice whose answer was not taken. */
export function answerFailed(status: number, data: unknown): string {
  if (status === 0) return "Not answered: no answer from the shell, so the answer may not be written.";
  if (status === 403) return "Not answered: this browser is signed out.";
  const said = data !== null && typeof data === "object" ? data as Record<string, unknown> : {};
  const text = said.refused ?? said.conflict ?? said.error;
  const why = typeof text === "string" && text !== "" ? text.replace(/\.$/, "") : `the shell answered ${status}`;
  return `Not answered: ${why}.`;
}

/** The section's keys that were read: all of them, or, when the module's own config file
 * can't be read, its tables' keys alone. */
export function readKeys(section: Section): Setting[] {
  const keys = Array.isArray(section.keys) ? section.keys : [];
  return section.error === null ? keys : keys.filter(isTableKey);
}

/** Whether `key` is read-only for its section: a key of a file that can't be read. A
 * table key's file is its own, so a module's unreadable config file leaves it editable. */
export function readonlyKey(section: Section, key: Setting): boolean {
  return section.readonly === true && !isTableKey(key);
}

/**
 * The module's drawn keys, in schema order: every key but one whose `needs` module is
 * absent, one edited on another page, and a table that can't be read; ui's `gateway.*`
 * keys only while `phone`, the Phone group, shows.
 */
export function drawnKeys(module: string, keys: readonly Setting[], phone: boolean): Setting[] {
  return keys.filter((key) => typeof key?.name === "string" && key.needs_absent !== true && !words(key.elsewhere)
                              && !isTableError(key) && (phone || !isPhoneKey(module, key)));
}

/** The drawn keys the pane draws as rows: the Phone group's keys are its own. */
export function paneKeys(module: string, keys: readonly Setting[]): Setting[] {
  return drawnKeys(module, keys, false);
}

/** The section's drawn keys: the read's `count`, and ui's phone keys while the group shows. */
export function countOf(section: Section, phone: boolean): number {
  const base = Number.isInteger(section.count) ? section.count : paneKeys(section.module, section.keys).length;
  if (!phone) return base;
  return base + drawnKeys(section.module, section.keys, true).filter((key) => isPhoneKey(section.module, key)).length;
}

/** How many of the section's drawn keys that were read are changed from their default. */
export function changedCount(section: Section, phone: boolean): number {
  return drawnKeys(section.module, readKeys(section), phone).filter((key) => key.changed === true).length;
}

/**
 * The listed modules in the list's order: the core, ui, then the rest A to Z. The read
 * lists only present modules with settings; a name it lists twice is shown once.
 */
export function moduleOrder(listed: readonly string[]): string[] {
  const rest = [...new Set(listed.filter((name) => name !== CORE && name !== PHONE_MODULE))].sort();
  return [CORE, ...(listed.includes(PHONE_MODULE) ? [PHONE_MODULE] : []), ...rest];
}

/**
 * The total of changed drawn keys over every listed module, or null while a listed
 * module's section has not arrived, so the total is never a part read as the whole. A
 * section that can't be read counts only its tables' keys.
 */
export function totalChanged(listed: readonly string[], sections: ReadonlyMap<string, Section>,
                             phone: boolean): number | null {
  let total = 0;
  for (const name of new Set(listed)) {
    const section = sections.get(name);
    if (section === undefined) return null;
    total += changedCount(section, phone);
  }
  return total;
}

// --- words for a value ---------------------------------------------------------------------

/** `a`, `a and b`, `a, b and c`. */
export function joined(items: readonly string[]): string {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

function itemWords(item: unknown): string {
  if (typeof item === "string") return item;
  if (item !== null && typeof item === "object" && !Array.isArray(item)) {
    const name = (item as Record<string, unknown>).name;
    if (typeof name === "string" && name !== "") return name;
  }
  return JSON.stringify(item) ?? String(item);
}

/**
 * A value of `key` in words, as a row's `default`, a terminal key's value, `was` and Find
 * say it: `on`/`off`, an enum's `choices` words, a number, the text, `not set` for none or
 * an empty text, a list's items joined (a table row by its `name`), `none` for an empty
 * list, a switch table's entries that are on.
 */
export function valueWords(key: Setting, value: unknown): string {
  if (value === null || value === undefined || value === "") return "not set";
  if (typeof value === "boolean") return value ? "on" : "off";
  if (typeof value === "number") return String(value);
  if (typeof value === "string") {
    const choice = (key.choices ?? []).find((row) => row?.value === value);
    return choice ? choice.words : value;
  }
  if (Array.isArray(value)) return value.length === 0 ? "none" : joined(value.map(itemWords));
  if (typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>);
    if (key.switch_table === true) {
      const on = entries.filter(([, entry]) => entry === true).map(([name]) => name);
      return on.length === 0 ? "none" : joined(on);
    }
    return entries.length === 0 ? "none" : entries.map(([name, entry]) => `${name} = ${itemWords(entry)}`).join(", ");
  }
  return String(value);
}

// --- a row ----------------------------------------------------------------------------------

/** One switch of a switch table: an entry, written as `<table key>.<entry>`. */
export interface Toggle {
  key: string;
  label: string;
  on: boolean;
  /** The entry's mark as a sentence, or null when it applies at once. */
  line: string | null;
  /** The shell refuses a write to the entry for this run. */
  locked: boolean;
}

export type Control =
  /** A switch. */
  | { kind: "switch"; on: boolean }
  /** An enum's values side by side in a segmented switch, the selected one outlined. */
  | { kind: "choices"; options: Choice[]; selected: string }
  /** An enum's values in a pick list. */
  | { kind: "pick"; options: Choice[]; selected: string }
  /** A short field, right-aligned, with its unit after it. */
  | { kind: "number"; text: string; unit: string | null; whole: boolean }
  /** A field; a path's hint is `an absolute path`. */
  | { kind: "text"; text: string; path: boolean }
  /** A long text: its first line and Edit, which opens the whole text. */
  | { kind: "long"; text: string; first: string }
  /** A list of short items: each as a box, then Add (`none` when empty). */
  | { kind: "names"; items: string[] }
  /** A list of longer items: `<n> lines · Edit` and the first item. */
  | { kind: "lines"; items: string[]; first: string }
  /** A list of tables: one row per item, the columns the items' keys, Remove per row. */
  | { kind: "rows"; columns: string[]; rows: Record<string, unknown>[] }
  /** A switch table: one switch per entry. */
  | { kind: "switches"; toggles: Toggle[] }
  /** A table: its TOML text, behind Edit. */
  | { kind: "toml"; text: string }
  /** A key changed at the terminal: its value as a word, no control. */
  | { kind: "word"; text: string };

/** One drawn key as the page draws it. */
export interface Row {
  name: string;
  /** The label, or the dotted key when the key has none. */
  label: string;
  /** The key has a label, so its dotted key shows dim beside it. */
  labelled: boolean;
  control: Control;
  /** The dim lines under it, in order. */
  lines: string[];
  /** A terminal key's line: its words, then the command its Copy copies. */
  terminal: { lead: string; command: string } | null;
  /** `default <words>`, and whether `· Reset` follows; null on a key not changed. */
  defaults: { words: string; reset: boolean } | null;
  /** The shell refuses a write to the key for this run: its control is off. */
  locked: boolean;
  /** The module's words for a value every use refuses, drawn under the row as a save's
   * refusal is; null for none. */
  refused: string | null;
  /** The module's words for a value some uses refuse or leave out, under the row after
   * its mark; null for none. */
  warning: string | null;
}

/** The plain words a key leads with: its label, else its dotted key. */
export function labelOf(key: Setting): string {
  return words(key.label) ?? key.name;
}

/** A mark as a sentence under the row, or null for one that applies at once. */
export function markLine(mark: unknown): string | null {
  if (typeof mark !== "string" || mark === "" || mark === MARK_NOW) return null;
  const known = MARK_SENTENCES[mark];
  if (known) return known;
  const plain = mark.replaceAll("`", "");
  return `${plain[0].toUpperCase()}${plain.slice(1)}${/[.!?]$/.test(plain) ? "" : "."}`;
}

function terminalOf(key: Setting): { on: string; off: string } | null {
  const terminal = key.terminal;
  return terminal && typeof terminal.on === "string" && typeof terminal.off === "string" ? terminal : null;
}

function texts(items: readonly unknown[]): string[] {
  return items.map((item) => (typeof item === "string" ? item : itemWords(item)));
}

function isTable(item: unknown): item is Record<string, unknown> {
  return item !== null && typeof item === "object" && !Array.isArray(item);
}

/** The columns of a list of tables: every item's keys, in the order first met. */
function columnsOf(items: readonly Record<string, unknown>[]): string[] {
  const out: string[] = [];
  for (const item of items) for (const name of Object.keys(item)) if (!out.includes(name)) out.push(name);
  return out;
}

function enumControl(key: Setting, value: unknown): Control {
  const values = Array.isArray(key.values) ? key.values.filter((v): v is string => typeof v === "string") : [];
  const words = new Map((key.choices ?? []).map((row) => [row.value, row.words]));
  const options = values.map((v) => ({ value: v, words: words.get(v) ?? v }));
  const selected = typeof value === "string" ? value : "";
  // A value the list doesn't offer stays in it as the chosen one, so choosing it again is
  // no change; the key's warning or refused line says why it is not offered.
  if (selected !== "" && !values.includes(selected)) options.push({ value: selected, words: words.get(selected) ?? selected });
  return { kind: key.pick === true || values.length >= PICK_FROM ? "pick" : "choices", options, selected };
}

function listControl(key: Setting, value: unknown): Control {
  const items = Array.isArray(value) ? value : [];
  const fallback = defaultOf(key);
  const sample = items.length > 0 ? items : Array.isArray(fallback) ? fallback : [];
  if (sample.length > 0 && sample.every(isTable)) {
    return { kind: "rows", columns: columnsOf(sample as Record<string, unknown>[]),
             rows: items.filter(isTable).map((item) => ({ ...item })) };
  }
  const strings = texts(items);
  if (strings.every((item) => item.length <= SHORT_ITEM && !/\s/.test(item))) return { kind: "names", items: strings };
  return { kind: "lines", items: strings, first: strings[0] ?? "" };
}

/** The control `key` is drawn with, by its type (a terminal key: its value as a word). */
export function controlOf(key: Setting): Control {
  const value = valueOf(key);
  if (terminalOf(key) || key.clear_only === true) return { kind: "word", text: valueWords(key, value) };
  if (key.switch_table === true) {
    const entries = Array.isArray(key.entries) ? key.entries : [];
    return { kind: "switches", toggles: entries.filter((entry) => typeof entry?.key === "string").map((entry) => ({
      key: entry.key, label: entry.name || entry.key, on: entry.value === true, line: markLine(entry.mark),
      locked: entry.locked === true })) };
  }
  switch (key.type) {
    case "bool":
      return { kind: "switch", on: value === true };
    case "enum":
      return enumControl(key, value);
    case "int":
    case "float":
      // A text held for a number that doesn't read as one shows as typed.
      return { kind: "number", text: typeof value === "number" || typeof value === "string" ? String(value) : "",
               unit: words(key.unit),
               whole: key.type === "int" };
    case "list":
      return listControl(key, value);
    case "table":
      return { kind: "toml", text: typeof key.value === "string" ? key.value : "" };
    default: {
      // A text key holding another kind of value (a flag's bare `true`) shows its spelling.
      const text = typeof value === "string" ? value : typeof key.value === "string" ? key.value : "";
      if (text.length > LONG_TEXT || /[\r\n]/.test(text)) return { kind: "long", text, first: text.split(/\r?\n/)[0] };
      return { kind: "text", text, path: key.type === "path" };
    }
  }
}

/**
 * The dim lines under a row, in order: the key's `line` (with a label) or its doc
 * (without one); its mark as a sentence when it does not apply at once; who sets it
 * when the shell's environment does; why a switch table's entries can't all be listed;
 * and the lock (a switch table's is on its locked entries alone).
 */
export function linesOf(key: Setting): string[] {
  const out: string[] = [];
  const said = words(key.label) ? words(key.line) : words(key.line) ?? words(key.doc);
  if (said) out.push(said);
  const mark = markLine(key.mark);
  if (mark) out.push(mark);
  if (key.source === "env" && words(key.env)) {
    out.push(`Set by ${key.env} in the shell's environment, which wins over the file.`);
  }
  if (key.switch_table === true && key.declarations === "unavailable" && words(key.reason)) out.push(key.reason as string);
  // A switch table the read marks locked holds a locked entry: the entry says so, and
  // the others stay open.
  if (key.locked === true && key.switch_table !== true) out.push(LOCKED);
  return out;
}

/**
 * `default <value>` on a changed key, with `· Reset` only where a write would change the
 * value read: the file holds it, it is not locked and not changed at the terminal.
 */
export function defaultsOf(key: Setting): { words: string; reset: boolean } | null {
  if (key.changed !== true) return null;
  return { words: valueWords(key, defaultOf(key)),
           reset: key.source === "file" && key.locked !== true && terminalOf(key) === null };
}

/** A terminal key's line: its words, and the command for the state it is not in, which
 * the line shows after them and Copy copies. */
export function terminalLine(key: Setting): { lead: string; command: string } | null {
  const terminal = terminalOf(key);
  if (!terminal) return null;
  return valueOf(key) === true ? { lead: "Turned off at the terminal:", command: terminal.off }
                               : { lead: "Turned on at the terminal:", command: terminal.on };
}

/** The row for one drawn key. */
export function rowOf(key: Setting): Row {
  return {
    name: key.name,
    label: labelOf(key),
    labelled: words(key.label) !== null,
    control: controlOf(key),
    lines: linesOf(key),
    terminal: terminalLine(key),
    defaults: defaultsOf(key),
    locked: key.locked === true && key.switch_table !== true,
    refused: words(key.refused),
    warning: words(key.warning),
  };
}

// --- More and the sub-heads ------------------------------------------------------------------

/**
 * The pane's keys before `More` and behind it: the `common` keys, in schema order, then
 * the rest. A module that marks no key common shows every key, with no `More` (null).
 */
export function splitMore(keys: readonly Setting[]): { first: Setting[]; more: Setting[] | null } {
  if (!keys.some((key) => key.common === true)) return { first: [...keys], more: null };
  const more = keys.filter((key) => key.common !== true);
  return { first: keys.filter((key) => key.common === true), more: more.length > 0 ? more : null };
}

/** The keys of a module that are not table keys: the ones `More` splits. */
export function ownKeys(keys: readonly Setting[]): Setting[] {
  return keys.filter((key) => !isTableKey(key));
}

/** One table's block: its title, its line, its file, and its drawn keys, or why its file
 * can't be read. */
export interface TableBlock {
  title: string;
  line: string | null;
  file: string | null;
  keys: Setting[];
  error: string | null;
  fix: string | null;
}

/**
 * The tables among `keys` (a section's keys), in the order they first appear: each with
 * its keys among `drawn`, or its error and fix and no key.
 */
export function tablesOf(keys: readonly Setting[], drawn: readonly Setting[]): TableBlock[] {
  const out: TableBlock[] = [];
  for (const key of keys) {
    const title = words(key.table_title);
    if (title === null || out.some((table) => table.title === title)) continue;
    const error = isTableError(key);
    out.push({ title, line: words(key.table_line), file: words(key.table_file),
               keys: error ? [] : drawn.filter((row) => row.table_title === title),
               error: error ? words(key.table_error) : null, fix: error ? words(key.table_fix) : null });
  }
  return out;
}

/** The foot's line for a table's file. */
export function tableFileWords(table: TableBlock): string | null {
  return table.file !== null ? `${table.title} are kept in ${table.file}` : null;
}

/** A run of keys under one sub-head (none for keys with no `group`). */
export interface Block {
  group: string | null;
  keys: Setting[];
}

/**
 * The keys under their sub-heads: one block per `group`, drawn once where the group first
 * appears in the file, gathering every key of that group in file order wherever it sits;
 * the keys with no group likewise make one block with no sub-head.
 */
export function blocksOf(keys: readonly Setting[]): Block[] {
  const out: Block[] = [];
  for (const key of keys) {
    const group = words(key.group);
    const block = out.find((found) => found.group === group);
    if (block) block.keys.push(key);
    else out.push({ group, keys: [key] });
  }
  return out;
}

/**
 * The `More` line's words after `More`: `<n> settings: <what>`, `what` being the group
 * names in order, then the labels of the keys with no group, each in lower case; then
 * `· <k> changed` when any is.
 */
export function moreWords(more: readonly Setting[]): { text: string; changed: string | null } {
  const groups: string[] = [];
  const loose: string[] = [];
  for (const key of more) {
    const group = words(key.group);
    if (group) {
      if (!groups.includes(group)) groups.push(group);
    } else {
      loose.push(labelOf(key));
    }
  }
  const what = [...groups, ...loose].map((name) => name.toLowerCase()).join(", ");
  const k = more.filter((key) => key.changed === true).length;
  return { text: `${more.length} ${more.length === 1 ? "setting" : "settings"}: ${what}`,
           changed: k > 0 ? `${k} changed` : null };
}

// --- the frame: the list, the pane's state and the read's failure -----------------------------

/** One module in the list. */
export interface ListEntry {
  module: string;
  /** How many of its drawn keys are changed, once its section is in; null at none or before. */
  changed: number | null;
  /** Its section came with an error: `can't be read` under its name. */
  unreadable: boolean;
}

/** The list: every listed module in the list's order, each with its count once its section is in. */
export function listEntries(listed: readonly string[], sections: ReadonlyMap<string, Section>,
                            phone: boolean): ListEntry[] {
  return moduleOrder(listed).map((module) => {
    const section = sections.get(module);
    const unreadable = section !== undefined && section.error !== null;
    const n = section === undefined ? 0 : changedCount(section, phone);
    return { module, changed: n > 0 ? n : null, unreadable };
  });
}

/** One group of the list, under its small label: the core and ui, then the rest. */
export interface ListGroup {
  label: string;
  entries: ListEntry[];
}

/** The list's two groups: `Core and shell` (the core and ui) and `Modules` (the rest, A to
 * Z); a group with no entry is left out. */
export function listGroups(entries: readonly ListEntry[]): ListGroup[] {
  const core = entries.filter((entry) => entry.module === CORE || entry.module === PHONE_MODULE);
  const rest = entries.filter((entry) => entry.module !== CORE && entry.module !== PHONE_MODULE);
  return [{ label: "Core and shell", entries: core }, { label: "Modules", entries: rest }]
    .filter((group) => group.entries.length > 0);
}

/** One part of the header's summary: its figure, in the text colour, or none; the dim
 * words after it; and a command drawn as code after those, or none. */
export interface SummaryPart {
  figure: number | null;
  text: string;
  code?: string;
}

/**
 * The header's summary: how many modules are listed, how many settings are changed from
 * their defaults once every listed module's section is in (left out until then, as the
 * list's total is), and how the page reads and writes them.
 */
export function settingsSummary(listed: readonly string[] | null, sections: ReadonlyMap<string, Section>,
                                phone: boolean): SummaryPart[] {
  if (listed === null) return [];
  const modules = new Set(listed).size;
  const parts: SummaryPart[] = [{ figure: modules, text: modules === 1 ? " module" : " modules" }];
  const total = totalChanged(listed, sections, phone);
  if (total !== null) {
    parts.push({ figure: total, text: ` ${total === 1 ? "setting" : "settings"} changed from their defaults` });
  }
  parts.push({ figure: null, text: "read and written through ", code: "moxi config" });
  return parts;
}

/** Whether a row carries the changed edge: its key, as shown, differs from its default. */
export function changedEdge(key: Setting): boolean {
  return key.changed === true;
}

/** What the pane shows for the module shown: its section not in yet, one that can't be
 * read, one with no drawn key, or its rows. */
export type PaneState = "reading" | "unreadable" | "empty" | "rows";

export function paneState(section: Section | undefined): PaneState {
  if (section === undefined) return "reading";
  // A module's own file that can't be read still shows its tables' blocks.
  const tables = tablesOf(section.keys, []).length > 0;
  if (section.error !== null) return tables ? "rows" : "unreadable";
  return paneKeys(section.module, section.keys).length === 0 && !tables ? "empty" : "rows";
}

export const NOTHING_HERE = "Nothing here can be changed on this page.";
/** How long the pane stays blank before it says it is reading. */
export const READING_AFTER_MS = 400;
export const READING = "Reading…";

/** The words for a read of the settings that got no answer it could use. */
export function readFailed(status: number, data: unknown): string {
  if (status === 0) return "No answer from the shell, so the settings could not be read.";
  if (status === 403) return "This browser is signed out.";
  const said = data !== null && typeof data === "object" ? data as Record<string, unknown> : {};
  const text = said.refused ?? said.conflict ?? said.error;
  return typeof text === "string" && text !== "" ? text : `The shell answered ${status} for the settings.`;
}

/** A section's error as the pane says it. */
export function unreadableWords(section: Section): string {
  return `${section.module}'s settings can't be read: ${section.error ?? ""}`;
}
