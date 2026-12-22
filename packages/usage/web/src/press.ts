// A press on a control of the page counts though the control moved from under it. A line
// drawn above the views, as the band is once the limits answer, moves every control below
// it; the browser then sends the click of a press under way to an element around both
// places, and the control hears nothing. The page watches each press here, and sends the
// control its click when the press came up inside the box it went down on and the control
// has moved off that point. A press dragged off that box counts for nothing, and one that
// comes up on its control is left to the browser's own click. The strip's tabs are not
// watched: the strip is ui's.

/** A box on the screen in CSS pixels, as `getBoundingClientRect` gives it. */
export interface Box {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

/** The controls watched. */
const CONTROL = "button, a[href], [role=button]";
/** ui's tab, whose presses the strip answers for. */
const TAB = "moxi-ui-tab";

const inside = (box: Box, x: number, y: number): boolean =>
  x >= box.left && x <= box.right && y >= box.top && y <= box.bottom;

/** Whether a press that came up at (`x`, `y`) stayed while its control moved: the point is
 * inside `down`, the control's box when the press went down, and outside `up`, its box now. */
export function movedAway(down: Box, up: Box, x: number, y: number): boolean {
  return inside(down, x, y) && !inside(up, x, y);
}

/** The control the event is on, or null for none and for one of the strip's tabs. */
function controlOf(event: Event): Element | null {
  const path = event.composedPath().filter((node) => node instanceof Element);
  return path.some((one) => one.localName === TAB) ? null : path.find((one) => one.matches(CONTROL)) ?? null;
}

/** Watches the presses inside `root`; returns what stops it. */
export function keepPresses(root: EventTarget): () => void {
  let press: { control: Element; pointer: number; box: Box } | null = null;
  const down = (event: Event): void => {
    const pointer = event as PointerEvent;
    if (!pointer.isPrimary) return;
    const control = pointer.button === 0 ? controlOf(pointer) : null;
    press = control === null ? null : { control, pointer: pointer.pointerId, box: control.getBoundingClientRect() };
  };
  const up = (event: PointerEvent): void => {
    if (press === null || event.pointerId !== press.pointer) return;
    const { control, box } = press;
    press = null;
    if (event.type !== "pointerup" || !control.isConnected || event.composedPath().includes(control)) return;
    if (!movedAway(box, control.getBoundingClientRect(), event.clientX, event.clientY)) return;
    const { clientX, clientY, ctrlKey, metaKey, shiftKey, altKey } = event;
    control.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, composed: true, detail: 1, view: window,
                                                    clientX, clientY, ctrlKey, metaKey, shiftKey, altKey }));
  };
  root.addEventListener("pointerdown", down);
  window.addEventListener("pointerup", up, true);
  window.addEventListener("pointercancel", up, true);
  return () => {
    root.removeEventListener("pointerdown", down);
    window.removeEventListener("pointerup", up, true);
    window.removeEventListener("pointercancel", up, true);
  };
}
