// What the phone's Sessions row says of the launches running now, and the words and places
// the desk's tool boxes (`tools-model.ts`) take from the same answer, worked out with no
// DOM so the Node tests can drive it. running.ts draws the phone's row.
//
// One entry gives one of three cases. A session that waits on agents, subagents or open
// holds while its cache is warm is `covered` when keep-warm will nudge it before the cache goes cold,
// and `uncovered` when nothing will: that one is loud, wherever its cold time is. Every
// other session is `ordinary`, among them a waiting session whose cache is already cold
// or was not read.
//
// The phone's row counts the sessions beside its label and is held open: the list shows the
// first four in order (uncovered first, the soonest cold first; then the latest activity
// first) and a link to all of them. Each row is led by the mark of its harness, with its
// model after its name. Its report carries an item per uncovered session, at `needs` 20, and
// a count per harness.
//
// Home may hand the row facts about sessions, by each session's claim
// (`<harness>/<session id>`): a name, and whether the session is in a turn, `working`
// or `idle`. A saved title comes first, then the name typed in the harness, then the
// launcher's own. The turn state marks a session with no state of the launcher's own
// and contributes to the working count.
//
// Every string here goes into the page as text.

import { addressOf, LIST_ADDRESS } from "./launch-address.ts";
import { hasReportedLaunchName } from "./reported-launch-names.ts";

/** Where a running launch runs. `folder` is its directory's last segment, never a path. */
import type { Times } from "/m/ui/client.js";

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

/** The round's step a launch was made for, as its row records it: `stage` is null for a
 * round's own step. */
export interface RoundStep {
  round: string;
  stage: string | null;
  step: string;
}

/** A harness whose program the page server finds, and the name a person knows it by. */
export interface InstalledHarness {
  harness: string;
  harness_name: string;
}

/** One launch running now, as `/api/running` and the topic `running` send it. */
export interface RunningEntry {
  request_id: string;
  harness: string;
  /** The name a person knows the harness by; the harness itself when the route sent none. */
  harness_name: string;
  session_id: string | null;
  name: string;
  /** Whether the launch log records a name for this launch. */
  has_recorded_name: boolean;
  identity: string | null;
  /** The seat preset the launch was made from; null for none. */
  seat: string | null;
  where: Where;
  started_at: string;
  /** The model and effort the launch was made with; null where it set none. */
  model: string | null;
  effort: string | null;
  cache: Cache | null;
  waits: Waits | null;
  covered: boolean;
  activity: Activity | null;
  /** The round's step it was made for; null for none, and from a launcher that sends none. */
  round_step: RoundStep | null;
  /** Its warning mark as its row records it (`1x`, `1.5x`, `2x`, `30%`, `off`); null for none. */
  warn_at: string | null;
  /** The title the user gave its session on its row; null for none, and from a launcher
   * that sends none. */
  title: string | null;
}

/** The value of `/api/running` and of the topic `running`. */
export interface Running {
  state: "up" | "error";
  detail: string | null;
  count: number;
  sessions: RunningEntry[];
  /** The harnesses whose program is found, in the catalog's order; empty from a launcher
   * that sends none. */
  installed_harnesses: InstalledHarness[];
}

export type Case = "ordinary" | "covered" | "uncovered";

/** What Home hands the row about one session, from other modules' facts. */
export interface SessionFact {
  /** A name typed for the session in its harness, else the launcher's own. */
  name?: string;
  mark?: "working" | "idle";
  /** The state's word. */
  words?: string;
}

/** The facts Home hands the row, by each session's claim (`claimOf`). */
export type Facts = Record<string, SessionFact>;

/** One thing that needs the user, in Home's shape: an uncovered session. */
export interface RowItem {
  key: string;
  title: string;
  words: string;
  harness: string;
  harness_label: string;
  model?: string;
  detail: string;
}

/** One of the row's numbers in Home's shape: how many sessions one harness runs. */
export interface RowFigure {
  label: string;
  value: number;
  harness: string;
  harness_label: string;
}

/** The phone's row, as the `detail` of a `moxi-home-row` event. */
export interface RowReport {
  parts: Array<{ text: string; heavy?: boolean }>;
  time: string;
  needs: number;
  opens: true;
  open: true;
  items: RowItem[];
  figures: RowFigure[];
}

/** What one session's `<moxi-ui-row>` carries: each attribute, null when it is not set;
 * `title` is the row's tooltip. */
export interface RowAttrs {
  name: string;
  title: string;
  where: string | null;
  fact: string | null;
  factHeavy: boolean;
  lead: string | null;
  leadHeavy: boolean;
  time: string | null;
  saidBy: "you" | null;
  rest: string | null;
}

/** The module whose page is Home. */
const HOME = "ui";

/** Where a link goes: `navigate(module, route)`, or for an address on Home (`onHome`) that
 * address written in place of Home's own. */
export interface Place {
  module: string;
  route: string;
}

/** The most sessions the opened list shows. */
export const SHOWN = 4;
/** On Home's needs scale: something waits for the user. */
export const WAITING = 20;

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

function parseActivity(value: unknown): Activity | null {
  if (!isTable(value) || typeof value.at !== "string") return null;
  const by = value.by === "you" || value.by === "agent" ? value.by : null;
  return { at: value.at, by, text: text(value.text) };
}

function parseRoundStep(value: unknown): RoundStep | null {
  if (!isTable(value) || typeof value.round !== "string" || typeof value.step !== "string") return null;
  return { round: value.round, stage: text(value.stage), step: value.step };
}

function parseInstalled(value: unknown): InstalledHarness[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((one) => (isTable(one) && typeof one.harness === "string" && one.harness !== ""
    ? [{ harness: one.harness, harness_name: text(one.harness_name) || one.harness }] : []));
}

function parseEntry(value: unknown): RunningEntry | null {
  if (!isTable(value) || typeof value.request_id !== "string" || typeof value.name !== "string") return null;
  const where = isTable(value.where) ? value.where : {};
  const harness = text(value.harness) ?? "";
  return {
    request_id: value.request_id,
    harness,
    harness_name: text(value.harness_name) || harness,
    session_id: text(value.session_id),
    name: value.name,
    has_recorded_name: value.has_recorded_name === true,
    identity: text(value.identity),
    seat: text(value.seat),
    where: { target: text(where.target) ?? "", slot: text(where.slot), project_key: text(where.project_key),
             folder: text(where.folder) ?? "" },
    started_at: text(value.started_at) ?? "",
    model: text(value.model) || null,
    effort: text(value.effort) || null,
    cache: parseCache(value.cache),
    waits: parseWaits(value.waits),
    covered: value.covered === true,
    activity: parseActivity(value.activity),
    round_step: parseRoundStep(value.round_step),
    warn_at: text(value.warn_at) || null,
    title: text(value.title) || null,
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
  return { state: data.state, detail: text(data.detail), count: Math.max(count, sessions.length), sessions,
           installed_harnesses: parseInstalled(data.installed_harnesses) };
}

/** The `facts` property as Home sets it, read: each key's `name` when it is one line, its
 * `mark` when it is `working` or `idle`, its `words` when it is text. Anything else reads
 * as no facts. */
export function readHanded(value: unknown): Facts {
  const facts: Facts = Object.create(null) as Facts;
  if (!isTable(value)) return facts;
  for (const key of Object.keys(value)) {
    const raw = value[key];
    if (!isTable(raw)) continue;
    const fact: SessionFact = {};
    if (typeof raw.name === "string" && raw.name.trim() !== "" && !/[\r\n]/.test(raw.name)) fact.name = raw.name;
    if (raw.mark === "working" || raw.mark === "idle") fact.mark = raw.mark;
    if (typeof raw.words === "string" && raw.words.trim() !== "") fact.words = raw.words;
    facts[key] = fact;
  }
  return facts;
}

/** Whether the launcher has learned `entry`'s session, so that its claim names one. */
export function knowsSession(entry: RunningEntry): boolean {
  return entry.session_id !== null && entry.session_id !== "" && entry.harness !== "";
}

/**
 * The session a running launch names, as the contract spells a claim: `<harness>/<session
 * id>`, the harness as Moxi names it and the id the harness wrote. A launch whose session
 * id isn't known yet claims itself, `request/<request id>`, which matches no other
 * module's claim.
 */
export function claimOf(entry: RunningEntry): string {
  return knowsSession(entry) ? `${entry.harness}/${entry.session_id}` : `request/${entry.request_id}`;
}

/** The fact Home handed for `entry`'s session, by its claim; none for a launch whose
 * session the launcher hasn't learned. */
export function factFor(entry: RunningEntry, facts: Facts): SessionFact | undefined {
  return knowsSession(entry) ? facts[claimOf(entry)] : undefined;
}

/** `at` as the time of day in the shown zone and clock; "" when it is no time. */
export function clock(at: string | null, times: Times): string {
  if (at === null || Number.isNaN(Date.parse(at))) return "";
  return times.clock(at);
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
function goesCold(cache: Cache, times: Times): string {
  const at = clock(cache.until, times);
  return at ? `goes cold at ${at}` : "goes cold";
}

/** The right end of a session's first line, and whether it is heavy; null for none. With
 * `short`, the phone's: the covered case says only `kept warm`. */
export function factOf(entry: RunningEntry, times: Times, short = false): { text: string; heavy: boolean } | null {
  const cache = entry.cache;
  switch (caseOf(entry)) {
    case "uncovered":
      return { text: `${goesCold(cache as Cache, times)}${estimated(cache as Cache)}`, heavy: true };
    case "covered": {
      if (short) return { text: "kept warm", heavy: false };
      return { text: `kept warm while ${working(entry.waits as Waits)}`, heavy: false };
    }
    default: {
      if (cache === null) return null;
      if (cache.state === "cold") return { text: "cold", heavy: false };
      const at = clock(cache.until, times);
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

/** `name` without the date and time a launch name template puts first: each leading
 * part made only of digits, the first of them at least four long (`20261201-1614-hd-draft`
 * gives `hd-draft`, `2026-12-01_0414 x` gives `x`). A name that does not lead with one is
 * kept whole; one that is only a date and time gives "". */
export function withoutStamp(name: string): string {
  const stamp = /^\d{4,}(?:[-_. ]\d+)*(?:[-_. ]+|$)/.exec(name);
  return stamp === null ? name : name.slice(stamp[0].length).trim();
}

/** What names a launch, as a running entry or a launch log row carries it: its launch
 * name (`names.shown`), its comms identity, the last segment of its folder and when it
 * started. */
export interface Naming {
  name: string;
  identity: string | null;
  folder: string;
  started_at: string;
}

/** Whether `name` is the launcher's own fallback for a launch with no name and no comms
 * identity: its folder's name and the time it started (`names.shown`). */
function isFolderAndTime(naming: Naming): boolean {
  const { folder, name } = naming;
  if (naming.identity !== null || folder === "" || !name.startsWith(`${folder} `)) return false;
  return /^\d{2}:\d{2}$/.test(name.slice(folder.length + 1));
}

/** The name a launch has of its own: its comms identity; else its launch name without the
 * date and time it leads with; "" when that leaves nothing or it was given no name. */
export function ownName(naming: Naming): string {
  if (naming.identity) return naming.identity;
  return isFolderAndTime(naming) ? "" : withoutStamp(naming.name);
}

/** What a launch is called on Home: its `ownName`; else its folder and the time it started
 * in the shown zone and clock (`moxi · 04:13 PM`). */
export function shownName(naming: Naming, times: Times): string {
  const named = ownName(naming);
  if (named !== "") return named;
  return [naming.folder, clock(naming.started_at, times)].filter(Boolean).join(" · ") || naming.name;
}

/** What names a running launch. */
export function namingOf(entry: RunningEntry): Naming {
  return { name: entry.name, identity: entry.identity, folder: entry.where.folder, started_at: entry.started_at };
}

/** The longest title a session is given on its row, in characters: the page server's
 * own limit (`names.TITLE_MAX_CHARS`), which the field holds too. */
export const TITLE_MAX_CHARS = 80;

/** What a session is called wherever Home lists it, its running row and its launch alike:
 * the title the user gave it (`title`); else the name typed for it in its harness (`typed`),
 * when one is known; else `shownName`. */
export function titledName(title: string | null, typed: string | undefined, naming: Naming,
                           times: Times): string {
  if (title) return title;
  if (typed !== undefined) return typed;
  return shownName(naming, times);
}

/** What a running session is called on its row (`titledName`). A handed name counts
 * as typed unless the launcher reported it for this claim, possibly for an earlier launch. */
export function sessionName(entry: RunningEntry, times: Times, fact?: SessionFact): string {
  const name = fact?.name;
  const typed = name !== undefined && !hasReportedLaunchName(claimOf(entry), name) ? name : undefined;
  return titledName(entry.title, typed, namingOf(entry), times);
}

/** The last segment of a folder's path, either separator; "" for none. */
export function folderOf(cwd: string): string {
  const parts = cwd.split(/[\\/]+/).filter((part) => part !== "");
  return parts.length === 0 ? "" : parts[parts.length - 1];
}

/** The row's tooltip: the launch's full name, and its request id when that differs. */
export function sessionTitle(entry: RunningEntry): string {
  return entry.name === entry.request_id ? entry.name : `${entry.name} · launch ${entry.request_id}`;
}

/** Where a session runs, led by its model: `opus · slot 4 · moxi`. */
export function modelAndWhere(entry: RunningEntry): string {
  return [entry.model, whereText(entry.where)].filter(Boolean).join(" · ");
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

/** What the phone's report is worked out with beside the answer: `facts` what Home handed
 * the row. */
export interface ReportOptions {
  facts?: Facts;
}

/** One item per uncovered session, in the list's order: its launch id, its name, when it
 * goes cold, its harness and model, and where it runs. */
export function rowItems(value: Running, times: Times, { facts = {} }: ReportOptions = {}): RowItem[] {
  return ordered(value.sessions).filter((entry) => caseOf(entry) === "uncovered").map((entry) => {
    const cache = entry.cache as Cache;
    const item: RowItem = {
      key: entry.request_id, title: sessionName(entry, times, factFor(entry, facts)),
      words: `${goesCold(cache, times)}${estimated(cache)}`,
      harness: entry.harness, harness_label: entry.harness_name, detail: runsWhere(entry.where),
    };
    if (entry.model !== null) item.model = entry.model;
    return item;
  });
}

/** One count per harness that runs a session, labelled with its display name: the most
 * sessions first, then in the order the harnesses first come. */
export function harnessFigures(value: Running): RowFigure[] {
  const found = new Map<string, RowFigure>();
  for (const entry of value.sessions) {
    const figure = found.get(entry.harness);
    if (figure !== undefined) figure.value += 1;
    else found.set(entry.harness, { label: entry.harness_name, value: 1, harness: entry.harness,
                                    harness_label: entry.harness_name });
  }
  return [...found.values()].sort((a, b) => b.value - a.value);
}

/** How many sessions a fact says are in a turn. */
export function workingCount(value: Running, facts: Facts): number {
  return value.sessions.filter((entry) => factFor(entry, facts)?.mark === "working").length;
}

/** The count the row says: `3 running`, then `2 working` when facts say so. */
export function countText(value: Running, facts: Facts): string {
  const parts = [`${value.count} running`];
  const working = workingCount(value, facts);
  if (working > 0) parts.push(`${working} working`);
  return parts.join(" · ");
}

/** The phone's row as Home draws it: null when nothing runs (or the read failed, which
 * leaves nothing to count). The row is held open, the count beside the label, with an item
 * per uncovered session and a count per harness. */
export function rowReport(value: Running | null, times: Times, { facts = {} }: ReportOptions = {}): RowReport | null {
  if (value === null || value.state !== "up" || value.count === 0) return null;
  const loud = ordered(value.sessions).some((entry) => caseOf(entry) === "uncovered");
  return { parts: [], time: countText(value, facts), needs: loud ? WAITING : 0, opens: true, open: true,
           items: rowItems(value, times, { facts }), figures: harnessFigures(value) };
}

/** The mark a fact gives a session's row: whether it is in a turn, with the fact's words
 * (else `working` or `idle`) as its name. None when the launcher's own state says more:
 * an uncovered, kept warm or cold session keeps its own fact. */
export function markOf(entry: RunningEntry, fact?: SessionFact): { mark: "working" | "idle"; words: string } | null {
  if (fact?.mark === undefined || caseOf(entry) !== "ordinary" || entry.cache?.state === "cold") return null;
  return { mark: fact.mark, words: fact.words ?? fact.mark };
}

/** One session's row. At the desk: its name (`sessionName`), its
 * model and where it runs, the case's fact and lead (or, for a session `markOf` marks, the
 * mark's words, dim), the time of its latest message (else of its launch) and
 * that message, or `launched`. On the phone (`desk` false): its name, the fact cut short,
 * the lead, and its model and where it runs on line two, with no time and no message. The
 * tooltip is `sessionTitle`. */
export function rowAttrs(entry: RunningEntry, times: Times, desk: boolean, handed?: SessionFact): RowAttrs {
  const fact = factOf(entry, times, !desk);
  const lead = leadOf(entry);
  const shown = markOf(entry, handed);
  const base = { name: sessionName(entry, times, handed), title: sessionTitle(entry), fact: fact?.text ?? null,
                 factHeavy: fact?.heavy ?? false, lead: lead ?? shown?.words ?? null, leadHeavy: lead !== null };
  if (!desk) return { ...base, where: null, time: null, saidBy: null, rest: modelAndWhere(entry) || null };
  const activity = entry.activity;
  return {
    ...base,
    where: modelAndWhere(entry) || null,
    time: clock(activity?.at ?? entry.started_at, times) || null,
    saidBy: activity?.by === "you" ? "you" : null,
    rest: activity ? activity.text || null : "launched",
  };
}

/** The rows the opened list shows: the first `SHOWN` in order. */
export function shownSessions(value: Running | null): RunningEntry[] {
  if (value === null) return [];
  return ordered(value.sessions).slice(0, SHOWN);
}

/** The link under the list. */
export function allLabel(value: Running): string {
  return `All sessions (${value.count})`;
}

/** Where `Open` goes: with sessions installed, the session's transcript on its page, by
 * the route that page takes (`<harness>/<session id>`, each part encoded); else, or for a
 * launch with no session id, the launch's row in Home's Launches list, opened
 * (`#launch-<request id>`). */
export function openPlace(entry: RunningEntry, sessions: boolean): Place {
  if (sessions && entry.session_id) {
    return { module: "sessions", route: [entry.harness, entry.session_id].map(encodeURIComponent).join("/") };
  }
  return { module: HOME, route: addressOf(entry.request_id) };
}

/** Where `All sessions` goes: sessions' list; else turns' Live sessions, which lists every
 * running session; else Home's Launches list (`#launches`). */
export function allPlace(sessions: boolean, turns: boolean): Place {
  if (sessions) return { module: "sessions", route: "" };
  if (turns) return { module: "turns", route: "" };
  return { module: HOME, route: LIST_ADDRESS };
}

/** Whether `place` is an address on Home itself, which Home's own page follows in place. */
export function onHome(place: Place): boolean {
  return place.module === HOME && place.route.startsWith("#");
}

/** A place as a link's `href`. */
export function hrefOf(place: Place): string {
  return `/m/${place.module}/${place.route}`;
}
