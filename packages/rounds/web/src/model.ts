// What rounds' page says and decides, worked out with no DOM so the Node tests can read
// it: times and ages, each marker's attributes and accessible name, the groups and the
// order they keep while a popover is open, the filters and folds, what waits on the
// operator and the order the walk takes it in, the addresses both ways, every popover's sections, the
// strip, the foot and the phone's words. The page draws what this returns and
// decides nothing about a step: the board gives every cell, and this only words it. Every
// string goes into the page as text, never as markup. The clock is passed in, so the
// tests read the same words in any zone and locale.

import type { TimeAt, Times, TimeSpan } from "/m/ui/client.js";

import type {
  Answered, Board, Cell, Closed, Column, Entry, Happened, Job, Line, OnHold, PhrasePart, Prepared, Recent, RecordValue, Round,
  Since, StartedIn, Unreadable, UsageWords, Usual, Worker,
} from "./feed.ts";

// --- times ---------------------------------------------------------------------------------

/** An ISO time as epoch seconds; null when there is none or it can't be read. */
export function epoch(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const ms = Date.parse(iso);
  return Number.isNaN(ms) ? null : ms / 1000;
}

/** A UTC moment that falls within `day` in the shown zone. */
export function momentOnDay(day: string, clock: Times): string {
  const first = `${day}T00:00:00Z`;
  return clock.day(first) === day ? first : `${day}T23:59:59Z`;
}

/** A moment: its clock time today (`11:40`), else its date and time (`Nov 3 11:40`); `-`
 * when there is none. */
export function timeWord(at: TimeAt | null | undefined, today: string, clock: Times): string {
  if (at === null || at === undefined || at === "") return "-";
  return clock.near(at, { now: momentOnDay(today, clock) });
}

/** A record pointer as shown to a person, kept whole so it still names its record. */
export function pointerWord(pointer: string): string {
  return pointer;
}

/** ui's `duration`, the shared form every length the page shows is worded with. */
export type Duration = (lengthS: number | null, span?: TimeSpan) => string;

/** What the page words a length with: the server's time now, in epoch seconds (null
 * before a read), and the shared `duration` form. */
export interface Lengths {
  now: number | null;
  duration: Duration;
}

/** How long since a moment, in the shared form (`7m`, `3h 05m`, `2d 4h`); empty when
 * there is no moment or no time now. */
export function ageWord(iso: string | null | undefined, lengths: Lengths): string {
  if (epoch(iso) === null || lengths.now === null) return "";
  return lengths.duration(null, { start: iso!, end: lengths.now });
}

/** How long a step took, from when it became due to when it was settled, in the shared
 * form; empty when rounds can't name either. */
export function tookWord(cell: Cell, lengths: Lengths): string {
  if (epoch(cell.from_at) === null || epoch(cell.done_at) === null) return "";
  return lengths.duration(null, { start: cell.from_at!, end: cell.done_at! });
}

/** A cell's times, to follow its state in words: ` 2h ago, took 14m` for a settled step,
 * ` for 14m` for one due and not settled; empty for a step not reached, one built in a
 * round of its own, or one whose times rounds can't give. */
export function cellTimes(cell: Cell, lengths: Lengths | undefined): string {
  if (!lengths) return "";
  if (cell.settled) {
    const ago = ageWord(cell.done_at, lengths);
    if (!ago) return "";
    const took = tookWord(cell, lengths);
    return ` ${ago} ago${took ? `, took ${took}` : ""}`;
  }
  if (cell.state === "todo" || cell.state === "child") return "";
  const since = ageWord(cell.from_at, lengths);
  return since ? ` for ${since}` : "";
}

/** The words an owed step's cell may carry that say no more than its marker does: owed,
 * a build not yet committed to, a commission ready. `pending` (CI) and `drift` say more. */
const OWED_WORDS: readonly (string | null)[] = [null, "owed", "building", "ready"];

/** The word a mark shows under its marker: the cell's own word, except on the here mark
 * of an owed step, which shows how long its line has been on it (`14m`) in place of a
 * word that only says owed, since the marker already says it. */
export function markWord(cell: Cell, lengths: Lengths | undefined): string | null {
  if (!lengths || !cell.here || cell.state !== "owed" || !OWED_WORDS.includes(cell.word)) return cell.word;
  return ageWord(cell.from_at, lengths) || cell.word;
}

/** `n thing` or `n things`. */
export function count(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** A commit id cut to seven characters. */
export function shortCommit(commit: string | null | undefined): string {
  return commit ? commit.slice(0, 7) : "-";
}

/** A path in `~` form when it is under `home`. */
export function tildePath(path: string, home: string | null): string {
  if (!home) return path;
  const base = home.replace(/\/+$/, "");
  if (path === base) return "~";
  return path.startsWith(`${base}/`) ? `~${path.slice(base.length)}` : path;
}

// --- columns and markers -------------------------------------------------------------------

/** A marker's key, sent back by the rail: the column, and the stage for a stage step. */
export function markKey(column: string, stage: string | null): string {
  return stage ? `${column}|${stage}` : column;
}

export function parseMarkKey(key: string): { column: string; stage: string | null } {
  const at = key.indexOf("|");
  return at === -1 ? { column: key, stage: null } : { column: key.slice(0, at), stage: key.slice(at + 1) };
}

/** A step's name as the page says it: `check of B1`, `design`, `close`. */
export function stepName(column: Column | string, stage: string | null): string {
  const label = typeof column === "string" ? column : column.label;
  return stage ? `${label} of ${stage}` : label;
}

/** The stage a cell in `column` of `line` belongs to: the line's stage for a stage
 * column, none for a round or end column. */
export function stageOf(column: Column, line: Line | Recent): string | null {
  return column.part === "stage" ? line.stage : null;
}

/** A state in words. */
export function stateWords(cell: Cell): string {
  switch (cell.state) {
    case "done": return "done";
    case "none": return cell.word === "skipped" ? "skipped" : "done, nothing owed";
    case "yours": return cell.count ? `waiting on you, ${cell.count}` : "waiting on you";
    case "failed": return "failed";
    case "owed": return `owed by ${cell.who ? `${cell.by ?? "an agent"} (${cell.who})` : cell.by ?? "an agent"}`;
    case "waiting": return "waiting";
    case "child": return "built in a round of its own";
    case "todo": return "not reached yet";
    default: return cell.state;
  }
}

/** A cell's state in words with its times, when `lengths` is given: `done 2h ago, took
 * 14m`, `owed by builder for 14m`. */
export function stateTimes(cell: Cell, lengths?: Lengths): string {
  return `${stateWords(cell)}${cellTimes(cell, lengths)}`;
}

/** A marker's accessible name, which is also its hover title: the step, the stage, the
 * round and the state in words, with its times when `lengths` is given (`check of B1,
 * billing-export: failed for 2h, red`, `check of B1, ledger: done 2h ago, took 14m`). */
export function cellLabel(column: Column, stage: string | null, slug: string, cell: Cell, lengths?: Lengths): string {
  const words = stateWords(cell);
  const word = cell.word && !words.includes(cell.word) ? `, ${cell.word}` : "";
  return `${stepName(column, stage)}, ${slug}: ${words}${cellTimes(cell, lengths)}${word}`;
}

/** A mark's attributes for one cell; every key is set, null for an attribute left off.
 * With `lengths`, its name carries its times and an owed here mark its time on the step. */
export function markAttributes(column: Column, stage: string | null, slug: string, cell: Cell | null,
                               { open = false, quiet = false, lengths, motion = null as Motion }:
                                 { open?: boolean; quiet?: boolean; lengths?: Lengths; motion?: Motion } = {})
  : Record<string, string | null> {
  const flag = (on: boolean): string | null => (on ? "" : null);
  if (cell === null) {
    return { state: null, word: null, count: null, label: null, key: null, settled: null, here: null,
             open: null, quiet: null, wide: null, moving: null, stalled: null };
  }
  return {
    state: cell.state, word: markWord(cell, lengths), count: cell.count ? String(cell.count) : null,
    label: cellLabel(column, stage, slug, cell, lengths), key: markKey(column.id, stage),
    settled: flag(cell.settled), here: flag(cell.here), open: flag(open), quiet: flag(quiet), wide: null,
    moving: flag(motion === "moving"), stalled: flag(motion === "stalled"),
  };
}

// --- workers and live sessions -------------------------------------------------------------

export type Motion = "moving" | "stalled" | null;

/** The part of turns' `/api/sessions` row used to judge one worker. */
export interface LiveSession {
  harness: string;
  session_id: string | null;
  facts: { turn_open: boolean } | null;
  agents: { entries: { id: string; kind: string; state: string; final: boolean | null }[];
            complete: boolean } | null;
  read_error: string | null;
}

/** The part of comms' live roster row used to find a round lead. */
export interface RosterSession {
  qualified: string;
  live: boolean;
  harness: string | null;
  session: string | null;
}

const BUSY_STATES = new Set(["pending", "running", "waiting"]);
const SESSION_HARNESSES = new Set(["claude", "codex", "opencode"]);

const isBusyAgent = (agent: { state: string; final: boolean | null }): boolean =>
  agent.final !== true && BUSY_STATES.has(agent.state);

/** The Sessions page route for a worker or a build's start. */
export function sessionRoute(place: Pick<StartedIn, "harness" | "session" | "agent" | "known"> | null | undefined)
  : string | null {
  if (!place?.harness || !SESSION_HARNESSES.has(place.harness) || !place.session) return null;
  const parts = place.known && place.agent
    ? place.harness === "claude" ? [place.harness, place.session, place.agent] : [place.harness, place.agent]
    : [place.harness, place.session];
  return parts.map(encodeURIComponent).join("/");
}

/** The Sessions page address in words, without URL escaping. */
export function sessionWords(place: Pick<StartedIn, "harness" | "session" | "agent" | "known">): string {
  const route = sessionRoute(place);
  return route === null ? "no session seen" : decodeURIComponent(route);
}

/** The worker whose claim currently holds `role`, or null. */
export function currentWorker(workers: readonly Worker[], role: string | null): Worker | null {
  return role === null ? null : workers.find((one) => one.role === role && one.ended === null) ?? null;
}

/** One known worker's live reading from turns. */
export function liveMotion(worker: Worker | null, sessions: readonly LiveSession[]): Motion {
  if (worker === null || !worker.known || !worker.harness || !worker.session) return null;
  const found = sessions.filter((one) => one.harness === worker.harness && one.session_id === worker.session);
  if (found.length !== 1 || found[0].read_error !== null) return null;
  const live = found[0];
  if (worker.agent !== null) {
    if (live.agents === null) return null;
    const agent = live.agents.entries.find((one) => one.id === worker.agent);
    if (agent) return isBusyAgent(agent) ? "moving" : "stalled";
    return live.agents.complete ? "stalled" : null;
  }
  if (live.facts === null) return null;
  if (live.facts.turn_open) return "moving";
  if (worker.harness !== "codex" || live.agents === null || !live.agents.complete) return null;
  return live.agents.entries.some(isBusyAgent) ? null : "stalled";
}

/** The worker in the role owed by a build line's current step. */
export function lineWorker(line: Line, columns: readonly Column[]): Worker | null {
  const position = line.cells.findIndex((cell, index) => columns[index]?.part === "stage" && cell?.here && cell.state === "owed");
  return currentWorker(line.workers, line.cells[position]?.by ?? null);
}

/** Motion for one recent-build card. */
export function recentMotion(entry: Recent, sessions: readonly LiveSession[]): Motion {
  const position = entry.on ? entry.steps.indexOf(entry.on.step) : -1;
  const cell = position < 0 ? null : entry.cells[position] ?? null;
  return cell?.state === "owed" ? liveMotion(currentWorker(entry.workers, cell.by), sessions) : null;
}

/** The worker whose session heads a build's link. */
export function headingWorker(workers: readonly Worker[]): Worker | null {
  return workers.find((one) => one.ended?.why !== "superseded" && one.ended?.why !== "yielded") ?? null;
}

export interface SessionLink { route: string; title: string }

/** A round's lead session while live, else the session that started its newest build. */
export function roundSession(round: Round, roster: readonly RosterSession[]): SessionLink | null {
  const lead = round.lead?.name;
  const live = lead ? roster.find((one) => one.qualified === lead && one.live) : null;
  if (live?.harness && live.session) {
    const route = sessionRoute({ harness: live.harness, session: live.session, agent: null, known: false });
    if (route) return { route, title: `${lead}'s live session` };
  }
  const route = sessionRoute(round.started_in);
  if (route === null) return null;
  const line = round.lines.find((one) => one.stage && one.started_in?.at === round.started_in?.at
    && one.started_in?.session === round.started_in?.session);
  return { route, title: line?.stage ? `the session that started ${line.stage}`
                                    : "the session that started the newest build" };
}

/** The cell a line holds at a column; null where it has none. */
export function cellAt(line: Line | Recent, columns: readonly Column[], column: string): Cell | null {
  const at = columns.findIndex((one) => one.id === column);
  return at === -1 ? null : line.cells[at] ?? null;
}

/** The cell of the step an address names: on its round's line for that step (the round
 * line for a round step), else on the strip's card of its build; null where neither has it. */
export function stepCell(board: Board, address: { round: string; column: string; stage: string | null }): Cell | null {
  const round = board.rounds.find((one) => one.name === address.round);
  const column = board.columns.find((one) => one.id === address.column);
  if (round && column) {
    const line = column.part === "stage" ? round.lines.find((one) => one.stage === address.stage) : round.lines[0];
    if (line) return cellAt(line, board.columns, address.column);
  }
  const entry = board.recent.find((one) => one.round === address.round && one.stage === address.stage);
  if (!entry) return null;
  const at = entry.steps.indexOf(address.column);
  return at === -1 ? null : entry.cells[at] ?? null;
}

/** A line's age column: on the round line, how long since the round's newest event; on a
 * build's line, how long since its commission; with its hover title. Empty where rounds
 * can't name the moment. */
export function lineAge(round: Round, line: Line, columns: readonly Column[], lengths: Lengths)
  : { text: string; title: string } {
  if (line === round.lines[0]) {
    const text = ageWord(round.last_at, lengths);
    return { text, title: text ? `${text} since the round's newest event` : "" };
  }
  if (line.kind !== "build") return { text: "", title: "" };
  const text = ageWord(cellAt(line, columns, "commission")?.done_at, lengths);
  return { text, title: text ? `${text} since ${line.stage ?? "its build"} was commissioned` : "" };
}

// --- how long building usually takes ----------------------------------------------------

/** The words under an open build's line, with their hover title. */
export interface UsualWords {
  text: string;
  title: string;
}

/** A repo's entry in `usual`, found by its key in any letter case. */
export function usualOf(usual: Readonly<Record<string, Usual>>, repo: string | null | undefined): Usual | null {
  if (!repo) return null;
  const key = repo.toLowerCase();
  const found = Object.entries(usual).find(([name]) => name.toLowerCase() === key);
  return found ? found[1] : null;
}

/** A range in the shared form: `10m to 2h 30m`, or `15m` where its ends are equal. */
export function rangeWord(lowS: number, highS: number, lengths: Lengths): string {
  return lowS === highS ? lengths.duration(lowS) : `${lengths.duration(lowS)} to ${lengths.duration(highS)}`;
}

/** What an open build's line says of its time and usage, and its title: while with its
 * builder, when the builder started and how long building usually takes in its repo
 * (`usually built in`), the guess for a small project with too few builds (`a guess: built
 * in`), or `usual time not known yet`; once handed over, only when it started; with no
 * start on record, when it was commissioned and how long building usually takes. After
 * them, the range of usage `saved` for the build at its commission, as the server words it
 * (`no guess was saved`, `usual usage not known yet`, `<account>: rate not steady yet`
 * among them), where the board gives one. Null for a line with no open build. A build past
 * its range reads as before it passed. */
export function usualWords(line: Line, usual: Readonly<Record<string, Usual>>, columns: readonly Column[],
                           lengths: Lengths, saved: UsageWords | null = null): UsualWords | null {
  const building = line.building;
  if (!building) return null;
  const stage = line.stage ?? "The build";
  if (building.started_at === null) {
    const ago = ageWord(cellAt(line, columns, "commission")?.done_at, lengths);
    const time = timeWords(line.repo ?? "", usual, lengths);
    return joined({ text: `${stage} commissioned${ago ? ` ${ago} ago` : ""}, no start recorded, ${time.text}`,
                    title: time.title }, saved);
  }
  const ago = ageWord(building.started_at, lengths);
  const started = `${stage} started${ago ? ` ${ago} ago` : ""}`;
  if (building.handed_over_at !== null) return joined({ text: started, title: "" }, saved);
  const time = timeWords(line.repo ?? "", usual, lengths);
  return joined({ text: `${started}, ${time.text}`, title: time.title }, saved);
}

/** The usage words the board saved for the open build of `round`'s `stage`, by its group
 * (`<round>:<stage>`); null where it gives none. */
export function savedUsage(board: Pick<Board, "build_usage">, round: string, stage: string | null): UsageWords | null {
  return stage === null ? null : board.build_usage?.[`${round}:${stage}`] ?? null;
}

/** The usage words of a landed build of the strip (`entry`): how it held against the
 * range saved for it, by its key (`<round>:<stage>:<build>`); null where the board gives
 * none or the build has not landed. */
export function landedUsage(board: Pick<Board, "landed_usage">, entry: Recent): UsageWords | null {
  if (entry.on?.step !== "landed") return null;
  return board.landed_usage?.[`${entry.round}:${entry.stage}:${entry.build}`] ?? null;
}

/** The landed builds of `round` the board gives words for, each its stage, its line and
 * its words, newest first. */
export function roundLanded(board: Pick<Board, "landed_usage">, round: string):
    { stage: string; build: number; words: UsageWords }[] {
  const prefix = `${round}:`;
  return Object.entries(board.landed_usage ?? {}).flatMap(([key, words]) => {
    if (!key.startsWith(prefix)) return [];
    const rest = key.slice(prefix.length);
    const cut = rest.lastIndexOf(":");
    const build = Number(rest.slice(cut + 1));
    return cut > 0 && Number.isInteger(build) ? [{ stage: rest.slice(0, cut), build, words }] : [];
  }).sort((a, b) => b.build - a.build);
}

/** The usage words of the newest landed build of `round`'s `stage` the board gives
 * words for, the board's recent builds and its open rounds' stages alike; null where
 * it gives none, or where a newer build of that stage among the recent ones did not
 * land. */
export function stageLanded(board: Pick<Board, "recent" | "landed_usage">, round: string,
                            stage: string | null): UsageWords | null {
  if (stage === null) return null;
  const newest = roundLanded(board, round).find((one) => one.stage === stage) ?? null;
  if (newest === null) return null;
  const later = board.recent.some((one) => one.round === round && one.stage === stage && one.build > newest.build);
  return later ? null : newest.words;
}

/** The popover's section of a landed build's usage: its words as text and their longer
 * form folded behind the section's button, which opens by keyboard and by touch. */
export function usageSection(stage: string | null, words: UsageWords): Section {
  const text = landedWords(stage, words).text;
  return section(`${USAGE_HEAD} of ${stage ?? "the build"}`, [[{ text }]],
                 words.title ? [{ label: USAGE_MORE, rows: [[{ text: words.title, tone: "dim" }]] }] : []);
}

/** The head of a landed build's usage section (`Usage of B2`, each its own, so its fold
 * opens alone), and its fold's button. */
export const USAGE_HEAD = "Usage";
export const USAGE_MORE = "How to read this figure";

/** What the line of a landed build says of its usage (`B2 landed: inside its usual
 * range: …`), from the board's words for it, and their longer form. */
export function landedWords(stage: string | null, landed: UsageWords): UsualWords {
  return { text: `${stage ?? "The build"} landed: ${landed.text}`, title: landed.title };
}

/** How long building usually takes in `repo`, and its title: `usually built in`, the
 * guess for a small project with too few builds (`a guess: built in`), or `usual time not
 * known yet`. */
function timeWords(repo: string, usual: Readonly<Record<string, Usual>>, lengths: Lengths): UsualWords {
  const entry = usualOf(usual, repo);
  if (entry === null || entry.low_s === null || entry.high_s === null) {
    return { text: "usual time not known yet", title: entry ? tooFew(repo, entry) : "" };
  }
  const range = rangeWord(entry.low_s, entry.high_s, lengths);
  if (entry.guess) {
    return { text: `a guess: built in ${range}`,
             title: `${tooFew(repo, entry)} Until then this is a guess for a project of its size, not from its own builds.` };
  }
  return { text: `usually built in ${range}`,
           title: `Building usually takes ${range} in ${repo}, from the builder's start to the hand-over for review, `
             + `by its last ${entry.builds} builds. Fixes, checks and landing come after.` };
}

/** Usage words the board gives under `key`, a repo's found in any letter case; null where
 * there are none. */
export function usageOf(usage: Readonly<Record<string, UsageWords>> | undefined,
                        key: string | null | undefined): UsageWords | null {
  if (!usage || !key) return null;
  if (usage[key]) return usage[key];
  const lower = key.toLowerCase();
  const found = Object.entries(usage).find(([name]) => name.toLowerCase() === lower);
  return found ? found[1] : null;
}

/** Words joined as the line reads them: the time first, then the usage, each title after
 * the other. */
function joined(time: UsualWords, usage: UsageWords | null): UsualWords {
  if (usage === null) return time;
  return { text: `${time.text} · ${usage.text}`, title: [time.title, usage.title].filter(Boolean).join(" ") };
}

/** The commission states of a stage that is not yet commissioned and will be built here:
 * every one but done, skipped and standing for a child round. */
const NOT_COMMISSIONED = (state: string): boolean => !["done", "none", "child"].includes(state);

/** What the line of a stage not yet commissioned says, and its title: how long building
 * usually takes in its repo and how much a build there usually uses, as both stand today
 * (`B4 not commissioned yet, usually built in 20m to 2h 45m · usually 0.1 to 0.5 of the
 * 100 points of Backup's week, if it all ran there; cloud checks not counted`), the usage
 * left out where the board gives none. Null for a line with a build, no stage, no repo, or
 * a commission that is done, skipped or stands for a child round. */
export function plannedWords(line: Line, usual: Readonly<Record<string, Usual>>,
                             usage: Readonly<Record<string, UsageWords>> | undefined,
                             columns: readonly Column[], lengths: Lengths): UsualWords | null {
  if (line.building || !line.stage || !line.repo) return null;
  const commission = cellAt(line, columns, "commission");
  if (commission === null || !NOT_COMMISSIONED(commission.state)) return null;
  const words = joined(timeWords(line.repo, usual, lengths), usageOf(usage, line.repo));
  return { text: `${line.stage} not commissioned yet, ${words.text}`, title: words.title };
}

function tooFew(repo: string, entry: Usual): string {
  return `${repo} shows a usual time after ${entry.needed} builds; it has ${entry.builds}.`;
}

// --- phrases -------------------------------------------------------------------------------

/** A phrase's parts as the board shows them: every part. A round's own line with none
 * reads `nothing owed`; a stage's line with none reads nothing, its markers say it. */
export function phraseParts(phrase: readonly PhrasePart[], { roundLine = true } = {}): PhrasePart[] {
  if (phrase.length === 0) return roundLine ? [{ text: "nothing owed", code: "-", weight: "quiet" }] : [];
  return [...phrase];
}

/** What a part shows: its code, or its words where it has none. */
export function partCode(part: PhrasePart): string {
  return part.code || part.text;
}

/** How many characters a name or a branch keeps on one line. */
export const ONE_LINE = 40;

/** A name or a branch as the board writes it: whole on one line up to `ONE_LINE`
 * characters; longer, on two lines, broken after the hyphen nearest its middle. A text
 * with no hyphen stays on one line. */
export function lineBreak(text: string): string[] {
  if (text.length <= ONE_LINE) return [text];
  let best = -1;
  for (let at = text.indexOf("-"); at !== -1 && at < text.length - 1; at = text.indexOf("-", at + 1)) {
    if (best === -1 || Math.abs(at + 1 - text.length / 2) < Math.abs(best + 1 - text.length / 2)) best = at;
  }
  return best === -1 ? [text] : [text.slice(0, best + 1), text.slice(best + 1)];
}

// --- groups, filters and folds -------------------------------------------------------------

/** The groups in the order the board draws them. */
export const GROUPS = ["yours", "stuck", "moving", "wrapping"] as const;
export type Group = (typeof GROUPS)[number];

const GROUP_LABELS: Record<Group, string> = {
  yours: "Your turn", stuck: "Stuck or red", moving: "Moving", wrapping: "Wrapping up",
};
const CHIP_LABELS: Record<Group, string> = {
  yours: "Your turn", stuck: "Stuck", moving: "Moving", wrapping: "Wrapping up",
};

export function groupLabel(group: Group): string {
  return GROUP_LABELS[group];
}

/** A filter: every round, or one group's. */
export type Filter = "all" | Group;

/** The filter chips with their counts: `All`, `Your turn 14`, `Stuck 3`. */
export function chips(board: Board): { filter: Filter; label: string }[] {
  const n = (group: Group) => board.rounds.filter((one) => one.group === group).length
    + (group === "stuck" ? board.unreadable.length : 0);
  return [{ filter: "all", label: "All" },
          ...GROUPS.map((group) => ({ filter: group, label: `${CHIP_LABELS[group]} ${n(group)}` }))];
}

/** The projects the picker lists: each with an open round, in name order. */
export function projectsOf(board: Board): string[] {
  return [...new Set(board.rounds.map((one) => one.project))].sort();
}

export const ALL_PROJECTS = "All projects";

/** The open rounds' head: `Open rounds` and how many. */
export function openCount(board: Board): string {
  return String(board.rounds.length + board.unreadable.length);
}

/** One group as drawn: its rounds, and for `stuck` the rounds that can't be read. */
export interface GroupView {
  group: Group;
  label: string;
  rounds: Round[];
  unreadable: Unreadable[];
}

/** The order the board keeps while a popover is open: each group's round names. */
export type Held = { group: Group; names: string[] }[];

const isGroup = (word: string): word is Group => (GROUPS as readonly string[]).includes(word);

/** The groups to draw, with none empty. With `held`, the rounds keep the group and place
 * they had when it was taken, so nothing moves under the pointer: a round's cells are
 * the new value's, a round no longer open leaves, and a round new since goes at the end
 * of its own group. */
export function arrange(board: Board, held: Held | null = null): GroupView[] {
  const byName = new Map(board.rounds.map((one) => [one.name, one]));
  const placed = new Map<Group, Round[]>(GROUPS.map((group) => [group, []]));
  const seen = new Set<string>();
  for (const { group, names } of held ?? []) {
    for (const name of names) {
      const one = byName.get(name);
      if (one && !seen.has(name)) {
        placed.get(group)!.push(one);
        seen.add(name);
      }
    }
  }
  for (const one of board.rounds) {
    if (seen.has(one.name)) continue;
    placed.get(isGroup(one.group) ? one.group : "moving")!.push(one);
  }
  return GROUPS.map((group) => ({ group, label: groupLabel(group), rounds: placed.get(group)!,
                                  unreadable: group === "stuck" ? board.unreadable : [] }))
    .filter((view) => view.rounds.length + view.unreadable.length > 0);
}

/** The order to keep from the groups as drawn. */
export function holdOf(groups: readonly GroupView[]): Held {
  return groups.map((view) => ({ group: view.group, names: view.rounds.map((one) => one.name) }));
}

/** Whether a round shows under the filter and the project picked (null for all). */
export function isShown(round: Round, filter: Filter, project: string | null): boolean {
  return (filter === "all" || round.group === filter) && (project === null || round.project === project);
}

/** Whether an unreadable round shows: under `All` and `Stuck`, and under a project pick
 * only when its name is in that project. */
export function isUnreadableShown(one: Unreadable, filter: Filter, project: string | null): boolean {
  return (filter === "all" || filter === "stuck")
    && (project === null || one.name === project || one.name.startsWith(`${project}/`));
}

/** The filter and project that show `round`: each one that hides it set to the value
 * that shows it, the other left alone. */
export function revealing(round: Round, filter: Filter, project: string | null)
  : { filter: Filter; project: string | null } {
  return { filter: filter === "all" || filter === round.group ? filter : "all",
           project: project === null || project === round.project ? project : null };
}

/** A fold's key in the set of what is unfolded. */
export function foldKey(name: string, fold: string): string {
  return `${name}|${fold}`;
}

/** The key that closes the closed rounds' fold. */
export const CLOSED_FOLD = "closed";

/** The lines a round draws, given what is unfolded. */
export function linesShown(round: Round, unfolded: ReadonlySet<string>): Line[] {
  return round.lines.filter((line) => line.fold === null || unfolded.has(foldKey(round.name, line.fold)));
}

/** The `+N` beside the lead stage's label, and its accessible name; null with nothing
 * folded under it. */
export function moreLabel(round: Round, unfolded: ReadonlySet<string>): { text: string; label: string } | null {
  const n = round.folds.more;
  if (n === 0) return null;
  const open = unfolded.has(foldKey(round.name, "more"));
  return { text: open ? "−" : `+${n}`,
           label: open ? `Fold ${count(n, "other stage")} of ${round.slug}`
                       : `Show ${count(n, "other stage")} of ${round.slug}` };
}

/** How many markers a fold's small rail draws before `+N`. */
export const FOLD_MARKS = 14;

/** The folds under a round with more than four other stages: `7 builds landed` and `31
 * stages not started: 14 ready to start, 9 held by questions, 9 built in child rounds`,
 * each with the cells of its small rail (at most 14) and how many more there are. */
export function foldsOf(round: Round, columns: readonly Column[])
  : { fold: string; text: string; cells: Cell[]; more: number }[] {
  const made = [];
  const cellsOf = (fold: string, column: string) => {
    const all = round.lines.filter((line) => line.fold === fold)
      .map((line) => cellAt(line, columns, column)).filter((one): one is Cell => one !== null);
    return { cells: all.slice(0, FOLD_MARKS), more: Math.max(0, all.length - FOLD_MARKS) };
  };
  const { landed, not_started: later } = round.folds;
  if (landed > 0) {
    const doneMarks = Array.from({ length: Math.min(landed, FOLD_MARKS) },
                                 (): Cell => ({ state: "done", word: null, count: null, settled: true, here: false,
                                                step_state: "done", by: null, who: null }));
    made.push({ fold: "landed", text: count(landed, "build landed", "builds landed"), cells: doneMarks,
                more: Math.max(0, landed - FOLD_MARKS) });
  }
  if (later.n > 0) {
    const parts = [later.ready ? `${later.ready} ready to start` : "",
                   later.held ? `${later.held} held by questions` : "",
                   later.child ? `${later.child} built in child rounds` : ""].filter(Boolean);
    const head = count(later.n, "stage not started", "stages not started");
    made.push({ fold: "not-started", text: parts.length ? `${head}: ${parts.join(", ")}` : head,
                ...cellsOf("not-started", "commission") });
  }
  return made;
}

/** The closed rounds' fold: `20 closed rounds`. */
export function closedFoldText(closed: readonly Closed[]): string {
  return count(closed.length, "closed round");
}

/** A closed round's words: `closed Nov 20`, with how it ended when that wasn't a close. */
export function closedWords(one: Closed, clock: Times): string {
  const when = one.ended_at ? `closed ${clock.date(one.ended_at)}` : "closed";
  return one.how && one.how !== "closed" ? `${when}, ${one.how}` : when;
}

/** The slug of a round's name (`project/slug`). */
export function slugOf(name: string): string {
  const at = name.indexOf("/");
  return at === -1 ? name : name.slice(at + 1);
}

/** Whether the board names more than one project, so a round line says its project. */
export function isManyProjects(board: Board): boolean {
  return new Set(board.rounds.map((one) => one.project)).size > 1;
}

/** An unreadable round's words: its name, what the page says of it, and rounds' reason
 * and fix where the phrase goes. */
export const UNREADABLE_LEAD = "Moxi can't read this round";
export function unreadableWords(one: Unreadable): string {
  return one.fix ? `${one.reason} ${one.fix}` : one.reason;
}

// --- what waits on the operator ------------------------------------------------------------

/** The three kinds of the operator's items, as the address and the record route name them. */
export type ItemKind = "question" | "decision" | "wait";

/** What a popover of one thing opens, as the address and the record route name it: one
 * of the operator's items, or one ruling of a round or a project. */
export type ViewKind = ItemKind | "ruling";

/** One item of the operator's, with where it is drawn. */
export interface Item {
  kind: ItemKind;
  /** The round (`<project>/<slug>`) or the project that holds it. */
  holder: string;
  id: string;
  text: string | null;
  /** The open round it belongs to, or null when no round is open for the item. */
  round: string | null;
}

const ITEM_ORDER: ItemKind[] = ["question", "decision", "wait"];

/** Every item of the operator's, in the walk's order: the rounds in the board's order, and in each
 * its questions, its decisions and its jobs; then the items of
 * a project, or of a round not on the board, in that order by kind. A decision that says
 * why it is not put to the operator (`not_put`) is not the operator's and is left out. */
export function itemsOf(board: Board, order: readonly string[] = board.rounds.map((one) => one.name)): Item[] {
  const open = new Set(board.rounds.map((one) => one.name));
  const all: Item[] = [];
  const add = (kind: ItemKind, holder: string, id: string, text: string | null) =>
    all.push({ kind, holder, id, text, round: open.has(holder) ? holder : null });
  board.waiting.questions.forEach((one: Entry) => add("question", one.holder, one.id, one.text));
  board.waiting.decisions.filter((one: Entry) => !one.not_put)
    .forEach((one: Entry) => add("decision", one.holder, one.id, one.text));
  board.waiting.waits.forEach((one: Job) => add("wait", one.round, one.id, one.text));
  const place = new Map(order.map((name, at) => [name, at]));
  const rank = (item: Item) => (item.round !== null && place.has(item.round) ? place.get(item.round)! : order.length);
  return all.map((item, at) => ({ item, at }))
    .sort((a, b) => rank(a.item) - rank(b.item)
           || ITEM_ORDER.indexOf(a.item.kind) - ITEM_ORDER.indexOf(b.item.kind) || a.at - b.at)
    .map(({ item }) => item);
}

/** The waiting line's counts, each a number and its words, in order; a kind with none
 * is left out: `38` `questions in 10 rounds`, `4` `decisions`, `5` `jobs`. */
export function waitingCounts(board: Board): { n: string; words: string }[] {
  const items = itemsOf(board);
  const of = (kind: ItemKind) => items.filter((one) => one.kind === kind);
  const questions = of("question");
  const rounds = new Set(questions.map((one) => one.holder)).size;
  const made = [];
  if (questions.length) {
    made.push({ n: String(questions.length),
                words: `${questions.length === 1 ? "question" : "questions"} in ${count(rounds, "round")}` });
  }
  const decisions = of("decision").length;
  if (decisions) made.push({ n: String(decisions), words: decisions === 1 ? "decision" : "decisions" });
  const jobs = of("wait").length;
  if (jobs) made.push({ n: String(jobs), words: jobs === 1 ? "job" : "jobs" });
  return made;
}

export const WAITING_LEAD = "Waiting on you";
export const NOTHING_WAITS = "Nothing waits on you.";
export const WALK_BUTTON = "Go through in order";

/** The phone's waiting line: `50 wait on you in 14 rounds`. */
export function phoneWaiting(board: Board): string {
  const items = itemsOf(board);
  if (items.length === 0) return NOTHING_WAITS;
  const holders = new Set(items.map((one) => one.holder)).size;
  return `${items.length} ${items.length === 1 ? "waits" : "wait"} on you in ${count(holders, "round")}`;
}

/** The walk's foot: `1 of 38`. */
export function walkFoot(at: number, n: number): string {
  return `${at + 1} of ${n}`;
}

/** Where the walk goes from `at` by `step` (1 or -1); it stops at either end. */
export function walkStep(at: number, step: number, n: number): number {
  return Math.min(Math.max(at + step, 0), Math.max(n - 1, 0));
}

// --- addresses -----------------------------------------------------------------------------

/** The address of one of the operator's items. */
export type ItemAddress = { kind: ItemKind; holder: string; id: string };

/** What an address names, including the former Key so its old links get a foot line. */
export type Address =
  | { kind: "round"; round: string }
  | { kind: "card"; round: string }
  | { kind: "switch"; round: string; switch: string }
  | { kind: "step"; round: string; column: string; stage: string | null }
  | ItemAddress
  | { kind: "ruling"; holder: string; id: string }
  | { kind: "walk"; item: ItemAddress | null }
  | { kind: "key" };

const ITEM_KINDS: readonly string[] = ["question", "decision", "wait"];
/** The kinds an address names one thing by: an item's, and `ruling`. A `shown/` address,
 * the older name of a ruling's, opens the ruling. */
const VIEW_KINDS: readonly string[] = [...ITEM_KINDS, "ruling"];
const OLD_KINDS: Record<string, ViewKind> = { shown: "ruling" };
const enc = encodeURIComponent;

function holderSegments(holder: string): string {
  const at = holder.indexOf("/");
  return at === -1 ? `${enc(holder)}/-` : `${enc(holder.slice(0, at))}/${enc(holder.slice(at + 1))}`;
}

/** The address of what is open, each segment encoded; `""` for nothing open. */
export function addressRoute(address: Address | null): string {
  if (address === null) return "";
  switch (address.kind) {
    case "round": return `round/${holderSegments(address.round)}`;
    case "card": return `card/${holderSegments(address.round)}`;
    case "switch": return `switch/${holderSegments(address.round)}/${enc(address.switch)}`;
    case "step": return `step/${holderSegments(address.round)}/${enc(address.column)}`
      + (address.stage ? `/${enc(address.stage)}` : "");
    case "walk": return address.item ? `walk/${addressRoute(address.item)}` : "walk";
    case "key": return "key";
    default: return `${address.kind}/${holderSegments(address.holder)}/${enc(address.id)}`;
  }
}

/** The address a route names, or null for an unrecognized route. */
export function parseAddress(route: string): Address | null {
  const parts = route.replace(/^\/+|\/+$/g, "").split("/");
  let words: string[];
  try {
    words = parts.map((one) => decodeURIComponent(one));
  } catch {
    return null;
  }
  const holder = (project: string, slug: string) => (slug === "-" ? project : `${project}/${slug}`);
  const [kind, project, slug, ...rest] = words;
  if (kind === "key" && words.length === 1) return { kind: "key" };
  if (kind === "walk") {
    if (words.length === 1) return { kind: "walk", item: null };
    const item = parseAddress(parts.slice(1).join("/"));
    return item && ITEM_KINDS.includes(item.kind) ? { kind: "walk", item: item as ItemAddress }
                                                  : null;
  }
  if (!project || !slug) return null;
  if ((kind === "round" || kind === "card") && rest.length === 0 && slug !== "-") {
    return { kind, round: `${project}/${slug}` };
  }
  if (kind === "switch" && slug !== "-" && rest.length === 1 && rest[0]) {
    return { kind: "switch", round: `${project}/${slug}`, switch: rest[0] };
  }
  if (kind === "step" && slug !== "-" && (rest.length === 1 || rest.length === 2) && rest[0]) {
    return { kind: "step", round: `${project}/${slug}`, column: rest[0], stage: rest[1] || null };
  }
  const named = OLD_KINDS[kind] ?? kind;
  if (VIEW_KINDS.includes(named) && rest.length === 1 && rest[0]) {
    return { kind: named as ViewKind, holder: holder(project, slug), id: rest[0] };
  }
  return null;
}

/** The record route's query for what an address names; null for a round's row, the walk and the key. */
export function recordQuery(address: Address): string | null {
  const query = (pairs: Record<string, string | null>) => Object.entries(pairs)
    .filter(([, value]) => value).map(([key, value]) => `${key}=${enc(value!)}`).join("&");
  switch (address.kind) {
    case "round": return null;
    case "card": case "switch": return `api/record?${query({ what: "card", round: address.round })}`;
    case "step": return `api/record?${query({ what: "step", round: address.round, column: address.column,
                                               stage: address.stage })}`;
    case "walk": case "key": return null;
    default: return `api/record?${query({ what: address.kind, round: address.holder, id: address.id })}`;
  }
}

/** The record route's query for one ruling of a round or project, with the newest ruling
 * that replaces it. */
export function rulingQuery(holder: string, id: string): string {
  return `api/record?what=ruling&round=${enc(holder)}&id=${enc(id)}`;
}

const ITEM_NOUNS: Record<ViewKind, string> = {
  question: "Question", decision: "Decision", wait: "Job", ruling: "Ruling",
};

/** What an address names, for the foot when it is no longer open:
 * `<what> is no longer open`. */
export function noLongerOpen(address: Address): string {
  switch (address.kind) {
    case "round": return `${address.round} is no longer open`;
    case "card": return `The card of ${address.round} is no longer open`;
    case "switch": return `Switch ${address.switch} of ${address.round} no longer waits on you`;
    case "step": return `${stepName(address.column, address.stage)} on ${address.round} is no longer open`;
    case "walk": return "Nothing waits on you; the walk is no longer open";
    case "key": return "The key is no longer open";
    default: return `${ITEM_NOUNS[address.kind]} ${address.id} of ${address.holder} is no longer open`;
  }
}

/** Whether an address still names something the board holds. A step's round is open,
 * a card's round is open or closed, and an item is waiting. A ruling is not on the board:
 * its address opens whatever waits, and its record says whether there is such a ruling. */
export function isOpenNow(address: Address, board: Board): boolean {
  const items = itemsOf(board);
  const hasItem = (kind: ItemKind, holder: string, id: string) =>
    items.some((one) => one.kind === kind && one.holder === holder && one.id === id);
  switch (address.kind) {
    case "round": return board.rounds.some((one) => one.name === address.round)
      || board.closed.some((one) => one.name === address.round)
      || board.unreadable.some((one) => one.name === address.round);
    case "card": return board.rounds.some((one) => one.name === address.round)
      || board.closed.some((one) => one.name === address.round);
    case "switch": return (board.waiting.switches ?? []).some((one) => one.round === address.round
                                                                  && one.id === address.switch);
    case "step": return board.rounds.some((one) => one.name === address.round)
      || board.recent.some((one) => one.round === address.round && one.stage === address.stage);
    case "walk": return items.length > 0 && (address.item === null
      || hasItem(address.item.kind, address.item.holder, address.item.id));
    case "key": return false;
    case "ruling": return true;
    default: return hasItem(address.kind, address.holder, address.id)
      || (address.kind === "question" && parkedOf(board, address.holder, address.id) !== null);
  }
}

/** An item's address. */
export function itemAddress(item: Item): ItemAddress {
  return { kind: item.kind, holder: item.holder, id: item.id };
}

// --- popovers ------------------------------------------------------------------------------

/** A piece of a popover's line: text, in mono for a command, path or commit; `tone`
 * for a done or failed word or a dim one; `keepsBreaks` for text whose line breaks are
 * kept, such as the operator's words; `open` an address it opens; `session` a Sessions
 * page route it links to. */
export interface Piece {
  text: string;
  mono?: boolean;
  keepsBreaks?: boolean;
  tone?: "done" | "failed" | "dim" | "strong";
  open?: Address;
  session?: string;
}
export type Row = Piece[];

/** A section of a popover: its head, its lines, the lines folded behind a button, and
 * commands in a mono well. */
export interface Section {
  head: string | null;
  rows: Row[];
  folds: { label: string; rows: Row[] }[];
  wells: string[];
}

const section = (head: string | null, rows: Row[] = [], folds: Section["folds"] = [],
                 wells: string[] = []): Section => ({ head, rows, folds, wells });

/** How many events a popover shows before `All N events`. */
export const EVENTS_SHOWN = 4;
/** How many pending CI jobs show before they fold. */
export const PENDING_SHOWN = 3;

/** What the page needs to word a record. */
export interface Context {
  today: string;
  home: string | null;
  now: number | null;
  clock: Times;
  /** ui's `times`, the shared formatter's moments. */
  times: Times;
  /** ui's `duration`, the shared formatter's lengths. */
  duration: Duration;
  /** Whether the Sessions page is installed, so session addresses are links. */
  hasSessions?: boolean;
  /** The kind of one of the operator's items in a round, by its id. */
  kindOf?: (round: string, id: string) => ItemKind | null;
}

function eventsSection(events: readonly Happened[], ctx: Context): Section | null {
  if (events.length === 0) return null;
  const row = (one: Happened): Row => [
    { text: `${timeWord(one.at, ctx.today, ctx.clock)}  `, mono: true, tone: "dim" },
    { text: [one.words ?? one.type ?? "event", one.of].filter(Boolean).join(" ") },
    ...(one.by ? [{ text: `, by ${one.by}`, tone: "dim" as const }] : []),
  ];
  const cut = Math.max(0, events.length - EVENTS_SHOWN);
  return section("What happened", events.slice(cut).map(row),
                 cut ? [{ label: `All ${events.length} events`, rows: events.slice(0, cut).map(row) }] : []);
}

const CI_ORDER = ["red", "pending", "green"];

function ciSection(ci: NonNullable<RecordValue["ci"]>, ctx: Context): Section {
  const head = `CI at ${shortCommit(ci.commit)}, read ${timeWord(ci.at, ctx.today, ctx.clock)}: ${ci.reading ?? "not read"}`;
  const jobs = [...ci.jobs].sort((a, b) => CI_ORDER.indexOf(a.reading ?? "") - CI_ORDER.indexOf(b.reading ?? ""));
  const row = (job: (typeof jobs)[number]): Row => {
    const ids = jobIds(job.url);
    return [
      { text: `${job.reading ?? "-"} `, tone: job.reading === "red" ? "failed" : job.reading === "green" ? "done" : "dim" },
      { text: job.name ?? job.workflow ?? "a job" },
      ...(ids ? [{ text: `  ${ids}`, mono: true, tone: "dim" as const }] : []),
    ];
  };
  const shown = jobs.filter((one) => one.reading !== "green" && one.reading !== "pending").map(row);
  const pending = jobs.filter((one) => one.reading === "pending");
  const green = jobs.filter((one) => one.reading === "green");
  const folds = [];
  if (pending.length > PENDING_SHOWN) folds.push({ label: `${count(pending.length, "job")} pending`, rows: pending.map(row) });
  else shown.push(...pending.map(row));
  if (green.length) folds.push({ label: `${count(green.length, "green job")}`, rows: green.map(row) });
  return section(head, shown, folds);
}

/** A CI job's run and job ids from its address, `run 446 job 135`, or null. */
export function jobIds(url: string | null): string | null {
  const found = url ? /\/runs\/(\d+)(?:\/job\/(\d+))?/.exec(url) : null;
  return found ? `run ${found[1]}${found[2] ? ` job ${found[2]}` : ""}` : null;
}

/** Checks run shown at once, newest first; the earlier ones fold. */
export const RUNS_SHOWN = 2;

/** The checks run, newest first: the newest `RUNS_SHOWN` shown and the rest folded. */
function runsSection(runs: NonNullable<RecordValue["runs"]>, ctx: Context): Section {
  const newest = [...runs].sort((a, b) => (epoch(b.at) ?? 0) - (epoch(a.at) ?? 0));
  const earlier = newest.slice(RUNS_SHOWN);
  return section("Checks run", newest.slice(0, RUNS_SHOWN).flatMap((one) => runRows(one, ctx)),
                 earlier.length ? [{ label: count(earlier.length, "earlier run"),
                                     rows: earlier.flatMap((one) => runRows(one, ctx)) }] : []);
}

/** A check step in words: `local check` for the local one, else its name. */
export function checkWord(step: string | null): string {
  return step === null ? "check" : step === "check.local" ? "local check" : step;
}

function runRows(run: NonNullable<RecordValue["runs"]>[number], ctx: Context): Row[] {
  const passed = run.exit_code === 0;
  const what = run.exit_code === null ? "ran" : passed ? "passed" : `failed (exit ${run.exit_code})`;
  const took = run.duration_s === null ? "" : ` in ${ctx.duration(run.duration_s)}`;
  const rows: Row[] = [[
    { text: `${checkWord(run.step)} ` },
    { text: what, tone: run.exit_code === null ? undefined : passed ? "done" : "failed" },
    { text: `${took} at ` }, { text: shortCommit(run.commit), mono: true },
    ...(run.lane ? [{ text: ` on lane ${run.lane}` }] : []),
    { text: `, ${timeWord(run.at, ctx.today, ctx.clock)}` },
  ]];
  if (run.output) rows.push([{ text: tildePath(run.output, ctx.home), mono: true, tone: "dim" }]);
  return rows;
}

function findingsWords(findings: { blocker: number; major: number; minor: number; note: number }): string {
  const parts = (["blocker", "major", "minor", "note"] as const)
    .filter((key) => findings[key] > 0).map((key) => `${findings[key]} ${key}`);
  return parts.length ? parts.join(", ") : "no findings";
}

function verdictRows(verdict: NonNullable<RecordValue["verdicts"]>[number], ctx: Context): Row[] {
  const head: Row = [
    { text: verdict.verdict ?? "no verdict",
      tone: verdict.verdict === "fold-first" ? "failed" : verdict.verdict === "publishable" ? "done" : "strong" },
    { text: [verdict.version !== null ? ` on v${verdict.version}` : "",
             verdict.pass ? `, pass ${verdict.pass}` : "",
             verdict.at ? `, ${timeWord(verdict.at, ctx.today, ctx.clock)}` : "",
             verdict.by ? `, by ${verdict.by}` : "",
             verdict.model ? ` (${verdict.model})` : ""].join("") },
  ];
  const rows: Row[] = [head, [{ text: `Findings: ${findingsWords(verdict.findings)}`
    + (verdict.open ? `; ${verdict.open} open` : "") }]];
  if (verdict.report) rows.push([{ text: verdict.report, mono: true, tone: "dim" }]);
  return rows;
}

const SEVERITY_ORDER = ["blocker", "major", "minor", "note"];

function factRow(fact: { key: string; value: string }, ctx: Context): Row {
  const mono = ["worktree", "branch", "target", "head"].includes(fact.key);
  const text = ["opened", "commissioned"].includes(fact.key)
    ? timeWord(fact.value, ctx.today, ctx.clock)
    : fact.key === "worktree" ? tildePath(fact.value, ctx.home) : fact.value;
  const value: Piece = { text, mono };
  return [{ text: `${fact.key} `, tone: "dim" }, value];
}

/** A step's times, from its cell on the board: when it became due and when it was
 * settled, each a moment with its day in words, and how long it took; null when rounds
 * names neither. */
export function timesSection(cell: Cell | null, ctx: Context): Section | null {
  if (cell === null) return null;
  const rows: Row[] = [];
  const moment = (label: string, at: string | null | undefined): void => {
    if (epoch(at) === null) return;
    rows.push([{ text: `${label} `, tone: "dim" },
               { text: ctx.times.near(at!, { words: true, ...(ctx.now === null ? {} : { now: ctx.now }) }) }]);
  };
  moment("Due from", cell.from_at);
  moment("Done at", cell.done_at);
  const took = cell.settled ? tookWord(cell, { now: ctx.now, duration: ctx.duration }) : "";
  if (took) rows.push([{ text: "Took ", tone: "dim" }, { text: took }]);
  return rows.length ? section("Times", rows) : null;
}

function placePiece(place: StartedIn, ctx: Context): Piece {
  const route = sessionRoute(place);
  return { text: sessionWords(place), mono: true, session: ctx.hasSessions ? route ?? undefined : undefined };
}

/** Where a build started and where its workers worked, for a stage-step record. */
export function workerSections(record: RecordValue, ctx: Context): Section[] {
  const made: Section[] = [];
  if (record.started_in) made.push(section("Started in", [[placePiece(record.started_in, ctx)]]));
  if (record.workers?.length) {
    made.push(section("Worked on in", record.workers.map((worker): Row => [
      { text: `${worker.role} `, tone: "strong" }, placePiece(worker, ctx),
      ...(worker.ended ? [{ text: `; ended: ${worker.ended.why}`, tone: "dim" as const }] : []),
    ])));
  }
  return made;
}

/** A round's parked stages in a line for each thing that parks them, a mark or a level:
 * the stages, `parked`, then what parks them and its pointer as the board says them
 * (`said`): `B1, B3 parked (project's mark, record comms:4)`. */
export function holdLines(held: readonly OnHold[] | undefined): string[] {
  const together = new Map<string, string[]>();
  for (const one of held ?? []) together.set(one.said, [...(together.get(one.said) ?? []), one.stage]);
  return [...together].map(([said, stages]) => `${stages.join(", ")} parked (${said})`);
}

/** A step record's sections, in the record's order: build sessions, facts, the step's
 * times (from `cell`, its cell on the board), CI, checks run, verdicts, open findings,
 * drift, finish gates, decisions, the operator's items, settled questions, fixes owed,
 * what the close waits for, the next step, and what happened. */
export function stepSections(record: RecordValue, ctx: Context, cell: Cell | null = null): Section[] {
  const made: (Section | null)[] = [...workerSections(record, ctx)];
  const round = record.round ?? "";
  if (record.facts?.length) made.push(section(null, record.facts.map((one) => factRow(one, ctx))));
  made.push(timesSection(cell, ctx));
  if (record.ci) made.push(ciSection(record.ci, ctx));
  if (record.runs?.length) made.push(runsSection(record.runs, ctx));
  if (record.verdicts?.length) {
    made.push(section(record.verdicts.length === 1 ? "Verdict" : "Verdicts",
                      record.verdicts.flatMap((one) => verdictRows(one, ctx))));
  }
  const findings = record.findings;
  if (findings && (findings.open.length || findings.rest)) {
    const open = [...findings.open].sort((a, b) =>
      SEVERITY_ORDER.indexOf(a.severity ?? "note") - SEVERITY_ORDER.indexOf(b.severity ?? "note"));
    const row = (one: (typeof open)[number]): Row => [
      { text: `${one.id} `, mono: true },
      { text: `${one.severity ?? "finding"}: `, tone: one.severity === "blocker" || one.severity === "major" ? "failed" : "strong" },
      { text: one.text ?? "" },
    ];
    const rows = open.map(row);
    if (findings.rest) rows.push([{ text: `and ${findings.rest} not open`, tone: "dim" }]);
    made.push(section(open.length ? `${count(open.length, "open finding")}` : "No open finding", rows));
  }
  const drift = record.drift;
  if (drift) {
    const rows: Row[] = [];
    if (drift.why) rows.push([{ text: drift.why }]);
    if (drift.moved !== null) rows.push([{ text: `The target moved ${count(drift.moved, "commit")}.` }]);
    if (drift.meeting.length) rows.push([{ text: "Both changed: ", tone: "dim" }, { text: drift.meeting.join(", "), mono: true }]);
    if (drift.ignored.length) rows.push([{ text: "Ignored: ", tone: "dim" }, { text: drift.ignored.join(", "), mono: true }]);
    if (drift.shared.length) rows.push([{ text: "Shared: ", tone: "dim" }, { text: drift.shared.join(", "), mono: true }]);
    made.push(section(drift.owed ? "Drift: a re-check is owed" : "Drift", rows));
  }
  const gates = record.gates;
  if (gates && (gates.unmet.length || gates.actions.length)) {
    const rows: Row[] = gates.unmet.flatMap((one) => {
      const row: Row[] = [[{ text: one.number !== null ? `Gate ${one.number}: ` : "", tone: "strong" }, { text: one.reason }]];
      if (one.fix) row.push([{ text: one.fix, mono: true, tone: "dim" }]);
      return row;
    });
    rows.push(...gates.actions.map((one): Row => [
      { text: `${one.kind ?? "action"} ` }, { text: one.state ?? "", tone: "dim" },
      ...(one.landing ? [{ text: ` ${one.landing}`, mono: true }] : []),
    ]));
    made.push(section(gates.unmet.length ? `Finish gates: ${gates.unmet.length} unmet` : "Finish", rows));
  }
  if (record.decisions) {
    const { n, majors, unruled } = record.decisions;
    made.push(section("Decisions", [[{ text: `${count(n, "decision")}, ${count(majors, "major")}, ${unruled} unruled` }]]));
  }
  if (record.items?.length) {
    made.push(section("Waiting on you", record.items.map((id): Row => {
      const kind = ctx.kindOf?.(round, id) ?? null;
      return [kind ? { text: id, open: { kind, holder: round, id } } : { text: id }];
    })));
  }
  if (record.settled?.length) {
    made.push(section("Settled", record.settled.map((one): Row => [
      { text: `${one.id} `, tone: "strong" }, { text: one.text ?? "" },
      ...(one.chose ? [{ text: `; chose ${one.chose}`, tone: "dim" as const }] : []),
      ...(one.ruling ? [{ text: `. ${one.ruling}`, tone: "dim" as const }] : []),
    ])));
  }
  if (record.fixes?.length) {
    made.push(section("Fixes owed", record.fixes.map((one): Row => [
      { text: one.id, mono: true }, { text: `, owed since ${timeWord(one.since, ctx.today, ctx.clock)}`, tone: "dim" },
    ])));
  }
  if (record.close?.length) made.push(section("The close waits for", record.close.map((one): Row => [{ text: one }])));
  if (record.next) made.push(nextSection(record, ctx));
  made.push(eventsSection(record.events ?? [], ctx));
  return made.filter((one): one is Section => one !== null);
}

function nextSection(record: RecordValue, _ctx: Context): Section {
  const next = record.next!;
  const who = next.by ? `, owed by ${next.by}${next.who ? ` (${next.who})` : ""}` : "";
  const head = `Next: ${stepName(record.column ?? "", record.stage ?? null)}, ${next.state}${who}`;
  const rows: Row[] = next.waits.flatMap((one) => {
    const row: Row[] = [[{ text: "Waits: ", tone: "dim" }, { text: one.reason }]];
    if (one.fix) row.push([{ text: one.fix, mono: true, tone: "dim" }]);
    return row;
  });
  if (next.questions.length) rows.push([{ text: `Held by ${next.questions.join(", ")}`, tone: "dim" }]);
  return section(head, rows, [], next.then);
}

/** A step popover's head: the step and stage, then the round and the state in words. */
export function stepHead(record: RecordValue, cell: Cell | null): { title: string; sub: string } {
  const name = record.round ?? "";
  const state = cell ? stateWords(cell) : record.state ?? "";
  const word = record.word && !state.includes(record.word) ? `, ${record.word}` : "";
  return { title: stepName(record.column ?? "", record.stage ?? null), sub: `${name}, ${state}${word}` };
}

/** A round's card: its head and sections. Each row of its newest rulings opens that
 * ruling's view by its id. */
export function cardView(record: RecordValue, ctx: Context): { title: string; sub: string; sections: Section[] } {
  const facts: Row[] = [];
  const fact = (key: string, value: string | null | undefined, mono = false) => {
    if (value) facts.push([{ text: `${key} `, tone: "dim" }, { text: value, mono }]);
  };
  fact("flow", record.flow);
  fact("opened", record.opened ? timeWord(record.opened, ctx.today, ctx.clock) : null);
  fact("standing", record.standing);
  const stages = record.stages;
  if (stages) {
    fact("stages", [`${stages.finished} finished`, `${stages.building} building`,
                    `${stages.not_started} not started`].join(", "));
  }
  // What finishes left behind (a worktree, a scratch folder, a branch, a merge's
  // checkout): `moxi rounds show` lists each one with why.
  if (record.kept) fact("left at finish", `${record.kept} (moxi rounds show lists each)`);
  if (record.rulings !== undefined) fact("rulings", String(record.rulings));
  const made: Section[] = [];
  if (record.description) made.push(section(null, [[{ text: record.description }]]));
  made.push(section(null, facts));
  if (record.ended) {
    made.push(section(`Ended ${timeWord(record.ended.at, ctx.today, ctx.clock)}, ${record.ended.how ?? "closed"}`,
                      (record.ends ?? []).map((one): Row => [{ text: `${one.stage} `, tone: "strong" },
                                                             { text: one.how, tone: one.how === "landed" ? "done" : "dim" }])));
  } else if (record.phrase?.length) {
    made.push(section("Where it is", [record.phrase.map((one): Piece => ({
      text: one === record.phrase![record.phrase!.length - 1] ? one.text : `${one.text}, `,
      tone: one.weight === "bad" ? "failed" : one.weight === "yours" ? "strong" : undefined }))]));
  }
  if (record.newest_rulings?.length) {
    const holder = record.name ?? "";
    // Each ruling with the operator's words and the question it answers beneath it.
    made.push(section("Newest rulings", record.newest_rulings.flatMap((one): Row[] => [
      [holder ? { text: one.id, tone: "strong", open: { kind: "ruling", holder, id: one.id } }
              : { text: `${one.id} `, tone: "strong" },
       { text: one.text ?? "" },
       { text: ` ${timeWord(one.at, ctx.today, ctx.clock)}`, tone: "dim" }],
      ...rulingWords(one.said, one.answers).map((text): Row => [{ text, tone: "dim", keepsBreaks: true }]),
    ])));
  }
  const events = eventsSection(record.events ?? [], ctx);
  if (events) made.push(events);
  return { title: slugOf(record.name ?? ""), sub: record.project ?? "", sections: made };
}

/** The round's switches that wait on the operator, for its card: what each is, how it
 * is done, and the command that records it. */
export function switchesOf(board: Board, round: string)
  : { id: string; what: string; how: string | null; command: string | null }[] {
  return (board.waiting.switches ?? []).filter((one) => one.round === round)
    .map((one) => ({ id: one.id, what: one.what || one.key || one.id, how: one.how, command: one.once_done }));
}

/** What a decision is, in one line. */
export const DECISION_IS = "A decision the build made that its design didn't, for you to accept or reject.";
export const FORECLOSES = "It closes off a capability.";
export const HOLDS_CLOSE = "It holds the round's close.";
export const ANSWER_LEAD = "To answer: tell the round's lead. The lead records it with";
export const READ_PASSAGE = "Read the whole passage";
export const PASSAGE_LINES = 7;

/** A passage as it reads: the source's hard-wrapped lines joined within each paragraph,
 * and a paragraph, a list item, a heading or a fenced block still starting a line. */
export function passageText(text: string): string {
  const out: string[] = [];
  let fenced = false;
  for (const raw of text.split("\n")) {
    const line = raw.trimEnd();
    const fence = line.trimStart().startsWith("```");
    const starts = fenced || fence || line === "" || /^\s*([-*+]|\d+[.)]|#+|>|\|)\s/.test(line);
    const last = out.length - 1;
    if (!starts && last >= 0 && out[last] !== "" && !out[last].trimStart().startsWith("```") && !fenced) {
      out[last] = `${out[last]} ${line.trim()}`;
    } else {
      out.push(line);
    }
    if (fence) fenced = !fenced;
  }
  return out.join("\n").replace(/\n{3,}/g, "\n\n").trim();
}

/** A waiting item's or a ruling's popover: its head, its text, its lines, its options, its
 * passage, a question's references (`seeWords`, drawn after the passage) and the command
 * that records an answer. */
export interface ItemView {
  title: string;
  sub: string;
  text: string;
  lines: string[];
  options: { key: string; text: string }[];
  passage: { from: string; text: string } | null;
  see: string;
  answer: string;
}

/** Where a pointer points, as a path: `file:versions/design-v3.md#Q2` reads
 * `versions/design-v3.md`. */
export function pointerPath(pointer: string): string {
  return pointer.replace(/^file:/, "").replace(/#.*$/, "");
}

/** The stages a question holds, in words: `Holds B1`, `Holds every stage`; empty when it
 * holds none. */
export function holdsWords(item: { blocks?: string[]; blocks_word?: string | null }): string {
  if (item.blocks_word === "all") return "Holds every stage";
  if (item.blocks?.length) return `Holds ${item.blocks.join(", ")}`;
  return "";
}

/** A question's references, in words: `See: file:design.md#rule, comms:12.`; empty when
 * it has none. */
export function seeWords(see: string[] | null | undefined): string {
  return see?.length ? `See: ${see.map(pointerWord).join(", ")}.` : "";
}

/** The rulings made since a question was asked, in words: `Ruled since it was asked:
 * ui-pages C36, C38 (and 4 more).`, a holder named once for rulings of it in a row;
 * empty when none was. */
export function sinceWords(since: Since | null | undefined): string {
  if (!since || !since.count) return "";
  let last: string | null = null;
  const said = since.newest.map((one) => {
    const named = one.holder === last ? one.id : `${slugOf(one.holder)} ${one.id}`;
    last = one.holder;
    return named;
  });
  const more = since.count - said.length;
  return `Ruled since it was asked: ${said.join(", ")}${more > 0 ? ` (and ${more} more)` : ""}.`;
}

/** The lines said under a ruling's sentence: the operator's words kept with it, then the
 * question or decision it answers, and the option it chose by key and line. */
export function rulingWords(said: string | null | undefined, answers: Answered | null | undefined): string[] {
  const lines = said ? [`Said: ${said}`] : [];
  if (!answers) return lines;
  lines.push(`Answers ${answers.id}: ${answers.text ?? ""}`.trim());
  if (answers.chose) lines.push(`Chose ${answers.chose}${answers.line ? `: ${answers.line}` : ""}`);
  return lines;
}

export function itemView(record: RecordValue, ctx: Context): ItemView {
  const item = record.item ?? ({} as NonNullable<RecordValue["item"]>);
  const kind = (record.what ?? "question") as ViewKind;
  const ruling = kind === "ruling" ? record.ruling ?? null : null;
  const holder = ruling ? record.holder ?? "" : item.holder ?? item.round ?? "";
  const age = ageWord(item.at, { now: ctx.now, duration: ctx.duration });
  const asked = (verb: string) => (age ? `${verb} ${age} ago` : "");
  const lines: string[] = [];
  let options: ItemView["options"] = [];
  let passage: ItemView["passage"] = null;
  let see = "";
  if (kind === "question") {
    lines.push([holdsWords(item), asked("asked")].filter(Boolean).join("; ") + ".");
    if (item.replied) {
      const record = item.replied.record
        ? pointerWord(item.replied.record) : "no pointer";
      lines.push(`You replied (${record}); not yet paired.`);
    }
    const since = sinceWords(item.since);
    if (since) lines.push(since);
    options = (item.options ?? []).map((one) => ({ key: one.key, text: one.text }));
    if (record.passage && item.from) passage = { from: `From ${pointerPath(item.from)}`, text: passageText(record.passage) };
    see = seeWords(item.see);
  } else if (kind === "decision") {
    lines.push(DECISION_IS);
    const from = [item.from ? `From ${item.from}` : "", item.by ? `found by ${item.by}` : "",
                  item.stage ? `on ${item.stage}` : ""].filter(Boolean).join(", ");
    if (from) lines.push(`${from}.`);
    if (item.forecloses) lines.push(FORECLOSES);
    options = (item.options ?? []).map((one) => ({ key: one.key, text: one.text }));
  } else if (kind === "wait") {
    const from = [item.by ? `Asked by ${item.by}` : "Asked", item.report ? `in ${item.report}` : "",
                  item.at ? timeWord(item.at, ctx.today, ctx.clock) : ""].filter(Boolean).join(" ");
    lines.push(`${from}.`, HOLDS_CLOSE);
  } else if (ruling) {
    lines.push(...rulingWords(ruling.said, ruling.answers));
    if (ruling.record) lines.push(`Recorded ${pointerWord(ruling.record)}.`);
    if (ruling.at) lines.push(`Ruled ${timeWord(ruling.at, ctx.today, ctx.clock)}.`);
    const newer = record.replaced_by;
    if (newer) {
      lines.push(`Replaced by ${newer.id}: ${newer.text ?? ""}`.trim());
      lines.push(...rulingWords(newer.said, newer.answers));
    }
  }
  const id = ruling ? ruling.id : item.id;
  return { title: `${ITEM_NOUNS[kind]} ${id}`, sub: holder.includes("/") ? slugOf(holder) : `${holder}, the project`,
           text: (ruling ? ruling.text : item.text) ?? "", lines: lines.filter((one) => one !== "."), options, passage,
           see, answer: record.answer ?? "" };
}

// --- acting --------------------------------------------------------------------------------

/** A holder's lead: a round's from the board, a project's from any of its rounds led by
 * the project's lead. Null for a round on the board with no lead, and for a project one
 * of whose rounds has none (such a round would read its project's lead if it had one);
 * undefined when the board can't tell. */
export function leadOf(board: Board): (holder: string) => string | null | undefined {
  return (holder) => {
    if (holder.includes("/")) {
      const round = board.rounds.find((one) => one.name === holder);
      return round ? round.lead?.name ?? null : undefined;
    }
    const rounds = board.rounds.filter((one) => one.project === holder);
    const led = rounds.find((one) => one.lead?.from === "project");
    if (led) return led.lead!.name;
    return rounds.some((one) => one.lead === null) ? null : undefined;
  };
}

/** Whether a holder's lead is its project's: a round's whose lead the board reads as
 * the project's, and a project's own item's. */
export function leadFromProject(board: Board): (holder: string) => boolean {
  return (holder) => !holder.includes("/")
    || board.rounds.find((one) => one.name === holder)?.lead?.from === "project";
}

/** What the popover says of a prepared answer: the option it marks `recommended` and the
 * line over the passage, `The lead recommends b, sure: high: <why>`; null when there is
 * none or it was prepared for other options. */
export function preparedView(prepared: Prepared | null | undefined, lead: string | null | undefined)
  : { recommend: string; line: string } | null {
  if (!prepared || !prepared.current || !prepared.recommend) return null;
  const who = !prepared.by || prepared.by === lead ? "The lead" : prepared.by;
  const sure = prepared.sure ? `, sure: ${prepared.sure}` : "";
  const why = prepared.why ? `. ${prepared.why}` : "";
  return { recommend: prepared.recommend, line: `${who} recommends ${prepared.recommend}${sure}${why}` };
}

/** The word on a recommended option. */
export const RECOMMENDED = "recommended";

/** A parked question's entry, or null when it is not parked. */
export function parkedOf(board: Board, holder: string, id: string): Entry | null {
  return (board.waiting.parked_questions ?? []).find((one) => one.holder === holder && one.id === id) ?? null;
}

/** The parked questions, round by round in the board's order, each with what it waits
 * for, if anything. */
export function parkedGroups(board: Board, order: readonly string[] = board.rounds.map((one) => one.name))
  : { holder: string; rows: { id: string; text: string; until: string | null }[] }[] {
  const groups = new Map<string, { id: string; text: string; until: string | null }[]>();
  for (const one of board.waiting.parked_questions ?? []) {
    const rows = groups.get(one.holder) ?? [];
    rows.push({ id: one.id, text: one.text ?? "", until: one.until ? `until ${one.until}` : null }); // noqa: MX7 -- until is a stage
    groups.set(one.holder, rows);
  }
  const rank = (holder: string) => (order.includes(holder) ? order.indexOf(holder) : order.length);
  return [...groups.entries()].map(([holder, rows]) => ({ holder, rows }))
    .sort((a, b) => rank(a.holder) - rank(b.holder) || a.holder.localeCompare(b.holder));
}

export const PARKED_HEAD = "Parked questions";

/** A parked question's line: `Parked by C3 at 11:40`, with `until <what>` when it waits
 * for something; empty when the record holds no parking. */
export function parkingWords(record: RecordValue, today: string, clock: Times): string {
  const ruling = record.ruling;
  if (!ruling || record.item?.state !== "parked") return "";
  const at = ruling.at ? ` at ${timeWord(ruling.at, today, clock)}` : "";
  const until = record.item?.until ? `, until ${record.item.until}` : ""; // noqa: MX7 -- until is a stage
  return `Parked by ${ruling.id}${at}${until}`;
}

/** Whether a stage has an open build to drop: its line's commission is done and its
 * finish is not. The drop's confirm reads the build itself. */
export function hasOpenBuild(round: Round, columns: readonly Column[], stage: string | null): boolean {
  if (!stage) return false;
  const line = round.lines.find((one) => one.stage === stage && one.kind !== "stage");
  if (!line) return false;
  return cellAt(line, columns, "commission")?.state === "done" && cellAt(line, columns, "finish")?.state !== "done";
}

/** What the drop's confirm says of one build, as `GET /api/drop` gives it. */
export interface DropFacts {
  round: string;
  stage: string;
  open: boolean;
  reason: string | null;
  branch: string | null;
  builder: string | null;
  at: string | null;
  tip: string | null;
  folders: { kind: string; path: string; goes: boolean; why: string | null }[];
  refs: string[];
}

/** The drop's confirm, in the drop's own terms: what ends, what it removes if nothing
 * would be lost, what it removes from the remote, what it keeps and what it records. */
export function dropLines(facts: DropFacts, today: string, home: string | null, clock: Times)
  : { head: string; rows: string[] }[] {
  const when = facts.at ? timeWord(facts.at, today, clock) : "at a time not on record";
  const made = [{ head: "Ends", rows: [
    `The open build of ${facts.stage} on branch ${facts.branch ?? "(none)"}, commissioned ${when}`
      + `${facts.builder ? ` by ${facts.builder}` : ""}.`,
    "The stage stays in the plan and owed: it can be commissioned again, or taken out of the plan by your ruling."] }];
  made.push({ head: "Removes, if nothing in them would be lost", rows: facts.folders.length
    ? facts.folders.map((one) => `The ${one.kind} ${tildePath(one.path, home)}: `
                                 + (one.goes ? "will be removed" : `will be kept: ${one.why ?? "it fails the removal rule"}`))
    : ["No folder of this build is on disk."] });
  made.push({ head: "Removes from the remote", rows: facts.refs.length
    ? facts.refs.map((ref) => `${ref}; a ref the remote refuses stays for moxi rounds drop --leftovers --refs`)
    : ["No CI ref of this build."] });
  made.push({ head: "Keeps", rows: [
    `The branch ${facts.branch ?? "(none)"}${facts.tip ? ` at ${shortCommit(facts.tip)}` : ""}, with every commit on it, `
      + "and the round's log, questions and holds as they are."] });
  made.push({ head: "Records", rows: [`Your drop of ${facts.stage}'s build, with the page as the pointer.`] });
  return made;
}

/** The drop's receipt: what the drop did, and whether the lead was told. */
export function dropReceipt(receipt: { state: string; reason?: string | null; record?: string | null;
                                       removed?: string[]; kept?: { path: string; why: string | null }[];
                                       refs?: string[]; unscanned?: string[];
                                       message?: { to: string | null; at: string | null; id: string | null } | null;
                                       not_told?: string | null; to?: string | null },
                            today: string, home: string | null, clock: Times): string[] {
  if (receipt.state !== "recorded" && receipt.state !== "recorded-not-told") {
    return [receipt.reason ?? "The drop was refused."];
  }
  const made = ["Dropped.", ...(receipt.record
    ? [`Recorded with ${pointerWord(receipt.record)}`] : [])];
  for (const one of receipt.removed ?? []) made.push(`Removed ${tildePath(one, home)}`);
  for (const one of receipt.kept ?? []) made.push(`Kept ${tildePath(one.path, home)}: ${one.why ?? "it fails the removal rule"}`);
  for (const one of receipt.refs ?? []) made.push(`Ref ${one}`);
  for (const one of receipt.unscanned ?? []) made.push(`Not scanned: ${one}`);
  if (receipt.message?.id) {
    made.push(`Told ${receipt.message.to} at ${receipt.message.at ? timeWord(receipt.message.at, today, clock) : ""}, `
              + `comms ${receipt.message.id}`);
  } else if (receipt.not_told) {
    made.push(`Not told: ${receipt.not_told}`);
  } else {
    made.push("No lead was told: the round has no lead, or comms is not installed.");
  }
  return made;
}

// --- the strip -----------------------------------------------------------------------------

export const STRIP_HEAD = "Last acted on";
export const STRIP_CAPTION = "the ten builds with the newest recorded step, all projects; not live activity";
export const STRIP_EMPTY = "No build is on record yet.";
export const SHOW_LINE = "Show its round";

/** The step a strip card opens: its stage's first step not settled, else its last. */
export function stripStep(entry: Recent): string | null {
  const steps = entry.steps.map((id, at) => ({ id, cell: entry.cells[at] ?? null }))
    .filter((one) => one.cell !== null);
  if (steps.length === 0) return null;
  return (steps.find((one) => !one.cell!.settled) ?? steps[steps.length - 1]).id;
}

/** A strip card's build, the same wherever a live update moves the card in the strip. */
export function stripKey(entry: Recent): string {
  return `${entry.round}#${entry.build}`;
}

/** How a strip card says the state of the step its build is on. */
const ON_STATES: Record<string, string> = { ready: "owed", waiting: "waits", "not-due": "not due" };

/** The step a strip card's build is on, in words: the step and what it waits for, such as
 * `check owed` or `verify waits`; `landed` or `dropped` once the build has ended. With
 * `since`, how long the step has been due, an owed step reads `check 14m`. */
export function onWords(on: Recent["on"], since = ""): string {
  if (!on) return "";
  const step = on.step === "verify-build" || on.step === "verify-design" ? "verify" : on.step;
  const state = ON_STATES[on.state];
  if (since && on.state === "ready") return `${step} ${since}`;
  return state ? `${step} ${state}` : step;
}

/** How long the step a strip card's build is on has been due, in the shared form; empty
 * once the build has ended, or where rounds can't name it. */
export function onSince(entry: Recent, lengths: Lengths): string {
  if (!entry.on || entry.on.state === "done") return "";
  const cell = entry.cells[entry.steps.indexOf(entry.on.step)] ?? null;
  return cell === null || cell.settled ? "" : ageWord(cell.from_at, lengths);
}

/** What a strip card says of its build's first step that failed, in its stage's order:
 * `CI red`, `sent back`, or the step and `failed`, such as `check failed`; null while no
 * step of an open build has failed. */
export function failedWords(entry: Recent): string | null {
  if (entry.on?.state === "done") return null;
  const at = entry.cells.findIndex((cell) => cell?.state === "failed");
  if (at < 0) return null;
  const word = entry.cells[at]!.word;
  if (word === "red") return "CI red";
  if (word === "back") return "sent back";
  return `${entry.steps[at]} failed`;
}

/** A strip card's words: the slug and stage, how long since its newest act, and the step
 * its build is on with the time on it (`check 14m`), or the step that failed in its
 * place. Its name says the time on the step in full: `check owed for 14m`. */
export function stripCard(entry: Recent, lengths: Lengths): { slug: string; stage: string; age: string; on: string;
                                                              label: string } {
  const slug = slugOf(entry.round);
  const age = ageWord(entry.act_at, lengths);
  const since = onSince(entry, lengths);
  const failed = failedWords(entry);
  const on = failed ?? onWords(entry.on, since);
  const said = failed ?? `${onWords(entry.on)}${since ? ` for ${since}` : ""}`;
  return { slug, stage: entry.stage, age, on,
           label: `${slug} ${entry.stage}${said ? `, ${said}` : ""}${age ? `, ${age} ago` : ""}` };
}

/** A strip card's tabs: each of its stage's steps, with its cell. */
export function stripTabs(entry: Recent, columns: readonly Column[]): { column: Column; cell: Cell | null }[] {
  return entry.steps.map((id, at) => ({
    column: columns.find((one) => one.id === id) ?? { id, label: id, part: "stage" },
    cell: entry.cells[at] ?? null,
  }));
}

// --- the page's states and foot ------------------------------------------------------------

export const READING = "Reading…";
/** How long the page waits before it says `Reading…`. */
export const READING_AFTER_MS = 400;
export const CANT_READ = "Moxi can't read rounds";
export const EMPTY_HEAD = "No round is open";
export const EMPTY_TEXT = "A round opens when a lead runs moxi rounds open on your go. Its rail appears here at once, "
  + "with the design's steps and a line per build.";
export const OPEN_ROUNDS = "Open rounds";

/** The one line the page shows while the server reads its first board: how many of the
 * open rounds are read, and once all are, that the rest of the board is being made. */
export function readingWords(reading: { done: number; of: number }): string {
  if (reading.of > 0 && reading.done >= reading.of) {
    return `Read ${count(reading.of, "round")}, putting the page together`;
  }
  return `Reading ${reading.done} of ${count(reading.of, "round")}`;
}

/** The foot: `Read 11:40`, when the board's files were read; `, reading again` while a
 * newer board is made (`again`); the parked questions; and the last read's failure while
 * the board shown is an older one. */
export function footWords(board: Board | null, readAt: number | null, failed: string | null, today: string,
                          clock: Times, again = false): string[] {
  const made: string[] = [];
  if (readAt !== null) {
    const read = `Read ${timeWord(readAt, today, clock)}`;
    made.push(failed ? `${read}; the last read failed: ${failed}` : again ? `${read}, reading again` : read);
  }
  const parked = board ? parkedWords(board) : null;
  if (parked) made.push(parked);
  return made;
}

/** The foot's count of parked questions, which opens their list; null for none. */
export function parkedWords(board: Board): string | null {
  return board.waiting.parked > 0 ? count(board.waiting.parked, "parked question") : null;
}

// --- a popover's width ---------------------------------------------------------------------

/** A popover's width: 560 px for a question or a decision, 460 px otherwise. */
export const POP_WIDTH = 460;
export const POP_WIDE = 560;

export function popoverWidth(address: Address | null): number {
  return address && (address.kind === "question" || address.kind === "decision"
                     || (address.kind === "walk" && address.item !== null
                         && ["question", "decision"].includes(address.item.kind))) ? POP_WIDE : POP_WIDTH;
}

// --- the phone -----------------------------------------------------------------------------

/** The width at and under which the page is the phone layout, in px. */
export const PHONE_PX = 720;
export const AT_DESK = "Answer these at your desk.";
/** How many builds in flight the phone's sheet draws. */
const SHEET_BUILDS = 3;

/** The phone sheet's vertical rail: the round line's steps, then up to three builds in
 * flight, each step a row named for the step and its state, with its times when `lengths`
 * is given (`check of B1: owed by builder for 14m`), with `here` only on the step the
 * round is at. */
export function sheetMarks(round: Round, columns: readonly Column[], lengths?: Lengths,
                           sessions: readonly LiveSession[] = [])
  : { attributes: Record<string, string | null> }[] {
  const lines = [round.lines[0], ...round.lines.filter((line) => line.kind === "build").slice(0, SHEET_BUILDS)];
  const at = round.step;
  const made = [];
  for (const [n, line] of lines.entries()) {
    const motion = liveMotion(lineWorker(line, columns), sessions);
    for (const [i, column] of columns.entries()) {
      if (n > 0 && column.part !== "stage") continue;
      const cell = line.cells[i] ?? null;
      if (cell === null) continue;
      const stage = stageOf(column, line);
      const isHere = n === 0 && at !== null && at.step === column.id
        && (column.part !== "stage" || at.stage === stage);
      const here = { ...cell, here: isHere };
      made.push({ attributes: { ...markAttributes(column, stage, round.slug, here, { quiet: true, lengths }),
                                moving: motion === "moving" && stage !== null && cell.here && cell.state === "owed" ? "" : null,
                                stalled: motion === "stalled" && stage !== null && cell.here && cell.state === "owed" ? "" : null,
                                label: `${stepName(column, stage)}: ${stateTimes(here, lengths)}` } });
    }
  }
  return made;
}

/** The questions the sheet lists as text: `Q2 When main itself is red…`. */
export function sheetQuestions(board: Board, round: string): string[] {
  return board.waiting.questions.filter((one) => one.holder === round).map((one) => `${one.id} ${one.text ?? ""}`.trim());
}
