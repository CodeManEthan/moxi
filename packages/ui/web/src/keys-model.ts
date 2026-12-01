// The parts of the list keys that need no document: which key does what, the line that
// names them, and the step `j` and `k` take.

import type { ListKey } from "./client.ts";

/** What a key press comes to: a list key, `leave` (Escape in a field leaves the field),
 * or nothing. */
export type KeyMove = ListKey | "leave" | null;

/** The words each key gets on the key line, in the line's order; `j` and `k` share one. */
const WORDS: readonly [readonly ListKey[], string][] = [
  [["next", "previous"], "j k move"],
  [["read"], "Enter read"],
  [["popOut"], "o pop out"],
  [["find"], "/ find"],
  [["close"], "Esc close"],
];

/** The pressed key's facts this reads. */
export interface Pressed {
  key: string;
  ctrlKey: boolean;
  metaKey: boolean;
  altKey: boolean;
}

/**
 * What `pressed` does: nothing with Ctrl, Meta or Alt held. Escape closes, or in a field
 * being typed in (`typing`) leaves the field. Every other key is quiet while typing. `j`
 * and `k` move, `o` pops out, `/` goes to find, and Enter reads unless the focus is on a
 * control of its own (`onControl`: a button or a link), which Enter presses.
 */
export function keyMove(pressed: Pressed, { typing, onControl }: { typing: boolean; onControl: boolean }): KeyMove {
  if (pressed.ctrlKey || pressed.metaKey || pressed.altKey) return null;
  if (pressed.key === "Escape") return typing ? "leave" : "close";
  if (typing) return null;
  switch (pressed.key) {
    case "j": return "next";
    case "k": return "previous";
    case "o": return "popOut";
    case "/": return "find";
    case "Enter": return onControl ? null : "read";
    default: return null;
  }
}

/** The key line for the keys `given` handles: `j k move, Enter read, o pop out, / find,
 * Esc close` when all are, each left out that is not. */
export function keyLine(given: readonly ListKey[]): string {
  return WORDS.filter(([keys]) => keys.some((key) => given.includes(key))).map(([, words]) => words).join(", ");
}

/** The index `by` (1 or -1) steps to in a list of `count` from `index` (-1 for none):
 * the first item from none, else the next or previous, held at either end. -1 for an
 * empty list. */
export function step(count: number, index: number, by: 1 | -1): number {
  if (count <= 0) return -1;
  if (index < 0 || index >= count) return 0;
  return Math.min(count - 1, Math.max(0, index + by));
}
