// The list keys a page takes with `listKeys()`: `j` and `k` walk the list, Enter reads,
// `o` pops out, `/` goes to find and Escape closes, each calling the page's handler. They
// are read on the document, are quiet while a field is typed in (Escape there leaves the
// field), while the kit's dialog is open (Escape there is the dialog's), while the
// shell's band of pages is open at a phone's width (Escape there is the band's) and while
// a popover shows (Escape there is the popover's), and leave a key with Ctrl, Meta or Alt
// to the browser. Wider than a phone the shown band takes none of them.

import type { ListKey, ListKeyHandlers, ListKeys } from "./client.ts";
import { keyLine, keyMove } from "./keys-model.ts";
import { isPopoverOpen } from "./popover.ts";
import { isBandOpen } from "./shell.ts";

const TEXT_INPUTS = new Set(["text", "search", "email", "url", "tel", "password", "number", "date",
                             "datetime-local", "month", "time", "week"]);

/** Whether `node` is a field the user types in. */
function isField(node: Element): boolean {
  if (node instanceof HTMLTextAreaElement || node instanceof HTMLSelectElement) return true;
  if (node instanceof HTMLInputElement) return TEXT_INPUTS.has(node.type);
  return node instanceof HTMLElement && node.isContentEditable;
}

/** Whether `node` is a control Enter presses of its own. */
function isControl(node: Element): boolean {
  return node instanceof HTMLButtonElement || node instanceof HTMLAnchorElement || node.localName === "summary"
    || (node instanceof HTMLInputElement && !TEXT_INPUTS.has(node.type))
    || node.getAttribute("role") === "button" || node.getAttribute("role") === "link";
}

/** Whether the kit's dialog is open in the document. */
function dialogOpen(): boolean {
  return document.querySelector("moxi-ui-confirm") !== null;
}

/** Starts the keys `on` handles and gives the key line naming them and the function that
 * stops them. */
export function startKeys(on: ListKeyHandlers): ListKeys {
  const given = (Object.keys(on) as ListKey[]).filter((key) => typeof on[key] === "function");
  const listener = (event: KeyboardEvent): void => {
    if (event.defaultPrevented || event.isComposing || dialogOpen() || isBandOpen()
        || isPopoverOpen()) return;
    const target = event.composedPath()[0];
    const focus = target instanceof Element ? target : null;
    const move = keyMove(event, { typing: focus !== null && isField(focus),
                                  onControl: focus !== null && isControl(focus) });
    if (move === null) return;
    if (move === "leave") {
      (focus as HTMLElement).blur();
      return;
    }
    const handler = on[move];
    if (handler === undefined) return;
    event.preventDefault();
    handler();
  };
  document.addEventListener("keydown", listener);
  return { line: keyLine(given), stop: () => document.removeEventListener("keydown", listener) };
}
