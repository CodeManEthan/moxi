// What a session's page draws over its thread, worked out with no DOM, no Lit and no
// request so the Node tests can read it: the session's name, where it runs, and its facts.
//
// The name is the one comms bound to the session's id, while bound or since: comms'
// `/api/name-of` answers each span the session held a name in, newest first, and the page
// heads with the newest. A session comms never bound, or whose spans comms no longer
// keeps, has no comms name; its head is the name the list gives it (`rowName`), sessions'
// own, and nothing that hangs on a name (mail, rounds, the message box) is drawn for it.
// No other name stands in: a launch's identity is not comms' word that the name reached
// this session.
//
// Each fact comes from the module that holds it, read only where that module is
// installed, and a fact whose read failed or that its module doesn't give is left out:
//
// - `Session`: the harness and model (sessions' row), the effort a running launch runs at
//   (launcher), when it started (sessions), and its cost and context so far (usage).
// - `Cache`: a running launch's cache fact (launcher), else cache's clock for the session.
// - where it runs: a running launch's where (launcher), else the folder's last segment.
// - `Now`: turns' words for the session's turn, then its open questions (rounds), which
//   never block it; the foot's `<name> is working…` while a turn is open (turns).
// - `Mail from`: who mailed the name in the newest span and what it sent (comms'
//   `/api/senders`), and the mail waiting for it (comms' roster) as `N held`.
// - the dock's Background strip: the agents turns lists as busy.
//
// Every string here goes into the page as text.

import type { SessionAnswer } from "./list-feed.ts";
import { dayWords, lastSegment, LOCAL } from "./list.ts";
import type { Zone } from "./list.ts";
import { clockLine, launchedLine } from "./clocks.ts";
import type { CacheLine, ClockRow } from "./clocks.ts";
import { runningRead, whereText } from "./running.ts";
import type { RunningEntry } from "./running.ts";
import { fmtCount } from "./views.ts";
import { isBusy, nowLine } from "./live.ts";
import type { Live, LiveSession } from "./live.ts";

// -- comms' name ---------------------------------------------------------------------------

/** One span the session held a name in: the name as comms qualifies it, and from when to
 * when, epoch seconds; `until` is null while the name is still bound to the session. */
export interface Span {
  qualified: string;
  from: number;
  until: number | null;
}

/** comms' read of the names bound to `session`, relative to comms' page. */
export function nameOfPath(session: string): string {
  return `api/name-of?${new URLSearchParams({ session })}`;
}

const isRow = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);

/** The spans of an `/api/name-of` answer, newest first; null for an answer that isn't
 * one or whose state is not `up`, which gives the page no name. */
export function parseSpans(data: unknown): Span[] | null {
  if (!isRow(data) || data.state !== "up" || !Array.isArray(data.spans)) return null;
  const spans: Span[] = [];
  for (const item of data.spans) {
    if (!isRow(item) || typeof item.qualified !== "string" || item.qualified === "" || !finite(item.from)) return null;
    if (item.until !== null && !finite(item.until)) return null;
    spans.push({ qualified: item.qualified, from: item.from, until: item.until as number | null });
  }
  return spans.sort((a, b) => b.from - a.from);
}

/** The session's name: the newest span's, and whether the name is bound to the session
 * now (its span is still open); null for a session comms holds no span of. */
export function nameOf(spans: readonly Span[] | null): { name: string; bound: boolean } | null {
  const newest = spans?.[0];
  return newest === undefined ? null : { name: newest.qualified, bound: newest.until === null };
}

// -- launcher, usage and cache ------------------------------------------------------------

/** A running launch as the page reads it: launcher's entry, with the model and effort it
 * runs at where launcher says them. */
export type Launch = RunningEntry & { model?: string | null; effort?: string | null };

/** The running launches of launcher's `/api/running` answer or topic value, each with
 * its model and effort; null for an answer that gives none (a failed read, launcher gone). */
export function launchesOf(answer: { status: number; data: unknown }): Launch[] | null {
  const read = runningRead(answer);
  if (read === null || read.value === null) return null;
  const raw = isRow(answer.data) && Array.isArray(answer.data.sessions) ? answer.data.sessions.filter(isRow) : [];
  const word = (value: unknown): string | null => (typeof value === "string" && value !== "" ? value : null);
  return read.value.sessions.map((entry) => {
    const own = raw.find((item) => item.request_id === entry.request_id);
    return { ...entry, model: word(own?.model), effort: word(own?.effort) };
  });
}

/** The running launch that holds `session`, or null. */
export function launchOf(entries: readonly Launch[] | null, harness: string, session: string): Launch | null {
  return entries?.find((entry) => entry.session_id === session && entry.harness === harness) ?? null;
}

/** What usage says of one session: its cost so far in dollars (null where nothing in it
 * could be priced) and its context, the tokens in it now and the model's window. */
export interface UsageFacts {
  cost: number | null;
  tokens: number | null;
  window: number | null;
}

/** usage's read of one session, relative to usage's page. */
export function usagePath(harness: string, session: string): string {
  return `api/session?${new URLSearchParams({ session, harness })}`;
}

/** usage's `/api/session` answer as the page shows it; null for one that isn't one. */
export function parseUsage(data: unknown): UsageFacts | null {
  if (!isRow(data) || !isRow(data.total)) return null;
  const cost = finite(data.total.cost) ? data.total.cost : null;
  const context = isRow(data.context) ? data.context : null;
  return {
    cost,
    tokens: context !== null && finite(context.tokens) ? context.tokens : null,
    window: context !== null && finite(context.window) ? context.window : null,
  };
}

/** `$4.12`: a cost in dollars, to the cent, or under a cent as `<$0.01`. */
export function dollars(cost: number): string {
  return cost > 0 && cost < 0.005 ? "<$0.01" : `$${cost.toFixed(2)}`;
}

/** `$4.12 · context 61,200 of 200,000 tokens`; each part only where usage says it, null
 * with neither. */
export function usageWords(usage: UsageFacts | null): string | null {
  if (usage === null) return null;
  const parts: string[] = [];
  if (usage.cost !== null) parts.push(dollars(usage.cost));
  if (usage.tokens !== null) {
    parts.push(usage.window !== null ? `context ${fmtCount(usage.tokens)} of ${fmtCount(usage.window)} tokens`
      : `context ${fmtCount(usage.tokens)} tokens`);
  }
  return parts.length ? parts.join(" · ") : null;
}

// -- the head ------------------------------------------------------------------------------

/** What the page's head draws. A null is a piece left out. */
export interface Head {
  /** The name comms bound, else the list's name for the session. */
  name: string;
  /** Whether `name` is comms' name. */
  bound: { now: boolean } | null;
  /** Dim, after the name: `slot 2 · moxi`, else the folder's last segment. */
  where: string | null;
  /** `claude · claude-opus-5 · effort high · started today 07:40`. */
  session: string | null;
  /** `$4.12 · context 61,200 of 200,000 tokens`. */
  usage: string | null;
}

/** The facts the head is drawn from; null for each that was not read. */
export interface HeadFacts {
  answer: SessionAnswer;
  spans: readonly Span[] | null;
  launch: Launch | null;
  usage: UsageFacts | null;
}

/**
 * The head of a session's page. `fallback` is the list's name for the session
 * (`rowName`), drawn where comms holds no name for it, with its own where.
 */
export function headOf({ answer, spans, launch, usage }: HeadFacts, fallback: { name: string; where: string | null },
                       zone: Zone = LOCAL): Head {
  const named = nameOf(spans);
  const folder = typeof answer.folder === "string" && answer.folder !== "" ? lastSegment(answer.folder) : null;
  const where = launch !== null ? whereText(launch.where) || folder : named !== null ? folder : fallback.where;
  const parts = [answer.harness];
  const model = launch?.model ?? answer.model;
  if (typeof model === "string" && model !== "") parts.push(model);
  if (typeof launch?.effort === "string" && launch.effort !== "") parts.push(`effort ${launch.effort}`);
  if (typeof answer.started === "number") {
    parts.push(`started ${dayWords(zone.day(answer.started), answer.today)} ${zone.clock(answer.started)}`);
  }
  return {
    name: named?.name ?? fallback.name,
    bound: named !== null ? { now: named.bound } : null,
    where,
    session: parts.join(" · "),
    usage: usageWords(usage),
  };
}

/** The `Cache` line: a running launch's cache fact (launcher), else cache's clock for the
 * session; null with neither. */
export function cacheOf(launch: RunningEntry | null, clock: ClockRow | null, now: number,
                        when: (at: number) => string): CacheLine | null {
  const launched = launch !== null ? launchedLine(launch, when) : null;
  if (launched !== null) return launched;
  return clock !== null ? clockLine(clock, now, when) : null;
}

// -- turns' Now, rounds' questions and the busy agents --------------------------------------

/** The one session turns' sessions read holds under `session`; null for none, or for an
 * id two of them carry (turns' panel pairs neither). */
export function liveOf(live: Live | null, session: string): LiveSession | null {
  const found = live?.sessions.filter((one) => one.session_id === session) ?? [];
  return found.length === 1 ? found[0] : null;
}

/** What marks a turn's start or end in a session turns reads: its turn number and whether
 * a turn is open; null where turns read no facts. */
export function turnMark(session: LiveSession | null): string | null {
  const facts = session?.facts ?? null;
  return facts === null ? null : `${facts.turn_number}:${facts.turn_open ? "open" : "idle"}`;
}

/** `1 question open, not blocking`; null with none. */
export function questionsWords(count: number): string | null {
  if (count <= 0) return null;
  return `${count === 1 ? "1 question" : `${count} questions`} open, not blocking`;
}

/** The `Now` line: turns' words for the session (`working on turn 2 since 14:29`, `idle
 * since 14:31 · turn 2`), then its open questions, which never block it; null with
 * neither. */
export function nowWords(session: LiveSession | null, questions: number, when: (at: number) => string): string | null {
  const parts = [session !== null ? nowLine(session, when) : null, questionsWords(questions)]
    .filter((part): part is string => part !== null);
  return parts.length ? parts.join(" · ") : null;
}

/** The foot of a working session's thread: `builder-1@atlas is working…`; null while no
 * turn is open. */
export function workingWords(session: LiveSession | null, name: string): string | null {
  return session?.facts?.turn_open === true ? `${name} is working…` : null;
}

/** One busy subagent, teammate or shell of the session, as the dock's Background strip
 * draws it. */
export interface BusyAgent {
  id: string;
  kind: string;
  what: string | null;
  state: string;
}

/** The session's busy agents, as turns lists them; none where turns lists none. */
export function busyOf(session: LiveSession | null): BusyAgent[] {
  return (session?.agents?.entries ?? []).filter(isBusy)
    .map((agent) => ({ id: agent.id, kind: agent.kind, what: agent.description, state: agent.state }));
}

// -- comms' senders and held mail -----------------------------------------------------------

/** One author of messages into the name, with how many and the newest one's time. */
export interface Sender {
  qualified: string;
  count: number;
  at: number;
}

/** comms' count of who mailed the name in a span. */
export interface Senders {
  senders: Sender[];
  sent: number;
}

/** comms' read of who mailed `name` in `span` (whole seconds, both ends kept), relative to
 * comms' page; an open span reads to now. */
export function sendersPath(span: Span): string {
  const query = new URLSearchParams({ name: span.qualified, since: String(Math.floor(span.from)) });
  if (span.until !== null) query.set("until", String(Math.ceil(span.until)));
  return `api/senders?${query}`;
}

/** A `/api/senders` answer; null for one that isn't one or whose state is not `up`. */
export function parseSenders(data: unknown): Senders | null {
  if (!isRow(data) || data.state !== "up" || !Array.isArray(data.senders) || !finite(data.sent)) return null;
  const senders: Sender[] = [];
  for (const item of data.senders) {
    if (!isRow(item) || typeof item.qualified !== "string" || !finite(item.count) || !finite(item.at)) return null;
    senders.push({ qualified: item.qualified, count: item.count, at: item.at });
  }
  return { senders, sent: data.sent };
}

/** comms' roster read, relative to comms' page, and its topic. */
export const ROSTER_PATH = "api/roster";
export const ROSTER_TOPIC = "roster";

/** What comms' roster says of one name: the session its live row holds (null for none)
 * and how many messages wait for it. */
export interface Rostered {
  session: string | null;
  waiting: number;
}

/** What a roster answer or topic value says of `name`; null for one that isn't one or
 * whose state is not `up`. */
export function rosteredOf(data: unknown, name: string): Rostered | null {
  if (!isRow(data) || data.state !== "up" || !Array.isArray(data.rows) || !Array.isArray(data.waiting)) return null;
  const row = data.rows.filter(isRow).find((one) => one.qualified === name && one.live === true);
  const waiting = data.waiting.filter(isRow).find((one) => one.qualified === name);
  return {
    session: typeof row?.session_id === "string" ? row.session_id : null,
    waiting: finite(waiting?.count) ? waiting.count : 0,
  };
}

/** `1 held`: the mail waiting for the name; null with none. */
export function heldWords(rostered: Rostered | null): string | null {
  return rostered !== null && rostered.waiting > 0 ? `${rostered.waiting} held` : null;
}

/** The senders whose count rose from `before` to `after`. */
export function risen(before: Senders | null, after: Senders): string[] {
  if (before === null) return [];
  const was = new Map(before.senders.map((one) => [one.qualified, one.count]));
  return after.senders.filter((one) => one.count > (was.get(one.qualified) ?? 0)).map((one) => one.qualified);
}
