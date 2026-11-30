// The parts of `<moxi-ui-frame>` that need no document: its event, its widths and the
// words of its back link.

/** The event the frame sends before its pane closes; a page that calls `preventDefault`
 * keeps the pane open. It bubbles out of the page's shadow root and carries no detail. */
export const PANE_CLOSE = "moxi-pane-close";

/** The list's width beside the open pane, in px. */
export const LIST_WIDTH_PX = 432;

/** The pane's width a page sets with the frame's `pane-width-px` attribute: a whole
 * number of px over 0, or null for none (an attribute left out or not such a number). */
export function paneWidth(value: string | null): number | null {
  const text = (value ?? "").trim();
  if (!/^\d{1,5}$/.test(text)) return null;
  const width = Number.parseInt(text, 10);
  return width > 0 ? width : null;
}

/** The window's width at and under which the open pane takes the whole screen, in px. */
export const NARROW_PX = 720;

/** The back link's words on a narrow screen: the list's name after a left angle, or
 * `‹ Back` when the page names none. */
export function backText(back: string | null): string {
  const name = (back ?? "").trim();
  return `‹ ${name === "" ? "Back" : name}`;
}
