// The Sessions tab as the page draws it, with no DOM so the Node tests can drive it: the
// chips that pick which sessions it lists (this window, running now, the last 30 days),
// the sentence under them, the reads of `/api/sessions` and of `/api/session` for each
// running launch, the table's columns and rows, and the two checked rows that open
// Compare.
//
// The tab lists one of three things. `This window` is the sessions since the leading
// window opened; `Running now` the sessions launcher runs now, each read on its own; else
// the range the range menu holds. The chip picked is held for the document's life, with
// the range it was picked under: anything that sets a range (the range menu, the 30-day
// chip, a project's address) drops it back to the range. Without a window that opened,
// or without launcher, the chip is absent and the tab lists the range.
//
// Every string here goes into the page as text.

import { costWords, countWords, rangeLabel, sumRows, whyNotWhole } from "./cost-model.ts";
import type { Range } from "./cost-model.ts";
import { addDays, whenWord } from "./days.ts";
import type { Clock } from "./days.ts";
import type { AgentRow, Report, SessionRow, Window } from "./feed.ts";
import { START, stateKeys, tilde } from "./filter-model.ts";
import type { Menu, PageState } from "./filter-model.ts";
import { FIND_MIN, windowWord } from "./frame-model.ts";
import type { Launch, Launched } from "./launched-model.ts";
import { harnessName, percentWords } from "./limits-model.ts";
import { markTicks, marksTitle, pastLast, pastWords, tickText } from "./marks-model.ts";
import { placedRow } from "./opened-session.ts";
import { lastSegment, rowKey, sessionName, TOP_MAX } from "./sessions-model.ts";
import { cacheState, cacheWords, resumeCell, resumeOf } from "./cache-model.ts";
import type { Clocks, ResumeCell } from "./cache-model.ts";
import { fmtSpan, fmtTokens } from "./views.ts";

// --- the chip picked ------------------------------------------------------------------------

/** Which sessions the tab lists: since the leading window opened, the running ones, or
 * (null) the range. */
export type Scope = "window" | "running" | null;

/** The chip picked and the range it was picked under. */
export interface HeldScope {
  scope: Scope;
  pinned: Range;
}

let held: HeldScope = { scope: "window", pinned: START.range };

/** The chip picked as it stands. */
export function heldScope(): HeldScope {
  return held;
}

/** Picks a chip under the range in force. */
export function holdScope(scope: Scope, range: Range): HeldScope {
  held = { scope, pinned: range };
  return held;
}

/**
 * The tab's scope now: the chip held while the range is the one it was picked under (the
 * same object: a range set again is a new one), and its read is there. `opened` is the
 * leading window's opening, undefined before the limits answered; `running` is launcher's
 * running launches, undefined before launcher answered, null without launcher or while
 * its read fails. A chip whose read is not in yet is kept, so the tab does not list the
 * range for a moment.
 */
export function scopeOf(hold: HeldScope, range: Range, opened: string | null | undefined,
                        running: Launched | null | undefined): Scope {
  if (hold.scope === null || hold.pinned !== range) return null;
  if (hold.scope === "window") return opened === null ? null : "window";
  return running === null ? null : "running";
}

// --- the chips and the sentence --------------------------------------------------------------

export type ChipKey = "window" | "running" | "30d";

export interface Chip {
  key: ChipKey;
  label: string;
}

export interface Chips {
  chips: Chip[];
  /** The chip shown chosen; null for a range no chip names. */
  value: ChipKey | null;
}

export const CHIPS_LABEL = "Which sessions";
const CHIP_WORDS: Record<ChipKey, string> = { window: "This window", running: "Running now", "30d": "Last 30 days" };

/** The chips: `This window N` with a window that opened, `Running now N` with launcher up,
 * `Last 30 days N`; each count once its read answered. */
export function chipsModel(facts: { scope: Scope; range: Range; opened: string | null | undefined;
                                    running: Launched | null | undefined; counts: Partial<Record<ChipKey, number | null>> }): Chips {
  const keys: ChipKey[] = [];
  if (typeof facts.opened === "string") keys.push("window");
  if (facts.running !== null && facts.running !== undefined) keys.push("running");
  keys.push("30d");
  const chips = keys.map((key) => {
    const count = facts.counts[key];
    return { key, label: count === null || count === undefined ? CHIP_WORDS[key]
      : `${CHIP_WORDS[key]} ${count.toLocaleString("en-US")}` };
  });
  const value: ChipKey | null = facts.scope ?? (facts.range.kind === "30d" ? "30d" : null);
  return { chips, value };
}

/** The range menu's words while a chip holds: no range is in force then. */
export const SCOPE_WORDS: Record<"window" | "running", string> = { window: "this window", running: "running now" };

/** The order the tab lists in: its own, since it sorts by context as the table does not. */
export type TabSort = "project" | "started" | "active" | "requests" | "output" | "context" | "cost";

export interface TabOrder {
  sort: TabSort;
  order: "asc" | "desc";
}

export const TAB_START: TabOrder = { sort: "cost", order: "desc" };

/** The order after a click on a column: the column sorted by turns around; another
 * starts highest first. */
export function nextTabOrder(now: TabOrder, sort: TabSort): TabOrder {
  return now.sort === sort ? { sort, order: now.order === "desc" ? "asc" : "desc" } : { sort, order: "desc" };
}

const ORDER_WORDS: Record<TabSort, [string, string]> = {
  cost: ["dearest first", "cheapest first"],
  started: ["newest first", "oldest first"],
  active: ["longest active first", "shortest active first"],
  requests: ["most requests first", "fewest requests first"],
  output: ["most output first", "least output first"],
  context: ["fullest context first", "smallest context first"],
  project: ["by project, Z to A", "by project"],
};

/** The words of the tab's order: `dearest first`. */
export function orderWords(by: TabOrder): string {
  const [desc, asc] = ORDER_WORDS[by.sort];
  return by.order === "desc" ? desc : asc;
}

/** A range as the sentence says it: `in the last 7 days`, `today`, `in all time`,
 * `from Oct 10 to Nov 1`, `on Oct 10`. */
export function rangeWords(range: Range, today: string | null, clock: Clock): string {
  const label = rangeLabel(range, today, clock);
  if (range.kind === "today") return "today";
  if (range.kind === "all") return "in all time";
  if (range.kind === "custom") return range.since === range.until ? `on ${label}` : `from ${label}`;
  return `in the ${label}`;
}

/** The filters in force as the sentence adds them: `, in Codex`, `, in atlas-api`, `, in
 * 2 folders`, `, on claude-opus-4-5`, `, matching "atlas"`. */
export function filterWords(state: PageState, find: string | null, home: string | null): string {
  const out: string[] = [];
  if (state.harness) out.push(`in ${harnessName(state.harness)}`);
  if (state.projects.length === 1) out.push(`in ${state.projects[0]}`);
  else if (state.projects.length > 1) out.push(`in ${countWords(state.projects.length, "project")}`);
  if (state.paths.length === 1) out.push(`in ${tilde(state.paths[0], home)}`);
  else if (state.paths.length > 1) out.push(`in ${countWords(state.paths.length, "folder")}`);
  if (state.model) out.push(`on ${state.model}`);
  if (find !== null) out.push(`matching "${find}"`);
  return out.map((part) => `, ${part}`).join("");
}

/** The sentence under the chips. Running: `The 3 sessions running now.` This window: `54
 * sessions since Claude's week opened Mon 11:00`; else the range's words; then the
 * filters and the order. Null before the count is known. */
export function sentence(facts: { scope: Scope; count: number | null; lead: Pick<Window, "harness" | "limit_id" | "window_minutes" | "label"> | null;
                                  opened: string | null | undefined; range: Range; today: string | null; state: PageState;
                                  find: string | null; by: TabOrder; home: string | null; clock: Clock }): string | null {
  if (facts.count === null) return null;
  const many = countWords(facts.count, "session");
  if (facts.scope === "running") return `The ${many} running now.`;
  let span = rangeWords(facts.range, facts.today, facts.clock);
  if (facts.scope === "window" && typeof facts.opened === "string") {
    const at = Date.parse(facts.opened) / 1000;
    const whose = facts.lead === null ? "the window" : `${harnessName(facts.lead.harness)}'s ${windowWord(facts.lead)}`;
    span = Number.isFinite(at) ? `since ${whose} opened ${whenWord(at, facts.today, facts.clock, true)}`
      : `since ${whose} opened`;
  }
  return `${many} ${span}${filterWords(facts.state, facts.find, facts.home)}, ${orderWords(facts.by)}.`;
}

// --- checked rows and Compare ------------------------------------------------------------------

export interface Checked {
  harness: string;
  session: string;
}

const sameChecked = (a: Checked, b: Checked): boolean => a.harness === b.harness && a.session === b.session;

/** The checked rows after a check: a row checked is unchecked; else it is added, and a
 * third replaces the oldest. */
export function toggleChecked(checked: readonly Checked[], one: Checked): Checked[] {
  if (checked.some((other) => sameChecked(other, one))) return checked.filter((other) => !sameChecked(other, one));
  return [...checked, one].slice(-2);
}

export function isChecked(checked: readonly Checked[], one: Checked): boolean {
  return checked.some((other) => sameChecked(other, one));
}

export const COMPARE = "Compare";

/** The words at the sentence's right: how a row opens, and what checking does. */
export function checkWords(count: number): string {
  if (count === 0) return "A row opens as a tab. Check two to compare.";
  if (count === 1) return "1 checked; check one more to compare.";
  return "2 checked";
}

// --- the reads ------------------------------------------------------------------------------

/** The most characters `q` takes; the fewest is `FIND_MIN`, which `+ Open…` shares. */
export const FIND_MAX = 200;

/** The text a find sends: trimmed, and only from 2 to 200 characters; else none. */
export function findOf(typed: string): string | null {
  const text = typed.trim();
  return text.length >= FIND_MIN && text.length <= FIND_MAX ? text : null;
}

/** The days the last-30-days chip counts. */
function thirtyDays(today: string): { since: string; until: string } {
  return { since: addDays(today, -29) ?? today, until: today };
}

/** `/api/sessions` for the tab's list: since the window opened (no end), or the range,
 * under the filters, the find and the order, `top` rows after `skip`. */
export function listPath(state: PageState, today: string, opened: string | null, by: TabOrder, find: string | null,
                         top: number, skip = 0): string {
  const keys: [string, string][] = opened === null ? stateKeys(state, today)
    : [["since", opened], ...stateKeys(state, today, ["since", "until"])];
  keys.push(["sort", by.sort], ["order", by.order]);
  if (find !== null) keys.push(["q", find]);
  keys.push(["top", String(top)]);
  if (skip > 0) keys.push(["skip", String(skip)]);
  return `api/sessions?${new URLSearchParams(keys).toString()}`;
}

/** `/api/sessions` for a chip's count: one row, under the filters but not the find; since
 * the window opened, or over the last 30 days. */
export function countPath(state: PageState, today: string, chip: "window" | "30d", opened: string | null): string | null {
  if (chip === "window" && opened === null) return null;
  const days = thirtyDays(today);
  const head: [string, string][] = chip === "window" ? [["since", opened as string]]
    : [["since", days.since], ["until", days.until]];
  const keys = [...head, ...stateKeys(state, today, ["since", "until"]), ["top", "1"]];
  return `api/sessions?${new URLSearchParams(keys).toString()}`;
}

/** One running launch's read: `/api/session` of its session under the harness, place and
 * model filters and no range. A launch of another harness than the one filtered by is not
 * read. */
export interface RunningRead {
  key: string;
  harness: string;
  session: string;
  path: string;
}

export function runningReads(launched: Launched, state: PageState, today: string): RunningRead[] {
  const out: RunningRead[] = [];
  for (const key of launched.keys()) {
    const cut = key.indexOf("/");
    const harness = key.slice(0, cut);
    const session = key.slice(cut + 1);
    if (state.harness && state.harness !== harness) continue;
    const keys: [string, string][] = [["session", session], ["harness", harness],
                                      ...stateKeys(state, today, ["since", "until", "harness"])];
    out.push({ key, harness, session, path: `api/session?${new URLSearchParams(keys).toString()}` });
  }
  return out;
}

/** A running launch's row, from its session's read: the session's whole figures, its
 * project launcher's. Null when the read holds no row (the filters leave the session out). */
export function runningRow(report: Report<AgentRow> | null, launch: Launch | null): SessionRow | null {
  const row = placedRow(report, null);
  return row === null ? null : { ...row, project: launch?.project ?? null };
}

/** Running rows a find keeps: those whose typed name, folder or project holds it, without
 * regard to case, as `/api/sessions`' `q` does. */
export function findRunning(rows: SessionRow[], find: string | null): SessionRow[] {
  if (find === null) return rows;
  const text = find.toLowerCase();
  const holds = (value: string | null | undefined): boolean => typeof value === "string" && value.toLowerCase().includes(text);
  return rows.filter((row) => holds(row.name) || holds(row.folder ?? row.cwd) || holds(row.project));
}

const sortValue = (row: SessionRow, sort: TabSort, projects: boolean): number | string | null => {
  switch (sort) {
    case "project": return projects ? row.project : row.folder ?? row.cwd;
    case "started": return row.first_ts;
    case "active": return row.first_ts === null || row.last_ts === null ? null : row.last_ts - row.first_ts;
    case "requests": return row.requests;
    case "output": return row.output;
    case "context": return row.context?.tokens ?? null;
    case "cost": return row.cost;
  }
};

/** Rows in the tab's order, a row with no value last either way, then by key. */
export function sortRows(rows: SessionRow[], by: TabOrder, projects: boolean): SessionRow[] {
  const sign = by.order === "desc" ? -1 : 1;
  return [...rows].sort((a, b) => {
    const x = sortValue(a, by.sort, projects);
    const y = sortValue(b, by.sort, projects);
    if (x === null || x === "") return y === null || y === "" ? rowKey(a).localeCompare(rowKey(b)) : 1;
    if (y === null || y === "") return -1;
    const cmp = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
    return cmp !== 0 ? sign * cmp : rowKey(a).localeCompare(rowKey(b));
  });
}

// --- the table ------------------------------------------------------------------------------

export interface TabColumn {
  key: TabSort | "session" | "cache" | "resume";
  label: string;
  num: boolean;
  sort: TabSort | null;
  aria: "ascending" | "descending" | "none" | null;
  arrow: string | null;
}

/** The badge after a Codex session's name, and its hover. */
export const CODEX_BADGE = { text: "codex", title: "A Codex session, priced at OpenAI list rates" };

export interface TabRow {
  key: string;
  /** The session the row opens and checks; null for a row with no session id. */
  session: Checked | null;
  checked: boolean;
  name: string;
  badge: typeof CODEX_BADGE | null;
  place: string;
  started: string;
  active: string;
  requests: string;
  output: string;
  /** The context: its tokens in words, drawn against its window when one is known, with a
   * tick at each of the session's own marks within the window (`ticks`, as the meter's
   * `tick` takes them) and `past 2×`, naming the highest mark it is at or over; `warn`
   * once that is the 2× mark. */
  context: {
    words: string; tokens: number; window: number | null; title: string | null;
    ticks: string | null; past: string | null; warn: boolean;
  } | null;
  cost: { words: string; fraction: number | null; why: string | null };
  cache: string | null;
  resume: ResumeCell | null;
}

export interface TabTable {
  columns: TabColumn[];
  rows: TabRow[];
}

export interface TableFacts {
  rows: SessionRow[];
  by: TabOrder;
  today: string | null;
  projects: boolean;
  home: string | null;
  running: boolean;
  launched: Launched | null;
  /** Cache's records; null without cache or while its read fails. */
  clocks: Clocks | null;
  /** The server's clock, epoch seconds. */
  now: number;
  checked: readonly Checked[];
  clock: Clock;
}

const launchOfRow = (launched: Launched | null, row: SessionRow): Launch | null =>
  (launched === null || row.session_id === null ? null : launched.get(`${row.harness}/${row.session_id}`) ?? null);

/**
 * The table: Session (a check, the name, the codex badge), Project or Folder, Started,
 * Active, Requests, Output (Running draws Requests alone of the three), Context and Cost,
 * each with a bar, then Cache and To resume while a row shown has a cache state.
 */
export function tabTable(facts: TableFacts): TabTable {
  const clock = facts.clock;
  const column = (key: TabColumn["key"], label: string, num: boolean, sort: TabSort | null): TabColumn => ({
    key, label, num, sort,
    aria: sort === null ? null : sort === facts.by.sort ? (facts.by.order === "asc" ? "ascending" : "descending") : "none",
    arrow: sort !== null && sort === facts.by.sort ? (facts.by.order === "asc" ? "↑" : "↓") : null,
  });
  const most = Math.max(0, ...facts.rows.map((row) => row.cost ?? 0));
  const rows = facts.rows.map((row): TabRow => {
    const launch = launchOfRow(facts.launched, row);
    const record = facts.clocks === null || row.session_id === null ? null
      : facts.clocks.get(`${row.harness}/${row.session_id}`) ?? null;
    const state = cacheState(record, launch?.cache ?? null, facts.now);
    const sum = sumRows([row]);
    const session = row.session_id === null ? null : { harness: row.harness, session: row.session_id };
    const folder = row.folder ?? row.cwd;
    const context = row.context;
    const marks = row.marks ?? [];
    const window = context !== null && context.window !== null && context.window > 0 ? context.window : null;
    const title = [
      context !== null && window !== null ? `context ${percentWords((context.tokens / window) * 100)} full of ${fmtTokens(window)}` : null,
      context === null ? null : marksTitle(marks),
    ].filter((part): part is string => part !== null).join("; ");
    return {
      key: rowKey(row), session, checked: session !== null && isChecked(facts.checked, session),
      name: sessionName(row, facts.today, clock, launch).name,
      badge: row.harness === "codex" ? CODEX_BADGE : null,
      place: facts.projects ? row.project ?? "" : folder === null || folder === "" ? ""
        : facts.home ? tilde(folder, facts.home) : lastSegment(folder),
      started: row.first_ts === null ? "" : whenWord(row.first_ts, facts.today, clock, true),
      active: row.first_ts === null || row.last_ts === null ? "" : fmtSpan(Math.max(0, row.last_ts - row.first_ts)),
      requests: row.requests.toLocaleString("en-US"),
      output: fmtTokens(row.output),
      context: context === null ? null : {
        words: fmtTokens(context.tokens), tokens: context.tokens, window, title: title === "" ? null : title,
        ticks: tickText(markTicks(marks, window)), past: pastWords(marks, context.tokens), warn: pastLast(marks, context.tokens),
      },
      cost: { words: costWords(sum), fraction: row.cost === null ? null : most > 0 ? Math.min(1, row.cost / most) : 0, why: whyNotWhole(sum) },
      cache: state === null ? null : cacheWords(state, facts.now),
      resume: resumeCell(state, resumeOf(context)),
    };
  });
  const cacheShown = rows.some((row) => row.cache !== null);
  const columns = [
    column("session", "Session", false, null),
    column("project", facts.projects ? "Project" : "Folder", false, "project"),
    column("started", "Started", true, "started"),
    ...(facts.running ? [] : [column("active", "Active", true, "active")]),
    column("requests", "Requests", true, "requests"),
    ...(facts.running ? [] : [column("output", "Output", true, "output")]),
    column("context", "Context", true, "context"),
    column("cost", "Cost", true, "cost"),
    ...(cacheShown ? [column("cache", "Cache", false, null), column("resume", "To resume", true, null)] : []),
  ];
  return { columns, rows };
}

/** The keys that move the cursor: one row down, one row up. */
export const CURSOR_KEYS: Readonly<Record<string, 1 | -1>> = { j: 1, ArrowDown: 1, k: -1, ArrowUp: -1 };

/** The cursor after a key: one down for `j` or the down arrow, one up for `k` or the up
 * arrow, kept within the rows; any other key leaves it. */
export function stepCursor(at: number, key: string, count: number): number {
  const step = CURSOR_KEYS[key] ?? 0;
  return Math.max(0, Math.min(count - 1, at + step));
}

// --- paging and the rows drawn -----------------------------------------------------------------

/** How many rows the list reads first, and each page after: the most one read sends. */
export const TAB_PAGE = TOP_MAX;

/** The rows in their box: `height` px each until a drawn row is measured; `overscan` more
 * drawn on each side of those in view; the next page read once the last drawn is within
 * `prefetch` rows of the end. `box` is the box's tallest, in px. */
export const TAB_ROW = { height: 40, overscan: 6, prefetch: 20, box: 560 };

/** The rows drawn, `[start, end)`, with the px left above and below them. */
export interface RowWindow {
  start: number;
  end: number;
  above: number;
  below: number;
  /** The last row drawn is near the end: the next page is to be read. */
  near: boolean;
}

/**
 * Which of `count` rows a box `viewport` px tall, scrolled `top` px down, draws, with rows
 * `height` px tall. A `top` past the rows (a scroll held from a longer list) is taken as
 * the end, so a shorter list never draws an empty box.
 */
export function rowWindow(count: number, top: number, viewport: number, height: number = TAB_ROW.height): RowWindow {
  const { overscan, prefetch } = TAB_ROW;
  const tall = height > 0 ? height : TAB_ROW.height;
  const view = Math.max(tall, viewport > 0 ? viewport : TAB_ROW.box);
  const scrolled = Math.max(0, Math.min(top, count * tall - view));
  const visible = Math.ceil(view / tall);
  const start = Math.min(count, Math.max(0, Math.floor(scrolled / tall) - overscan));
  const end = Math.min(count, start + visible + overscan * 2);
  return { start, end, above: start * tall, below: Math.max(0, (count - end) * tall), near: end >= count - prefetch };
}

// --- the filters ------------------------------------------------------------------------------

/** The range menu while a chip holds: its words the chip's, no range checked. */
export function scopedRange(menu: Menu, scope: Scope): Menu {
  if (scope === null) return menu;
  return { ...menu, value: SCOPE_WORDS[scope], set: true, items: menu.items.map((item) => ({ ...item, picked: false })) };
}

/** The first choice of the project select, and of the model select. */
export const EVERY_PROJECT = "Every project";
export const EVERY_FOLDER = "Every folder";
export const EVERY_MODEL = "Every model";

/** One choice of a select. */
export interface Choice {
  key: string;
  label: string;
}

/** A select drawn from a menu: its choices, the one chosen (`""` for every one), and,
 * with several picked, the words for them (`2 projects`), chosen and not choosable. */
export interface Select {
  label: string;
  choices: Choice[];
  value: string;
  several: string | null;
}

/** The project (or folder) select from the place menu. */
export function placeSelect(menu: Menu): Select {
  const picked = menu.items.filter((item) => item.key !== "" && item.picked);
  const first = menu.label === "Folder" ? EVERY_FOLDER : EVERY_PROJECT;
  return {
    label: menu.label,
    choices: menu.items.map((item) => ({ key: item.key, label: item.key === "" ? first : item.label })),
    value: picked.length === 1 ? picked[0].key : "",
    several: picked.length > 1 ? menu.value : null,
  };
}

/** The model select from the model menu. */
export function modelSelect(menu: Menu): Select {
  return {
    label: menu.label,
    choices: menu.items.map((item) => ({ key: item.key, label: item.key === "" ? EVERY_MODEL : item.label })),
    value: menu.items.find((item) => item.key !== "" && item.picked)?.key ?? "",
    several: null,
  };
}

/** What choosing one place sets: that project or folder alone, or neither for every one. */
export function placePick(state: PageState, menu: Menu, key: string): Partial<PageState> {
  if (key === "") return { projects: [], paths: [] };
  if (key.startsWith("project:")) return { projects: [key.slice("project:".length)], paths: [] };
  const item = menu.items.find((one) => one.key === key);
  const folder = state.paths.includes(key) || (item?.patch?.paths ?? []).includes(key);
  return folder ? { paths: [key], projects: [] } : { projects: [key], paths: [] };
}
