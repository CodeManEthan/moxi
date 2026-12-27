// The Pinned section on Home's left side, worked out with no DOM: what a kind's component
// reports for one pin (`readReport`) and offers to the finder (`readOptions`), the words
// the section and its strip show, the rows it draws and their order, how many pins the
// strip has room for, and what a typed text finds. `pinned.ts` draws what these say.
//
// A pin is drawn only while a module announces its kind; one of a kind nobody announces
// stays in the store, is not drawn and is not counted.

import { STATES } from "./rail-model.ts";
import type { MarkState } from "./rail-model.ts";
import { isPinText } from "./pin.ts";
import type { Pin } from "./pin.ts";

/** The `localStorage` item that keeps the section folded in this browser: `folded`, or
 * nothing. A blocked store reads as unfolded. */
export const PINNED_STORAGE = "moxi-ui-pinned";

/** How many rows show before `Show all <n>`. */
export const SHOWN_MAX = 12;
/** How many of a kind's things the finder lists before `<n> more. Type to narrow.` */
export const FIND_MAX = 50;
/** How long after the last key the finder sets `find` again. */
export const FIND_AFTER_MS = 200;
/** When `Reading…` shows, under the heading and in a kind of the finder that hasn't
 * answered. */
export const READING_AFTER_MS = 400;
/** How long a row that joined shows `New`. */
export const NEW_MS = 6_000;
/** How far a mouse or a pen moves a row before it drags. */
export const DRAG_PX = 6;
/** The longest key a pin takes, in characters; a thing with a longer one can't be pinned. */
export const KEY_MAX = 300;

/** The strip's measures, as shell.css draws them: 32 px items 6 px apart, 10 px at both
 * ends. */
export const STRIP_ITEM_PX = 32;
export const STRIP_GAP_PX = 6;
export const STRIP_END_PX = 10;

/** The event a kind's component sends for its pin's row, and the one it answers `find`
 * with. */
export const STATE_EVENT = "moxi-pin-state";
export const OPTIONS_EVENT = "moxi-pin-options";

/** What a kind's component last reported of one pin. A value of the wrong type reads as
 * none. */
export interface PinReport {
  /** The thing's name now; "" for none. */
  label: string;
  /** One of `<moxi-ui-mark>`'s states, or "". */
  mark: MarkState | "";
  /** A whole number, 0 for none. */
  count: number;
  /** Whether the count waits on the person. */
  waits: boolean;
  /** What the strip's label adds, such as `2 questions waiting on you`. */
  words: string;
  /** Whether the module can't find the thing. */
  gone: boolean;
}

/** One thing a kind's component offers to pin. */
export interface FindItem {
  key: string;
  label: string;
  words: string;
  mark: MarkState | "";
  harness: string;
}

/** What a kind's component answered `find` with: the things, or a line to show in their
 * place. */
export interface FindAnswer {
  items: FindItem[];
  error: string;
}

/** A kind as the section knows it: its word, its title and its glyph. */
export interface KindInfo {
  kind: string;
  title: string;
  icon: string;
}

/** The report of a pin whose component hasn't reported. */
export const NO_REPORT: PinReport = Object.freeze({ label: "", mark: "", count: 0, waits: false, words: "", gone: false });

function text(value: unknown): string {
  return typeof value === "string" && isPinText(value) ? value.trim() : "";
}

function markOf(value: unknown): MarkState | "" {
  return typeof value === "string" && (STATES as readonly string[]).includes(value) ? (value as MarkState) : "";
}

/** A `moxi-pin-state` detail as the section reads it: each field of the wrong type, and a
 * detail that is no object, reads as none. */
export function readReport(detail: unknown): PinReport {
  if (typeof detail !== "object" || detail === null) return { ...NO_REPORT };
  const record = detail as Record<string, unknown>;
  const count = typeof record.count === "number" && Number.isInteger(record.count) && record.count > 0
    ? record.count : 0;
  return {
    label: text(record.label),
    mark: markOf(record.mark),
    count,
    waits: record.waits === true,
    words: text(record.words),
    gone: record.gone === true,
  };
}

/** Whether `key` is longer than a pin takes, counting Unicode code points. */
export function isKeyTooLong(key: string): boolean {
  return key.length > KEY_MAX && Array.from(key).length > KEY_MAX;
}

/** A `moxi-pin-options` detail as the finder reads it. An item with no one-line key or
 * label, with a key over 300 characters, or with a key given before is left out. */
export function readOptions(detail: unknown): FindAnswer {
  if (typeof detail !== "object" || detail === null) return { items: [], error: "" };
  const record = detail as Record<string, unknown>;
  const items: FindItem[] = [];
  const seen = new Set<string>();
  for (const item of Array.isArray(record.items) ? record.items : []) {
    if (typeof item !== "object" || item === null) continue;
    const row = item as Record<string, unknown>;
    if (typeof row.key !== "string" || !isPinText(row.key) || isKeyTooLong(row.key) || seen.has(row.key)) continue;
    const label = text(row.label);
    if (label === "") continue;
    seen.add(row.key);
    items.push({ key: row.key, label, words: text(row.words), mark: markOf(row.mark), harness: text(row.harness) });
  }
  return { items, error: text(record.error) };
}

/** A pin's id among the rows: its kind and key together. */
export function pinId(kind: string, key: string): string {
  return JSON.stringify([kind, key]);
}

/** A kind's word as a person reads it: hyphens as spaces. */
export function kindWord(kind: string): string {
  return kind.replace(/-/g, " ");
}

/** The letters whose names start with a vowel's sound, so a word of one such letter takes
 * `an`. */
const VOWEL_NAMED = new Set("aefhilmnorsx");

/** `a <kind>` or `an <kind>`, hyphens as spaces. */
export function aKind(kind: string): string {
  const word = kindWord(kind);
  const first = word.split(" ")[0];
  const an = first.length === 1 ? VOWEL_NAMED.has(first) : /^[aeiou]/.test(first);
  return `${an ? "an" : "a"} ${word}`;
}

/** The kinds as one phrase: `a round`; `a session or a round`; `an x, a y or a z`. */
export function kindsPhrase(kinds: readonly string[]): string {
  const words = kinds.map(aKind);
  if (words.length <= 1) return words[0] ?? "";
  return `${words.slice(0, -1).join(", ")} or ${words[words.length - 1]}`;
}

/** What the section says with no pin drawn. */
export function emptyWords(kinds: readonly string[]): string {
  return `Nothing pinned yet. Pin ${kindsPhrase(kinds)} to keep it here.`;
}

/** The dim line under the heading for the file's `state`, or "" for none. On the phone,
 * where nothing is pinned, `unreadable` says its first sentence only. */
export function fileLine(state: unknown, aside: unknown, gateway: boolean): string {
  switch (state) {
    case "unreadable":
      return gateway ? "The pins file can't be read."
        : "The pins file can't be read. Your next pin starts a new list and keeps the old file beside it.";
    case "aside":
      return typeof aside === "string" && aside.trim() !== ""
        ? `The old pins file couldn't be read. It is kept beside the new one as ${aside}.` : "";
    case "unavailable":
      return "The pins file can't be opened. Pins can't be changed now.";
    default:
      return "";
  }
}

/** The pins drawn: those of a kind in `kinds`, in their order. */
export function drawnPins(pins: readonly Pin[], kinds: readonly string[]): Pin[] {
  const announced = new Set(kinds);
  return pins.filter((item) => announced.has(item.kind));
}

/** How many rows show of `count`: all when `all`, else at most `SHOWN_MAX`. */
export function shownCount(count: number, all: boolean): number {
  return all ? count : Math.min(count, SHOWN_MAX);
}

/** The words of the button under the rows, or "" when the rows fit: `Show all <n>` while
 * folded to 12, `Show 12` while all show. */
export function moreWords(count: number, all: boolean): string {
  if (count <= SHOWN_MAX) return "";
  return all ? `Show ${SHOWN_MAX}` : `Show all ${count}`;
}

/** A move among the rows drawn: the row's place after it, and the pin that then follows
 * it, which the act takes as `before` (null at the end). */
export interface Move {
  to: number;
  before: string | null;
}

/** Where the row at `from` goes when it is dropped in the gap `gap` (0 before the first
 * row, `ids.length` after the last), or null when it stays where it is. */
export function dropMove(ids: readonly string[], from: number, gap: number): Move | null {
  if (from < 0 || from >= ids.length || gap < 0 || gap > ids.length) return null;
  if (gap === from || gap === from + 1) return null;
  const rest = ids.filter((_, at) => at !== from);
  const to = gap > from ? gap - 1 : gap;
  return { to, before: rest[to] ?? null };
}

/** The row at `from` moved by one, `-1` up or `1` down; null at either end. */
export function stepMove(ids: readonly string[], from: number, by: -1 | 1): Move | null {
  const to = from + by;
  if (from < 0 || from >= ids.length || to < 0 || to >= ids.length) return null;
  return dropMove(ids, from, by < 0 ? to : to + 1);
}

/** One act for the drawn rows: unpin the row `id`, move it one place (`by` is `-1` or
 * `1`), or drop it before the row `before` (null puts it last). */
export type QueuedAct =
  | { kind: "unpin"; id: string }
  | { kind: "step"; id: string; by: -1 | 1 }
  | { kind: "drop"; id: string; before: string | null };

/** What an act sends once its turn comes: unpin, or a move whose `before` is the row
 * that should then follow it (null puts it last). */
export type DueAct =
  | { kind: "unpin" }
  | { kind: "move"; before: string | null };

/** What `act` sends among the rows `ids`, in the order they stand when its turn comes.
 * Null when it sends nothing: its pin is gone, a step would leave the row where it is,
 * or the pin a drop was set down in front of is gone. */
export function dueAct(ids: readonly string[], act: QueuedAct): DueAct | null {
  const from = ids.indexOf(act.id);
  if (from < 0) return null;
  if (act.kind === "unpin") return { kind: "unpin" };
  if (act.kind === "step") {
    const move = stepMove(ids, from, act.by);
    return move === null ? null : { kind: "move", before: move.before };
  }
  if (act.before !== null && ids.indexOf(act.before) < 0) return null;
  if (act.before === act.id) return null;
  const following = ids[from + 1] ?? null;
  if (following === act.before) return null;
  return { kind: "move", before: act.before };
}

/** Whether the rows `ids` show that `due` has happened to the row `id`: an unpin is
 * gone, and a move is followed by `before` (by nothing, at the end). */
export function actLanded(ids: readonly string[], id: string, due: DueAct): boolean {
  const at = ids.indexOf(id);
  if (due.kind === "unpin") return at < 0;
  return at >= 0 && (ids[at + 1] ?? null) === due.before;
}

/** What the live region says of the row `name` at `at` (from 0) among `count`. */
export function placeWords(name: string, at: number, count: number): string {
  return `${name}, ${at + 1} of ${count}`;
}

/** The gap a pointer at `y` falls in, among rows whose tops and bottoms are `rows`, in
 * order: before the first row whose middle is under it, else after the last. */
export function gapAt(rows: ReadonlyArray<{ top: number; bottom: number }>, y: number): number {
  const at = rows.findIndex((row) => y < (row.top + row.bottom) / 2);
  return at < 0 ? rows.length : at;
}

/** How many items fit a strip `heightPx` tall. */
export function stripRoom(heightPx: number): number {
  if (!Number.isFinite(heightPx) || heightPx <= 0) return 0;
  return Math.max(0, Math.floor((heightPx - 2 * STRIP_END_PX + STRIP_GAP_PX) / (STRIP_ITEM_PX + STRIP_GAP_PX)));
}

/** Of `pins` pins, how many get a strip item of their own in a strip `heightPx` tall that
 * also holds `others` items, and how many end in one `+N` item (0 for none). At least one
 * pin shows. */
export function stripFit(heightPx: number, others: number, pins: number): { shown: number; more: number } {
  if (pins <= 0) return { shown: 0, more: 0 };
  const room = stripRoom(heightPx) - others;
  if (pins <= room) return { shown: pins, more: 0 };
  const shown = Math.max(1, room - 1);
  return { shown, more: pins - shown };
}

/** A pin's strip label and accessible name: `Pinned round Login rework, 2 questions waiting
 * on you`, its kind, its name now, and the words its row reports. */
export function stripLabel(kind: string, name: string, words: string): string {
  return `Pinned ${kindWord(kind)} ${name}${words === "" ? "" : `, ${words}`}`;
}

/** The `+N` item's words and its accessible name. */
export function moreItem(more: number): { text: string; name: string } {
  return { text: `+${more}`, name: `${more} more ${more === 1 ? "pin" : "pins"}` };
}

/** The name a row shows: what its component reports, else the stored label. */
export function nameOf(pin: Pin, report: PinReport): string {
  return report.label !== "" ? report.label : pin.label;
}

/** How many of `reports` wait on the person with a count above 0, as the strip's
 * `Pinned` counts them. */
export function waitingCount(reports: Iterable<PinReport>): number {
  let count = 0;
  for (const report of reports) if (report.waits && report.count > 0) count += 1;
  return count;
}

/** The words typed, lower-cased; none for a blank text. */
export function findWords(typed: string): string[] {
  return typed.toLowerCase().split(/\s+/).filter((word) => word !== "");
}

/** Whether every word typed is in the item's label, words or key, whatever the case. */
export function matches(item: FindItem, words: readonly string[]): boolean {
  const hay = `${item.label}\n${item.words}\n${item.key}`.toLowerCase();
  return words.every((word) => hay.includes(word));
}

/** The things a kind's answer shows for `typed`: the first `FIND_MAX` that match, and how
 * many more match. */
export function findLines(items: readonly FindItem[], typed: string): { shown: FindItem[]; more: number } {
  const words = findWords(typed);
  const found = items.filter((item) => matches(item, words));
  return { shown: found.slice(0, FIND_MAX), more: Math.max(0, found.length - FIND_MAX) };
}

/** The line under a kind's things when more match than show. */
export function moreLine(more: number): string {
  return `${more} more. Type to narrow.`;
}

/** The option the arrows move to from `current` among `count`, wrapping; null with none. */
export function optionStep(current: number, count: number, key: string): number | null {
  if (count <= 0) return null;
  if (key === "ArrowDown") return current < 0 ? 0 : (current + 1) % count;
  if (key === "ArrowUp") return current < 0 ? count - 1 : (current - 1 + count) % count;
  return null;
}

/** Whether the item kept under `PINNED_STORAGE` folds the section. */
export function readFolded(raw: string | null): boolean {
  return raw === "folded";
}
