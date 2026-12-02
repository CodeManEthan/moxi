// What the `round` block draws of one round, from the board's value: the step it opens
// first, the fold that hides a stage's line, the round's open questions as lines, the
// opened step's sections with `Next` apart, and its words. No DOM and no Lit here, so the
// Node tests drive it.

import type { Board, Column, Round } from "./feed.ts";
import { cellAt, foldKey, holdsWords, momentOnDay, slugOf } from "./model.ts";
import type { Section } from "./model.ts";
import type { Times } from "/m/ui/client.js";

export const OPEN_ON_PAGE = "Open on the Rounds page";
export const QUESTIONS_HEAD = "Questions";
export const NO_ROUND = "This block names no round: it needs one as <project>/<slug>.";
export const CANT_READ_ROUND = "Moxi can't read this round.";

/** The words for a round that is not open: closed or dropped with when, or no longer
 * open at all. */
export function notOpenWords(board: Board, name: string, clock: Times): string {
  const closed = board.closed.find((one) => one.name === name);
  if (!closed) return `${slugOf(name)} is not an open round.`;
  const how = closed.how === "dropped" ? "dropped" : "closed";
  const ended = closed.ended_at
    ? ` ${clock.date(closed.ended_at, { now: momentOnDay(board.today, clock) })}` : "";
  return `${slugOf(name)} ${how}${ended}.`;
}

/** A step the block opens: its column and stage. */
export interface Opened {
  column: string;
  stage: string | null;
}

/** The step the block opens first when placed with a stage: on that stage's line the
 * step marked here (▼), else its first step not settled, else its last; null for a stage
 * the round has no line of. */
export function firstOpened(round: Round, columns: readonly Column[], stage: string | null): Opened | null {
  if (!stage) return null;
  const line = round.lines.find((one) => one.stage === stage);
  if (!line) return null;
  const steps = columns.filter((one) => one.part === "stage" && cellAt(line, columns, one.id) !== null);
  const cellOf = (column: Column) => cellAt(line, columns, column.id)!;
  const found = steps.find((one) => cellOf(one).here) ?? steps.find((one) => !cellOf(one).settled) ?? steps.at(-1);
  return found ? { column: found.id, stage } : null;
}

/** The fold to open so a stage's line shows; null when it shows already. */
export function foldFor(round: Round, stage: string | null): string | null {
  const line = stage ? round.lines.find((one) => one.stage === stage) : undefined;
  return line?.fold ? foldKey(round.name, line.fold) : null;
}

/** Whether a line holds the opened step: a stage's step on its stage's line, any other on
 * the round line. */
export function holdsOpened(round: Round, columns: readonly Column[], lineAt: number, opened: Opened | null): boolean {
  if (opened === null) return false;
  const line = round.lines[lineAt];
  const column = columns.find((one) => one.id === opened.column);
  if (!line || !column) return false;
  return column.part === "stage" ? line.stage === opened.stage : line.kind === "round";
}

/** The round's open questions as lines: id, words and what each holds. */
export function questionLines(board: Board, name: string): { id: string; text: string; holds: string }[] {
  return board.waiting.questions.filter((one) => one.holder === name)
    .map((one) => ({ id: one.id, text: one.text ?? "", holds: holdsWords(one) }));
}

/** The opened step's sections, with its `Next` section apart, to fold. */
export function nextApart(sections: readonly Section[]): { rest: Section[]; next: Section | null } {
  const next = sections.find((one) => one.head?.startsWith("Next: ")) ?? null;
  return { rest: sections.filter((one) => one !== next), next };
}
