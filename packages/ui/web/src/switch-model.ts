// The parts of `<moxi-ui-switch>` that need no document: the event it sends, where an
// arrow key or Home or End moves the choice, which segment holds the switch's one tab stop,
// and whether a key or a click picks a segment.

import { moveTo } from "./tabs-model.ts";
import type { KeyLike } from "./tabs-model.ts";

/** The event the switch sends when a segment other than the chosen one is picked. */
export const SWITCH_CHANGE_EVENT = "moxi-switch-change";

/** The arrows that step back and forward, the way a radio group reads them. */
const BACK = new Set(["ArrowLeft", "ArrowUp"]);
const ON = new Set(["ArrowRight", "ArrowDown"]);

/**
 * The index the choice steps to from segment `from` of `count` for `event`, or null when the
 * key moves nothing: a key that is none of the four arrows, Home or End, one held with a
 * modifier, or a switch with no segments. The arrows wrap around the ends; Home is the
 * first segment and End the last.
 */
export function stepTo(event: KeyLike, from: number, count: number): number | null {
  const key = BACK.has(event.key) ? "ArrowLeft" : ON.has(event.key) ? "ArrowRight" : event.key;
  return moveTo({ ...event, key }, from, count);
}

/** The segment that holds the switch's one tab stop: the chosen one, else the first; -1
 * for a switch with no segments. */
export function stopOf(values: readonly string[], chosen: string | null): number {
  if (values.length === 0) return -1;
  const at = chosen === null ? -1 : values.indexOf(chosen);
  return at < 0 ? 0 : at;
}

/** The value a pick of `value` sends, or null when it is the chosen one already, has no
 * value, or the switch is off. */
export function pickOf(value: string | null, chosen: string | null, { disabled }: { disabled: boolean }): string | null {
  if (disabled || value === null || value === chosen) return null;
  return value;
}
