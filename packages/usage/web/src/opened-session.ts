// One session opened in the Sessions section, with no DOM: the paths it reads, its lines
// in words, its chart's shapes, and its table. It reads `/api/requests` (the main agent),
// `/api/terms?by=agent` and `/api/session`, each with the query its row was read with plus
// the session, so its figures add up to the row; a session the address named is read over
// no range and under no filter, so its row shows the session's whole figures. The restart
// point is read with them, for the session's main reader over all its requests.
// A line whose fact no answer carries is not in the model; a read still out puts one
// `Reading…` in the place of the first line it fills.

import type { Table } from "./chart-model.ts";
import { costWords, countWords, sumRows } from "./cost-model.ts";
import { dayPart, LOCAL, whenWord } from "./days.ts";
import type { Clock } from "./days.ts";
import type {
  AgentRow, Context, Report, RequestRow, RequestsTotal, RestartPoint, SessionMark, SessionRef, SessionRow, TermsRow,
  TermsTotal,
} from "./feed.ts";
import { stateKeys } from "./filter-model.ts";
import type { PageState } from "./filter-model.ts";
import { percentWords } from "./limits-model.ts";
import { highestPassed, LAST_MARK, markName } from "./marks-model.ts";
import type { ListDays } from "./sessions-model.ts";
import { KINDS, kindSum } from "./terms-model.ts";
import { fmtCost, readout, REQUEST_CLASSES, requestNotes, TERM_CLASSES, tierPrice, UNKNOWN_MODEL } from "./views.ts";

export const OPEN_IN_SESSIONS = "Open in Sessions";
export const COPY_ID = "Copy id";
export const LABELS = {
  requests: "Requests", context: "Context", went: "Went to", subagents: "Subagents", session: "Session",
  restart: "Restart point",
} as const;

type Keys = [string, string][];

/** The query an opened session reads with: its list's days, the page's filters and the
 * row's own harness; for a session the address named, its harness alone. */
export function openedKeys(state: PageState, today: string, days: ListDays | null, harness: string): Keys {
  if (days === null) return [["harness", harness]];
  const own: Keys = [...(days.since === null ? [] : [["since", days.since] as [string, string]]), ["until", days.until]];
  return [...own, ...stateKeys(state, today, ["since", "until", "harness"]), ["harness", harness]];
}

export interface OpenedPaths {
  requests: string;
  terms: string;
  session: string;
}

/** The three reads of one session under `keys`. */
export function openedPaths(id: string, keys: Keys): OpenedPaths {
  const query = (head: Keys): string => new URLSearchParams([...head, ...keys]).toString();
  return {
    requests: `api/requests?${query([["session", id], ["agent", "main"]])}`,
    terms: `api/terms?${query([["by", "agent"], ["session", id]])}`,
    session: `api/session?${query([["session", id]])}`,
  };
}

/** The restart point's read for one session's main reader. */
export function restartPath(harness: string, id: string): string {
  return `api/restart-point?${new URLSearchParams([["harness", harness], ["session", id]]).toString()}`;
}

/** The model of the session's newest request, as the index holds it; null with none. */
export function newestModel(rows: RequestRow[]): string | null {
  for (let i = rows.length - 1; i >= 0; i -= 1) {
    const model = rows[i].model;
    if (model !== null && model !== "") return model;
  }
  return null;
}

/** A token count as the opened session words it: `268k`, `1,000k`, `950`. */
export function kWords(n: number): string {
  return n >= 1000 ? `${Math.round(n / 1000).toLocaleString("en-US")}k` : String(Math.round(n));
}

/** Words of a line: each part in the text colour, or dim. */
export interface Part {
  text: string;
  dim: boolean;
}

export type Item =
  | { kind: "line"; key: keyof typeof LABELS; label: string; parts: Part[] }
  | { kind: "chart" }
  | { kind: "reading"; key: string };

/** What a read gives the model: its answer, or that it is still out. */
export interface Read<V> {
  value: V | null;
  loading: boolean;
}

export interface OpenedFacts {
  harness: string;
  id: string;
  requests: Read<Report<RequestRow, RequestsTotal>>;
  terms: Read<Report<TermsRow, TermsTotal>>;
  session: Read<Report<AgentRow>>;
  /** Null until the restart point is asked. */
  restart: Read<RestartPoint> | null;
  today: string | null;
  /** The effort the running launch that holds the session was launched with; null when
   * none holds it or it set none. */
  effort?: string | null;
}

export interface OpenedSession {
  items: Item[];
  /** Dim lines under the chart: what the requests' answer cannot show. */
  notes: string[];
  /** The session's place on the Sessions page, when its record was found. */
  sessions: { harness: string; id: string } | null;
  /** The requests, a row each, with the compactions between them; null with none. */
  table: Table | null;
  /** Whether `Check against a bill` has lines to show. */
  bill: boolean;
}

/** Whose requests an opened session lists. */
export const MAIN_AGENT = "the main agent";

const dim = (text: string): Part => ({ text, dim: true });
const plain = (text: string): Part => ({ text, dim: false });

/** `34 requests from 12:45 to 19:09 · the dearest $0.28 at 18:34, the start of turn 9`;
 * with `whose`, the count says whose they are: `315 requests by the main agent from …`. */
export function requestsLine(report: Report<RequestRow, RequestsTotal>, today: string | null,
                             clock: Clock = LOCAL, whose: string | null = null): Part[] | null {
  const rows = report.rows;
  if (rows.length === 0) return null;
  const count = countWords(report.total.requests || rows.length, "request");
  const times = rows.map((row) => row.ts).filter((ts): ts is number => ts !== null);
  const first = times.length ? Math.min(...times) : null;
  const last = times.length ? Math.max(...times) : null;
  // A day is said only where the line holds another day, so the first moment's day names them all.
  const named = (first !== null && dayPart(first, today, clock) !== null)
    || (last !== null && dayPart(last, today, clock) !== null);
  const when = (at: number): string => whenWord(at, today, clock, named);
  let span = "";
  if (first !== null && last !== null) {
    span = first === last || clock.time(first) === clock.time(last) && clock.day(first) === clock.day(last)
      ? ` at ${when(first)}`
      : ` from ${when(first)} to ${clock.day(first) === clock.day(last) ? clock.time(last) : when(last)}`;
  }
  const parts = [plain(`${count}${whose === null ? "" : ` by ${whose}`}${span}`)];
  const priced = rows.filter((row) => row.cost !== null && row.cost > 0);
  if (rows.length > 1 && priced.length) {
    const dear = priced.reduce((best, row) => ((row.cost as number) > (best.cost as number) ? row : best));
    const at = dear.ts === null ? "" : ` at ${when(dear.ts)}`;
    const turn = dear.turn_start && dear.turn !== null && (report.total.turns ?? 0) >= 2 ? `, the start of turn ${dear.turn}` : "";
    parts.push(dim(` · the dearest ${fmtCost(dear.cost)}${at}${turn}`));
  }
  return parts;
}

/** `268k of 1,000k tokens on the last request, 27% full`, `268k tokens on the last request`. */
export function contextLine(context: Context | null): Part[] | null {
  if (context === null) return null;
  const window = context.window;
  if (window === null || !(window > 0)) return [plain(`${kWords(context.tokens)} tokens on the last request`)];
  return [plain(`${kWords(context.tokens)} of ${kWords(window)} tokens on the last request, `
    + `${percentWords((context.tokens / window) * 100)} full`)];
}

/** What the session's cost went to: each class with a cost, dearest first, then the
 * harness's own figure where it wrote one. */
export function wentLine(report: Report<TermsRow, TermsTotal>): Part[] | null {
  if (report.rows.length === 0) return null;
  const total = report.total;
  const found = KINDS.flatMap((kind) => {
    const tokens = total[kind.tokens];
    const sum = kindSum(report, kind.terms, Number.isFinite(tokens) ? tokens : 0);
    if (sum.cost === 0 && sum.unpriced_tokens === 0) return [];
    const notes = [...sum.tiers].map(([tier, cost]) => `${fmtCost(cost)} at ${tierPrice(tier)}`);
    return [{ cost: sum.cost, text: `${kind.name.toLowerCase()} ${costWords(sum)}`, notes }];
  });
  if (found.length === 0) return null;
  found.sort((one, other) => {
    if ((one.cost === null) !== (other.cost === null)) return one.cost === null ? 1 : -1;
    return (other.cost ?? 0) - (one.cost ?? 0);
  });
  const parts: Part[] = [];
  found.forEach((kind, i) => {
    if (i) parts.push(dim(" · "));
    parts.push(plain(kind.text));
    for (const note of kind.notes) parts.push(dim(` · ${note}`));
  });
  if (total.harness_cost !== null) parts.push(dim(` · harness ${fmtCost(total.harness_cost)}`));
  return parts;
}

/** `2 subagents · $0.74 of the $3.67`; null when the session has no agent but its main. */
export function subagentsLine(report: Report<AgentRow>): Part[] | null {
  const others = report.rows.filter((row) => row.agent !== "main");
  const count = new Set(others.map((row) => row.agent)).size;
  if (count === 0) return null;
  const theirs = sumRows(others);
  const whole = sumRows([{ ...report.total, unpriced_models: report.unpriced_models }]);
  const parts = [plain(countWords(count, "subagent"))];
  if (theirs.cost !== null && whole.cost !== null) parts.push(dim(` · ${costWords(theirs)} of the ${costWords(whole)}`));
  return parts;
}

/** `claude · opus · high · started today 12:45`: the harness, the newest request's model,
 * the effort its running launch was launched with and the session's start, each absent
 * when not known. */
export function sessionLine(harness: string, model: string | null, started: number | null, today: string | null,
                            clock: Clock = LOCAL, effort: string | null = null): Part[] {
  const parts = [plain([harness, model, effort].filter((part) => part !== null).join(" · "))];
  if (started !== null) parts.push(dim(` · started ${whenWord(started, today, clock, true)}`));
  return parts;
}

/** The first mark, which the line gives without its name. */
const FIRST_MARK = "1x";

/** `115k · 1.5x 220k · 2x 292k for this session`, then, in the text colour, ` · past 1x`,
 * ` · past 1.5x` or ` · past 2x`, naming the highest mark the last request's context is at
 * or over; null when the point gives no first mark. */
export function restartLine(point: RestartPoint, context: number | null): Part[] | null {
  const marks = point.marks.flatMap((mark) => (mark.tokens === null ? [] : [{ name: mark.mark, tokens: mark.tokens }]));
  if (marks.length === 0 || marks[0].name !== FIRST_MARK) return null;
  const words = marks.map((mark, i) => (i === 0 ? kWords(mark.tokens) : `${mark.name} ${kWords(mark.tokens)}`));
  const parts = [dim(`${words.join(" · ")} for this session`)];
  const passed = context === null ? [] : marks.filter((mark) => context >= mark.tokens);
  const top = passed[passed.length - 1];
  if (top !== undefined) parts.push(plain(` · past ${top.name}`));
  return parts;
}

/** The context of the session's last request: the session answer's, else the newest
 * request's that has one. */
function lastContext(session: Report<AgentRow> | null, requests: RequestRow[]): number | null {
  const context = session?.context ?? null;
  if (context !== null) return context.tokens;
  for (let i = requests.length - 1; i >= 0; i -= 1) if (requests[i].context !== null) return requests[i].context;
  return null;
}

/** The opened session's lines in order, a `Reading…` in place of the first line a read
 * still out will fill, and its acts. */
export function openedSession(facts: OpenedFacts, clock: Clock = LOCAL): OpenedSession {
  const items: Item[] = [];
  const reading = (key: string): void => {
    if (items[items.length - 1]?.kind !== "reading") items.push({ kind: "reading", key });
  };
  const line = (key: keyof typeof LABELS, parts: Part[] | null): void => {
    if (parts !== null) items.push({ kind: "line", key, label: LABELS[key], parts });
  };
  const requests = facts.requests.value;
  const session = facts.session.value;
  const terms = facts.terms.value;
  const rows = requests?.rows ?? [];
  if (requests === null) {
    if (facts.requests.loading) reading("requests");
  } else {
    // The session's requests are its main agent's; its subagents' are counted under Subagents.
    line("requests", requestsLine(requests, facts.today, clock, MAIN_AGENT));
  }
  if (session === null) {
    if (facts.session.loading) reading("session");
  } else {
    line("context", contextLine(session.context ?? null));
  }
  if (rows.length) items.push({ kind: "chart" });
  if (terms === null) {
    if (facts.terms.loading) reading("terms");
  } else {
    line("went", wentLine(terms));
  }
  const ref: SessionRef | null = session?.ref ?? null;
  const model = newestModel(rows);
  if (session !== null) {
    line("subagents", subagentsLine(session));
    line("session", sessionLine(ref?.harness ?? facts.harness, model, ref?.started ?? null, facts.today, clock,
                                facts.effort ?? null));
  }
  const restart = facts.restart;
  if (restart !== null) {
    if (restart.value === null) {
      if (restart.loading) reading("restart");
    } else {
      line("restart", restartLine(restart.value, lastContext(session, rows)));
    }
  }
  const notes = requests === null ? [] : requestNotes(rows, requests.total);
  const unknown = [...new Set(rows.filter((row) => row.window === null).map((row) => row.model ?? UNKNOWN_MODEL))];
  if (unknown.length) notes.push(`window unknown for ${unknown.join(", ")}`);
  return {
    items,
    notes,
    sessions: ref !== null && ref.known === true && ref.session_id !== null ? { harness: ref.harness, id: ref.session_id } : null,
    table: requests === null || rows.length === 0 ? null : requestsTable(requests, facts.today, clock),
    bill: terms !== null && terms.rows.length > 0,
  };
}

/** The requests as a table: a row each, with its tokens and cost by class; a compaction
 * is a row of its own after the request it follows. */
export function requestsTable(report: Report<RequestRow, RequestsTotal>, today: string | null,
                              clock: Clock = LOCAL): Table {
  const columns = [
    ...["#", "Time", "Turn", "Model"].map((label) => ({ label, num: false })),
    { label: "Context", num: true },
    ...REQUEST_CLASSES.map(([, label]) => ({ label: label[0].toUpperCase() + label.slice(1), num: true })),
    { label: "Est. cost", num: true },
  ];
  const when = (at: number | null): string => (at === null ? "" : whenWord(at, today, clock, true));
  const blank = REQUEST_CLASSES.map(() => "");
  const rows: Table["rows"] = [];
  const marks = [...report.total.marks].sort((a, b) => a.after - b.after);
  const markRows = (after: number): void => {
    for (const mark of marks.filter((one) => one.after === after)) {
      const what = mark.trigger ? `compaction (${mark.trigger})` : "compaction";
      rows.push({ key: `c:${after}`, cells: ["", when(mark.ts), "", what,
        mark.pre_tokens === null ? "" : `${mark.pre_tokens.toLocaleString("en-US")} before`, ...blank, ""] });
    }
  };
  markRows(0);
  for (const row of report.rows) {
    const cells = REQUEST_CLASSES.map(([key], i) => {
      const tokens = row.unknown.includes(UNKNOWN_COLUMN[key]) ? "?" : row[key].toLocaleString("en-US");
      const cost = row.split.find((item) => item.class === TERM_CLASSES[i][0])?.cost ?? null;
      return cost === null || row[key] === 0 ? tokens : `${tokens} · ${fmtCost(cost)}`;
    });
    rows.push({ key: `r:${row.n}`, cells: [String(row.n), when(row.ts), row.turn === null ? "" : String(row.turn),
      `${row.model ?? UNKNOWN_MODEL}${row.synthetic ? " (synthetic)" : ""}`,
      row.context === null ? "" : row.context.toLocaleString("en-US"), ...cells,
      row.cost === null ? "no price" : fmtCost(row.cost)] });
    markRows(row.n);
  }
  return { columns, rows };
}

/** The column a request's `unknown` names for each class it doesn't know. */
const UNKNOWN_COLUMN: Record<(typeof REQUEST_CLASSES)[number][0], string> = {
  fresh_input: "input", cache_read: "cache_read", cache_write_5m: "cache_write",
  cache_write_1h: "cache_write_1h", output: "output",
};

/** The row an addressed session stands as, first in the section, from `/api/session`
 * over its whole life; null until it answers and when it holds no such session. */
export function placedRow(report: Report<AgentRow> | null, requests: RequestRow[] | null): SessionRow | null {
  const ref = report?.ref ?? null;
  if (report === null || ref === null || report.rows.length === 0) return null;
  const firsts = report.rows.map((row) => row.first_ts).filter((ts): ts is number => ts !== null);
  const lasts = report.rows.map((row) => row.last_ts).filter((ts): ts is number => ts !== null);
  const models = [...new Set((requests ?? []).map((row) => row.model)
    .concat(report.rows.filter((row) => row.agent === "main").map((row) => row.model))
    .filter((model): model is string => model !== null && model !== ""))];
  return {
    ...report.total, ...ref, unpriced_models: report.unpriced_models, rules: report.rules,
    cwd: ref.folder, project: null, models,
    first_ts: firsts.length ? Math.min(...firsts) : null, last_ts: lasts.length ? Math.max(...lasts) : null,
    turns: 0, subagent_share: null, context: report.context ?? null,
    marks: report.marks ?? [], marks_reason: report.marks_reason ?? null,
  };
}

// --- the chart --------------------------------------------------------------------------------

/** The chart's sizes, in px, as drawn: the request bars above, the context below, on one
 * time axis, with the words for each band's top at the left and its name at the right.
 * `right` is the least room the band names take after the plot; `gap` is their distance
 * from it, and `margin` what is left after the widest. */
export const SESSION_CHART = { height: 158, left: 46, right: 58, gap: 6, margin: 2, barTop: 8, barBase: 50,
                               contextTop: 78, contextBase: 136, labels: 152, barWidth: 3 };

/** A chart's sizes, in px: `SESSION_CHART`'s, or a taller set a tab of its own draws. */
export type ChartShape = typeof SESSION_CHART;

/** The scales two charts share when they are drawn side by side: the seconds the time
 * axis spans from each one's first request, the tallest bar's value and the most context. */
export interface ChartScale {
  seconds: number;
  top: number;
  context: number;
}

/** The band name under the bars' axis. */
export const BARS_NAME = "a request";
/** The band name at the window's level. */
export const WINDOW_NAME = "window";

/** The width in px a word of the chart's text takes, as the page draws it. */
export type TextWidth = (text: string) => number;

export interface SessionChart {
  /** The sizes it is drawn at. */
  shape: ChartShape;
  width: number;
  /** Where the plot ends; the band names sit `SESSION_CHART.gap` after it. */
  end: number;
  aria: string;
  /** The tallest bar's value, at the top of the bars. */
  top: string;
  bars: { n: number; x: number; y: number; height: number; width: number; dearest: boolean }[];
  /** A column per request that gives its readout on hover. */
  hits: { n: number; x: number; width: number; title: string }[];
  /** The window each request ran against, stepping where it changes; the last level and
   * its size at the left. Null when no request knows its window. */
  window: { d: string; y: number; words: string } | null;
  /** The context band's top value at its left, where no window line stands for it: on a
   * shared scale whose top is under the window. */
  ceiling: { y: number; words: string } | null;
  line: string;
  /** The last request's context, its size at the right. */
  dot: { x: number; y: number; words: string } | null;
  /** The start of each turn, with two turns or more. */
  turns: number[];
  /** The session's own restart marks within the context band, a line each across the
   * plot: its level, its words at the right (`1× 116k`, `2× mark 279k`) at `labelY`, kept
   * clear of the other words there, and `warn` for the 2× mark. */
  marks: { mark: string; y: number; words: string; labelY: number; warn: boolean }[];
  /** Where the context last went over the highest mark its last request is at or over, and
   * `passed 2×` naming that mark, its words ending before the point, or after it where
   * they would pass the chart's left edge; null with none passed. */
  crossing: { x: number; y: number; words: string; warn: boolean; anchor: "start" | "end"; labelX: number } | null;
  compactions: { x: number; title: string; label: string; anchor: "start" | "end"; labelX: number }[];
  labels: { x: number; text: string; anchor: "start" | "middle" | "end" }[];
}

/**
 * The opened session's chart: a bar per request, its cost or its tokens as the page's
 * measure says, the dearest in the text colour; under it the context each request sent
 * against the window. Requests sit at their times, or one per column when a time is
 * missing. Null with no request. `textWidth` measures the words placed after the plot,
 * so the plot ends where the widest of them still fits, and a compaction's word turns to
 * end at its line where it would pass the plot's end.
 *
 * With `scale` the chart is one of two on shared scales: its time axis is hours since its
 * own first request, `0 h` to the scale's span; its bars are measured against the scale's
 * top and its context against the scale's context, and the window line is drawn only
 * where it is under that.
 *
 * `marks` are the session's own restart marks: each within the context band is a line
 * across the plot, and the crossing of the highest one the last request is at or over is
 * marked `passed 2×` where the context last went over it.
 */
export function sessionChart(report: Report<RequestRow, RequestsTotal>, measure: "cost" | "tokens", width: number,
                             textWidth: TextWidth, today: string | null, clock: Clock = LOCAL,
                             shape: ChartShape = SESSION_CHART, scale: ChartScale | null = null,
                             marks: readonly SessionMark[] = []): SessionChart | null {
  const rows = report.rows;
  if (rows.length === 0) return null;
  const S = shape;
  const left = S.left;
  // The context band reaches the window, or the largest context when that is over it.
  const shown = rows.map((row) => (row.context !== null && !row.synthetic ? row.context : null));
  const levels = rows.map((row) => (row.window !== null && row.window > 0
    && (scale === null || row.window <= scale.context) ? row.window : null));
  const windows = levels.filter((w): w is number => w !== null);
  const windowSize = windows.length ? windows[windows.length - 1] : null;
  let lastShown = -1;
  shown.forEach((c, i) => { if (c !== null) lastShown = i; });
  const lastWords = lastShown < 0 ? null : kWords(shown[lastShown] as number);
  const most = Math.max(...windows, ...shown.map((c) => c ?? 0), scale?.context ?? 0);
  const within = marks.filter((mark) => mark.tokens > 0 && mark.tokens <= most);
  const markWords = within.map((mark) => `${markName(mark.mark)}${mark.mark === LAST_MARK ? " mark" : ""} ${kWords(mark.tokens)}`);
  const after = [BARS_NAME, ...(windowSize === null ? [] : [WINDOW_NAME]), ...(lastWords === null ? [] : [lastWords]),
                 ...markWords];
  const right = Math.max(S.right, S.gap + Math.max(...after.map(textWidth)) + S.margin);
  const end = Math.max(left + 40, width - right);
  const span = end - left;
  const times = rows.map((row) => row.ts);
  const t0 = Math.min(...times.map((ts) => ts ?? Infinity));
  const t1 = Math.max(...times.map((ts) => ts ?? -Infinity));
  const timed = times.every((ts) => ts !== null) && (t1 > t0 || (scale !== null && scale.seconds > 0));
  const across = scale === null ? t1 - t0 : Math.max(scale.seconds, t1 - t0);
  const xs = rows.map((row, i) => (timed ? left + (((row.ts as number) - t0) / across) * span
    : left + (rows.length === 1 ? span / 2 : (i / (rows.length - 1)) * span)));
  const value = (row: RequestRow): number => (measure === "cost" ? Math.max(0, row.cost ?? 0)
    : REQUEST_CLASSES.reduce((sum, [key]) => sum + Math.max(0, row[key]), 0));
  const values = rows.map(value);
  const own = Math.max(...values);
  const top = scale === null ? own : Math.max(scale.top, own);
  const barWidth = Math.min(S.barWidth, Math.max(1, (span / rows.length) * 0.8));
  const dearest = own > 0 ? values.indexOf(own) : -1;
  const bars = rows.map((row, i) => {
    const height = top > 0 ? (values[i] / top) * (S.barBase - S.barTop) : 0;
    return { n: row.n, x: xs[i] - barWidth / 2, y: S.barBase - height, height, width: barWidth, dearest: i === dearest };
  });
  const gap = rows.length > 1 ? Math.max(4, Math.min(24, span / rows.length)) : 24;
  const hits = rows.map((row, i) => ({ n: row.n, x: xs[i] - gap / 2, width: gap, title: readout(row) }));
  const cy = (tokens: number): number => S.contextBase - (most > 0 ? (tokens / most) : 0) * (S.contextBase - S.contextTop);
  let windowLine = "";
  let level: number | null = null;
  levels.forEach((w, i) => {
    const x0 = i === 0 ? left : (xs[i - 1] + xs[i]) / 2;
    const x1 = i === rows.length - 1 ? end : (xs[i] + xs[i + 1]) / 2;
    if (w === null) {
      level = null;
      return;
    }
    const y = round(cy(w) + 0.5);
    windowLine += level === null ? `M${round(x0)},${y}` : w !== level ? `V${y}` : "";
    windowLine += `H${round(x1)}`;
    level = w;
  });
  let line = "";
  let drawing = false;
  shown.forEach((c, i) => {
    if (c === null) {
      drawing = false;
      return;
    }
    line += `${drawing ? "L" : "M"}${round(xs[i])},${round(cy(c))}`;
    drawing = true;
  });
  const dot = lastWords === null ? null : { x: xs[lastShown], y: cy(shown[lastShown] as number), words: lastWords };
  const taken = [...(windowSize === null ? [] : [round(cy(windowSize))]), ...(dot === null ? [] : [dot.y])];
  const markLines = within.map((mark, i) => {
    const y = round(cy(mark.tokens) + 0.5);
    const labelY = clearOf(y, taken, S.contextTop - 4, S.contextBase + 4);
    taken.push(labelY);
    return { mark: mark.mark, y, words: markWords[i], labelY, warn: mark.mark === LAST_MARK };
  });
  const passed = lastShown < 0 ? null : highestPassed(marks, shown[lastShown]);
  let crossing: SessionChart["crossing"] = null;
  if (passed !== null) {
    // The run of requests at or over the mark that the last one ends: where it starts.
    let at = lastShown;
    for (let i = lastShown - 1; i >= 0; i -= 1) {
      const c = shown[i];
      if (c === null) continue;
      if (c < passed.tokens) break;
      at = i;
    }
    const x = round(xs[at]);
    const words = `passed ${markName(passed.mark)}`;
    const fits = x - 6 - textWidth(words) >= 0;
    crossing = { x, y: round(cy(shown[at] as number)), words, warn: passed.mark === LAST_MARK,
                 anchor: fits ? "end" : "start", labelX: fits ? x - 6 : x + 6 };
  }
  const turns = (report.total.turns ?? 0) >= 2
    ? rows.flatMap((row, i) => (row.turn_start && i > 0 ? [round((xs[i - 1] + xs[i]) / 2)] : [])) : [];
  const at = (n: number): number => {
    const i = rows.findIndex((row) => row.n === n);
    if (i < 0) return n <= 0 ? left : end;
    return i + 1 < rows.length ? (xs[i] + xs[i + 1]) / 2 : Math.min(end, xs[i] + 3);
  };
  const compactions = report.total.marks.map((mark) => {
    const label = mark.trigger ? `compaction (${mark.trigger})` : "compaction";
    const x = round(mark.after <= 0 ? left : at(mark.after));
    const before = mark.pre_tokens === null ? "" : `, ${mark.pre_tokens.toLocaleString("en-US")} tokens before`;
    const fits = x + 3 + textWidth(label) <= end;
    return { x, label, title: `${label}${before}${mark.ts === null ? "" : ` at ${whenWord(mark.ts, today, clock)}`}`,
             anchor: fits ? "start" as const : "end" as const, labelX: fits ? x + 3 : x - 3 };
  });
  return {
    shape, width, end, aria: measure === "cost" ? "Cost of each request, and the context each one sent, over the session"
      : "Tokens of each request, and the context each one sent, over the session",
    top: measure === "cost" ? fmtCost(top) : kWords(top),
    bars, hits,
    window: windowSize === null ? null : { d: windowLine, y: round(cy(windowSize)), words: kWords(windowSize) },
    ceiling: scale === null || windowSize !== null || !(most > 0) ? null : { y: round(cy(most)), words: kWords(most) },
    line, dot, turns, marks: markLines, crossing, compactions,
    labels: !timed ? [] : scale === null ? timeLabels(t0, t1, left, end, today, clock) : hourLabels(across, left, end),
  };
}

/** The words' height on the chart, in px: a word's level kept at least this far from another's. */
const WORD_GAP = 11;

/** The level nearest `y` that is at least `WORD_GAP` from every level of `taken`, within
 * `low` to `high`; `y` itself when none is. */
function clearOf(y: number, taken: readonly number[], low: number, high: number): number {
  const free = (at: number): boolean => taken.every((other) => Math.abs(other - at) >= WORD_GAP);
  if (free(y)) return y;
  let best: number | null = null;
  for (let at = low; at <= high; at += 0.5) {
    if (free(at) && (best === null || Math.abs(at - y) < Math.abs(best - y))) best = at;
  }
  return best === null ? y : round(best);
}

/** A shared time axis' words: `0 h` at its start, then every hour, or every second hour
 * past six, up to the span. */
function hourLabels(seconds: number, left: number, end: number): SessionChart["labels"] {
  const hours = Math.max(1, Math.ceil(seconds / 3600 - 1e-9));
  const step = hours <= 6 ? 1 : hours <= 12 ? 2 : Math.ceil(hours / 6);
  const out: SessionChart["labels"] = [];
  for (let h = 0; h * 3600 <= seconds + 1e-9; h += step) {
    out.push({ x: round(left + ((h * 3600) / seconds) * (end - left)), text: `${h} h`,
               anchor: h === 0 ? "start" : "middle" });
  }
  return out;
}

/** The time axis' words: the first and last request's times at its ends, and whole hours
 * between where they fit. */
function timeLabels(t0: number, t1: number, left: number, end: number, today: string | null,
                    clock: Clock): SessionChart["labels"] {
  const x = (at: number): number => left + ((at - t0) / (t1 - t0)) * (end - left);
  const named = dayPart(t0, today, clock) !== null || dayPart(t1, today, clock) !== null;
  const out: SessionChart["labels"] = [
    { x: round(left), text: whenWord(t0, today, clock, named), anchor: "start" },
    { x: round(end), text: clock.day(t0) === clock.day(t1) ? clock.time(t1) : whenWord(t1, today, clock, named),
      anchor: "end" },
  ];
  if (t1 - t0 > 2 * 86_400) return out;
  const hours: number[] = [];
  for (let at = Math.ceil(t0 / 900) * 900; at < t1; at += 900) if (/:00(?!\d)/.test(clock.time(at))) hours.push(at);
  const room = 56;
  for (const step of [1, 2, 3, 4, 6, 12, 24]) {
    const picked = hours.filter((_, i) => i % step === 0)
      .filter((at) => x(at) - left >= room && end - x(at) >= room);
    const apart = picked.every((at, i) => i === 0 || x(at) - x(picked[i - 1]) >= room);
    if (picked.length <= 3 && apart) {
      out.splice(1, 0, ...picked.map((at) => ({ x: round(x(at)), text: clock.time(at), anchor: "middle" as const })));
      break;
    }
  }
  return out;
}

function round(n: number): number {
  return Math.round(n * 10) / 10;
}
