// A round's time: its bar and what the bar's time went to, each build's own bar with its
// stretches, and how long a build usually takes. The board serves every fact (each
// build's stretches, the round's spans, an ended round's ends and the usual parts);
// nothing here reads a log or works out a usual time. Everything is pure, so it is
// tested without a browser.

import type { Board, Stretch, UsualParts, UsualPartsBoard } from "./feed.ts";
import { epoch, type Lengths } from "./model.ts";
import { stepWords, STILL_READING, THE_DESIGN } from "./now-model.ts";
import { buildDone, buildName, designSettled } from "./path-model.ts";
import { splitRound, type Round } from "./row-model.ts";

export const SHOW_EACH = "Show each build's time";
export const HIDE_EACH = "Hide each build's time";
export const USUAL_ASK = "How long does a build usually take?";
export const USUAL_HIDE = "Hide how long a build usually takes";
export const USUAL_LABEL = "How long a build usually takes";
export const TOO_FEW = "Too few builds have finished to say.";
export const NOT_KNOWN = "not known yet";
export const NO_BUILD = "no build was running";
export const YOUR_ANSWER = "waiting for your answer";
export const NOTHING_HAPPENED = "nothing has happened";
export const NOT_RECORDED_NOTE = "Its steps weren't recorded";

/** The server's name for a build's first stretch when no builder's claim ended it. */
const NOT_RECORDED = "not recorded";
/** The part of a stuck build's time since its last record. */
const QUIET = "quiet";

// --- the round's bar -----------------------------------------------------------------------

/** What a part of a round's time went to: its design, a build, a stage that is a round
 * of its own, or a stretch in which none of those was going on, named `ask` while a
 * question or decision that holds builds up was open and `idle` otherwise. */
export type ThingKind = "design" | "build" | "round" | "ask" | "idle";

/** One thing of a round's bar, its ends in epoch seconds. `stage` is the build's. */
export interface Thing {
  kind: ThingKind;
  key: string;
  name: string;
  stage: string | null;
  from: number;
  to: number;
}

/** A part of the bar and the one thing that holds it. */
export interface Tile {
  from: number;
  to: number;
  thing: Thing;
}

/** A round's bar: its ends, whether its work is done (so it ends at the last landing
 * and not now), its things in the order they began, the bar cut so every moment is in
 * exactly one of them, and the longest one. */
export interface RoundBar {
  from: number;
  to: number;
  done: boolean;
  things: Thing[];
  tiles: Tile[];
  longest: Thing | null;
}

const RANK: Record<ThingKind, number> = { design: 0, build: 1, round: 1, ask: 2, idle: 2 };
const going = (one: Thing): boolean => RANK[one.kind] < 2;
const length = (one: { from: number; to: number }): number => one.to - one.from;

/** The earliest first; of equals the design, then a build by its key, then a wait. */
function byStart(a: Thing, b: Thing): number {
  return a.from - b.from || RANK[a.kind] - RANK[b.kind] || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0);
}

/** The longest; of equals, the earliest. */
function longestOf<T extends { from: number; to: number }>(found: readonly T[]): T | null {
  let best: T | null = null;
  for (const one of found) if (length(one) > 0 && (best === null || length(one) > length(best))) best = one;
  return best;
}

interface Extent { from: number; to: number | null }

/** A build's time: from its first stretch to its end, null while it goes on. */
function buildExtent(times: readonly Stretch[] | undefined): Extent | null {
  const ends = (times ?? []).map((one) => ({ from: epoch(one.from_at), to: epoch(one.to_at), open: one.to_at === null }))
    .filter((one): one is { from: number; to: number | null; open: boolean } => one.from !== null);
  if (ends.length === 0) return null;
  const open = ends.some((one) => one.open || one.to === null);
  return { from: Math.min(...ends.map((one) => one.from)),
           to: open ? null : Math.max(...ends.map((one) => one.to!)) };
}

/** A round of its own as a stage: an ended one by the ends the board keeps, an open one
 * by its own bar, which ends once its work is done. Each round is followed once. */
function childExtent(name: string, board: Board, now: number | null, seen: ReadonlySet<string>): Extent | null {
  const closed = board.closed.find((one) => one.name === name);
  if (closed) {
    const from = epoch(closed.from_at);
    const to = epoch(closed.to_at);
    return from === null || to === null ? null : { from, to };
  }
  if (seen.has(name)) return null;
  const child = board.rounds.find((one) => one.name === name);
  if (!child) return null;
  const bar = barOf(child as Round, board, now, seen);
  return bar ? { from: bar.from, to: bar.done ? bar.to : null } : null;
}

/** The merged times in which an ask that holds builds up was open, within `[from, to]`. */
function askTimes(round: Round, from: number, to: number): [number, number][] {
  const open = (round.spans ?? []).filter((one) => one.part !== "design" && (one.blocks ?? []).length > 0)
    .map((one): [number, number] => [Math.max(epoch(one.from_at) ?? to, from), Math.min(epoch(one.to_at) ?? to, to)])
    .filter(([start, end]) => end > start).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const merged: [number, number][] = [];
  for (const [start, end] of open) {
    const last = merged.at(-1);
    if (last && start <= last[1]) last[1] = Math.max(last[1], end);
    else merged.push([start, end]);
  }
  return merged;
}

function barOf(round: Round, board: Board, now: number | null, seen: ReadonlySet<string>): RoundBar | null {
  const { builds, design } = splitRound(round, board.columns);
  const next = new Set([...seen, round.name]);
  const found: (Omit<Thing, "to"> & { to: number | null })[] = [];
  if (design.has("design")) {
    const span = (round.spans ?? []).find((one) => one.part === "design");
    const from = epoch(span?.from_at);
    if (span && from !== null) {
      found.push({ kind: "design", key: "design", name: THE_DESIGN, stage: null, from, to: epoch(span.to_at) });
    }
  }
  for (const build of builds) {
    const child = build.line.round;
    const extent = child ? childExtent(child, board, now, next) : buildExtent(build.line.times);
    if (extent) {
      found.push({ kind: child ? "round" : "build", key: `build:${build.id}`, name: buildName(build),
                   stage: build.id, ...extent });
    }
  }
  const done = builds.length > 0 && designSettled(round, board)
    && builds.every((build) => buildDone(build, board, next));
  const ended = found.map((one) => one.to).filter((one): one is number => one !== null);
  const to = done ? (ended.length ? Math.max(...ended) : null) : now;
  const starts = [epoch(round.opened_at), ...found.map((one) => one.from)].filter((one): one is number => one !== null);
  if (to === null || starts.length === 0) return null;
  const from = Math.min(...starts, to);
  const things: Thing[] = found.map((one) => {
    const start = Math.min(Math.max(one.from, from), to);
    return { ...one, from: start, to: Math.max(start, Math.min(one.to ?? to, to)) };
  });

  // What is left when the design and every build are taken out, cut where an ask opens
  // or closes.
  const asks = askTimes(round, from, to);
  const waits: Thing[] = [];
  const gap = (start: number, end: number): void => {
    let at = start;
    const add = (kind: "ask" | "idle", until: number): void => {
      if (until > at) waits.push({ kind, key: `${kind}:${at}`, name: kind === "ask" ? YOUR_ANSWER : NO_BUILD, stage: null, from: at, to: until });
      at = Math.max(at, until);
    };
    for (const [opened, closed] of asks) {
      if (closed <= at || opened >= end) continue;
      add("idle", Math.min(opened, end));
      add("ask", Math.min(closed, end));
    }
    add("idle", end);
  };
  let covered = from;
  for (const one of [...things].sort(byStart)) {
    if (one.from > covered) gap(covered, one.from);
    covered = Math.max(covered, one.to);
  }
  if (to > covered) gap(covered, to);

  const all = [...things, ...waits].sort(byStart);
  // Every moment goes to one thing: a wait where nothing is going on, else the thing
  // going on that began first.
  const cuts = [...new Set(all.flatMap((one) => [one.from, one.to]))].sort((a, b) => a - b);
  const tiles: Tile[] = [];
  for (let at = 0; at + 1 < cuts.length; at += 1) {
    const holder = all.find((one) => one.from <= cuts[at] && one.to >= cuts[at + 1]);
    if (!holder) continue;
    const last = tiles.at(-1);
    if (last && last.thing === holder && last.to === cuts[at]) last.to = cuts[at + 1];
    else tiles.push({ from: cuts[at], to: cuts[at + 1], thing: holder });
  }
  return { from, to, done, things: all, tiles, longest: longestOf(all) };
}

/** The bar of `round` at the time `now` (epoch seconds), or null where the board gives
 * it no start, or no end: a round with work left before the first time is read, and a
 * finished one none of whose builds has its end on the board. */
export function roundBar(round: Round, board: Board, now: number | null): RoundBar | null {
  return barOf(round, board, now, new Set());
}

/** The longest thing in words: `launch-box, 1d 13h`, `no build was running for 2d`. */
export function longestWords(thing: Thing, lengths: Lengths): string {
  const took = lengths.duration(length(thing));
  return going(thing) ? `${thing.name}, ${took}` : `${thing.name} for ${took}`;
}

/** What a bar says: how long the round has taken, its longest thing, and both in one
 * sentence for a screen reader. */
export function barWords(bar: RoundBar, lengths: Lengths): { took: string; longest: string | null; read: string } {
  const whole = lengths.duration(length(bar));
  const ago = lengths.now === null ? "" : lengths.duration(Math.max(0, lengths.now - bar.to));
  const took = bar.done ? `Took ${whole}${ago ? `, done ${ago} ago` : ""}` : `Has taken ${whole} so far`;
  const longest = bar.longest ? longestWords(bar.longest, lengths) : null;
  return { took, longest, read: `${whole}.${longest ? ` Longest: ${longest}.` : ""}` };
}

// --- each build's time ---------------------------------------------------------------------

/** One stretch of a build's bar, its ends in epoch seconds: its part as served, or
 * `quiet` for a stuck build's time since its last record, and the page's words for it. */
export interface Piece {
  part: string;
  words: string;
  from: number;
  to: number;
}

/** The bar of the design, a build or a stage that is a round of its own: its name, its
 * ends, its stretches (none for a design and a round), the longest of them unless that
 * is one nobody recorded, and what the bar says instead of a longest stretch. */
export interface BuildBar {
  key: string;
  name: string;
  stage: string | null;
  from: number;
  to: number;
  pieces: Piece[];
  longest: Piece | null;
  note: string | null;
  /** Its length against the longest bar's, 0 to 1, so all are on one scale. */
  share: number;
}

/** What the page calls a stretch: a step's words, or the server's own for what is known. */
export function partWords(part: string): string {
  return part === QUIET ? NOTHING_HAPPENED : stepWords({ stage: "", step: part, failed: null });
}

/** A build's stretches within its bar, neighbours of one part joined, and a stuck
 * build's time since its last record apart. */
function piecesOf(times: readonly Stretch[] | undefined, thing: Thing, quietFrom: number | null): Piece[] {
  const pieces: Piece[] = [];
  for (const one of times ?? []) {
    const start = epoch(one.from_at);
    if (start === null) continue;
    const from = Math.min(Math.max(start, thing.from), thing.to);
    const to = Math.max(from, Math.min(epoch(one.to_at) ?? thing.to, thing.to));
    const last = pieces.at(-1);
    if (last && last.part === one.part && last.to >= from) last.to = Math.max(last.to, to);
    else pieces.push({ part: one.part, words: partWords(one.part), from, to });
  }
  const last = pieces.at(-1);
  if (last && quietFrom !== null) {
    const cut = Math.min(Math.max(quietFrom, last.from), last.to);
    if (cut < last.to) {
      pieces.push({ part: QUIET, words: NOTHING_HAPPENED, from: cut, to: last.to });
      last.to = cut;
    }
  }
  return pieces;
}

/** A bar for the design and each started build of `round`, the longest first, all on
 * one scale; empty where the round has no bar. */
export function buildBars(round: Round, board: Board, now: number | null): BuildBar[] {
  const bar = roundBar(round, board, now);
  if (!bar) return [];
  const lines = new Map(splitRound(round, board.columns).builds.map((build) => [build.id, build.line]));
  const bars = bar.things.filter(going).map((thing): BuildBar => {
    const line = thing.kind === "build" && thing.stage ? lines.get(thing.stage) : undefined;
    const doing = (board.doing ?? []).find((one) => one.round === round.name && one.stage === thing.stage);
    const open = line?.times?.at(-1)?.to_at === null;
    const quietFrom = line && open && doing?.place === "stuck" ? epoch(doing.last_at) : null;
    const pieces = line ? piecesOf(line.times, thing, quietFrom) : [];
    const longest = longestOf(pieces);
    const unrecorded = longest?.part === NOT_RECORDED;
    return { key: thing.key, name: thing.name, stage: thing.stage, from: thing.from, to: thing.to, pieces,
             longest: unrecorded ? null : longest, note: unrecorded ? NOT_RECORDED_NOTE : null, share: 0 };
  }).sort((a, b) => length(b) - length(a) || a.from - b.from || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
  const most = bars.length ? length(bars[0]) : 0;
  for (const one of bars) one.share = most > 0 ? length(one) / most : 0;
  return bars;
}

/** What a build's bar says: its length, its longest stretch, and both for a screen reader. */
export function buildWords(one: BuildBar, lengths: Lengths): { took: string; longest: string | null; read: string } {
  const took = lengths.duration(length(one));
  const longest = one.longest ? `${one.longest.words}, ${lengths.duration(length(one.longest))}` : null;
  const tail = longest ? ` Longest: ${longest}.` : one.note ? ` ${one.note}.` : "";
  return { took, longest, read: `${one.name}: ${took}.${tail}` };
}

// --- how long a build usually takes ------------------------------------------------------

const PART_LABELS: Record<string, string> = { fixing: "Being fixed" };

/** A part of a build in the box: its label, its usual time in words, its share of the
 * slowest part's, and whether it is the slowest. */
export interface UsualRow {
  part: string;
  label: string;
  value: string;
  known: boolean;
  share: number;
  slowest: boolean;
}

/** The box: `reading` while the board is still being read, `few` while too few builds
 * have landed, else `known`; its sentence, its rows (none unless `known`) and where the
 * values come from. */
export interface UsualBox {
  state: "reading" | "few" | "known";
  lead: string;
  rows: UsualRow[];
  from: string;
}

function partLabel(part: string): string {
  const words = PART_LABELS[part] ?? partWords(part);
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** The usual times of the projects the picker shows: one project's, or all together.
 * The server gives each value as the middle one of its newest landed builds and null
 * below the number a value needs; nothing is worked out here but the slowest part. */
export function usualBox(served: UsualPartsBoard | null | undefined, project: string | null, lengths: Lengths,
                         { reading = false } = {}): UsualBox {
  if (!served) return { state: reading ? "reading" : "few", lead: reading ? STILL_READING : TOO_FEW, rows: [], from: "" };
  const entry: UsualParts | undefined = project === null ? served.all : served.by_project[project];
  if (!entry || entry.builds < entry.needed || entry.took_s === null) {
    return { state: "few", lead: TOO_FEW, rows: [], from: "" };
  }
  const known = entry.parts.filter((one) => one.s !== null);
  const most = Math.max(0, ...known.map((one) => one.s!));
  const slowest = known.find((one) => one.s === most) ?? null;
  const rows = entry.parts.map((one): UsualRow => {
    const took = one.s === null ? NOT_KNOWN : lengths.duration(one.s);
    return {
      part: one.part,
      label: partLabel(one.part),
      value: one.s !== null && one.part === "fixing" ? `${took}, when it is sent back (${one.builds} of ${entry.builds})` : took,
      known: one.s !== null,
      share: one.s !== null && most > 0 ? one.s / most : 0,
      slowest: one === slowest,
    };
  });
  const lead = `A build usually takes about ${lengths.duration(entry.took_s)}.`
    + (slowest ? ` The slowest part is ${partLabel(slowest.part).toLowerCase()}.` : "");
  const builds = entry.builds === 1 ? "build" : `${entry.builds} builds`;
  return { state: "known", lead, rows,
           from: `From the newest ${builds} that landed. Each time is the middle one: half took less and half took more, `
             + "so the parts don't add up to the whole." };
}

// --- addresses ---------------------------------------------------------------------------

/** What an address of the page's time parts names: `usual`, the box of usual times
 * open, `usual/<project>`, the same with the project picker on that project, and
 * `times/<project>/<slug>`, that round open with each build's time shown. Null for any
 * other address. */
export type TimeAddress = { kind: "usual"; project: string | null } | { kind: "times"; round: string };

export function timeAddress(route: string): TimeAddress | null {
  const parts = route.replace(/^\/+|\/+$/g, "").split("/");
  let words: string[];
  try {
    words = parts.map((one) => decodeURIComponent(one));
  } catch {
    return null;
  }
  if (words[0] === "usual" && (words.length === 1 || (words.length === 2 && words[1]))) {
    return { kind: "usual", project: words[1] ?? null };
  }
  if (words.length === 3 && words[0] === "times" && words[1] && words[2] && words[2] !== "-") {
    return { kind: "times", round: `${words[1]}/${words[2]}` };
  }
  return null;
}
