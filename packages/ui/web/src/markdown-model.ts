// The Markdown reader's parser, which needs no document: Markdown text to a tree of
// blocks and inline pieces that `<moxi-ui-markdown>` draws with DOM calls and text nodes.
//
// It reads what a skill's or an agent's file holds: a front matter block at the top (left
// out), ATX headings, paragraphs, fenced code, lists (nested by indent), block quotes,
// pipe tables and rules; inline code, strong and emphasis, links and autolinks, and
// backslash escapes. Raw HTML is never markup here: it stays text, so a document can
// show it but never run it. A link keeps its target only for an `http:`, `https:` or
// `mailto:` address; any other (a relative path, `javascript:`) is drawn as its words
// alone. An image is drawn as its alt text, so a document fetches nothing.
//
// Each heading gets an id from its words, unique within the document, and the headings
// of levels 1 to 3 are the document's contents.

/** One inline piece of text. */
export type Inline =
  | { kind: "text"; text: string }
  | { kind: "code"; text: string }
  | { kind: "strong"; children: Inline[] }
  | { kind: "em"; children: Inline[] }
  | { kind: "link"; href: string | null; children: Inline[] };

/** How a table column is aligned. */
export type Align = "left" | "center" | "right" | null;

/** One block of the document. */
export type Block =
  | { kind: "heading"; level: number; id: string; children: Inline[] }
  | { kind: "paragraph"; children: Inline[] }
  | { kind: "code"; lang: string; text: string }
  | { kind: "list"; ordered: boolean; start: number; items: Block[][] }
  | { kind: "quote"; children: Block[] }
  | { kind: "table"; align: Align[]; head: Inline[][]; rows: Inline[][][] }
  | { kind: "rule" };

import type { Heading } from "./client.ts";

/** A parsed document. */
export interface Parsed {
  blocks: Block[];
  contents: Heading[];
}

/** The deepest heading level the contents list. */
export const CONTENTS_DEPTH = 3;

const FENCE = /^( {0,3})(`{3,}|~{3,})\s*([^`\s]*)[^`]*$/;
const HEADING = /^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$/;
const RULE = /^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$/;
const QUOTE = /^ {0,3}>[ ]?(.*)$/;
const ITEM = /^( *)([-*+]|\d{1,9}[.)])(?:[ \t]+(.*)|$)/;
const DELIMITER_ROW = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;
const SAFE_LINK = /^(https?:|mailto:)/i;

function indentOf(line: string): number {
  return line.length - line.trimStart().length;
}

function isBlank(line: string): boolean {
  return line.trim() === "";
}

function isTableStart(lines: readonly string[], position: number): boolean {
  return lines[position].includes("|") && position + 1 < lines.length && lines[position + 1].includes("-")
    && DELIMITER_ROW.test(lines[position + 1]);
}

/** Whether `line` starts a block other than a paragraph, so a paragraph ends before it. */
function startsBlock(lines: readonly string[], position: number): boolean {
  const line = lines[position];
  return FENCE.test(line) || HEADING.test(line) || RULE.test(line) || QUOTE.test(line)
    || (ITEM.exec(line)?.[3] ?? "").trim() !== "" || isTableStart(lines, position);
}

/** The table row's cells, its outer pipes left off; `\|` stays a pipe inside a cell. */
function cells(line: string): string[] {
  let text = line.trim();
  if (text.startsWith("|")) text = text.slice(1);
  if (text.endsWith("|") && !text.endsWith("\\|")) text = text.slice(0, -1);
  const out: string[] = [];
  let cell = "";
  for (let i = 0; i < text.length; i += 1) {
    if (text[i] === "\\" && text[i + 1] === "|") {
      cell += "|";
      i += 1;
    } else if (text[i] === "|") {
      out.push(cell.trim());
      cell = "";
    } else {
      cell += text[i];
    }
  }
  out.push(cell.trim());
  return out;
}

function alignOf(cell: string): Align {
  const left = cell.startsWith(":");
  const right = cell.endsWith(":");
  return left && right ? "center" : right ? "right" : left ? "left" : null;
}

/** The text without its front matter: a block between `---` lines at the very top. */
export function withoutFrontMatter(lines: readonly string[]): readonly string[] {
  if (lines[0]?.trim() !== "---") return lines;
  for (let position = 1; position < lines.length; position += 1) {
    if (lines[position].trim() === "---" || lines[position].trim() === "...") return lines.slice(position + 1);
  }
  return lines;
}

/** Parses `source` into its blocks and contents. */
export function parseMarkdown(source: string): Parsed {
  const lines = withoutFrontMatter(source.replace(/\r\n?/g, "\n").replace(/\t/g, "    ").split("\n"));
  const ids = new Map<string, number>();
  const contents: Heading[] = [];
  const blocks = parseBlocks(lines, { ids, contents }, 0);
  return { blocks, contents };
}

interface Headings {
  ids: Map<string, number>;
  contents: Heading[];
}

/** How deep blocks nest (lists and quotes); deeper text is drawn as paragraphs. */
const MAX_DEPTH = 12;

function parseBlocks(lines: readonly string[], headings: Headings, depth: number): Block[] {
  const blocks: Block[] = [];
  let position = 0;
  while (position < lines.length) {
    const line = lines[position];
    if (isBlank(line)) {
      position += 1;
      continue;
    }
    const fence = FENCE.exec(line);
    if (fence !== null) {
      const mark = fence[2];
      const body: string[] = [];
      position += 1;
      while (position < lines.length) {
        const close = lines[position].trim();
        if (close.startsWith(mark[0].repeat(mark.length)) && /^(`+|~+)$/.test(close) && close[0] === mark[0]) {
          position += 1;
          break;
        }
        body.push(lines[position].slice(Math.min(fence[1].length, indentOf(lines[position]))));
        position += 1;
      }
      blocks.push({ kind: "code", lang: fence[3], text: body.join("\n") });
      continue;
    }
    const heading = HEADING.exec(line);
    if (heading !== null) {
      const children = parseInline(heading[2] ?? "");
      const text = plainText(children);
      const id = uniqueId(slug(text), headings.ids);
      const level = heading[1].length;
      blocks.push({ kind: "heading", level, id, children });
      if (level <= CONTENTS_DEPTH && text !== "") headings.contents.push({ id, level, text });
      position += 1;
      continue;
    }
    if (RULE.test(line)) {
      blocks.push({ kind: "rule" });
      position += 1;
      continue;
    }
    if (isTableStart(lines, position)) {
      const head = cells(line);
      const align = cells(lines[position + 1]).map(alignOf);
      position += 2;
      const rows: Inline[][][] = [];
      while (position < lines.length && !isBlank(lines[position]) && lines[position].includes("|")) {
        const row = cells(lines[position]);
        rows.push(head.map((_, column) => parseInline(row[column] ?? "")));
        position += 1;
      }
      blocks.push({ kind: "table", align: head.map((_, column) => align[column] ?? null),
                    head: head.map((cell) => parseInline(cell)), rows });
      continue;
    }
    if (QUOTE.test(line) && depth < MAX_DEPTH) {
      const inner: string[] = [];
      while (position < lines.length) {
        const quoted = QUOTE.exec(lines[position]);
        if (quoted !== null) inner.push(quoted[1]);
        else if (!isBlank(lines[position]) && inner.length > 0 && !isBlank(inner[inner.length - 1])
                 && !startsBlock(lines, position)) inner.push(lines[position]);
        else break;
        position += 1;
      }
      blocks.push({ kind: "quote", children: parseBlocks(inner, headings, depth + 1) });
      continue;
    }
    const item = ITEM.exec(line);
    if (item !== null && depth < MAX_DEPTH) {
      position = parseList(lines, position, blocks, headings, depth);
      continue;
    }
    const para: string[] = [line.trim()];
    position += 1;
    while (position < lines.length && !isBlank(lines[position]) && !startsBlock(lines, position)) {
      para.push(lines[position].trim());
      position += 1;
    }
    blocks.push({ kind: "paragraph", children: parseInline(para.join(" ")) });
  }
  return blocks;
}

/** Parses the list that starts at `start`, pushes it onto `blocks` and gives the line
 * after it. */
function parseList(lines: readonly string[], start: number, blocks: Block[], headings: Headings, depth: number): number {
  const first = ITEM.exec(lines[start]) as RegExpExecArray;
  const base = first[1].length;
  const ordered = /\d/.test(first[2]);
  const items: Block[][] = [];
  let position = start;
  while (position < lines.length) {
    const item = ITEM.exec(lines[position]);
    if (item === null || item[1].length !== base || /\d/.test(item[2]) !== ordered) break;
    const content = base + item[2].length + 1;
    const nested = Math.min(content, base + 2);
    const body: string[] = [item[3] ?? ""];
    position += 1;
    while (position < lines.length) {
      const line = lines[position];
      if (isBlank(line)) {
        let next = position + 1;
        while (next < lines.length && isBlank(lines[next])) next += 1;
        if (next < lines.length && indentOf(lines[next]) >= nested) {
          body.push("");
          position += 1;
          continue;
        }
        break;
      }
      const indent = indentOf(line);
      if (indent >= nested) {
        body.push(line.slice(Math.min(indent, content)));
        position += 1;
        continue;
      }
      if (ITEM.test(line) || startsBlock(lines, position) || isBlank(body[body.length - 1])) break;
      // A line that carries on the item's paragraph without its indent.
      body.push(line.trim());
      position += 1;
    }
    items.push(parseBlocks(body, headings, depth + 1));
    // Blank lines between two items of the list.
    let next = position;
    while (next < lines.length && isBlank(lines[next])) next += 1;
    const again = next < lines.length ? ITEM.exec(lines[next]) : null;
    if (again === null || again[1].length !== base || /\d/.test(again[2]) !== ordered) break;
    position = next;
  }
  blocks.push({ kind: "list", ordered, start: ordered ? Number.parseInt(first[2], 10) : 1, items });
  return position;
}

/** A heading's id from its words: lower case letters and digits joined by hyphens. */
export function slug(text: string): string {
  const words = text.toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9\s-]/g, "").trim().replace(/[\s-]+/g, "-");
  return words === "" ? "section" : words;
}

function uniqueId(base: string, ids: Map<string, number>): string {
  const seen = ids.get(base) ?? 0;
  ids.set(base, seen + 1);
  if (seen === 0) return base;
  let candidate = `${base}-${seen + 1}`;
  while (ids.has(candidate)) candidate = `${candidate}-1`;
  ids.set(candidate, 1);
  return candidate;
}

/** The words of inline pieces, without their marks. */
export function plainText(pieces: readonly Inline[]): string {
  return pieces.map((piece) => ("children" in piece ? plainText(piece.children) : piece.text)).join("");
}

const PUNCTUATION = /[!-/:-@[-`{-~]/;

/** Parses inline Markdown into pieces. */
export function parseInline(source: string, depth = 0): Inline[] {
  const out: Inline[] = [];
  const scan = new Scan(source);
  let text = "";
  const flush = (): void => {
    if (text !== "") out.push({ kind: "text", text });
    text = "";
  };
  let position = 0;
  while (position < source.length) {
    const ch = source[position];
    if (ch === "\\" && position + 1 < source.length && PUNCTUATION.test(source[position + 1])) {
      text += source[position + 1];
      position += 2;
      continue;
    }
    if (ch === "`") {
      let run = 1;
      while (source[position + run] === "`") run += 1;
      const fence = "`".repeat(run);
      let close = source.indexOf(fence, position + run);
      while (close !== -1 && source[close + run] === "`") {
        let end = close;
        while (source[end] === "`") end += 1;
        close = source.indexOf(fence, end);
      }
      if (close === -1) {
        text += fence;
        position += run;
        continue;
      }
      flush();
      let code = source.slice(position + run, close);
      if (code.length > 1 && code.startsWith(" ") && code.endsWith(" ") && code.trim() !== "") code = code.slice(1, -1);
      out.push({ kind: "code", text: code });
      position = close + run;
      continue;
    }
    if (ch === "<") {
      const auto = /^<((?:https?:|mailto:)[^\s<>]+)>/i.exec(source.slice(position));
      if (auto !== null) {
        flush();
        out.push({ kind: "link", href: auto[1], children: [{ kind: "text", text: auto[1].replace(/^mailto:/i, "") }] });
        position += auto[0].length;
        continue;
      }
    }
    if ((ch === "[" || (ch === "!" && source[position + 1] === "[")) && depth < 8) {
      const image = ch === "!";
      const link = linkAt(scan, image ? position + 1 : position);
      if (link !== null) {
        flush();
        const children = parseInline(link.label, depth + 1);
        if (image) {
          if (link.label !== "") out.push({ kind: "text", text: plainText(children) });
        } else {
          out.push({ kind: "link", href: SAFE_LINK.test(link.href) ? link.href : null, children });
        }
        position = link.end;
        continue;
      }
    }
    if ((ch === "*" || ch === "_") && depth < 8) {
      const double = source[position + 1] === ch;
      const mark = double ? ch + ch : ch;
      const close = closingMark(scan, position, mark);
      if (close !== -1) {
        flush();
        const children = parseInline(source.slice(position + mark.length, close), depth + 1);
        out.push(double ? { kind: "strong", children } : { kind: "em", children });
        position = close + mark.length;
        continue;
      }
      text += mark;
      position += mark.length;
      continue;
    }
    text += ch;
    position += 1;
  }
  flush();
  return out;
}

/** Where the emphasis `mark` that opens at `open` closes, or -1 when it does not: it
 * opens before a non-space, closes after one, and `_` neither opens nor closes inside a
 * word. A code span between them is passed over whole. */
function closingMark(scan: Scan, open: number, mark: string): number {
  const { source } = scan;
  const after = source[open + mark.length];
  if (after === undefined || /\s/.test(after)) return -1;
  if (mark[0] === "_" && open > 0 && /[A-Za-z0-9]/.test(source[open - 1])) return -1;
  return scan.closer(mark, open + mark.length + 1);
}

/** The link `[label](href "title")` that starts at `open`, or null. */
function linkAt(scan: Scan, open: number): { label: string; href: string; end: number } | null {
  const { source } = scan;
  const close = scan.bracketClose(open);
  if (close === -1 || source[close + 1] !== "(") return null;
  const target = /^\(\s*<?([^\s()<>]*)>?(?:\s+(?:"[^"]*"|'[^']*'))?\s*\)/.exec(source.slice(close + 1));
  if (target === null) return null;
  return { label: source.slice(open + 1, close), href: target[1], end: close + 1 + target[0].length };
}

/**
 * What one inline text's marks pair with, each worked out once for the whole text, so a
 * paragraph of many marks that never close parses in time linear in its length.
 */
class Scan {
  readonly source: string;
  #closers = new Map<string, Int32Array>();
  #brackets: Int32Array | null = null;

  constructor(source: string) {
    this.source = source;
  }

  /**
   * The first place at or after `from` where the emphasis `mark` closes, or -1: a `mark`
   * after a non-space, a single mark not part of a double, and `_` not before a letter
   * or digit. A backtick with another after it starts a code span, passed over to just
   * past that other.
   */
  closer(mark: string, from: number): number {
    let table = this.#closers.get(mark);
    if (table === undefined) {
      table = this.#closerTable(mark);
      this.#closers.set(mark, table);
    }
    return from < table.length ? table[from] : -1;
  }

  #closerTable(mark: string): Int32Array {
    const { source } = this;
    const length = source.length;
    // `table[position]` is what a scan from `position` finds; filled from the end, since
    // each place's answer is the next one's or a code span's end's.
    const table = new Int32Array(length + 2).fill(-1);
    let tick = -1;
    for (let position = length; position >= 0; position -= 1) {
      if (position > length - mark.length) {
        if (source[position] === "`") tick = position;
        continue;
      }
      if (source[position] === "`") {
        const end = tick;
        tick = position;
        if (end !== -1) {
          table[position] = table[end + 1];
          continue;
        }
      }
      const closes = source.startsWith(mark, position) && !/\s/.test(source[position - 1])
        && (mark.length === 2 || source[position + 1] !== mark[0])
        && !(mark[0] === "_" && /[A-Za-z0-9]/.test(source[position + mark.length] ?? ""));
      table[position] = closes ? position : table[position + 1];
    }
    return table;
  }

  /**
   * The `]` that closes the `[` at `open`, or -1: the first after it that leaves as many
   * of each open as closed, a backslash taking the character after it out of the count.
   */
  bracketClose(open: number): number {
    if (this.#brackets === null) this.#brackets = this.#bracketTable();
    const close = this.#brackets[open];
    return close === ESCAPED ? this.#bracketScan(open) : close;
  }

  /** Each `[`'s closing `]`, matched in one pass; `ESCAPED` for a `[` a backslash before
   * it takes out of the count. */
  #bracketTable(): Int32Array {
    const { source } = this;
    const table = new Int32Array(source.length).fill(-1);
    const opens: number[] = [];
    for (let position = 0; position < source.length; position += 1) {
      const ch = source[position];
      if (ch === "\\") {
        if (source[position + 1] === "[") table[position + 1] = ESCAPED;
        position += 1;
      } else if (ch === "[") {
        opens.push(position);
      } else if (ch === "]" && opens.length > 0) {
        table[opens.pop() as number] = position;
      }
    }
    return table;
  }

  /** `bracketClose` for a `[` the one pass took as escaped, counted from it alone. */
  #bracketScan(open: number): number {
    const { source } = this;
    let depth = 0;
    for (let position = open; position < source.length; position += 1) {
      if (source[position] === "\\") {
        position += 1;
        continue;
      }
      if (source[position] === "[") depth += 1;
      else if (source[position] === "]") {
        depth -= 1;
        if (depth === 0) return position;
      }
    }
    return -1;
  }
}

/** `Scan`'s mark for a `[` that a backslash before it escapes. */
const ESCAPED = -2;
