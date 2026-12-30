// The parts of `<moxi-ui-tabs>` that need no document: the attributes a tab reads, the
// events the strip sends, where an arrow key or Home or End moves the focus, which tab
// holds the strip's tab stop, where the focus goes once a closed tab is gone, which tabs
// draw the gap before them, a close button's name, how far the strip scrolls to show a
// tab, which of its edges fade, and whether a press a tab moved away from still counts.

/** The attributes of `<moxi-ui-tab>` that carry text. One that is unset or blank draws nothing. */
export const TAB_TEXT_ATTRIBUTES = ["key", "label"] as const;
/** The attributes of `<moxi-ui-tab>` that are on when present, whatever their value. */
export const TAB_FLAG_ATTRIBUTES = ["selected", "closable"] as const;
/** Every attribute of its own a tab reads. */
export const TAB_ATTRIBUTES: readonly string[] = [...TAB_TEXT_ATTRIBUTES, ...TAB_FLAG_ATTRIBUTES];
/** The attributes whose change lays the strip out again: a tab's own, and the native
 * `hidden`, which takes the tab out of the strip, so its tab stop and gap go to the tabs
 * still drawn. */
export const TAB_OBSERVED_ATTRIBUTES: readonly string[] = [...TAB_ATTRIBUTES, "hidden"];

/** The event the strip sends for a click, Enter or Space on a tab. */
export const SELECT_EVENT = "moxi-tab-select";
/** The event the strip sends for a click on a tab's close button, or Delete on a closable tab. */
export const CLOSE_EVENT = "moxi-tab-close";

/** The keys that move the focus along the strip. */
export const MOVE_KEYS = ["ArrowLeft", "ArrowRight", "Home", "End"] as const;

/** A key event's parts the strip reads. */
export interface KeyLike {
  key: string;
  altKey?: boolean;
  ctrlKey?: boolean;
  metaKey?: boolean;
  shiftKey?: boolean;
  repeat?: boolean;
}

function bare(event: KeyLike): boolean {
  return !event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey;
}

/**
 * The index the focus moves to from tab `from` of `count` for `event`, or null when the
 * key moves nothing: a key that is none of the four, one held with a modifier, or a strip
 * with no tabs. The arrows wrap around the ends; Home is the first tab and End the last.
 * A `from` outside the strip moves as if from before the first.
 */
export function moveTo(event: KeyLike, from: number, count: number): number | null {
  if (count <= 0 || !bare(event)) return null;
  const at = from >= 0 && from < count ? from : -1;
  switch (event.key) {
    case "ArrowRight": return at < 0 ? 0 : (at + 1) % count;
    case "ArrowLeft": return at < 0 ? count - 1 : (at - 1 + count) % count;
    case "Home": return 0;
    case "End": return count - 1;
    default: return null;
  }
}

/** Whether a key pressed on a tab selects it: Enter or Space alone, not a key held down repeating. */
export function isSelectKey(event: KeyLike): boolean {
  return (event.key === "Enter" || event.key === " ") && bare(event) && !event.repeat;
}

/** Whether a key pressed on a closable tab closes it: Delete alone, not held down repeating. */
export function isCloseKey(event: KeyLike): boolean {
  return event.key === "Delete" && bare(event) && !event.repeat;
}

/** The tab that holds the strip's one tab stop: the first selected, else the first; -1
 * for a strip with no tabs. */
export function stopIndex(selected: readonly boolean[]): number {
  if (selected.length === 0) return -1;
  const first = selected.indexOf(true);
  return first < 0 ? 0 : first;
}

/** Where the focus goes once the tab at `index` is closed and `count` tabs are left: the
 * tab that took its place, else the new last one; -1 with none left. */
export function afterClose(index: number, count: number): number {
  if (count <= 0) return -1;
  return Math.min(Math.max(index, 0), count - 1);
}

/** For each tab, whether a gap is drawn before it: the first closable tab that follows a
 * tab that is not closable, so the closable ones read as a group of their own. */
export function gapBefore(closable: readonly boolean[]): boolean[] {
  return closable.map((one, i) => one && i > 0 && !closable[i - 1]);
}

/** The name of a closable tab's close button, from the tab's own name. */
export function closeName(name: string): string {
  const text = name.trim();
  return text === "" ? "Close" : `Close ${text}`;
}

/**
 * The scroll position that shows a tab whole in the strip's scrolling part, moving it as
 * little as it can: `scroll` as it is when the tab already shows, else so that the tab's
 * near edge meets the view's edge. A tab wider than the view shows from its start. Every
 * length is in the same units, the tab's `start` measured from the scrolled content's start.
 *
 * A new position is a whole pixel, rounded away from the tab: down to show its start, up to
 * show its end. WebKit keeps a scroll position in whole pixels and drops a fraction it is
 * given, so `end - view` of 791.64 would scroll to 791 and leave the tab's last 0.64 px out
 * of sight.
 */
export function scrollToShow(scroll: number, view: number, start: number, width: number): number {
  const end = start + width;
  if (start < scroll || width > view) return Math.max(0, Math.floor(start));
  if (end > scroll + view) return Math.max(0, Math.ceil(end - view));
  return scroll;
}

/**
 * How much of the strip's content, in CSS pixels, may lie out of sight past an edge before
 * that edge fades. An edge fades for more than one pixel hidden; the second pixel allows
 * for the scroll position and the view's and content's widths, which an engine may give
 * in whole pixels (WebKit rounds all three).
 */
export const EDGE_SLACK_PX = 2;

/**
 * Which edges of the strip's scrolling part fade: an edge fades while more than
 * `EDGE_SLACK_PX` of the content lies out of sight past it. `scroll` is the view's scroll
 * position, `view` its width and `content` the scrolled content's width, as the list
 * gives them (`scrollLeft`, `clientWidth`, `scrollWidth`).
 */
export function fadedEdges(scroll: number, view: number, content: number): { before: boolean; after: boolean } {
  return { before: scroll > EDGE_SLACK_PX, after: content - scroll - view > EDGE_SLACK_PX };
}

/** A box on the screen in CSS pixels, as `getBoundingClientRect` gives it. */
export interface Box {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

/**
 * Whether a press that went down on a tab, or on its close button, and came up at (`x`,
 * `y`) off it still counts as a click on it: the pointer came up inside `down`, the box the
 * tab or button had when the press went down. Then the pointer stayed where it was and the
 * tab moved from under it, as when a line drawn above the strip arrives during the press;
 * a pointer dragged off the box before it came up counts for nothing.
 */
export function pressHeld(down: Box, x: number, y: number): boolean {
  return x >= down.left && x <= down.right && y >= down.top && y <= down.bottom;
}
