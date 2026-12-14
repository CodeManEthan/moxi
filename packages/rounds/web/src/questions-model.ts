// What rounds' Questions row on Home reports, worked out with no DOM so the Node tests can
// read it: from the board `/api/rounds` gives, the line for Home's row frame, the figure
// `open questions`, and the one item that stands for every open question, with the first
// two questions and the rounds that hold them. A round is named by its slug alone while
// the open rounds and the questions' holders are of one project, and as `<project>/<slug>`
// once they are of more than one. It says only question texts, round names and counts.

import type { Board, Entry } from "./feed.ts";
import { slugOf } from "./model.ts";

/** On Home's needs scale: something waits for the user. */
export const WAITS = 20;
/** The item's key: one item stands for every open question. */
export const KEY = "questions";
/** The figure's label. */
export const FIGURE = "open questions";
/** How many questions the item's detail spells out. */
export const SHOWN = 2;
/** How many rounds the line names; past it, the first two and how many more. */
export const NAMED = 3;
/** The longest a question's words run in the item's detail before they are cut. */
export const EXCERPT_CHARS = 120;

export interface Part {
  text: string;
  heavy?: boolean;
}

export interface Item {
  key: string;
  title: string;
  words: string;
  detail?: string;
}

export interface Figure {
  label: string;
  value: number;
}

/** The row's report, as the `detail` of a `moxi-home-row` event. */
export interface QuestionsReport {
  parts: Part[];
  needs: number;
  items: Item[];
  figures: Figure[];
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

/** A question's words on one line: its text with every run of white space one space,
 * else its id. */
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

/** The name a question's holder shows as: a round's slug alone, or its whole
 * `<project>/<slug>` with `many` (`isManyHolders`); a project, which holds a question of its
 * own, as its name. */
export function holderName(holder: string, many: boolean): string {
  return many ? holder : slugOf(holder);
}

/** The project a holder is of: a round's `<project>`, or the project that is the holder. */
export function projectOf(holder: string): string {
  const at = holder.indexOf("/");
  return at === -1 ? holder : holder.slice(0, at);
}

/** Whether the board's open rounds and the open questions' holders are of more than one
 * project between them, so a round is named as `<project>/<slug>`. A project that holds a
 * question counts with no open round of its own, so its name never reads beside a round's
 * slug as if it were one. */
export function isManyHolders(board: Board, open: readonly Entry[]): boolean {
  const projects = new Set(board.rounds.map((one) => one.project));
  for (const one of open) projects.add(projectOf(one.holder));
  return projects.size > 1;
}

/**
 * The Questions row's report; null when no question is open, when there is no board yet,
 * and when rounds could not read its rounds.
 *
 * The line: `3 questions` (heavy), then ` wait on you · ` and the rounds that hold them.
 * `needs` 20. The figure: `open questions`, the count. The one item, `questions`: its
 * title the count, its words `3 questions wait on you`, its detail the first two
 * questions, each after its round's name (`holderName`) and cut to an `excerpt`, then
 * `and 1 more` when there are more.
 */
export function questionsReport(board: Board | null): QuestionsReport | null {
  if (board === null || board.state !== "up") return null;
  const open = board.waiting.questions;
  if (open.length === 0) return null;
  const many = isManyHolders(board, open);
  const name = (one: Entry) => holderName(one.holder, many);
  const count = questionsWord(open.length);
  const holders = [...new Set(open.map(name))];
  const shown = open.slice(0, SHOWN).map((one) => `${name(one)}: ${excerpt(questionWords(one))}`);
  if (open.length > SHOWN) shown.push(`and ${open.length - SHOWN} more`);
  const waits = open.length === 1 ? "waits on you" : "wait on you";
  return {
    parts: [{ text: count, heavy: true }, { text: ` ${waits} · ${namesWords(holders)}` }],
    needs: WAITS,
    items: [{ key: KEY, title: count, words: `${count} ${waits}`, detail: shown.join(" · ") }],
    figures: [{ label: FIGURE, value: open.length }],
  };
}
