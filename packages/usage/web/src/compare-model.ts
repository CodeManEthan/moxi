// Two sessions side by side, with no DOM: the Compare tab's address and strip tab, the
// scales both sides' charts share, each side's head, and `On one scale`, the table that
// sets their figures against each other with the larger in bold. Every figure is one of
// the session tab's: `/api/session`'s sums, span and context, `/api/requests`' main-agent
// requests, and the context's resume cost; Cost an hour is the cost over the active span,
// two served figures divided. `To resume` is drawn only with cache installed, from its
// clock record, since only cache says a session is cold.
//
// Cache's clock records are read here too (`/api/clocks`, topic `clocks`), with cache's
// own rules for when a record is warm or cold, as the Sessions page has them.

import type { Address, SessionKey } from "./address-model.ts";
import { costWords, countWords, sumRows } from "./cost-model.ts";
import { LOCAL, spanShort, whenWord } from "./days.ts";
import type { Clock } from "./days.ts";
import type { AgentRow, Context, Report, RequestRow, RequestsTotal, Resume, SessionRef } from "./feed.ts";
import type { Launch } from "./launched-model.ts";
import { SESSION_CHART } from "./opened-session.ts";
import type { ChartScale, ChartShape } from "./opened-session.ts";
import { sessionName } from "./sessions-model.ts";
import { sessionSpan, sessionSum } from "./session-tab-model.ts";
import { fmtCost, fmtTokens, REQUEST_CLASSES } from "./views.ts";

export const COMPARE_LABEL = "Compare";
export const ONE_SCALE = "On one scale";
export const ONE_SCALE_NOTE = "Hours since each started; the same cost and context scales. Bold is the larger.";

/** A Compare side's chart: `SESSION_CHART`'s widths, its bands a little taller. */
export const COMPARE_CHART: ChartShape = { ...SESSION_CHART, height: 250, barBase: 56, contextTop: 84,
                                           contextBase: 226, labels: 244 };

/** The two sessions Compare holds. */
export interface Pair {
  a: SessionKey;
  b: SessionKey;
}

/** The address of two sessions side by side. */
export function compareAddress(pair: Pair): Address {
  return { piece: "compare", a: { ...pair.a }, b: { ...pair.b } };
}

/** Whether `key` is one of the pair's sessions. */
export function inPair(pair: Pair | null, key: SessionKey): boolean {
  return pair !== null && [pair.a, pair.b].some((one) => one.harness === key.harness && one.session === key.session);
}

/** The Compare tab's key in the strip, as `tabOf` names it. */
export const COMPARE_TAB = "compare";

/** The Compare tab as the strip lists it: closable, its hover naming both sessions. */
export function compareTab(names: [string, string]): { key: string; label: string; title: string } {
  return { key: COMPARE_TAB, label: COMPARE_LABEL, title: `${names[0]} and ${names[1]}` };
}

// --- one side -----------------------------------------------------------------------------------

/** What one side has read: its agents, its main agent's requests, its clock state. */
export interface Side {
  harness: string;
  id: string;
  session: Report<AgentRow> | null;
  requests: Report<RequestRow, RequestsTotal> | null;
  /** Cache's word on it; null without cache, with no record, or before cache answered. */
  cache: CacheState | null;
}

/** A side's head: its name, and `moxi · yesterday 4:51 PM to 9:15 PM` under it. */
export function sideHead(side: Side, today: string | null, clock: Clock = LOCAL,
                         launch: Launch | null = null): { name: string; meta: string | null } {
  const ref: SessionRef | null = side.session?.ref ?? null;
  const named = sessionName(ref ?? { harness: side.harness, name: null, folder: null, started: null }, today, clock,
                            launch);
  const span = side.session === null ? null : sessionSpan(side.session.rows);
  const parts = [named.where, span === null ? null
    : span.last <= span.first ? `at ${whenWord(span.first, today, clock, true)}`
      : `${whenWord(span.first, today, clock, true)} to ${clock.day(span.first) === clock.day(span.last)
        ? clock.time(span.last) : whenWord(span.last, today, clock, true)}`]
    .filter((part): part is string => part !== null);
  return { name: named.name, meta: parts.length ? parts.join(" · ") : null };
}

/** The most a request of the report shows in a bar: its cost, or its tokens. */
function tallest(report: Report<RequestRow, RequestsTotal> | null, measure: "cost" | "tokens"): number {
  const values = (report?.rows ?? []).map((row) => (measure === "cost" ? Math.max(0, row.cost ?? 0)
    : REQUEST_CLASSES.reduce((sum, [key]) => sum + Math.max(0, row[key]), 0)));
  return values.length ? Math.max(...values) : 0;
}

/** The most context a request of the report sent. */
function deepest(report: Report<RequestRow, RequestsTotal> | null): number {
  const values = (report?.rows ?? []).flatMap((row) => (row.context !== null && !row.synthetic ? [row.context] : []));
  return values.length ? Math.max(...values) : 0;
}

/** The seconds from a report's first request to its last; 0 with fewer than two times. */
function lasting(report: Report<RequestRow, RequestsTotal> | null): number {
  const times = (report?.rows ?? []).map((row) => row.ts).filter((ts): ts is number => ts !== null);
  return times.length ? Math.max(...times) - Math.min(...times) : 0;
}

/** The scales both sides share: the longer side's hours, rounded up to whole hours; the
 * larger bar; the larger context. */
export function sharedScale(a: Report<RequestRow, RequestsTotal> | null, b: Report<RequestRow, RequestsTotal> | null,
                            measure: "cost" | "tokens"): ChartScale {
  const seconds = Math.max(lasting(a), lasting(b));
  return {
    seconds: Math.max(1, Math.ceil(seconds / 3600 - 1e-9)) * 3600,
    top: Math.max(tallest(a, measure), tallest(b, measure)),
    context: Math.max(deepest(a), deepest(b)),
  };
}

// --- On one scale -------------------------------------------------------------------------------

/** One row of the table: its label, each side's words, and which side is larger (0 or
 * 1), null when neither is or a side has no figure. */
export interface ScaleRow {
  key: string;
  label: string;
  cells: [string, string];
  larger: 0 | 1 | null;
}

/** A side's figures, each null when its read hasn't answered or it has none. */
interface Figures {
  cost: number | null;
  costWords: string;
  hours: number | null;
  active: string;
  requests: number | null;
  output: number | null;
  context: number | null;
  subagents: number | null;
  subagentsWords: string;
  resume: number | null;
  resumeWords: string;
}

/** The session's resume cost, as its context carries it. */
export function resumeOf(context: Context | null | undefined): Resume | null {
  return context?.resume ?? null;
}

function figures(side: Side, cache: boolean): Figures {
  const session = side.session;
  if (session === null) {
    return { cost: null, costWords: "", hours: null, active: "", requests: null, output: null, context: null,
             subagents: null, subagentsWords: "", resume: null, resumeWords: "" };
  }
  const sum = sessionSum(session);
  const span = sessionSpan(session.rows);
  const seconds = span === null ? null : span.last - span.first;
  const others = session.rows.filter((row) => row.agent !== "main");
  const count = new Set(others.map((row) => row.agent)).size;
  const theirs = sumRows(others);
  const resume = resumeOf(session.context);
  const state = cache ? side.cache : null;
  return {
    cost: sum.cost, costWords: costWords(sum),
    hours: seconds === null ? null : seconds / 3600, active: seconds === null ? "" : spanShort(seconds),
    requests: session.total.requests, output: session.total.output,
    context: session.context?.tokens ?? null,
    subagents: count, subagentsWords: count === 0 ? "none" : theirs.cost === null ? count.toLocaleString("en-US")
      : `${count.toLocaleString("en-US")}, ${costWords(theirs)}`,
    resume: state === null ? null : state.cold ? resume?.dollars ?? null : 0,
    resumeWords: state === null ? "" : !state.cold ? "warm, no cost"
      : resume === null || resume.dollars === null ? "no price" : fmtCost(resume.dollars),
  };
}

/** Which of two figures is larger; null when they are equal or one is not known. */
function largerOf(a: number | null, b: number | null): 0 | 1 | null {
  if (a === null || b === null || !Number.isFinite(a) || !Number.isFinite(b) || a === b) return null;
  return a > b ? 0 : 1;
}

/** The figures over an hour of the active span; null under a minute, where it says nothing. */
function perHour(cost: number | null, hours: number | null): number | null {
  return cost === null || hours === null || hours < 1 / 60 ? null : cost / hours;
}

/**
 * `On one scale`: Cost, Cost an hour, Active, Requests, Output, Context at the end,
 * Subagents, and with cache installed To resume, each side's figure with the larger
 * marked. A side whose read hasn't answered has empty cells.
 */
export function scaleRows(a: Side, b: Side, cache: boolean): ScaleRow[] {
  const one = figures(a, cache);
  const two = figures(b, cache);
  const row = (key: string, label: string, cells: [string, string], values: [number | null, number | null]): ScaleRow =>
    ({ key, label, cells, larger: largerOf(values[0], values[1]) });
  const count = (n: number | null): string => (n === null ? "" : n.toLocaleString("en-US"));
  const tokens = (n: number | null): string => (n === null ? "" : fmtTokens(n));
  const hourly = [perHour(one.cost, one.hours), perHour(two.cost, two.hours)] as [number | null, number | null];
  const rows = [
    row("cost", "Cost", [one.costWords, two.costWords], [one.cost, two.cost]),
    row("hourly", "Cost an hour", [hourly[0] === null ? "" : fmtCost(hourly[0]), hourly[1] === null ? "" : fmtCost(hourly[1])],
        hourly),
    row("active", "Active", [one.active, two.active], [one.hours, two.hours]),
    row("requests", "Requests", [count(one.requests), count(two.requests)], [one.requests, two.requests]),
    row("output", "Output", [tokens(one.output), tokens(two.output)], [one.output, two.output]),
    row("context", "Context at the end", [tokens(one.context), tokens(two.context)], [one.context, two.context]),
    row("subagents", "Subagents", [one.subagentsWords, two.subagentsWords], [one.subagents, two.subagents]),
  ];
  if (cache) rows.push(row("resume", "To resume", [one.resumeWords, two.resumeWords], [one.resume, two.resume]));
  return rows;
}

/** A side's subagent count as its map's head: `38 subagents`; null with none. */
export function sideAgents(session: Report<AgentRow> | null): string | null {
  const count = new Set((session?.rows ?? []).filter((row) => row.agent !== "main").map((row) => row.agent)).size;
  return count === 0 ? null : countWords(count, "subagent");
}

// --- cache's clock records ----------------------------------------------------------------------

/** The route cache's clock records are read from, and its topic. */
export const CLOCKS_PATH = "api/clocks";
export const CLOCKS_TOPIC = "clocks";

/** One clock record, as cache's `/api/clocks` and its topic send it. */
export interface ClockRecord {
  session: string;
  harness: string;
  kind: string;
  last_request: number | null;
  ttl: number | null;
  warn_before: number | null;
  stale_after: number | null;
}

/** Cache's records by `<harness>/<session>`. */
export type ClockRecords = ReadonlyMap<string, ClockRecord>;

const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const isTable = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** The records of the route's or the topic's value; null for a value that is not one. A
 * value whose `state` is `error` holds none. */
export function parseClocks(data: unknown): ClockRecords | null {
  if (!isTable(data)) return null;
  if (data.state === "error") return new Map();
  if (data.state !== "up" || !Array.isArray(data.clocks)) return null;
  const out = new Map<string, ClockRecord>();
  for (const row of data.clocks) {
    if (!isTable(row) || typeof row.session !== "string" || typeof row.harness !== "string") continue;
    out.set(`${row.harness}/${row.session}`, row as unknown as ClockRecord);
  }
  return out;
}

/** A session's cache, by cache's rules: a record of kind `warm` or `cold` with every clock
 * figure is cold from `last_request + ttl` on the server's clock `now`; any other record,
 * and no record, says nothing. */
export interface CacheState {
  cold: boolean;
  /** When it goes, or went, cold. */
  coldAt: number;
}

export function cacheState(records: ClockRecords | null, key: SessionKey, now: number): CacheState | null {
  const row = records?.get(`${key.harness}/${key.session}`) ?? null;
  if (row === null || (row.kind !== "warm" && row.kind !== "cold") || !finite(row.last_request) || !finite(row.ttl)
      || !finite(row.warn_before) || !finite(row.stale_after)) return null;
  return { cold: Math.max(0, now - row.last_request) >= row.ttl, coldAt: row.last_request + row.ttl };
}
