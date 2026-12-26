// The Git hooks page's history and the words it draws from the two history reads.

import type { Times } from "/m/ui/client.js";

import type { RecordRow, RepoRow } from "./feed.ts";
import { counted, joinAnd, pieceName, refuseWord, whenWord } from "./words.ts";

type Outcome = "refused" | "broke";

export interface HistoryEntry {
  at: number;
  committer: string | null;
  count: number;
  ended: Outcome;
  error: string | null;
  event: string;
  file: string | null;
  line: string | null;
  piece: string;
  reason: string | null;
}

export interface HistoryCount {
  broke: number;
  broke_at: number[];
  committer: string | null;
  piece: string;
  refused: number;
  refused_at: number[];
}

export interface HistoryDay {
  day: string;
  entries: HistoryEntry[];
  full_at: number | null;
}

export interface TodayHistory extends Omit<HistoryDay, "day"> {
  counts: HistoryCount[];
  earlier: boolean;
  more: boolean;
}

export interface EarlierHistory {
  days: HistoryDay[];
  more: boolean;
}

export const OLDER = "Older ones aren't shown";

type Open = Pick<RepoRow, "records">;

export function takenBy(row: Pick<HistoryEntry, "piece" | "committer">, ended: Outcome, record: RecordRow): boolean {
  return ended === "broke" ? record.kind === "piece" && record.piece === row.piece
    : row.committer !== null && record.kind === "commit" && record.spec === row.committer;
}

export function isTaken(repo: Open, row: Pick<HistoryEntry, "piece" | "committer">, ended: Outcome): boolean {
  return repo.records.some((record) => takenBy(row, ended, record));
}

/** Counts over all the chosen rows, with the newest three times. */
export function tally(rows: readonly HistoryCount[], ended: Outcome): { count: number; newest: number[] } {
  const count = rows.reduce((sum, row) => sum + row[ended], 0);
  const newest = rows.flatMap((row) => row[`${ended}_at`]).sort((a, b) => b - a).slice(0, 3);
  return { count, newest };
}

export function fullWords(at: number, day: string | null, today: string | null, times: Times): string {
  if (times.day(at) === day) return `the list was full at ${times.clock(at)}`;
  if (day === today) return `the list was full at ${whenWord(at, today, times).replace(/^yesterday (.+)$/, "$1 yesterday")}`;
  return `the list was full on ${times.date(at)} at ${times.clock(at)}`;
}

export function historyLatest(repo: Pick<RepoRow, "history" | "records">, names: Map<string, string>,
                              today: string | null, times: Times): string | null {
  const history = repo.history;
  if (history == null) return null;
  const parts: string[] = [];
  const full = history.full_at !== null;
  for (const ended of ["refused", "broke"] as const) {
    const kept = history.counts.filter((row) => row[ended] > 0 && !isTaken(repo, row, ended));
    if (kept.length === 0) continue;
    const pieces = new Set([...names.keys(), ...kept.map((row) => row.piece)]);
    let total = 0;
    const words: string[] = [];
    let manyTimes = false;
    for (const piece of pieces) {
      const { count, newest } = tally(kept.filter((row) => row.piece === piece), ended);
      if (!count) continue;
      total += count;
      const name = names.get(piece) ?? pieceName(piece);
      const clocks = [...newest].reverse().map((at) => times.clock(at)).join(", ");
      const rest = count > newest.length ? ` and ${count - newest.length} more` : "";
      manyTimes ||= newest.length > 1;
      words.push(full ? name : `${name} ${clocks}${rest}`);
    }
    parts.push(`${total}${full ? "+" : ""} ${ended} today: ${words.join(!full && manyTimes ? "; " : ", ")}`);
  }
  if (history.full_at !== null) {
    const words = fullWords(history.full_at, today, today, times);
    if (!parts.length) return `${words[0].toUpperCase()}${words.slice(1)}, so today's refusals may be missing`;
    parts.push(words);
  }
  return parts.length ? parts.join(" · ") : null;
}

/** History in the Turn off block, including refusals taken by an open record. */
export function pieceRefusals(history: TodayHistory | null | undefined, piece: string, times: Times): string | null {
  const { count, newest } = tally(history?.counts.filter((row) => row.piece === piece) ?? [], "refused");
  if (!count) return null;
  if (history?.full_at != null) return `it refused at least ${count} today`;
  const at = times.clock(newest[0]);
  return count === 1 ? `it refused one today, at ${at}` : `it refused ${count} today, last at ${at}`; // noqa: MX7 -- the clock above uses times
}

/** Today's breaks of a piece without a module. */
export function pieceBreaks(history: TodayHistory | null | undefined, piece: string, times: Times): string | null {
  const { count, newest } = tally(history?.counts.filter((row) => row.piece === piece) ?? [], "broke");
  if (!count) return null;
  if (history?.full_at != null) return `it broke at least ${count} times today`;
  if (count > newest.length) return `it broke ${count} times today, last at ${times.clock(newest[0])}`;
  return `it broke at ${joinAnd([...newest].reverse().map((at) => times.clock(at)))}`; // noqa: MX7 -- each clock uses times
}

export interface HistoryLine {
  at: number;
  time: string;
  what: string;
  first: string | null;
}

export function historyLine(entry: HistoryEntry, full: boolean, names: Map<string, string>, times: Times): HistoryLine {
  const name = names.get(entry.piece) ?? pieceName(entry.piece);
  const act = refuseWord(entry.event);
  const article = /^[aeiou]/i.test(act) ? "an" : "a";
  const head = entry.ended === "broke" ? `${name} broke` : entry.committer === null
    ? `${name} refused ${article} ${act}` : `${name} refused the auto-commit ${entry.committer}`;
  const clock = times.clock(entry.at);
  const repeated = counted(entry.count, "time");
  const rest = full ? `, at least ${repeated}` : entry.count > 1 ? `, ${repeated}, last at ${clock}` : ""; // noqa: MX7 -- clock uses times
  const first = entry.ended === "broke" ? entry.error
    : entry.line ?? ([entry.file, entry.reason].filter(Boolean).join(" · ") || null);
  return { at: entry.at, time: entry.count > 1 ? "" : clock, what: head + rest, first };
}
