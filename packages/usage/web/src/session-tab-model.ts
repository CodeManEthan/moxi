// One session's own tab, with no DOM: its head (the name, the cost, the line under them),
// where its cost went by class, its subagents as a map with each cell named by its model
// and start, and cache's word on it. Every figure is one of `/api/session`'s, `/api/terms`'
// or `/api/requests`' answers for the session over its whole life; cache's clock record
// says warm or cold. The request bars and context curve are `sessionChart`'s
// (`opened-session.ts`), drawn taller here.
//
// A subagent is named by its model and the time it started (`Sonnet 8:29 PM`), never by
// its id or a title the harness wrote: neither says what it was to the person.

import { hierarchy, treemap, treemapSquarify } from "d3-hierarchy";

import { COST_SERIES } from "./chart-model.ts";
import { costWords, countWords, sumRows, whyNotWhole } from "./cost-model.ts";
import type { Sum } from "./cost-model.ts";
import { spanShort, whenWord } from "./days.ts";
import type { Clock } from "./days.ts";
import type { AgentRow, Report, SessionRef, TermsRow, TermsTotal } from "./feed.ts";
import type { Launch } from "./launched-model.ts";
import { SESSION_CHART } from "./opened-session.ts";
import type { ChartShape } from "./opened-session.ts";
import { lastSegment, sessionName, shareWords } from "./sessions-model.ts";
import { KINDS, kindSum } from "./terms-model.ts";
import { fmtCost, fmtTokens, tierPrice } from "./views.ts";

export const COMPARE_WITH = "Compare with…";
export const ANOTHER_SESSION = "Another session…";
export const CHART_HEAD = "Each request, and the context it carried";
export const MAIN_ONLY = "main agent only";
export const WENT_TO = "Went to";
export const RESTART_LABEL = "Restart point";
export const NO_REQUESTS = "Usage holds no requests for this session.";
/** The main agent's cell in the map. */
export const MAIN_CELL = "main agent";
/** The agent whose requests are the session's own. */
const MAIN = "main";

/** The session tab's chart: `SESSION_CHART`'s widths, its bands taller. */
export const TAB_CHART: ChartShape = { ...SESSION_CHART, height: 286, barBase: 64, contextTop: 92, contextBase: 262,
                                       labels: 280 };

// --- the head -----------------------------------------------------------------------------------

export interface SessionHead {
  /** The session's name (`sessionName`). */
  name: string;
  /** `$334.21`, `at least $3.00`, `no price`. */
  cost: string;
  /** Why the cost is not whole; null for a whole one. */
  why: string | null;
  /** `moxi · claude-opus-5-5, claude-sonnet-5-5 · Tue 8:23 PM to Wed 3:16 PM (18 h 52 m) · 5,355 requests, 666 by
   * the main agent`, each part absent when its fact is. */
  meta: string;
}

/** The session's models, the dearest first, then by tokens. */
export function sessionModels(rows: AgentRow[]): string[] {
  const found = new Map<string, AgentRow[]>();
  for (const row of rows) {
    if (row.model === null || row.model === "") continue;
    found.set(row.model, [...(found.get(row.model) ?? []), row]);
  }
  return [...found].map(([model, mine]) => ({ model, sum: sumRows(mine) }))
    .sort((one, other) => (other.sum.cost ?? -1) - (one.sum.cost ?? -1) || other.sum.tokens - one.sum.tokens
      || one.model.localeCompare(other.model))
    .map((one) => one.model);
}

/** The first and last moments of the session's requests; null when no row has a time. */
export function sessionSpan(rows: AgentRow[]): { first: number; last: number } | null {
  const firsts = rows.map((row) => row.first_ts).filter((ts): ts is number => ts !== null);
  const lasts = rows.map((row) => row.last_ts ?? row.first_ts).filter((ts): ts is number => ts !== null);
  if (firsts.length === 0) return null;
  return { first: Math.min(...firsts), last: Math.max(...lasts, ...firsts) };
}

/** `Tue 8:23 PM to Wed 3:16 PM (18 h 52 m)`; the end's day is said only when it is not the
 * start's, and a session of one moment is `at <time>`. */
export function spanWords(span: { first: number; last: number }, today: string | null, clock: Clock ): string {
  const start = whenWord(span.first, today, clock, true);
  if (span.last <= span.first) return `at ${start}`;
  const end = clock.day(span.first) === clock.day(span.last) ? clock.clock(span.last)
    : whenWord(span.last, today, clock, true);
  return `${start} to ${end} (${spanShort(span.last - span.first)})`;
}

/** The main agent's requests, summed over its models' rows. */
function mainRequests(rows: AgentRow[]): number {
  return rows.filter((row) => row.agent === MAIN).reduce((sum, row) => sum + row.requests, 0);
}

/** The whole session's sum, as its total gives it. */
export function sessionSum(report: Report<AgentRow>): Sum {
  return sumRows([{ ...report.total, unpriced_models: report.unpriced_models }]);
}

/** The tab's head from the session's answer. The folder leads the line only where the
 * name doesn't carry it already: under a typed name or a launch's. */
export function sessionHead(report: Report<AgentRow>, ref: SessionRef | null, harness: string, today: string | null,
                            clock: Clock , launch: Launch | null = null): SessionHead {
  const named = sessionName(ref ?? { harness, name: null, folder: null, started: null }, today, clock, launch);
  const sum = sessionSum(report);
  const parts: string[] = [];
  const folder = ref?.folder ?? null;
  if (named.where !== null && folder !== null && folder.trim() !== "") parts.push(lastSegment(folder.trim()));
  const models = sessionModels(report.rows);
  if (models.length) parts.push(models.join(", "));
  if (launch?.effort) parts.push(`${launch.effort} effort`);
  const span = sessionSpan(report.rows);
  if (span !== null) parts.push(spanWords(span, today, clock));
  const requests = report.total.requests;
  if (requests > 0) {
    const main = mainRequests(report.rows);
    parts.push(main > 0 && main < requests
      ? `${countWords(requests, "request")}, ${main.toLocaleString("en-US")} by the main agent`
      : countWords(requests, "request"));
  }
  return { name: named.name, cost: costWords(sum), why: whyNotWhole(sum), meta: parts.join(" · ") };
}

/** Usage's word before what sessions says a stored cloud copy lacks. */
export const LOWER_BOUND = "A lower bound: this session's figures come from a cloud copy.";

/** The lines under the head that say the session's figures are a lower bound: usage's
 * word, then each line sessions gives of what the copy lacks. None for a session that is
 * no copy, and none from a server that doesn't say. */
export function lowerBound(report: Report<AgentRow>): string[] {
  const lacks = report.lower_bound ?? [];
  return lacks.length === 0 ? [] : [LOWER_BOUND, ...lacks];
}

// --- went to ------------------------------------------------------------------------------------

/** One class of what the cost went to. */
export interface WentClass {
  key: string;
  name: string;
  /** `$182.04`, `at least $3.00`, `no price`. */
  cost: string;
  /** Its part of the classes' priced dollars, 0 to 1, for the bar. */
  share: number;
  /** The series shade it is drawn in, 1 to 4, fixed by class. */
  shade: number;
  /** Each price tier's part of it, `$12.00 at over 200k`; null with none. */
  tiers: string | null;
}

export interface WentTo {
  classes: WentClass[];
  /** `the harness's own figure $3.41`, where the harness wrote one; null otherwise. */
  harness: string | null;
}

/** A class's shade in Overview's daily chart, so a class reads in the same colour on both;
 * a session's fresh input is that chart's `input`. */
function seriesShade(key: string): number {
  const series = key === "fresh_input" ? "input" : key;
  return COST_SERIES.find((one) => one.key === series)?.shade ?? 0;
}

/**
 * What the session's cost went to: the four classes with a cost or unpriced tokens, the
 * dearest first and an unpriced one last; each with its share of the priced dollars for
 * the bar. Null when no class has either.
 */
export function wentTo(report: Report<TermsRow, TermsTotal>): WentTo | null {
  if (report.rows.length === 0) return null;
  const total = report.total;
  const found = KINDS.flatMap((kind) => {
    const tokens = total[kind.tokens];
    const sum = kindSum(report, kind.terms, Number.isFinite(tokens) ? tokens : 0);
    if (sum.cost === 0 && sum.unpriced_tokens === 0) return [];
    const tiers = [...sum.tiers].map(([tier, cost]) => `${fmtCost(cost)} at ${tierPrice(tier)}`);
    return [{ key: kind.key, name: kind.name, dollars: sum.cost, cost: costWords(sum), shade: seriesShade(kind.key),
              tiers: tiers.length ? tiers.join(", ") : null }];
  });
  if (found.length === 0) return null;
  found.sort((one, other) => {
    if ((one.dollars === null) !== (other.dollars === null)) return one.dollars === null ? 1 : -1;
    return (other.dollars ?? 0) - (one.dollars ?? 0);
  });
  const whole = found.reduce((sum, one) => sum + Math.max(0, one.dollars ?? 0), 0);
  return {
    classes: found.map(({ dollars, ...one }) => ({ ...one, share: whole > 0 ? Math.max(0, dollars ?? 0) / whole : 0 })),
    harness: total.harness_cost === null ? null : `the harness's own figure ${fmtCost(total.harness_cost)}`,
  };
}

// --- the subagents ------------------------------------------------------------------------------

/** A model's short word: the second word of a `<maker>-<family>-…` id, capitalised
 * (`Sonnet`), else the id itself. */
export function modelWord(model: string | null): string | null {
  if (model === null || model.trim() === "") return null;
  const found = /^[a-z]+-([a-z]+)(?:-|$)/i.exec(model.trim());
  return found === null ? model.trim() : found[1][0].toUpperCase() + found[1].slice(1);
}

/** One agent of the session, its models' rows summed. */
interface Agent {
  agent: string;
  rows: AgentRow[];
  sum: Sum;
}

function agentsOf(rows: AgentRow[]): Agent[] {
  const found = new Map<string, AgentRow[]>();
  for (const row of rows) found.set(row.agent, [...(found.get(row.agent) ?? []), row]);
  return [...found].map(([agent, mine]) => ({ agent, rows: mine, sum: sumRows(mine) }));
}

/** What an agent is called on the tab: `main agent`, else its model's word and the time
 * it started (`Sonnet 8:29 PM`), its model the one it spent the most tokens on; either
 * part absent when not known, and `subagent` with neither. */
export function agentLabel(agent: string, rows: AgentRow[], clock: Clock ): string {
  if (agent === MAIN) return MAIN_CELL;
  const most = [...rows].sort((one, other) => other.tokens - one.tokens)[0];
  const word = modelWord(most?.model ?? null);
  const firsts = rows.map((row) => row.first_ts).filter((ts): ts is number => ts !== null);
  const when = firsts.length ? clock.clock(Math.min(...firsts)) : null;
  const parts = [word, when].filter((part): part is string => part !== null);
  return parts.length ? parts.join(" ") : "subagent";
}

/** Each agent's label, by agent. */
export function agentLabels(report: Report<AgentRow>, clock: Clock ): Map<string, string> {
  return new Map(agentsOf(report.rows).map((one) => [one.agent, agentLabel(one.agent, one.rows, clock)]));
}

/** `74 subagents, $260 of $334`; with no price for either, the count alone. Null when the
 * session has no agent but its main. */
export function agentsHead(report: Report<AgentRow>): string | null {
  const others = report.rows.filter((row) => row.agent !== MAIN);
  const count = new Set(others.map((row) => row.agent)).size;
  if (count === 0) return null;
  const theirs = sumRows(others);
  const whole = sessionSum(report);
  const head = countWords(count, "subagent");
  return theirs.cost === null || whole.cost === null ? head : `${head}, ${costWords(theirs)} of ${costWords(whole)}`;
}

/** One cell of the map. */
export interface TabCell {
  agent: string;
  main: boolean;
  x: number;
  y: number;
  width: number;
  height: number;
  /** The words drawn in it, as many lines as fit: its label, then its figure. */
  words: string[];
  /** `Sonnet 8:29 PM: $4.03, 1% of the session`. */
  title: string;
}

export interface TabMap {
  measure: "cost" | "tokens";
  aria: string;
  cells: TabCell[];
}

/** The width of one character of a cell's words, and the room around them, in px. */
const CHAR = 6.5;
const ROOM = 8;

/** The session's agents, `main` among them, as a squarified map sized by cost, or by
 * tokens when nothing could be priced, each cell named by `agentLabel`; null when
 * nothing has either. */
export function tabMap(report: Report<AgentRow>, width: number, height: number, clock: Clock ): TabMap | null {
  const agents = agentsOf(report.rows);
  const measure = agents.some((one) => (one.sum.cost ?? 0) > 0) ? "cost" : "tokens";
  const value = (sum: Sum): number => Math.max(0, measure === "cost" ? sum.cost ?? 0 : sum.tokens);
  type Node = { agent: string; one: Agent | null; children?: Node[] };
  const root = hierarchy<Node>({ agent: "", one: null, children: agents.map((one) => ({ agent: one.agent, one })) })
    .sum((node) => (node.one === null ? 0 : value(node.one.sum)))
    .sort((a, b) => (b.value ?? 0) - (a.value ?? 0) || a.data.agent.localeCompare(b.data.agent));
  if ((root.value ?? 0) <= 0) return null;
  treemap<Node>().tile(treemapSquarify).size([width, height]).paddingInner(2).round(true)(root);
  const whole = report.total.cost;
  const cells = root.leaves().filter((leaf) => (leaf.value ?? 0) > 0).map((leaf) => {
    const box = leaf as typeof leaf & { x0: number; y0: number; x1: number; y1: number };
    const one = leaf.data.one as Agent;
    const label = agentLabel(one.agent, one.rows, clock);
    const figure = measure === "cost" ? costWords(one.sum) : `${fmtTokens(one.sum.tokens)} tokens`;
    const share = measure === "cost" ? shareWords(one.sum.cost, whole) : null;
    const cell = { x: box.x0, y: box.y0, width: box.x1 - box.x0, height: box.y1 - box.y0 };
    const fits = (text: string): boolean => text.length * CHAR + ROOM <= cell.width;
    const words = cell.height < 18 || !fits(label) ? [] : cell.height < 34 || !fits(figure) ? [label] : [label, figure];
    return { agent: one.agent, main: one.agent === MAIN, ...cell, words,
             title: `${label}: ${figure}${share === null ? "" : `, ${share} of the session`}` };
  });
  return { measure, aria: `The session's agents by ${measure}`, cells };
}

// --- cache --------------------------------------------------------------------------------------

/** What cache says of the session, and what a resume would write. */
export interface CacheWord {
  cold: boolean;
  /** `Cold since 6:12 PM. Resuming writes 404k tokens back to the cache, about $3.23.`,
   * `Warm, cold in 23 m. Resuming now costs nothing extra.` */
  text: string;
}

/** The session's cache in words, from its clock state (`cacheState`) and its context's
 * resume cost; null with no state or no cold time. A resume with no price leaves its
 * dollars out. */
export function cacheWord(state: { cold: boolean; at: number | null } | null, context: { tokens: number } | null,
                          resume: { dollars: number | null } | null, now: number, today: string | null,
                          clock: Clock ): CacheWord | null {
  if (state === null || state.at === null) return null;
  if (!state.cold) {
    return { cold: false, text: `Warm, cold in ${spanShort(state.at - now)}. Resuming now costs nothing extra.` };
  }
  const dollars = resume === null ? null : resume.dollars;
  const writes = context === null ? "" : ` Resuming writes ${fmtTokens(context.tokens)} tokens back to the cache${
    dollars === null ? "." : `, about ${fmtCost(dollars)}.`}`;
  return { cold: true, text: `Cold since ${whenWord(state.at, today, clock)}.${writes}` };
}

// --- the Sessions page --------------------------------------------------------------------------

/** The Sessions page's route for one session, which `Open in Sessions` goes to. */
export function sessionsPageRoute(harness: string, id: string): string {
  return `${encodeURIComponent(harness)}/${encodeURIComponent(id)}`;
}
