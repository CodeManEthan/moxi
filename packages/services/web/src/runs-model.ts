// Sessions a row's runs launched, worked out with no DOM so the Node tests can drive it.
// The desk reads launcher's `/api/run-sessions` once for the whole list, then usage's
// `/api/sessions` only when a launch names a session. The phone reads neither.
//
// Launcher's answer is the last seven days, newest first, both ends included at the
// moment launcher reads. usage's `until` leaves a time out, so the page asks until one
// second later and takes `since` seven days before it asks. A launch counts for a row
// when its `run_unit` is that row's id. A row shows none of this when it does not launch
// sessions, and an adopted timer on macOS or Windows shows none: its runs are not recorded.

import { epochOf } from "./facts.ts";

/** The route launcher's recent launches are read from, relative to its page. */
export const RUN_SESSIONS_PATH = "api/run-sessions";
/** The route usage's sessions are read from, relative to its page. */
export const USAGE_SESSIONS_PATH = "api/sessions";
/** How many sessions one usage read asks for. usage allows no more. */
export const USAGE_TOP = 500;
/** The days launcher's read covers. */
export const WINDOW_DAYS = 7;
const WINDOW_MS = WINDOW_DAYS * 24 * 60 * 60 * 1000;
/** usage's `until` excludes a time, so the ask runs this far past the moment it is made. */
const UNTIL_PAST_MS = 1000;

/** One launch from launcher, newest first once parsed. A launch with no name is left out. */
export interface Launch {
  runUnit: string;
  /** When it started, epoch seconds. */
  started: number;
  name: string;
  harness: string | null;
  sessionId: string | null;
}

/** One session's cost from usage. `complete` is false when usage says the figure is not
 * finished. */
export interface SessionSum {
  harness: string;
  sessionId: string;
  cost: number | null;
  complete: boolean;
}

/** One page of usage's `/api/sessions`. */
export interface UsagePage {
  rows: SessionSum[];
  /** How many sessions come after this page. */
  more: number;
}

/** What the closed row adds under its state fact. */
export interface ClosedLaunch {
  /** `last started`. */
  lead: string;
  name: string;
  /** The session's page, when sessions is installed and the launch names one. */
  link: { text: string; module: string; route: string } | null;
  /** ` · $0.60 this week`, or empty when the sum is not shown. */
  cost: string;
}

/** The session a run launched, when one falls in the run. */
export interface RunLaunch {
  name: string;
  link: { text: string; module: string; route: string } | null;
  /** `, and N more`, or empty when the run launched one session. */
  tail: string;
}

/** A run's start and length. `seconds` null means the run has not ended. */
export interface RunSpan {
  at: string | null;
  seconds: number | null;
}

/** The row fields this file reads. */
export interface LaunchRow {
  id: string;
  kind: string;
  form: string;
  platform: string | null;
  launches_session: boolean;
  since: string | null;
  last_run: { at: string | null } | null;
}

type Obj = Record<string, unknown>;

const isObj = (value: unknown): value is Obj =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const text = (value: unknown): string | null =>
  (typeof value === "string" && value.trim() !== "" ? value.trim() : null);

/** Adopted timers on these platforms have no recorded runs. */
const NO_GATE = new Set(["darwin", "win32"]);

/** Whether the row shows a launched session. An adopted timer on macOS or Windows does not. */
export function showsLaunchFacts(row: LaunchRow): boolean {
  if (!row.launches_session) return false;
  return !(row.form === "adopted" && row.platform !== null && NO_GATE.has(row.platform));
}

/** The marked rows' newest runs, so a list that still holds the same ones is not read again.
 * A timer's is its last run; a daemon's is when it started. */
export function newestRunKey(rows: readonly LaunchRow[]): string {
  const parts: string[] = [];
  for (const row of rows) {
    if (!showsLaunchFacts(row)) continue;
    const at = row.kind === "timer" ? row.last_run?.at ?? "" : row.since ?? "";
    parts.push(`${row.id}\t${at}`);
  }
  parts.sort();
  return parts.join("\n");
}

/** The launches in launcher's `/api/run-sessions`, newest first. Null when `data` is not
 * that answer. A launch with no unit, no name or no readable start is left out. */
export function parseLaunches(data: unknown): Launch[] | null {
  if (!isObj(data) || !Array.isArray(data.sessions)) return null;
  const launches: Launch[] = [];
  for (const entry of data.sessions) {
    if (!isObj(entry)) continue;
    const runUnit = text(entry.run_unit);
    const name = text(entry.name);
    const startedAt = text(entry.started_at);
    const started = startedAt === null ? null : epochOf(startedAt);
    if (runUnit === null || name === null || started === null) continue;
    launches.push({
      runUnit, name, started,
      harness: text(entry.harness),
      sessionId: text(entry.session_id),
    });
  }
  launches.sort((a, b) => b.started - a.started);
  return launches;
}

/** `harness/session`, the key usage's rows are matched by. */
export function sessionKey(harness: string, sessionId: string): string {
  return `${harness}/${sessionId}`;
}

/** The sessions page's route for a launch, each part percent-encoded. */
export function sessionRoute(harness: string, sessionId: string): string {
  return `${encodeURIComponent(harness)}/${encodeURIComponent(sessionId)}`;
}

/** The sessions whose costs the list needs: each launch of a marked row that names one. */
export function wantedSessions(launches: readonly Launch[], marked: ReadonlySet<string>): Set<string> {
  const wanted = new Set<string>();
  for (const launch of launches) {
    if (!marked.has(launch.runUnit) || launch.harness === null || launch.sessionId === null) continue;
    wanted.add(sessionKey(launch.harness, launch.sessionId));
  }
  return wanted;
}

/** The seven days the page asks usage for, at `nowMs`. `since` is included; `until` is
 * one second later than `nowMs`, so the moment of the ask falls inside usage's range. */
export function usageWindow(nowMs: number): { since: string; until: string } {
  return {
    since: new Date(nowMs - WINDOW_MS).toISOString(), // noqa: MX7 -- a query value for usage's route
    until: new Date(nowMs + UNTIL_PAST_MS).toISOString(), // noqa: MX7 -- a query value for usage's route
  };
}

/** usage's `/api/sessions` for one page of the window. */
export function usagePath(since: string, until: string, skip: number): string {
  const query = new URLSearchParams({
    since, until, top: String(USAGE_TOP), skip: String(skip),
  });
  return `${USAGE_SESSIONS_PATH}?${query}`;
}

/** One page of usage's `/api/sessions`. Null when `data` is not that answer. A row with
 * no harness or session is left out. A missing `complete` counts as finished, which is
 * usage's own default. */
export function parseUsagePage(data: unknown): UsagePage | null {
  if (!isObj(data) || !Array.isArray(data.rows) || typeof data.more !== "number") return null;
  const rows: SessionSum[] = [];
  for (const entry of data.rows) {
    if (!isObj(entry)) continue;
    const harness = text(entry.harness);
    const sessionId = text(entry.session_id);
    if (harness === null || sessionId === null) continue;
    const cost = typeof entry.cost === "number" && Number.isFinite(entry.cost) ? entry.cost : null;
    rows.push({ harness, sessionId, cost, complete: entry.complete !== false });
  }
  return { rows, more: data.more };
}

/** The next `skip`, or null when `found` holds every wanted session, the pages have
 * ended, or this page was empty. `found` already includes this page's wanted rows. */
export function nextUsageSkip(skip: number, page: UsagePage, wanted: ReadonlySet<string>,
                              found: ReadonlySet<string>): number | null {
  if ([...wanted].every((key) => found.has(key))) return null;
  if (page.more <= 0 || page.rows.length === 0) return null;
  const next = skip + page.rows.length;
  return next > skip ? next : null;
}

/** Dollars, as usage shows them: `$12.34`, `<$0.01`, `$1,234`. */
export function moneyWords(cost: number): string {
  if (cost === 0) return "$0.00";
  if (cost > 0 && cost < 0.01) return "<$0.01";
  if (cost >= 1000) return `$${Math.round(cost).toLocaleString("en-US")}`;
  return `$${cost.toFixed(2)}`;
}

/** The sessions a row's launches name, each once. */
function priced(mine: readonly Launch[], costs: ReadonlyMap<string, SessionSum>): number | null {
  const seen = new Set<string>();
  let sum = 0;
  for (const launch of mine) {
    if (launch.harness === null || launch.sessionId === null) return null;
    const key = sessionKey(launch.harness, launch.sessionId);
    if (seen.has(key)) continue;
    seen.add(key);
    const row = costs.get(key);
    if (row === undefined || !row.complete || row.cost === null) return null;
    sum += row.cost;
  }
  return seen.size === 0 ? null : sum;
}

function sessionLink(launch: Launch, sessionsInstalled: boolean): ClosedLaunch["link"] {
  if (!sessionsInstalled || launch.harness === null || launch.sessionId === null) return null;
  return { text: launch.name, module: "sessions", route: sessionRoute(launch.harness, launch.sessionId) };
}

/** The closed row's second line, or null when this row shows no launch. `costs` null
 * means usage was not read or did not answer: the name is shown and the sum is not.
 * The sum is shown only when every launch of the row names a session whose cost is known. */
export function closedLaunch(row: LaunchRow, launches: readonly Launch[],
                             costs: ReadonlyMap<string, SessionSum> | null,
                             sessionsInstalled: boolean): ClosedLaunch | null {
  if (!showsLaunchFacts(row)) return null;
  const mine = launches.filter((launch) => launch.runUnit === row.id).sort((a, b) => b.started - a.started);
  const newest = mine[0];
  if (newest === undefined) return null;
  const sum = costs === null ? null : priced(mine, costs);
  return {
    lead: "last started",
    name: newest.name,
    link: sessionLink(newest, sessionsInstalled),
    cost: sum === null ? "" : ` · ${moneyWords(sum)} this week`,
  };
}

/** The session launched during `run`, the newest when there are several, or null when
 * none falls in the run. The gate truncates the start to a whole second, so a finished
 * run can end up to a second later than the recorded start plus its duration. The next
 * run's start belongs to that run. */
export function runLaunch(run: RunSpan, launches: readonly Launch[],
                          sessionsInstalled: boolean, nextAt: string | null = null): RunLaunch | null {
  const start = epochOf(run.at);
  if (start === null) return null;
  const next = epochOf(nextAt) ?? Infinity;
  const end = run.seconds === null ? next : Math.min(start + run.seconds + 1, next);
  const inside = launches.filter((launch) => launch.started >= start && launch.started < end)
    .sort((a, b) => b.started - a.started);
  const newest = inside[0];
  if (newest === undefined) return null;
  const more = inside.length - 1;
  return {
    name: newest.name,
    link: sessionLink(newest, sessionsInstalled),
    tail: more > 0 ? `, and ${more} more` : "",
  };
}
