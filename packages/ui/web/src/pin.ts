// <moxi-ui-pin kind key label [own]>: the control a page puts in a row to pin the thing
// the row shows, defined by client.js so that every page can place it. Like the row, it
// is built with DOM calls and text nodes and styled by one adopted stylesheet in its own
// shadow root.
//
// One quiet text button in the row's own size: `Pin`, or `Pinned` while the thing is
// pinned. Its accessible name is `Pin <label>` or `Unpin <label>`. Both words sit in one
// cell, the one not shown kept hidden, so the button takes the same room in both states.
// `Pinned` always shows. `Pin` shows while the control is hovered or has keyboard focus,
// on a device without hover, and where the page asks: its opacity is
// `var(--moxi-pin-shown, 0)`, so a page writes `.row:hover { --moxi-pin-shown: 1 }`. It
// is always in the tab order and always there for a screen reader.
//
// It draws nothing, and asks for nothing, while no installed module announces its kind
// (`pin_kind`), unless it carries `own`: then the page that placed it shows that kind's
// pins itself. It draws nothing on the phone, through the gateway, nor without a kind, a
// key and a label. A key over 300 characters also hides the control. It follows a change
// of the modules.
//
// A press pins or unpins; while its request is out the button is `aria-disabled`, keeps
// the focus and takes no second press. After pinning a toast says `Pinned <label>.` with
// `Undo`, which unpins. A successful unpin shows no toast. A failed or uncertain answer
// shows its message in a toast.
// A click on it, or Enter or Space on it, doesn't reach the row around it. `toggle()`
// does what a press does.

/** The attributes it reads. */
export const PIN_ATTRIBUTES = ["kind", "key", "label", "own"] as const;

/** One pin, as the topic `ui.pins` carries it. */
export interface Pin {
  kind: string;
  key: string;
  label: string;
  /** When it was pinned, UTC, `YYYY-MM-DDTHH:MM:SSZ`. */
  at: string;
}

/** What `pin` and `unpin` resolve with. `text` is the message to show, or "" when `ok`. */
export interface PinAnswer {
  ok: boolean;
  text: string;
}

/** The words for an act that got no answer. */
export const NO_ANSWER = "No answer from the shell. Look whether it is pinned before you try again.";

const KIND = /^[a-z0-9]+(-[a-z0-9]+)*$/;
const KIND_MAX = 32;
const KEY_MAX = 300;
const LABEL_MAX = 200;
const LINE_BREAK = /[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/;

/** Whether `value` is a pin's kind: lower-case words joined by hyphens, at most 32. */
export function isPinKind(value: unknown): value is string {
  return typeof value === "string" && value.length <= KIND_MAX && KIND.test(value);
}

/** Whether `value` is one line and not blank, as a pin's key and label are. */
export function isPinText(value: unknown): value is string {
  return typeof value === "string" && value.trim() !== "" && !LINE_BREAK.test(value);
}

/** Shortens a label to the store's limit, counting Unicode code points. */
export function pinLabel(label: string): string {
  if (label.length <= LABEL_MAX) return label;
  const characters = Array.from(label);
  return characters.length <= LABEL_MAX ? label : `${characters.slice(0, LABEL_MAX - 1).join("")}…`;
}

/** The pins of a value of `ui.pins` or of the pin act's answer, or null when it holds
 * none. */
export function pinsOf(value: unknown): Pin[] | null {
  const listed = (value as { pins?: unknown } | null)?.pins;
  if (!Array.isArray(listed)) return null;
  return listed.filter((item): item is Pin => typeof item === "object" && item !== null
    && ["kind", "key", "label", "at"].every((name) => typeof (item as Record<string, unknown>)[name] === "string"))
    .map((item) => ({ kind: item.kind, key: item.key, label: item.label, at: item.at }));
}

/** Whether `pins` holds the pin of `kind` and `key`. */
export function isPinned(pins: readonly Pin[], kind: string, key: string): boolean {
  return pins.some((item) => item.kind === kind && item.key === key);
}

/** The words for a refusal or an act whose result is unknown. */
export function refusalText(status: number, data: unknown): string {
  if (status === 0) return NO_ANSWER;
  if (status < 400 || status >= 500) {
    return `The shell returned status ${status}. Look whether it is pinned before you try again.`;
  }
  const refused = (data as { refused?: unknown } | null)?.refused;
  if (typeof refused === "string" && refused.trim() !== "") return refused;
  return `The shell refused the change (status ${status}). Nothing was changed.`;
}

/** What the control asks of client.js. */
export interface PinDeps {
  gateway(): boolean;
  /** Whether an installed module announces `kind`. */
  announced(kind: string): boolean;
  /** Calls `fn` at each change of the modules; gives the function that ends it. */
  onModules(fn: () => void): () => void;
  pins(fn: (pins: Pin[]) => void): () => void;
  pin(kind: string, key: string, label: string): Promise<PinAnswer>;
  unpin(kind: string, key: string): Promise<PinAnswer>;
  toast(text: string, action?: { label: string; run: () => void }): unknown;
}

const TAG = "moxi-ui-pin";
/** The keys that press a button, which stay with the control. */
const PRESS_KEYS = new Set(["Enter", " "]);

const CSS = `
:host { display: inline-block; flex: none; vertical-align: middle; }
:host([hidden]) { display: none; }
*, *::before, *::after { box-sizing: border-box; }
button { display: inline-grid; align-items: center; justify-items: center; min-height: 26px; margin: 0;
         padding: 0 var(--moxi-space-2); border: 0; border-radius: var(--moxi-radius); background: none;
         color: var(--moxi-text-dim); font: inherit; font-size: var(--moxi-font-size-sm); line-height: 1.2;
         cursor: pointer; opacity: var(--moxi-pin-shown, 0); }
button[hidden] { display: none; }
button:hover, button:focus-visible { opacity: 1; }
button:focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
button[data-pinned] { color: var(--moxi-text); opacity: 1; }
button[aria-disabled="true"] { cursor: progress; }
.word { grid-area: 1 / 1; white-space: nowrap; }
.word[data-off] { visibility: hidden; }
@media (hover: none) { button { opacity: 1; } }
@media (pointer: coarse) { button { min-height: var(--moxi-control-height); } }
`;

/** Defines `<moxi-ui-pin>` once. */
export function definePin(deps: PinDeps): void {
  if (customElements.get(TAG)) return;
  let sheet: CSSStyleSheet | null = null;

  class MoxiPin extends HTMLElement {
    #button = document.createElement("button");
    #pin = document.createElement("span");
    #pinned = document.createElement("span");
    #stopModules: (() => void) | null = null;
    #stopPins: (() => void) | null = null;
    /** The pins last heard while the control listens; empty while it doesn't. */
    #list: Pin[] = [];
    #isPinned = false;
    #busy = false;

    static get observedAttributes(): string[] {
      return [...PIN_ATTRIBUTES];
    }

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      if (sheet === null) {
        sheet = new CSSStyleSheet();
        sheet.replaceSync(CSS);
      }
      root.adoptedStyleSheets = [sheet];
      this.#button.type = "button";
      this.#button.hidden = true;
      for (const [word, text] of [[this.#pin, "Pin"], [this.#pinned, "Pinned"]] as const) {
        word.className = "word";
        word.setAttribute("aria-hidden", "true");
        word.append(document.createTextNode(text));
      }
      this.#button.append(this.#pin, this.#pinned);
      this.#button.addEventListener("click", (event) => {
        event.stopPropagation();
        void this.toggle();
      });
      for (const type of ["keydown", "keyup"] as const) {
        this.#button.addEventListener(type, (event) => {
          if (PRESS_KEYS.has(event.key)) event.stopPropagation();
        });
      }
      root.append(this.#button);
    }

    connectedCallback(): void {
      this.#stopModules ??= deps.onModules(() => this.#sync());
      this.#sync();
    }

    disconnectedCallback(): void {
      this.#stopModules?.();
      this.#stopModules = null;
      this.#listen(false);
    }

    attributeChangedCallback(): void {
      if (this.isConnected) this.#sync();
    }

    /** Pins the thing, or unpins it while it is pinned, as a press does. Does nothing
     * while the control draws nothing or its request is out. */
    async toggle(): Promise<void> {
      const what = this.#what();
      if (what === null || this.#busy) return;
      const [kind, key, name] = what;
      const label = pinLabel(name);
      const pinning = !this.#isPinned;
      this.#busy = true;
      this.#button.setAttribute("aria-disabled", "true");
      let answer: PinAnswer;
      try {
        answer = pinning ? await deps.pin(kind, key, label) : await deps.unpin(kind, key);
      } finally {
        this.#busy = false;
        this.#button.removeAttribute("aria-disabled");
      }
      if (!answer.ok) {
        deps.toast(answer.text);
        return;
      }
      if (pinning) {
        deps.toast(`Pinned ${label}.`, { label: "Undo", run: () => {
          void deps.unpin(kind, key).then((undone) => {
            if (!undone.ok) deps.toast(undone.text);
          });
        } });
      }
    }

    /** `[kind, key, label]` while the control draws, else null. */
    #what(): [string, string, string] | null {
      const kind = this.getAttribute("kind");
      const key = this.getAttribute("key");
      const label = this.getAttribute("label");
      if (deps.gateway() || !isPinKind(kind) || !isPinText(key) || !isPinText(label)) return null;
      if (key.length > KEY_MAX && Array.from(key).length > KEY_MAX) return null;
      if (!this.hasAttribute("own") && !deps.announced(kind)) return null;
      return [kind, key, label];
    }

    #sync(): void {
      const what = this.#what();
      this.#listen(what !== null);
      this.#button.hidden = what === null;
      this.#draw();
    }

    #listen(on: boolean): void {
      if (on && this.#stopPins === null) {
        this.#stopPins = deps.pins((pins) => {
          this.#list = pins;
          this.#draw();
        });
      } else if (!on && this.#stopPins !== null) {
        this.#stopPins();
        this.#stopPins = null;
        this.#list = [];
      }
    }

    #draw(): void {
      const what = this.#what();
      this.#isPinned = what !== null && isPinned(this.#list, what[0], what[1]);
      const label = this.getAttribute("label") ?? "";
      this.#button.toggleAttribute("data-pinned", this.#isPinned);
      this.#pin.toggleAttribute("data-off", this.#isPinned);
      this.#pinned.toggleAttribute("data-off", !this.#isPinned);
      this.#button.setAttribute("aria-label", `${this.#isPinned ? "Unpin" : "Pin"} ${label}`);
    }
  }

  customElements.define(TAG, MoxiPin);
}
