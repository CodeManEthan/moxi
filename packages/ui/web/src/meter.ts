// <moxi-ui-meter>: a small bar with its used part, one or more ticks and a label beside
// it, defined by client.js so that every page can place it. Like the rail, it is built with DOM calls
// and styled by one adopted stylesheet in its own shadow root.
//
// It draws what its attributes carry and reads nothing: `value` of `max` is the used part,
// `tick` one or more marks along the bar on the same scale, and its own children the label
// beside the bar. The bar is a `meter` to assistive tech, named by `label`, else by the
// label's text. Its colours are the theme's: the bar's ground `--moxi-border`, the used
// part `--moxi-text-dim` (or the tone's colour), each tick `--moxi-text` edged in
// `--moxi-bg`, so it shows over a used part of any tone.

import { METER_ATTRIBUTES, meterReach, toneOf } from "./meter-model.ts";

const TAG = "moxi-ui-meter";

const CSS = `
:host { display: inline-flex; align-items: center; gap: 8px; min-width: 0; vertical-align: middle;
        font-size: var(--moxi-font-size-sm); color: var(--moxi-text-dim); }
:host([hidden]) { display: none; }
*, *::before, *::after { box-sizing: border-box; }
.m { display: contents; }
.bar { position: relative; flex: none; width: var(--moxi-meter-width, 72px); height: var(--moxi-meter-height, 6px);
       border-radius: 3px; background: var(--moxi-border); }
.fill { position: absolute; left: 0; top: 0; bottom: 0; border-radius: inherit; background: var(--moxi-text-dim); }
.tone-warn .fill { background: var(--moxi-warn); }
.tone-error .fill { background: var(--moxi-error); }
.tone-faint .fill { background: var(--moxi-text-faint); }
.tick { position: absolute; top: -3px; bottom: -3px; width: 2px; margin-left: -1px; border-radius: 1px;
        background: var(--moxi-text); box-shadow: 0 0 0 1px var(--moxi-bg); }
.text { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.text.empty { display: none; }
[hidden] { display: none; }
`;

/** Defines `<moxi-ui-meter>` once. */
export function defineMeter(): void {
  if (customElements.get(TAG)) return;
  let sheet: CSSStyleSheet | null = null;

  class MoxiMeter extends HTMLElement {
    #bar = document.createElement("span");
    #fill = document.createElement("span");
    #ticks: HTMLSpanElement[] = [];
    #text = document.createElement("span");
    #slot = document.createElement("slot");
    #words = new MutationObserver(() => this.#render());

    static get observedAttributes(): string[] {
      return [...METER_ATTRIBUTES];
    }

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      if (sheet === null) {
        sheet = new CSSStyleSheet();
        sheet.replaceSync(CSS);
      }
      root.adoptedStyleSheets = [sheet];
      this.#bar.className = "bar";
      this.#bar.setAttribute("role", "meter");
      this.#bar.setAttribute("aria-valuemin", "0");
      this.#fill.className = "fill";
      this.#bar.append(this.#fill);
      this.#text.className = "text";
      // The bar's name already says it; the text is for the eye.
      this.#text.setAttribute("aria-hidden", "true");
      this.#text.append(this.#slot);
      this.#slot.addEventListener("slotchange", () => this.#render());
      const box = document.createElement("span");
      box.className = "m";
      box.append(this.#bar, this.#text);
      root.append(box);
      this.#render();
    }

    connectedCallback(): void {
      this.#words.observe(this, { childList: true, characterData: true, subtree: true });
      this.#render();
    }

    disconnectedCallback(): void {
      this.#words.disconnect();
    }

    attributeChangedCallback(): void {
      this.#render();
    }

    #render(): void {
      const reach = meterReach(this.getAttribute("value"), this.getAttribute("max"), this.getAttribute("tick"));
      const tone = toneOf(this.getAttribute("tone"));
      this.#bar.className = tone === null ? "bar" : `bar tone-${tone}`;
      this.#fill.style.setProperty("width", `${reach.fill * 100}%`);
      while (this.#ticks.length > reach.ticks.length) this.#ticks.pop()?.remove();
      while (this.#ticks.length < reach.ticks.length) {
        const tick = document.createElement("span");
        tick.className = "tick";
        this.#bar.append(tick);
        this.#ticks.push(tick);
      }
      reach.ticks.forEach((at, i) => this.#ticks[i].style.setProperty("left", `${at * 100}%`));
      this.#bar.setAttribute("aria-valuemax", String(reach.max));
      if (reach.now === null) this.#bar.removeAttribute("aria-valuenow");
      else this.#bar.setAttribute("aria-valuenow", String(reach.now));
      const words = (this.textContent ?? "").replace(/\s+/g, " ").trim();
      this.#text.classList.toggle("empty", words === "");
      const label = this.getAttribute("label");
      const name = label !== null && label.trim() !== "" ? label : words;
      if (name === "") this.#bar.removeAttribute("aria-label");
      else this.#bar.setAttribute("aria-label", name);
    }
  }

  customElements.define(TAG, MoxiMeter);
}
