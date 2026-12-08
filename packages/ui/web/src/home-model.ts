// Home's row frame, worked out with no DOM so the tests can read it: what a row
// component's report says, which rows show and in what order, and how a shown row
// behaves under a click, and where the column stands beside a piece's side panel.

/** One part of a row's fact. */
export interface RowPart {
  text: string;
  heavy: boolean;
}

/** One thing in a report that needs the user. */
export interface RowItem {
  /** What the item is about, unique in its report: a launch id, `questions`. */
  key: string;
  /** The thing, on one line: a session's name, `3 questions`. */
  title: string;
  /** The need in words. */
  words: string;
  /** On the needs scale: the item's own, else the report's. */
  needs: number;
  /** The harness's name; null for none. */
  harness: string | null;
  /** The harness's display name; null for none. */
  harness_label: string | null;
  model: string | null;
  /** One dim line: a slot, an excerpt, a reset time; null for none. */
  detail: string | null;
  /** Where the item links; null for none. */
  href: string | null;
}

/** One of a row's numbers: a count, or a meter of `value` out of `max`. */
export interface RowFigure {
  /** What is counted or measured, on one line. */
  label: string;
  value: number;
  /** Null for none. */
  unit: string | null;
  /** Above 0 for a meter; null for a count. */
  max: number | null;
  /** Only on a meter: one mark on the same scale as `value`; null for none. */
  tick: number | null;
  /** The harness the figure belongs to; null for none. */
  harness: string | null;
  /** The harness's display name; null for none. */
  harness_label: string | null;
}

/** A row component's report, as Home reads it. */
export interface RowReport {
  parts: RowPart[];
  /** The dim right end; "" for none. */
  time: string;
  /** 0: does not need the user. */
  needs: number;
  opens: boolean;
  /** Only with `opens`: shown opened with no click. */
  open: boolean;
  /** Only with `open`: Home draws no line, and the component, shown at the row's full
   * width, draws its own heading. */
  bare: boolean;
  /** What needs the user; always empty while `needs` is 0. */
  items: RowItem[];
  /** At most `FIGURES_MAX`. */
  figures: RowFigure[];
}

/** The most figures Home reads from one report. */
export const FIGURES_MAX = 6;

function oneLine(value: unknown): value is string {
  return typeof value === "string" && value.trim() !== "" && !/[\r\n]/.test(value);
}

function finite(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

/** A string that is not empty, else null. */
function text(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

/** An `href` a link may carry: a path on this page's origin, or an http or https address. */
function link(value: unknown): string | null {
  if (typeof value !== "string" || value === "") return null;
  try {
    const { protocol } = new URL(value, "http://home.invalid/");
    return protocol === "http:" || protocol === "https:" ? value : null;
  } catch {
    return null;
  }
}

/** The report's items: each with a `key`, a one-line `title` and `words`, its key not
 * already taken by an item before it. An optional field of the wrong type reads as none. */
function readItems(value: unknown, needs: number): RowItem[] {
  if (needs === 0 || !Array.isArray(value)) return [];
  const items: RowItem[] = [];
  const keys = new Set<string>();
  for (const raw of value) {
    if (typeof raw !== "object" || raw === null) continue;
    const { key, title, words } = raw as Record<string, unknown>;
    if (typeof key !== "string" || key === "" || keys.has(key) || !oneLine(title) || text(words) === null) continue;
    const item = raw as Record<string, unknown>;
    keys.add(key);
    items.push({
      key, title, words: words as string,
      needs: finite(item.needs) && item.needs > 0 ? item.needs : needs,
      harness: text(item.harness), harness_label: text(item.harness_label), model: text(item.model),
      detail: text(item.detail), href: link(item.href),
    });
  }
  return items;
}

/** The report's figures, the first `FIGURES_MAX` with a one-line `label` and a finite
 * `value`. An optional field of the wrong type reads as none, a `max` not above 0 too,
 * and `tick` counts only with `max`. */
function readFigures(value: unknown): RowFigure[] {
  if (!Array.isArray(value)) return [];
  const figures: RowFigure[] = [];
  for (const raw of value) {
    if (figures.length === FIGURES_MAX) break;
    if (typeof raw !== "object" || raw === null) continue;
    const figure = raw as Record<string, unknown>;
    if (!oneLine(figure.label) || !finite(figure.value)) continue;
    const max = finite(figure.max) && figure.max > 0 ? figure.max : null;
    figures.push({
      label: figure.label, value: figure.value, unit: text(figure.unit), max,
      tick: max !== null && finite(figure.tick) ? figure.tick : null,
      harness: text(figure.harness), harness_label: text(figure.harness_label),
    });
  }
  return figures;
}

/**
 * Reads the `detail` of a `moxi-home-row` event. Null for `null` and for anything that is
 * not a report (no `parts` list), which both mean nothing to report. A part without a
 * text is left out; `needs` that is not a number above 0 reads as 0; `open` counts only
 * with `opens`, and `bare` only with `open`. `items` are read only while `needs` is above
 * 0, every one of them; `figures` up to `FIGURES_MAX`. An item or figure that breaks its
 * type is left out, as a part without a text is.
 */
export function readReport(detail: unknown): RowReport | null {
  if (typeof detail !== "object" || detail === null) return null;
  const raw = detail as Record<string, unknown>;
  if (!Array.isArray(raw.parts)) return null;
  const parts: RowPart[] = [];
  for (const part of raw.parts) {
    if (typeof part?.text !== "string" || part.text === "") continue;
    parts.push({ text: part.text, heavy: part.heavy === true });
  }
  const needs = finite(raw.needs) && raw.needs > 0 ? raw.needs : 0;
  const opens = raw.opens === true;
  const open = opens && raw.open === true;
  return { parts, time: typeof raw.time === "string" ? raw.time : "", needs, opens, open, bare: open && raw.bare === true,
           items: readItems(raw.items, needs), figures: readFigures(raw.figures) };
}

/** A row component on Home and what it last reported; null for nothing to report. */
export interface RowEntry {
  key: string;
  order: number;
  report: RowReport | null;
}

/**
 * The rows Home shows, top first: those that reported, the ones that need the user above every
 * one that does not, lower `needs` first, then by `order`. `entries` come in their fixed
 * places, which settles a tie.
 */
export function shownRows<T extends RowEntry>(entries: readonly T[]): T[] {
  const shown = entries.filter((entry) => entry.report !== null);
  const needs = (entry: T): number => entry.report?.needs || Infinity;
  return shown.map((entry, at) => ({ entry, at }))
    .sort((a, b) => {
      const [x, y] = [needs(a.entry), needs(b.entry)];
      return (x === y ? 0 : x < y ? -1 : 1) || a.entry.order - b.entry.order || a.at - b.at;
    })
    .map((item) => item.entry);
}

/**
 * Every entry in the order Home puts it in the document: the shown rows as `shownRows`
 * orders them, then the rows with nothing to report in their fixed places. The document
 * order is the order seen, so Tab reaches a risen row before the rows under it.
 */
export function inOrder<T extends RowEntry>(entries: readonly T[]): T[] {
  return [...shownRows(entries), ...entries.filter((entry) => entry.report === null)];
}

/** Whether any row needs the user. */
export function anyNeeds(entries: readonly RowEntry[]): boolean {
  return entries.some((entry) => (entry.report?.needs ?? 0) > 0);
}

/**
 * How a shown row behaves. `link`: it goes to its module's page. `toggle`: a click opens
 * the component in place or hides it again. `held`: the component asked to be open, so
 * it is shown open, a click does nothing and there is no `Hide`.
 */
export type RowMode = "link" | "toggle" | "held";

export function rowMode(report: RowReport): RowMode {
  if (!report.opens) return "link";
  return report.open ? "held" : "toggle";
}

/** Whether a row's component is shown under it: held open, or opened by a click (`clicked`)
 * while its report still says it opens. */
export function rowOpen(report: RowReport | null, clicked: boolean): boolean {
  if (report === null || !report.opens) return false;
  return report.open || clicked;
}

/** The window's width from which a side panel moves Home's column; under it the panel
 * lies over the page. */
export const SIDE_FROM_PX = 1100;

/** Half of the column's width. */
const HALF_COLUMN_PX = 340;

/**
 * Reads the `detail` of a `moxi-home-side` event: the width in px of the side panel the
 * main piece shows at the window's right edge. 0, which is no panel, for anything but a
 * `width` that is a number above 0.
 */
export function readSide(detail: unknown): number {
  if (typeof detail !== "object" || detail === null) return 0;
  const width = (detail as Record<string, unknown>).width;
  return typeof width === "number" && Number.isFinite(width) && width > 0 ? width : 0;
}

/**
 * The column's left margin beside a side panel `width` px wide, as a CSS length: it puts
 * the column's centre at the centre of the window less the panel, wherever the block that
 * holds the column is centred in the window. "" for no panel, which leaves the column
 * centred.
 */
export function sideMargin(width: number): string {
  return width > 0 ? `calc(50% - ${HALF_COLUMN_PX + width / 2}px)` : "";
}
