// What rounds' Questions row on Home reports, worked out with no DOM so the Node tests can
// read it, from the board `/api/rounds` gives and the layout Home is in.
//
// The board's `counted` says what is counted, as the summary of what waits on the operator
// counts it: each open question and each decision put to the operator, by holder and id,
// and how many jobs and switches. Their words are looked up in `waiting.questions` and
// `waiting.decisions`. The report:
//
// - The line, as `parts`: `3 questions` (heavy), ` wait on you · ` and the rounds that hold
//   the open questions; with the figure `open questions`, the count. Both speak of
//   questions only.
// - One item per counted question, then one per counted decision, each keyed and linked
//   by its address on the Rounds page, its title the item's words on one line cut to an
//   `excerpt`, its words `waits for your answer` or `waits for your ruling`, its detail
//   the round that holds it, and its noun, `question` or `decision`, by which Home's right
//   side names what waits. `needs` 20 while there is an item.
// - `also`, what is held and not counted: `125 jobs and 66 switches also wait on the
//   Rounds page`, linked to the page.
//
// On the desk layout (`isDesk`: a present module declares a component with `home_as`
// `tools`) the row reports while it has a line, an item or an `also`; a board that could
// not be read (a failed read, a board in `state` `error`) gives the last good board's
// report with `unread`, or a report with only `unread` when there was none. On the rows
// layout it reports only while a question is open, with the line, `needs` 20 and the
// figure, and never `unread`: Home draws a line for every report there.
//
// A round is named by its slug alone while the open rounds and the holders are of one
// project, and as `<project>/<slug>` once they are of more than one. It says only the
// items' texts, round names and counts.

import type { Board, Entry } from "./feed.ts";
import { parseBoard } from "./feed.ts";
import type { ItemKind } from "./model.ts";
import { addressRoute, slugOf } from "./model.ts";

/** On Home's needs scale: something waits for the user. */
export const WAITS = 20;
/** The figure's label. */
export const FIGURE = "open questions";
/** How many rounds the line names; past it, the first two and how many more. */
export const NAMED = 3;
/** The longest an item's title runs before it is cut. */
export const EXCERPT_CHARS = 120;
/** A question's words, as its item says them. */
export const QUESTION_WORDS = "waits for your answer";
/** A decision's words, as its item says them. */
export const DECISION_WORDS = "waits for your ruling";
/** A question's item's noun. */
export const QUESTION_NOUN = { one: "question", many: "questions" } as const;
/** A decision's item's noun. */
export const DECISION_NOUN = { one: "decision", many: "decisions" } as const;
/** The Rounds page, where every item and `also` link. */
export const PAGE = "/m/rounds/";

export interface Part {
  text: string;
  heavy?: boolean;
}

/** The word for one and for many of an item, which Home's right side counts by. */
export interface Noun {
  one: string;
  many: string;
}

export interface Item {
  key: string;
  title: string;
  words: string;
  detail?: string;
  href?: string;
  noun?: Noun;
}

export interface Figure {
  label: string;
  value: number;
}

export interface Also {
  text: string;
  href: string;
}

/** The row's report, as the `detail` of a `moxi-home-row` event. */
export interface QuestionsReport {
  parts: Part[];
  needs?: number;
  items?: Item[];
  figures?: Figure[];
  also?: Also;
  unread?: true;
}

/** An item the summary counts, by its holder and id. */
export interface Counted {
  holder: string;
  id: string;
}

/** What the summary counts: the questions and decisions by address, the jobs and
 * switches by number. */
export interface Count {
  questions: Counted[];
  decisions: Counted[];
  jobs: number;
  switches: number;
}

/** The board as the row reads it: `parseBoard`'s, with what is counted. */
export interface CountedBoard extends Board {
  counted?: Count;
}

/** What the row knows of the layout and the read: whether Home is the desk layout,
 * whether the last read failed, the last board read in `state` `up`, and whether the
 * server is still reading its first board. */
export interface Seen {
  desk?: boolean;
  failed?: boolean;
  good?: CountedBoard | null;
  reading?: boolean;
}

const object = (data: unknown): data is Record<string, unknown> =>
  typeof data === "object" && data !== null && !Array.isArray(data);

const count = (value: unknown): number =>
  typeof value === "number" && Number.isInteger(value) && value > 0 ? value : 0;

function addresses(value: unknown): Counted[] {
  return Array.isArray(value)
    ? value.filter((one) => object(one) && typeof one.holder === "string" && typeof one.id === "string")
      .map((one) => ({ holder: one.holder as string, id: one.id as string }))
    : [];
}

/** The board's `counted`; nothing counted where it isn't one. */
export function parseCount(data: unknown): Count {
  if (!object(data)) return { questions: [], decisions: [], jobs: 0, switches: 0 };
  return { questions: addresses(data.questions), decisions: addresses(data.decisions),
           jobs: count(data.jobs), switches: count(data.switches) };
}

/** The route's or the topic's value with what is counted, or null when it isn't one. */
export function parseCountedBoard(data: unknown): CountedBoard | null {
  const board = parseBoard(data);
  return board === null ? null : { ...board, counted: parseCount((data as Record<string, unknown>).counted) };
}

/** The last board read in `state` `up`: `board` when it is one, else `good`. */
export function lastGood(good: CountedBoard | null, board: CountedBoard | null): CountedBoard | null {
  return board !== null && board.state === "up" ? board : good;
}

/** Whether Home is the desk layout, from the value of ui's topic `modules`: a present module
 * declares a component with `home_as` `tools`. */
export function isDesk(value: unknown): boolean {
  const modules = object(value) ? value.modules : null;
  if (!Array.isArray(modules)) return false;
  return modules.some((one) => object(one) && one.state === "present" && Array.isArray(one.components)
    && one.components.some((comp: unknown) => object(comp) && comp.home_as === "tools"));
}

/** `1 question` or `n questions`. */
export function questionsWord(n: number): string {
  return `${n} ${n === 1 ? "question" : "questions"}`;
}

/** `a`, `a and b`, `a, b and c`, then `a, b and n more` past three names. */
export function namesWords(names: readonly string[]): string {
  if (names.length <= 1) return names.join("");
  if (names.length > NAMED) return `${names.slice(0, NAMED - 1).join(", ")} and ${names.length - NAMED + 1} more`;
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/** A question's or a decision's words on one line: its text with every run of white space
 * one space, else its id. */
export function questionWords(question: Entry): string {
  const text = (question.text ?? "").replace(/\s+/g, " ").trim();
  return text || question.id;
}

/** `text` whole when it is at most `maxChars` long, else cut at the last space within
 * them (or at `maxChars` when there is none) and ended with `…`. */
export function excerpt(text: string, maxChars: number = EXCERPT_CHARS): string {
  if (text.length <= maxChars) return text;
  const room = text.slice(0, maxChars);
  const space = room.lastIndexOf(" ");
  return `${(space > 0 ? room.slice(0, space) : room).trimEnd()}…`;
}

/** The name a holder shows as: a round's slug alone, or its whole `<project>/<slug>` with
 * `many` (`isManyHolders`); a project, which holds a question of its own, as its name. */
export function holderName(holder: string, many: boolean): string {
  return many ? holder : slugOf(holder);
}

/** The project a holder is of: a round's `<project>`, or the project that is the holder. */
export function projectOf(holder: string): string {
  const at = holder.indexOf("/");
  return at === -1 ? holder : holder.slice(0, at);
}

/** Whether the board's open rounds and the holders of `open` are of more than one project
 * between them, so a round is named as `<project>/<slug>`. A project that holds an item
 * counts with no open round of its own, so its name never reads beside a round's slug as
 * if it were one. */
export function isManyHolders(board: Board, open: readonly Entry[]): boolean {
  const projects = new Set(board.rounds.map((one) => one.project));
  for (const one of open) projects.add(projectOf(one.holder));
  return projects.size > 1;
}

/** `125 jobs and 66 switches also wait on the Rounds page`, `1 job also waits on the
 * Rounds page`; a kind with none is left out, and with neither it is null. */
export function alsoWords(jobs: number, switches: number): string | null {
  const said: string[] = [];
  if (jobs > 0) said.push(`${jobs} ${jobs === 1 ? "job" : "jobs"}`);
  if (switches > 0) said.push(`${switches} ${switches === 1 ? "switch" : "switches"}`);
  if (said.length === 0) return null;
  return `${said.join(" and ")} also ${jobs + switches === 1 ? "waits" : "wait"} on the Rounds page`;
}

/** The entries of `listed` that `counted` names, in `counted`'s order; one it names that
 * `listed` doesn't hold is left out. */
function lookedUp(listed: readonly Entry[], counted: readonly Counted[]): Entry[] {
  const byAddress = new Map(listed.map((one) => [`${one.holder}\n${one.id}`, one]));
  return counted.flatMap((one) => byAddress.get(`${one.holder}\n${one.id}`) ?? []);
}

/** The item of one counted question or decision. */
export function itemOf(kind: ItemKind, entry: Entry, many: boolean): Item {
  const route = addressRoute({ kind, holder: entry.holder, id: entry.id });
  return { key: route, title: excerpt(questionWords(entry)),
           words: kind === "question" ? QUESTION_WORDS : DECISION_WORDS,
           detail: holderName(entry.holder, many), href: `${PAGE}${route}`,
           noun: { ...(kind === "question" ? QUESTION_NOUN : DECISION_NOUN) } };
}

/** The report of a board read in `state` `up`, as the desk has it; null with nothing to
 * say. */
function readReport(board: CountedBoard): QuestionsReport | null {
  const open = board.waiting.questions;
  const counted = board.counted ?? parseCount(null);
  const questions = lookedUp(open, counted.questions);
  const decisions = lookedUp(board.waiting.decisions, counted.decisions);
  const manyItems = isManyHolders(board, [...questions, ...decisions]);
  const items = [...questions.map((one) => itemOf("question", one, manyItems)),
                 ...decisions.map((one) => itemOf("decision", one, manyItems))];
  const said = alsoWords(counted.jobs, counted.switches);
  if (open.length === 0 && items.length === 0 && said === null) return null;
  const report: QuestionsReport = { parts: [] };
  if (open.length > 0) {
    const many = isManyHolders(board, open);
    const holders = [...new Set(open.map((one) => holderName(one.holder, many)))];
    const waits = open.length === 1 ? "waits on you" : "wait on you";
    report.parts = [{ text: questionsWord(open.length), heavy: true }, { text: ` ${waits} · ${namesWords(holders)}` }];
    report.figures = [{ label: FIGURE, value: open.length }];
  }
  if (items.length > 0) {
    report.needs = WAITS;
    report.items = items;
  }
  if (said !== null) report.also = { text: said, href: PAGE };
  return report;
}

/**
 * The Questions row's report for `board`, the last value read (null before one).
 *
 * On the rows layout (`desk` false): null with no board, a board in `state` `error`, or no
 * open question; else the line, `needs` 20, the figure, the items and `also`.
 *
 * On the desk layout: the report of the board, or, while the board couldn't be read
 * (`failed`, or a board in `state` `error`) or the server still reads its first board
 * (`reading`), that of the last good board (`good`) with `unread`, `{parts: [], unread:
 * true}` when there is none. Null with nothing to say.
 */
export function questionsReport(board: CountedBoard | null,
                                { desk = false, failed = false, good = null, reading = false }: Seen = {}):
  QuestionsReport | null {
  if (!desk) {
    if (board === null || board.state !== "up" || board.waiting.questions.length === 0) return null;
    const report = readReport(board) as QuestionsReport;
    return { ...report, needs: WAITS };
  }
  const read = lastGood(good, board);
  const report = read === null ? null : readReport(read);
  if (failed || reading || (board !== null && board.state !== "up")) {
    return { ...(report ?? { parts: [] }), unread: true };
  }
  return report;
}
