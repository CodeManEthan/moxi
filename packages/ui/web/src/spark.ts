// <moxi-ui-spark>: a sparkline, a small line of values over time with a dot on the last,
// defined by client.js so that every page can place it. Like the rail, it is built with
// DOM calls and styled by one adopted stylesheet in its own shadow root.
//
// It draws what its attributes carry and reads nothing: `values` in order from the left,
// on a scale from `min` to `max` (the values' own when unset). The line is drawn in a
// unit box stretched to the element's size, with a stroke that keeps its width, and the
// dots are placed over it by percent, so they stay round at any size. A spark with a
// `label` is an image of that name; one without is hidden from assistive tech. Its
// colours are the theme's: the line `--moxi-text-dim`, the dots `--moxi-text`.

import { SPARK_ATTRIBUTES, sparkLine, sparkValues } from "./spark-model.ts";
import type { SparkPoint } from "./spark-model.ts";

const TAG = "moxi-ui-spark";
const SVG = "http://www.w3.org/2000/svg";

const CSS = `
:host { display: inline-block; position: relative; flex: none; vertical-align: middle;
        width: var(--moxi-spark-width, 70px); height: var(--moxi-spark-height, 18px); }
:host([hidden]) { display: none; }
.sp { position: absolute; inset: 3px; }
svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
polyline { fill: none; stroke: var(--moxi-text-dim); stroke-width: 1.3px; stroke-linejoin: round;
           stroke-linecap: round; }
.dot { position: absolute; width: 5px; height: 5px; margin: -2.5px 0 0 -2.5px; border-radius: 50%;
       background: var(--moxi-text); }
.lone { width: 3px; height: 3px; margin: -1.5px 0 0 -1.5px; background: var(--moxi-text-dim); }
`;

function dot(point: SparkPoint, cls: string): HTMLSpanElement {
  const node = document.createElement("span");
  node.className = cls;
  node.style.setProperty("left", `${point.x * 100}%`);
  node.style.setProperty("top", `${point.y * 100}%`);
  return node;
}

/** Defines `<moxi-ui-spark>` once. */
export function defineSpark(): void {
  if (customElements.get(TAG)) return;
  let sheet: CSSStyleSheet | null = null;

  class MoxiSpark extends HTMLElement {
    #box = document.createElement("span");
    #svg = document.createElementNS(SVG, "svg");

    static get observedAttributes(): string[] {
      return [...SPARK_ATTRIBUTES];
    }

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      if (sheet === null) {
        sheet = new CSSStyleSheet();
        sheet.replaceSync(CSS);
      }
      root.adoptedStyleSheets = [sheet];
      this.#svg.setAttribute("viewBox", "0 0 1 1");
      this.#svg.setAttribute("preserveAspectRatio", "none");
      this.#svg.setAttribute("aria-hidden", "true");
      this.#box.className = "sp";
      root.append(this.#box);
      this.#render();
    }

    attributeChangedCallback(): void {
      this.#render();
    }

    #render(): void {
      const line = sparkLine(sparkValues(this.getAttribute("values")), this.getAttribute("min"),
                             this.getAttribute("max"));
      const parts: Node[] = [];
      this.#svg.replaceChildren(...line.runs.filter((run) => run.length > 1).map((run) => {
        const poly = document.createElementNS(SVG, "polyline");
        poly.setAttribute("points", run.map((p) => `${p.x},${p.y}`).join(" "));
        poly.setAttribute("vector-effect", "non-scaling-stroke");
        return poly;
      }));
      parts.push(this.#svg);
      for (const run of line.runs) {
        if (run.length === 1 && run[0] !== line.last) parts.push(dot(run[0], "dot lone"));
      }
      if (line.last !== null) parts.push(dot(line.last, "dot"));
      this.#box.replaceChildren(...parts);
      const label = this.getAttribute("label");
      if (label === null || label.trim() === "") {
        this.#box.removeAttribute("role");
        this.#box.removeAttribute("aria-label");
        this.#box.setAttribute("aria-hidden", "true");
      } else {
        this.#box.setAttribute("role", "img");
        this.#box.setAttribute("aria-label", label);
        this.#box.removeAttribute("aria-hidden");
      }
    }
  }

  customElements.define(TAG, MoxiSpark);
}
