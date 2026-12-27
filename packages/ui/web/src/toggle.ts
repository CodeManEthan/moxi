// <moxi-ui-toggle>: an on/off switch, defined by client.js so that every page can place it.
// Like the meter, it is built with DOM calls and styled by one adopted stylesheet in its own
// shadow root, which holds its knob.
//
// The toggle draws what it carries and decides nothing: `on` present, it is on, its ground
// and edge `--moxi-text` (`--moxi-danger` with `tone="danger"`) and its knob at the right;
// absent, it is off, edged in `--moxi-text-dim` with its knob at the left, so the knob's
// place says the state as well as the colour. A click, or Space or Enter, makes it send
// `moxi-toggle-change` with the state asked for; the page sets or takes away `on`.
//
// The element itself is the switch: it carries `role="switch"`, `aria-checked`, the name
// from `label` and the one tab stop, so a page's own attributes stand beside the role. An
// `aria-label` the page gave gives way to `label` and comes back once `label` is gone.
// `disabled` takes the tab stop away, marks it `aria-disabled` and sends nothing. The parts
// that need no document are in `toggle-model.ts`.

import { askedOf, TOGGLE_ATTRIBUTES, TOGGLE_CHANGE_EVENT, toggleKeyOf, toggleNameOf, toggleToneOf } from "./toggle-model.ts";

const TAG = "moxi-ui-toggle";

const CSS = `
:host { display: inline-block; position: relative; flex: none; box-sizing: border-box; width: 36px; height: 20px;
        padding: 0; border: 1px solid var(--moxi-text-dim); border-radius: 10px; background: var(--moxi-bg-raised);
        cursor: pointer; }
:host([hidden]) { display: none; }
:host(:focus-visible) { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
:host(:state(on)) { background: var(--moxi-text); border-color: var(--moxi-text); }
:host(:state(on):state(danger)) { background: var(--moxi-danger); border-color: var(--moxi-danger); }
:host([disabled]) { opacity: 0.6; cursor: not-allowed; }
.knob { position: absolute; top: 3px; left: 3px; box-sizing: border-box; width: 12px; height: 12px; border-radius: 50%;
        background: var(--moxi-text-dim); }
:host(:state(on)) .knob { left: 19px; background: var(--moxi-bg); }
/* Forced colours paint every ground alike: the knob is drawn by its edge, so it shows. */
@media (forced-colors: active) { .knob { border: 6px solid; } }
`;

/** Defines `<moxi-ui-toggle>` once. */
export function defineToggle(): void {
  if (customElements.get(TAG)) return;
  let sheet: CSSStyleSheet | null = null;

  class MoxiToggle extends HTMLElement {
    #internals = this.attachInternals();
    /** The `aria-label` the page gave, which stands while there is no `label`. */
    #own: string | null = null;
    /** Whether `aria-label` carries the name from `label`. */
    #named = false;
    /** The `aria-label` this element is writing now, so it isn't taken for the page's. */
    #writing: string | null | undefined = undefined;

    static get observedAttributes(): string[] {
      return [...TOGGLE_ATTRIBUTES, "aria-label"];
    }

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      if (sheet === null) {
        sheet = new CSSStyleSheet();
        sheet.replaceSync(CSS);
      }
      root.adoptedStyleSheets = [sheet];
      const knob = document.createElement("span");
      knob.className = "knob";
      root.append(knob);
      this.addEventListener("click", () => this.#ask());
      this.addEventListener("keydown", (event) => this.#key(event));
    }

    connectedCallback(): void {
      if (!this.hasAttribute("role")) this.setAttribute("role", "switch");
      this.#render();
    }

    attributeChangedCallback(attribute: string, _old: string | null, value: string | null): void {
      if (attribute === "aria-label") {
        if (value === this.#writing) return;
        this.#own = value;
      }
      this.#render();
    }

    #on(): boolean {
      return this.hasAttribute("on");
    }

    #disabled(): boolean {
      return this.hasAttribute("disabled");
    }

    #render(): void {
      const on = this.#on();
      const checked = String(on);
      if (this.getAttribute("aria-checked") !== checked) this.setAttribute("aria-checked", checked);
      if (this.#disabled()) {
        this.removeAttribute("tabindex");
        this.setAttribute("aria-disabled", "true");
      } else {
        if (this.getAttribute("tabindex") !== "0") this.setAttribute("tabindex", "0");
        this.removeAttribute("aria-disabled");
      }
      const name = toggleNameOf(this.getAttribute("label"));
      if (name !== null) {
        this.#named = true;
        if (this.getAttribute("aria-label") !== name) this.#write(name);
      } else if (this.#named) {
        this.#named = false;
        this.#write(this.#own);
      }
      const states = this.#internals.states;
      if (on) states.add("on");
      else states.delete("on");
      if (toggleToneOf(this.getAttribute("tone")) === "danger") states.add("danger");
      else states.delete("danger");
    }

    #write(name: string | null): void {
      this.#writing = name;
      if (name === null) this.removeAttribute("aria-label");
      else this.setAttribute("aria-label", name);
      this.#writing = undefined;
    }

    #key(event: KeyboardEvent): void {
      const press = toggleKeyOf(event);
      if (press === null || this.#disabled()) return;
      // Space and Enter are taken from the page, so Space does not scroll it.
      event.preventDefault();
      if (press === "ask") this.#ask();
    }

    #ask(): void {
      const asked = askedOf(this.#on(), { disabled: this.#disabled() });
      if (asked === null) return;
      this.dispatchEvent(new CustomEvent(TOGGLE_CHANGE_EVENT, { bubbles: true, composed: true, detail: { on: asked } }));
    }
  }

  customElements.define(TAG, MoxiToggle);
}
