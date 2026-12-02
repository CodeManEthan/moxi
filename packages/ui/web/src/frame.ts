// <moxi-ui-frame>: a list and the pane that reads one thing beside it, defined by
// client.js so that every page can place it. Like the row, it is built with DOM calls and
// text nodes and styled by one adopted stylesheet in its own shadow root.
//
// The default slot holds the list; the `pane` slot holds what the pane reads. At rest the
// list takes the frame's full width and the pane is not drawn. `show(from)` opens the
// pane from any control, a list's selection or a button alike: the list narrows to one
// column of `LIST_WIDTH_PX` at the left and the pane takes the rest of the frame, at the
// right of the shell's page column, holding to the top of the window while the page
// scrolls under it, and scrolling on its own. A page that sets `pane-width-px` gives the
// pane that width and the list the rest, while the list keeps at least as much as the
// pane; in a frame narrower than twice that width the two share it evenly. At `NARROW_PX` and under, the open pane takes the list's place at the full
// width, with a back link first, `‹ ` and the frame's `back` words. It stands under the
// shell's top line and the lines under it (the phone's reads-only line, a notice), which
// stay in view, and the window scrolls to the page's top; the list leaves the tab order
// and the accessibility tree until the pane closes, and then its scroll comes back. The
// host carries `open` while the pane is open, so the page can lay its list out for the
// narrow column; a page that draws anything above the frame hides it on a narrow screen
// while the pane is open.
//
// `requestClose()` is the close signal, for the back link, Escape and a page's own Close:
// it sends `PANE_CLOSE`, and the pane closes unless the page prevents it. `hide()` closes
// it without asking. When the pane closes, the focus goes back to the control that opened
// it, if it is still in the page. `label` names the pane for a screen reader.
//
// In the shell's window form (a pop-out) the host carries `windowed`: the open pane is the
// page alone, at the full width, with no back link, and its `label` is the item the
// window form's line names.

import type { FrameElement } from "./client.ts";
import { backText, LIST_WIDTH_PX, NARROW_PX, PANE_CLOSE, paneWidth } from "./frame-model.ts";
import { setWindowItem } from "./shell.ts";
import { where } from "./window-model.ts";

const TAG = "moxi-ui-frame";

const CSS = `
:host { display: block; min-width: 0; }
:host([hidden]) { display: none; }
*, *::before, *::after { box-sizing: border-box; }
.list { min-width: 0; }
.pane { display: none; }
:host([open]) .frame { display: grid; grid-template-columns: ${LIST_WIDTH_PX}px minmax(0, 1fr); align-items: start; }
:host([open]) .frame.sized { grid-template-columns: minmax(0, 1fr) min(var(--pane-width), 50%); }
:host([open]) .list { padding-right: 20px; }
:host([open]) .pane {
  display: block; position: sticky; top: 0; max-height: 100vh; min-width: 0; overflow: auto;
  padding: 20px 28px 48px; border-left: 1px solid var(--moxi-border-strong); background: var(--moxi-bg-raised);
  color: var(--moxi-text); overflow-wrap: anywhere;
}
.pane:focus { outline: none; }
.back {
  display: none; margin: 0 0 10px; padding: 0; border: 0; background: none; color: var(--moxi-text-dim);
  font: inherit; font-size: 15px; cursor: pointer;
}
.back:hover { color: var(--moxi-text); }
.back:focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
@media (max-width: ${NARROW_PX}px) {
  :host([open]) .frame { display: block; }
  :host([open]) .list { display: none; }
  :host([open]) .pane {
    position: static; max-height: none; overflow: visible; padding: 0 0 40px; border: 0; background: none;
  }
  :host([open]) .back { display: inline-block; }
}
:host([windowed][open]) .frame { display: block; }
:host([windowed][open]) .list { display: none; }
:host([windowed][open]) .pane {
  position: static; max-height: none; overflow: visible; padding: 0; border: 0; background: none;
}
:host([windowed][open]) .back { display: none; }
`;

function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  node.className = cls;
  return node;
}

/** Whether the window is at the width where the open pane takes the list's place. */
function narrow(): boolean {
  return matchMedia(`(max-width: ${NARROW_PX}px)`).matches;
}

/** Defines `<moxi-ui-frame>` once. */
export function defineFrame(): void {
  if (customElements.get(TAG)) return;
  let sheet: CSSStyleSheet | null = null;

  class MoxiFrame extends HTMLElement implements FrameElement {
    static observedAttributes = ["back", "label", "pane-width-px"];
    #grid: HTMLElement | null = null;
    #back: HTMLButtonElement | null = null;
    #pane: HTMLElement | null = null;
    #from: Element | null = null;
    #listScroll: number | null = null;

    connectedCallback(): void {
      if (this.shadowRoot !== null) return;
      const root = this.attachShadow({ mode: "open" });
      if (sheet === null) {
        sheet = new CSSStyleSheet();
        sheet.replaceSync(CSS);
      }
      root.adoptedStyleSheets = [sheet];
      const frame = el("div", "frame");
      const list = el("div", "list");
      list.append(document.createElement("slot"));
      const pane = el("aside", "pane");
      pane.tabIndex = -1;
      const back = el("button", "back");
      back.type = "button";
      back.dataset.part = "back";
      back.addEventListener("click", () => this.requestClose());
      const slot = document.createElement("slot");
      slot.name = "pane";
      pane.append(back, slot);
      frame.append(list, pane);
      root.append(frame);
      this.#grid = frame;
      this.#back = back;
      this.#pane = pane;
      this.toggleAttribute("windowed", where(location.pathname)?.windowed === true);
      this.#draw();
    }

    disconnectedCallback(): void {
      if (this.hasAttribute("windowed") && this.hasAttribute("open")) setWindowItem(null);
    }

    attributeChangedCallback(): void {
      this.#draw();
    }

    #draw(): void {
      if (this.#grid === null || this.#back === null || this.#pane === null) return;
      this.#back.textContent = backText(this.getAttribute("back"));
      const width = paneWidth(this.getAttribute("pane-width-px"));
      this.#grid.classList.toggle("sized", width !== null);
      if (width === null) this.#grid.style.removeProperty("--pane-width");
      else this.#grid.style.setProperty("--pane-width", `${width}px`);
      const label = this.getAttribute("label");
      if (label) this.#pane.setAttribute("aria-label", label);
      else this.#pane.removeAttribute("aria-label");
      if (this.hasAttribute("windowed")) setWindowItem(this.hasAttribute("open") ? label : null);
    }

    show(from: Element | null = null): void {
      if (from !== null) this.#from = from;
      if (this.hasAttribute("open")) return;
      // On a narrow screen the pane takes the list's place, read from the top of the
      // page; the list's scroll comes back when it closes.
      this.#listScroll = narrow() && !this.hasAttribute("windowed") ? scrollY : null;
      this.toggleAttribute("open", true);
      this.#draw();
      if (this.#listScroll !== null) scrollTo(scrollX, 0);
      // An explicit open takes the focus into the pane, so a narrow screen's reader starts
      // there; a pane already open is not moved.
      if (from !== null) this.#pane?.focus({ preventScroll: true });
    }

    requestClose(): boolean {
      if (!this.hasAttribute("open")) return true;
      const asked = new Event(PANE_CLOSE, { bubbles: true, composed: true, cancelable: true });
      if (!this.dispatchEvent(asked)) return false;
      this.hide();
      return true;
    }

    hide(): void {
      if (!this.hasAttribute("open")) return;
      const back = this.#from;
      this.#from = null;
      this.toggleAttribute("open", false);
      this.#draw();
      if (this.#listScroll !== null) scrollTo(scrollX, this.#listScroll);
      this.#listScroll = null;
      if (back instanceof HTMLElement && back.isConnected) back.focus({ preventScroll: true });
    }
  }

  customElements.define(TAG, MoxiFrame);
}
