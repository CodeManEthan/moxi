// <moxi-ui-harness>: the harness mark, a rounded square with two letters in the harness's
// colour on a light tint of it, defined by client.js so that every page can place it. Like
// the meter, it is built with DOM calls and styled by one adopted stylesheet in its own
// shadow root.
//
// It draws what its attributes carry and reads nothing: `name` picks the letters and the
// colour (`harness-model.ts`), `label` is the display name the page passes, `model` the
// model, and `size` one of the sizes besides the row's. The square is an image to
// assistive tech named `<display name> · <model>`, and the same words are its tooltip. A
// list of names separated by commas draws a mark for each, side by side, under one name.
//
// A shipped harness's colour is the custom property `--moxi-harness-<name>`, which falls
// back to its kind colour, so a theme gives a harness its own colour in one line. The tint
// is `TINT_PERCENT` of that colour over `--moxi-bg-raised`.

import { HARNESS_ATTRIBUTES, marksOf, SIZES, sizeOf, TINT_PERCENT, titleOf } from "./harness-model.ts";

const TAG = "moxi-ui-harness";

const CSS = `
:host { display: inline-flex; flex: none; vertical-align: middle; line-height: 1; }
:host([hidden]) { display: none; }
*, *::before, *::after { box-sizing: border-box; }
.h { display: inline-flex; gap: 3px; }
.m { --k: var(--moxi-text-dim); display: inline-grid; place-items: center; flex: none;
     width: 20px; height: 20px; border-radius: 5px;
     font: 700 10.5px/1 var(--moxi-font-sans); letter-spacing: 0.01em; white-space: nowrap;
     color: var(--k);
     background: color-mix(in srgb, var(--k) ${TINT_PERCENT}%, var(--moxi-bg-raised)); /* colour-fixed: mixes two of the theme's tokens */
     box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--k) 55%, var(--moxi-bg-raised)); } /* colour-fixed: mixes two of the theme's tokens */
.command { font-family: var(--moxi-font-mono); }
.any { background: none; box-shadow: inset 0 0 0 1px var(--moxi-border-strong); }
.small .m { width: ${SIZES.small}px; height: ${SIZES.small}px; border-radius: 4px; font-size: 9px; }
.large .m { width: ${SIZES.large}px; height: ${SIZES.large}px; border-radius: 7px; font-size: 13px; }
.xlarge .m { width: ${SIZES.xlarge}px; height: ${SIZES.xlarge}px; border-radius: 9px; font-size: 15px; }
.h.empty { display: none; }
`;

/** Defines `<moxi-ui-harness>` once. */
export function defineHarness(): void {
  if (customElements.get(TAG)) return;
  let sheet: CSSStyleSheet | null = null;

  class MoxiHarness extends HTMLElement {
    #box = document.createElement("span");

    static get observedAttributes(): string[] {
      return [...HARNESS_ATTRIBUTES];
    }

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      if (sheet === null) {
        sheet = new CSSStyleSheet();
        sheet.replaceSync(CSS);
      }
      root.adoptedStyleSheets = [sheet];
      root.append(this.#box);
      this.#render();
    }

    attributeChangedCallback(): void {
      this.#render();
    }

    #render(): void {
      const name = this.getAttribute("name");
      const marks = marksOf(name);
      const size = sizeOf(this.getAttribute("size"));
      this.#box.className = ["h", size ?? "", marks.length === 0 ? "empty" : ""].filter(Boolean).join(" ");
      this.#box.replaceChildren(...marks.map((mark) => {
        const square = document.createElement("span");
        square.className = `m ${mark.tone === "kind" ? "" : mark.tone}`.trim();
        if (mark.colour !== null) square.style.setProperty("--k", mark.colour);
        square.textContent = mark.monogram;
        return square;
      }));
      const title = titleOf(name, this.getAttribute("label"), this.getAttribute("model"));
      if (marks.length === 0 || title === "") {
        this.#box.removeAttribute("role");
        this.#box.removeAttribute("aria-label");
        this.#box.removeAttribute("title");
      } else {
        this.#box.setAttribute("role", "img");
        this.#box.setAttribute("aria-label", title);
        this.#box.setAttribute("title", title);
      }
    }
  }

  customElements.define(TAG, MoxiHarness);
}
