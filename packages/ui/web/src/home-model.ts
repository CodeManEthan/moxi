// Home's row frame, worked out with no DOM so the tests can read it: what a row
// component's report says, which rows show and in what order, and how a shown row
// behaves under a click, what facts components report and what Home hands the rows that
// take them, and where the column stands beside a piece's side panel.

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
  /** The word for one such item and for many (`question`, `questions`), which the right
   * panel's Waiting tile counts it under; null for none. */
  noun: Noun | null;
}

/** The word for one thing and for many. */
export interface Noun {
  one: string;
  many: string;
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
  /** At most `REPORT_FIGURES_MAX`. */
  figures: RowFigure[];
  /** One plain line about what the sender holds that is not counted; null for none. */
  also: RowAlso | null;
  /** The sender could not read what it reports from. */
  unread: boolean;
}

/** A report's `also`: a line and where it links. */
export interface RowAlso {
  text: string;
  href: string;
}

/** The most figures Home reads from one fact. */
export const FIGURES_MAX = 6;

/** Home's sentence for the phone's reads-only line (`phoneLine`): what stays at the desk,
 * which is launching, and answering too while the shell doesn't mount the phone's `acts`.
 * Without launcher, none. */
export function homeSentence(acts: boolean, hasLauncher: boolean): string | null {
  if (!hasLauncher) return null;
  return acts ? "Launch at the desk." : "Launch and answer at the desk.";
}
/** The most figures Home reads from one report: a tools section counts its jobs and hands
 * each tool's plan meters. */
export const REPORT_FIGURES_MAX = 12;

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
      detail: text(item.detail), href: link(item.href), noun: readNoun(item.noun),
    });
  }
  return items;
}

/** An item's `noun`: `{one, many}`, each one line; else null. */
function readNoun(value: unknown): Noun | null {
  if (typeof value !== "object" || value === null) return null;
  const { one, many } = value as Record<string, unknown>;
  return oneLine(one) && oneLine(many) ? { one, many } : null;
}

/** The figures of a report or a fact, the first `most` (`FIGURES_MAX` unless told) with a
 * one-line `label` and a finite `value`. An optional field of the wrong type reads as none,
 * a `max` not above 0 too, and `tick` counts only with `max`. */
function readFigures(value: unknown, most: number = FIGURES_MAX): RowFigure[] {
  if (!Array.isArray(value)) return [];
  const figures: RowFigure[] = [];
  for (const raw of value) {
    if (figures.length === most) break;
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
 * 0, every one of them; `figures` up to `REPORT_FIGURES_MAX`. An item or figure that breaks its
 * type is left out, as a part without a text is. `also` needs a one-line `text` and an
 * `href` a link may carry, and `unread` counts only as `true`.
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
           items: readItems(raw.items, needs), figures: readFigures(raw.figures, REPORT_FIGURES_MAX), also: readAlso(raw.also),
           unread: raw.unread === true };
}

/** A report's `also`, with a one-line `text` and an `href` a link may carry; else null. */
function readAlso(value: unknown): RowAlso | null {
  if (typeof value !== "object" || value === null) return null;
  const { text: line, href } = value as Record<string, unknown>;
  const to = link(href);
  return oneLine(line) && to !== null ? { text: line, href: to } : null;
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
 * lies over the page. With no side panel drawn, this is the rule that still applies. */
export const SIDE_FROM_PX = 1100;

/** The width Home names for its column. */
export const COLUMN_PX = 680;

/** The page area that must remain before the column moves aside for the options panel. */
export const CLEAR_PX = 700;

/** Half of COLUMN_PX. */
const HALF_COLUMN_PX = COLUMN_PX / 2;

/** The desk layout's widest column. */
export const DESK_COLUMN_PX = 1120;

/** `CLEAR_PX` for the desk layout, whose column narrows to the room it gets. */
export const DESK_CLEAR_PX = 600;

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
 * centred. `half` is half the column's width.
 */
export function sideMargin(width: number, half: number = HALF_COLUMN_PX): string {
  return width > 0 ? `calc(50% - ${half + width / 2}px)` : "";
}

/**
 * How much of an options panel `optionsWidth` px wide still reaches into the page area
 * once the right side has taken `rightTaken`. 0 when the side already covers it, and
 * when there is no options panel.
 */
export function optionsReserve(optionsWidth: number, rightTaken: number): number {
  const options = Number.isFinite(optionsWidth) && optionsWidth > 0 ? optionsWidth : 0;
  const taken = Number.isFinite(rightTaken) && rightTaken > 0 ? rightTaken : 0;
  return Math.max(0, options - taken);
}

/** Whether the column moves aside for `reserve`: at least `clear` px of the page area stay. */
export function columnMoves(pageArea: number, reserve: number, clear: number = CLEAR_PX): boolean {
  return pageArea - reserve >= clear;
}

/**
 * The room and the column's width in a page area that reserves `reserve` px at the right,
 * for a page that names `named` px. The room is the page area less that reserve and the
 * gutters. The column is the smaller of `named` and the room.
 */
export function columnBox(pageArea: number, reserve: number, named: number = COLUMN_PX): { room: number; width: number } {
  const room = pageArea - reserve - 64;
  return { room, width: Math.max(0, Math.min(named, room)) };
}

/**
 * The desk layout's column beside a side panel `panel` px wide, in a page area `pageArea` px
 * wide that holds the panel: its width, which narrows to the room the panel leaves, and its
 * left margin. Null when there is no panel, or no room for both: the column then stays where
 * it is and the panel lies over the page.
 */
export function deskBeside(pageArea: number, panel: number): { width: number; margin: string } | null {
  if (panel <= 0 || !columnMoves(pageArea, panel, DESK_CLEAR_PX)) return null;
  const { width } = columnBox(pageArea, panel, DESK_COLUMN_PX);
  return { width, margin: sideMargin(panel, width / 2) };
}

/** A thing's state in a fact, drawn with `<moxi-ui-mark>`. */
export type FactMark = "working" | "idle";

/** What a facts component says of one thing, by its key. */
export interface Fact {
  /** A name to show for the thing. */
  name?: string;
  mark?: FactMark;
  /** The state's word. */
  words?: string;
  /** Present only as `true`, beside `words`: the words say the thing waits on the person. */
  yours?: true;
  /** At most `FIGURES_MAX`, in a row figure's shape: a session's context. */
  figures?: RowFigure[];
  /** The one line of what the thing works on. */
  work?: FactWork;
  /** An ISO time: when the thing's current state began. */
  since?: string;
}

/** A fact's `work`: a line, and where it links. */
export interface FactWork {
  text: string;
  href?: string;
}

/** One fact as a facts component reported it. */
export interface KeyedFact extends Fact {
  key: string;
}

/** What Home hands a row component for one key: the facts, and for a harness the figures
 * every report gave that name it, after any a facts component gave, and as `notes` the
 * items at `needs` `NOTES_FROM` or more that name it. */
export interface HandedFact extends Fact {
  notes?: RowItem[];
}

/** The lowest `needs` of an item that goes to its harness as a note. */
export const NOTES_FROM = 40;

/** The kinds of key Home joins facts by. */
export type About = "session" | "harness";

/**
 * Reads the `detail` of a `moxi-home-facts` event:
 * `{facts: [{key, name?, mark?, words?, yours?, figures?, work?, since?}]}`. Null for `null`
 * and for anything without a `facts` list, which both mean nothing to report. A fact
 * without a key, or with a key a fact before it took, is left out; so is a field of the
 * wrong type, a `mark` other than `working` or `idle`, a `yours` other than `true` or with
 * no `words` beside it, and a fact left with no field. `figures` are read
 * as a report's are, and kept when one is good; `work` needs a one-line `text`, and an
 * `href` that is no link is left out of it; `since` is a time `Date.parse` reads.
 */
export function readFacts(detail: unknown): KeyedFact[] | null {
  if (typeof detail !== "object" || detail === null) return null;
  const list = (detail as Record<string, unknown>).facts;
  if (!Array.isArray(list)) return null;
  const facts: KeyedFact[] = [];
  const keys = new Set<string>();
  for (const raw of list) {
    if (typeof raw !== "object" || raw === null) continue;
    const { key, name, mark, words, yours, figures, work, since } = raw as Record<string, unknown>;
    if (typeof key !== "string" || key === "" || keys.has(key)) continue;
    const fact: KeyedFact = { key };
    if (oneLine(name)) fact.name = name;
    if (mark === "working" || mark === "idle") fact.mark = mark;
    if (text(words) !== null) {
      fact.words = words as string;
      if (yours === true) fact.yours = true;
    }
    const read = readFigures(figures);
    if (read.length > 0) fact.figures = read;
    if (typeof work === "object" && work !== null) {
      const { text: line, href } = work as Record<string, unknown>;
      const to = link(href);
      if (oneLine(line)) fact.work = to === null ? { text: line } : { text: line, href: to };
    }
    if (typeof since === "string" && Number.isFinite(Date.parse(since))) fact.since = since;
    if (Object.keys(fact).length === 1) continue;
    keys.add(key);
    facts.push(fact);
  }
  return facts;
}

/** A facts component's last report, with the kinds it is about and its `order`. */
export interface FactsSource {
  about: readonly About[];
  order: number;
  facts: KeyedFact[] | null;
}

/**
 * The facts of kind `about` Home hands every row and section component that takes that
 * kind, by key. Of two sources about it that give one field of one key, the one with the
 * lower `order` wins, and of two with the same `order` the one that comes first; `yours`
 * goes with `words`, from the source whose words win, never from another. For
 * `harness`, a key also gets, after any figures a source gave, every figure of `reports`
 * that names that harness, in the reports' order, and as `notes` every item at `needs`
 * `NOTES_FROM` or more that names it. The object has no prototype: a key with no fact
 * reads as undefined, whatever it is.
 */
export function handedFacts(sources: readonly FactsSource[], about: About,
                            reports: readonly (RowReport | null)[]): Record<string, HandedFact> {
  const joined = new Map<string, HandedFact>();
  const at = (key: string): HandedFact => {
    let fact = joined.get(key);
    if (fact === undefined) joined.set(key, (fact = {}));
    return fact;
  };
  const ranked = sources.map((source, place) => ({ source, place }))
    .filter((item) => item.source.about.includes(about))
    .sort((a, b) => a.source.order - b.source.order || a.place - b.place);
  for (const { source } of ranked) {
    for (const { key, ...fields } of source.facts ?? []) {
      const fact = at(key);
      if (fields.name !== undefined && fact.name === undefined) fact.name = fields.name;
      if (fields.mark !== undefined && fact.mark === undefined) fact.mark = fields.mark;
      if (fields.words !== undefined && fact.words === undefined) {
        fact.words = fields.words;
        if (fields.yours === true) fact.yours = true;
      }
      if (fields.figures !== undefined && fact.figures === undefined) fact.figures = [...fields.figures];
      if (fields.work !== undefined && fact.work === undefined) fact.work = fields.work;
      if (fields.since !== undefined && fact.since === undefined) fact.since = fields.since;
    }
  }
  if (about === "harness") {
    for (const report of reports) {
      for (const figure of report?.figures ?? []) {
        if (figure.harness === null) continue;
        const fact = at(figure.harness);
        (fact.figures ??= []).push(figure);
      }
      for (const item of report?.items ?? []) {
        if (item.harness === null || item.needs < NOTES_FROM) continue;
        (at(item.harness).notes ??= []).push(item);
      }
    }
  }
  // No prototype, so a key such as `constructor` finds only a fact.
  return Object.assign(Object.create(null) as Record<string, HandedFact>, Object.fromEntries(joined));
}
