// `toast()`'s stack: short lines at the window's bottom left that say what just happened,
// built with DOM calls and text nodes in one `<moxi-ui-toasts>` host with its own shadow
// root, which the first toast adds to the document.
//
// A toast is its text, with each run between backticks drawn as code, and at most one
// action whose words and handler the page gives (`Undo`, `Show`). Pressing the action
// runs its handler once and takes the toast away. Toasts stack upward, the newest at the
// bottom, up to `TOAST_MAX`; a new one past that sends the oldest away. Each leaves on its
// own timer, `TOAST_MS` from when it shows, and stays while the pointer is over it or the
// focus is in it, its timer starting again when both have left. A page may raise a toast
// at any time, not only after the user's own act.

import type { ToastAction, ToastHandle } from "./client.ts";
import { crowdedOut, TOAST_MAX, TOAST_MS } from "./toast-model.ts";
import { spans } from "./gateway-model.ts";

const TAG = "moxi-ui-toasts";

const CSS = `
:host { position: fixed; z-index: 30; left: 32px; bottom: 20px; display: flex; flex-direction: column;
        align-items: flex-start; gap: 8px; max-width: min(720px, calc(100vw - 64px)); pointer-events: none; }
*, *::before, *::after { box-sizing: border-box; }
.toast {
  display: flex; gap: 14px; align-items: baseline; max-width: 100%; padding: 10px 14px; pointer-events: auto;
  border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius); background: var(--moxi-text);
  color: var(--moxi-bg); font-family: var(--moxi-font-sans); font-size: 13px; line-height: 18px;
}
.said { min-width: 0; overflow-wrap: anywhere; }
code { font-family: var(--moxi-font-mono); font-size: 12px; }
button {
  flex: none; padding: 0; border: 0; background: none; color: inherit; font: inherit; font-weight: 700;
  text-decoration: underline; cursor: pointer;
}
button:focus-visible { outline: 2px solid var(--moxi-bg); outline-offset: 2px; }
@media (max-width: 720px) {
  :host { left: 16px; right: 16px; bottom: 16px; max-width: none; }
}
`;

interface Shown {
  node: HTMLElement;
  timer: ReturnType<typeof setTimeout> | undefined;
  close(): void;
}

let host: HTMLElement | null = null;
let stack: HTMLElement | null = null;
const shown: Shown[] = [];

function stackRoot(): HTMLElement {
  if (host !== null && stack !== null && host.isConnected) return stack;
  host = document.createElement(TAG);
  const root = host.attachShadow({ mode: "open" });
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(CSS);
  root.adoptedStyleSheets = [sheet];
  // The stack is the live region, so each toast added is read out once.
  stack = document.createElement("div");
  stack.setAttribute("role", "status");
  stack.setAttribute("aria-live", "polite");
  stack.style.display = "contents";
  root.append(stack);
  document.body.append(host);
  return stack;
}

/** Shows a toast saying `text`, with `action` when given, and gives its handle. */
export function showToast(text: string, action: ToastAction | null): ToastHandle {
  for (const old of crowdedOut(shown, TOAST_MAX)) old.close();
  const node = document.createElement("div");
  node.className = "toast";
  node.dataset.part = "toast";
  const said = document.createElement("span");
  said.className = "said";
  for (const part of spans(text)) {
    if (part.code) {
      const code = document.createElement("code");
      code.textContent = part.text;
      said.append(code);
    } else {
      said.append(part.text);
    }
  }
  node.append(said);
  let pointed = false;
  let focused = false;
  const entry: Shown = {
    node,
    timer: undefined,
    close: () => {
      clearTimeout(entry.timer);
      const position = shown.indexOf(entry);
      if (position >= 0) shown.splice(position, 1);
      node.remove();
    },
  };
  const arm = (): void => {
    clearTimeout(entry.timer);
    entry.timer = pointed || focused ? undefined : setTimeout(entry.close, TOAST_MS);
  };
  if (action !== null) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = action.label;
    let pressed = false;
    button.addEventListener("click", () => {
      if (pressed) return;
      pressed = true;
      entry.close();
      action.run();
    });
    node.append(button);
  }
  node.addEventListener("pointerenter", () => { pointed = true; arm(); });
  node.addEventListener("pointerleave", () => { pointed = false; arm(); });
  node.addEventListener("focusin", () => { focused = true; arm(); });
  node.addEventListener("focusout", (event) => {
    if (event.relatedTarget instanceof Node && node.contains(event.relatedTarget)) return;
    focused = false;
    arm();
  });
  stackRoot().append(node);
  shown.push(entry);
  arm();
  return { close: entry.close };
}
