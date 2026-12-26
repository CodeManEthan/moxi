// What an opened item and the opened global file show, from `/api/view`: where the item
// comes from, a line per harness with its word, where it stands and why, its notes and
// its act; the global file's mode, its files and Turn off. No DOM, so the Node tests read
// it.

import type { View, ViewGlobalFile, ViewItem, ViewRow } from "./feed.ts";
import { FINE } from "./feed.ts";
import { globalModeAct, removeAct, sectionOf, toggleAct } from "./acts-model.ts";
import type { PageAct } from "./acts-model.ts";
import { cellsOf, indexRows, isOff, refusedNames } from "./items-model.ts";
import type { CellView, Tone } from "./items-model.ts";
import { actScope, copiesBack, scopeFlags } from "./placed-model.ts";
import type { CopyBack } from "./placed-model.ts";
import { harnessesLine, harnessWord, homeForm, sectionWord, stateWord } from "./words.ts";

/** What a Replace on a harness line opens: the confirm for that row. */
export interface ReplaceOpen {
  /** What `--replace` names. */
  id: string;
  /** The section the confirm opens under. */
  section: string;
  row: ViewRow;
}

/** One harness's line in the opened item. */
export interface HarnessLine {
  harness: string;
  /** `Claude Code`. */
  label: string;
  /** `placed`, `changed by hand`, …, of the row that speaks for the item there; null for a
   * harness with only a note. */
  word: string | null;
  /** How the word is drawn, as in the item's cell. */
  tone: Tone;
  /** Where it stands: `a link at ~/…`, `an entry in ~/…`; null where the table gives none. */
  where: string | null;
  /** Why, of every row the item has there. */
  why: string | null;
  notes: string[];
  /** `Turn off`, `Turn on` or none. */
  toggle: { label: string; act: PageAct } | null;
  replace: ReplaceOpen | null;
  /** `Copy your edit into the folder` beside Replace: on a row that is loadout's copy, or a
   * file saved over its link, edited where it stands; else null. */
  copyBack: CopyBack | null;
}

export interface OpenedItem {
  item: ViewItem;
  from: string;
  lines: HarnessLine[];
  /** For an item off for every harness: `Turn on for every harness` and the dim line naming
   * the harnesses that come back; else null. */
  enableAll: { label: string; act: PageAct; note: string } | null;
  remove: { label: string; note: string; act: PageAct };
}

/** A hook's command with each `home` followed by a separator written `~`. */
export function tildeCommand(command: string, home: string | null): string {
  if (home === null || home === "") return command;
  const base = home.replace(/[\\/]+$/, "");
  if (base === "") return command;
  let out = "";
  let at = 0;
  for (;;) {
    const hit = command.indexOf(base, at);
    if (hit < 0) return out + command.slice(at);
    const sep = command[hit + base.length];
    out += command.slice(at, hit) + (sep === "/" || sep === "\\" ? "~" : base);
    at = hit + base.length;
  }
}

/** The opened item's first line. */
export function fromLine(item: ViewItem, home: string | null): string {
  if (item.module !== null) return `From ${item.module}`;
  const what = item.what;
  if (item.kind === "hook" && what !== null && what.command !== null) {
    const command = tildeCommand(what.command, home);
    const tool = what.matcher === null ? "tool" : what.matcher;
    const when = what.event === "PreToolUse" ? `before each ${tool} call`
      : what.event === "PostToolUse" ? `after each ${tool} call` : `on ${what.event ?? "its event"}`;
    return `From loadout.toml · runs ${command} ${when}`;
  }
  return `From ${homeForm(item.source, home)}`;
}

/** What a hook, permission rule or MCP server writes, a line per key it has: `Event`,
 * `Matcher` and `Command` for a hook, `Command` or `URL` for a server, `Allow`, `Ask` and
 * `Deny` for a rule. None for a skill or an agent, whose document is read instead. */
export function whatLines(item: ViewItem, home: string | null): Array<{ label: string; text: string }> {
  const what = item.what;
  if (what === null) return [];
  const out: Array<{ label: string; text: string }> = [];
  const add = (label: string, text: string | null): void => {
    if (text !== null && text !== "") out.push({ label, text });
  };
  add("Event", what.event);
  add("Matcher", what.matcher);
  add("Command", what.command === null ? null : tildeCommand(what.command, home));
  add("URL", what.url);
  for (const [label, rules] of [["Allow", what.allow], ["Ask", what.ask], ["Deny", what.deny]] as const) {
    add(label, rules === null ? null : rules.join(", "));
  }
  return out;
}

/** The opened item's first line split as the page draws it: `From` at the left, then
 * what it comes from, then the rest (a hook's command and when it runs) dim. */
export function fromParts(from: string): { lead: string; rest: string | null } {
  const body = from.replace(/^From /, "");
  const at = body.indexOf(" · ");
  return at < 0 ? { lead: body, rest: null } : { lead: body.slice(0, at), rest: body.slice(at + 3) };
}

/** Where a row in place stands: `a link at ~/…`, `an entry in ~/…`. */
function standsAt(row: ViewRow, target: string | null): string | null {
  if (row.form === "link" || row.form === "junction") return `a link at ${target}`;
  if (row.form === "copy") return `a copy at ${target}`;
  if (row.form === "generated") return `${target}, made from the source`;
  if (row.form === "entry") return `an entry in ${target}`;
  return target;
}

/** The word, where and why of one row, by the opened item's table. */
export function rowWords(row: ViewRow, home: string | null, { refused = false } = {}): {
  word: string; where: string | null; why: string | null;
} {
  const target = row.target === null ? null : homeForm(row.target, home);
  const harness = harnessWord(row.harness ?? "");
  if (refused && !FINE.has(row.state)) {
    return { word: "not placed", where: target, why: "Nothing in its section can be placed now; Placed says why." };
  }
  switch (row.state) {
    case "ok": return { word: "placed", where: standsAt(row, target), why: null };
    case "partly": return { word: stateWord(row), where: standsAt(row, target), why: row.reason || null };
    case "missing": return { word: "not placed", where: target, why: "Install places it here." };
    case "modified":
      if (row.form === "entry") {
        return { word: "changed by hand", where: `an entry in ${target}`,
                 why: "Someone edited loadout's entry after loadout wrote it, so loadout leaves it alone." };
      }
      return { word: "changed by hand", where: target,
               why: `${harness} reads its own form of an agent file, which loadout makes from the source. `
                 + "Someone edited that file, so loadout leaves it alone." };
    case "blocked":
      if (row.edited && row.form === "copy") {
        return { word: "changed by hand", where: `a copy at ${target}`,
                 why: `${harness}'s copy was edited, so loadout leaves it alone.` };
      }
      if (row.edited) {
        return { word: "changed by hand", where: target,
                 why: "A file now stands where loadout's link was, so loadout leaves it alone." };
      }
      return { word: "in the way", where: target,
               why: "Something that isn't loadout's is there, so loadout leaves it alone." };
    case "stale": return { word: "out of date", where: target, why: "Install places the new version." };
    case "would-commit": return { word: "would be committed", where: target, why: row.reason || null };
    case "bad-source": return { word: "can't be read", where: null, why: row.reason || null };
    default: return { word: stateWord(row), where: target, why: row.reason || null };
  }
}

/** `texts` as sentences in one line, each said once; null for none. */
function sentences(texts: ReadonlyArray<string | null>): string | null {
  const said = [...new Set(texts.filter((text): text is string => text !== null && text !== ""))];
  if (said.length === 0) return null;
  return said.map((text, at) => at < said.length - 1 && !/[.!?]$/.test(text) ? `${text}.` : text).join(" ");
}

/** The word, where and why of an item for one harness, from every row it has there: the
 * word and place of the first, and why of each. `switched` is why it is off when the user
 * switched it off, else null and its own row says why. */
function cellWords(cell: CellView, switched: string | null, home: string | null, refused: boolean): {
  word: string | null; where: string | null; why: string | null;
} {
  const off = isOff(cell);
  const whys: Array<string | null> = [];
  for (const row of cell.rows) {
    if (row.state === "off") whys.unshift(switched ?? row.reason);
    else if (off && row.state === "stale") whys.push("Install takes it out.");
    else whys.push(rowWords(row, home, { refused: refused && !off }).why);
  }
  if (cell.rows.length === 0) return { word: cell.word, where: null, why: switched };
  const { word, where } = rowWords(cell.rows[0], home, { refused: refused && !off });
  return { word, where: word === "off" && switched !== null ? null : where, why: sentences(whys) };
}

/** The verb's words for a harness line's Replace, as the note shows it: `install
 * --replace=<id>` with the flags of the row's `applies`. */
export function replaceArgv(open: ReplaceOpen): string[] {
  const scope = actScope(open.row.applies, open.section);
  return ["install", `--replace=${open.id}`, ...(scope === null ? [] : scopeFlags(scope))];
}

/** The sentence of one note on an item's harness, or null for a code the line doesn't show. */
export function noteLine(code: string, harness: string): string | null {
  const word = harnessWord(harness);
  if (code === "trust") return `${word} runs a new hook only once you trust it in ${word}, and loadout can't tell whether you have.`;
  if (code === "unconfirmed") {
    return `Experimental: no run has confirmed yet that ${word} reads the file as loadout writes it.`;
  }
  return null;
}

/** The section's name inside a sentence: `your items`, a key, or a path in `~` form. */
export function sectionInLine(scope: string, view: View): string {
  if (scope === "user") return "your items";
  const section = view.sections.find((s) => s.where !== "user" && s.name === scope);
  return section === undefined ? scope : sectionWord(section, view.home);
}

/** The item `kind` `name` in section `scope` opened, or null when no section lists it. */
export function openedItem(view: View, scope: string, kind: string, name: string): OpenedItem | null {
  const item = view.items.find((i) => i.scope === scope && i.kind === kind && i.name === name);
  if (item === undefined) return null;
  const refused = refusedNames(view).has(scope);
  const cells = cellsOf(item, view.harnesses, indexRows(view.rows), refused);
  const section = sectionOf(scope);
  const allOff = item.disabled.includes("*");
  const notes = scope === "user" ? view.item_notes.filter((n) => n.kind === kind && n.name === name) : [];
  const lines: HarnessLine[] = [];
  for (const cell of cells) {
    const own = notes.map((n) => n.harness === cell.harness ? noteLine(n.code, n.harness) : null)
      .filter((line): line is string => line !== null);
    if (cell.word === null && own.length === 0) continue;
    const off = isOff(cell);
    // Off by the user's own switch, which the page can turn on again; else by what the
    // harness takes, which its row's reason says.
    const switched = off && (allOff || item.disabled.includes(cell.harness));
    const words = cellWords(cell, !switched ? null : allOff ? "you switched it off for every harness"
      : `you switched it off for ${harnessWord(cell.harness)}`, view.home, refused);
    const standing = cell.rows.filter((row) => row.state !== "off");
    if (standing.some((row) => row.prior)) {
      own.unshift(standing.every((row) => row.prior) ? "It was in your file before loadout, so it stays yours"
        : "Part of it was in your file before loadout, so that part stays yours");
    }
    const toggle = allOff || cell.word === null || (off && !switched) ? null
      : off ? { label: "Turn on", act: toggleAct(kind, name, cell.harness, section, { on: true }) }
      : { label: "Turn off", act: toggleAct(kind, name, cell.harness, section, { on: false }) };
    const id = `${kind}:${name}@${cell.harness}`;
    // Each button is of the row that needs it, whichever row gives the word.
    const over = cell.rows.find((row) => row.replaceable && row.applies !== null);
    const replace = over === undefined ? null : { id, section: scope, row: over };
    const copyBack = cell.rows.some(copiesBack) ? { id, section: scope } : null;
    lines.push({ harness: cell.harness, label: harnessWord(cell.harness), ...words, tone: cell.tone, notes: own,
                 toggle, replace, copyBack });
  }
  let enableAll: OpenedItem["enableAll"] = null;
  if (allOff) {
    const listed = item.harnesses ?? view.harnesses;
    const back = listed.filter((h) => !item.disabled.includes(h));
    enableAll = { label: "Turn on for every harness", act: toggleAct(kind, name, "*", section, { on: true }),
                  note: back.length === 0 ? "" : `${harnessesLine(back)} come back` };
  }
  return { item, from: fromLine(item, view.home), lines, enableAll,
           remove: { label: `Remove from ${sectionInLine(scope, view)}`, note: "its files stay in the folder",
                     act: removeAct(kind, name, section) } };
}

// -- the global file ------------------------------------------------------------------------

/** Each mode's sentence, and the one for a manifest that chooses none. */
export const MODE_LINES = {
  managed: "Managed: your own text stays, and loadout adds its part to each file.",
  "if-absent": "Only where absent: where a harness has no global file, loadout places global.md there.",
  off: "Off: loadout touches no global file.",
  none: "The manifest chooses no global mode yet, so it reads off and loadout touches no global file.",
} as const;

/** What loadout adds to a global file, by its form. */
export const FORM_WORDS: Readonly<Record<string, string>> = {
  line: "one line that names global.md",
  block: "a marked block",
  instructions: "one instructions entry",
  placed: "placed where it had none",
  left: "it has its own file, so loadout leaves it",
};

/** The confirm's words before Turn off. */
export const TURN_OFF_CONFIRM = "Turn off takes loadout's part out of each file and leaves your text";

export interface GlobalFileLine {
  harness: string;
  label: string;
  file: string;
  /** What loadout adds; null when the form isn't known. */
  adds: string | null;
  /** `the next install changes nothing`, or `the next install changes it`. */
  next: string;
  /** The diff `Show` opens, when the next install changes the file. */
  diff: string | null;
}

export interface OpenedGlobal {
  /** `From ~/my-loadout/global.md`; null when the manifest names no global text. */
  from: string | null;
  /** The three choices; `Off` opens the confirm, as Turn off does. */
  modes: Array<{ mode: "off" | "managed" | "if-absent"; label: string; current: boolean; act: PageAct | null }>;
  line: string;
  files: GlobalFileLine[];
  /** Turn off and its dim line; null while the manifest chooses off. */
  turnOff: { label: string; note: string; confirm: string } | null;
}

function fileLine(file: ViewGlobalFile, home: string | null): GlobalFileLine {
  const changes = file.changes;
  return { harness: file.harness, label: harnessWord(file.harness), file: homeForm(file.file, home),
           adds: file.form === null ? null : FORM_WORDS[file.form] ?? null,
           next: changes ? "the next install changes it" : "the next install changes nothing",
           diff: changes && file.diff !== "" ? file.diff : null };
}

/** The opened global file. Off and Turn off open the same confirm; the page sends
 * `globalOffAct` once it is confirmed. */
export function openedGlobal(view: View): OpenedGlobal {
  const g = view.global;
  const current = g.chosen ? g.mode : null;
  const modes = ([["off", "Off"], ["managed", "Managed"], ["if-absent", "Only where absent"]] as const)
    .map(([mode, label]) => ({ mode, label, current: current === mode,
                               act: mode === "off" || current === mode ? null : globalModeAct(mode) }));
  const line = !g.chosen ? MODE_LINES.none
    : g.mode === "managed" || g.mode === "if-absent" || g.mode === "off" ? MODE_LINES[g.mode] : MODE_LINES.off;
  return { from: g.source === null ? null : `From ${homeForm(g.source, view.home)}`, modes, line,
           files: g.files.map((file) => fileLine(file, view.home)),
           turnOff: g.chosen && g.mode === "off" ? null
             : { label: "Turn off", note: "takes loadout's part out of each file and leaves your text",
                 confirm: TURN_OFF_CONFIRM } };
}
