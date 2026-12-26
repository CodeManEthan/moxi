// <moxi-ui-icon>: one small line glyph, defined by client.js so that every page can place
// it. Like the spark, it is built with DOM calls and styled by one adopted stylesheet in
// its own shadow root.
//
// `name` picks the glyph: one of `ICON_NAMES`, or `chevron`, the arrow of a disclosure,
// which points down and is turned by whoever places it. Each glyph is drawn on a 16 px
// grid in a 1.6 px stroke of `currentColor`, as inline SVG: no font and no fetch. An icon
// is never the only thing that carries a meaning, so it is always hidden from assistive
// tech; the word beside it says what it means. A name it doesn't know draws nothing and
// takes no room.

const TAG = "moxi-ui-icon";
const SVG = "http://www.w3.org/2000/svg";

/** One shape of a glyph: its SVG element and its geometry. A shape sets no colour; it
 * draws in the stroke and fill its `<svg>` gives it. */
export type IconShape = readonly ["path" | "circle" | "rect", Readonly<Record<string, string>>];

const path = (d: string): IconShape => ["path", { d }];
const circle = (cx: number, cy: number, r: number): IconShape =>
  ["circle", { cx: String(cx), cy: String(cy), r: String(r) }];
const rect = (x: number, y: number, width: number, height: number, rx: number): IconShape =>
  ["rect", { x: String(x), y: String(y), width: String(width), height: String(height), rx: String(rx) }];

/** The attributes of every glyph's `<svg>`. */
export const ICON_SVG: Readonly<Record<string, string>> = Object.freeze({
  viewBox: "0 0 16 16",
  fill: "none",
  stroke: "currentColor",
  "stroke-width": "1.6",
  "stroke-linecap": "round",
  "stroke-linejoin": "round",
  "aria-hidden": "true",
  focusable: "false",
});

const DOWN = path("M4 6l4 4 4-4");

/** The set's glyphs, in the order the kit page shows them. */
const GLYPHS: ReadonlyMap<string, readonly IconShape[]> = new Map([
  ["home", [path("M2.5 7.5L8 3l5.5 4.5V13.5h-11z"), path("M6.5 13.5V10h3v3.5")]],
  ["session", [rect(1.75, 2.75, 12.5, 10.5, 1.5), path("M4.5 6.5l2 1.75-2 1.75M8 10h3.5")]],
  ["round", [path("M13 8a5 5 0 1 1-1.5-3.55"), path("M13 2.5v3h-3")]],
  ["project", [path("M1.75 4.25a1 1 0 0 1 1-1h3.2l1.5 1.5h5.8a1 1 0 0 1 1 1v6.5a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1z")]],
  ["service", [rect(2, 2.5, 12, 4.5, 1), rect(2, 9, 12, 4.5, 1), path("M4.5 4.75h.01M4.5 11.25h.01")]],
  ["hook", [circle(4.5, 3.5, 1.5), circle(4.5, 12.5, 1.5), circle(11.5, 5.5, 1.5),
            path("M4.5 5v6M11.5 7c0 2.5-3 2.5-6 4")]],
  ["mail", [rect(1.75, 3.25, 12.5, 9.5, 1.25), path("M2.25 4l5.75 4.5L13.75 4")]],
  ["cache", [path("M9 1.75L3.5 9h4l-1 5.25L12.5 7h-4z")]],
  ["usage", [path("M2 13.5h12M4 11V7M8 11V3.5M12 11V8")]],
  ["time", [circle(8, 8, 6), path("M8 4.5V8l2.5 1.5")]],
  ["settings", [circle(8, 8, 2.25),
                path("M8 1.75v2M8 12.25v2M1.75 8h2M12.25 8h2M3.6 3.6L5 5M11 11l1.4 1.4M3.6 12.4L5 11M11 5l1.4-1.4")]],
  ["secret", [circle(5.5, 10.5, 3), path("M7.7 8.3L13.5 2.5M11.5 4.5l1.5 1.5")]],
  ["find", [circle(7, 7, 4.5), path("M10.5 10.5L14 14")]],
  ["add", [path("M8 3v10M3 8h10")]],
  ["open", [DOWN]],
  ["elsewhere", [path("M9 3h4v4M13 3L7.5 8.5M11 9.5V13H3V5h3.5")]],
  ["copy", [rect(5, 5, 8.5, 8.5, 1.25), path("M11 5V3.25a1 1 0 0 0-1-1H3.25a1 1 0 0 0-1 1V10a1 1 0 0 0 1 1H5")]],
  ["reset", [path("M5.5 3.5L2.5 6.5l3 3"), path("M2.5 6.5h7a4 4 0 0 1 0 8H7")]],
  ["problem", [path("M8 2l6.5 11.5h-13z"), path("M8 6.5v3M8 11.5h.01")]],
  ["about", [circle(8, 8, 6), path("M8 7.25v4M8 5h.01")]],
  ["done", [path("M3 8.5l3 3L13 4.5")]],
  ["remove", [path("M4 4l8 8M12 4l-8 8")]],
  ["start", [path("M5 3.5l7 4.5-7 4.5z")]],
  ["hold", [path("M5.5 4v8M10.5 4v8")]],
  ["pin", [path("M6 2.5h4l-.6 4 2.1 2.1v1H4.5v-1l2.1-2.1z"), path("M8 9.6V14")]],
]);

/** The names of the icon set, in the order the kit page shows them. `chevron` is not one
 * of them: it is a part of a control. */
export const ICON_NAMES: readonly string[] = Object.freeze([...GLYPHS.keys()]);

/** `value` when it is a name of the icon set, else "", as for a block that names none. */
export function iconName(value: unknown): string {
  return typeof value === "string" && GLYPHS.has(value) ? value : "";
}

/** The shapes `name` draws: a glyph of the set or `chevron`; null for any other name. */
export function iconShapes(name: string | null): readonly IconShape[] | null {
  if (name === "chevron") return [DOWN];
  return (name !== null && GLYPHS.get(name)) || null;
}

/** The names an icon draws: the set's and `chevron`. Any other takes no room, even as an
 * item of a flex or grid parent, where an empty box would still take the parent's gap. */
const DRAWN = [...ICON_NAMES, "chevron"].map((name) => `[name="${name}"]`).join(", ");

const CSS = `
:host { display: inline-flex; flex: none; vertical-align: -3px; line-height: 0; }
:host([hidden]), :host(:not(${DRAWN})) { display: none; }
svg { width: var(--moxi-icon-size, 16px); height: var(--moxi-icon-size, 16px); overflow: visible; }
`;

/** Defines `<moxi-ui-icon>` once. */
export function defineIcon(): void {
  if (customElements.get(TAG)) return;
  let sheet: CSSStyleSheet | null = null;

  class MoxiIcon extends HTMLElement {
    static get observedAttributes(): string[] {
      return ["name"];
    }

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      if (sheet === null) {
        sheet = new CSSStyleSheet();
        sheet.replaceSync(CSS);
      }
      root.adoptedStyleSheets = [sheet];
      this.#render();
    }

    attributeChangedCallback(): void {
      this.#render();
    }

    #render(): void {
      const root = this.shadowRoot;
      if (root === null) return;
      const shapes = iconShapes(this.getAttribute("name"));
      if (shapes === null) {
        root.replaceChildren();
        return;
      }
      const svg = document.createElementNS(SVG, "svg");
      for (const [key, value] of Object.entries(ICON_SVG)) svg.setAttribute(key, value);
      svg.append(...shapes.map(([tag, attributes]) => {
        const shape = document.createElementNS(SVG, tag);
        for (const [key, value] of Object.entries(attributes)) shape.setAttribute(key, value);
        return shape;
      }));
      root.replaceChildren(svg);
    }
  }

  customElements.define(TAG, MoxiIcon);
}
