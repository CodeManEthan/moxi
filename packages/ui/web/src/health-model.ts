// What the Health row says of the kept doctor run, worked out with no DOM so the tests can
// read it: the row's line for Home and the entries it shows when opened.

import type { Times } from "./client.ts";

/** The kept doctor run, as `/m/ui/api/checks` and the topic `ui.checks` give it. Through
 * the gateway `detail`, `fix`, `problem`, `fix_words`, `fix_command` and `error` are
 * always null. */
export interface Checks {
  /** When the kept run ended; null when none is kept. */
  at: string | null;
  running: boolean;
  rows: CheckRow[];
  /** Why the run gave no rows. */
  error: string | null;
}

/** One row of the kept run. */
export interface CheckRow {
  module: string;
  name: string;
  state: string;
  detail: string | null;
  /** The whole remedy as one text. */
  fix: string | null;
  /** What is wrong, in one plain sentence; null or absent from a module or a kept run
   * that gave none. */
  problem?: string | null;
  /** What to do, in words. */
  fix_words?: string | null;
  /** The one command to run, as a line to paste. */
  fix_command?: string | null;
  /** The module the row is about when that module was not installed at the run, on an
   * `off` row; null or absent otherwise. A page that lists modules leaves such a row out. */
  needs?: string | null;
}

/** The row's line, as the `detail` of a `moxi-home-row` event. */
export interface HealthLine {
  parts: Array<{ text: string; heavy?: boolean }>;
  time?: string;
  needs?: number;
  opens?: boolean;
  /** The failing and warning counts, once a run that worked is read. */
  figures?: Array<{ label: string; value: number }>;
}

/** One failing or warning check, as the opened row lists it. */
export interface HealthEntry {
  module: string;
  name: string;
  failing: boolean;
  detail: string | null;
  fix: string | null;
  problem: string | null;
  fixWords: string | null;
  fixCommand: string | null;
}

/** How a problem's fix is drawn: `words` as text, then `code` in mono with `Copy`, each
 * null when it has none. */
export interface FixView {
  words: string | null;
  code: string | null;
}

/**
 * A problem's fix. A command comes after its words, and `Copy` takes the command alone.
 * Words alone (the row wrote `fix` from them) are text with nothing to copy. A `fix` the
 * row didn't write from its parts, ready-made or from a module that gives no parts, is
 * drawn as it is, to copy, after the words when there are any.
 */
export function fixView(entry: HealthEntry): FixView {
  if (entry.fixCommand !== null) return { words: entry.fixWords, code: entry.fixCommand };
  if (entry.fix !== null && entry.fix !== entry.fixWords) return { words: entry.fixWords, code: entry.fix };
  return { words: entry.fixWords, code: null };
}

/** A problem's first line: its sentence, else its detail; null when it has neither. */
export function firstLine(entry: HealthEntry): string | null {
  return entry.problem ?? entry.detail;
}

/** The detail a problem's dim line carries: none when the detail is its first line. */
export function dimDetail(entry: HealthEntry): string | null {
  return entry.problem !== null && entry.detail !== entry.problem ? entry.detail : null;
}

function textOrNull(value: string | null | undefined): string | null {
  return typeof value === "string" && value ? value : null;
}

/** On the needs scale: something is broken. */
export const BROKEN = 30;

/** `at` as the time of day ui shows; "" when it is no time. */
export function clock(at: string | null, times: Times): string {
  const when = at === null ? NaN : Date.parse(at);
  if (Number.isNaN(when)) return "";
  return times.clock(at as string);
}

function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** The checks that fail, then those that warn, each group in the doctor's order. A state
 * that is not ok, off or fail reads as a warning. A row with the `needs` mark is never
 * one: the core sets it only on an `off` row. */
export function healthEntries(value: Checks | null): HealthEntry[] {
  const out: HealthEntry[] = [];
  for (const failing of [true, false]) {
    for (const row of value?.rows ?? []) {
      if (row.state === "ok" || row.state === "off" || isMarked(row) || (row.state === "fail") !== failing) continue;
      out.push({ module: row.module, name: row.name, failing, detail: textOrNull(row.detail), fix: textOrNull(row.fix),
                 problem: textOrNull(row.problem), fixWords: textOrNull(row.fix_words),
                 fixCommand: textOrNull(row.fix_command) });
    }
  }
  return out;
}

/** Whether the kept run ended with no rows: it could not run. The gateway cuts its
 * `error`, and a run that worked always has rows. */
export function runFailed(value: Checks | null): boolean {
  return value !== null && value.at !== null && value.rows.length === 0;
}

/** Whether a kept row carries the `needs` mark: it is about a part that was not
 * installed at the run. */
export function isMarked(row: CheckRow): boolean {
  return row.needs !== null && row.needs !== undefined;
}

/**
 * The words of the kept run's state: the counts of failing and warning checks, or that it
 * is checking, all pass, or could not run (with its `error` after ` · ` when there is
 * one). No check's own text and no time.
 */
export function healthWords(value: Checks | null): Array<{ text: string; heavy?: boolean }> {
  if (value === null || value.at === null) return [{ text: "Checking…" }];
  if (runFailed(value)) {
    return [{ text: "The checks could not run" }, ...(value.error ? [{ text: ` · ${value.error}` }] : [])];
  }
  const entries = healthEntries(value);
  const fails = entries.filter((entry) => entry.failing).length;
  const warns = entries.length - fails;
  if (entries.length === 0) return [{ text: "All checks pass" }];
  const warnings = count(warns, "warning", "warnings");
  if (fails === 0) return [{ text: warnings }];
  return [{ text: count(fails, "check failing", "checks failing"), heavy: true },
          ...(warns ? [{ text: `, ${warnings}` }] : [])];
}

/**
 * The Health row's line: `healthWords`, then the first entry's sentence, or its detail
 * when it has none, after ` · `, and the time. A text the gateway cut is left out together with its ` · `, so the phone reads the
 * counts alone. `desk` is false on the phone, where a run that could not run opens
 * nothing: there is nothing to press. Once a run that worked is read, the line carries two
 * count figures, `failing` and `warnings`; it sends no items, so while a check fails its
 * line is what needs the user.
 */
export function healthLine(value: Checks | null, desk: boolean, times: Times): HealthLine {
  const parts = healthWords(value);
  if (value === null || value.at === null) return { parts };
  const stamp = clock(value.at, times);
  const time = stamp ? { time: `checked ${stamp}` } : {};
  if (runFailed(value)) return { parts, ...time, needs: BROKEN, ...(desk ? { opens: true } : {}) };
  const entries = healthEntries(value);
  const fails = entries.filter((entry) => entry.failing).length;
  const figures = [{ label: "failing", value: fails }, { label: "warnings", value: entries.length - fails }];
  if (entries.length === 0) return { parts, ...time, figures };
  const first = firstLine(entries[0]);
  const detail = first ? [{ text: ` · ${first}` }] : [];
  return { parts: [...parts, ...detail], ...time, ...(fails ? { needs: BROKEN } : {}), opens: true, figures };
}

/** What the opened row's foot says of the rest: "" when no other check ran. With
 * `leaveOutMarked`, rows with the `needs` mark are not among the others. */
export function healthRest(value: Checks | null, options: { leaveOutMarked?: boolean } = {}): string {
  const rows = (value?.rows ?? []).filter((row) => options.leaveOutMarked !== true || !isMarked(row));
  const others = rows.length - healthEntries(value).length;
  return others > 0 ? "Every other check passes" : "";
}
