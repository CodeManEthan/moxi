// The parts of `<moxi-ui-popover>` that need no document: the event it sends and why,
// where it goes beside its anchor, and how far the window scrolls so it opens under it.

/** The event the popover sends for Escape, or for a press outside it and its anchor. */
export const POPOVER_CLOSE_EVENT = "moxi-popover-close";

/** Why the popover asks to close: Escape, or a press outside it and its anchor. */
export type CloseReason = "escape" | "outside";

/** A box in the window's coordinates, in px. */
export interface Box {
  top: number;
  left: number;
  width: number;
  height: number;
}

/** How far a popover stands off its anchor, and off the window's edge, in px. */
export const GAP_PX = 6;

/**
 * Where a popover goes, in the window's coordinates: under its line, else over it, else
 * beside the anchor, never over the line itself; centred on the anchor and kept inside the
 * window's width. `line` is the box it must not cover, the anchor's own box when nothing
 * wider is given; `size` the popover's.
 */
export function placePopover(anchor: Box, line: Box, size: { width: number; height: number },
                             view: { width: number; height: number }): { top: number; left: number } {
  const left = Math.min(Math.max(anchor.left + anchor.width / 2 - size.width / 2, GAP_PX),
                        Math.max(GAP_PX, view.width - size.width - GAP_PX));
  const under = line.top + line.height + GAP_PX;
  if (under + size.height <= view.height) return { top: under, left };
  const over = line.top - GAP_PX - size.height;
  if (over >= 0) return { top: over, left };
  const top = Math.min(Math.max(GAP_PX, view.height - size.height - GAP_PX),
                       Math.max(GAP_PX, anchor.top + anchor.height / 2 - size.height / 2));
  const right = anchor.left + anchor.width + GAP_PX;
  if (right + size.width <= view.width) return { top, left: right };
  return { top, left: Math.max(GAP_PX, anchor.left - GAP_PX - size.width) };
}

/** Where an anchor near the window's foot, or under its top edge, is scrolled to: this far
 * from the top, so its popover opens under it. */
export const REVEAL_TOP_PX = 150;
/** The window's top band an anchor is scrolled out of. */
export const REVEAL_EDGE_PX = 60;

/** How far to scroll the window, for `scrollBy`, so a popover of `height` opens under its
 * anchor: 0 when it has the room already. */
export function revealBy(anchor: Box, height: number, viewHeight: number): number {
  const short = anchor.top + anchor.height + GAP_PX + height > viewHeight || anchor.top < REVEAL_EDGE_PX;
  return short ? Math.round(anchor.top - REVEAL_TOP_PX) : 0;
}
