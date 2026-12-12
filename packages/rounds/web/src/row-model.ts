// The row's reading of a round, the same however its fan-out is drawn: the round split
// into its design, its builds and its close; one status per build with its words; where
// each build came from; which builds started together; the versions that handed builds
// off; and the header's summary in words. Everything here is read from what the board
// serves; nothing parses rounds' words.

import type { Cell, Column, Line as FeedLine, Round as FeedRound } from "./feed.ts";
import { ageWord, type Lengths } from "./model.ts";

/** A wait of a stage's commission, as `moxi rounds next` gives it: where it comes from
 * (`kind`: `repo`, `frozen`, `moved`, `verified`, `question`, `after`, `need`,
 * `need-gone` or `trace`; null, or one the row doesn't know, for any other), what it
 * waits on (`subject`: a stage, question, need or ruling id), and rounds' own words. */
export interface CommissionWait {
  kind: string | null;
  subject: string | null;
  reason: string;
  fix: string | null;
}

/** A build of another round a stage needs, and how that round's log reads it:
 * `finished`, `waiting` or `gone`. */
export interface Need {
  need: string;
  state: string;
}

/** A line as the board serves it with its stage's facts: its repo, the child round it
 * stands for, the stages it waits for, the builds of other rounds it needs, and what
 * its commission waits for (empty once it has a build). Each is left out by an older
 * board. */
export interface Line extends FeedLine {
  repo?: string | null;
  round?: string | null;
  after?: string[];
  needs?: Need[];
  waits?: CommissionWait[];
}

/** A round as the board serves it with when it opened and its frozen versions, oldest
 * first. Each is left out by an older board. */
export interface Round extends Omit<FeedRound, "lines"> {
  lines: Line[];
  opened_at?: string | null;
  versions?: { n: number; at: string | null }[];
}

/** The seven statuses a build on the board has exactly one of, in the order a build
 * takes the first that fits. */
export const LANDED = "landed";
export const FAILED = "failed";
export const IN_FLIGHT = "in flight";
export const CHILD = "child";
export const NEXT = "next";
export const HELD = "held";
export const WAITS = "waits";
export const STATUSES = [LANDED, FAILED, IN_FLIGHT, CHILD, NEXT, HELD, WAITS] as const;
export type Status = (typeof STATUSES)[number];

/** The wait kinds that only the operator lifts, so a build with one is held. */
const HOLDING = new Set(["question", "need-gone"]);

/** Builds commissioned within this long of the one before them started together. */
export const TOGETHER_MS = 20 * 60 * 1000;

export interface Here { column: string; cell: Cell }

export interface Build {
  id: string;
  line: Line;
  /** The build's stage cells, by column id; a column the build has no step in is left
   * out. */
  cells: Map<string, Cell>;
  status: Status;
  /** The status in words, then every wait, the ones that set the status first. */
  words: string[];
  /** The step the build is on, where its line marks one. */
  here: Here | null;
  /** The failed step, named even where the here mark sits elsewhere. */
  failed: string | null;
  /** When it was commissioned: its commission cell's `done_at`. */
  started: string | null;
}

export interface Split {
  /** The round's own cells (design, verify-design, docket), by column id. */
  design: Map<string, Cell>;
  builds: Build[];
  /** The end cells (ratify, retro, close), by column id. */
  close: Map<string, Cell>;
}

const stageNumber = (id: string): number => Number(id.replace(/^B/, "")) || 0;

function cellsOf(line: Line, columns: readonly Column[], part: string): Map<string, Cell> {
  const found = new Map<string, Cell>();
  columns.forEach((column, i) => {
    const cell = line.cells[i];
    if (column.part === part && cell) found.set(column.id, cell);
  });
  return found;
}

/** A need, `<project>/<slug>:B<n>`, as words: `<project>/<slug> B<n>`. */
export function needName(need: string): string {
  return need.replace(/:(B\d+)$/, " $1");
}

/** The verdict word of a round's standing as the board serves it (`fold-first@v4`, or
 * `none` before any verdict): `fold-first`, or null when there is no verdict. */
export function standingWord(standing: string | null | undefined): string | null {
  const word = (standing ?? "").replace(/@v\d+$/, "");
  return word && word !== "none" ? word : null;
}

/** One wait of a build's commission in the row's words, by its kind; a kind the row
 * doesn't know, or one that lacks what its words name, in rounds' own words. */
export function waitWords(wait: CommissionWait, line: Line, round: Round): string {
  const about = wait.subject;
  switch (wait.kind) {
    case "question": return about ? `held by ${about}` : wait.reason;
    case "need-gone": return about ? `needs ${needName(about)}, which will not finish` : wait.reason;
    case "after": return about ? `waits on ${about} to land` : wait.reason;
    case "need": return about ? `waits on ${needName(about)}` : wait.reason;
    case "frozen": return "waits on the design: no version frozen";
    case "moved": return "waits on the design: changed since it was frozen";
    case "verified": {
      const word = standingWord(round.standing);
      return word ? `waits on the design: not verified, ${word}` : "waits on the design: not verified";
    }
    case "trace": return about ? `waits on the design: no row for ${about}` : wait.reason;
    case "repo":
      return about && line.repo ? `waits on ${about}, this flow's one build in ${line.repo}` : wait.reason;
    default: return wait.reason;
  }
}

/** Each need of the build's stage in words, with how it reads. */
export function needWords(line: Line): string[] {
  return (line.needs ?? []).map((one) => {
    const name = needName(one.need);
    if (one.state === "finished") return `needed ${name}, landed`;
    if (one.state === "gone") return `needs ${name}, which will not finish`;
    return `needs ${name}`;
  });
}

function statusOf(line: Line, cells: Map<string, Cell>): Status {
  if (cells.get("finish")?.state === "done") return LANDED;
  if (cells.get("commission")?.state === "done") {
    return [...cells.values()].some((cell) => cell.state === "failed") ? FAILED : IN_FLIGHT;
  }
  if (line.round) return CHILD;
  const waits = line.waits ?? [];
  if (!waits.length) return NEXT;
  return waits.some((one) => one.kind && HOLDING.has(one.kind)) ? HELD : WAITS;
}

function buildOf(line: Line, columns: readonly Column[], round: Round): Build {
  const cells = cellsOf(line, columns, "stage");
  const status = statusOf(line, cells);
  const failed = [...cells.entries()].find(([, cell]) => cell.state === "failed")?.[0] ?? null;
  let here: Here | null = null;
  columns.forEach((column, i) => {
    const cell = line.cells[i];
    if (!here && column.part === "stage" && cell?.here) here = { column: column.id, cell };
  });
  const words: string[] = [];
  if (status === LANDED) words.push("landed");
  else if (status === FAILED) words.push(`${failed} failed`);
  else if (status === IN_FLIGHT) words.push("in flight");
  else if (status === CHILD) words.push(`built in ${line.round}`);
  else if (status === NEXT) words.push("next, ready to start");
  if (status !== LANDED && status !== FAILED && status !== IN_FLIGHT) {
    const waits = line.waits ?? [];
    const first = waits.filter((one) => one.kind && HOLDING.has(one.kind));
    const rest = waits.filter((one) => !(one.kind && HOLDING.has(one.kind)));
    words.push(...[...first, ...rest].map((one) => waitWords(one, line, round)));
  }
  return { id: line.stage!, line, cells, status, words, here, failed,
           started: cells.get("commission")?.done_at ?? null };
}

/** The round as three parts: the design (the round line's own cells), its builds (the
 * head stage from the round line, every build line and every folded stage line, by id)
 * and the close (the end cells). */
export function splitRound(round: Round, columns: readonly Column[]): Split {
  const first = round.lines.find((one) => one.kind === "round") ?? null;
  const builds = round.lines.filter((one) => one.stage)
    .map((one) => buildOf(one, columns, round))
    .sort((a, b) => stageNumber(a.id) - stageNumber(b.id));
  return {
    design: first ? cellsOf(first, columns, "round") : new Map(),
    builds,
    close: first ? cellsOf(first, columns, "end") : new Map(),
  };
}

/** Whether the build is active: failed or in flight, so its lane always shows. */
export function isActive(build: Build): boolean {
  return build.status === FAILED || build.status === IN_FLIGHT;
}

/** Whether the round has a design lane: its flow has a `design` step. */
export function hasDesignLane(split: Split): boolean {
  return split.design.has("design");
}

/** Where a build came from: a build of its `after`, a frozen version, or the round's
 * start. */
export type Branch =
  | { kind: "build"; id: string }
  | { kind: "version"; n: number }
  | { kind: "start"; at: string | null };

function versionAt(round: Round, at: string): number | null {
  const time = Date.parse(at);
  let found: number | null = null;
  for (const one of round.versions ?? []) {
    if (one.at && Date.parse(one.at) <= time) found = one.n;
  }
  return found;
}

/** The one thing a build is drawn coming from, the first that fits: of its `after`
 * builds not finished, the last listed that no other of them waits for, directly or
 * through others; else, all finished, the one whose finish landed last; else the
 * newest version frozen by its commission (the current one for a build not started);
 * else the round's start. */
export function branchPoint(build: Build, split: Split, round: Round): Branch {
  const byId = new Map(split.builds.map((one) => [one.id, one]));
  const after = (build.line.after ?? []).filter((id) => byId.has(id));
  const open = after.filter((id) => byId.get(id)!.status !== LANDED);
  if (open.length) {
    const reaches = (from: string, to: string, seen = new Set<string>()): boolean => {
      if (seen.has(from)) return false;
      seen.add(from);
      const next = byId.get(from)?.line.after ?? [];
      return next.includes(to) || next.some((id) => reaches(id, to, seen));
    };
    const kept = open.filter((id) => !open.some((other) => other !== id && reaches(other, id)));
    return { kind: "build", id: kept[kept.length - 1] };
  }
  if (after.length) {
    const landedAt = (id: string) => Date.parse(byId.get(id)!.cells.get("finish")?.done_at ?? "") || 0;
    const last = after.reduce((best, id) => (landedAt(id) >= landedAt(best) ? id : best));
    return { kind: "build", id: last };
  }
  const versions = round.versions ?? [];
  if (versions.length) {
    const n = build.started ? versionAt(round, build.started) : versions[versions.length - 1].n;
    if (n !== null) return { kind: "version", n };
  }
  return { kind: "start", at: round.opened_at ?? null };
}

/** The groups of builds that started together: in commission order, a build
 * commissioned within `TOGETHER_MS` of the one before it joins that one's group. Only
 * groups of two or more, each in commission order. */
export function startedTogether(split: Split): Build[][] {
  const started = split.builds.filter((one) => one.started && !Number.isNaN(Date.parse(one.started)))
    .sort((a, b) => Date.parse(a.started!) - Date.parse(b.started!));
  const groups: Build[][] = [];
  let previous: Build | null = null;
  for (const one of started) {
    if (previous && Date.parse(one.started!) - Date.parse(previous.started!) <= TOGETHER_MS) {
      groups[groups.length - 1].push(one);
    } else {
      groups.push([one]);
    }
    previous = one;
  }
  return groups.filter((group) => group.length > 1);
}

/** The versions that handed builds off, each with the builds it handed off by id: a
 * started build hands off from the version current at its commission. */
export function handOffs(split: Split, round: Round): Map<number, string[]> {
  const found = new Map<number, string[]>();
  for (const one of split.builds) {
    if (!one.started) continue;
    const n = versionAt(round, one.started);
    if (n === null) continue;
    found.set(n, [...(found.get(n) ?? []), one.id]);
  }
  return new Map([...found.entries()].sort((a, b) => a[0] - b[0]));
}

/** Each status's word in the header's summary, in the summary's order. */
export const SUMMARY_WORDS: readonly [Status, string][] = [
  [IN_FLIGHT, "building"], [FAILED, "failed"], [LANDED, "landed"], [NEXT, "next"],
  [WAITS, "waiting"], [HELD, "held"], [CHILD, "in child rounds"],
];

/** The header's formation summary, a part each: the design's version where one is
 * frozen, a count per status with builds, and how long the round has been open. */
export function summary(round: Round, split: Split, lengths: Lengths): string[] {
  const parts: string[] = [];
  if (round.version !== null) parts.push(`design v${round.version}`);
  for (const [status, word] of SUMMARY_WORDS) {
    const n = split.builds.filter((one) => one.status === status).length;
    if (n) parts.push(`${n} ${word}`);
  }
  const open = ageWord(round.opened_at, lengths);
  if (open) parts.push(`open ${open}`);
  return parts;
}
