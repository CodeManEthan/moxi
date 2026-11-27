// The parts of `<moxi-ui-frame>` that need no document: its event, its widths and the
// words of its back link.

/** The event the frame sends before its pane closes; a page that calls `preventDefault`
 * keeps the pane open. It bubbles out of the page's shadow root and carries no detail. */
export const PANE_CLOSE = "moxi-pane-close";

/** The list's width beside the open pane, in px. */
export const LIST_WIDTH_PX = 432;

/** The window's width at and under which the open pane takes the whole screen, in px. */
export const NARROW_PX = 720;

/** The back link's words on a narrow screen: the list's name after a left angle, or
 * `‹ Back` when the page names none. */
export function backText(back: string | null): string {
  const name = (back ?? "").trim();
  return `‹ ${name === "" ? "Back" : name}`;
}
