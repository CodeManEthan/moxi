// A press that counts though the page moved under it. A browser clicks a control only when
// the press starts and ends on it, so a control that something above pushes away between
// the two gets no click. `keepPresses` gives it one: when the page moved the control and
// the pointer stayed where it was pressed. It changes nothing for any other press: one that
// ends on its control, one that slides off a control that didn't move, a drag, or a touch,
// whose release belongs to the control it started on.

/** How far the pointer may move between press and release and still press what it started on. */
const STILL_PX = 8;

interface Press {
  control: HTMLElement;
  x: number;
  y: number;
  /** Where the control stood when it was pressed. */
  left: number;
  top: number;
}

function controlOf(event: PointerEvent): HTMLElement | null {
  const found = event.composedPath().find((node) => node instanceof HTMLElement && node.matches("a[href], button"));
  return (found as HTMLElement | undefined) ?? null;
}

/** Whether the page moved `press`'s control from under a pointer that stayed. */
function movedAway(press: Press, event: PointerEvent): boolean {
  if (!press.control.isConnected || event.composedPath().includes(press.control)) return false;
  if (Math.hypot(event.clientX - press.x, event.clientY - press.y) > STILL_PX) return false;
  const now = press.control.getBoundingClientRect();
  return now.left !== press.left || now.top !== press.top;
}

/** Clicks a link or a button under `root` that a plain press started on and the page moved
 * before the release. */
export function keepPresses(root: HTMLElement): void {
  let last: AbortController | null = null;
  root.addEventListener("pointerdown", (event) => {
    last?.abort();
    if (!event.isPrimary || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const control = controlOf(event);
    if (control === null) return;
    const { left, top } = control.getBoundingClientRect();
    const press: Press = { control, x: event.clientX, y: event.clientY, left, top };
    const ended = new AbortController();
    last = ended;
    // On the window: what is under the pointer by then may be outside `root`.
    addEventListener("pointerup", (up) => {
      ended.abort();
      // After the browser's own click, which goes to what holds both ends of the press.
      if (movedAway(press, up)) setTimeout(() => control.click());
    }, { signal: ended.signal });
    addEventListener("pointercancel", () => ended.abort(), { signal: ended.signal });
  });
}
