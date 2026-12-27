// The parts of `<moxi-ui-toggle>` that need no document: the attributes it reads, the event
// it sends, the tone it takes, its name, which key press asks for the other state, and
// whether a press asks at all.

import { isSelectKey } from "./tabs-model.ts";
import type { KeyLike } from "./tabs-model.ts";

/** The attributes of `<moxi-ui-toggle>`. */
export const TOGGLE_ATTRIBUTES = ["on", "disabled", "label", "tone"] as const;

/** The event the toggle sends when a press asks for the other state. */
export const TOGGLE_CHANGE_EVENT = "moxi-toggle-change";

/** The tones a toggle can take; unset or any other word draws the plain toggle. */
export const TOGGLE_TONES = ["danger"] as const;
export type ToggleTone = (typeof TOGGLE_TONES)[number];

/** The tone `value` names, or null for one that is unset or not one of the tones. */
export function toggleToneOf(value: string | null): ToggleTone | null {
  return (TOGGLE_TONES as readonly string[]).includes(value ?? "") ? (value as ToggleTone) : null;
}

/** The accessible name `label` gives, or null for one that is unset or blank, so the
 * toggle leaves the name the page gave it alone. */
export function toggleNameOf(label: string | null): string | null {
  return label === null || label.trim() === "" ? null : label;
}

/**
 * What a key does on the toggle: `ask` for Space or Enter alone, pressed once, which asks
 * for the other state; `hold` for Space or Enter alone held down repeating, which asks
 * nothing more; null for any other key or one held with a modifier, left to the page. Space
 * is taken from the page on `ask` and `hold`, so it does not scroll.
 */
export function toggleKeyOf(event: KeyLike): "ask" | "hold" | null {
  if (isSelectKey(event)) return "ask";
  // Named one by one: a KeyboardEvent's parts are getters, which a spread leaves out.
  const { key, altKey, ctrlKey, metaKey, shiftKey } = event;
  if (isSelectKey({ key, altKey, ctrlKey, metaKey, shiftKey, repeat: false })) return "hold";
  return null;
}

/** The state a press asks for: the other one, or null when the toggle is disabled. */
export function askedOf(on: boolean, { disabled }: { disabled: boolean }): boolean | null {
  return disabled ? null : !on;
}
