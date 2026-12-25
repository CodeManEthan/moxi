// The page's frame as the view places it: the first `Reading…`, the tab strip with its
// meter, the band above it, the block that stands in for everything else while nothing
// is counted, Cost, the status line at the foot, and over it the dim lines and the reads
// that failed, grouped by cause. Worked out with
// no DOM from the page's reads as they stand. Every piece is the words the page shows, or
// null (or an empty list) when no read carries its fact: the view places what it is given
// and decides nothing.

import { CAPTION, COST_DAYS, costRows, countWords, PRICES_LINK, sessionsRead, whyNotWhole } from "./cost-model.ts";
import type { CostRow, Sum } from "./cost-model.ts";
import { addDays, atWords, dayPart, isDay, seconds, spanShort, whenWord } from "./days.ts";
import type { Clock } from "./days.ts";
import type { DayRow, IndexEvent, Lane, Limits, ModelRow, PassOutcome, Report, Status, Window } from "./feed.ts";
import { SESSION_HARNESSES } from "./harnesses.ts";
import { harnessName, inSentence, isMain, limitLabel, limitsModel, percentWords } from "./limits-model.ts";
import type { LimitsModel } from "./limits-model.ts";

/** One read as the frame takes it; a `Feed` is one. A failed read keeps its last value. */
export interface Read<V> {
  value: V | null;
  /** No read has finished yet. */
  loading: boolean;
  failure: { why: string } | null;
  /** The page server's own words when it refused the read. */
  refused: string | null;
  /** The route answered that the module is gone. */
  gone: boolean;
}

/** A read of the page other than the frame's own three, for the line it gets at the
 * foot when it fails. `what` leads the line: `The chart`. A report is refused while
 * there is no index, which the page already says, so its refusal then has no line. */
export interface OtherRead {
  what: string;
  read: Read<unknown>;
  report: boolean;
}

/** What the frame is worked out from. */
export interface FrameFacts {
  limits: Read<Limits>;
  status: Read<Status>;
  /** The daily report over the 90 days to today under no filter: the Cost rows'. */
  daily: Read<Report<DayRow>>;
  /** The last `index` event, null before the first. */
  event: IndexEvent | null;
  /** What became of the last pass the page asked for, when it did not start. */
  pass: string | null;
  /** Today's dearest sessions, already worded (`most to planner $4.21`), or null. */
  most: string | null;
  /** The whole sum of the sessions the Sessions tab lists; null on another tab, while
   * it lists the running sessions, and until its list is read. */
  listed: Sum | null;
  others: OtherRead[];
  /** The address names nothing the page has. */
  unknownAddress: boolean;
  /** The page server's time, epoch seconds. */
  now: number;
  /** The tab that is open, as `tabOf` names it. */
  tab: string;
  /** Whether the place filter and its tab are by folder: projects is not installed. */
  folders: boolean;
  /** The models with tokens and no price over the last 30 days; null until read. */
  unpriced: string[] | null;
  /** The minutes the recent pace is fitted over, from the leading window's readings;
   * null until they are read. */
  recentMinutes: number | null;
  /** The open session tabs, labelled. */
  sessionTabs: { key: string; label: string; title: string | null }[];
}

/** What shows in place of Cost and everything under it while nothing is counted. */
export interface Nothing {
  /** `empty`: an index with no request in it. `none`: no index this usage reads. */
  state: "empty" | "none";
  title: string;
  text: string;
  /** `Read sessions now`; null while a pass runs and when the page cannot run one. */
  act: string | null;
  /** `Reading new sessions…`, in the act's place while a pass runs. */
  running: string | null;
  /** The command that builds the index, to copy; null when the page can run a pass. */
  command: string | null;
}

/** The Cost group. */
export interface Cost {
  /** The group's name at its left: `Cost`. */
  label: string;
  rows: CostRow[];
  /** Under the first row: `most to planner $4.21, reviewer $3.67`. */
  most: string | null;
  caption: string;
  /** The link beside the caption. */
  prices: string;
  /** `sessions read 19:10`. */
  read: string | null;
}

/** The foot's own line and its act. */
export interface Foot {
  /** `Sessions read 19:10 · 81 files: Claude 72, Codex 8`; while a pass runs it leads
   * with `Reading new sessions…`. Null when neither a pass nor a file is known. */
  line: string | null;
  running: boolean;
  /** The last pass, epoch seconds. */
  lastPass: number | null;
  /** `Read new sessions`; null while a pass runs. */
  act: string | null;
}

/** One dim line over the foot: something the page's figures leave out. A read that
 * failed is in `FailedReads` instead. */
export interface FootLine {
  key: string;
  text: string;
}

/** One read that failed, as a notice lists it: `what` names it (`The limits`), `text`
 * is its whole line (`The limits can't be read: <why>.`). */
export interface FailedRead {
  key: string;
  what: string;
  text: string;
}

/** The reads that failed for one cause, told once as one failure notice: the bold
 * summary, the cause, and with more than one read the fold's words over their names. */
export interface FailedReads {
  key: string;
  /** `The limits can't be read` for one read, `3 reads failed` for more. */
  summary: string;
  /** The cause as the reads gave it: `usage's page server answered 500.` */
  cause: string;
  /** `Show the 3 reads`; null for one read, whose summary names it. */
  more: string | null;
  reads: FailedRead[];
}

export interface Frame {
  /** `Reading…`, until the first of the page's reads has answered. */
  reading: string | null;
  strip: Strip;
  /** The meter at the strip's right end; null on Overview and with no leading window. */
  meter: StripMeter | null;
  band: Band | null;
  /** The fill line, whether or not the band holds it, for Overview's own line. */
  fill: FillLine | null;
  leading: Leading;
  status: StatusLine | null;
  limits: LimitsModel;
  nothing: Nothing | null;
  cost: Cost | null;
  /** Whether the pieces under Cost (the filter line, the chart, the sections) have a
   * place: an index that holds requests, or a status that could not be read. */
  below: boolean;
  foot: Foot | null;
  lines: FootLine[];
  /** The reads that failed, grouped by cause, in the order their first read comes. */
  failures: FailedReads[];
  /** The newest day any answer carried, which every time is worded against. */
  today: string | null;
}

export const READING = "Reading…";
export const COST = "Cost";
export const READ_NEW = "Read new sessions";
export const READING_NEW = "Reading new sessions…";
export const NOTHING_COUNTED = "Nothing counted yet";
export const NOT_READ_YET = "Usage hasn't read any sessions yet";
export const READ_NOW = "Read sessions now";
export const WHAT_USAGE_DOES = "Usage adds up what your sessions cost from the transcripts on this machine, "
  + "and shows your plan limits once a session has reported them.";
export const INDEX_COMMAND = "moxi usage index";
export const COPY = "Copy";
export const COPIED = "Copied";
export const NO_SUCH_VIEW = "There is no such view here.";
/** The foot line's start on Sessions when the sessions it lists have a total not whole. */
export const LISTED_NOT_WHOLE = "These sessions' total is not whole";
/** The reason a window carries when turns is not installed: said nowhere on the page. */
export const NO_TURNS = "turns is not installed";
/** How old the last pass may be when the page opens before the page asks for one, in s. */
export const STALE_AFTER = 600;

/** The newest of the days the page's answers carried; a value that is not a day is
 * left out. */
export function newestDay(...days: (string | null | undefined)[]): string | null {
  const held = days.filter(isDay).sort();
  return held.length ? held[held.length - 1] : null;
}

/** Whether the pieces under Cost have a place: an index that holds requests, or a
 * status that could not be read. False until the status has answered. */
export function hasBelow(status: Read<Status>): boolean {
  const state = status.value;
  if (state === null) return !status.loading;
  return !needsCommand(state) && state.total.requests > 0;
}

/** The path of the Cost rows' report: the daily report over the 90 days to `today`. */
export function costPath(today: string): string {
  return `api/daily?since=${addDays(today, 1 - COST_DAYS) ?? today}&until=${today}`;
}

/** Whether only `moxi usage index` can bring the index up: there is none, or another
 * version of usage wrote it, and the page server refuses a pass over it. */
function needsCommand(status: Status): boolean {
  return status.total.index_version === 0 || /run `moxi usage index`/.test(status.index.note ?? "");
}

/** Whether the page asks for a pass as it opens: an index it can pass over whose last
 * pass is over ten minutes old or never ran. */
export function shouldPass(status: Status | null, now: number): boolean {
  if (status === null || needsCommand(status)) return false;
  const last = status.total.last_pass;
  return last === null || now - last > STALE_AFTER;
}

/** The line a pass that did not start leaves at the foot, or null. */
export function passLine(outcome: PassOutcome): string | null {
  if (outcome.outcome === "refused") return outcome.text;
  if (outcome.outcome === "failed") return `The pass could not be started: ${outcome.why}.`;
  return null;
}

/** The last pass: the newer of the status's and the last event's. */
function lastPass(status: Status | null, event: IndexEvent | null): number | null {
  const times = [status?.total.last_pass ?? null, event?.last_pass ?? null].filter((at): at is number => at !== null);
  return times.length ? Math.max(...times) : null;
}

const ORDER = SESSION_HARNESSES;
const place = (harness: string): number => (ORDER.indexOf(harness) + ORDER.length + 1) % (ORDER.length + 1);

/** How many files each harness's lanes hold, for those that hold any: Claude, Codex,
 * OpenCode, then any other by name. */
export function filesByHarness(lanes: Lane[]): { harness: string; files: number }[] {
  const counts = new Map<string, number>();
  for (const lane of lanes) {
    const harness = lane.harness ?? lane.lane;
    counts.set(harness, (counts.get(harness) ?? 0) + lane.files);
  }
  return [...counts].filter(([, files]) => files > 0).map(([harness, files]) => ({ harness, files }))
    .sort((a, b) => place(a.harness) - place(b.harness) || (a.harness < b.harness ? -1 : 1));
}

/** What an index with no request says usage reads: `It reads the sessions Claude, Codex
 * and OpenCode keep on this machine.`, naming the harnesses the status answer's lanes
 * name, in the files' order. */
export function readsWords(lanes: Lane[]): string {
  const names = [...new Set(lanes.map((lane) => lane.harness ?? lane.lane))]
    .sort((a, b) => place(a) - place(b) || (a < b ? -1 : 1)).map(harnessName);
  if (names.length === 0) return "It reads the sessions kept on this machine.";
  const list = names.length === 1 ? names[0] : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
  return `It reads the sessions ${list} ${names.length === 1 ? "keeps" : "keep"} on this machine.`;
}

/** `81 files: Claude 72, Codex 8, OpenCode 1`, or null with no file. */
function filesWords(lanes: Lane[]): string | null {
  const found = filesByHarness(lanes);
  if (found.length === 0) return null;
  const all = found.reduce((total, item) => total + item.files, 0);
  return `${countWords(all, "file")}: ${found.map((item) => `${harnessName(item.harness)} ${item.files.toLocaleString("en-US")}`).join(", ")}`;
}

/** A lane as a line names it: its harness, with the lane's own id after it for a lane
 * that is not the harness's main one. */
function laneName(lane: Lane): string {
  const harness = lane.harness ?? lane.lane;
  return lane.lane === harness ? harnessName(harness) : `${harnessName(harness)} (${lane.lane})`;
}

/** Whether a lane's folder was never there: the pass could not list it, the index holds
 * nothing for it, and the reason it gave is that the folder (or the database) does not
 * exist. A pass also calls a lane `absent` when its folder is there and could not be
 * read while the index holds nothing for it; that one's reason says something else. */
function neverThere(lane: Lane): boolean {
  return lane.state === "absent" && (!lane.reason || /does not exist|is missing/.test(lane.reason));
}

/** `Codex not read: offline, <reason>` for each lane the last pass did not read. A lane
 * whose folder was never there leaves nothing out and has no line; a folder that is
 * there and could not be read has its line, whatever the index holds for it. */
function laneLines(status: Status): FootLine[] {
  return status.lanes.filter((lane) => lane.state !== "online" && !neverThere(lane)).map((lane) => ({
    key: `lane:${lane.lane}`,
    text: lane.state === null ? `${laneName(lane)} not read yet`
      : `${laneName(lane)} not read: ${lane.state}${lane.reason ? `, ${lane.reason}` : ""}`,
  }));
}

/** `3 files held back: <why>`, or with several reasons each with its count. */
function heldLine(status: Status): FootLine | null {
  const held = status.total.held;
  if (!held) return null;
  const counts = new Map<string, number>();
  for (const lane of status.lanes) {
    for (const { name, value } of lane.held_reasons ?? []) counts.set(name, (counts.get(name) ?? 0) + value);
  }
  if (counts.size === 0) {
    for (const row of status.total.held_rows) counts.set(row.reason, (counts.get(row.reason) ?? 0) + 1);
  }
  const reasons = [...counts].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
  const files = `${countWords(held, "file")} held back`;
  const text = reasons.length === 0 ? files
    : reasons.length === 1 && reasons[0][1] === held ? `${files}: ${reasons[0][0]}`
      : `${files}: ${reasons.map(([reason, count]) => `${reason} (${count})`).join("; ")}`;
  return { key: "held", text };
}

/** A window that could not be read, for a harness whose lanes hold files and for any
 * reason but turns not being installed: `Codex 5-hour limit not read: <reason>`. */
function windowLines(limits: Limits | null, status: Status | null): FootLine[] {
  if (limits === null || status === null) return [];
  const used = new Set(filesByHarness(status.lanes).map((item) => item.harness));
  const out: FootLine[] = [];
  for (const row of limits.rows) {
    if (row.state !== "unavailable" || !row.reason || row.reason === NO_TURNS || !used.has(row.harness)) continue;
    const text = `${harnessName(row.harness)} ${inSentence(limitLabel(row))} limit not read: ${row.reason}`;
    if (!out.some((line) => line.text === text)) out.push({ key: `window:${out.length}`, text });
  }
  return out;
}

/** Why a read failed, was refused, or has no route any more, with no full stop; null for
 * a read that did none of those. */
function readWhy(read: Read<unknown>): string | null {
  const why = read.refused ?? read.failure?.why ?? (read.gone ? "usage's page server has no such read" : null);
  return why === null ? null : why.replace(/\.$/, "");
}

/** The failed reads grouped by their cause, each cause once, in the order of its first
 * read. */
export function failedReads(reads: { key: string; what: string; why: string }[]): FailedReads[] {
  const byWhy = new Map<string, FailedRead[]>();
  for (const { key, what, why } of reads) {
    const one = { key, what, text: `${what} can't be read: ${why}.` };
    const held = byWhy.get(why);
    if (held === undefined) byWhy.set(why, [one]);
    else held.push(one);
  }
  return [...byWhy].map(([why, held], i) => ({
    key: `failed:${i}`,
    summary: held.length === 1 ? `${held[0].what} can't be read` : `${countWords(held.length, "read")} failed`,
    cause: `${why}.`,
    more: held.length === 1 ? null : `Show the ${held.length} reads`,
    reads: held,
  }));
}

// --- the leading window ----------------------------------------------------------------

/** The plan windows' lengths a main limit is led by, in minutes. */
export const FIVE_HOUR = 300;
export const WEEK = 10_080;

/** Whether a limits row is one the page leads with or lines under the head: a fresh
 * 5-hour or 7-day window of its harness's main limit, with its percent, reset and
 * reading time. Home's Usage row takes the same rows. */
export function isTaken(row: Window): boolean {
  return row.state === "fresh" && isMain(row) && (row.window_minutes === FIVE_HOUR || row.window_minutes === WEEK)
    && row.used_percent !== null && seconds(row.resets_at) !== null && seconds(row.observed_at) !== null;
}

/** The window the page leads with, and the other main windows under it. */
export interface Leading {
  lead: Window | null;
  /** The lead's harness's other window, then each other harness's, the harness read
   * most recently first; in each harness the 7-day window before the 5-hour. */
  others: Window[];
}

/**
 * The leading window: the harness whose taken rows hold the newest reading leads, with
 * its 7-day window when that is fresh, else its 5-hour. No harness is named first: a
 * reading's time alone decides (when its figures were last reported), so whichever harness
 * reported last leads. With no taken
 * row there is none, and the page leads with cost.
 */
export function leading(limits: Limits | null): Leading {
  const taken = (limits?.rows ?? []).filter(isTaken);
  if (taken.length === 0) return { lead: null, others: [] };
  const newest = new Map<string, number>();
  for (const row of taken) {
    const at = (seconds(row.seen_at) ?? seconds(row.observed_at)) as number;
    newest.set(row.harness, Math.max(newest.get(row.harness) ?? -Infinity, at));
  }
  const harnesses = [...newest.keys()].sort((a, b) => (newest.get(b) as number) - (newest.get(a) as number));
  const ordered = harnesses.flatMap((harness) => taken.filter((row) => row.harness === harness)
    .sort((a, b) => (b.window_minutes ?? 0) - (a.window_minutes ?? 0)));
  const [lead, ...others] = ordered;
  return { lead, others };
}

/** A window as a sentence names it: `week` and `5-hour` for a main limit, else its
 * label (`weekly Opus`). */
export function windowWord(row: Pick<Window, "harness" | "limit_id" | "window_minutes" | "label">): string {
  if (isMain(row) && row.window_minutes === WEEK) return "week";
  if (isMain(row) && row.window_minutes === FIVE_HOUR) return "5-hour";
  return inSentence(limitLabel(row));
}

/** The page's title, over its summary line. */
export const USAGE_TITLE = "Usage";

/** One piece of the header's summary: a heavy figure, if it has one, then its words. */
export interface SummaryPiece {
  key: "lead" | "cost" | "read";
  strong: string | null;
  text: string;
}

/** The header's summary line, its pieces in order: which window leads (`Codex's week
 * leads`), this window's cost so far (`$412.80 this window`), and when the sessions were
 * last read (`read today 3:50 PM`). A piece no read carries is left out. */
export function headerSummary(facts: { lead: Window | null; cost: string | null; lastPass: number | null;
                                       today: string | null }, clock: Clock): SummaryPiece[] {
  const pieces: SummaryPiece[] = [];
  if (facts.lead !== null) {
    pieces.push({ key: "lead", strong: null, text: `${harnessName(facts.lead.harness)}'s ${windowWord(facts.lead)} leads` });
  }
  if (facts.cost !== null) pieces.push({ key: "cost", strong: facts.cost, text: " this window" });
  if (facts.lastPass !== null) {
    pieces.push({ key: "read", strong: null, text: `read ${whenWord(facts.lastPass, facts.today, clock)}` });
  }
  return pieces;
}

/** What is left of a window, as the page says it: 100 less the used percent the page
 * shows, which is rounded down, so the two always add to 100. */
export function leftOf(used: number): number {
  return 100 - Math.floor(Math.min(100, Math.max(0, used)));
}

/** The meter at the strip's right end: `Claude 38% left`, its bar, and `resets 11:00 PM`
 * unless the window fills before then. */
export interface StripMeter {
  name: string;
  left: string;
  /** The used percent, rounded down, for the bar. */
  value: number;
  /** How much of the window's time has gone, 0 to 100; null when its start is not known. */
  tick: number | null;
  /** `warn` while the window fills before it resets. */
  tone: "warn" | null;
  resets: string | null;
  /** The bar's accessible name. */
  label: string;
  /** `16 h 51 m to the reset`, for the meter's hover. */
  title: string | null;
}

/** The narrowest page, in CSS px, whose strip holds the meter at its right end beside the
 * five fixed tabs and `+ Open…`. */
export const METER_BESIDE_MIN_PX = 880;

/** Whether the meter sits at the strip's right end on a page `width` px wide; on a
 * narrower page it takes a line under the strip, so the tabs keep the strip's width. */
export function meterBeside(width: number): boolean {
  return width >= METER_BESIDE_MIN_PX;
}

export function stripMeter(lead: Window | null, now: number, today: string | null, clock: Clock ): StripMeter | null {
  if (lead === null || lead.used_percent === null) return null;
  const used = Math.floor(Math.min(100, Math.max(0, lead.used_percent)));
  const resets = seconds(lead.resets_at);
  const opened = seconds(lead.opened);
  const full = seconds(lead.full_at);
  const early = full !== null && resets !== null && full < resets;
  const tick = opened !== null && resets !== null && resets > opened
    ? Math.floor(Math.min(100, Math.max(0, 100 * (now - opened) / (resets - opened)))) : null;
  const name = harnessName(lead.harness);
  const left = `${percentWords(100 - used)} left`;
  return {
    name, left, value: used, tick, tone: early ? "warn" : null,
    resets: early || resets === null ? null : `resets ${whenWord(resets, today, clock)}`,
    label: `${name} ${left} of the ${windowWord(lead)}${tick === null ? "" : `, ${tick}% of the window gone`}`,
    title: resets === null ? null : `${spanShort(resets - now)} to the reset`,
  };
}

/** The recent pace as a sentence names it, from the minutes it is fitted over: `the last
 * hour's` at 60, else `the last 45 minutes'`. */
export function recentWords(minutes: number): string {
  return minutes === 60 ? "the last hour's" : `the last ${minutes} minutes'`;
}

/** The fill line: the window that fills soonest before it resets, among the fresh
 * windows the limits answer holds. */
export interface FillLine {
  /** `Claude's week fills at 6:20 PM`. */
  lead: string;
  /** ` at the last hour's pace, 4 h 40 m before the 11:00 PM reset`. */
  rest: string;
  text: string;
  key: string;
}

export function fillLine(limits: Limits | null, recentMinutes: number | null, today: string | null,
                         clock: Clock ): FillLine | null {
  const early = (limits?.rows ?? []).filter((row) => row.state === "fresh").map((row) => ({
    row, full: seconds(row.full_at), resets: seconds(row.resets_at),
  })).filter((item): item is { row: Window; full: number; resets: number } =>
    item.full !== null && item.resets !== null && item.full < item.resets)
    .sort((a, b) => a.full - b.full);
  if (early.length === 0) return null;
  const { row, full, resets } = early[0];
  const lead = `${harnessName(row.harness)}'s ${windowWord(row)} fills ${atWords(full, today, clock)}`;
  const pace = recentMinutes === null ? "" : ` at ${recentWords(recentMinutes)} pace`;
  const reset = dayPart(resets, today, clock);
  const rest = `${pace}, ${spanShort(resets - full)} before the ${reset === null ? "" : `${reset} `}${clock.clock(resets)} reset`;
  return { lead, rest, text: `${lead}${rest}`, key: `${row.harness}/${row.limit_id}/${row.window_minutes ?? ""}` };
}

/** The band above the strip: one line at a time, what went wrong with the index first,
 * then the fill line. */
export interface Band {
  kind: "index" | "fill";
  /** What the line stands for: the index's trouble (`pass`, `index`, `lane:<lane>`,
   * `held`) or the window that fills (`<harness>/<limit_id>/<minutes>`). */
  key: string;
  /** The trouble's own words, as a dim line would have said it; null on the fill line. */
  source: string | null;
  /** The line's heavy start. */
  lead: string;
  rest: string | null;
  /** `Read again` on the index line; `See the pace` on the fill line, on every tab
   * but Overview. */
  act: string | null;
}

export const READ_AGAIN = "Read again";
export const SEE_PACE = "See the pace";
export const STILL_CURRENT = "The plan limits are still current.";

/** The status line at the foot of every tab. */
export interface StatusLine {
  /** `Sessions read today 6:08 AM, 15,452 files`, or `Reading new sessions…`; null when
   * neither a pass nor a file is known. */
  read: string | null;
  /** Each harness's files, for the read's hover: `15,452 files: Claude 14,757, Codex 695`. */
  files: string | null;
  running: boolean;
  lastPass: number | null;
  act: string | null;
  prices: string;
  keys: string;
}

export const PRICES_WORDS = "Costs are API list prices, not a bill";
export const KEYS_WORDS = "1–5 views, / open a session, w close tab";

/** One tab of the strip. */
export interface Tab {
  key: string;
  label: string;
  /** The accessible name where it differs from the label: `Prices, one model has no
   * price`. */
  name: string | null;
  /** `Prices ●`'s mark. */
  mark: boolean;
  closable: boolean;
  /** The hover: a session's full name and start. */
  title: string | null;
}

/** The tab strip: the fixed tabs (Overview alone while nothing is counted), then the
 * open session tabs, then whether `+ Open…` is drawn. */
export interface Strip {
  tabs: Tab[];
  open: string | null;
}

export const OPEN_SESSION = "+ Open…";
const FIXED_LABELS: Record<string, string> = {
  overview: "Overview", windows: "Windows", sessions: "Sessions", projects: "Projects", prices: "Prices",
};

/** The fixed tabs as the install has them, and the session tabs after. */
export function stripModel(input: { folders: boolean; unpriced: string[] | null; counted: boolean;
                                    sessions: { key: string; label: string; title: string | null }[] }): Strip {
  const fixed: Tab[] = Object.entries(FIXED_LABELS).map(([key, label]) => {
    const words = key === "projects" && input.folders ? "Folders" : label;
    const missing = key === "prices" ? (input.unpriced ?? []).length : 0;
    return {
      key, label: words, mark: missing > 0, closable: false, title: null,
      name: missing === 0 ? null : `${words}, ${missing === 1 ? "one model has" : `${missing} models have`} no price`,
    };
  });
  if (!input.counted) return { tabs: fixed.slice(0, 1), open: null };
  return {
    tabs: [...fixed, ...input.sessions.map((tab) => ({ key: tab.key, label: tab.label, name: null, mark: false,
                                                       closable: true, title: tab.title }))],
    open: OPEN_SESSION,
  };
}

/** The models with tokens and no price over the last 30 days, which `Prices ●` stands
 * for: the path of their read. */
export function unpricedPath(today: string): string {
  return `api/models?since=${addDays(today, -29) ?? today}&until=${today}`;
}

/** The models of a models answer that have no price; null while it has not answered. */
export function unpricedOf(report: Report<ModelRow> | null): string[] | null {
  return report === null ? null : report.unpriced_models;
}

/**
 * The frame at `facts.now`.
 *
 * - `Reading…` shows until one of the limits, the status and the Cost report has answered.
 * - The limits are drawn whenever their answer holds a row to draw, in every state.
 * - Until the status has answered nothing else is drawn. With no index this usage reads,
 *   or one with no request in it, the `Nothing counted yet` block stands in for Cost,
 *   the pieces under it and the foot's own line; the dim lines and failed reads still show.
 * - A status that cannot be read hides nothing: Cost and the pieces under it are drawn
 *   from their own reads, and a line says the status could not be read.
 */
export function frameModel(facts: FrameFacts, clock: Clock ): Frame {
  const { limits, status, daily, event, now } = facts;
  const state = status.value;
  const today = newestDay(limits.value?.today, state?.today, daily.value?.today);
  const running = event?.running ?? false;
  const last = lastPass(state, event);
  const none = state !== null && needsCommand(state);
  const empty = state !== null && !none && state.total.requests === 0;
  const up = hasBelow(status);

  let nothing: Nothing | null = null;
  if (none) {
    nothing = { state: "none", title: NOTHING_COUNTED, text: WHAT_USAGE_DOES, act: null, running: null,
                command: INDEX_COMMAND };
  } else if (empty) {
    const day = last === null ? null : dayPart(last, today, clock);
    const looked = last === null ? ""
      : ` It found no sessions when it last looked, ${day === null ? "" : `${day} `}at ${clock.clock(last)}.`;
    nothing = { state: "empty", title: NOT_READ_YET, text: `${readsWords(state.lanes)}${looked}`,
                act: running ? null : READ_NOW, running: running ? READING_NEW : null, command: null };
  }

  const rows = up ? costRows(daily.value) : [];
  const cost: Cost | null = rows.length === 0 ? null
    : { label: COST, rows, most: facts.most, caption: CAPTION, prices: PRICES_LINK, read: sessionsRead(last, today, clock) };

  let foot: Foot | null = null;
  let statusLine: StatusLine | null = null;
  if (up && state !== null) {
    const files = filesWords(state.lanes);
    const lead = running ? READING_NEW : last === null ? null : `Sessions read ${whenWord(last, today, clock)}`;
    const parts = [lead, files].filter((part): part is string => part !== null);
    foot = { line: parts.length ? parts.join(" · ") : null, running, lastPass: last, act: running ? null : READ_NEW };
    const held = state.lanes.reduce((total, lane) => total + lane.files, 0);
    const count = held > 0 ? countWords(held, "file") : null;
    const read = running ? READING_NEW : last === null ? count
      : `Sessions read ${whenWord(last, today, clock, true)}${count === null ? "" : `, ${count}`}`;
    statusLine = { read, files, running, lastPass: last, act: running ? null : READ_NEW, prices: PRICES_WORDS,
               keys: KEYS_WORDS };
  }

  // What went wrong with the index: a pass the page asked for that did not start, what
  // the last pass left to say, a lane not read, files held back. The first rises into
  // the band; the rest stay dim lines.
  const troubles: FootLine[] = [];
  const ended = event !== null && !event.running && event.note ? event.note : state?.index.note ?? null;
  const note = none || ended === null || /^no pass ran first/.test(ended) ? null : ended;
  if (facts.pass !== null && facts.pass !== note && !(none && /moxi usage index/.test(facts.pass))) {
    troubles.push({ key: "pass", text: facts.pass });
  }
  if (note !== null) troubles.push({ key: "index", text: note });
  if (state !== null && !none) {
    troubles.push(...laneLines(state));
    const held = heldLine(state);
    if (held !== null) troubles.push(held);
  }
  const lead = leading(limits.value);
  const fill = fillLine(limits.value, facts.recentMinutes, today, clock);
  const fresh = (limits.value?.rows ?? []).some((row) => row.state === "fresh");
  const first = troubles[0];
  const sentence = (text: string): string => /[.!?]$/.test(text) ? text : `${text}.`;
  const band: Band | null = first !== undefined
    ? { kind: "index", key: first.key, source: first.text,
        lead: sentence(first.text.charAt(0).toUpperCase() + first.text.slice(1)),
        rest: fresh ? STILL_CURRENT : null, act: running || none ? null : READ_AGAIN }
    : fill === null ? null
      : { kind: "fill", key: fill.key, source: null, lead: fill.lead, rest: fill.rest,
          act: facts.tab === "overview" ? null : SEE_PACE };

  const lines: FootLine[] = troubles.slice(1);
  if (up && facts.tab === "sessions" && facts.listed !== null) {
    const why = whyNotWhole(facts.listed);
    if (why !== null) lines.push({ key: "listed", text: `${LISTED_NOT_WHOLE}: ${why}` });
  }
  (limits.value?.notes ?? []).forEach((note, i) => lines.push({ key: `note:${i}`, text: note }));
  lines.push(...windowLines(limits.value, state));
  const reads: OtherRead[] = [
    { what: "The limits", read: limits, report: false },
    { what: "The index's status", read: status, report: false },
    { what: "Cost", read: daily, report: true },
    ...facts.others,
  ];
  const failed: { key: string; what: string; why: string }[] = [];
  reads.forEach(({ what, read, report }, i) => {
    const why = report && (none || state === null && status.loading) ? null : readWhy(read);
    if (why !== null) failed.push({ key: `read:${i}`, what, why });
  });
  if (facts.unknownAddress) lines.push({ key: "address", text: NO_SUCH_VIEW });

  return {
    reading: limits.loading && status.loading && daily.loading ? READING : null,
    strip: stripModel({ folders: facts.folders, unpriced: facts.unpriced, counted: nothing === null,
                        sessions: facts.sessionTabs }),
    meter: facts.tab === "overview" || nothing !== null ? null : stripMeter(lead.lead, now, today, clock),
    band,
    fill,
    leading: lead,
    status: statusLine,
    limits: limitsModel(limits.value, now, clock),
    nothing,
    cost,
    below: up,
    foot,
    lines,
    failures: failedReads(failed),
    today,
  };
}

// --- + Open… ---------------------------------------------------------------------------

/** One session `+ Open…` offers. */
export interface FinderItem {
  harness: string;
  session: string;
  name: string;
  /** `running`, or the session's cost. */
  note: string | null;
}

export const FINDER_TITLE = "Open a session as a tab";
export const FINDER_FIND = "Name, folder or project";
export const FINDER_FOOT = "Enter opens the first. Running ones first, then this window's dearest.";
export const FINDER_FOOT_DAYS = "Enter opens the first. Running ones first, then the last 7 days' dearest.";
export const FINDER_NONE = "No session matches.";
/** How many sessions `+ Open…` lists. */
export const FINDER_TOP = 12;
/** The fewest characters a search takes, as `/api/sessions`' `q` does. */
export const FIND_MIN = 2;

/** The read `+ Open…` lists from: the dearest sessions since the leading window opened
 * (`opened`, ISO 8601), else over the last 7 days; with a search of two characters or
 * more, the sessions of the last 90 days whose name, folder or project holds it. */
export function finderPath(opened: string | null, today: string, find: string): string {
  const text = find.trim();
  const keys: [string, string][] = text.length >= FIND_MIN
    ? [["since", addDays(today, -89) ?? today], ["q", text]]
    : [["since", opened ?? addDays(today, -6) ?? today]];
  keys.push(["top", String(FINDER_TOP)]);
  return `api/sessions?${new URLSearchParams(keys).toString()}`;
}

/** What `+ Open…` lists: the running sessions whose name holds the search, then the
 * read's sessions not already listed, each once. */
export function finderItems(running: { harness: string; session: string; name: string }[],
                            rows: { harness: string; session: string; name: string; cost: string | null }[],
                            find: string): FinderItem[] {
  const text = find.trim().toLowerCase();
  const seen = new Set<string>();
  const out: FinderItem[] = [];
  for (const one of running) {
    const key = `${one.harness}/${one.session}`;
    if (seen.has(key) || (text !== "" && !one.name.toLowerCase().includes(text))) continue;
    seen.add(key);
    out.push({ harness: one.harness, session: one.session, name: one.name, note: "running" });
  }
  for (const row of rows) {
    const key = `${row.harness}/${row.session}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ harness: row.harness, session: row.session, name: row.name, note: row.cost });
  }
  return out;
}
