// What rounds' round pin says, worked out with no DOM so the Node tests can read it, from
// the board `/api/rounds` gives. The shell places the pin's block in two ways (ui's
// `docs/panels.md`, "What a kind's block draws and sends"): with `key`, a round's name
// `<project>/<slug>`, it draws that round's row and sends `moxi-pin-state`; with `find`
// and no `key` it draws nothing and sends `moxi-pin-options`, the rounds that can be
// pinned.
//
// The words are those of the Rounds page and of Home:
//
// - An open round's fact is the step it is at and that step's state, as the page's step
//   names say them (`check of B7: owed by builder`); a round at no step says its phrase.
// - While questions wait on the operator, its mark is the amber `yours` and it says
//   `2 questions`; the count is that of the questions Home's row counts for the round.
// - A closed round says `closed Dec 20`, as the page's closed rounds do, greyed, with the
//   `off` mark, until it is unpinned.
// - A round the board can't read says so, as the page does.
// - A round the board no longer holds is `gone`, and the shell shows the label it stored.
//
// A round is named by its slug while the open rounds are of one project, and as
// `<project>/<slug>` once they are of more than one, as on the Rounds page. In the
// finder, a closed round whose label would match another option's label is named
// with its project, so two options never read the same. The finder offers the open
// rounds first, in the board's order, then the closed ones, newest first. A board
// that can't be read sends the finder its reason, never an empty list.

import type { Times } from "/m/ui/client.js";

import type { Board, Cell, Closed, Round } from "./feed.ts";
import type { CountedBoard } from "./questions-model.ts";
import { questionsWord } from "./questions-model.ts";
import { closedWords, isManyProjects, slugOf, stateWords, stepCell, stepName, UNREADABLE_LEAD } from "./model.ts";

/** The row marks a pin's mark takes, as `<moxi-ui-mark plain>` draws them. */
export type PinMark = "yours" | "failed" | "running" | "idle" | "off" | "";

/** The detail of `moxi-pin-state`. */
export interface PinState {
  label: string;
  mark: PinMark;
  count: number;
  waits: boolean;
  words: string;
  gone: boolean;
}

/** What the pin's row draws: its mark, its name, the questions that wait (`2 questions`,
 * else null), its one fact, and whether it is greyed as closed. */
export interface PinRow {
  mark: PinMark;
  name: string;
  questions: string | null;
  fact: string;
  closed: boolean;
}

/** One round the finder offers. */
export interface PinOption {
  key: string;
  label: string;
  words: string;
  mark: PinMark;
}

/** The detail of `moxi-pin-options`. */
export interface PinOptions {
  items: PinOption[];
  error: string;
}

/** What the pin knows of the board: the last value read (null before one), whether the
 * route answered 404, and the last read's failure, if it failed. */
export interface PinFeed {
  value: CountedBoard | null;
  gone: boolean;
  failure: { why: string } | null;
}

/** The finder's line when the board isn't there: the route answers 404. */
export const NO_BOARD = "Rounds isn't serving its board.";
/** The finder's line for a board rounds could not read, when it says no reason. */
export const BOARD_ERROR = "Rounds can't read its board.";
/** The words of a count of questions on the strip: `2 questions waiting on you`. */
export const WAITING = "waiting on you";

/** The mark of a step's state, among a row's marks. */
function markOf(cell: Cell | null): PinMark {
  switch (cell?.state) {
    case "yours": return "yours";
    case "failed": return "failed";
    case "owed": return "running";
    case undefined: return "";
    default: return "idle";
  }
}

/** The name a round shows as: its slug, or its whole name with `many`. */
export function roundName(name: string, slug: string, many: boolean): string {
  return many ? name : slug;
}

/** How many questions wait on the operator in the round `name`, as Home's row counts
 * them. */
export function questionsOf(board: CountedBoard, name: string): number {
  return (board.counted?.questions ?? []).filter((one) => one.holder === name).length;
}

/** An open round's one fact: its step and that step's state, or its phrase at no step. */
export function stepFact(board: Board, round: Round): string {
  const at = round.step;
  if (at === null) return round.phrase.map((one) => one.text).join("").trim();
  const column = board.columns.find((one) => one.id === at.step);
  const named = stepName(column ?? at.step, at.stage);
  const cell = stepCell(board, { round: round.name, column: at.step, stage: at.stage });
  return cell === null ? named : `${named}: ${stateWords(cell)}`;
}

/** What a pin sends and draws. */
export interface Said {
  state: PinState;
  row: PinRow;
}

/** A round the board doesn't hold: the shell shows the label it stored. */
export const GONE: Said = Object.freeze({
  state: Object.freeze({ label: "", mark: "", count: 0, waits: false, words: "", gone: true }),
  row: Object.freeze({ mark: "", name: "", questions: null, fact: "", closed: false }),
}) as Said;

function openSaid(board: CountedBoard, round: Round, many: boolean): Said {
  const name = roundName(round.name, round.slug, many);
  const fact = stepFact(board, round);
  const n = questionsOf(board, round.name);
  const at = round.step;
  const cell = at === null ? null : stepCell(board, { round: round.name, column: at.step, stage: at.stage });
  const mark = n > 0 ? "yours" : markOf(cell);
  return {
    state: { label: name, mark, count: n, waits: n > 0, words: n > 0 ? `${questionsWord(n)} ${WAITING}` : fact,
             gone: false },
    row: { mark, name, questions: n > 0 ? questionsWord(n) : null, fact, closed: false },
  };
}

function closedSaid(one: Closed, many: boolean, clock: Times): Said {
  const name = roundName(one.name, slugOf(one.name), many);
  const fact = closedWords(one, clock);
  return { state: { label: name, mark: "off", count: 0, waits: false, words: fact, gone: false },
           row: { mark: "off", name, questions: null, fact, closed: true } };
}

/** What the pin of the round `key` sends and draws, for what the pin knows of the board;
 * null while there is nothing new to say: before the first board, and while the board
 * can't be read, so the row keeps what it had. */
export function roundPin(feed: PinFeed, key: string, clock: Times): Said | null {
  if (feed.gone) return GONE;
  const board = feed.value;
  if (board === null || board.state !== "up") return null;
  const many = isManyProjects(board);
  const open = board.rounds.find((one) => one.name === key);
  if (open) return openSaid(board, open, many);
  const closed = board.closed.find((one) => one.name === key);
  if (closed) return closedSaid(closed, many, clock);
  const unreadable = board.unreadable.find((one) => one.name === key);
  if (unreadable) {
    const name = roundName(key, slugOf(key), many);
    return { state: { label: name, mark: "failed", count: 0, waits: false, words: UNREADABLE_LEAD, gone: false },
             row: { mark: "failed", name, questions: null, fact: UNREADABLE_LEAD, closed: false } };
  }
  return GONE;
}

/** What the finder is sent: the open rounds, then the closed ones; the reason in `error`
 * when the last read failed or the board can't be read; null before the first board,
 * while the shell says it is reading. */
export function pinOptions(feed: PinFeed, clock: Times): PinOptions | null {
  if (feed.gone) return { items: [], error: NO_BOARD };
  if (feed.failure !== null) return { items: [], error: feed.failure.why };
  const board = feed.value;
  if (board === null) return null;
  if (board.state !== "up") return { items: [], error: board.detail || BOARD_ERROR };
  const many = isManyProjects(board);
  const option = ({ state }: Said, key: string): PinOption =>
    ({ key, label: state.label, words: state.words, mark: state.mark });
  const shut = [...board.closed].sort((a, b) => (b.ended_at ?? "").localeCompare(a.ended_at ?? ""));
  const items = [...board.rounds.map((one) => ({ ...option(openSaid(board, one, many), one.name), closed: false })),
                 ...shut.map((one) => ({ ...option(closedSaid(one, many, clock), one.name), closed: true }))];
  const counts = new Map<string, number>();
  for (const one of items) counts.set(one.label, (counts.get(one.label) ?? 0) + 1);
  for (const one of items) {
    if (one.closed && (counts.get(one.label) ?? 0) > 1) one.label = one.key;
  }
  return {
    items: items.map((one) => ({ key: one.key, label: one.label, words: one.words, mark: one.mark })),
    error: "",
  };
}
