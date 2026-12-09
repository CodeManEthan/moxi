// What usage's row on Home says, worked out with no DOM so the Node tests can read it: the
// answer of `/api/summary` read and checked, and the row's report for Home: its line, a
// meter per plan window and an item per window that fills before it resets. The clock is
// passed in, so the tests read the same words in any zone and locale.

import { daysFrom, seconds, weekday, whenWord } from "./days.ts";
import type { Clock } from "./days.ts";
import { harnessName, percent, percentWords, windowGone } from "./limits-model.ts";
import { fmtCost } from "./views.ts";

/** One main plan window of the summary: `window` is `5h` or `7d`; times are ISO 8601. */
export interface SummaryWindow {
  window: string;
  used_percent: number;
  resets_at: string;
  /** When the window fills at the pace of its recent readings; null when it resets first. */
  full_at: string | null;
  /** When the window started; null when the readings cannot say. */
  opened?: string | null;
}

/** One harness's main windows, with the first read and the last report. */
export interface SummaryLimits {
  harness: string;
  observed_at: string;
  /** When those figures were last reported; absent when the summary named only the first read. */
  seen_at?: string | null;
  windows: SummaryWindow[];
}

/** Today's cost: `complete` is false when a model of today's could not be priced. */
export interface SummaryCost {
  day: string;
  dollars: number;
  complete: boolean;
}

/** The answer of `/api/summary`; `now` is the page server's clock, in epoch seconds.
 * `limits` is the plan of the harness reported last, `plans` every harness's. */
export interface Summary {
  now: number;
  limits: SummaryLimits | null;
  plans: SummaryLimits[];
  cost: SummaryCost | null;
}

/** A plan window that fills before it resets, as an item of Home's row report. */
export interface UsageItem {
  /** `<harness>/<window>`: `codex/7d`. */
  key: string;
  /** The window: `Codex weekly`. */
  title: string;
  /** `limit fills tomorrow 17:51`. */
  words: string;
  harness: string;
  /** `resets Wed 23:58`. */
  detail: string;
}

/** A plan window as a meter of Home's row report: the percent used out of 100, and the
 * time gone as its tick when the window's start is known. */
export interface UsageFigure {
  /** The window: `Claude 5-hour`. */
  label: string;
  value: number;
  unit: "%";
  max: 100;
  tick?: number;
  harness: string;
}

/** The row's report, as the `detail` of a `moxi-home-row` event. */
export interface UsageLine {
  parts: Array<{ text: string; heavy?: boolean }>;
  time?: string;
  needs?: number;
  items?: UsageItem[];
  figures?: UsageFigure[];
}

/** On Home's needs scale: something will run out. */
export const RUNS_OUT = 40;

/** Each main window by its name in the row, in the row's order. */
const WINDOWS: Record<string, string> = { "5h": "5-hour", "7d": "weekly" };

const isWindow = (data: any): data is SummaryWindow =>
  typeof data === "object" && data !== null && typeof data.window === "string" && data.window in WINDOWS
  && typeof data.used_percent === "number" && Number.isFinite(data.used_percent)
  && seconds(data.resets_at) !== null && (data.full_at === null || seconds(data.full_at) !== null);

/** One plan as the route sends it, else null. A window the row cannot say is left out,
 * and a plan with no window left is none; an `opened` that is no time reads as null. */
function parsePlan(data: any): SummaryLimits | null {
  if (typeof data !== "object" || data === null || typeof data.harness !== "string"
      || !Array.isArray(data.windows) || seconds(data.observed_at) === null) return null;
  const windows = data.windows.filter(isWindow)
    .sort((a: SummaryWindow, b: SummaryWindow) => Object.keys(WINDOWS).indexOf(a.window)
      - Object.keys(WINDOWS).indexOf(b.window))
    .map((window: SummaryWindow) => ({ window: window.window, used_percent: window.used_percent,
                                       resets_at: window.resets_at, full_at: window.full_at,
                                       opened: seconds(window.opened) === null ? null : window.opened }));
  if (!windows.length) return null;
  const seen = seconds(data.seen_at);
  return { harness: data.harness, observed_at: data.observed_at,
           ...(seen === null ? {} : { seen_at: data.seen_at }), windows };
}

/** The summary as the route answers it, else null. A plan the row cannot say is left
 * out; with no `plans` list, the plan read last is the only one. */
export function parseSummary(data: unknown): Summary | null {
  if (typeof data !== "object" || data === null) return null;
  const { now, limits, plans, cost } = data as Record<string, any>;
  if (typeof now !== "number" || !Number.isFinite(now)) return null;
  const found = parsePlan(limits);
  const every = Array.isArray(plans)
    ? plans.map(parsePlan).filter((plan): plan is SummaryLimits => plan !== null)
    : found === null ? [] : [found];
  const spent = typeof cost === "object" && cost !== null && typeof cost.dollars === "number"
    && Number.isFinite(cost.dollars) && typeof cost.day === "string"
    ? { day: cost.day, dollars: cost.dollars, complete: cost.complete !== false } : null;
  return { now, limits: found, plans: every, cost: spent };
}

/** A window as the row names it: `Claude 5-hour`, `Codex weekly`. */
const windowName = (harness: string, window: string): string => `${harnessName(harness)} ${WINDOWS[window]}`;

/** One meter per window of every plan, in the plans' order: the percent used, rounded
 * down as the page says it, and the time gone as the tick. */
export function usageFigures(value: Summary): UsageFigure[] {
  return value.plans.flatMap((plan) => plan.windows.map((window) => {
    const gone = windowGone(seconds(window.opened), seconds(window.resets_at), value.now);
    return { label: windowName(plan.harness, window.window), value: percent(window.used_percent),
             unit: "%" as const, max: 100 as const, ...(gone === null ? {} : { tick: percent(gone) }),
             harness: plan.harness };
  }));
}

/** A moment the row names, against `today`: `21:34` on today's date, `tomorrow 17:51` on
 * the next, the weekday up to a week on (`Wed 23:58`), else as the page words it. */
export function rowWhen(at: number, today: string, clock: Clock): string {
  return whenWord(at, today, clock);
}

/**
 * The Usage row's report; null when there is neither a limit nor a cost to say.
 *
 * - With no window filling before its reset: `Claude 5-hour 49%, resets 21:34 · weekly
 *   60% · today $19.54`, from the plan read last, the time `read 19:08`.
 * - With one filling, of any harness: the filling window takes the row, heavy, and needs
 *   the user: `Claude weekly limit fills tomorrow 17:51` then `, resets Wed 23:58 · today
 *   $19.54`, the time when its plan was read. With more filling, the earliest fill leads
 *   and the others follow it (`, 5-hour fills 20:40`, `, Codex weekly fills Wed 09:12`).
 *   Each filling window is an item, earliest fill first.
 * - With the cost alone: `today $19.54`, and no time.
 *
 * With a plan read, the report carries a meter per window of every plan. A window that is
 * not there is left out with its ` · `, and a cost with an unpriced model reads `$19.54+`.
 */
export function usageLine(value: Summary | null, clock: Clock ): UsageLine | null {
  if (value === null) return null;
  const cost = value.cost === null ? null
    : `today ${fmtCost(value.cost.dollars)}${value.cost.complete ? "" : "+"}`;
  const tail = cost === null ? [] : [{ text: ` · ${cost}` }];
  const limits = value.limits;
  const today = clock.day(value.now);
  const word = (iso: string): string => rowWhen(seconds(iso) as number, today, clock);
  const read = (plan: SummaryLimits): string =>
    `read ${whenWord((seconds(plan.seen_at) ?? seconds(plan.observed_at)) as number, today, clock)}`;
  const full = (window: SummaryWindow): number => seconds(window.full_at) as number;
  const filling = value.plans
    .flatMap((plan) => plan.windows.filter((window) => window.full_at !== null).map((window) => ({ plan, window })))
    .sort((a, b) => full(a.window) - full(b.window));
  if (filling.length) {
    const [lead, ...rest] = filling;
    return {
      parts: [{ text: `${windowName(lead.plan.harness, lead.window.window)} limit fills ${word(lead.window.full_at as string)}`,
                heavy: true },
              { text: `, resets ${word(lead.window.resets_at)}` },
              ...rest.map(({ plan, window }) => ({
                text: `, ${plan.harness === lead.plan.harness ? WINDOWS[window.window] : windowName(plan.harness, window.window)}`
                  + ` fills ${word(window.full_at as string)}` })),
              ...tail],
      time: read(lead.plan), needs: RUNS_OUT,
      items: filling.map(({ plan, window }) => ({
        key: `${plan.harness}/${window.window}`, title: windowName(plan.harness, window.window),
        words: `limit fills ${word(window.full_at as string)}`, harness: plan.harness,
        detail: `resets ${word(window.resets_at)}`,
      })),
      figures: usageFigures(value),
    };
  }
  if (limits === null) return cost === null ? null : { parts: [{ text: cost }] };
  const name = harnessName(limits.harness);
  const clauses = limits.windows.map((window) => window.window === "5h"
    ? `5-hour ${percentWords(window.used_percent)}, resets ${word(window.resets_at)}`
    : `${WINDOWS[window.window]} ${percentWords(window.used_percent)}`);
  return {
    parts: [{ text: `${name} ${clauses[0]}` }, ...clauses.slice(1).map((text) => ({ text: ` · ${text}` })), ...tail],
    time: read(limits), figures: usageFigures(value),
  };
}
