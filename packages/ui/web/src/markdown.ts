// <moxi-ui-markdown>: the safe Markdown reader, defined by client.js so that every page
// can place it. Its `text` is parsed by `markdown-model.ts` and drawn with DOM calls and
// text nodes only, never HTML strings, in its own shadow root: raw HTML in a document
// stays text, a link opens only a web or mail address, in a new tab, and an image is its
// alt text.
//
// Each heading carries its id. With `show-contents` set, a margin at the right lists the
// document's contents, each a button that brings its heading into view, above whatever
// the page puts in the `margin` slot. At 720 px and under the margin moves above the
// document and the contents list is not drawn. `contents` (the property) gives the
// headings the list holds.

import type { Heading, MarkdownElement } from "./client.ts";
import { parseMarkdown } from "./markdown-model.ts";
import type { Block, Inline } from "./markdown-model.ts";

const TAG = "moxi-ui-markdown";

const STYLE = `
:host { display: block; min-width: 0; color: var(--moxi-text); font-size: 14px; line-height: 1.6; }
:host([hidden]) { display: none; }
*, *::before, *::after { box-sizing: border-box; }
.body { min-width: 0; }
:host([show-contents]) .body { display: grid; grid-template-columns: minmax(0, 1fr) 196px; gap: 32px; }
.margin { display: none; }
:host([show-contents]) .margin {
  display: block; position: sticky; top: 12px; align-self: start; padding-top: 4px; font-size: 13px; min-width: 0;
}
.toc h3 { margin: 0 0 4px; font-size: 13px; font-weight: 600; color: var(--moxi-text-dim); }
.toc ul { list-style: none; margin: 0 0 18px; padding: 0; }
.toc li { padding: 3px 0; line-height: 1.35; }
.toc li[data-level="3"] { padding-left: 12px; }
.toc button {
  padding: 0; border: 0; background: none; color: var(--moxi-text-dim); font: inherit; text-align: left;
  cursor: pointer; overflow-wrap: anywhere;
}
.toc button:hover { color: var(--moxi-text); }
.doc { min-width: 0; overflow-wrap: anywhere; }
.doc > :first-child { margin-top: 0; }
h1, h2, h3, h4, h5, h6 { margin: 1.4em 0 0.4em; line-height: 1.3; scroll-margin-top: 12px; }
h1 { font-size: 20px; } h2 { font-size: 17px; } h3 { font-size: 15px; } h4, h5, h6 { font-size: 14px; }
h1:focus, h2:focus, h3:focus { outline: none; }
p, ul, ol, blockquote, pre, table { margin: 0 0 0.8em; }
ul, ol { padding-left: 1.4em; }
li > p { margin: 0; }
li > ul, li > ol { margin: 0.2em 0; }
code { font-family: var(--moxi-font-mono); font-size: 0.92em; padding: 0 3px; border: 1px solid var(--moxi-border);
       border-radius: 3px; background: var(--moxi-bg-sunken); }
pre { padding: 10px 12px; overflow: auto; border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius);
      background: var(--moxi-bg-sunken); line-height: 1.45; }
pre code { padding: 0; border: 0; background: none; font-size: 12.5px; white-space: pre; }
blockquote { padding: 0 0 0 12px; border-left: 3px solid var(--moxi-border-strong); color: var(--moxi-text-dim); }
hr { margin: 1.2em 0; border: 0; border-top: 1px solid var(--moxi-border); }
table { display: block; max-width: 100%; overflow: auto; border-collapse: collapse; font-size: 13px; }
th, td { padding: 4px 10px; border: 1px solid var(--moxi-border); vertical-align: top; }
th { background: var(--moxi-bg-sunken); font-weight: 600; }
a { color: var(--moxi-text); text-decoration: underline; }
a:focus-visible, button:focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
.ref { text-decoration: underline dotted; }
@media (max-width: 720px) {
  :host([show-contents]) .body { display: flex; flex-direction: column; gap: 10px; }
  :host([show-contents]) .margin { position: static; order: -1; padding-top: 0; }
  .toc { display: none; }
}
`;

function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (cls !== undefined) node.className = cls;
  return node;
}

function inline(pieces: readonly Inline[]): Node[] {
  return pieces.map((piece) => {
    switch (piece.kind) {
      case "text":
        return document.createTextNode(piece.text);
      case "code": {
        const node = el("code");
        node.textContent = piece.text;
        return node;
      }
      case "strong":
      case "em": {
        const node = el(piece.kind === "strong" ? "strong" : "em");
        node.append(...inline(piece.children));
        return node;
      }
      case "link": {
        if (piece.href === null) {
          const node = el("span", "ref");
          node.append(...inline(piece.children));
          return node;
        }
        const node = el("a");
        node.href = piece.href;
        node.target = "_blank";
        node.rel = "noopener noreferrer";
        node.append(...inline(piece.children));
        return node;
      }
    }
  });
}

function blocks(list: readonly Block[]): Node[] {
  return list.map((block) => {
    switch (block.kind) {
      case "heading": {
        const node = el(`h${Math.min(6, Math.max(1, block.level))}` as "h1");
        node.id = block.id;
        node.tabIndex = -1;
        node.append(...inline(block.children));
        return node;
      }
      case "paragraph": {
        const node = el("p");
        node.append(...inline(block.children));
        return node;
      }
      case "code": {
        const pre = el("pre");
        const code = el("code");
        code.textContent = block.text;
        if (block.lang !== "") pre.dataset.lang = block.lang;
        pre.append(code);
        return pre;
      }
      case "list": {
        const node = el(block.ordered ? "ol" : "ul");
        if (block.ordered && block.start !== 1) (node as HTMLOListElement).start = block.start;
        for (const item of block.items) {
          const li = el("li");
          li.append(...blocks(item));
          node.append(li);
        }
        return node;
      }
      case "quote": {
        const node = el("blockquote");
        node.append(...blocks(block.children));
        return node;
      }
      case "table": {
        const table = el("table");
        const head = el("thead");
        const row = el("tr");
        block.head.forEach((cell, column) => {
          const th = el("th");
          if (block.align[column] !== null) th.style.textAlign = block.align[column] as string;
          th.append(...inline(cell));
          row.append(th);
        });
        head.append(row);
        const body = el("tbody");
        for (const cells of block.rows) {
          const tr = el("tr");
          cells.forEach((cell, column) => {
            const td = el("td");
            if (block.align[column] !== null) td.style.textAlign = block.align[column] as string;
            td.append(...inline(cell));
            tr.append(td);
          });
          body.append(tr);
        }
        table.append(head, body);
        return table;
      }
      case "rule":
        return el("hr");
    }
  });
}

/** Defines `<moxi-ui-markdown>` once. */
export function defineMarkdown(): void {
  if (customElements.get(TAG)) return;
  let sheet: CSSStyleSheet | null = null;

  class MoxiMarkdown extends HTMLElement implements MarkdownElement {
    #text = "";
    #contents: readonly Heading[] = [];
    #doc: HTMLElement | null = null;
    #toc: HTMLElement | null = null;

    get text(): string {
      return this.#text;
    }

    set text(value: string) {
      this.#text = typeof value === "string" ? value : "";
      this.#draw();
    }

    get contents(): readonly Heading[] {
      return this.#contents;
    }

    connectedCallback(): void {
      if (this.shadowRoot !== null) return;
      const root = this.attachShadow({ mode: "open" });
      if (sheet === null) {
        sheet = new CSSStyleSheet();
        sheet.replaceSync(STYLE);
      }
      root.adoptedStyleSheets = [sheet];
      const body = el("div", "body");
      const doc = el("div", "doc");
      doc.dataset.part = "doc";
      const margin = el("div", "margin");
      const toc = el("nav", "toc");
      toc.setAttribute("aria-label", "Contents");
      const slot = document.createElement("slot");
      slot.name = "margin";
      margin.append(toc, slot);
      body.append(doc, margin);
      root.append(body);
      this.#doc = doc;
      this.#toc = toc;
      this.#draw();
    }

    #draw(): void {
      const parsed = parseMarkdown(this.#text);
      this.#contents = parsed.contents;
      if (this.#doc === null || this.#toc === null) return;
      this.#doc.replaceChildren(...blocks(parsed.blocks));
      const doc = this.#doc;
      if (parsed.contents.length === 0) {
        this.#toc.replaceChildren();
        return;
      }
      const title = el("h3");
      title.textContent = "Contents";
      const list = el("ul");
      for (const heading of parsed.contents) {
        const li = el("li");
        li.dataset.level = String(heading.level);
        const go = el("button");
        go.type = "button";
        go.textContent = heading.text;
        go.addEventListener("click", () => {
          const target = doc.querySelector<HTMLElement>(`#${CSS.escape(heading.id)}`);
          target?.scrollIntoView({ block: "start" });
          target?.focus({ preventScroll: true });
        });
        li.append(go);
        list.append(li);
      }
      this.#toc.replaceChildren(title, list);
    }
  }

  customElements.define(TAG, MoxiMarkdown);
}
