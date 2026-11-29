// The Projects tab (Folders where projects is not installed) with no DOM: the small charts
// of the dearest places' cost each day over the last 30 days, all on one scale with the
// leading window's days shaded, and the table of the places of the tab's range, dearest
// first. A place is a project key, or the folder of files that carry none; in Folders it
// is a folder alone. A folder is written under the home folder the answer gives. Every
// figure is one a report gives: a cost that is not whole reads `at least`, one nothing in
// which could be priced `no price`, never a zero.
//
// The tab's range is the tab's own, held for the document's life: `This window` (since
// the leading window opened), a preset, all time, or two days of one's own.

import type { Table } from "./chart-model.ts";
import { costWords, rangeDays, rangeLabel, sumRows, whyNotWhole } from "./cost-model.ts";
import type { Range, Sum } from "./cost-model.ts";
import { addDays, daysOf, isDay, LOCAL, seconds } from "./days.ts";
import type { Clock } from "./days.ts";
import type { DayRow, ProjectRow, Report, RowSums } from "./feed.ts";
import { tilde } from "./filter-model.ts";
import type { PageState } from "./filter-model.ts";
import { figuresTable, NO_FOLDER } from "./sections-model.ts";
import { fmtCost, fmtTokens } from "./views.ts";

// --- the tab's range ----------------------------------------------------------------------

/** A tab's range: one of the filter line's, or the leading window's days so far. */
export type TabRange = Range | { kind: "window" };
export type TabRangeKey = TabRange["kind"];

export const THIS_WINDOW = "This window";
export const ALL_TIME = "All time";
export const CUSTOM = "From … to";

/** The range a tab draws: `This window` while no window is open reads the last 30 days. */
export function rangeInForce(range: TabRange, opened: string | null): TabRange {
  return range.kind === "window" && seconds(opened) === null ? { kind: "30d" } : range;
}

/** The query keys of a tab's range: `since` the window's opening time, or the range's
 * first and last day, or none for all time. */
export function rangeKeys(range: TabRange, opened: string | null, today: string): [string, string][] {
  const shown = rangeInForce(range, opened);
  if (shown.kind === "window") return [["since", opened as string]];
  const days = rangeDays(shown, today);
  return days === null ? [] : [["since", days.since], ["until", days.until]];
}

/** A range as a heading names it: `This window`, `Last 30 days`, `All time`, `Oct 10 to Nov 1`. */
export function rangeTitle(range: TabRange, opened: string | null, today: string): string {
  const shown = rangeInForce(range, opened);
  if (shown.kind === "window") return THIS_WINDOW;
  const words = rangeLabel(shown, today);
  return `${words.charAt(0).toUpperCase()}${words.slice(1)}`;
}

/** One choice of a tab's range menu. */
export interface RangeChoice {
  key: TabRangeKey;
  label: string;
}

/** The range menu's choices: `This window` while a window is open, the presets, all time
 * and a range of one's own. */
export function rangeChoices(opened: string | null): RangeChoice[] {
  return [
    ...(seconds(opened) === null ? [] : [{ key: "window" as const, label: THIS_WINDOW }]),
    { key: "today", label: "Today" }, { key: "7d", label: "Last 7 days" }, { key: "30d", label: "Last 30 days" },
    { key: "90d", label: "Last 90 days" }, { key: "all", label: ALL_TIME }, { key: "custom", label: CUSTOM },
  ];
}

/** The range a choice sets; a range of one's own takes its two days elsewhere. */
export function choiceRange(key: Exclude<TabRangeKey, "custom">): TabRange {
  return { kind: key } as TabRange;
}

/** The two days a range of one's own opens with: the range in force, or the last 30 days. */
export function customDays(range: TabRange, opened: string | null, today: string): { since: string; until: string } {
  const shown = rangeInForce(range, opened);
  const days = shown.kind === "window" ? null : rangeDays(shown, today);
  return days ?? { since: addDays(today, -29) ?? today, until: today };
}

// --- the reads -----------------------------------------------------------------------------

/** How many places the tab charts, and the days each chart covers. */
export const CHARTS = 9;
export const CHART_DAYS = 30;

function withQuery(path: string, keys: [string, string][]): string {
  const query = new URLSearchParams(keys).toString();
  return query ? `${path}?${query}` : path;
}

/** The first and last day the charts cover. */
export function chartDays(today: string): { since: string; until: string } {
  return { since: addDays(today, 1 - CHART_DAYS) ?? today, until: today };
}

/** The places over some query keys: by project key, or by folder. */
export function placesAt(keys: [string, string][], folders: boolean): string {
  return withQuery("api/projects", [...(folders ? [["by", "folder"] as [string, string]] : []), ...keys]);
}

/** What the tab reads: the places of the charts' 30 days, those since the leading window
 * opened (none while no window is open), and those of the tab's range. Two the same are
 * one read. */
export function projectsPaths(range: TabRange, opened: string | null, today: string, folders: boolean):
  { month: string; window: string | null; table: string } {
  const days = chartDays(today);
  return {
    month: placesAt([["since", days.since], ["until", days.until]], folders),
    window: seconds(opened) === null ? null : placesAt([["since", opened as string]], folders),
    table: placesAt(rangeKeys(range, opened, today), folders),
  };
}

/** The key that asks for a place: its project key, else its folder, which the `project`
 * filter matches for files with no key; in Folders its folder. Null for files with no
 * folder, which no filter can ask for. */
export function placeKey(row: Pick<ProjectRow, "project" | "cwd">, folders: boolean): string | null {
  return folders ? row.cwd : row.project ?? row.cwd;
}

/** A place's chart read: its cost each day of the charts' 30 days. */
export function chartPath(row: Pick<ProjectRow, "project" | "cwd">, folders: boolean, today: string): string | null {
  const key = placeKey(row, folders);
  if (key === null) return null;
  const days = chartDays(today);
  return withQuery("api/daily", [["since", days.since], ["until", days.until], [folders ? "folder" : "project", key]]);
}

/** The filter a press on a place sets before Sessions opens: its project key, the folder
 * of files with no key (as a project filter, which matches those files alone), or in
 * Folders its folder. Null for files with no folder. */
export function placePatch(row: Pick<ProjectRow, "project" | "cwd">, folders: boolean): Partial<PageState> | null {
  const key = placeKey(row, folders);
  if (key === null) return null;
  return folders ? { paths: [key], projects: [] } : { projects: [key], paths: [] };
}

/** A place's name: its project key, else its folder under the home folder, else `no folder`. */
export function placeName(row: Pick<ProjectRow, "project" | "cwd">, folders: boolean, home: string | null | undefined): string {
  if (!folders && row.project !== null) return row.project;
  return row.cwd === null ? NO_FOLDER : tilde(row.cwd, home);
}

const sumOf = (row: RowSums): Sum => sumRows([row]);

/** By cost, dearest first, a place nothing of which was priced last; then by tokens; then name. */
export function dearestFirst<R extends Pick<RowSums, "cost" | "tokens">>(rows: R[], name: (row: R) => string): R[] {
  return [...rows].sort((one, other) => {
    if ((one.cost === null) !== (other.cost === null)) return one.cost === null ? 1 : -1;
    const cost = (other.cost ?? 0) - (one.cost ?? 0);
    if (cost !== 0) return cost;
    if (other.tokens !== one.tokens) return other.tokens - one.tokens;
    return name(one) < name(other) ? -1 : name(one) > name(other) ? 1 : 0;
  });
}

/** The places the tab charts: the dearest `CHARTS` of the 30 days that a filter can ask for. */
export function chartedPlaces(month: Report<ProjectRow> | null, folders: boolean): ProjectRow[] {
  if (month === null) return [];
  const named = (row: ProjectRow): string => placeName(row, folders, month.home);
  return dearestFirst(month.rows.filter((row) => placeKey(row, folders) !== null), named).slice(0, CHARTS);
}

// --- the model -----------------------------------------------------------------------------

/** One small chart. */
export interface PlaceChart {
  key: string;
  name: string;
  /** `$3,603 in 30 days · $423 this window`; the window's part is absent while no window
   * is open or its read has not answered. */
  figure: string;
  /** Why the 30 days' cost is not whole; null for a whole one. */
  why: string | null;
  /** The cost of each of the 30 days, oldest first; null until the chart's read answers. */
  values: number[] | null;
  /** The chart's accessible name. */
  label: string;
  patch: Partial<PageState> | null;
}

/** One row of the table. */
export interface PlaceRow {
  key: string;
  name: string;
  /** The folder whole where the name is a folder written short, for its hover. */
  title: string | null;
  cost: string;
  why: string | null;
  output: string;
  patch: Partial<PageState> | null;
}

export interface ProjectsModel {
  /** `Projects, each day for 30 days`. */
  chartsHeading: string;
  /** `shaded: this window. One scale for all.`, without the shade's words while no window
   * is open. */
  chartsNote: string;
  charts: PlaceChart[];
  /** The 30 days, oldest first. */
  days: string[];
  /** The one scale: the dearest day of any chart that answered. */
  top: number;
  /** Where the shade starts, from 0 (the first day) to 1 (the last); null with no window
   * open. */
  shadeFrom: number | null;
  /** The charts' figures as a table: a row a day, newest first, a column a place. */
  chartsTable: Table;
  /** `This window, dearest first`. */
  tableHeading: string;
  /** `Project` or `Folder`. */
  column: string;
  /** Null until the table's read answers. */
  rows: PlaceRow[] | null;
  /** `91 in all. Click one to see its sessions.`; `Nothing was used in this range.` with none. */
  count: string | null;
  /** Every figure of the table's places, as main's section table gives them. */
  figures: Table | null;
}

export const NOTHING_HERE = "Nothing was used in this range.";
export const CLICK = "Click one to see its sessions.";

export interface ProjectsFacts {
  range: TabRange;
  opened: string | null;
  today: string;
  folders: boolean;
  month: Report<ProjectRow> | null;
  window: Report<ProjectRow> | null;
  table: Report<ProjectRow> | null;
  /** Each charted place's daily report by its key; null until it answers. */
  daily: Map<string, Report<DayRow> | null>;
}

/** Each day's dollars in a daily report, its rows by day and model summed, a day with no
 * priced row 0. */
export function dayCosts(report: Report<DayRow>, days: string[]): number[] {
  const by = new Map<string, number>();
  for (const row of report.rows) {
    if (row.period === null || row.cost === null) continue;
    by.set(row.period, (by.get(row.period) ?? 0) + row.cost);
  }
  return days.map((day) => by.get(day) ?? 0);
}

/** Where the shade over the window's days starts on a chart of `days`: the day the window
 * opened, from 0 to 1; 0 when it opened before the first day; null when it is unknown or
 * opened after the last. */
export function shadeStart(opened: string | null, days: string[], clock: Clock = LOCAL): number | null {
  const at = seconds(opened);
  if (at === null || days.length === 0) return null;
  const day = clock.day(at);
  if (day <= days[0]) return 0;
  const i = days.indexOf(day);
  if (i < 0) return null;
  return days.length === 1 ? 0 : i / (days.length - 1);
}

/** The Projects tab at its facts. */
export function projectsModel(facts: ProjectsFacts, clock: Clock = LOCAL): ProjectsModel {
  const { folders, month, window, table, today } = facts;
  const noun = folders ? "Folders" : "Projects";
  const span = isDay(today) ? chartDays(today) : null;
  const days = span === null ? [] : daysOf(span.since, span.until);
  const shadeFrom = shadeStart(facts.opened, days, clock);
  const windowRows = window === null ? null
    : new Map(window.rows.map((row) => [placeKey(row, folders), row] as const));
  const charts = chartedPlaces(month, folders).map((row): PlaceChart => {
    const key = placeKey(row, folders) as string;
    const name = placeName(row, folders, month?.home);
    const sum = sumOf(row);
    const mine = windowRows?.get(key) ?? null;
    const now = windowRows === null || shadeFrom === null ? ""
      : ` · ${mine === null ? fmtCost(0) : costWords(sumOf(mine))} this window`;
    const report = facts.daily.get(key) ?? null;
    return { key, name, figure: `${costWords(sum)} in ${CHART_DAYS} days${now}`, why: whyNotWhole(sum),
             values: report === null ? null : dayCosts(report, days),
             label: `${name}: cost each day for ${CHART_DAYS} days`, patch: placePatch(row, folders) };
  });
  const top = Math.max(0, ...charts.flatMap((chart) => chart.values ?? []));
  const chartsTable: Table = {
    columns: [{ label: "Day", num: false }, ...charts.map((chart) => ({ label: chart.name, num: true }))],
    rows: days.map((day, i) => ({
      key: day, cells: [day, ...charts.map((chart) => (chart.values === null ? "" : fmtCost(chart.values[i])))],
    })).reverse(),
  };

  let rows: PlaceRow[] | null = null;
  let count: string | null = null;
  let figures: Table | null = null;
  if (table !== null) {
    const named = (row: ProjectRow): string => placeName(row, folders, table.home);
    rows = dearestFirst(table.rows, named).map((row): PlaceRow => {
      const sum = sumOf(row);
      const name = named(row);
      const isFolder = folders || row.project === null;
      return { key: placeKey(row, folders) ?? NO_FOLDER, name, title: isFolder && row.cwd !== null ? row.cwd : null,
               cost: costWords(sum), why: whyNotWhole(sum), output: fmtTokens(row.output), patch: placePatch(row, folders) };
    });
    count = rows.length === 0 ? NOTHING_HERE : `${rows.length.toLocaleString("en-US")} in all. ${CLICK}`;
    figures = rows.length === 0 ? null : placesTable(table, folders);
  }
  return {
    chartsHeading: `${noun}, each day for ${CHART_DAYS} days`,
    chartsNote: shadeFrom === null ? "One scale for all." : "shaded: this window. One scale for all.",
    charts, days, top, shadeFrom, chartsTable,
    tableHeading: `${rangeTitle(facts.range, facts.opened, today)}, dearest first`,
    column: folders ? "Folder" : "Project", rows, count, figures,
  };
}

/** Every figure of a places answer as a table: each place's name (and its folder, for a
 * project), its models, requests, tokens and cost. */
export function placesTable(report: Report<ProjectRow>, folders: boolean): Table {
  const named = (row: ProjectRow): string => placeName(row, folders, report.home);
  const sorted = dearestFirst(report.rows, named);
  return folders
    ? figuresTable(["Folder", "Models"], sorted.map((row) => ({
      key: placeKey(row, folders) ?? NO_FOLDER, cells: [named(row), row.models.join(", ")], sum: sumOf(row) })))
    : figuresTable(["Project", "Folder", "Models"], sorted.map((row) => ({
      key: placeKey(row, folders) ?? NO_FOLDER,
      cells: [row.project ?? "", row.cwd === null ? "" : tilde(row.cwd, report.home), row.models.join(", ")],
      sum: sumOf(row) })));
}
