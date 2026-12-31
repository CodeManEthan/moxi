// Right now, the three lists at the top of the Rounds page: what waits on the operator,
// what is stuck and what is running, then the builds waiting their turn. Where a build
// stands is the server's answer (`doing`); nothing here works it out again. Everything
// here is pure, so it is tested without a browser.

import type { Board, Doing, Entry, Job, Switch } from "./feed.ts";
import { ageWord, count, type Lengths, openCount, slugOf } from "./model.ts";
import { type Line, type Round, splitRound, waitWords } from "./row-model.ts";

/** How many asks and stuck builds show before `Show all N`. */
export const SHOWN = 5;
/** With more running builds than this, the running list stands under the other two,
 * over the whole width, in columns. */
export const RUNNING_WIDE = 12;

export const SUBTITLE = "A round is one piece of work: first a design, then the builds that make it.";
export const ASKS_HEAD = "waiting on you";
export const STUCK_HEAD = "stuck";
export const RUNNING_HEAD = "running";
export const RUNNING_MEANS = "Something was recorded for these in the last 12 hours, or they are in the queue to be merged.";
export const STILL_READING = "still reading";
export const NO_ASKS = "Nothing waits on you.";
export const NO_STUCK = "Nothing is stuck.";
export const NO_RUNNING = "Nothing is running.";
export const NOBODY_ON_IT = "nobody is on it now";
export const ALSO_JOB = "You also have a job for it.";
export const THE_DESIGN = "the design";

/** What the page says of each step a build or a design is in. */
const STEP_WORDS: Record<string, string> = {
  "to-build": "waiting for a builder",
  building: "being built",
  "to-check": "waiting for its check",
  checking: "being checked",
  "to-fix": "to be fixed",
  fixing: "being fixed",
  merging: "waiting to be merged",
};

/** The served step and any failure that sent the work back. */
export function stepWords(doing: Pick<Doing, "stage" | "step" | "failed">): string {
  if (doing.stage === null && doing.step === "building") return "being written";
  const step = STEP_WORDS[doing.step] ?? doing.step;
  if (doing.failed === "check") return `${step}, check failed`;
  if (doing.failed === "merge") return `${step}, sent back from the merge queue`;
  return step;
}

const lineOf = (board: Board, round: string, stage: string): Line | null =>
  (board.rounds.find((one) => one.name === round)?.lines as Line[] | undefined)
    ?.find((line) => line.stage === stage) ?? null;

/** A build's name, its branch where the board knows it, else its stage; a design's is
 * `the design`. */
export function buildName(board: Board, round: string, stage: string | null): string {
  if (stage === null) return THE_DESIGN;
  return lineOf(board, round, stage)?.branch || stage;
}

// --- waiting on you ------------------------------------------------------------------------

export type AskKind = "question" | "decision" | "wait" | "switch";

/** One ask of the operator's, with the builds it stops by name. */
export interface Ask {
  kind: AskKind;
  /** The round (`<project>/<slug>`) or project that holds it. */
  holder: string;
  id: string;
  text: string;
  at: string | null;
  /** The names of the builds it stops; `every build` for a question that holds a whole
   * round whose design isn't finished. */
  holds: string[];
}

/** The rank of each kind of ask in the list: questions that hold a build, decisions,
 * other questions, jobs, switches. */
const RANK = { held: 0, decision: 1, question: 2, wait: 3, switch: 4 } as const;

const at = (iso: string | null | undefined): number => {
  const ms = iso ? Date.parse(iso) : NaN;
  return Number.isFinite(ms) ? ms : Infinity;
};

/** The builds a question stops: those whose commission waits name it, the started
 * ones whose `held_by` names it, or every build of a round whose design isn't finished
 * when it holds them all. */
function heldBuilds(board: Board, entry: Entry): string[] {
  const round = board.rounds.find((one) => one.name === entry.holder);
  const names: string[] = [];
  for (const line of (round?.lines ?? []) as Line[]) {
    if (line.stage && (line.waits ?? []).some((wait) => wait.kind === "question" && wait.subject === entry.id)) {
      names.push(line.branch || line.stage);
    }
  }
  for (const one of board.doing ?? []) {
    if (one.round === entry.holder && one.held_by.includes(entry.id)) {
      const name = buildName(board, one.round, one.stage);
      if (!names.includes(name)) names.push(name);
    }
  }
  const designOpen = (board.doing ?? []).some((one) => one.round === entry.holder && one.stage === null);
  if (names.length === 0 && entry.blocks_word === "all" && designOpen) names.push("every build");
  return names;
}

/** Every ask of the operator's, in the list's order: questions that hold a build, then
 * decisions, other questions, jobs and switches, oldest first within each. A decision
 * not put to the operator (`not_put`) is left out. */
export function asksOf(board: Board): Ask[] {
  const made: { ask: Ask; rank: number }[] = [];
  board.waiting.questions.forEach((one: Entry) => {
    const holds = heldBuilds(board, one);
    made.push({ ask: { kind: "question", holder: one.holder, id: one.id, text: one.text ?? one.id, at: one.at ?? null,
                       holds }, rank: holds.length ? RANK.held : RANK.question });
  });
  board.waiting.decisions.filter((one: Entry) => !one.not_put).forEach((one: Entry) => made.push({
    ask: { kind: "decision", holder: one.holder, id: one.id, text: one.text ?? one.id, at: one.at ?? null, holds: [] },
    rank: RANK.decision }));
  board.waiting.waits.forEach((one: Job) => made.push({
    ask: { kind: "wait", holder: one.round, id: one.id, text: one.text ?? one.id, at: one.at, holds: [] },
    rank: RANK.wait }));
  (board.waiting.switches ?? []).forEach((one: Switch) => made.push({
    ask: { kind: "switch", holder: one.round, id: one.id, text: switchWords(one), at: one.at, holds: [] },
    rank: RANK.switch }));
  return made.map((one, n) => ({ ...one, n }))
    .sort((a, b) => a.rank - b.rank || at(a.ask.at) - at(b.ask.at) || a.n - b.n)
    .map((one) => one.ask);
}

/** A switch's words: what it is, else its key, else its id. */
export function switchWords(one: Pick<Switch, "id" | "what" | "key">): string {
  return one.what || one.key || one.id;
}

/** What an ask stops, in words: `holds phone-layout`, `holds phone-layout and
 * page-frame`, `holds 4 builds`; empty when it stops none. */
export function holdsLine(holds: readonly string[]): string {
  if (holds.length === 0) return "";
  if (holds.length > 2) return `holds ${count(holds.length, "build")}`;
  return `holds ${holds.join(" and ")}`;
}

/** The button an ask has on the desk. */
export function askButton(kind: AskKind): string {
  return kind === "question" ? "Answer" : kind === "decision" ? "Decide" : "Open";
}

/** Where an ask is from, as the card says it: the round's slug, or the project. */
export function holderWords(holder: string): string {
  return slugOf(holder);
}

// --- stuck and running ---------------------------------------------------------------------

/** The stuck builds and designs, the longest silence first. */
export function stuckOf(doing: readonly Doing[]): Doing[] {
  return doing.map((one, n) => ({ one, n })).filter(({ one }) => one.place === "stuck")
    .sort((a, b) => at(a.one.last_at) - at(b.one.last_at) || a.n - b.n).map(({ one }) => one);
}

/** The running builds and designs, in the order served: by commission, oldest first. */
export function runningOf(doing: readonly Doing[]): Doing[] {
  return doing.filter((one) => one.place === "running");
}

/** A stuck build's sentence: `Its check failed 13h ago`, `It was sent back from the merge
 * queue 13h ago`, else `Nothing has happened for 5d`, from `failed` and `last_at`. */
export function stuckSentence(one: Pick<Doing, "failed" | "last_at">, lengths: Lengths): string {
  const age = ageWord(one.last_at, lengths);
  if (one.failed === "check") return age ? `Its check failed ${age} ago` : "Its check failed";
  if (one.failed === "merge") {
    return age ? `It was sent back from the merge queue ${age} ago` : "It was sent back from the merge queue";
  }
  return age ? `Nothing has happened for ${age}` : "Nothing has happened for 12 hours";
}

/** Whether an open job of the operator's names the build without stopping it. */
export function alsoJob(board: Board, one: Pick<Doing, "round" | "stage">): boolean {
  return one.stage !== null && board.waiting.waits.some((job) => job.round === one.round && job.stage === one.stage);
}

/** The three lists' numbers, as their headings show them: what waits on the operator,
 * what is stuck and what is running. A list still being read is `null`: the asks while a
 * partial board has none yet, the other two until the server has said where each build
 * stands. */
export interface NowCounts {
  asks: number | null;
  stuck: number | null;
  running: number | null;
}

export function nowCounts(board: Board, reading: boolean): NowCounts {
  const asks = asksOf(board).length;
  return {
    asks: asks === 0 && reading ? null : asks,
    stuck: board.doing === null ? null : stuckOf(board.doing).length,
    running: board.doing === null ? null : runningOf(board.doing).length,
  };
}

export const OPEN_WORDS = "open";

/** One number of the summary line and the words after it. */
export interface SummaryPart {
  n: string;
  words: string;
}

/** The summary line under the page's title, for the board as narrowed to the picked
 * project: `75 open · 5 waiting on you · 2 stuck · 12 running`. The open rounds count
 * those that can't be read too and are left out while the board is still being read;
 * each of the other three is its list's heading's number, left out while that list
 * says `still reading`. */
export function summaryParts(board: Board, reading: boolean): SummaryPart[] {
  const counts = nowCounts(board, reading);
  const parts: SummaryPart[] = reading ? [] : [{ n: openCount(board), words: OPEN_WORDS }];
  const lists: [number | null, string][] = [[counts.asks, ASKS_HEAD], [counts.stuck, STUCK_HEAD],
                                            [counts.running, RUNNING_HEAD]];
  for (const [n, words] of lists) if (n !== null) parts.push({ n: String(n), words });
  return parts;
}

/** A list's heading: its number, or `still reading` where the number isn't known yet. */
export function headCount(items: readonly unknown[] | null): string {
  return items === null ? "" : String(items.length);
}

// --- waiting their turn --------------------------------------------------------------------

/** A build of an open round that hasn't started, or a parked one, with why it waits. */
export interface Turn {
  round: string;
  name: string;
  why: string;
}

/** Why a build that hasn't started waits, from its commission's waits. */
export function turnWhy(line: Line, round: Round): string {
  const waits = line.waits ?? [];
  if (waits.length === 0) return "next";
  if (waits.some((one) => one.kind === "question")) return "waits on your answer";
  const nameOf = (stage: string) => round.lines.find((one) => one.stage === stage)?.branch || stage;
  const gate = waits.find((one) => one.kind === "repo" || one.kind === "need-gone");
  if (gate?.kind === "repo") {
    if (!gate.subject || !line.repo) return gate.reason;
    const words = waitWords({ ...gate, subject: nameOf(gate.subject) }, line, round);
    return `${words}. Move to a flow that verifies the design.`;
  }
  if (gate?.kind === "need-gone") {
    if (!gate.subject) return gate.reason;
    return `${waitWords(gate, line, round)}. Remove this need.`;
  }
  const after = waits.find((one) => one.kind === "after" && one.subject);
  if (after?.subject) return `after ${nameOf(after.subject)}`;
  if (waits.some((one) => one.kind === "need")) return "waits for another round";
  if (waits.some((one) => ["frozen", "moved", "verified", "trace"].includes(one.kind ?? ""))) return "waits for its design";
  return waits[0].reason;
}

/** The builds waiting their turn and the parked ones. Waiting: the builds of open rounds
 * that haven't started, less the parked ones; a stage that is a round of its own counts
 * as one until that round has builds of its own. Parked: those, then the started builds
 * and designs the server stands as parked. */
export function turnsOf(board: Board): { waiting: Turn[]; parked: Turn[] } {
  const waiting: Turn[] = [];
  const parked: Turn[] = [];
  const open = new Map(board.rounds.map((one) => [one.name, one as Round]));
  const closed = new Set(board.closed.map((one) => one.name));
  for (const round of open.values()) {
    const held = new Set((round.on_hold ?? []).map((one) => one.stage));
    for (const build of splitRound(round, board.columns).builds) {
      if (!["next", "held", "waits", "child"].includes(build.status)) continue;
      const child = build.line.round;
      if (child && (closed.has(child) || open.get(child)?.lines.some((line) => line.stage))) continue;
      const name = build.line.branch || build.id;
      if (held.has(build.id)) parked.push({ round: round.name, name, why: "parked" });
      else waiting.push({ round: round.name, name, why: child ? `a round of its own, ${child}` : turnWhy(build.line, round) });
    }
  }
  for (const one of board.doing ?? []) {
    if (one.place !== "parked") continue;
    const name = one.stage === null ? `the design of ${slugOf(one.round)}` : buildName(board, one.round, one.stage);
    parked.push({ round: one.round, name, why: "parked" });
  }
  return { waiting, parked };
}

/** The sentence under the lists: `6 more are waiting their turn.` and `2 are parked.`,
 * each left out when there are none. */
export function turnWords(turns: { waiting: readonly Turn[]; parked: readonly Turn[] }): { waiting: string; parked: string } {
  const n = turns.waiting.length;
  const p = turns.parked.length;
  return {
    waiting: n === 0 ? "" : `${n} more ${n === 1 ? "is" : "are"} waiting ${n === 1 ? "its" : "their"} turn.`,
    parked: p === 0 ? "" : `${p} ${p === 1 ? "is" : "are"} parked.`,
  };
}
