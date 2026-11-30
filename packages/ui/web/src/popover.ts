// <moxi-ui-popover>: a box of the page's own content that hangs beside a control, defined
// by client.js so that every page can place it. Like the rail, it is built with DOM calls
// and styled by one adopted stylesheet in its own shadow root.
//
// It shows while it is in the document, and decides nothing: its children are its content,
// `anchor` the element it hangs from and `line` the box it must not cover. It goes under
// the line, else over it, else beside the anchor, kept inside the window, and goes again
// whenever its size, the window's size or any scroll moves it. Escape, or a press outside
// it and its anchor, makes it send `moxi-popover-close` with the reason; the page removes it.
// It moves no focus: where the focus goes on close is the page's.
//
// The popovers in the document, wherever their shadow root, are kept here while connected,
// so the list keys stay quiet while one shows.

import { placePopover, POPOVER_CLOSE_EVENT, revealBy } from "./popover-model.ts";
import type { Box, CloseReason } from "./popover-model.ts";

const TAG = "moxi-ui-popover";

const connected = new Set<HTMLElement>();

/** Whether a popover shows in the document (one that is `hidden` does not), which then
 * takes the list keys: Escape is the popover's alone. */
export function isPopoverOpen(): boolean {
  for (const popover of connected) if (!popover.hidden) return true;
  return false;
}

const CSS = `
:host { position: fixed; z-index: 10; top: -9999px; left: 0; display: block; box-sizing: border-box;
        width: var(--moxi-popover-width, 460px); max-width: calc(100vw - 12px);
        max-height: var(--moxi-popover-height, min(70vh, 640px)); overflow: auto;
        background: var(--moxi-bg-raised); color: var(--moxi-text);
        border: 1px solid var(--moxi-border-strong); border-radius: 10px;
        box-shadow: 0 10px 30px var(--moxi-border-strong); }
:host([hidden]) { display: none; }
`;

function boxOf(element: Element): Box {
  const rect = element.getBoundingClientRect();
  return { top: rect.top, left: rect.left, width: rect.width, height: rect.height };
}

/** Defines `<moxi-ui-popover>` once. */
export function definePopover(): void {
  if (customElements.get(TAG)) return;
  let sheet: CSSStyleSheet | null = null;

  class MoxiPopover extends HTMLElement {
    #anchor: Element | null = null;
    #line: Element | null = null;
    #size = new ResizeObserver(() => this.place());

    static get observedAttributes(): string[] {
      return ["label"];
    }

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      if (sheet === null) {
        sheet = new CSSStyleSheet();
        sheet.replaceSync(CSS);
      }
      root.adoptedStyleSheets = [sheet];
      root.append(document.createElement("slot"));
    }

    /** The element the popover hangs from; null leaves it out of sight. */
    get anchor(): Element | null {
      return this.#anchor;
    }

    set anchor(element: Element | null) {
      this.#anchor = element;
      this.place();
    }

    /** The box it must not cover, such as the anchor's row; null is the anchor itself. */
    get line(): Element | null {
      return this.#line;
    }

    set line(element: Element | null) {
      this.#line = element;
      this.place();
    }

    connectedCallback(): void {
      if (!this.hasAttribute("role")) this.setAttribute("role", "dialog");
      connected.add(this);
      this.#size.observe(this);
      window.addEventListener("resize", this.#onMove);
      window.addEventListener("scroll", this.#onMove, true);
      window.addEventListener("keydown", this.#onKey);
      window.addEventListener("pointerdown", this.#onPress, true);
      this.place();
    }

    disconnectedCallback(): void {
      connected.delete(this);
      this.#size.disconnect();
      window.removeEventListener("resize", this.#onMove);
      window.removeEventListener("scroll", this.#onMove, true);
      window.removeEventListener("keydown", this.#onKey);
      window.removeEventListener("pointerdown", this.#onPress, true);
    }

    attributeChangedCallback(): void {
      const label = this.getAttribute("label");
      if (label === null || label.trim() === "") this.removeAttribute("aria-label");
      else this.setAttribute("aria-label", label);
    }

    /** Places it beside its anchor, as the window is now. */
    place(): void {
      const anchor = this.#anchor;
      if (!this.isConnected || anchor === null || !anchor.isConnected) {
        this.style.setProperty("top", "-9999px");
        this.style.setProperty("left", "0px");
        return;
      }
      const line = this.#line !== null && this.#line.isConnected ? this.#line : anchor;
      const at = placePopover(boxOf(anchor), boxOf(line), { width: this.offsetWidth, height: this.offsetHeight },
                              { width: window.innerWidth, height: window.innerHeight });
      this.style.setProperty("top", `${at.top}px`);
      this.style.setProperty("left", `${at.left}px`);
    }

    /** Scrolls the window, when its anchor is near the foot or under the top edge, so that
     * it opens under its line at its height now; then places it. */
    reveal(): void {
      const anchor = this.#anchor;
      if (anchor === null || !anchor.isConnected) return;
      const by = revealBy(boxOf(anchor), this.offsetHeight, window.innerHeight);
      if (by !== 0) window.scrollBy(0, by);
      this.place();
    }

    #onMove = (): void => this.place();

    #onKey = (event: KeyboardEvent): void => {
      if (event.key !== "Escape" || event.defaultPrevented || this.hidden) return;
      if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      event.preventDefault();
      this.#send("escape");
    };

    #onPress = (event: PointerEvent): void => {
      if (this.hidden) return;
      const path = event.composedPath();
      if (path.includes(this) || (this.#anchor !== null && path.includes(this.#anchor))) return;
      this.#send("outside");
    };

    #send(reason: CloseReason): void {
      this.dispatchEvent(new CustomEvent(POPOVER_CLOSE_EVENT, { bubbles: true, composed: true, detail: { reason } }));
    }
  }

  customElements.define(TAG, MoxiPopover);
}
