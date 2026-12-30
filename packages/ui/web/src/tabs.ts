// <moxi-ui-tabs> and <moxi-ui-tab>: a strip of tabs, defined by client.js so that every
// page can place it. Like the rail, each is built with DOM calls and styled by one adopted
// stylesheet in its own shadow root.
//
// The strip draws what its tabs carry and decides nothing: each `<moxi-ui-tab>` child is
// one tab, in order, its own children its label. A click on a tab, or Enter or Space on
// it, makes the strip send `moxi-tab-select` with the tab's `key`; a click on a closable
// tab's close button, or Delete on it, sends `moxi-tab-close`. The page sets `selected`
// on the tab it shows and removes the tab it closes.
// A press that goes down on a tab or its close button counts where it comes up off it,
// if the pointer stayed inside the box it went down on: the tab moved, as when a line
// drawn above the strip arrives during the press, and the browser's click goes elsewhere.
// A press dragged off that box first counts for nothing.
//
// The strip is one tab stop, the selected tab (else the first) of the tabs drawn, so
// hiding or showing a tab moves it. The arrow keys move the focus along the tabs drawn,
// wrapping at the ends, and Home and End to the first and the last; moving the focus
// selects nothing. Once a tab closed from the keyboard or its button is gone, the focus
// goes to the tab that took its place.
//
// The tabs scroll sideways when they don't fit, closable tabs first shrinking to their
// narrowest, and the edge with tabs out of sight fades; the `action` slot stays just after
// them and the `end` slot at the right end.
// The strip scrolls to show the selected tab, and the tab the focus moves to, and a wheel
// turned over the tabs scrolls them sideways.

import {
  afterClose, CLOSE_EVENT, closeName, fadedEdges, gapBefore, isCloseKey, isSelectKey, moveTo, pressHeld,
  scrollToShow, SELECT_EVENT, stopIndex, TAB_OBSERVED_ATTRIBUTES,
} from "./tabs-model.ts";
import type { Box } from "./tabs-model.ts";

const STRIP = "moxi-ui-tabs";
const TAB = "moxi-ui-tab";

const TAB_CSS = `
:host { display: flex; flex: none; min-width: 0; }
:host([closable]) { flex: 0 1 auto; min-width: var(--moxi-tab-min, 96px); max-width: var(--moxi-tab-max, 220px); }
:host([hidden]) { display: none; }
*, *::before, *::after { box-sizing: border-box; }
.cell { position: relative; display: flex; align-items: stretch; min-width: 0; width: 100%; }
.cell.gap { margin-left: 9px; }
.cell.gap::before { content: ""; position: absolute; left: -5px; top: 25%; bottom: 25%; width: 1px;
                    background: var(--moxi-border); }
.tab { position: relative; display: flex; align-items: center; min-width: 0; flex: 1 1 auto; padding: 0 12px;
       border: 1px solid var(--moxi-border); border-bottom: 0; border-radius: 4px 4px 0 0;
       font-size: 14px; white-space: nowrap; color: var(--moxi-text-dim); cursor: pointer;
       outline: none; user-select: none; }
:host([closable]) .tab { padding-right: 32px; font-size: var(--moxi-font-size-sm); }
.tab:hover { color: var(--moxi-text); }
.tab:focus-visible { box-shadow: inset 0 0 0 2px var(--moxi-accent); }
.tab[aria-selected="true"] { background: var(--moxi-bg); color: var(--moxi-text); font-weight: 600; }
.cell.selected::after { content: ""; position: absolute; left: 8px; right: 8px; bottom: 0; height: 2px;
                        border-radius: 2px; background: var(--moxi-accent); pointer-events: none; }
.lbl { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.x { position: absolute; right: 6px; top: 50%; transform: translateY(-50%); display: inline-grid; place-items: center;
     width: 20px; height: 20px; margin: 0; padding: 0; border: 0; border-radius: 4px; background: none; font: inherit;
     font-size: 15px; line-height: 1; color: var(--moxi-text-faint); cursor: pointer; }
.x:hover { background: var(--moxi-bg-hover); color: var(--moxi-text); }
.x:focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 0; }
[hidden] { display: none; }
`;

const STRIP_CSS = `
:host { display: block; min-width: 0; }
:host([hidden]) { display: none; }
*, *::before, *::after { box-sizing: border-box; }
.strip { display: flex; align-items: stretch; height: var(--moxi-tabs-height, 40px);
         background: linear-gradient(var(--moxi-border), var(--moxi-border)) bottom / 100% 1px no-repeat; }
.list { display: flex; align-items: stretch; flex: 0 1 auto; min-width: 0; gap: 2px; overflow-x: auto;
        overflow-y: hidden; scrollbar-width: thin; }
/* Where tabs are scrolled out of sight, the edge on that side fades. A mask reads only
   alpha: the fade runs from an opaque token to transparent. */
.list { --fade: 28px; --solid: var(--moxi-bg); }
.list.more-after { mask-image: linear-gradient(to right, var(--solid) calc(100% - var(--fade)), transparent); }
.list.more-before { mask-image: linear-gradient(to left, var(--solid) calc(100% - var(--fade)), transparent); }
.list.more-before.more-after { mask-image: linear-gradient(to right, transparent, var(--solid) var(--fade),
                                                           var(--solid) calc(100% - var(--fade)), transparent); }
.action { display: flex; align-items: center; flex: none; }
.action.empty, .end.empty { display: none; }
.end { display: flex; align-items: center; flex: none; margin-left: auto; padding-left: 16px; }
::slotted(:not(moxi-ui-tab):not([slot])) { display: none; }
`;

/** What the strip tells each of its tabs. */
interface Layout {
  stop: boolean;
  gap: boolean;
}

/** What a tab lets its strip reach. */
interface TabHandle {
  lay(layout: Layout): void;
  /** The element that holds the tab's focus. */
  tab(): HTMLElement;
  /** The close button. */
  close(): HTMLButtonElement;
  /** The tab's name: its `label`, else its text. */
  name(): string;
}

const tabs = new WeakMap<Element, TabHandle>();
const strips = new WeakMap<Element, () => void>();

function keyOf(tab: Element): string | null {
  const key = tab.getAttribute("key");
  return key === null || key.trim() === "" ? null : key;
}

/** Defines `<moxi-ui-tab>` and `<moxi-ui-tabs>` once. */
export function defineTabs(): void {
  if (customElements.get(STRIP)) return;
  let tabSheet: CSSStyleSheet | null = null;
  let stripSheet: CSSStyleSheet | null = null;

  class MoxiTab extends HTMLElement {
    #cell = document.createElement("div");
    #tab = document.createElement("div");
    #close = document.createElement("button");
    #layout: Layout = { stop: false, gap: false };
    #text = new MutationObserver(() => this.#render());

    static get observedAttributes(): string[] {
      return [...TAB_OBSERVED_ATTRIBUTES];
    }

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open", delegatesFocus: true });
      if (tabSheet === null) {
        tabSheet = new CSSStyleSheet();
        tabSheet.replaceSync(TAB_CSS);
      }
      root.adoptedStyleSheets = [tabSheet];
      this.#tab.className = "tab";
      this.#tab.setAttribute("role", "tab");
      const label = document.createElement("span");
      label.className = "lbl";
      label.append(document.createElement("slot"));
      this.#tab.append(label);
      this.#close.type = "button";
      this.#close.className = "x";
      this.#close.tabIndex = -1;
      this.#close.textContent = "×";
      this.#cell.className = "cell";
      this.#cell.append(this.#tab, this.#close);
      root.append(this.#cell);
      tabs.set(this, {
        lay: (layout) => {
          this.#layout = layout;
          this.#render();
        },
        tab: () => this.#tab,
        close: () => this.#close,
        name: () => this.#name(),
      });
      this.#render();
    }

    connectedCallback(): void {
      this.#text.observe(this, { childList: true, characterData: true, subtree: true });
      this.#changed();
    }

    disconnectedCallback(): void {
      this.#text.disconnect();
    }

    attributeChangedCallback(): void {
      this.#changed();
    }

    /** Draws again: through the strip when the tab is in one, since its tab stop may move. */
    #changed(): void {
      const relayout = this.parentElement === null ? undefined : strips.get(this.parentElement);
      if (relayout !== undefined) relayout();
      else this.#render();
    }

    #name(): string {
      const label = this.getAttribute("label");
      if (label !== null && label.trim() !== "") return label;
      return (this.textContent ?? "").replace(/\s+/g, " ").trim();
    }

    #render(): void {
      const selected = this.hasAttribute("selected");
      const closable = this.hasAttribute("closable");
      this.#cell.className = ["cell", selected ? "selected" : "", this.#layout.gap ? "gap" : ""]
        .filter((name) => name !== "").join(" ");
      this.#tab.setAttribute("aria-selected", selected ? "true" : "false");
      this.#tab.tabIndex = this.#layout.stop ? 0 : -1;
      const label = this.getAttribute("label");
      if (label === null || label.trim() === "") this.#tab.removeAttribute("aria-label");
      else this.#tab.setAttribute("aria-label", label);
      this.#close.hidden = !closable;
      this.#close.setAttribute("aria-label", closeName(this.#name()));
    }
  }

  class MoxiTabs extends HTMLElement {
    #list = document.createElement("div");
    #action = document.createElement("div");
    #end = document.createElement("div");
    #slot = document.createElement("slot");
    #shown: Element | null = null;
    /** A close the strip sent and the page hasn't carried out yet. */
    #closing: { index: number; count: number; focused: boolean } | null = null;
    /** A press down on a tab that hasn't come up: the tab, whether on its close button,
     * the pointer, and the box it went down on. */
    #press: { tab: HTMLElement; close: boolean; pointer: number; box: Box } | null = null;
    /** Whether a press that came up off its tab has just acted, until the browser's own
     * click, which may follow in the same task, is past. */
    #acted = false;

    static get observedAttributes(): string[] {
      return ["label"];
    }

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      if (stripSheet === null) {
        stripSheet = new CSSStyleSheet();
        stripSheet.replaceSync(STRIP_CSS);
      }
      root.adoptedStyleSheets = [stripSheet];
      this.#list.className = "list";
      this.#list.setAttribute("role", "tablist");
      this.#list.append(this.#slot);
      const actionSlot = document.createElement("slot");
      actionSlot.name = "action";
      this.#action.className = "action";
      this.#action.append(actionSlot);
      const endSlot = document.createElement("slot");
      endSlot.name = "end";
      this.#end.className = "end";
      this.#end.append(endSlot);
      const strip = document.createElement("div");
      strip.className = "strip";
      strip.append(this.#list, this.#action, this.#end);
      root.append(strip);
      strips.set(this, () => this.#layout());
      this.#slot.addEventListener("slotchange", () => this.#layout());
      for (const [slot, box] of [[actionSlot, this.#action], [endSlot, this.#end]] as const) {
        const fill = (): void => {
          box.classList.toggle("empty", slot.assignedNodes().length === 0);
        };
        slot.addEventListener("slotchange", fill);
        fill();
      }
      this.addEventListener("pointerdown", (event) => this.#down(event));
      this.addEventListener("click", (event) => this.#click(event));
      this.addEventListener("keydown", (event) => this.#key(event));
      this.#list.addEventListener("wheel", (event) => this.#wheel(event), { passive: false });
      this.#list.addEventListener("scroll", () => this.#edges());
      new ResizeObserver(() => {
        this.#show(this.#selected());
        this.#edges();
      }).observe(this.#list);
    }

    connectedCallback(): void {
      this.#layout();
    }

    attributeChangedCallback(): void {
      const label = this.getAttribute("label");
      if (label === null || label.trim() === "") this.#list.removeAttribute("aria-label");
      else this.#list.setAttribute("aria-label", label);
    }

    #tabs(): HTMLElement[] {
      return [...this.children].filter((node): node is HTMLElement =>
        node.localName === TAB && !node.hasAttribute("hidden") && !node.hasAttribute("slot"));
    }

    #selected(): HTMLElement | null {
      return this.#tabs().find((tab) => tab.hasAttribute("selected")) ?? null;
    }

    /** Hands each tab drawn its tab stop and gap, and every other tab neither, moves the
     * focus on after a close, and shows a newly selected tab. */
    #layout(): void {
      const children = this.#tabs();
      const stop = stopIndex(children.map((tab) => tab.hasAttribute("selected")));
      const gaps = gapBefore(children.map((tab) => tab.hasAttribute("closable")));
      for (const tab of this.children) {
        if (!children.includes(tab as HTMLElement)) tabs.get(tab)?.lay({ stop: false, gap: false });
      }
      children.forEach((tab, i) => tabs.get(tab)?.lay({ stop: i === stop, gap: gaps[i] }));
      const closing = this.#closing;
      if (closing !== null && children.length < closing.count) {
        this.#closing = null;
        const next = afterClose(closing.index, children.length);
        if (closing.focused && next >= 0) this.#focus(children[next]);
      }
      const selected = stop >= 0 && children[stop].hasAttribute("selected") ? children[stop] : null;
      if (selected !== this.#shown) {
        this.#shown = selected;
        this.#show(selected);
      }
    }

    /** The tab the event began in, and whether it began on its close button. */
    #target(event: Event): { tab: HTMLElement; index: number; close: boolean } | null {
      const path = event.composedPath();
      const children = this.#tabs();
      for (const [index, tab] of children.entries()) {
        const handle = tabs.get(tab);
        if (handle === undefined) continue;
        if (!handle.close().hidden && path.includes(handle.close())) return { tab, index, close: true };
        if (path.includes(handle.tab())) return { tab, index, close: false };
      }
      return null;
    }

    #down(event: PointerEvent): void {
      this.#press = null;
      this.#acted = false;
      if (event.button !== 0 || !event.isPrimary) return;
      const target = this.#target(event);
      const handle = target === null ? undefined : tabs.get(target.tab);
      if (target === null || handle === undefined) return;
      const box = (target.close ? handle.close() : handle.tab()).getBoundingClientRect();
      this.#press = { tab: target.tab, close: target.close, pointer: event.pointerId, box };
      addEventListener("pointerup", this.#up, { capture: true });
      addEventListener("pointercancel", this.#up, { capture: true });
    }

    /** A press came up. On what it went down on, the browser's click that follows acts.
     * Off it, the strip acts itself when the pointer came up inside the box the press went
     * down on, and the tab is still in the strip. */
    #up = (event: PointerEvent): void => {
      const press = this.#press;
      if (press === null || event.pointerId !== press.pointer) return;
      this.#press = null;
      removeEventListener("pointerup", this.#up, { capture: true });
      removeEventListener("pointercancel", this.#up, { capture: true });
      if (event.type !== "pointerup") return;
      const index = this.#tabs().indexOf(press.tab);
      const target = this.#target(event);
      if (index < 0 || (target?.tab === press.tab && target.close === press.close)) return;
      if (!pressHeld(press.box, event.clientX, event.clientY)) return;
      if (press.close && tabs.get(press.tab)?.close().hidden !== false) return;
      this.#acted = true;
      setTimeout(() => { this.#acted = false; }, 0);
      if (press.close) this.#sendClose(press.tab, index);
      else this.#send(SELECT_EVENT, press.tab);
    };

    #click(event: MouseEvent): void {
      if (this.#acted) return;
      this.#closing = null;
      const target = this.#target(event);
      if (target === null) return;
      if (target.close) this.#sendClose(target.tab, target.index);
      else this.#send(SELECT_EVENT, target.tab);
    }

    #key(event: KeyboardEvent): void {
      this.#closing = null;
      const target = this.#target(event);
      if (target === null || target.close) return;
      const children = this.#tabs();
      const next = moveTo(event, target.index, children.length);
      if (next !== null) {
        event.preventDefault();
        this.#focus(children[next]);
        return;
      }
      if (event.key === "Enter" || event.key === " ") {
        // Space is taken from the page, so it does not scroll; a key held down or held
        // with a modifier sends nothing.
        event.preventDefault();
        if (isSelectKey(event)) this.#send(SELECT_EVENT, target.tab);
        return;
      }
      if (target.tab.hasAttribute("closable") && isCloseKey(event)) {
        event.preventDefault();
        this.#sendClose(target.tab, target.index);
      }
    }

    #wheel(event: WheelEvent): void {
      const scroll = this.#list;
      if (scroll.scrollWidth <= scroll.clientWidth) return;
      if (Math.abs(event.deltaY) <= Math.abs(event.deltaX)) return;
      event.preventDefault();
      scroll.scrollLeft += event.deltaY;
    }

    /** Marks the sides with tabs scrolled out of sight, which fade. */
    #edges(): void {
      const list = this.#list;
      const { before, after } = fadedEdges(list.scrollLeft, list.clientWidth, list.scrollWidth);
      list.classList.toggle("more-before", before);
      list.classList.toggle("more-after", after);
    }

    #focus(tab: HTMLElement): void {
      tabs.get(tab)?.tab().focus();
      this.#show(tab);
    }

    /** Scrolls the strip, as little as it can, so that `tab` shows whole. */
    #show(tab: HTMLElement | null): void {
      if (tab === null || !tab.isConnected) return;
      const scroll = this.#list;
      const view = scroll.getBoundingClientRect();
      const box = tab.getBoundingClientRect();
      if (view.width === 0 || box.width === 0) return;
      const start = box.left - view.left + scroll.scrollLeft;
      scroll.scrollLeft = scrollToShow(scroll.scrollLeft, view.width, start, box.width);
    }

    #sendClose(tab: HTMLElement, index: number): void {
      this.#closing = { index, count: this.#tabs().length, focused: tab.matches(":focus-within") };
      this.#send(CLOSE_EVENT, tab);
    }

    #send(name: string, tab: HTMLElement): void {
      this.dispatchEvent(new CustomEvent(name, { bubbles: true, composed: true, detail: { key: keyOf(tab) } }));
    }
  }

  customElements.define(TAB, MoxiTab);
  customElements.define(STRIP, MoxiTabs);
}
