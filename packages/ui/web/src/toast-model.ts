// The parts of the toast that need no document: how long one stays, how many stand at
// once, and which leave for a new one.

/** How long a toast stays once nothing points at it or holds its focus, in ms. */
export const TOAST_MS = 6000;

/** How many toasts stand at once; a new one past it sends the oldest away. */
export const TOAST_MAX = 3;

/** The toasts that leave when `added` joins `shown` (oldest first): the oldest past
 * `TOAST_MAX`. */
export function crowdedOut<T>(shown: readonly T[], max = TOAST_MAX): T[] {
  const over = shown.length + 1 - max;
  return over > 0 ? shown.slice(0, over) : [];
}

/** Whether `label` is words a toast's action can carry. */
export function isActionLabel(label: unknown): label is string {
  return typeof label === "string" && label.trim() !== "";
}
