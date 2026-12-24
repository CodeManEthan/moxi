// <moxi-ui-notice>: one framed notice, defined by client.js so that every page can place
// it. Like the row, it is built with DOM calls and text nodes and styled by one adopted
// stylesheet in its own shadow root.
//
// `kind="failure"` draws the problem icon in the failed state's colour, `kind="waiting"`
// the amber diamond of a step waiting on you; either way the box is neutral and nothing
// else takes a colour. Then the bold `summary`, the dim `cause` (what went wrong and the
// fix), and, when the page puts anything in the `detail` slot, that detail folded behind
// a button with the words of `more` ("Show the detail" when unset) and a Copy button that
// copies the detail's text. A notice tells one cause once: the page groups reads that
// failed for one cause into one notice, their list in the detail.

/** The attributes it reads. */
export const NOTICE_ATTRIBUTES = ["kind", "summary", "cause", "more"] as const;
/** The kinds of notice. Any other value draws a failure's box with no icon. */
export const NOTICE_KINDS = ["failure", "waiting"] as const;
export type NoticeKind = (typeof NOTICE_KINDS)[number];
/** The slot for the folded detail. */
export const NOTICE_DETAIL_SLOT = "detail";
/** The fold's words when the page gives no `more`. */
export const MORE = "Show the detail";
/** What the Copy button reads: before a copy, after one, and after one that failed. */
export const COPY_WORDS = Object.freeze({ ready: "Copy", copied: "Copied", failed: "Not copied" });

/** What a notice draws. */
export interface NoticePlan {
  kind: NoticeKind | null;
  summary: string | null;
  cause: string | null;
  /** The fold and Copy, drawn only with a detail: the fold's words, as they read now. */
  fold: string | null;
}

/**
 * The plan for the attributes `get` reads, whether the page put a detail in the slot and
 * whether it is unfolded. The fold reads `more` while folded; unfolded, a `more` that
 * starts with "Show " reads "Hide " and the rest ("Hide the 3 reads"), any other the same.
 */
export function noticePlan(get: (name: string) => string | null, hasDetail: boolean, unfolded: boolean): NoticePlan {
  const text = (name: string): string | null => {
    const value = get(name);
    return value === null || value.trim() === "" ? null : value;
  };
  const kind = get("kind");
  const more = text("more") ?? MORE;
  const fold = !hasDetail ? null : unfolded && more.startsWith("Show ") ? `Hide ${more.slice(5)}` : more;
  return {
    kind: (NOTICE_KINDS as readonly string[]).includes(kind ?? "") ? (kind as NoticeKind) : null,
    summary: text("summary"),
    cause: text("cause"),
    fold,
  };
}

/** The text Copy writes for the detail's lines: each trimmed, blank ones left out, one a
 * line. */
export function copyText(lines: readonly string[]): string {
  return lines.map((line) => line.trim()).filter((line) => line !== "").join("\n");
}

/** The detail's lines from the elements in its slot: each element's own children a line
 * each, or the element as one line when it has none; a text node is a line of its own. */
function detailLines(nodes: readonly Node[]): string[] {
  return nodes.flatMap((node) => {
    if (!(node instanceof Element)) return [node.textContent ?? ""];
    const children = [...node.children];
    return children.length === 0 ? [node.textContent ?? ""] : children.map((child) => child.textContent ?? "");
  });
}

const TAG = "moxi-ui-notice";

const CSS = `
:host { display: block; min-width: 0; color: var(--moxi-text); font-size: 14px; }
:host([hidden]) { display: none; }
*, *::before, *::after { box-sizing: border-box; }
.box { display: grid; grid-template-columns: auto minmax(0, 1fr); column-gap: 10px; padding: 12px 16px;
       border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius-lg);
       background: var(--moxi-bg-raised); }
.box.bare { grid-template-columns: minmax(0, 1fr); }
.bare .mark { display: none; }
.bare .words { grid-column: 1; }
.mark { grid-column: 1; display: inline-flex; align-items: center; height: 20px; }
.failure .mark { color: var(--moxi-state-failed); }
.words { grid-column: 2; min-width: 0; overflow-wrap: anywhere; }
.summary { font-weight: 600; line-height: 20px; }
.cause { margin-top: 2px; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
.acts { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }
button { display: inline-flex; align-items: center; gap: 6px; height: 26px; padding: 0 10px;
         border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
         background: var(--moxi-bg-raised); color: var(--moxi-text); font: inherit; font-size: 13px; cursor: pointer; }
button:hover { background: var(--moxi-bg-hover); }
button:focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
button[aria-expanded="true"] moxi-ui-icon { transform: rotate(180deg); }
.detail { margin-top: 8px; padding: 8px 10px; border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius);
          background: var(--moxi-bg-sunken); font-size: 13px; overflow-wrap: anywhere; }
::slotted(ul), ::slotted(ol) { margin: 0; padding-left: 18px; }
::slotted(p) { margin: 0; }
[hidden] { display: none; }
`;

/** Defines `<moxi-ui-notice>` once. */
export function defineNotice(): void {
  if (customElements.get(TAG)) return;
  let sheet: CSSStyleSheet | null = null;

  class MoxiNotice extends HTMLElement {
    #box = document.createElement("div");
    #mark = document.createElement("span");
    #summary = document.createElement("div");
    #cause = document.createElement("div");
    #acts = document.createElement("div");
    #fold = document.createElement("button");
    #foldWords = document.createElement("span");
    #copy = document.createElement("button");
    #detail = document.createElement("div");
    #slot = document.createElement("slot");
    #unfolded = false;

    static get observedAttributes(): string[] {
      return [...NOTICE_ATTRIBUTES];
    }

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      if (sheet === null) {
        sheet = new CSSStyleSheet();
        sheet.replaceSync(CSS);
      }
      root.adoptedStyleSheets = [sheet];
      this.#mark.className = "mark";
      const words = document.createElement("div");
      words.className = "words";
      this.#summary.className = "summary";
      this.#cause.className = "cause";
      this.#acts.className = "acts";
      this.#fold.type = "button";
      const chevron = document.createElement("moxi-ui-icon");
      chevron.setAttribute("name", "chevron");
      this.#fold.append(this.#foldWords, chevron);
      this.#fold.setAttribute("aria-controls", "detail");
      this.#copy.type = "button";
      const copyIcon = document.createElement("moxi-ui-icon");
      copyIcon.setAttribute("name", "copy");
      this.#copy.append(copyIcon, COPY_WORDS.ready);
      this.#acts.append(this.#fold, this.#copy);
      this.#detail.className = "detail";
      this.#detail.id = "detail";
      this.#slot.name = NOTICE_DETAIL_SLOT;
      this.#detail.append(this.#slot);
      words.append(this.#summary, this.#cause, this.#acts, this.#detail);
      this.#box.append(this.#mark, words);
      root.append(this.#box);
      this.#slot.addEventListener("slotchange", () => this.#render());
      this.#fold.addEventListener("click", () => {
        this.#unfolded = !this.#unfolded;
        this.#render();
      });
      this.#copy.addEventListener("click", () => {
        void this.#copyDetail();
      });
      this.#render();
    }

    attributeChangedCallback(): void {
      this.#render();
    }

    async #copyDetail(): Promise<void> {
      const text = copyText(detailLines(this.#slot.assignedNodes()));
      let words: string = COPY_WORDS.copied;
      try {
        await navigator.clipboard.writeText(text);
      } catch {
        words = COPY_WORDS.failed;
      }
      this.#copy.lastChild?.replaceWith(words);
    }

    #render(): void {
      const hasDetail = this.#slot.assignedNodes().some((node) => node instanceof Element
        || (node.textContent ?? "").trim() !== "");
      const plan = noticePlan((name) => this.getAttribute(name), hasDetail, this.#unfolded);
      this.#box.className = `box ${plan.kind ?? "bare"}`;
      if (plan.kind === "failure") {
        const icon = document.createElement("moxi-ui-icon");
        icon.setAttribute("name", "problem");
        this.#mark.replaceChildren(icon);
      } else if (plan.kind === "waiting") {
        const mark = document.createElement("moxi-ui-mark");
        mark.setAttribute("plain", "");
        mark.setAttribute("state", "yours");
        this.#mark.replaceChildren(mark);
      } else {
        this.#mark.replaceChildren();
      }
      this.#summary.textContent = plan.summary ?? "";
      this.#summary.hidden = plan.summary === null;
      this.#cause.textContent = plan.cause ?? "";
      this.#cause.hidden = plan.cause === null;
      this.#acts.hidden = plan.fold === null;
      this.#foldWords.textContent = plan.fold ?? "";
      this.#fold.setAttribute("aria-expanded", plan.fold !== null && this.#unfolded ? "true" : "false");
      this.#detail.hidden = plan.fold === null || !this.#unfolded;
    }
  }

  customElements.define(TAG, MoxiNotice);
}
