// A session's own restart-point marks as the page draws them, with no DOM so the Node tests
// can drive it: which marks a context is at or over, the highest of them, the words for it,
// where the ticks sit on a context bar, and the sentence on where a session's context ended.
// The marks are usage's own answer, `1x`, `1.5x` and `2x` worked out live from the
// session's calls (a `/api/sessions` row's or `/api/session`'s `marks`); a session whose
// point gives none has no marks here, and nothing stands in for them.
//
// A context passes a mark when it is at the mark's size or over it, the rule the restart
// line under a session's chart follows, so the words and the line always agree.

import type { SessionMark } from "./feed.ts";
import { fmtTokens } from "./views.ts";

/** The mark past which a session needs a look. */
export const LAST_MARK = "2x";

/** A mark's name as the page writes it: `2×` for `2x`, `1.5×` for `1.5x`. */
export function markName(mark: string): string {
  return mark.endsWith("x") ? `${mark.slice(0, -1)}×` : mark;
}

/** The marks `context` is at or over, in the marks' order; none with no context. */
export function passedMarks(marks: readonly SessionMark[], context: number | null): SessionMark[] {
  if (context === null || !Number.isFinite(context)) return [];
  return marks.filter((mark) => context >= mark.tokens);
}

/** The highest mark `context` is at or over; null with none. */
export function highestPassed(marks: readonly SessionMark[], context: number | null): SessionMark | null {
  const passed = passedMarks(marks, context);
  return passed.length ? passed[passed.length - 1] : null;
}

/** `past 2×`, naming the highest mark `context` is at or over; null with none. */
export function pastWords(marks: readonly SessionMark[], context: number | null): string | null {
  const top = highestPassed(marks, context);
  return top === null ? null : `past ${markName(top.mark)}`;
}

/** Whether `context` is at or over the session's 2× mark; false when it has none. */
export function pastLast(marks: readonly SessionMark[], context: number | null): boolean {
  return passedMarks(marks, context).some((mark) => mark.mark === LAST_MARK);
}

/** The ticks a context bar of `whole` tokens draws: each mark's size within the bar, in
 * order. A mark past the bar's end has no tick, so none is drawn at the end in its place;
 * a bar with no whole draws none. */
export function markTicks(marks: readonly SessionMark[], whole: number | null): number[] {
  if (whole === null || !(whole > 0)) return [];
  return marks.filter((mark) => mark.tokens > 0 && mark.tokens <= whole).map((mark) => mark.tokens);
}

/** The ticks as the meter's `tick` attribute takes them: sizes separated by spaces; null
 * with none. */
export function tickText(ticks: readonly number[]): string | null {
  return ticks.length ? ticks.join(" ") : null;
}

/** The marks in words, for a bar's hover: `restart marks 1× 116k, 1.5× 220k, 2× 279k`;
 * null with none. */
export function marksTitle(marks: readonly SessionMark[]): string | null {
  if (marks.length === 0) return null;
  return `restart marks ${marks.map((mark) => `${markName(mark.mark)} ${fmtTokens(mark.tokens)}`).join(", ")}`;
}

/** The sentence under a session's chart on where its context ended. */
export interface EndedWords {
  /** `Ended at 766k of 1.00M: 6.6× the restart point (116k for this session).`, then,
   * past the 2× mark, ` Past the 2× mark: a call's read cost is over twice the least it
   * can be.` */
  text: string;
  /** Whether the context is at or over the 2× mark. */
  past: boolean;
}

/** The ended-at sentence from the session's last context, its window and its marks; null
 * with no context or no 1× mark. The window's part is left out when it is not known. */
export function endedWords(marks: readonly SessionMark[], context: number | null, window: number | null): EndedWords | null {
  const first = marks.find((mark) => mark.mark === "1x");
  if (context === null || !Number.isFinite(context) || first === undefined || !(first.tokens > 0)) return null;
  const of = window !== null && window > 0 ? ` of ${fmtTokens(window)}` : "";
  const times = (context / first.tokens).toFixed(1);
  const past = pastLast(marks, context);
  const tail = past ? ` Past the ${markName(LAST_MARK)} mark: a call's read cost is over twice the least it can be.` : "";
  return {
    text: `Ended at ${fmtTokens(context)}${of}: ${times}× the restart point (${fmtTokens(first.tokens)} for this session).${tail}`,
    past,
  };
}
