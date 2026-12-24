// <moxi-ui-empty>: what a section with nothing in it draws, defined by client.js so that
// every page can place it. Like the row, it is built with DOM calls and text nodes and
// styled by one adopted stylesheet in its own shadow root.
//
// One box on the sunken background, left in the section's place: the section's icon in a
// 40 px ring, one bold line saying what is empty, one dim line saying what shows here and
// when, and the page's act, if it put one in the `act` slot. With no act, none is drawn.
// It is for empty data only: a module or a fact that is missing draws nothing at all.

/** The attributes it reads: the icon's name, the bold line and the dim one. */
export const EMPTY_ATTRIBUTES = ["icon", "line", "detail"] as const;
/** The slot for the page's act. */
export const EMPTY_ACT_SLOT = "act";

/** What an empty state draws: each part null when it is not drawn. */
export interface EmptyPlan {
  icon: string | null;
  line: string | null;
  detail: string | null;
  act: boolean;
}

/** The plan for the attributes `get` reads, and whether the page put an act in the slot. */
export function emptyPlan(get: (name: string) => string | null, hasAct: boolean): EmptyPlan {
  const text = (name: string): string | null => {
    const value = get(name);
    return value === null || value.trim() === "" ? null : value;
  };
  return { icon: text("icon"), line: text("line"), detail: text("detail"), act: hasAct };
}

const TAG = "moxi-ui-empty";

const CSS = `
:host { display: block; min-width: 0; color: var(--moxi-text); font-size: 14px; }
:host([hidden]) { display: none; }
*, *::before, *::after { box-sizing: border-box; }
.box { display: flex; flex-wrap: wrap; align-items: center; gap: 12px 16px; padding: 16px;
       border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius-lg);
       background: var(--moxi-bg-sunken); }
.ring { display: inline-flex; flex: none; align-items: center; justify-content: center; width: 40px; height: 40px;
        border: 1px solid var(--moxi-border-strong); border-radius: 50%; background: var(--moxi-bg-raised);
        color: var(--moxi-text-dim); }
.words { flex: 1 1 16em; min-width: 0; overflow-wrap: anywhere; }
.line { font-weight: 600; line-height: 20px; }
.detail { margin-top: 2px; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
.act { display: inline-flex; flex: none; align-items: center; gap: 8px; }
[hidden] { display: none; }
`;

/** Defines `<moxi-ui-empty>` once. */
export function defineEmpty(): void {
  if (customElements.get(TAG)) return;
  let sheet: CSSStyleSheet | null = null;

  class MoxiEmpty extends HTMLElement {
    #ring = document.createElement("span");
    #icon = document.createElement("moxi-ui-icon");
    #line = document.createElement("div");
    #detail = document.createElement("div");
    #act = document.createElement("span");
    #slot = document.createElement("slot");

    static get observedAttributes(): string[] {
      return [...EMPTY_ATTRIBUTES];
    }

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      if (sheet === null) {
        sheet = new CSSStyleSheet();
        sheet.replaceSync(CSS);
      }
      root.adoptedStyleSheets = [sheet];
      const box = document.createElement("div");
      box.className = "box";
      this.#ring.className = "ring";
      this.#ring.append(this.#icon);
      const words = document.createElement("div");
      words.className = "words";
      this.#line.className = "line";
      this.#detail.className = "detail";
      words.append(this.#line, this.#detail);
      this.#slot.name = EMPTY_ACT_SLOT;
      this.#act.className = "act";
      this.#act.append(this.#slot);
      this.#slot.addEventListener("slotchange", () => this.#render());
      box.append(this.#ring, words, this.#act);
      root.append(box);
      this.#render();
    }

    attributeChangedCallback(): void {
      this.#render();
    }

    #render(): void {
      const plan = emptyPlan((name) => this.getAttribute(name), this.#slot.assignedNodes().length > 0);
      this.#ring.hidden = plan.icon === null;
      if (plan.icon !== null) this.#icon.setAttribute("name", plan.icon);
      this.#line.textContent = plan.line ?? "";
      this.#line.hidden = plan.line === null;
      this.#detail.textContent = plan.detail ?? "";
      this.#detail.hidden = plan.detail === null;
      this.#act.hidden = !plan.act;
    }
  }

  customElements.define(TAG, MoxiEmpty);
}
