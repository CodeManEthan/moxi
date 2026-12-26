// What the desk's tool boxes on Home show, worked out with no DOM so the Node tests can
// drive it. tools.ts reads and draws it.
//
// A tool is a harness. It has a box while it runs a session or starts one (a launch of
// `/api/launches` still `spawning`, not stale, no command, not in `/api/running`), while
// Home hands it a plan meter (a figure with a `max`) or a note, and while a queued job can
// run on it alone. The boxes stand with the tools that run or start the most sessions
// first, then the rest; ties in the order of the harnesses found, then by name. With no
// box at all the first harness found gets one that says `Nothing running`. A harness found
// with no box is named in the line `Nothing running on`.
//
// A box's head is the tool's mark and name, how many run and start, its plan meters with
// their labels cut short and its notes; under it one line per session, and a foot with the
// queued jobs only it can run. A session's line is the time since its last turn, its name,
// how full its context is (marked past the launch's own limit), what it works on, and its
// state in a word. A launch made from Home in this browser in the last `NEW_MS` says `New`.
// Every waiting or held job that is no tool's alone is counted by its kind of work in one
// line under the boxes.
//
// What another module knows of a session comes as Home's facts, by the session's claim
// first and by `@<name>`, the name it was started by, for each field the claim's fact
// lacks; the words under `@<name>` win over the claim's. A claim's fact with `yours` (a
// session that asks its person something) is drawn and ranked as the words under
// `@<name>` are. A tool's facts are by its name:
// the figures and notes of every row that names it. A fact that is missing leaves its
// place empty.
//
// Every string here goes into the page as text.

import type { LaunchRow, Launches } from "./feed.ts";
import { groupJobs, jobKindText, queueCounts } from "./queue-model.ts";
import type { QueueJob, QueueJobs } from "./queue-model.ts";
import {
  caseOf, claimOf, folderOf, harnessFigures, hrefOf, modelAndWhere, openPlace, sessionName, sessionTitle, titledName,
} from "./running-model.ts";
import type { Running, RunningEntry, Waits } from "./running-model.ts";
import type { Times } from "/m/ui/client.js";

/** How long a launch made from Home in this browser says `New`, in milliseconds. */
export const NEW_MS = 10 * 60 * 1000;
/** The key in `localStorage` that holds those launches, `{request_id: time in ms}`. */
export const NEW_KEY = "moxi-launcher-new";
/** The window event the launch box dispatches when a launch is accepted, with `{request_id}`. */
export const LAUNCHED_EVENT = "moxi-launcher-launched";
/** How many characters of the last thing said a line shows, in a wide box and a narrow one. */
export const EXCERPT_CHARS = 60;
export const EXCERPT_NARROW_CHARS = 40;
/** How many jobs the opened jobs line lists. */
export const JOBS_SHOWN = 10;
/** Where the whole queue is: the queue block on launcher's Components. */
export const QUEUE_HREF = "/m/ui/modules/launcher/components";
/** The works Moxi ships, in the order the jobs line counts them (`rotation.WORKS`). */
export const WORKS = ["build", "check", "recheck", "draft", "bookkeeping", "trial", "command"] as const;

/** Each shipped work's word in the jobs line, singular and plural. */
const WORK_WORDS: Readonly<Record<string, readonly [string, string]>> = {
  build: ["build", "builds"], check: ["check", "checks"], recheck: ["recheck", "rechecks"],
  draft: ["draft", "drafts"], bookkeeping: ["bookkeeping", "bookkeeping"], trial: ["trial", "trials"],
  command: ["command", "commands"],
};

/** The kind colour of each shipped tool's top edge; any other takes `--moxi-border-strong`. */
export const KIND_COLOURS: Readonly<Record<string, string>> = {
  claude: "--moxi-kind-4", codex: "--moxi-kind-1", grok: "--moxi-kind-2", muse: "--moxi-kind-3",
  antigravity: "--moxi-kind-5",
};

/** One figure of a fact, as Home hands it. */
export interface ToolFigure {
  label: string;
  value: number;
  max: number | null;
  tick: number | null;
  harness: string | null;
  harness_label: string | null;
}

/** One note Home hands a tool: an item at `needs` 40 or more that names it. */
export interface ToolNote {
  key: string;
  title: string;
  words: string;
  detail: string | null;
}

/** What Home hands for one key, read: a session's claim, `@<name>`, or a harness's name. */
export interface ToolFact {
  name?: string;
  mark?: "working" | "idle";
  words?: string;
  /** Only `true`, and only beside `words`: they say the session waits on its person. */
  yours?: true;
  figures?: ToolFigure[];
  work?: { text: string; href: string | null };
  since?: string;
  notes?: ToolNote[];
}

/** The facts Home hands the boxes, by key. */
export type ToolFacts = Record<string, ToolFact>;

type Fields = Record<string, unknown>;

function isTable(value: unknown): value is Fields {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const words = (value: unknown): string | null =>
  (typeof value === "string" && value.trim() !== "" ? value : null);
const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);

function readFigure(raw: unknown): ToolFigure | null {
  if (!isTable(raw) || words(raw.label) === null || !finite(raw.value)) return null;
  const max = finite(raw.max) && raw.max > 0 ? raw.max : null;
  return { label: raw.label as string, value: raw.value, max, tick: max !== null && finite(raw.tick) ? raw.tick : null,
           harness: words(raw.harness), harness_label: words(raw.harness_label) };
}

function readNote(raw: unknown): ToolNote | null {
  if (!isTable(raw) || words(raw.title) === null || words(raw.words) === null) return null;
  return { key: words(raw.key) ?? (raw.title as string), title: raw.title as string, words: raw.words as string,
           detail: words(raw.detail) };
}

/** The `facts` property as Home sets it, read: a field of the wrong type reads as absent,
 * and so does `yours` with no `words`. Anything that is no table reads as no facts. */
export function readFacts(value: unknown): ToolFacts {
  const facts = Object.create(null) as ToolFacts;
  if (!isTable(value)) return facts;
  for (const key of Object.keys(value)) {
    const raw = value[key];
    if (!isTable(raw)) continue;
    const fact: ToolFact = {};
    const name = words(raw.name);
    if (name !== null && !/[\r\n]/.test(name)) fact.name = name;
    if (raw.mark === "working" || raw.mark === "idle") fact.mark = raw.mark;
    const said = words(raw.words);
    if (said !== null) {
      fact.words = said;
      if (raw.yours === true) fact.yours = true;
    }
    if (Array.isArray(raw.figures)) {
      const figures = raw.figures.map(readFigure).filter((one): one is ToolFigure => one !== null);
      if (figures.length > 0) fact.figures = figures;
    }
    if (isTable(raw.work) && words(raw.work.text) !== null) {
      fact.work = { text: raw.work.text as string, href: words(raw.work.href) };
    }
    if (typeof raw.since === "string" && Number.isFinite(Date.parse(raw.since))) fact.since = raw.since;
    if (Array.isArray(raw.notes)) {
      const notes = raw.notes.map(readNote).filter((one): one is ToolNote => one !== null);
      if (notes.length > 0) fact.notes = notes;
    }
    facts[key] = fact;
  }
  return facts;
}

/** What is known of one session: the claim's fact, the fact under `@<name>`, and the two
 * joined, the claim's first and `@<name>`'s for each field it lacks, but `words` from
 * `@<name>` first, with `yours` only from the fact whose `words` they are. */
export interface SessionFacts {
  claim: ToolFact;
  named: ToolFact;
  joined: ToolFact;
}

/** The facts of `entry`'s session. A launch whose session the launcher hasn't learned has
 * no claim's fact; one started by no name has none under `@<name>`. */
export function sessionFacts(entry: RunningEntry, facts: ToolFacts): SessionFacts {
  const claim = (entry.session_id ? facts[claimOf(entry)] : undefined) ?? {};
  const named = (entry.identity ? facts[`@${entry.identity}`] : undefined) ?? {};
  const joined: ToolFact = { ...named, ...claim };
  const from = named.words !== undefined ? named : claim;
  delete joined.words;
  delete joined.yours;
  if (from.words !== undefined) joined.words = from.words;
  if (from.words !== undefined && from.yours === true) joined.yours = true;
  return { claim, named, joined };
}

// --- time ---------------------------------------------------------------------------------

/** How long ago `at` was from `now` (both ms): the figure, `now` under a minute or in the
 * future, then `4m ago`, `3h ago`, `2d ago`, rounded down; and the tooltip's words, the unit
 * whole and singular for 1, `less than a minute ago` under a minute. */
export function ago(at: number, now: number): { short: string; long: string } {
  const minutes = Math.floor((now - at) / 60_000);
  if (!(minutes >= 1)) return { short: "now", long: "less than a minute ago" };
  const unit = (n: number, one: string): string => `${n} ${one}${n === 1 ? "" : "s"} ago`;
  if (minutes < 60) return { short: `${minutes}m ago`, long: unit(minutes, "minute") };
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return { short: `${hours}h ago`, long: unit(hours, "hour") };
  const days = Math.floor(hours / 24);
  return { short: `${days}d ago`, long: unit(days, "day") };
}

/** A line's time and its tooltip ("" for none). */
export interface LineTime {
  text: string;
  title: string;
}

/** A session's time: `now` while the claim's fact says it works; else how long ago its
 * current state began (`since`, the last turn's end); else how long ago its last message
 * was; else `—`. */
export function timeOf(entry: RunningEntry, known: SessionFacts, now: number, times: Times): LineTime {
  if (known.claim.mark === "working") {
    const since = known.joined.since;
    return { text: "now", title: since === undefined ? "" : `working since ${times.clock(since)}` };
  }
  const since = known.joined.since === undefined ? NaN : Date.parse(known.joined.since);
  if (Number.isFinite(since)) return { text: ago(since, now).short, title: `last turn ended ${ago(since, now).long}` };
  const said = entry.activity === null ? NaN : Date.parse(entry.activity.at);
  if (Number.isFinite(said)) return { text: ago(said, now).short, title: `last message ${ago(said, now).long}` };
  return { text: "—", title: "No message read yet" };
}

/** When the line's time began, for the order: the claim's work goes first (`Infinity`),
 * then the newest; -Infinity for none. */
function lastAt(entry: RunningEntry, known: SessionFacts): number {
  if (known.claim.mark === "working") return Infinity;
  const since = known.joined.since === undefined ? NaN : Date.parse(known.joined.since);
  if (Number.isFinite(since)) return since;
  const said = entry.activity === null ? NaN : Date.parse(entry.activity.at);
  return Number.isFinite(said) ? said : -Infinity;
}

// --- context ------------------------------------------------------------------------------

/** A session's context in its line: `22% full`, and whether it is past the launch's limit. */
export interface LineContext {
  text: string;
  past: boolean;
}

/** The figure of `figures` with the label `label`. */
function figureOf(figures: readonly ToolFigure[] | undefined, label: string): ToolFigure | undefined {
  return figures?.find((figure) => figure.label === label);
}

/** The launch's own limit in tokens: by its `warn_at`, `1x` (and none set) the 1x mark,
 * `1.5x` and `2x` usage's figures of those marks, a share (`30%`) that share of the window,
 * `off` none. Null when it names none, or the number it needs isn't there. The marks are no
 * multiples of each other: each is read, none worked out. */
export function limitOf(warnAt: string | null, figures: readonly ToolFigure[] | undefined): number | null {
  const context = figureOf(figures, "context");
  const mark = warnAt ?? "1x";
  if (mark === "off") return null;
  if (mark === "1x") return context?.tick ?? null;
  if (mark === "1.5x" || mark === "2x") return figureOf(figures, `context ${mark}`)?.value ?? null;
  const share = /^(\d+(?:\.\d+)?)%$/.exec(mark);
  if (share !== null && context?.max != null) return (Number(share[1]) / 100) * context.max;
  return null;
}

/** The claim's `context` figure as its line says it: `22% full`, value over max rounded
 * down, past its limit when it is at or above it; null with no such figure or no `max`. */
export function contextOf(entry: RunningEntry, known: SessionFacts): LineContext | null {
  const figures = known.claim.figures;
  const context = figureOf(figures, "context");
  if (context === undefined || context.max === null) return null;
  const limit = limitOf(entry.warn_at, figures);
  return { text: `${Math.floor((context.value / context.max) * 100)}% full`,
           past: limit !== null && context.value >= limit };
}

// --- work ---------------------------------------------------------------------------------

/** What a line says the session works on. */
export type LineWork =
  | { kind: "link"; text: string; href: string | null }
  | { kind: "step"; text: string }
  | { kind: "said"; wide: string; narrow: string; title: string }
  | { kind: "none" };

/** `text`'s first line cut to `chars` characters at a word boundary, with `…`; whole when
 * it fits. */
export function excerpt(text: string, chars: number): string {
  const line = (text.split(/\r?\n/)[0] ?? "").trim();
  if (line.length <= chars) return line;
  const cut = line.slice(0, chars + 1);
  const space = cut.lastIndexOf(" ");
  return `${(space > 0 ? cut.slice(0, space) : line.slice(0, chars)).trimEnd()}…`;
}

/** The round's part after its last `/`, and the stage: `billing-export B3`. */
export function stepWords(step: { round: string; stage: string | null }): string {
  const round = step.round.slice(step.round.lastIndexOf("/") + 1);
  return step.stage ? `${round} ${step.stage}` : round;
}

/** A session's work: the fact's work, linked; else its launch's round step, unlinked; else
 * the first line of its last message, led by `you: ` for the user's own; else none. */
export function workOf(entry: RunningEntry, known: SessionFacts): LineWork {
  const work = known.joined.work;
  if (work !== undefined) return { kind: "link", text: work.text, href: work.href };
  if (entry.round_step !== null) return { kind: "step", text: stepWords(entry.round_step) };
  const said = entry.activity?.text?.trim();
  if (said) {
    const lead = entry.activity?.by === "you" ? "you: " : "";
    return { kind: "said", wide: lead + excerpt(said, EXCERPT_CHARS), narrow: lead + excerpt(said, EXCERPT_NARROW_CHARS),
             title: lead + said };
  }
  return { kind: "none" };
}

// --- state --------------------------------------------------------------------------------

/** The mark beside a line's state word, as `<moxi-ui-mark>` takes it. */
export type LineMark = "running" | "idle" | "yours" | "scheduled";

/** A line's state: its mark, its word, whether the word is heavy, and its tooltip. */
export interface LineState {
  mark: LineMark;
  words: string;
  heavy: boolean;
  title: string;
  /** Which kind it is, for the order: `named` for the words under `@<name>`, `asks` for
   * the claim's words with `yours`. */
  kind: "named" | "asks" | "cold-soon" | "waiting" | "rest";
}

function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** What a session waits on, in words: `waiting on 3 agents`. */
export function waitedOn(waits: Waits): string {
  const what = waits.kind === "holds" ? plural(waits.count, "open hold", "open holds")
    : waits.kind === "agents" ? plural(waits.count, "agent", "agents") : plural(waits.count, "subagent", "subagents");
  return `waiting on ${what}`;
}

/** A session's state, the first that holds: the words under `@<name>`; the claim's words
 * with `yours`; going cold with no keep-warm; waiting; the claim's mark; a cold cache; else
 * running. */
export function stateOf(entry: RunningEntry, known: SessionFacts, times: Times): LineState {
  if (known.named.words !== undefined) {
    return { mark: "yours", words: known.named.words, heavy: true, title: "", kind: "named" };
  }
  if (known.claim.yours === true && known.claim.words !== undefined) {
    return { mark: "yours", words: known.claim.words, heavy: true, title: "", kind: "asks" };
  }
  const shape = caseOf(entry);
  if (shape === "uncovered") {
    const cache = entry.cache;
    const until = cache?.until ?? null;
    const at = until !== null && Number.isFinite(Date.parse(until)) ? times.clock(until) : "";
    return { mark: "yours", words: at ? `goes cold ${at}` : "goes cold", heavy: true,
             title: `${waitedOn(entry.waits as Waits)}${cache?.estimated ? ", est." : ""}`, kind: "cold-soon" };
  }
  if (entry.waits !== null) {
    return { mark: "yours", words: "waiting", heavy: true,
             title: `${waitedOn(entry.waits)}${shape === "covered" ? ", kept warm" : ""}`, kind: "waiting" };
  }
  const mark = known.claim.mark;
  if (mark !== undefined) {
    return { mark: mark === "working" ? "running" : "idle", words: known.claim.words ?? mark, heavy: false, title: "",
             kind: "rest" };
  }
  if (entry.cache?.state === "cold") return { mark: "idle", words: "cold", heavy: false, title: "", kind: "rest" };
  return { mark: "running", words: "running", heavy: false, title: "", kind: "rest" };
}

// --- New ----------------------------------------------------------------------------------

/** The launches made from Home in this browser, `{request_id: time in ms}`. */
export type NewLaunches = Record<string, number>;

/** What `localStorage` holds under `NEW_KEY`, read: those of the last `NEW_MS` before
 * `now`. Storage that is absent, can't be read or holds anything else reads as none. */
export function readNew(raw: string | null, now: number): NewLaunches {
  const kept = Object.create(null) as NewLaunches;
  if (raw === null) return kept;
  let value: unknown;
  try {
    value = JSON.parse(raw);
  } catch {
    return kept;
  }
  if (!isTable(value)) return kept;
  for (const [request, at] of Object.entries(value)) {
    if (finite(at) && now - at < NEW_MS) kept[request] = at;
  }
  return kept;
}

/** Whether `request` says `New` at `now`. */
export function isNew(fresh: NewLaunches, request: string, now: number): boolean {
  const at = fresh[request];
  return at !== undefined && now - at < NEW_MS;
}

// --- the lines of a box -------------------------------------------------------------------

/** One line of a box: a running session, or a launch that is starting. */
export interface Line {
  /** The launch's request id, which a starting launch keeps once it runs. */
  key: string;
  starting: boolean;
  isNew: boolean;
  time: LineTime;
  name: string;
  /** The name's tooltip; "" for a starting launch. */
  title: string;
  /** Where the name links; null for a starting launch. */
  href: string | null;
  /** The title the line's edit starts from, "" for none; null for a starting launch,
   * which has no edit. */
  rename: string | null;
  context: LineContext | null;
  work: LineWork;
  state: LineState;
  /** When the launch was made (ms), and when the line's time began, for the order. */
  launched: number;
  last: number;
}

/** What the lines and the report are worked out with beside the three reads. */
export interface Context {
  facts: ToolFacts;
  fresh: NewLaunches;
  /** The time now, ms. */
  now: number;
  times: Times;
  /** Whether sessions is installed, for where a name links. */
  sessions: boolean;
}

function stamp(at: string): number {
  const when = Date.parse(at);
  return Number.isNaN(when) ? -Infinity : when;
}

/** One running session's line. */
export function sessionLine(entry: RunningEntry, context: Context): Line {
  const known = sessionFacts(entry, context.facts);
  const where = modelAndWhere(entry);
  return {
    key: entry.request_id, starting: false, isNew: isNew(context.fresh, entry.request_id, context.now),
    time: timeOf(entry, known, context.now, context.times),
    name: sessionName(entry, context.times, known.joined.name === undefined ? undefined : { name: known.joined.name }),
    title: where ? `${sessionTitle(entry)} · ${where}` : sessionTitle(entry),
    href: hrefOf(openPlace(entry, context.sessions)), rename: entry.title ?? "",
    context: contextOf(entry, known), work: workOf(entry, known),
    state: stateOf(entry, known, context.times), launched: stamp(entry.started_at), last: lastAt(entry, known),
  };
}

/** Whether a launch row is starting: `spawning`, not stale, no command. */
export function isStarting(row: LaunchRow): boolean {
  return row.state === "spawning" && !row.stale && row.harness !== "command";
}

/** The launches of `launches` that start now: starting, and not among the running. */
export function startingLaunches(launches: Launches | null, running: Running | null): LaunchRow[] {
  if (launches === null || launches.state !== "up") return [];
  const runs = new Set(running?.sessions.map((entry) => entry.request_id) ?? []);
  return launches.launches.filter((row) => isStarting(row) && !runs.has(row.request_id));
}

/** A starting launch's line: `now`, its name as the Launches list has it, its folder's last
 * segment as the work, `starting`. */
export function startingLine(row: LaunchRow, context: Context): Line {
  const folder = folderOf(row.cwd);
  return {
    key: row.request_id, starting: true, isNew: isNew(context.fresh, row.request_id, context.now),
    time: { text: "now", title: "" },
    name: titledName(typeof row.title === "string" ? row.title : null, undefined,
                     { name: row.name, identity: row.identity, folder, started_at: row.created_at }, context.times),
    title: "", href: null, rename: null, context: null,
    work: folder ? { kind: "step", text: folder } : { kind: "none" },
    state: { mark: "scheduled", words: "starting", heavy: false, title: "", kind: "rest" },
    launched: stamp(row.created_at), last: Infinity,
  };
}

/** Where a line stands in its box: New and starting first, then the words under
 * `@<name>` and the claim's words with `yours`, waiting, going cold, then the rest. */
function rank(line: Line): number {
  if (line.isNew || line.starting) return 0;
  return { named: 1, asks: 1, waiting: 2, "cold-soon": 3, rest: 4 }[line.state.kind];
}

/** When a line that goes cold goes cold, for the order; Infinity for none. */
function coldAt(line: Line, entries: ReadonlyMap<string, RunningEntry>): number {
  const until = entries.get(line.key)?.cache?.until ?? null;
  const at = until === null ? NaN : Date.parse(until);
  return Number.isNaN(at) ? Infinity : at;
}

/** The lines in a box's order: New and starting first, the newest launch first; then those
 * with words under `@<name>` or the claim's words with `yours`; then waiting; then going cold, the soonest first; then the
 * rest by the time since the last turn, the shortest first, the working ones before all,
 * those with no time last. Ties by the newest launch, then by request id. */
export function orderedLines(lines: readonly Line[], entries: ReadonlyMap<string, RunningEntry> = new Map()): Line[] {
  const newer = (a: Line, b: Line): number => (b.launched === a.launched ? 0 : b.launched > a.launched ? 1 : -1);
  return [...lines].sort((a, b) => {
    const step = rank(a) - rank(b);
    if (step !== 0) return step;
    if (rank(a) === 3) {
      const cold = coldAt(a, entries) - coldAt(b, entries);
      if (cold !== 0 && !Number.isNaN(cold)) return cold;
    }
    if (rank(a) === 4 && a.last !== b.last) return b.last > a.last ? 1 : -1;
    return newer(a, b) || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0);
  });
}

// --- the boxes ----------------------------------------------------------------------------

/** A plan meter in a box's head. */
export interface Meter {
  label: string;
  value: number;
  max: number;
  tick: number | null;
  /** The figure in words: `18%`. */
  figure: string;
}

/** A note in a box's head: the window's label cut short, and what it says. */
export interface Note {
  key: string;
  label: string;
  words: string;
}

/** The foot of a box: the queued jobs only this tool can run. */
export interface Foot {
  count: number;
  /** `1 job waiting. Next: build job 412`. */
  words: string;
}

/** One tool's box. */
export interface Box {
  harness: string;
  name: string;
  /** The custom property of its top edge's colour. */
  colour: string;
  /** `5 running · 1 starting`, or `Nothing running`. */
  sub: string;
  running: number;
  starting: number;
  meters: Meter[];
  notes: Note[];
  lines: Line[];
  foot: Foot | null;
}

/** A tool's top edge colour. */
export function colourOf(harness: string): string {
  return KIND_COLOURS[harness] ?? "--moxi-border-strong";
}

/** A window's label without the tool's name, or its first word, in front: `Claude 5-hour`
 * gives `5-hour` for Claude Code, `Codex weekly` gives `weekly`; one that starts otherwise
 * is kept whole. */
export function shortLabel(label: string, name: string): string {
  for (const lead of [name, name.split(/\s+/)[0] ?? ""]) {
    if (lead !== "" && label.startsWith(`${lead} `)) {
      const rest = label.slice(lead.length + 1).trim();
      if (rest !== "") return rest;
    }
  }
  return label;
}

/** A job's name in words: its kind of work and its number, `build job 412`. */
export function jobName(job: QueueJob): string {
  return `${job.work} job ${job.seq}`;
}

/** The tool a waiting job can run on alone: a job that waits, is no command, isn't held and
 * names exactly one harness; null for any other. */
export function aloneOn(job: QueueJob): string | null {
  if (job.group !== "waiting" || job.harness === "command" || job.state === "held") return null;
  return job.harnesses !== null && job.harnesses.length === 1 ? job.harnesses[0] : null;
}

/** The waiting and held jobs, in the order sent: those of each tool alone, by tool, and the
 * rest, commands among them. */
export function splitJobs(queue: QueueJobs | null): { alone: Map<string, QueueJob[]>; others: QueueJob[] } {
  const alone = new Map<string, QueueJob[]>();
  const others: QueueJob[] = [];
  if (queue === null || queue.state !== "up") return { alone, others };
  for (const job of groupJobs(queue.jobs).waiting) {
    const tool = aloneOn(job);
    if (tool === null) others.push(job);
    else alone.set(tool, [...(alone.get(tool) ?? []), job]);
  }
  return { alone, others };
}

/** A box's foot: `2 jobs waiting. Next: check job 415`; null with none. */
export function footOf(jobs: readonly QueueJob[] | undefined): Foot | null {
  if (jobs === undefined || jobs.length === 0) return null;
  const next = jobs[0] as QueueJob;
  return { count: jobs.length,
           words: `${jobs.length} ${jobs.length === 1 ? "job" : "jobs"} waiting. Next: ${jobName(next)}` };
}

/** Whether `key` names a tool among Home's facts: no session's claim, no `@<name>`. */
function isToolKey(key: string): boolean {
  return key !== "" && !key.includes("/") && !key.startsWith("@");
}

/** Everything the boxes, their order and the lines under them show. */
export interface Desk {
  boxes: Box[];
  /** The harnesses found with no box, each with its display name. */
  idle: { harness: string; name: string }[];
  /** The waiting and held jobs no tool runs alone, in the order sent. */
  others: QueueJob[];
}

/**
 * Works out the boxes from what was last read of `/api/running` (`running`), `/api/queue`
 * (`queue`, null to draw no jobs) and `/api/launches` (`launches`, null for no starting
 * lines), and Home's facts.
 */
export function deskOf(running: Running | null, queue: QueueJobs | null, launches: Launches | null,
                       context: Context): Desk {
  const sessions = running?.state === "up" ? running.sessions : [];
  const installed = running?.installed_harnesses ?? [];
  const names = new Map<string, string>(installed.map((one) => [one.harness, one.harness_name]));
  const order = new Map<string, number>(installed.map((one, at) => [one.harness, at]));
  const lines = new Map<string, Line[]>();
  const entries = new Map(sessions.map((entry) => [entry.request_id, entry]));
  const counts = new Map<string, { running: number; starting: number }>();
  const add = (harness: string, line: Line, kind: "running" | "starting"): void => {
    lines.set(harness, [...(lines.get(harness) ?? []), line]);
    const count = counts.get(harness) ?? { running: 0, starting: 0 };
    count[kind] += 1;
    counts.set(harness, count);
  };
  for (const entry of sessions) {
    if (!names.has(entry.harness)) names.set(entry.harness, entry.harness_name);
    add(entry.harness, sessionLine(entry, context), "running");
  }
  for (const row of startingLaunches(launches, running)) {
    if (!names.has(row.harness)) names.set(row.harness, row.harness_name || row.harness);
    add(row.harness, startingLine(row, context), "starting");
  }
  const tools = new Set<string>([...lines.keys()]);
  for (const key of Object.keys(context.facts)) {
    if (!isToolKey(key)) continue;
    const fact = context.facts[key] as ToolFact;
    const meters = fact.figures?.some((figure) => figure.max !== null) ?? false;
    if (meters || (fact.notes?.length ?? 0) > 0) tools.add(key);
    if (!names.has(key)) {
      const label = fact.figures?.find((figure) => figure.harness_label !== null)?.harness_label;
      if (label) names.set(key, label);
    }
  }
  const { alone, others } = splitJobs(queue);
  for (const tool of alone.keys()) tools.add(tool);
  const boxes = [...tools].map((harness): Box => {
    const name = names.get(harness) ?? harness;
    const fact = context.facts[harness];
    const count = counts.get(harness) ?? { running: 0, starting: 0 };
    const said = [count.running > 0 ? `${count.running} running` : "", count.starting > 0 ? `${count.starting} starting` : ""]
      .filter(Boolean).join(" · ");
    return {
      harness, name, colour: colourOf(harness), sub: said || "Nothing running", ...count,
      meters: (fact?.figures ?? []).flatMap((figure) => (figure.max === null ? [] : [{
        label: shortLabel(figure.label, name), value: figure.value, max: figure.max, tick: figure.tick,
        figure: `${Math.floor((figure.value / figure.max) * 100)}%`,
      }])),
      notes: (fact?.notes ?? []).map((note) => ({
        key: note.key, label: shortLabel(note.title, name),
        words: note.detail === null ? note.words : `${note.words}, ${note.detail}`,
      })),
      lines: orderedLines(lines.get(harness) ?? [], entries),
      foot: footOf(alone.get(harness)),
    };
  });
  const place = (harness: string): number => order.get(harness) ?? Infinity;
  boxes.sort((a, b) => {
    const busy = (b.running + b.starting) - (a.running + a.starting);
    if ((a.running + a.starting > 0) !== (b.running + b.starting > 0)) return a.running + a.starting > 0 ? -1 : 1;
    if (busy !== 0) return busy;
    const at = place(a.harness) - place(b.harness);
    if (at !== 0 && !Number.isNaN(at)) return at;
    return a.name < b.name ? -1 : a.name > b.name ? 1 : a.harness < b.harness ? -1 : a.harness > b.harness ? 1 : 0;
  });
  if (boxes.length === 0 && installed.length > 0) {
    const first = installed[0] as { harness: string; harness_name: string };
    boxes.push({ harness: first.harness, name: first.harness_name, colour: colourOf(first.harness),
                 sub: "Nothing running", running: 0, starting: 0, meters: [], notes: [], lines: [], foot: null });
  }
  const boxed = new Set(boxes.map((box) => box.harness));
  const idle = installed.filter((one) => !boxed.has(one.harness))
    .map((one) => ({ harness: one.harness, name: one.harness_name }));
  return { boxes, idle, others };
}

// --- the jobs line ------------------------------------------------------------------------

/** One kind of work in the jobs line. */
export interface WorkCount {
  work: string;
  count: number;
  words: string;
}

/** The jobs line's words for `jobs`: how many are queued, each kind of work by
 * `rotation.WORKS`' order, `other` last, and how many are held; null with none. */
export function jobsLine(jobs: readonly QueueJob[]): { queued: number; kinds: WorkCount[]; held: number; text: string } | null {
  if (jobs.length === 0) return null;
  const counts = new Map<string, number>();
  for (const job of jobs) {
    const work = (WORKS as readonly string[]).includes(job.work) ? job.work : "other";
    counts.set(work, (counts.get(work) ?? 0) + 1);
  }
  const kinds = [...WORKS, "other"].flatMap((work) => {
    const count = counts.get(work) ?? 0;
    if (count === 0) return [];
    const [one, many] = WORK_WORDS[work] ?? ["other", "other"];
    return [{ work, count, words: `${count} ${count === 1 ? one : many}` }];
  });
  const held = jobs.filter((job) => job.state === "held").length;
  const parts = [`${jobs.length} queued`, ...kinds.map((kind) => kind.words), ...(held > 0 ? [`${held} held`] : [])];
  return { queued: jobs.length, kinds, held, text: parts.join(" · ") };
}

/** One job of the opened jobs line. */
export interface JobLine {
  key: string;
  harness: string;
  name: string;
  kind: string;
  reason: string | null;
}

/** The first `JOBS_SHOWN` jobs, in the order sent, as the opened line lists them. */
export function jobLines(jobs: readonly QueueJob[]): JobLine[] {
  return jobs.slice(0, JOBS_SHOWN).map((job) => ({
    key: job.job_id, harness: job.harness === "command" ? "command" : (job.harnesses?.join(",") || job.harness),
    name: jobName(job), kind: jobKindText(job), reason: job.reason,
  }));
}

// --- the report ---------------------------------------------------------------------------

/** One figure of the report, in Home's shape. */
export interface ReportFigure {
  label: string;
  value: number;
  harness?: string;
  harness_label?: string;
}

/** What the boxes report to Home, as the `detail` of a `moxi-home-row` event. */
export interface ToolsReport {
  parts: [];
  needs: 0;
  figures: ReportFigure[];
  unread?: true;
}

/** The jobs' figures, naming no harness: those that run, wait and are held, a count of 0 left
 * out. The first says what is counted (`jobs running`, `job waiting`); the rest are
 * `waiting` and `held`. */
export function jobFigures(queue: QueueJobs | null): ReportFigure[] {
  if (queue === null || queue.state !== "up") return [];
  const counts = queueCounts(queue.jobs);
  const said = (["running", "waiting", "held"] as const).filter((label) => counts[label] > 0);
  return said.map((label, at) => ({
    label: at === 0 ? `${counts[label] === 1 ? "job" : "jobs"} ${label}` : label, value: counts[label],
  }));
}

/** The report: the jobs first, then a count per harness that runs a session, and `unread`
 * while the last read of either route failed (`unread`). `running` and `queue` are the
 * last good reads. No items, ever. */
export function toolsReport(running: Running | null, queue: QueueJobs | null, unread: boolean): ToolsReport {
  const harnesses = running === null || running.state !== "up" ? [] : harnessFigures(running);
  const report: ToolsReport = { parts: [], needs: 0, figures: [...jobFigures(queue), ...harnesses] };
  if (unread) report.unread = true;
  return report;
}
