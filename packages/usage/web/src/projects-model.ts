// The Projects tab (Folders where projects is not installed) with no DOM: the small charts
// of the range's dearest places, by day or by month on one scale, and the table of those
// places, dearest first. A place is a project key, or the folder of files that carry none;
// in Folders it is a folder alone. A folder is written under the home folder the answer
// gives. Every figure is one a report gives: a cost that is not whole reads `at least`,
// one nothing in which could be priced `no price`, never a zero.
//
// The tab's range is the tab's own, held for the document's life: `This window` (since
// the leading window opened), a preset, all time, or two days of one's own.

import type { Table } from "./chart-model.ts";
import { costWords, DAYS_MAX, rangeBy, rangeDays, rangeLabel, sumRows, whyNotWhole } from "./cost-model.ts";
import type { Range, Sum } from "./cost-model.ts";
import { addDays, daysFrom, daysOf, isDay, seconds } from "./days.ts";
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
export function rangeTitle(range: TabRange, opened: string | null, today: string, clock: Clock): string {
  const shown = rangeInForce(range, opened);
  if (shown.kind === "window") return THIS_WINDOW;
  const words = rangeLabel(shown, today, clock);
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

/** How many places the tab charts. */
export const CHARTS = 9;

function withQuery(path: string, keys: [string, string][]): string {
  const query = new URLSearchParams(keys).toString();
  return query ? `${path}?${query}` : path;
}

/** The places over some query keys: by project key, or by folder. */
export function placesAt(keys: [string, string][], folders: boolean): string {
  return withQuery("api/projects", [...(folders ? [["by", "folder"] as [string, string]] : []), ...keys]);
}

/** What the tab reads: the places of the range, which the charts and the table both show,
 * and those since the leading window opened (none while no window is open). Two the same
 * are one read. */
export function projectsPaths(range: TabRange, opened: string | null, today: string, folders: boolean):
  { window: string | null; table: string } {
  return {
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

/** Whether a range's place charts read a period by day or by month. This window counts
 * its days from the local day it opened on, as `chartSpan` does. */
export function chartBy(range: TabRange, opened: string | null, today: string,
                        clock: Clock ): "day" | "month" {
  const shown = rangeInForce(range, opened);
  if (shown.kind !== "window") return rangeBy(shown, today);
  const at = seconds(opened);
  if (at === null) return "day";
  return daysFrom(clock.day(at), today) + 1 > DAYS_MAX ? "month" : "day";
}

/** A place's chart read: its cost in each period of the tab's range. */
export function chartPath(row: Pick<ProjectRow, "project" | "cwd">, folders: boolean, range: TabRange,
                          opened: string | null, today: string, clock: Clock ): string | null {
  const key = placeKey(row, folders);
  if (key === null) return null;
  return withQuery("api/daily", [["by", chartBy(range, opened, today, clock)], ...rangeKeys(range, opened, today),
                                 [folders ? "folder" : "project", key]]);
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

/** The places the tab charts: the dearest `CHARTS` of the range that a filter can ask for. */
export function chartedPlaces(places: Report<ProjectRow> | null, folders: boolean): ProjectRow[] {
  if (places === null) return [];
  const named = (row: ProjectRow): string => placeName(row, folders, places.home);
  return dearestFirst(places.rows.filter((row) => placeKey(row, folders) !== null), named).slice(0, CHARTS);
}

// --- the model -----------------------------------------------------------------------------

/** One small chart. */
export interface PlaceChart {
  key: string;
  name: string;
  /** `$3,603 in the last 30 days · $423 this window`; the window's part is absent while no window
   * is open or its read has not answered. */
  figure: string;
  /** Why the range's cost is not whole; null for a whole one. */
  why: string | null;
  /** The cost of each period of the range, oldest first; null until the chart's read answers. */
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
  /** `Projects, each day, Last 30 days`. */
  chartsHeading: string;
  /** `shaded: this window. One scale for all.`, without the shade's words while no window
   * is open or the charts themselves show This window. */
  chartsNote: string;
  charts: PlaceChart[];
  /** The range's periods, oldest first. */
  days: string[];
  /** The one scale: the dearest period of any chart that answered. */
  top: number;
  /** Where the shade starts, from 0 (the first period) to 1 (the last); null with no
   * window open or while This window is the range. */
  shadeFrom: number | null;
  /** The charts' figures as a table: a row a period, newest first, a column a place. */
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
  window: Report<ProjectRow> | null;
  /** The places of the range, charted and listed. */
  table: Report<ProjectRow> | null;
  /** Each charted place's daily report by its key; null until it answers. */
  daily: Map<string, Report<DayRow> | null>;
}

/** Each period's dollars in a daily report, its rows by period and model summed, a period
 * with no priced row 0. */
export function dayCosts(report: Report<DayRow>, days: string[]): number[] {
  const by = new Map<string, number>();
  for (const row of report.rows) {
    if (row.period === null || row.cost === null) continue;
    by.set(row.period, (by.get(row.period) ?? 0) + row.cost);
  }
  return days.map((day) => by.get(day) ?? 0);
}

/** The first and last day a chart range covers; null for all time. */
export function chartSpan(range: TabRange, opened: string | null, today: string,
                          clock: Clock ): { since: string; until: string } | null {
  const shown = rangeInForce(range, opened);
  if (shown.kind !== "window") return rangeDays(shown, today);
  const at = seconds(opened);
  return at === null || !isDay(today) ? null : { since: clock.day(at), until: today };
}

/** A month after `month` (`YYYY-MM`). */
function nextMonth(month: string): string {
  const [year, at] = month.split("-").map(Number);
  return at === 12 ? `${year + 1}-01` : `${year}-${String(at + 1).padStart(2, "0")}`;
}

/** Every day or month the range's charts hold, oldest first. */
function chartPeriods(facts: ProjectsFacts, by: "day" | "month", clock: Clock): string[] {
  const span = chartSpan(facts.range, facts.opened, facts.today, clock);
  if (by === "day") return span === null ? [] : daysOf(span.since, span.until);
  const used = [...facts.daily.values()].flatMap((report) => report?.rows ?? [])
    .map((row) => row.period).filter((period): period is string => period !== null).sort();
  const first = span === null ? used[0] : span.since.slice(0, 7);
  const last = span === null ? used[used.length - 1] : span.until.slice(0, 7);
  const periods: string[] = [];
  for (let month = first; month !== undefined && month <= last && periods.length < 1200; month = nextMonth(month)) {
    periods.push(month);
  }
  return periods;
}

/** The range as a chart figure names it. */
function chartRangeWords(range: TabRange, opened: string | null, today: string, clock: Clock): string {
  const shown = rangeInForce(range, opened);
  if (shown.kind === "window") return "this window";
  const words = rangeLabel(shown, today, clock);
  if (shown.kind === "today" || shown.kind === "all") return words;
  return shown.kind === "custom" ? `from ${words}` : `in the ${words}`;
}

/** Where the shade over the window's periods starts on a chart of `days`: the day or month
 * the window opened, from 0 to 1; 0 when it opened before the first period; null when it
 * is unknown or opened after the last. */
export function shadeStart(opened: string | null, days: string[], clock: Clock ): number | null {
  const at = seconds(opened);
  if (at === null || days.length === 0) return null;
  const day = days[0]?.length === 7 ? clock.day(at).slice(0, 7) : clock.day(at);
  if (day <= days[0]) return 0;
  const i = days.indexOf(day);
  if (i < 0) return null;
  return days.length === 1 ? 0 : i / (days.length - 1);
}

/** The Projects tab at its facts. */
export function projectsModel(facts: ProjectsFacts, clock: Clock ): ProjectsModel {
  const { folders, window, table, today } = facts;
  const noun = folders ? "Folders" : "Projects";
  const by = chartBy(facts.range, facts.opened, today, clock);
  const days = chartPeriods(facts, by, clock);
  const inWindow = rangeInForce(facts.range, facts.opened).kind === "window";
  const shadeFrom = inWindow ? null : shadeStart(facts.opened, days, clock);
  const rangeWords = chartRangeWords(facts.range, facts.opened, today, clock);
  const windowRows = window === null ? null
    : new Map(window.rows.map((row) => [placeKey(row, folders), row] as const));
  const charts = chartedPlaces(table, folders).map((row): PlaceChart => {
    const key = placeKey(row, folders) as string;
    const name = placeName(row, folders, table?.home);
    const sum = sumOf(row);
    const mine = windowRows?.get(key) ?? null;
    const now = inWindow || windowRows === null || shadeFrom === null ? ""
      : ` · ${mine === null ? fmtCost(0) : costWords(sumOf(mine))} this window`;
    const report = facts.daily.get(key) ?? null;
    return { key, name, figure: `${costWords(sum)} ${rangeWords}${now}`, why: whyNotWhole(sum),
             values: report === null ? null : dayCosts(report, days),
             label: `${name}: cost each ${by}, ${rangeWords}`, patch: placePatch(row, folders) };
  });
  const top = Math.max(0, ...charts.flatMap((chart) => chart.values ?? []));
  const chartsTable: Table = {
    columns: [{ label: by === "day" ? "Day" : "Month", num: false },
              ...charts.map((chart) => ({ label: chart.name, num: true }))],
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
    chartsHeading: `${noun}, each ${by}, ${rangeTitle(facts.range, facts.opened, today, clock)}`,
    chartsNote: shadeFrom === null ? "One scale for all." : "shaded: this window. One scale for all.",
    charts, days, top, shadeFrom, chartsTable,
    tableHeading: `${rangeTitle(facts.range, facts.opened, today, clock)}, dearest first`,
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
