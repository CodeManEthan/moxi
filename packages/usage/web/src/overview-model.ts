// Overview as the view places it, worked out with no DOM. Its head: the leading window's
// percent left and its line of times, its burn-up curve with the pace fan, the pace
// sentence for the chosen basis, a line for each other plan window, and the cost of this
// window so far against the windows before it. Under it: what needs a look, what the rest
// of the window buys, and the history (the daily chart over the last 30 days with each
// reset marked, the window's dearest sessions; the calendar of the last windows is
// calendar-model.ts's). Every piece is the words or the geometry the page shows, or null
// when no read carries its fact: the view places what it is given and decides nothing.

import type { ChartBar, DrawnBar } from "./chart-model.ts";
import { MODEL_MARKS, OTHER_KEY } from "./chart-model.ts";
import { countWords, sumRows } from "./cost-model.ts";
import { atWords, dayPart, seconds, spanShort, weekday, whenWord } from "./days.ts";
import type { Clock } from "./days.ts";
import type {
  AgentRow, DayRow, ModelRow, Pace, Periods, PeriodSums, PerPercent, PointRate, ProjectRow, Readings, Report,
  SessionMark, SessionRow, Window,
} from "./feed.ts";
import { SPLIT_OFF, tilde } from "./filter-model.ts";
import { leftOf, recentWords, windowWord } from "./frame-model.ts";
import type { SessionKey } from "./address-model.ts";
import { resumeOf } from "./cache-model.ts";
import type { CacheState } from "./cache-model.ts";
import { earlyWords, harnessName, percentWords } from "./limits-model.ts";
import { priceable } from "./price-form-model.ts";
import { LAST_MARK, markName, pastLast } from "./marks-model.ts";
import { fmtCost, fmtTokens } from "./views.ts";

const HOUR = 3600;
const DAY = 86_400;

const capital = (text: string): string => text.charAt(0).toUpperCase() + text.slice(1);

/** The words of the link that opens a figure's working. */
export const HOW_WORKED = "how this is worked out";

// --- the bases --------------------------------------------------------------------------

/** A pace's basis: the recent fit, the last 24 hours, the whole window. */
export type Basis = "recent" | "day" | "window";
export const BASES: readonly Basis[] = ["recent", "day", "window"];
/** The basis Overview opens on. */
export const DEFAULT_BASIS: Basis = "day";

/** A basis as the switch names it: `Last hour` (`Last 45 minutes` when the recent fit
 * runs over another span), `Last 24 hours`, `Whole window`. */
export function basisLabel(basis: Basis, recentMinutes: number): string {
  if (basis === "recent") return recentMinutes === 60 ? "Last hour" : `Last ${recentMinutes} minutes`;
  return basis === "day" ? "Last 24 hours" : "Whole window";
}

/** A basis inside a sentence: `the last hour's pace`, `the last 24 hours' pace`, `this
 * window's average pace`. */
export function basisWords(basis: Basis, recentMinutes: number): string {
  if (basis === "recent") return `${recentWords(recentMinutes)} pace`;
  return basis === "day" ? "the last 24 hours' pace" : "this window's average pace";
}

/** One basis's pace from a readings answer, or null when it holds none. */
export function paceOf(readings: Readings, basis: Basis): Pace | null {
  return readings.paces.find((pace) => pace.basis === basis) ?? null;
}

/** The bases the switch offers. The day basis is offered only when a reading a day older
 * than the newest stands at its start: with none, it starts where the window opened and
 * says what the whole window says. */
export function basesOffered(readings: Readings | null): Basis[] {
  if (readings === null) return [];
  const day = paceOf(readings, "day");
  const dayOwn = day !== null && day.since !== null && day.since !== readings.opened;
  return BASES.filter((basis) => paceOf(readings, basis) !== null && (basis !== "day" || dayOwn));
}

/** The basis drawn: the one picked when it is offered, else the first of the default and
 * the whole window that is, else the first offered. */
export function basisShown(picked: Basis, offered: Basis[]): Basis | null {
  for (const basis of [picked, DEFAULT_BASIS, "window" as Basis]) if (offered.includes(basis)) return basis;
  return offered[0] ?? null;
}

// --- the head ---------------------------------------------------------------------------

/** The leading window's head: `38% left` `of Claude's week`, and its line of times. */
export interface Head {
  /** `<harness>/<limit_id>/<minutes>`, the key its opened working is drawn under. */
  key: string;
  left: string;
  of: string;
  /** `Resets today at 11:00 PM, in 16 h 51 m. Fills at 6:20 PM at the last hour's pace.
   * Read today 6:06 AM from planner.` In a period that began with a reset ahead of
   * schedule, `Reset early Fri 10:01 PM from 88% used, ahead of Tue 12:52 AM.` comes
   * before the last. */
  sub: string;
}

export interface HeadFacts {
  lead: Window;
  /** The minutes the recent pace is fitted over; null until the readings answer. */
  recentMinutes: number | null;
  /** The name of the session the newest reading came from; null when no read names it. */
  reader: string | null;
  now: number;
  today: string | null;
}

export function headModel(facts: HeadFacts, clock: Clock ): Head {
  const { lead, now, today } = facts;
  const used = lead.used_percent ?? 0;
  const resets = seconds(lead.resets_at);
  const full = seconds(lead.full_at);
  const observed = seconds(lead.seen_at) ?? seconds(lead.observed_at);
  const parts: string[] = [];
  if (resets !== null) {
    parts.push(`Resets ${dayPart(resets, today, clock) ?? "today"} at ${clock.clock(resets)}, in ${spanShort(resets - now)}.`);
  }
  if (full !== null && (resets === null || full < resets)) {
    const pace = facts.recentMinutes === null ? "" : ` at ${recentWords(facts.recentMinutes)} pace`;
    parts.push(`Fills ${atWords(full, today, clock)}${pace}.`);
  }
  const early = earlyWords(lead, today, clock);
  if (early !== null) parts.push(`${capital(early)}.`);
  if (observed !== null) {
    parts.push(`Read ${whenWord(observed, today, clock, true)}${facts.reader === null ? "" : ` from ${facts.reader}`}.`);
  }
  return {
    key: `${lead.harness}/${lead.limit_id}/${lead.window_minutes ?? ""}`,
    left: `${percentWords(leftOf(used))} left`,
    of: `of ${harnessName(lead.harness)}'s ${windowWord(lead)}`,
    sub: parts.join(" "),
  };
}

// --- the curve and the fan --------------------------------------------------------------

/** The curve's sizes, in px: its height, and the room left of the plot for the percents,
 * right of it for where each pace ends, above it and under it for the day names. */
export const CURVE_SIZE = { height: 204, left: 34, right: 60, top: 18, bottom: 24, minWidth: 280 };

/** A point of the curve, in px. */
export interface Point {
  x: number;
  y: number;
}

/** One pace's line of the fan, from where it starts to where it ends. */
export interface FanLine {
  basis: Basis;
  from: Point;
  to: Point;
  /** The basis drawn: its line in the text colour and heavier. */
  chosen: boolean;
  /** Where it ends in words, beside its end: `74%`, or `full 6:20 PM` over the 100% line.
   * Null where another pace ends at the same words, which names that end once. */
  end: { x: number; y: number; text: string; anchor: "start" | "middle" | "end" } | null;
  /** A dot where it reaches 100% before the reset. */
  fills: boolean;
}

export interface CurveDraw {
  width: number;
  height: number;
  aria: string;
  /** The percents up the left: 0 to 100 by 25. */
  grid: { y: number; label: string }[];
  /** A name for each day (each hour in a window shorter than a day), under the plot,
   * with a tick where each starts. */
  ticks: { x: number; label: string | null; labelX: number; tick: boolean }[];
  /** The line from 0 at the window's start to 100 at its reset, and where its words
   * `even pace` go (their right end), null where every place for them touches other words. */
  even: { from: Point; to: Point; label: Point | null } | null;
  /** The readings: solid runs, and dotted lines across the gaps between them (and from
   * 0 at the start to the first reading). */
  runs: Point[][];
  gaps: [Point, Point][];
  /** The first long gap's words: `no readings Sat to Wed`. */
  gapLabel: { x: number; y: number; text: string } | null;
  /** The newest reading: its dot, and `62% used now` with its right end at `label`. */
  newest: { x: number; y: number; text: string; label: Point };
  /** The line under the plot at the reset. */
  reset: { x: number; top: number; bottom: number };
  fan: FanLine[];
  /** What the chosen pace leaves unused: the area over its line to 100%; null when it
   * fills or cannot be said. */
  unused: Point[] | null;
}

/** A gap between readings longer than this share of the window is drawn dotted and named. */
export const GAP_SHARE = 1 / 14;

/** The places on the even line its words may take, as shares of the window, in the order
 * tried; the first whose words touch no other words is taken. */
export const EVEN_AT = [0.42, 0.7, 0.2];
/** The even line's words. */
export const EVEN_WORDS = "even pace";
/** The curve's words are 11 px; a character is taken as this wide, in px, which is wider
 * than most, so two sets of words kept apart by it never touch. */
const CHAR_PX = 7;
/** A line of the curve's words, and how far under its place over the 100% line a fill
 * end's first place under the line is. */
const LINE_PX = 14;
const FILL_UNDER = 21;
/** The room between a fill end's words and the reset line, in px. */
const RESET_GAP = 4;

/** The box words take, from where they are anchored: their right end (`end`), their
 * middle, or their left end (`start`), at their baseline. */
interface Box { left: number; right: number; top: number; bottom: number; }

function wordsBox(text: string, at: Point, anchor: "start" | "middle" | "end"): Box {
  const wide = text.length * CHAR_PX;
  const left = anchor === "end" ? at.x - wide : anchor === "middle" ? at.x - wide / 2 : at.x;
  return { left, right: left + wide, top: at.y - 11, bottom: at.y + 3 };
}

function touches(a: Box, b: Box): boolean {
  return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
}

/** A fill time's words, over the end of its line; one that would pass the reset line at
 * `right` ends left of it. */
function fillEnd(text: string, to: Point, right: number): FanLine["end"] {
  const past = wordsBox(text, to, "middle").right > right - RESET_GAP;
  return { x: past ? right - RESET_GAP : to.x, y: to.y - 6, text, anchor: past ? "end" : "middle" };
}

/** Where a pace's line starts: at the newest reading for a pace run from it, else at its
 * own line's value now. */
function paceStart(pace: Pace, readings: Readings, now: number, resets: number, at: number): { t: number; p: number } | null {
  if (pace.per_hour === null) return null;
  if (pace.from !== "now") return { t: at, p: readings.used_percent };
  const full = seconds(pace.full_at);
  const p = full !== null ? 100 - pace.per_hour * (full - now) / HOUR
    : pace.at_reset === null ? null : pace.at_reset - pace.per_hour * (resets - now) / HOUR;
  return p === null ? null : { t: now, p: Math.min(100, Math.max(0, p)) };
}

/** The curve of the leading window's period at `width` px, its fan from `readings`' paces
 * with `chosen` the basis drawn. Null when the window's start and length are unknown. */
export function curveDraw(readings: Readings, chosen: Basis | null, width: number, today: string | null,
                          clock: Clock ): CurveDraw | null {
  const size = CURVE_SIZE;
  const resets = seconds(readings.resets_at) ?? NaN;
  const length = readings.window_minutes * 60;
  const opened = seconds(readings.opened) ?? (Number.isFinite(resets) ? resets - length : NaN);
  const at = seconds(readings.at);
  if (!Number.isFinite(resets) || !Number.isFinite(opened) || resets <= opened || at === null) return null;
  const w = Math.max(size.minWidth, width);
  const plotRight = w - size.right;
  const bottom = size.height - size.bottom;
  const x = (t: number): number => Math.round((size.left + (Math.min(resets, Math.max(opened, t)) - opened)
    / (resets - opened) * (plotRight - size.left)) * 10) / 10;
  const y = (p: number): number => Math.round((size.top + (1 - Math.min(100, Math.max(0, p)) / 100)
    * (bottom - size.top)) * 10) / 10;
  const point = (t: number, p: number): Point => ({ x: x(t), y: y(p) });

  const grid = [0, 25, 50, 75, 100].map((p) => ({ y: y(p), label: `${p}%` }));
  const step = length >= DAY ? DAY : HOUR;
  const ticks: CurveDraw["ticks"] = [];
  for (let t = opened; t < resets - step / 4; t += step) {
    const mid = Math.min(resets, t + step / 2);
    const label = step === DAY ? weekday(clock.day(mid), clock) : clock.clock(t);
    ticks.push({ x: x(t), labelX: step === DAY ? x(mid) : x(t), label, tick: t > opened });
  }

  const held = readings.readings.map((one) => ({ t: seconds(one.at), p: one.used_percent }))
    .filter((one): one is { t: number; p: number } => one.t !== null && one.p !== null)
    .sort((a, b) => a.t - b.t);
  const runs: Point[][] = [];
  const gaps: [Point, Point][] = [];
  let gapLabel: CurveDraw["gapLabel"] = null;
  const gapLength = length * GAP_SHARE;
  const named = (t: number): string => (step === DAY ? weekday(clock.day(t), clock) : clock.clock(t));
  if (held.length) {
    gaps.push([point(opened, 0), point(held[0].t, held[0].p)]);
    let run: Point[] = [point(held[0].t, held[0].p)];
    for (let i = 1; i < held.length; i += 1) {
      const before = held[i - 1];
      const one = held[i];
      if (one.t - before.t > gapLength) {
        runs.push(run);
        gaps.push([point(before.t, before.p), point(one.t, one.p)]);
        if (gapLabel === null) {
          const mx = (x(before.t) + x(one.t)) / 2;
          const my = (y(before.p) + y(one.p)) / 2;
          gapLabel = { x: Math.round(mx), y: Math.round(my + 16), text: `no readings ${named(before.t)} to ${named(one.t)}` };
        }
        run = [];
      }
      run.push(point(one.t, one.p));
    }
    runs.push(run);
  }
  const usedNow = Math.floor(readings.used_percent);
  const fresh = readings.now - at <= readings.recent_minutes * 60;
  const dot = point(at, readings.used_percent);
  const newest = { ...dot, text: `${percentWords(usedNow)} used ${fresh ? "now" : whenWord(at, today, clock)}`,
                   label: { x: dot.x - 8, y: dot.y - 10 } };

  const fan: FanLine[] = [];
  let unused: Point[] | null = null;
  for (const basis of BASES) {
    const pace = paceOf(readings, basis);
    if (pace === null) continue;
    const start = paceStart(pace, readings, readings.now, resets, at);
    if (start === null) continue;
    const full = seconds(pace.full_at);
    const fills = full !== null && full < resets;
    const endT = fills ? full : resets;
    const endP = fills ? 100 : pace.at_reset ?? start.p;
    const to = point(endT, endP);
    const end: FanLine["end"] = fills
      ? fillEnd(`full ${clock.clock(full)}`, to, plotRight)
      : { x: plotRight + 6, y: to.y + 4, text: `${Math.round(endP)}%`, anchor: "start" };
    fan.push({ basis, from: point(start.t, start.p), to, chosen: basis === chosen, end, fills });
    if (basis === chosen && !fills && endP < 100) {
      unused = [point(start.t, 100), point(resets, 100), to, point(start.t, start.p)];
    }
  }
  // Paces that end at the same words are named once there, by the chosen one if it is
  // one of them, else by the first.
  const worded = new Set<string>();
  for (const line of [...fan].sort((a, b) => Number(b.chosen) - Number(a.chosen))) {
    if (line.end === null) continue;
    if (worded.has(line.end.text)) line.end = null;
    else worded.add(line.end.text);
  }
  // Fill ends at the 100% line that would touch are moved apart: from the earliest, each
  // takes the first of its places, over the line and then under it a line at a time, that
  // touches no fill end placed before it.
  const placed: Box[] = [];
  const filling = fan.flatMap((line) => (line.fills && line.end !== null ? [{ line, end: line.end }] : []))
    .sort((a, b) => a.end.x - b.end.x);
  for (const { line, end } of filling) {
    const places = [end.y, ...filling.map((_, k) => end.y + FILL_UNDER + LINE_PX * k)];
    const y = places.find((one) => !placed.some((box) => touches(wordsBox(end.text, { x: end.x, y: one }, end.anchor), box)))
      ?? places[places.length - 1];
    line.end = { ...end, y };
    placed.push(wordsBox(end.text, line.end, end.anchor));
  }
  // Ends beside the reset that would touch are moved apart, the lower one down.
  const beside = fan.flatMap((line) => (line.fills || line.end === null ? [] : [{ line, end: line.end }]))
    .sort((a, b) => a.end.y - b.end.y);
  for (let i = 1; i < beside.length; i += 1) {
    const above = beside[i - 1].end.y;
    if (beside[i].end.y - above < 11) beside[i].end = beside[i].line.end = { ...beside[i].end, y: above + 11 };
  }
  // The even line's words take the first of their places that touches no other words.
  const taken = [wordsBox(newest.text, newest.label, "end"),
                 ...(gapLabel === null ? [] : [wordsBox(gapLabel.text, gapLabel, "middle")]),
                 ...fan.flatMap((line) => (line.end === null ? [] : [wordsBox(line.end.text, line.end, line.end.anchor)]))];
  const evenLabel = EVEN_AT.map((share): Point => {
    const on = point(opened + share * (resets - opened), share * 100);
    return { x: on.x - 4, y: on.y - 8 };
  }).find((label) => !taken.some((box) => touches(wordsBox(EVEN_WORDS, label, "end"), box))) ?? null;
  const even = { from: point(opened, 0), to: point(resets, 100), label: evenLabel };
  return {
    width: w, height: size.height,
    aria: `This window's readings from 0 to ${percentWords(usedNow)} used, the even pace and where each pace ends`,
    grid, ticks, even, runs, gaps, gapLabel, newest,
    reset: { x: x(resets), top: y(100), bottom: y(0) }, fan, unused,
  };
}

// --- the pace sentence ------------------------------------------------------------------

/** What the chosen pace says, beside the curve. */
export interface PaceWords {
  /** `At the last 24 hours' pace you end near 74%. 26% would go unused.`, or where it
   * fills, `At the last hour's pace it fills at 6:20 PM, 4 h 40 m before the reset.` */
  say: string;
  /** The pace fills the window before it resets: the sentence reads heavier. */
  fills: boolean;
  /** `To use it all by 11:00 PM: 2.3% an hour, 3.0× this pace.`; null when the rate
   * needed is not known. */
  need: string | null;
  /** `The last hour alone would fill it at 6:20 PM.`, with `Show that pace`, while
   * another basis is drawn and the recent pace fills before the reset. */
  recent: { text: string; act: string } | null;
}

export const SHOW_PACE = "Show that pace";

const rate = (perHour: number): string => `${perHour.toFixed(1)}%`;

export function paceWords(readings: Readings, basis: Basis, today: string | null, clock: Clock ): PaceWords | null {
  const pace = paceOf(readings, basis);
  if (pace === null) return null;
  const minutes = readings.recent_minutes;
  const words = basisWords(basis, minutes);
  const resets = seconds(readings.resets_at);
  if (resets === null) return null;
  const by = whenWord(resets, today, clock);
  const recentPace = paceOf(readings, "recent");
  const recentFull = seconds(recentPace?.full_at ?? null);
  const recent = basis !== "recent" && recentFull !== null && recentFull < resets
    ? { text: `${capital(recentWords(minutes).replace(/'s?$/, ""))} alone would fill it ${atWords(recentFull, today, clock)}.`,
        act: SHOW_PACE }
    : null;
  if (pace.per_hour === null) {
    return { say: `${capital(words)} can't be worked out: ${pace.reason ?? "the readings don't say"}.`, fills: false,
             need: null, recent };
  }
  const full = seconds(pace.full_at);
  const needed = readings.needed_per_hour;
  if (full !== null && full < resets) {
    return {
      say: `At ${words} it fills ${atWords(full, today, clock)}, ${spanShort(resets - full)} before the reset.`,
      fills: true, need: needed === null ? null : `To last until ${by}, slow to ${rate(needed)} an hour.`, recent,
    };
  }
  const end = Math.round(pace.at_reset ?? readings.used_percent);
  const left = 100 - end;
  const say = `At ${words} you end near ${end}%.${left > 0 ? ` ${left}% would go unused.` : ""}`;
  let need: string | null = null;
  if (needed !== null && left > 0) {
    const times = pace.per_hour > 0 ? needed / pace.per_hour : null;
    need = `To use it all by ${by}: ${rate(needed)} an hour${times !== null && times > 1.05 ? `, ${times.toFixed(1)}× this pace` : ""}.`;
  }
  return { say, fills: false, need, recent };
}

// --- the other windows ------------------------------------------------------------------

/** A plan window other than the leading one, as a line under the head. */
export interface OtherLine {
  key: string;
  /** The harness's name, `Codex`, over each window's tile. */
  name: string;
  /** A fresh window: `42% left`; null on a window whose period has ended. */
  left: string | null;
  /** `of the week`, `of the weekly Opus`. */
  of: string;
  /** `resets 10:50 PM, fills at 9:10 PM`, then the period's reset ahead of schedule
   * (`earlyWords`) when it had one, or for an ended period `reset 9:00 PM`. */
  when: string | null;
  /** `flat since Sat`: the percent has not moved for longer than the recent pace runs. */
  flat: string | null;
  /** The bar: the used percent, how much of the window's time has gone, and whether it
   * fills before it resets. Null on an ended period. */
  meter: { value: number; tick: number | null; warn: boolean; label: string } | null;
  /** The window's address, for its working; null for one that does not open. */
  opens: { harness: string; limit: string; minutes: number } | null;
}

/** The rows the head's lines are drawn from: the other main windows first, in the order
 * `leading` gives them, then every other window the limits answer draws (a per-model cap,
 * a period that has ended), in the answer's order. */
export function otherRows(rows: Window[], lead: Window, others: Window[]): Window[] {
  const shown = (row: Window): boolean => row.state === "reset" || (row.state === "fresh" && row.used_percent !== null);
  const rest = rows.filter((row) => row !== lead && !others.includes(row) && shown(row));
  return [...others, ...rest];
}

export function otherLines(rows: Window[], readings: Map<string, Readings | null>, now: number, today: string | null,
                           clock: Clock ): OtherLine[] {
  return rows.map((row) => {
    const key = `${row.harness}/${row.limit_id}/${row.window_minutes ?? ""}`;
    const name = harnessName(row.harness);
    const of = `of the ${windowWord(row)}`;
    const resets = seconds(row.resets_at);
    if (row.state !== "fresh" || row.used_percent === null) {
      return { key, name, left: null, of, when: resets === null ? "reset" : `reset ${whenWord(resets, today, clock)}`,
               flat: null, meter: null, opens: null };
    }
    const full = seconds(row.full_at);
    const early = full !== null && (resets === null || full < resets);
    const when = [resets === null ? null : `resets ${whenWord(resets, today, clock)}`,
                  early ? `fills ${atWords(full, today, clock)}` : null,
                  earlyWords(row, today, clock)].filter((part) => part !== null).join(", ");
    const read = readings.get(key) ?? null;
    const level = seconds(read?.level_since ?? null);
    const at = seconds(read?.at ?? null);
    const flat = read === null || level === null || at === null || at - level < read.recent_minutes * 60 ? null
      : `flat since ${dayPart(level, today, clock) ?? clock.clock(level)}`;
    const opened = seconds(row.opened);
    const used = Math.floor(Math.min(100, Math.max(0, row.used_percent)));
    const tick = opened !== null && resets !== null && resets > opened
      ? Math.floor(Math.min(100, Math.max(0, 100 * (now - opened) / (resets - opened)))) : null;
    const left = `${percentWords(leftOf(row.used_percent))} left`;
    return {
      key, name, left, of, when: when === "" ? null : when, flat,
      meter: { value: used, tick, warn: early, label: `${harnessName(row.harness)} ${left} ${of}` },
      opens: row.window_minutes === null ? null : { harness: row.harness, limit: row.limit_id, minutes: row.window_minutes },
    };
  });
}

/** The path of a window's readings. */
export function readingsPath(row: Pick<Window, "harness" | "limit_id" | "window_minutes">): string | null {
  if (row.window_minutes === null) return null;
  return `api/readings?${new URLSearchParams({ harness: row.harness, limit_id: row.limit_id,
                                                minutes: String(row.window_minutes) }).toString()}`;
}

// --- the cost of this window ------------------------------------------------------------

/** The cost of this window so far, under its caption, against the window before at the
 * same point. */
export interface CostFigure {
  /** `This window so far, Claude`. */
  caption: string;
  /** `$4,178`, `at least $4,178`. */
  figure: string;
  /** Why the figure is not whole; null when it is. */
  why: string | null;
  /** `▲ 54% on last window at this point`; null with no earlier window to compare. */
  trend: { up: boolean; words: string; title: string } | null;
  /** The cost of each window to the same point, oldest first, for the spark. */
  spark: { values: string; label: string; title: string | null } | null;
}

export const NOT_WHOLE_COST = "some tokens have no price, so the cost is at least this";

const sumsOf = (sums: PeriodSums[] | null, harness: string): PeriodSums | null =>
  sums === null ? null : sums.find((one) => one.harness === harness) ?? { harness, cost: 0, output: 0, requests: 0, complete: true };

export function costFigure(periods: Periods | null): CostFigure | null {
  if (periods === null || periods.reason !== null) return null;
  const harness = periods.harness;
  const open = periods.periods.find((period) => period.open) ?? null;
  const now = open === null ? null : sumsOf(open.by_harness, harness);
  if (now === null) return null;
  const figure = `${now.complete || now.cost === null ? "" : "at least "}${fmtCost(now.cost)}`;
  const before = periods.periods.find((period) => !period.open) ?? null;
  const then = before === null ? null : sumsOf(before.to_elapsed, harness);
  let trend: CostFigure["trend"] = null;
  if (then !== null && then.cost !== null && then.cost > 0 && now.cost !== null) {
    const change = (now.cost - then.cost) / then.cost * 100;
    const title = `The last window to the same point: ${then.complete ? "" : "at least "}${fmtCost(then.cost)}`;
    trend = Math.abs(change) < 0.5 ? { up: false, words: "level with last window at this point", title }
      : { up: change > 0, words: `${change > 0 ? "▲" : "▼"} ${Math.round(Math.abs(change))}% on last window at this point`, title };
  }
  const oldestFirst = [...periods.periods].reverse();
  const values = oldestFirst.map((period) => {
    const sums = sumsOf(period.open ? period.by_harness : period.to_elapsed, harness);
    return sums === null || sums.cost === null ? "-" : String(Math.round(sums.cost * 100) / 100);
  });
  const spark = values.filter((value) => value !== "-").length < 2 ? null : {
    values: values.join(" "),
    label: `${harnessName(harness)}'s cost by window to this point, the last ${values.length}`,
    title: periods.projected ? "The older windows' bounds are worked back from this one's, not read." : null,
  };
  return { caption: `This window so far, ${harnessName(harness)}`, figure, why: now.complete ? null : NOT_WHOLE_COST,
           trend, spark };
}

// --- needs a look -----------------------------------------------------------------------

/** A row that needs a look: its heavy start and the rest of its sentence, and the two
 * sessions `Compare them` opens side by side where it has the act. */
export interface Look {
  key: string;
  lead: string;
  rest: string;
  compare?: [SessionKey, SessionKey] | null;
}

/** One running session past its 2× mark, as the needs-a-look row words it: its name, and
 * with cache installed whether cache says it is cold and what a resume would pay (usage's
 * figure, null with no price). */
export interface PastSession {
  key: SessionKey;
  name: string;
  /** Null without cache's word on it. */
  cold: boolean | null;
  resume: number | null;
  /** Its context over its 2× mark: 1.4 is 40% past it. */
  over: number;
}

export const COMPARE_THEM = "Compare them";

/** A running session as the needs-a-look row takes it, from its `/api/session` read:
 * null unless its context is at or over its 2× mark. `cache` is cache's word on it, null
 * without cache or with no word; the resume cost is kept only where cache says cold. */
export function pastSession(key: SessionKey, name: string, report: Report<AgentRow> | null,
                            cache: CacheState | null): PastSession | null {
  const context = report?.context ?? null;
  const marks = report?.marks ?? [];
  if (report === null || context === null || !pastLast(marks, context.tokens)) return null;
  const last = marks.find((mark) => mark.mark === LAST_MARK) as SessionMark;
  const cold = cache === null ? null : cache.cold;
  return { key: { ...key }, name, cold, resume: cold === true ? resumeOf(context)?.dollars ?? null : null,
           over: context.tokens / last.tokens };
}

/** `a`, `a and b`, `a, b and c`. */
function listWords(items: readonly string[]): string {
  return items.length <= 1 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

/**
 * The row for the running sessions past their 2× mark, first among the rows since it asks
 * for an act: their names, heavy, the furthest past first, then `is running past its 2× restart mark` and, where
 * cache says one is cold, that it went cold and what resuming it costs, naming the cold
 * sessions that have no price when some have one. With exactly two,
 * `Compare them` opens them side by side. Null with none.
 */
export function pastLook(given: readonly PastSession[]): Look | null {
  if (given.length === 0) return null;
  const sessions = [...given].sort((a, b) => b.over - a.over);
  const one = sessions.length === 1;
  const mark = `${markName(LAST_MARK)} restart mark`;
  let rest = one ? ` is running past its ${mark}` : ` are running past their ${mark}`;
  const cold = sessions.filter((session) => session.cold === true);
  const priced = cold.filter((session) => session.resume !== null);
  const unpriced = cold.filter((session) => session.resume === null);
  const costs = listWords(priced.map((session) => fmtCost(session.resume as number)));
  // One session's figure never stands for the others': with some unpriced, the sentence
  // names whose cost it is and which have none.
  const resume = priced.length === 0 ? ""
    : unpriced.length === 0 ? ` Resuming ${cold.length === 1 ? "it" : "them"} costs ${costs}.`
    : ` Resuming ${listWords(priced.map((session) => session.name))} costs ${costs}; `
      + `${listWords(unpriced.map((session) => session.name))} ${unpriced.length === 1 ? "has" : "have"} no price.`;
  if (cold.length === 0) rest += ".";
  else if (cold.length === sessions.length) rest += ` and went cold.${resume}`;
  else rest += `; ${listWords(cold.map((session) => session.name))} went cold.${resume}`;
  return {
    key: "past", lead: listWords(sessions.map((session) => session.name)), rest,
    compare: sessions.length === 2 ? [{ ...sessions[0].key }, { ...sessions[1].key }] : null,
  };
}

/** One model with tokens and no price, as the unpriced notice lists it. */
export interface UnpricedModel {
  model: string;
  /** `1.20M tokens`; null when the answer gives no count of them. */
  tokens: string | null;
  /** The model `Price it` opens the price form for; null for the one of requests that
   * named none, which can't be priced. */
  price: string | null;
}

/** The models of the last 30 days with tokens and no price, told once: the notice's
 * summary and cause, and each model with its `Price it`. */
export interface UnpricedNotice {
  /** `acme-large-1 has no price`, or `3 models have no price`. */
  summary: string;
  /** What those tokens do to the totals, said once. */
  cause: string;
  models: UnpricedModel[];
}

/** One notice for the models of the last 30 days that have tokens and no price; null with
 * none or no answer. With one model the cause counts its tokens; with several it says
 * once what theirs do, and each model's line counts its own. */
export function unpricedNotice(models: Report<ModelRow> | null): UnpricedNotice | null {
  if (models === null || models.unpriced_models.length === 0) return null;
  const listed = models.unpriced_models.map((model): UnpricedModel => {
    const row = models.rows.find((one) => one.model === model);
    const tokens = row === undefined || row.unpriced_tokens <= 0 ? null : `${fmtTokens(row.unpriced_tokens)} tokens`;
    return { model, tokens, price: priceable(model) ? model : null };
  });
  const totals = `in the last 30 days count as $0, so 30-day totals read "at least".`;
  if (listed.length === 1) {
    const [one] = listed;
    return { summary: `${one.model} has no price`, cause: `${one.tokens ?? "Its tokens"} ${totals}`, models: listed };
  }
  return { summary: `${listed.length} models have no price`, cause: `Their tokens ${totals}`, models: listed };
}

// --- what the rest buys -----------------------------------------------------------------

/** What the rest of the window buys, at this window's rate and at its climbs'. */
export interface Buys {
  /** `38% left buys about` */
  lead: string;
  /** ` 31.0M output, about $2,560 at API prices, at this window's rate; $840 to $5,430 at
   * the rates its climbs ran at.` */
  rest: string;
  /** The working, opened under it: the window's sums, then each climb. */
  working: string[];
  /** What the figures measure, as the answer says it. */
  note: string;
}


const dollars = (rate: PointRate): string | null =>
  rate.cost === null ? null : `${rate.complete ? "" : "at least "}${fmtCost(rate.cost)}`;

export const ONE_CLIMB = "from one climb this window";

/** The block, or null with no typical figure (a window at 0%, or not known to have
 * opened) or no climb: the one rate is drawn with the range its climbs ran at, and with
 * one climb, which has no range, says it stands on one. */
export function buysModel(answer: PerPercent | null, today: string | null, clock: Clock ): Buys | null {
  if (answer === null || answer.climb_count < 1) return null;
  const { typical, low, high } = answer.buys;
  if (typical.output === null) return null;
  const at = dollars(typical);
  let range = `, ${ONE_CLIMB}`;
  if (answer.climb_count >= 2 && low.output !== null && high.output !== null) {
    const costs = [low, high].filter((rate) => rate.cost !== null).sort((a, b) => (a.cost as number) - (b.cost as number));
    range = costs.length === 2 ? `; ${dollars(costs[0])} to ${dollars(costs[1])} at the rates its climbs ran at`
      : `; ${fmtTokens(Math.min(low.output, high.output))} to ${fmtTokens(Math.max(low.output, high.output))} output at the rates its climbs ran at`;
  } else if (answer.climb_count >= 2) return null;
  // A figure holding unpriced tokens is already a bound, `at least $0.41`, so it takes no `about`.
  const cost = at === null ? "" : `, ${typical.complete ? "about " : ""}${at} at API prices`;
  const rest = ` ${fmtTokens(typical.output)} output${cost}, at this window's rate${range}.`;
  const working: string[] = [];
  const spent = answer.spent;
  if (spent !== null && answer.typical.output !== null) {
    const perPoint = dollars(answer.typical);
    working.push(`This window so far: ${fmtTokens(spent.output)} output${spent.cost === null ? "" : ` and ${dollars(spent)}`} `
      + `over ${countWords(Math.round(answer.used_percent), "point")}: ${fmtTokens(answer.typical.output)} output`
      + `${perPoint === null ? "" : ` and ${perPoint}`} a point.`);
  }
  for (const climb of answer.climbs) {
    const from = seconds(climb.from);
    const to = seconds(climb.to);
    if (from === null || to === null) continue;
    const cost = climb.cost === null ? "" : `, ${climb.complete ? "" : "at least "}${fmtCost(climb.cost)}`;
    working.push(`${capital(whenWord(from, today, clock, true))} to ${whenWord(to, today, clock, true)}: `
      + `${countWords(Math.round(climb.points), "point")}, ${fmtTokens(climb.output)} output${cost}`);
  }
  return { lead: `${percentWords(leftOf(answer.used_percent))} left buys about`, rest, working, note: answer.note };
}

/** The path of what a point of a window cost. */
export function perPercentPath(row: Pick<Window, "harness" | "limit_id" | "window_minutes">): string | null {
  const path = readingsPath(row);
  return path === null ? null : path.replace("api/readings", "api/per-percent");
}

// --- the history ------------------------------------------------------------------------

/** How many sessions the dearest list shows. */
export const WINDOW_DEAREST = 3;
export const EACH_DAY = "Each day, last 30";
export const DEAREST_SESSION = "Dearest session";
export const DEAREST_WINDOW = "Dearest this window";
export const ALL_SESSIONS = "All sessions";
export const RESETS_DASHED = "Dashed: where a window reset";
export const NOT_WHOLE_MARK = "+? not whole";
/** The projects (or folders) the chart by project draws each in a part of its own; the
 * rest are one part, `Other`, as the chart by model draws its models. */
export const PROJECT_MARKS = MODEL_MARKS;

export const NEEDS_LOOK = "Needs a look";
export const BUYS_LABEL = "What the rest buys";
export const CHART_SHOWS = "Chart shows";
export const SPLIT_BY = "Split";

/** What the daily chart's bars by cost are stacked by. */
export type HistorySplit = "class" | "model" | "project";

/** The history's two switches: Cost or Tokens, and what the bars by cost are stacked
 * by, the second off under Tokens (which always splits by class), with why. */
export function historySwitches(measure: "cost" | "tokens", split: HistorySplit, folders: boolean) {
  return {
    measures: [{ key: "cost", label: "Cost" }, { key: "tokens", label: "Tokens" }],
    measure,
    splits: (["class", "model", "project"] as const).map((key) => ({
      key, label: key === "class" ? "By kind" : key === "model" ? "By model" : folders ? "By folder" : "By project" })),
    split,
    off: measure === "tokens" ? SPLIT_OFF : null,
  };
}

/** The chart's key under it: what the dashes and the `+?` mean, each only where the chart
 * draws one: a window that opened on one of its days, a bar that is not whole. */
export function chartKey(periods: Periods | null, bars: Pick<ChartBar, "period" | "whole" | "empty">[],
                         clock: Clock ): string | null {
  const days = new Set(bars.map((bar) => bar.period));
  const resets = (periods?.periods ?? []).some((period) => {
    const at = seconds(period.opened);
    return at !== null && days.has(clock.day(at));
  });
  const notWhole = bars.some((bar) => !bar.empty && !bar.whole);
  const words = [resets ? RESETS_DASHED : null, notWhole ? NOT_WHOLE_MARK : null].filter((one) => one !== null);
  return words.length ? words.join(" · ") : null;
}

/** The path of the window's dearest sessions since it opened (ISO 8601). */
export function dearestPath(opened: string): string {
  return `api/sessions?${new URLSearchParams({ since: opened, top: String(WINDOW_DEAREST) }).toString()}`;
}

/** One session of the dearest list, named as the page names it. */
export interface DearestRow {
  harness: string;
  session: string;
  name: string;
  cost: string;
}

/** The window's dearest sessions, and the count and cost of all its sessions. */
export interface Dearest {
  rows: DearestRow[];
  /** `12 sessions, $4,178 in all.` */
  foot: string | null;
}

export function dearestModel(report: Report<SessionRow> | null, name: (row: SessionRow) => string): Dearest | null {
  if (report === null) return null;
  const rows = report.rows.filter((row) => row.session_id !== null).slice(0, WINDOW_DEAREST).map((row) => ({
    harness: row.harness, session: row.session_id as string, name: name(row),
    cost: `${row.complete || row.cost === null ? "" : "at least "}${fmtCost(row.cost)}`,
  }));
  const count = report.count ?? report.rows.length;
  const total = report.total;
  const foot = count === 0 ? null
    : `${countWords(count, "session")}, ${total.complete || total.cost === null ? "" : "at least "}${fmtCost(total.cost)} in all.`;
  return { rows, foot };
}

/** Where each reset falls across the chart's bars, in px from the chart's left: the start
 * of every period of `periods` inside the chart's days. `start` gives a day's local
 * midnight in epoch seconds. */
export function resetMarks(periods: Periods | null, bars: Pick<DrawnBar, "period" | "slot">[],
                           start: (day: string) => number, clock: Clock ): number[] {
  if (periods === null) return [];
  const out: number[] = [];
  for (const period of periods.periods) {
    const at = seconds(period.opened);
    if (at === null) continue;
    const day = clock.day(at);
    const bar = bars.find((one) => one.period === day);
    if (bar === undefined) continue;
    const share = Math.min(1, Math.max(0, (at - start(day)) / DAY));
    out.push(Math.round((bar.slot.x + bar.slot.width * share) * 10) / 10);
  }
  return out.sort((a, b) => a - b);
}

/** A day's local midnight in this browser's zone, epoch seconds. */
export const LOCAL_DAY = {
  start: (day: string): number => {
    const [y, m, d] = day.split("-").map(Number);
    return new Date(y, m - 1, d).getTime() / 1000;
  },
};

/** The projects (or folders) the chart by project draws, dearest first. */
export function chartProjects(report: Report<ProjectRow> | null, folders: boolean): { key: string; label: string }[] {
  if (report === null) return [];
  return [...report.rows].filter((row) => (folders ? row.cwd : row.project) !== null)
    .sort((a, b) => (b.cost ?? 0) - (a.cost ?? 0)).slice(0, PROJECT_MARKS)
    .map((row) => {
      const key = (folders ? row.cwd : row.project) as string;
      const home = report.home ?? null;
      const label = folders ? tilde(key, home) : key;
      return { key, label };
    });
}

const ZERO = { requests: 0, input: 0, fresh_input: 0, cache_read: 0, cache_write: 0, cache_write_1h: 0, output: 0,
               tokens: 0, unpriced_tokens: 0, unknown_rows: 0, harness_cost: null, unknown: [], unpriced_models: [],
               rules: [] };

/**
 * A daily report whose rows are the projects' in place of the models', for the chart by
 * model to stack: each of `projects`' own daily rows under its label, and per day the
 * rest of `all` (every project's) under `OTHER_KEY`, which the chart draws as `Other`.
 * Null until every read is in.
 */
export function projectReport(all: Report<DayRow> | null,
                              projects: { label: string; report: Report<DayRow> | null }[]): Report<DayRow> | null {
  if (all === null || projects.some((one) => one.report === null)) return null;
  const rows: DayRow[] = [];
  const shown = new Map<string, number>();
  for (const one of projects) {
    for (const row of (one.report as Report<DayRow>).rows) {
      if (row.period === null) continue;
      rows.push({ ...row, model: one.label });
      shown.set(row.period, (shown.get(row.period) ?? 0) + (row.cost ?? 0));
    }
  }
  const periods = new Map<string, DayRow[]>();
  for (const row of all.rows) if (row.period !== null) periods.set(row.period, [...(periods.get(row.period) ?? []), row]);
  for (const [period, dayRows] of periods) {
    const sum = sumRows(dayRows);
    const rest = (sum.cost ?? 0) - (shown.get(period) ?? 0);
    if (rest > 0.005) {
      rows.push({ ...ZERO, period, model: OTHER_KEY, requests: 1, cost: rest, complete: sum.complete });
    }
  }
  return { ...all, rows };
}
