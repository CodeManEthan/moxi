// <moxi-ui-switch> and <moxi-ui-segment>: a segmented switch, one choice of a few, defined
// by client.js so that every page can place it. The switch is styled by one adopted
// stylesheet in its own shadow root; its segments are drawn through it.
//
// The switch draws what it carries and decides nothing: each `<moxi-ui-segment>` child is
// one choice, in order, its `value` what it stands for and its own children its words. The
// segment whose value is the switch's `value` is the chosen one, outlined in the accent. A
// click on another segment, or Space or Enter on it, makes the switch send
// `moxi-switch-change` with that `value`; the page sets the switch's `value`.
//
// It is a radio group to assistive tech and one tab stop, the chosen segment (else the
// first). The arrow keys step the choice, wrapping at the ends, and Home and End go to the
// first and the last, as a radio group's do: each moves the focus and sends the change.

import { isSelectKey } from "./tabs-model.ts";
import { pickOf, stepTo, stopOf, SWITCH_CHANGE_EVENT } from "./switch-model.ts";

const SWITCH = "moxi-ui-switch";
const SEGMENT = "moxi-ui-segment";

const CSS = `
:host { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 0; border: 1px solid var(--moxi-border);
        border-radius: var(--moxi-radius); font-size: 13px; line-height: 1; }
:host([hidden]) { display: none; }
::slotted(moxi-ui-segment) { display: inline-block; padding: 5px 7px; border: 1px solid transparent;
                             border-radius: var(--moxi-radius); color: var(--moxi-text-dim); cursor: pointer;
                             white-space: nowrap; outline: none; user-select: none; }
::slotted(moxi-ui-segment:hover) { color: var(--moxi-text); }
::slotted(moxi-ui-segment[aria-checked="true"]) { color: var(--moxi-text); border-color: var(--moxi-accent); }
::slotted(moxi-ui-segment:focus-visible) { box-shadow: 0 0 0 1px var(--moxi-accent); }
::slotted(moxi-ui-segment[aria-disabled="true"]) { cursor: default; }
::slotted(moxi-ui-segment[aria-disabled="true"]:hover) { color: var(--moxi-text-dim); }
::slotted(moxi-ui-segment[aria-disabled="true"][aria-checked="true"]:hover) { color: var(--moxi-text); }
::slotted(moxi-ui-segment[hidden]) { display: none; }
::slotted(:not(moxi-ui-segment)) { display: none; }
`;

const switches = new WeakMap<Element, () => void>();

function valueOf(element: Element): string | null {
  return element.getAttribute("value");
}

/** Defines `<moxi-ui-segment>` and `<moxi-ui-switch>` once. */
export function defineSwitch(): void {
  if (customElements.get(SWITCH)) return;
  let sheet: CSSStyleSheet | null = null;

  class MoxiSegment extends HTMLElement {
    static get observedAttributes(): string[] {
      return ["value", "hidden"];
    }

    connectedCallback(): void {
      if (!this.hasAttribute("role")) this.setAttribute("role", "radio");
      this.#changed();
    }

    attributeChangedCallback(): void {
      this.#changed();
    }

    /** Draws again through its switch, since the chosen segment and the tab stop may move. */
    #changed(): void {
      const relayout = this.parentElement === null ? undefined : switches.get(this.parentElement);
      relayout?.();
    }
  }

  class MoxiSwitch extends HTMLElement {
    static get observedAttributes(): string[] {
      return ["value", "label", "disabled"];
    }

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      if (sheet === null) {
        sheet = new CSSStyleSheet();
        sheet.replaceSync(CSS);
      }
      root.adoptedStyleSheets = [sheet];
      const slot = document.createElement("slot");
      slot.addEventListener("slotchange", () => this.#layout());
      root.append(slot);
      switches.set(this, () => this.#layout());
      this.addEventListener("click", (event) => this.#click(event));
      this.addEventListener("keydown", (event) => this.#key(event));
    }

    connectedCallback(): void {
      if (!this.hasAttribute("role")) this.setAttribute("role", "radiogroup");
      this.#layout();
    }

    attributeChangedCallback(): void {
      this.#layout();
    }

    #segments(): HTMLElement[] {
      return [...this.children].filter((node): node is HTMLElement =>
        node.localName === SEGMENT && !node.hasAttribute("hidden"));
    }

    #chosen(): string | null {
      return this.getAttribute("value");
    }

    #disabled(): boolean {
      return this.hasAttribute("disabled");
    }

    /** Marks each segment chosen or not and hands the tab stop to the chosen one. */
    #layout(): void {
      const label = this.getAttribute("label");
      if (label === null || label.trim() === "") this.removeAttribute("aria-label");
      else this.setAttribute("aria-label", label);
      const segments = this.#segments();
      const chosen = this.#chosen();
      const stop = stopOf(segments.map((one) => valueOf(one) ?? ""), chosen);
      const disabled = this.#disabled();
      for (const [i, segment] of segments.entries()) {
        const checked = chosen !== null && valueOf(segment) === chosen;
        if (segment.getAttribute("aria-checked") !== String(checked)) segment.setAttribute("aria-checked", String(checked));
        const tab = disabled ? "-1" : i === stop ? "0" : "-1";
        if (segment.getAttribute("tabindex") !== tab) segment.setAttribute("tabindex", tab);
        if (disabled) segment.setAttribute("aria-disabled", "true");
        else segment.removeAttribute("aria-disabled");
      }
    }

    #target(event: Event): { segment: HTMLElement; index: number } | null {
      const path = event.composedPath();
      const segments = this.#segments();
      for (const [index, segment] of segments.entries()) {
        if (path.includes(segment)) return { segment, index };
      }
      return null;
    }

    #click(event: MouseEvent): void {
      const target = this.#target(event);
      if (target !== null) this.#pick(target.segment);
    }

    #key(event: KeyboardEvent): void {
      const target = this.#target(event);
      if (target === null || this.#disabled()) return;
      const segments = this.#segments();
      const next = stepTo(event, target.index, segments.length);
      if (next !== null) {
        event.preventDefault();
        segments[next].focus();
        this.#pick(segments[next]);
        return;
      }
      if (event.key === "Enter" || event.key === " ") {
        // Space is taken from the page, so it does not scroll.
        event.preventDefault();
        if (isSelectKey(event)) this.#pick(target.segment);
      }
    }

    #pick(segment: HTMLElement): void {
      const value = pickOf(valueOf(segment), this.#chosen(), { disabled: this.#disabled() });
      if (value === null) return;
      this.dispatchEvent(new CustomEvent(SWITCH_CHANGE_EVENT, { bubbles: true, composed: true, detail: { value } }));
    }
  }

  customElements.define(SEGMENT, MoxiSegment);
  customElements.define(SWITCH, MoxiSwitch);
}
