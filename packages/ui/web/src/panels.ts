// `panels` on `/m/ui/client.js`: whether the right side is showing a section, and the way
// to open it there. The shell keeps the state and does the opening. On a page without the
// panels, or before the shell has started, `shows` is false and `open` does nothing.

import { isFilter, showsOf } from "./panel-model.ts";
import type { FeedFilter, ShowsState } from "./panel-model.ts";

/** Fired on the window when any answer of `shows` changes. Detail: `{section, shows}`. */
export const SHOWN_EVENT = "moxi-panels-shown";

const NAMES: readonly FeedFilter[] = ["needs", "live", "all"];

const QUIET: ShowsState = {
  home: false, rightPose: "none", optionsOpen: false, filter: "needs", rightFilled: false,
};

let state: ShowsState = { ...QUIET };
let openAt: ((section: FeedFilter) => boolean) | null = null;

function answer(section: FeedFilter): boolean {
  return showsOf(state, section);
}

/** The shell's new state. Fires `SHOWN_EVENT` for each section whose answer changed. */
export function setShowsState(next: ShowsState): void {
  const before = NAMES.map((name) => [name, answer(name)] as const);
  state = next;
  if (typeof window === "undefined") return;
  for (const [name, was] of before) {
    const now = answer(name);
    if (now === was) continue;
    window.dispatchEvent(new CustomEvent(SHOWN_EVENT, { detail: { section: name, shows: now } }));
  }
}

/** What `panels.open` calls. The shell sets it; without it, `open` does nothing. */
export function bindOpen(fn: (section: FeedFilter) => boolean): void {
  openAt = fn;
}

/** True only while the right side is docked open on Home and has `section` drawn. */
export function shows(section: FeedFilter): boolean {
  if (!isFilter(section)) return false;
  return answer(section);
}

/**
 * Opens the right side at `section` and moves the focus there. False, and nothing done,
 * where the side cannot show it.
 */
export function open(section: FeedFilter): boolean {
  if (!isFilter(section)) return false;
  return openAt?.(section) ?? false;
}

/** The call a page imports from `/m/ui/client.js`. */
export const panels = { shows, open };
