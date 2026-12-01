// The Windows tab, with no DOM: the weekly window whose periods it shows, the reads it
// makes, the bars a period each, and the inspector of the picked period. The calendar is
// calendar-model.ts's, which Overview draws too. A day belongs to the period that holds
// its local noon (`periodDays`), so a day cut by a reset late in the evening falls wholly
// in one period. The clock is passed in, so the Node tests read the same words in any zone.

import { PERIODS_SHOWN, periodDays, periodSpan } from "./calendar-model.ts";
import type { DayClock } from "./calendar-model.ts";
import type { Table } from "./chart-model.ts";
import { niceTop } from "./chart-model.ts";
import { costWords, countWords } from "./cost-model.ts";
import { dateWord, seconds, whenWord } from "./days.ts";
import type { Clock } from "./days.ts";
import type { ModelRow, OpenedWindow, Period, Periods, PeriodSums, Report, SessionRef, SessionRow, Window }
  from "./feed.ts";
import { leading, WEEK } from "./frame-model.ts";
import { harnessName, percentWords } from "./limits-model.ts";
import { fmtCost, fmtTokens } from "./views.ts";

export type WindowsMeasure = "cost" | "output";

export const MEASURES: { key: WindowsMeasure; label: string }[] = [
  { key: "cost", label: "Cost" }, { key: "output", label: "Output tokens" },
];

export const MAP_SENTENCE_END = "Click a day to open its sessions.";

// --- which window, and its reads ------------------------------------------------------------

/**
 * The window whose periods the tab shows: the leading harness's 7-day main window when it
 * has a start, else another harness's. Null with neither, and the tab shows the 53-week
 * map and the Cost rows alone.
 */
export function periodsWindow(limits: Parameters<typeof leading>[0]): Window | null {
  const { lead, others } = leading(limits);
  const rows = lead === null ? [] : [lead, ...others];
  return rows.find((row) => row.window_minutes === WEEK && seconds(row.opened ?? null) !== null) ?? null;
}

/** `/api/periods` for the window's last 13 periods; null for a window with no length. */
export function periodsPath(row: Pick<Window, "harness" | "limit_id" | "window_minutes">): string | null {
  if (row.window_minutes === null) return null;
  const query = new URLSearchParams([["harness", row.harness], ["limit_id", row.limit_id],
                                     ["minutes", String(row.window_minutes)], ["count", String(PERIODS_SHOWN)]]);
  return `api/periods?${query.toString()}`;
}

/** `/api/models` over one period, by its times. */
export function periodModelsPath(period: Pick<Period, "opened" | "resets_at">): string {
  return `api/models?${new URLSearchParams([["since", period.opened], ["until", period.resets_at]]).toString()}`;
}

/** How many dearest sessions the inspector lists. */
export const INSPECTOR_DEAREST = 10;

/** `/api/sessions` over one closed period, the window's harness alone, the dearest first. */
export function periodSessionsPath(period: Pick<Period, "opened" | "resets_at">, harness: string): string {
  const query = new URLSearchParams([["since", period.opened], ["until", period.resets_at], ["harness", harness],
                                     ["top", String(INSPECTOR_DEAREST)]]);
  return `api/sessions?${query.toString()}`;
}

/** The period the inspector shows: the one opened at `picked`, else the open one. */
export function pickedPeriod(periods: Periods | null, picked: string | null): Period | null {
  if (periods === null) return null;
  return periods.periods.find((one) => one.opened === picked)
    ?? periods.periods.find((one) => one.open) ?? periods.periods[0] ?? null;
}

// --- days -----------------------------------------------------------------------------------

const WEEKDAY_NAMES = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

function weekdayName(day: string): string {
  const at = Date.parse(`${day}T00:00:00Z`);
  return Number.isNaN(at) ? day : WEEKDAY_NAMES[new Date(at).getUTCDay()];
}

/** The tab's heading: `Weekly windows, Saturday to Friday, cut at the 11:00 PM reset`. */
export function windowsHeading(periods: Periods | null, clock: DayClock ): string {
  const open = periods === null ? null : pickedPeriod(periods, null);
  const days = open === null ? [] : periodDays(open, clock);
  const opened = open === null ? null : seconds(open.opened);
  if (days.length === 0 || opened === null) return "Weekly windows";
  return `Weekly windows, ${weekdayName(days[0])} to ${weekdayName(days[days.length - 1])}, `
    + `cut at the ${clock.clock(opened)} reset`;
}

/** A bar's two labels under it: its first day, and `now` for the open period, else where
 * it ends, `to 20`, or `to Oct 2` across a month. */
export function periodLabels(period: Pick<Period, "opened" | "resets_at" | "open">,
                             clock: DayClock ): [string, string] {
  const days = periodDays(period, clock);
  if (days.length === 0) return ["", ""];
  const first = days[0];
  const last = days[days.length - 1];
  if (period.open) return [dateWord(first, clock), "now"];
  return [dateWord(first, clock), first.slice(0, 7) === last.slice(0, 7) ? `to ${Number(last.slice(8))}` : `to ${dateWord(last, clock)}`];
}

// --- figures ----------------------------------------------------------------------------------

/** Short dollars for a bar's label: `$2.6k`, `$412`, `$8.40`. */
export function shortCost(cost: number | null): string {
  if (cost === null || !Number.isFinite(cost)) return "—";
  if (cost >= 1000) return `$${Number((cost / 1000).toPrecision(2))}k`;
  if (cost >= 100) return `$${Math.round(cost)}`;
  return fmtCost(cost);
}

/** A change against a figure before: `▲ 54%`, `▼ 12%`, `level`; null with nothing to
 * compare against. */
export function changeWords(now: number | null, before: number | null): string | null {
  if (now === null || before === null || !(before > 0)) return null;
  const change = Math.round(((now - before) / before) * 100);
  if (change === 0) return "level";
  return change > 0 ? `▲ ${change}%` : `▼ ${-change}%`;
}

/** A figure against the usual: `1.7× a usual week`; null with no usual. */
export function usualWords(now: number | null, usual: number | null | undefined): string | null {
  if (now === null || usual === null || usual === undefined || !(usual > 0)) return null;
  return `${(now / usual).toFixed(1)}× a usual week`;
}

function sumsOf(list: PeriodSums[] | null, harness: string): PeriodSums | null {
  return list?.find((one) => one.harness === harness) ?? null;
}

/** The harnesses a periods answer names, the window's own first, then by name; another
 * harness only where it made a request in one of the periods. */
export function periodHarnesses(periods: Periods): string[] {
  const names = new Set<string>();
  for (const one of periods.periods) {
    for (const sums of one.by_harness ?? []) if (sums.requests > 0) names.add(sums.harness);
  }
  names.delete(periods.harness);
  return [periods.harness, ...[...names].sort()];
}

function measureOf(sums: PeriodSums | null, measure: WindowsMeasure): number {
  if (sums === null) return 0;
  return measure === "cost" ? sums.cost ?? 0 : sums.output;
}

// --- the bars -------------------------------------------------------------------------------

export interface WindowsSeries {
  key: string;
  label: string;
  /** The page's stacked-bar shade, 1 first. */
  shade: number;
}

export interface WindowBar {
  opened: string;
  open: boolean;
  picked: boolean;
  parts: { key: string; shade: number; value: number }[];
  total: number;
  /** Over the bar: `$2.6k`, `1.2M`. */
  label: string;
  /** Over the label: `62% so far` on the open period, `71%` on a closed one that has it. */
  percent: string | null;
  under: [string, string];
  aria: string;
}

export interface WindowBars {
  measure: WindowsMeasure;
  series: WindowsSeries[];
  /** Oldest first. */
  bars: WindowBar[];
  top: number;
  /** The dashed line: `usual week $2.4k`; null with no usual. */
  usual: { value: number; label: string } | null;
  /** Under the legend: which periods have a plan percent. */
  note: string | null;
  /** Dim, under the note: the earlier cuts were stepped back, not read. */
  projected: string | null;
  table: Table;
}

export const PROJECTED = "Earlier windows are cut by stepping back from this reset; their cuts were not read.";

/** Which periods carry a plan percent, and how long readings are kept. */
export function percentNote(periods: Periods): string | null {
  const kept = `readings are kept ${countWords(Math.round(periods.history_days), "day")}.`;
  const count = periods.periods.filter((one) => one.used_percent !== null).length;
  if (count >= periods.periods.length) return null;
  if (count <= 1) return `Plan percent only for this window: ${kept}`;
  return `Plan percent only for the newest ${count} windows: ${kept}`;
}

/** The bars a period each, oldest left, stacked by harness. Null while the answer sums no
 * spend (the window is not the main limit, or there is no index). */
export function windowBars(periods: Periods, measure: WindowsMeasure, picked: string | null,
                           row: Pick<Window, "used_percent"> | null, clock: DayClock ): WindowBars | null {
  if (periods.periods.some((one) => one.by_harness === null)) return null;
  const chosen = pickedPeriod(periods, picked);
  const harnesses = periodHarnesses(periods);
  const series = harnesses.map((key, i) => ({ key, label: harnessName(key), shade: i + 1 }));
  const words = (value: number): string => (measure === "cost" ? shortCost(value) : fmtTokens(value));
  const bars = [...periods.periods].reverse().map((one): WindowBar => {
    const parts = series.map((item) => ({ key: item.key, shade: item.shade,
                                          value: measureOf(sumsOf(one.by_harness, item.key), measure) }));
    const total = parts.reduce((sum, part) => sum + part.value, 0);
    const used = one.open ? row?.used_percent ?? one.used_percent : one.used_percent;
    const percent = used === null ? null : one.open ? `${percentWords(used)} so far` : percentWords(used);
    const under = periodLabels(one, clock);
    return { opened: one.opened, open: one.open, picked: one === chosen, parts, total, label: words(total), percent,
             under, aria: `${periodSpan(one, clock)}: ${words(total)}${percent === null ? "" : `, ${percent}`}` };
  });
  const own = periods.usual?.find((one) => one.harness === periods.harness) ?? null;
  const usualValue = own === null ? null : measure === "cost" ? own.cost : own.output;
  const usual = usualValue === null || !(usualValue > 0) ? null : { value: usualValue, label: `usual week ${words(usualValue)}` };
  const most = Math.max(0, usual?.value ?? 0, ...bars.map((bar) => bar.total));
  const top = most > 0 ? niceTop(most) : 1;
  const table: Table = {
    columns: [{ label: "Window", num: false }, ...series.map((item) => ({ label: item.label, num: true })),
              { label: "Requests", num: true }, { label: "Plan", num: true }],
    rows: [...periods.periods].map((one) => ({
      key: one.opened,
      cells: [periodSpan(one, clock),
              ...series.map((item) => {
                const sums = sumsOf(one.by_harness, item.key);
                if (sums === null) return words(0);
                return measure === "cost" ? costWords({ cost: sums.cost, complete: sums.complete }) : fmtTokens(sums.output);
              }),
              (one.by_harness ?? []).reduce((sum, item) => sum + item.requests, 0).toLocaleString("en-US"),
              one.used_percent === null ? "—" : percentWords(one.used_percent)],
    })),
  };
  return { measure, series, bars, top, usual, note: percentNote(periods), projected: periods.projected ? PROJECTED : null,
           table };
}

/** The bars' sizes, in px. */
export const BARS_SIZE = { width: 640, height: 168, top: 30, base: 132, pitch: 48, bar: 26, left: 8 };

export interface BarsDraw {
  width: number;
  height: number;
  bars: (WindowBar & { x: number; y: number; height: number; middle: number;
                       rects: { key: string; shade: number; y: number; height: number }[] })[];
  usual: { y: number; label: string } | null;
  base: number;
}

/** The bars placed: oldest left, each `pitch` apart, scaled to `top`. */
export function barsDraw(model: WindowBars): BarsDraw {
  const size = BARS_SIZE;
  const span = size.base - size.top;
  const scale = (value: number): number => (value / model.top) * span;
  const bars = model.bars.map((bar, i) => {
    const x = size.left + i * size.pitch + (size.pitch - size.bar) / 2;
    let y = size.base;
    const rects = bar.parts.filter((part) => part.value > 0).map((part) => {
      const height = scale(part.value);
      y -= height;
      return { key: part.key, shade: part.shade, y, height };
    });
    return { ...bar, x, y, height: size.base - y, middle: x + size.bar / 2, rects };
  });
  return {
    width: Math.max(size.width, size.left * 2 + model.bars.length * size.pitch), height: size.height, bars,
    usual: model.usual === null ? null : { y: size.base - scale(model.usual.value), label: model.usual.label },
    base: size.base,
  };
}

// --- the inspector --------------------------------------------------------------------------

export interface InspectorLine {
  key: string;
  label: string;
  figure: string;
}

export interface InspectorSession {
  harness: string;
  id: string;
  name: string;
  where: string | null;
  figure: string;
}

export interface Inspector {
  title: string;
  status: string;
  lines: InspectorLine[];
  /** The dearest six models; null until the read answers. */
  models: InspectorLine[] | null;
  /** The dearest sessions of the window's harness; null until the read answers. */
  sessions: InspectorSession[] | null;
  /** `42 Claude sessions, $4,178 in all.` */
  sessionsAll: string | null;
}

export interface InspectorFacts {
  periods: Periods;
  period: Period;
  /** The window's limits row, for the open period's percent and reset. */
  row: Pick<Window, "used_percent" | "resets_at"> | null;
  today: string | null;
  models: Report<ModelRow> | null;
  /** The open period's dearest sessions, from `/api/window`. */
  used: OpenedWindow | null;
  /** A closed period's dearest sessions, from `/api/sessions`. */
  sessions: Report<SessionRow> | null;
  name: (ref: SessionRef) => { name: string; where: string | null };
}

export const MODELS_SHOWN = 6;

/** The inspector of one period. */
export function inspectorModel(facts: InspectorFacts, clock: DayClock ): Inspector {
  const { periods, period } = facts;
  const harness = periods.harness;
  const who = harnessName(harness);
  const index = periods.periods.indexOf(period);
  const before = periods.periods[index + 1] ?? null;
  let status: string;
  if (period.open) {
    const used = facts.row?.used_percent ?? period.used_percent;
    const resets = seconds(facts.row?.resets_at ?? period.resets_at);
    status = `Open now. ${who}${used === null ? "" : ` at ${percentWords(used)}`}`
      + `${resets === null ? "" : `, resets ${whenWord(resets, facts.today, clock, true)}`}.`;
  } else {
    const resets = seconds(period.resets_at);
    const day = resets === null ? null : clock.day(resets);
    const when = resets === null || day === null ? period.resets_at
      : `${weekdayName(day).slice(0, 3)} ${dateWord(day, clock)} at ${clock.clock(resets)}`;
    status = period.used_percent === null ? `Closed ${when}. No plan percent kept.`
      : `Closed ${when}, at ${percentWords(period.used_percent)}.`;
  }
  const lines: InspectorLine[] = [];
  const whole = sumsOf(period.by_harness, harness);
  if (whole !== null) {
    lines.push({ key: harness, label: who, figure: costWords({ cost: whole.cost, complete: whole.complete }) });
    const own = periods.usual?.find((one) => one.harness === harness) ?? null;
    const likeNow = period.open ? sumsOf(period.to_elapsed, harness)?.cost ?? whole.cost : whole.cost;
    const usual = usualWords(likeNow, period.open ? own?.cost_to_elapsed : own?.cost);
    if (usual !== null) lines.push({ key: "usual", label: "against the usual", figure: usual });
    const was = before === null ? null : period.open ? sumsOf(before.to_elapsed, harness)?.cost ?? null
      : sumsOf(before.by_harness, harness)?.cost ?? null;
    const change = changeWords(likeNow, was);
    if (change !== null) lines.push({ key: "before", label: "against the window before", figure: change });
  }
  for (const sums of period.by_harness ?? []) {
    if (sums.harness === harness || sums.requests === 0) continue;
    lines.push({ key: sums.harness, label: harnessName(sums.harness),
                 figure: costWords({ cost: sums.cost, complete: sums.complete }) });
  }
  if (period.by_harness !== null) {
    const all = period.by_harness;
    lines.push({ key: "output", label: "Output", figure: `${fmtTokens(all.reduce((sum, one) => sum + one.output, 0))} tokens` });
    lines.push({ key: "requests", label: "Requests",
                 figure: all.reduce((sum, one) => sum + one.requests, 0).toLocaleString("en-US") });
  }
  const models = facts.models === null ? null : [...facts.models.rows]
    .sort((a, b) => (b.cost ?? -1) - (a.cost ?? -1) || b.tokens - a.tokens).slice(0, MODELS_SHOWN)
    .map((row) => ({ key: row.model ?? "", label: row.model ?? "unknown model",
                     figure: row.cost === null ? `${fmtTokens(row.tokens)} tokens unpriced`
                       : costWords({ cost: row.cost, complete: row.complete }) }));
  const named = (ref: SessionRef, cost: number | null): InspectorSession | null => {
    if (ref.session_id === null) return null;
    const { name, where } = facts.name(ref);
    return { harness: ref.harness, id: ref.session_id, name, where, figure: fmtCost(cost) };
  };
  let sessions: InspectorSession[] | null = null;
  let sessionsAll: string | null = null;
  const allWords = (count: number, cost: number | null, complete: boolean): string =>
    `${countWords(count, `${who} session`)}, ${costWords({ cost, complete })} in all.`;
  if (period.open && facts.used !== null && facts.used.used !== null) {
    const used = facts.used.used;
    sessions = used.rows.map((one) => named(one, one.cost)).filter((one) => one !== null);
    sessionsAll = allWords(used.count, used.cost, used.complete);
  } else if (!period.open && facts.sessions !== null) {
    const report = facts.sessions;
    sessions = report.rows.map((one) => named(one, one.cost)).filter((one) => one !== null);
    sessionsAll = allWords(report.count ?? report.rows.length, report.total.cost, report.total.complete);
  }
  return { title: periodSpan(period, clock), status, lines, models, sessions, sessionsAll };
}

/** The 53-week map's sentence on this tab, where a day opens Sessions over it. */
export function mapSentence(tz: string): string {
  return `Trailing 53 weeks · days in ${tz}. ${MAP_SENTENCE_END}`;
}
