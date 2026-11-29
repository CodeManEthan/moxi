// What Home's Sessions row says of the launches running now, worked out with no DOM so the
// Node tests can drive it. running.ts draws it.
//
// One entry gives one of three cases. A session that waits on agents, subagents or open
// holds while its cache is warm is `covered` when keep-warm will nudge it before the cache goes cold,
// and `uncovered` when nothing will: that one is loud, wherever its cold time is. Every
// other session is `ordinary`, among them a waiting session whose cache is already cold
// or was not read.
//
// An uncovered session that a press would cover (`coverable`, sent by the server) gets
// the act `Keep warm` at the desk. A press posts the session's request id to
// `KEEP_WARM_PATH` and waits, the button disabled, for the route's answer and the next
// value of `running` after it, or for `PRESS_WAIT_MS`. A refusal's words are the row's
// note until the next value.
//
// The row's line counts the sessions. An uncovered one, closed at the desk, takes the
// line's fact and the count moves to the right end. Opened, the list shows the first four
// in order (uncovered first, the soonest cold first; then the latest activity first) and
// a link to all of them.
//
// Every string here goes into the page as text.

/** Where a running launch runs. `folder` is its directory's last segment, never a path. */
export interface Where {
  target: string;
  slot: string | null;
  project_key: string | null;
  folder: string;
}

/** A running launch's cache: `until` is when a warm one goes cold. */
export interface Cache {
  state: "warm" | "cold";
  until: string | null;
  estimated: boolean;
}

/** What a running launch waits on while its own turn is closed: subagents, else agents it
 * directs, else its open holds. */
export interface Waits {
  kind: "agents" | "subagents" | "holds";
  count: number;
}

/** The latest message in a running launch's session. `text` is null on the phone. */
export interface Activity {
  at: string;
  by: "you" | "agent" | null;
  text: string | null;
}

/** What a press of `Keep warm` would start for a session: at most `cap` nudges in a row. */
export interface Coverable {
  cap: number;
}

/** One launch running now, as `/api/running` and the topic `running` send it. */
export interface RunningEntry {
  request_id: string;
  harness: string;
  session_id: string | null;
  name: string;
  identity: string | null;
  /** The seat preset the launch was made from; null for none. */
  seat: string | null;
  where: Where;
  started_at: string;
  cache: Cache | null;
  waits: Waits | null;
  covered: boolean;
  coverable: Coverable | null;
  activity: Activity | null;
}

/** The value of `/api/running` and of the topic `running`. */
export interface Running {
  state: "up" | "error";
  detail: string | null;
  count: number;
  sessions: RunningEntry[];
}

export type Case = "ordinary" | "covered" | "uncovered";

/** The row's line, as the `detail` of a `moxi-home-row` event. */
export interface RowReport {
  parts: Array<{ text: string; heavy?: boolean }>;
  time?: string;
  needs: number;
  opens: true;
  open?: true;
}

/** What one session's `<moxi-ui-row>` carries: each attribute, null when it is not set. */
export interface RowAttrs {
  name: string;
  where: string | null;
  fact: string | null;
  factHeavy: boolean;
  lead: string | null;
  leadHeavy: boolean;
  time: string | null;
  saidBy: "you" | null;
  rest: string | null;
}

/** Where a link goes: `navigate(module, route)`. */
export interface Place {
  module: string;
  route: string;
}

/** What the route answered a press, as the ui client's `api` gives it: `status` 0 when no
 * answer came, `data` the parsed body. */
export interface Answer {
  status: number;
  data: unknown;
}

/** The presses of `Keep warm` the component waits on, by request id, each true once the
 * route has answered it; and the note each refused one shows, by request id. */
export interface Presses {
  waiting: Readonly<Record<string, boolean>>;
  notes: Readonly<Record<string, string>>;
}

/** The most sessions the opened list shows. */
export const SHOWN = 4;
/** On Home's needs scale: something waits for the user. */
export const WAITING = 20;
/** The route a press of `Keep warm` posts to, relative to the launcher's page. */
export const KEEP_WARM_PATH = "api/keep-warm";
/** How long a pressed `Keep warm` stays disabled at most, in milliseconds. */
export const PRESS_WAIT_MS = 20_000;
/** No press waiting and no note. */
export const NO_PRESSES: Presses = { waiting: {}, notes: {} };

function isTable(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function text(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function parseCache(value: unknown): Cache | null {
  if (!isTable(value) || (value.state !== "warm" && value.state !== "cold")) return null;
  return { state: value.state, until: text(value.until), estimated: value.estimated === true };
}

function parseWaits(value: unknown): Waits | null {
  if (!isTable(value) || (value.kind !== "agents" && value.kind !== "subagents" && value.kind !== "holds")) {
    return null;
  }
  const count = typeof value.count === "number" && Number.isInteger(value.count) ? value.count : 0;
  return count > 0 ? { kind: value.kind, count } : null;
}

function parseCoverable(value: unknown): Coverable | null {
  if (!isTable(value) || typeof value.cap !== "number" || !Number.isInteger(value.cap) || value.cap < 1) return null;
  return { cap: value.cap };
}

function parseActivity(value: unknown): Activity | null {
  if (!isTable(value) || typeof value.at !== "string") return null;
  const by = value.by === "you" || value.by === "agent" ? value.by : null;
  return { at: value.at, by, text: text(value.text) };
}

function parseEntry(value: unknown): RunningEntry | null {
  if (!isTable(value) || typeof value.request_id !== "string" || typeof value.name !== "string") return null;
  const where = isTable(value.where) ? value.where : {};
  return {
    request_id: value.request_id,
    harness: text(value.harness) ?? "",
    session_id: text(value.session_id),
    name: value.name,
    identity: text(value.identity),
    seat: text(value.seat),
    where: { target: text(where.target) ?? "", slot: text(where.slot), project_key: text(where.project_key),
             folder: text(where.folder) ?? "" },
    started_at: text(value.started_at) ?? "",
    cache: parseCache(value.cache),
    waits: parseWaits(value.waits),
    covered: value.covered === true,
    coverable: parseCoverable(value.coverable),
    activity: parseActivity(value.activity),
  };
}

/** The route's or the topic's value, or null for anything else. An entry that is not one
 * is left out. */
export function parseRunning(data: unknown): Running | null {
  if (!isTable(data) || (data.state !== "up" && data.state !== "error") || !Array.isArray(data.sessions)) {
    return null;
  }
  const sessions = data.sessions.map(parseEntry).filter((entry): entry is RunningEntry => entry !== null);
  const count = typeof data.count === "number" && Number.isInteger(data.count) ? data.count : sessions.length;
  return { state: data.state, detail: text(data.detail), count: Math.max(count, sessions.length), sessions };
}

/** `at` as the time of day ui shows; "" when it is no time. */
export function clock(at: string | null): string {
  const when = at === null ? NaN : Date.parse(at);
  if (Number.isNaN(when)) return "";
  return new Date(when).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

/** Which of the three cases `entry` is. */
export function caseOf(entry: RunningEntry): Case {
  if (entry.waits === null || entry.cache === null || entry.cache.state !== "warm") return "ordinary";
  return entry.covered ? "covered" : "uncovered";
}

function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

function waited(waits: Waits): string {
  if (waits.kind === "holds") return plural(waits.count, "open hold", "open holds");
  return waits.kind === "agents" ? plural(waits.count, "agent", "agents") : plural(waits.count, "subagent", "subagents");
}

/** What keeps a covered session warm, after `kept warm while`. */
function working(waits: Waits): string {
  const one = waits.count === 1;
  if (waits.kind === "holds") return `${plural(waits.count, "hold", "holds")} ${one ? "is" : "are"} open`;
  return waits.kind === "agents"
    ? `${plural(waits.count, "agent", "agents")} ${one ? "works" : "work"}`
    : `${plural(waits.count, "subagent", "subagents")} ${one ? "runs" : "run"}`;
}

function estimated(cache: Cache): string {
  return cache.estimated ? ", est." : "";
}

/** `goes cold at HH:MM`, or `goes cold` when the time can't be read. */
function goesCold(cache: Cache): string {
  const at = clock(cache.until);
  return at ? `goes cold at ${at}` : "goes cold";
}

/** The right end of a session's first line, and whether it is heavy; null for none. With
 * `short`, the phone's: the covered case says only `kept warm`. */
export function factOf(entry: RunningEntry, short = false): { text: string; heavy: boolean } | null {
  const cache = entry.cache;
  switch (caseOf(entry)) {
    case "uncovered":
      return { text: `${goesCold(cache as Cache)}${estimated(cache as Cache)}`, heavy: true };
    case "covered": {
      if (short) return { text: "kept warm", heavy: false };
      return { text: `kept warm while ${working(entry.waits as Waits)}`, heavy: false };
    }
    default: {
      if (cache === null) return null;
      if (cache.state === "cold") return { text: "cold", heavy: false };
      const at = clock(cache.until);
      return { text: `${at ? `warm until ${at}` : "warm"}${estimated(cache)}`, heavy: false };
    }
  }
}

/** What leads a session's second line: `waiting on n agents` in the uncovered case only. */
export function leadOf(entry: RunningEntry): string | null {
  return caseOf(entry) === "uncovered" ? `waiting on ${waited(entry.waits as Waits)}` : null;
}

/** How a session runs, as its row says it: `slot N`, `slot`, `terminal` or `headless`. */
export function runsWhere(where: Where): string {
  return where.target === "slot" ? (where.slot ? `slot ${where.slot}` : "slot") : where.target;
}

/** Where a session runs, as its row says it: `runsWhere`, then its project's key, else its
 * folder. */
export function whereText(where: Where): string {
  const place = where.project_key || where.folder;
  return [runsWhere(where), place].filter(Boolean).join(" · ");
}

function stamp(at: string | null): number {
  const when = at === null ? NaN : Date.parse(at);
  return Number.isNaN(when) ? -Infinity : when;
}

/** When a session last did something: its latest message, else when it was launched. */
function lastAt(entry: RunningEntry): number {
  return stamp(entry.activity?.at ?? entry.started_at);
}

/** When an uncovered session goes cold; one with no readable time sorts after the rest. */
function coldAt(entry: RunningEntry): number {
  const at = stamp(entry.cache?.until ?? null);
  return at === -Infinity ? Infinity : at;
}

/** The sessions in the list's order: the uncovered waiting ones first, the soonest cold
 * first; then the rest, the latest activity first, a session with none by when it was
 * launched. Ties keep the order they came in. */
export function ordered(sessions: RunningEntry[]): RunningEntry[] {
  const loud = sessions.filter((entry) => caseOf(entry) === "uncovered");
  const rest = sessions.filter((entry) => caseOf(entry) !== "uncovered");
  return [...loud.sort((a, b) => coldAt(a) - coldAt(b)), ...rest.sort((a, b) => lastAt(b) - lastAt(a))];
}

/** The line Home draws for the row: null when nothing runs (or the read failed, which
 * leaves nothing to count). `desk` is false on the phone, where the row is always open and
 * the count sits beside the label; `open` is whether Home has it opened at the desk. */
export function rowReport(value: Running | null, { desk, open }: { desk: boolean; open: boolean }): RowReport | null {
  if (value === null || value.state !== "up" || value.count === 0) return null;
  const count = `${value.count} running`;
  const loud = ordered(value.sessions).find((entry) => caseOf(entry) === "uncovered");
  const needs = loud ? WAITING : 0;
  if (!desk) return { parts: [], time: count, needs, opens: true, open: true };
  if (loud && !open) {
    return { parts: [{ text: `${loud.identity ?? loud.name} ${goesCold(loud.cache as Cache)}`, heavy: true }],
             time: count, needs, opens: true };
  }
  return { parts: [{ text: count }], needs, opens: true };
}

/** One session's row. At the desk: its name, where, the case's fact and lead, the time of
 * its latest message (else of its launch) and that message, or `launched`. On the phone
 * (`desk` false): its name, the fact cut short, the lead, and where it runs on line two,
 * with no time and no message. */
export function rowAttrs(entry: RunningEntry, desk: boolean): RowAttrs {
  const fact = factOf(entry, !desk);
  const lead = leadOf(entry);
  const base = { name: entry.name, fact: fact?.text ?? null, factHeavy: fact?.heavy ?? false, lead,
                 leadHeavy: lead !== null };
  if (!desk) return { ...base, where: null, time: null, saidBy: null, rest: whereText(entry.where) || null };
  const activity = entry.activity;
  return {
    ...base,
    where: whereText(entry.where) || null,
    time: clock(activity?.at ?? entry.started_at) || null,
    saidBy: activity?.by === "you" ? "you" : null,
    rest: activity ? activity.text || null : "launched",
  };
}

/** The rows the opened list shows: the first `SHOWN` in order. */
export function shownSessions(value: Running | null): RunningEntry[] {
  return value === null ? [] : ordered(value.sessions).slice(0, SHOWN);
}

/** The link under the list. */
export function allLabel(value: Running): string {
  return `All sessions (${value.count})`;
}

/** Where `Open` goes: with sessions installed, the session's transcript on its page, by
 * the route that page takes (`<harness>/<session id>`, each part encoded); else,
 * or for a launch with no session id, the launcher's page. */
export function openPlace(entry: RunningEntry, sessions: boolean): Place {
  if (sessions && entry.session_id) {
    return { module: "sessions", route: [entry.harness, entry.session_id].map(encodeURIComponent).join("/") };
  }
  return { module: "launcher", route: "" };
}

/** Where `All sessions` goes: sessions' list, else the launcher's page. */
export function allPlace(sessions: boolean): Place {
  return sessions ? { module: "sessions", route: "" } : { module: "launcher", route: "" };
}

/** A place as a link's `href`. */
export function hrefOf(place: Place): string {
  return `/m/${place.module}/${place.route}`;
}

/** `Keep warm`'s title, which says what a press costs. */
export function keepWarmTitle(cap: number): string {
  return `Sends a short turn before each cold time while it waits, at most ${cap} in a row.`;
}

/** The act `Keep warm` on a session's row, with its title; null where it is not drawn.
 * It is drawn at the desk only, on an uncovered session that a press would cover. */
export function keepWarmOf(entry: RunningEntry, desk: boolean): { title: string } | null {
  if (!desk || entry.coverable === null || caseOf(entry) !== "uncovered") return null;
  return { title: keepWarmTitle(entry.coverable.cap) };
}

/** One act in a session's `acts` slot. */
export type Act = { kind: "keep-warm"; title: string } | { kind: "open" };

/** The acts of a session's row, in the order they are drawn: at the desk `Keep warm` where
 * it is drawn, then `Open`; on the phone none. */
export function actsOf(entry: RunningEntry, desk: boolean): Act[] {
  if (!desk) return [];
  const keep = keepWarmOf(entry, desk);
  return keep === null ? [{ kind: "open" }] : [{ kind: "keep-warm", title: keep.title }, { kind: "open" }];
}

/** The body a press posts to `KEEP_WARM_PATH`. */
export function pressBody(entry: RunningEntry): { request_id: string } {
  return { request_id: entry.request_id };
}

/** The note a press's answer leaves on its row: null when the route did not refuse it,
 * `Not kept warm: ` and the refusal's `problem` when it did, and a line of its own for an
 * answer that is not the route's. */
export function pressNote(answer: Answer): string | null {
  const data = answer.data;
  if (answer.status === 200 && isTable(data) && "refused" in data) {
    if (data.refused === null) return null;
    if (isTable(data.refused) && typeof data.refused.problem === "string" && data.refused.problem) {
      return `${NOT_KEPT}${data.refused.problem}`;
    }
  }
  if (answer.status === 0) return `${NOT_KEPT}no answer from the shell`;
  return answer.status === 200 ? `${NOT_KEPT}the answer could not be read`
    : `${NOT_KEPT}the shell answered ${answer.status}`;
}

/** How each note a press leaves begins. */
const NOT_KEPT = "Not kept warm: ";

function without<T>(table: Readonly<Record<string, T>>, request: string): Record<string, T> {
  return Object.fromEntries(Object.entries(table).filter(([key]) => key !== request));
}

/** `request` pressed: it waits, not yet answered, and its old note goes. */
export function pressed(presses: Presses, request: string): Presses {
  return { waiting: { ...presses.waiting, [request]: false }, notes: without(presses.notes, request) };
}

/** The route answered `request`'s press, with `note` (see `pressNote`). A press that has
 * stopped waiting still takes its note. */
export function answered(presses: Presses, request: string, note: string | null): Presses {
  const waiting = request in presses.waiting ? { ...presses.waiting, [request]: true } : presses.waiting;
  const notes = note === null ? presses.notes : { ...presses.notes, [request]: note };
  return { waiting, notes };
}

/** A value of `running` came: every note goes, and a press stops waiting once it was
 * answered, or when the value no longer draws its act (the session is covered, has no
 * act, or has ended). */
export function valueCame(presses: Presses, value: Running): Presses {
  const acts = new Set(value.sessions.filter((entry) => keepWarmOf(entry, true) !== null)
    .map((entry) => entry.request_id));
  const waiting: Record<string, boolean> = {};
  for (const [request, done] of Object.entries(presses.waiting)) {
    if (!done && acts.has(request)) waiting[request] = done;
  }
  return { waiting, notes: {} };
}

/** `request`'s press has waited `PRESS_WAIT_MS`: it stops waiting, and its note stays. */
export function expired(presses: Presses, request: string): Presses {
  return { waiting: without(presses.waiting, request), notes: presses.notes };
}
