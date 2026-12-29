// Split the board's round into its own steps, builds and close, with the status and
// commission waits of each build.

import type { Cell, Column, Line as FeedLine, Round as FeedRound } from "./feed.ts";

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
