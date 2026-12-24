// <moxi-ui-row>: the two-line row a list page draws, defined by client.js so that every
// page can place it. Like the form, it is built with DOM calls and text nodes and styled
// by one adopted stylesheet in its own shadow root.
//
// It draws what its attributes carry and knows nothing else: line one is `name`, `where`
// and `fact`, then the `acts-one` slot at the right end; line two is `lead`, `lead-more`, `time` with `rest`, and
// `tail`, a middle dot between each two, then the `acts` slot at the right end; line three
// is `note`. A piece whose attribute is unset is not drawn, and neither is a line with no
// piece and no act. The default slot's content shows under the lines while `open` is set.
//
// Only a row with `toggles` can be opened by its lines: it shows a pointer over them and
// sends `moxi-row-toggle` for a click on them outside `acts-one` and `acts`, and for Enter
// or Space while its tab stop holds the focus. The tab stop is line one's pieces, as a
// button whose `aria-expanded` follows `open`; both act slots stay outside the button, so
// a screen reader still finds them. A row with no piece on line one keeps the lines as
// the stop, with no role.
// Space is taken from the page, so it does not scroll. A click that ends a selection of
// text does not toggle, so a name can be copied. The row does not open itself; the page
// sets `open`.
//
// With `layout="table"` it is a row of a table instead: the page's children with
// `slot="cell"` are its cells, laid out on the grid the page sets in `--moxi-row-columns`,
// then a 36 px column for the chevron, a button that is the row's one control. The row
// draws its line as `role="row"`, the chevron in a `role="cell"`, and the problem line
// (`note`) and the opened content each as a row of one cell across the columns. A click
// on the line sends the toggle too, unless it starts on a link, button or field in a cell
// or ends a selection. At 720 px and under the line stacks into a card.

import {
  ACT_SLOTS, CELL_CONTROLS, CELL_SLOT, drawnLines, isTable, isToggleKey, ROW_ATTRIBUTES, rowPlan, tablePlan,
  TOGGLE_EVENT,
} from "./row-model.ts";
import type { ActSlot, Piece } from "./row-model.ts";

const TAG = "moxi-ui-row";

const CSS = `
:host { display: block; min-width: 0; font-size: 14px; color: var(--moxi-text); }
:host(:not(:last-of-type):not(:state(empty))) { border-bottom: 1px solid var(--moxi-border); }
:host([hidden]) { display: none; }
:host([open]) { padding-bottom: 10px; }
*, *::before, *::after { box-sizing: border-box; }
.head { padding: 7px 0; }
:host([open]) .head { padding-bottom: 0; }
:host([toggles]) .head { cursor: pointer; }
.head:focus-visible, .l1:focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
.l1, .l2, .l3 { display: flex; justify-content: space-between; align-items: baseline; white-space: nowrap; }
/* Line one's pieces are the button; the acts-one slot sits beside it, never cut. */
.one { display: flex; align-items: baseline; line-height: 20px; white-space: nowrap; }
.l1 { flex: 1 1 auto; min-width: 0; justify-content: flex-start; line-height: 20px; }
.l2, .l3 { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
/* Line one is cut at the where, then at the name; the fact is cut only once both are gone. */
.name, .where, .fact { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.name { flex: 0 1 auto; }
.where { flex: 0 100000 auto; color: var(--moxi-text-dim); }
.where::before { content: ""; display: inline-block; width: 10px; }
.fact { flex: 0 0 auto; max-width: 100%; margin-left: auto; padding-left: 14px;
        color: var(--moxi-text-dim); font-variant-numeric: tabular-nums; }
.fact.lit { color: var(--moxi-text); }
.fact.strong, .lead.strong { color: var(--moxi-text); font-weight: 600; font-variant-numeric: tabular-nums; }
.said { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.l2.acted .said { padding-right: 18px; }
.dot { margin: 0 7px; }
.time { margin-right: 8px; font-variant-numeric: tabular-nums; }
.you { margin-right: 5px; }
.rest.strong { color: var(--moxi-text); }
.tail { font-variant-numeric: tabular-nums; }
.dot.last { margin: 0 6px; }
.acts, .acts-one { display: inline-flex; flex: none; align-items: baseline; gap: 18px; margin-left: auto; }
.acts-one { padding-left: 14px; color: var(--moxi-text-dim); }
:host(:not([open])) slot:not([name]) { display: none; }
/* After the lines' own display, so a hidden line is not drawn. */
[hidden] { display: none; }
@media (max-width: 720px) {
  .l2 { white-space: normal; }
  .fact, .acts-one { padding-left: 10px; }
}
`;

const TABLE_CSS = `
:host { display: block; min-width: 0; font-size: 14px; color: var(--moxi-text); }
:host(:not(:last-of-type)) { border-bottom: 1px solid var(--moxi-border); }
:host([hidden]) { display: none; }
*, *::before, *::after { box-sizing: border-box; }
.line { display: grid; grid-template-columns: var(--moxi-row-columns, minmax(0, 1fr)) 36px; align-items: center;
        min-height: var(--moxi-row-height, 40px); }
:host([toggles]) .line, :host([toggles]) .problem { cursor: pointer; }
.line:hover, .line:hover + .problem { background: var(--moxi-bg-hover); }
::slotted([slot="cell"]) { min-width: 0; padding: 8px 12px; overflow-wrap: anywhere; color: var(--moxi-text-dim); }
::slotted([slot="cell"]:first-child) { color: var(--moxi-text); }
.chev { display: flex; justify-content: center; align-items: center; min-width: 0; }
.chev button { display: inline-flex; align-items: center; justify-content: center; width: 28px; height: 28px;
               padding: 0; border: 0; border-radius: var(--moxi-radius); background: none;
               color: var(--moxi-text-dim); font: inherit; cursor: pointer; }
.chev button:hover, .chev button:focus-visible { color: var(--moxi-text); background: var(--moxi-bg-sunken); }
.chev button:focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 0; }
.chev button.up moxi-ui-icon { transform: rotate(180deg); }
.chev button[hidden] { display: none; }
.problem, .opened { display: block; }
.problem > div { display: flex; align-items: baseline; gap: 8px; padding: 0 12px 8px; font-size: 13px;
                 font-weight: 600; color: var(--moxi-text); overflow-wrap: anywhere; }
.problem moxi-ui-icon { align-self: center; flex: none; }
.opened > div { min-width: 0; padding: 4px 12px 12px; }
:host(:not([open])) .opened { display: none; }
[hidden] { display: none; }
@media (max-width: 720px) {
  .line { grid-template-columns: minmax(0, 1fr) 36px; align-items: start; padding: 6px 0; }
  ::slotted([slot="cell"]) { grid-column: 1; padding: 2px 12px; }
  ::slotted([slot="cell"]:empty) { display: none; }
  ::slotted([slot="cell"]:first-child) { padding-top: 4px; font-weight: 600; }
  .chev { grid-column: 2; grid-row: 1; }
}
`;

function span(cls: string, text?: string): HTMLSpanElement {
  const node = document.createElement("span");
  node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

/** The node for one piece of line two; the dot before the tail takes the tail's spacing. */
function said(piece: Piece, next: Piece | undefined): HTMLSpanElement {
  if (piece.kind === "dot") return span(next?.kind === "tail" ? "dot last" : "dot", piece.text);
  return span(piece.strong ? `${piece.kind} strong` : piece.kind, piece.text);
}

let tableStyles: CSSStyleSheet | null = null;

/** The table form's one stylesheet, made the first time a row takes the form. */
function tableSheet(): CSSStyleSheet {
  if (tableStyles === null) {
    tableStyles = new CSSStyleSheet();
    tableStyles.replaceSync(TABLE_CSS);
  }
  return tableStyles;
}

/** Defines `<moxi-ui-row>` once. */
export function defineRow(): void {
  if (customElements.get(TAG)) return;
  let sheet: CSSStyleSheet | null = null;

  class MoxiRow extends HTMLElement {
    #internals = this.attachInternals();
    #head = document.createElement("div");
    #lineOne = document.createElement("div");
    #one = document.createElement("div");
    #actsOne = span("acts-one");
    #two = document.createElement("div");
    #said = span("said");
    #acts = span("acts");
    #three = document.createElement("div");
    #slots: Record<ActSlot, HTMLSlotElement> = {
      "acts-one": document.createElement("slot"),
      acts: document.createElement("slot"),
    };
    #filled = new Set<ActSlot>();
    #table: HTMLElement[] | null = null;
    #line = document.createElement("div");
    #chevron = document.createElement("button");
    #problem = document.createElement("div");
    #problemText = span("text");
    #twoLines: Node[] = [];

    static get observedAttributes(): string[] {
      return [...ROW_ATTRIBUTES];
    }

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      if (sheet === null) {
        sheet = new CSSStyleSheet();
        sheet.replaceSync(CSS);
      }
      root.adoptedStyleSheets = [sheet];
      this.#head.className = "head";
      this.#lineOne.className = "one";
      this.#one.className = "l1";
      this.#two.className = "l2";
      this.#three.className = "l3";
      for (const name of ACT_SLOTS) {
        const slot = this.#slots[name];
        slot.name = name;
        slot.addEventListener("slotchange", () => {
          if (slot.assignedNodes().length > 0) this.#filled.add(name);
          else this.#filled.delete(name);
          this.#render();
        });
      }
      this.#actsOne.append(this.#slots["acts-one"]);
      this.#acts.append(this.#slots.acts);
      this.#lineOne.append(this.#one, this.#actsOne);
      this.#two.append(this.#said, this.#acts);
      this.#head.append(this.#lineOne, this.#two, this.#three);
      this.#twoLines = [this.#head, document.createElement("slot")];
      root.append(...this.#twoLines);
      this.#head.addEventListener("click", (event) => {
        // A click that ends a drag over text leaves the text selected, not the row toggled.
        if (this.#outsideActs(event) && String(getSelection() ?? "") === "") this.#toggle();
      });
      this.#head.addEventListener("keydown", (event) => {
        if (!isToggleKey(event) || !this.#outsideActs(event)) return;
        event.preventDefault();
        this.#toggle();
      });
      this.#render();
    }

    attributeChangedCallback(): void {
      this.#render();
    }

    /** The table form's parts, made the first time the row takes it: the line of the
     * page's cells with the chevron's cell after them, the problem line and the opened
     * content, each a row. */
    #tableParts(): HTMLElement[] {
      if (this.#table !== null) return this.#table;
      this.#line.className = "line";
      this.#line.setAttribute("role", "row");
      const cells = document.createElement("slot");
      cells.name = CELL_SLOT;
      const chev = document.createElement("div");
      chev.className = "chev";
      chev.setAttribute("role", "cell");
      this.#chevron.type = "button";
      const icon = document.createElement("moxi-ui-icon");
      icon.setAttribute("name", "chevron");
      this.#chevron.append(icon);
      chev.append(this.#chevron);
      this.#line.append(cells, chev);
      this.#problem.className = "problem";
      this.#problem.setAttribute("role", "row");
      const problemCell = document.createElement("div");
      problemCell.setAttribute("role", "cell");
      const problemIcon = document.createElement("moxi-ui-icon");
      problemIcon.setAttribute("name", "problem");
      problemCell.append(problemIcon, this.#problemText);
      this.#problem.append(problemCell);
      const opened = document.createElement("div");
      opened.className = "opened";
      opened.setAttribute("role", "row");
      const openedCell = document.createElement("div");
      openedCell.setAttribute("role", "cell");
      openedCell.append(document.createElement("slot"));
      opened.append(openedCell);
      for (const part of [this.#line, this.#problem]) {
        part.addEventListener("click", (event) => {
          if (this.#ownClick(event)) this.#toggle();
        });
      }
      this.#table = [this.#line, this.#problem, opened];
      return this.#table;
    }

    /** Whether a click on the table form's line is the row's: on the chevron, or on the
     * line outside any link, button or field of a cell and not ending a selection. */
    #ownClick(event: Event): boolean {
      const path = event.composedPath();
      if (path.includes(this.#chevron)) return true;
      for (const node of path) {
        if (node === this) break;
        if (node instanceof Element && node.matches(CELL_CONTROLS)) return false;
      }
      return String(getSelection() ?? "") === "";
    }

    /** Draws the table form, putting its parts in the shadow root in place of the lines. */
    #renderTable(): void {
      const parts = this.#tableParts();
      const root = this.shadowRoot;
      if (root !== null && root.firstChild !== parts[0]) {
        root.replaceChildren(...parts);
        root.adoptedStyleSheets = [tableSheet()];
      }
      const plan = tablePlan((name) => this.getAttribute(name));
      this.#setEmpty(false);
      this.#problemText.textContent = plan.note ?? "";
      this.#problem.hidden = plan.note === null;
      this.#chevron.hidden = plan.chevron === null;
      if (plan.chevron !== null) {
        this.#chevron.setAttribute("aria-label", plan.chevron.name);
        this.#chevron.setAttribute("aria-expanded", plan.open ? "true" : "false");
        this.#chevron.classList.toggle("up", plan.chevron.up);
      }
    }

    /** Whether an event began outside both act slots, so it is the row's. */
    #outsideActs(event: Event): boolean {
      const path = event.composedPath();
      return ACT_SLOTS.every((name) => !path.includes(this.#slots[name]));
    }

    #toggle(): void {
      if (!this.hasAttribute("toggles")) return;
      this.dispatchEvent(new CustomEvent(TOGGLE_EVENT, { bubbles: true, composed: true }));
    }

    /** Marks a row that draws nothing, so it draws no divider either. An engine with no
     *  custom states, or one that takes only `--` names, keeps no mark and throws nothing. */
    #setEmpty(empty: boolean): void {
      const states = this.#internals.states as CustomStateSet | undefined;
      if (states === undefined) return;
      try {
        if (empty) states.add("empty");
        else states.delete("empty");
      } catch {
        // Below the floor: no mark.
      }
    }

    #render(): void {
      if (isTable((name) => this.getAttribute(name))) {
        this.#renderTable();
        return;
      }
      const root = this.shadowRoot;
      if (root !== null && root.firstChild !== this.#head) {
        root.replaceChildren(...this.#twoLines);
        root.adoptedStyleSheets = sheet === null ? [] : [sheet];
      }
      const plan = rowPlan((name) => this.getAttribute(name));
      const lines = drawnLines(plan, this.#filled);

      this.#one.replaceChildren(...plan.one.map((piece) =>
        span(piece.strong ? `${piece.kind} strong` : piece.lit ? `${piece.kind} lit` : piece.kind, piece.text)));
      this.#one.hidden = plan.one.length === 0;
      this.#actsOne.hidden = !this.#filled.has("acts-one");
      this.#lineOne.hidden = !lines.drawsOne;

      this.#said.replaceChildren(...plan.two.map((piece, i) => said(piece, plan.two[i + 1])));
      this.#said.hidden = plan.two.length === 0;
      const acted = this.#filled.has("acts");
      this.#acts.hidden = !acted;
      this.#two.classList.toggle("acted", acted);
      this.#two.hidden = !lines.drawsTwo;

      this.#three.replaceChildren(...(plan.note === null ? [] : [span("said", plan.note)]));
      this.#three.hidden = plan.note === null;
      this.#head.hidden = this.#lineOne.hidden && this.#two.hidden && this.#three.hidden;
      this.#setEmpty(this.#head.hidden && !plan.open);

      // Only a row that toggles takes the focus: on line one's pieces, as a button, or on
      // the lines as a whole when line one has no piece.
      if (plan.stop === "lines") this.#head.tabIndex = 0;
      else this.#head.removeAttribute("tabindex");
      if (plan.stop === "one") {
        this.#one.tabIndex = 0;
        this.#one.setAttribute("role", "button");
        this.#one.setAttribute("aria-expanded", plan.open ? "true" : "false");
      } else {
        for (const name of ["tabindex", "role", "aria-expanded"]) this.#one.removeAttribute(name);
      }
    }
  }

  customElements.define(TAG, MoxiRow);
}
