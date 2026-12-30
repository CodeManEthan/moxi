// A press on a control of the page counts though the control moved from under it. A line
// drawn above the views, as the band is once the limits answer, moves every control below
// it; the browser then sends the click of a press under way to an element around both
// places, and the control hears nothing. The page watches each press here, and sends the
// control its click when the press came up inside the box it went down on and the control
// has moved off that point, in place of the browser's click around it. A press dragged off
// that box counts for nothing, so does one on a control that is disabled, and one that comes
// up on its control is left to the browser's own click. The strip's tabs are not watched: the
// strip is ui's.

/** A box on the screen in CSS pixels, as `getBoundingClientRect` gives it. */
export interface Box {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

/** The controls watched. */
const CONTROL = "button, a[href], [role=button]";
/** What a disabled control, or a part or component it sits in, matches. */
const DISABLED = ":disabled, [disabled], [aria-disabled=true]";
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

/** Whether `control`, or the component whose shadow tree it is in, is disabled. */
function isDisabled(control: Element): boolean {
  const tree = control.getRootNode();
  return control.matches(DISABLED) || (tree instanceof ShadowRoot && tree.host.matches(DISABLED));
}

/** Keeps the browser's own click of the press that just came up from every listener: the
 * control has had its click, and one on an element around it would count the press twice.
 * That click comes in the same task as the release. */
function dropOwnClick(): void {
  const drop = (event: Event): void => {
    if (!event.isTrusted) return;
    event.stopImmediatePropagation();
    event.preventDefault();
  };
  window.addEventListener("click", drop, true);
  setTimeout(() => window.removeEventListener("click", drop, true), 0);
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
    if (isDisabled(control) || !movedAway(box, control.getBoundingClientRect(), event.clientX, event.clientY)) return;
    const { clientX, clientY, ctrlKey, metaKey, shiftKey, altKey } = event;
    control.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, composed: true, detail: 1, view: window,
                                                    clientX, clientY, ctrlKey, metaKey, shiftKey, altKey }));
    dropOwnClick();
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
