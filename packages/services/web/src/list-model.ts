// The Services page's list, worked out with no DOM so the Node tests can read it: each
// row's fact, weight, mark, columns and problem line; what rises and in what order; the
// header summary, four tiles, find and kind filters, groups, notices and a timer's timing
// in words. Every string here goes into the page as text.
//
// It reads services' own judgment, each row's verdict and its `cause`, by the table in
// `FACTS`: a pair of cause and verdict state the table does not name reads by its verdict
// state alone (`FALLBACK`), never by the verdict's reason. A raw field is read only for a
// time, a count, a name or a word.

import { epochOf, whenWord } from "./facts.ts";
import type { When } from "./facts.ts";
import { serviceName } from "./feed.ts";
import type { Failure, Row, Rows, Timing } from "./feed.ts";

/** How a fact is drawn: heavy, in the text colour, or dim. */
export type Weight = "heavy" | "text" | "dim";

/** The plain mark states a row or tile can draw (`<moxi-ui-mark plain state="...">`). */
export type MarkState = "running" | "scheduled" | "idle" | "held" | "off" | "done" | "yours" | "failed";

/** Why a row rises above the groups, in the order the risen rows go; null when it stays
 * in its group. */
export type Rise = "fail" | "last-run" | "unknown" | null;

/** The table's columns, in order (the row element adds the chevron column itself). */
export const COLUMNS = [
  { key: "service", label: "Service" },
  { key: "what", label: "What it does" },
  { key: "kind", label: "Kind" },
  { key: "state", label: "State" },
  { key: "act", label: "" },
] as const;

/** The heading row's label for the rows that rise above the groups. */
export const NEEDS_ATTENTION = "Needs attention";

/** A row's fact at line one's right, its weight, whether it rises, and line two. */
export interface RowFact {
  fact: string;
  weight: Weight;
  rise: Rise;
  /** Line two's sentence, on a risen row only; null for none. */
  line: string | null;
}

/** The phrases of a line are joined by this. */
export const JOIN = " · ";
/** Line one's dim words for a row whose runs launch agent sessions. */
export const SPENDS = "spends usage";
/** The group of the user's rows without projects installed, and of Moxi's rows. */
export const YOURS = "Yours";
export const MOXI = "Moxi";
/** The group of the user's rows that name no project, with projects installed. */
export const NO_PROJECT = "No project";

// -- times --------------------------------------------------------------------------------

/** A time services gives, in words against now (`08:19`, `yesterday 22:10`, `Nov 2
 * 08:52`); null when there is none or it isn't one. */
export function timeWords(iso: string | null | undefined, when: When): string | null {
  const at = epochOf(iso ?? null);
  return at === null ? null : whenWord(at, when.now, when.times);
}

/** `words` then ` <time>` when the time is there: a time leaves out its clause when it is
 * absent (`running since` alone reads `running`). */
function clause(words: string, joiner: string, time: string | null): string {
  return time === null ? words : `${words} ${joiner}${time}`;
}

// -- the facts ----------------------------------------------------------------------------

const PLATFORMS: Record<string, string> = { linux: "Linux", darwin: "macOS", win32: "Windows" };

/** The system a row was added on, in words. */
export function systemWord(platform: string | null): string {
  if (platform === null) return "another system";
  return PLATFORMS[platform] ?? platform;
}

function running(row: Row, when: When): string {
  return clause("running", "since ", timeWords(row.since, when));
}

/** A timer's next run in words, when it is known and not past; else null. */
export function nextRunWords(row: Row, when: When): string | null {
  const at = epochOf(row.next_run);
  return at === null || at <= when.now ? null : whenWord(at, when.now, when.times);
}

function withNextRun(text: string, row: Row, when: When): string {
  const next = nextRunWords(row, when);
  return next === null ? text : `${text}${JOIN}next ${next}`;
}

/** Line two of a down daemon: the code its last process exited with, when known. */
function downLine(row: Row): string {
  if (row.exit !== null) return `It exited with code ${row.exit} and is not running.`;
  return row.state === "failed" ? "It failed and is not running." : "It is not running.";
}

/** An armed timer's fact: when it last ran, or that it hasn't, then its next run when
 * known. */
function armed(row: Row, when: When): string {
  const ran = row.last_run === null ? "no run yet" : clause("last ran", "", timeWords(row.last_run.at, when));
  return withNextRun(ran, row, when);
}

/** The fact a timer's last run failed reads: `last run failed at <time>`. */
function lastRunFailed(row: Row, when: When): string {
  return clause("last run failed", "at ", timeWords(row.last_run?.at, when));
}

/** A command's first word without its directory. */
function commandName(argv: Row["argv"]): string | null {
  const first = argv?.[0];
  if (first === null || first === undefined) return null;
  const name = first.split(/[\\/]/).pop() ?? "";
  return name === "" ? null : name;
}

/** Line two of a `last-run` row: what its last run, or its run of failed runs, exited
 * with. The command's name only where it reached this page (not on the phone). */
export function lastRunLine(row: Row, when: When): string {
  const code = row.last_run?.exit ?? null;
  const ended = code === null ? "failed." : `exited with code ${code}.`;
  const streak = row.streak;
  if (streak !== null && streak.count > 1) {
    const since = timeWords(streak.since, when);
    const ends = streak.same_exit ? ended : "failed.";
    return since === null ? `Its last ${streak.count} runs ${ends}` : `Every run since ${since} ${ends}`;
  }
  const name = commandName(row.argv);
  return name === null ? `Its last run ${ended}` : `${name} ${ended}`;
}

type Facts = (row: Row, when: When) => RowFact;

const fact = (text: string, weight: Weight, rise: Rise = null, line: string | null = null): RowFact =>
  ({ fact: text, weight, rise, line });

/** The cause table: each pair of `cause` and verdict state the verdict gives, keyed
 * `<cause> <state>`. */
export const FACTS: Readonly<Record<string, Facts>> = {
  "not-running fail": (row, when) => fact(clause("down", "since ", timeWords(row.ended, when)), "heavy", "fail",
    downLine(row)),
  "missing fail": () => fact("unit missing", "heavy", "fail", "Its unit is missing, so nothing runs it."),
  "missing warn": () => fact("off · unit missing", "text"),
  "not-armed fail": () => fact("not scheduled", "heavy", "fail", "It is on, but its schedule is not armed."),
  "schedule-failed fail": () => fact("schedule failed", "heavy", "fail", "Its schedule failed, so it does not run."),
  "health fail": (row) => fact("failing its health check", "heavy", "fail", row.checked?.line ?? null),
  "last-run warn": (row, when) => fact(lastRunFailed(row, when), "text", "last-run", lastRunLine(row, when)),
  "unknown warn": (row) => fact("can't tell", "text", "unknown", row.verdict.reason || null),
  "running ok": (row, when) => fact(running(row, when), "dim"),
  "health warn": (row, when) => fact(running(row, when), "dim"),
  "listening ok": () => fact("ready, starts on its first connection", "dim"),
  "armed ok": (row, when) => fact(armed(row, when), "dim"),
  "stopped warn": (row, when) => fact(clause("stopped by hand", "at ", timeWords(row.stopped, when)), "text"),
  "off off": () => fact("off", "dim"),
  "switched-off off": () => fact("off", "dim"),
  "running-off warn": (row, when) => fact(`${running(row, when)}${JOIN}off at login`, "dim"),
  "no-login warn": (row, when) => fact(`${running(row, when)}${JOIN}won't start at login`, "text"),
  "login-off warn": () => fact("off, but starts at login", "text"),
  "armed-off warn": () => fact("off, but its schedule is armed", "text"),
  "not-wrapped warn": () => fact("runs not recorded", "text"),
  "removing warn": () => fact("remove not finished", "text"),
  "elsewhere off": (row) => fact(`added on ${systemWord(row.platform)}`, "dim"),
  "not-here off": () => fact("not for this computer", "dim"),
  "no-supervisor off": () => fact("no supervisor here", "dim"),
};

/** A pair the table does not name, by its verdict state alone. */
export const FALLBACK: Readonly<Record<Row["verdict"]["state"], RowFact>> = {
  fail: fact("not working", "heavy", "fail"),
  warn: fact("needs a look", "text"),
  ok: fact("ok", "dim"),
  off: fact("off", "dim"),
};

/** Whether the cause table names the row's pair of cause and verdict state. */
export function named(row: Row): boolean {
  return row.verdict.cause !== null && `${row.verdict.cause} ${row.verdict.state}` in FACTS;
}

/** The row's fact, weight, rise and line two, by the cause table. Line two is kept only
 * on a row that rises. */
export function rowFact(row: Row, when: When): RowFact {
  const found = named(row) ? FACTS[`${row.verdict.cause} ${row.verdict.state}`](row, when)
    : { ...FALLBACK[row.verdict.state] };
  return found.rise === null ? { ...found, line: null } : found;
}

// -- what rises ---------------------------------------------------------------------------

const RISE_ORDER: Record<Exclude<Rise, null>, number> = { fail: 0, "last-run": 1, unknown: 2 };

const byName = (a: Row, b: Row): number => serviceName(a).localeCompare(serviceName(b)) || a.id.localeCompare(b.id);

/** The rows that rise, in order: every fail, the one that went down first first, those
 * with no time after them, ties by name; then `last-run`, the oldest last run first, ties
 * and a missing time by name; then `unknown`, by name. */
export function risen(rows: readonly Row[], when: When): Row[] {
  const found = rows.map((row) => ({ row, rise: rowFact(row, when).rise }))
    .filter((item): item is { row: Row; rise: Exclude<Rise, null> } => item.rise !== null);
  const at = (row: Row, rise: Exclude<Rise, null>): number | null =>
    epochOf((rise === "fail" ? row.ended : row.last_run?.at) ?? null);
  return found.sort((a, b) => {
    const rank = RISE_ORDER[a.rise] - RISE_ORDER[b.rise];
    if (rank !== 0) return rank;
    if (a.rise !== "unknown") {
      const x = at(a.row, a.rise);
      const y = at(b.row, b.rise);
      if (x !== null && y !== null && x !== y) return x - y;
      if ((x === null) !== (y === null)) return x === null ? 1 : -1;
    }
    return byName(a.row, b.row);
  }).map((item) => item.row);
}

// -- the counts ---------------------------------------------------------------------------

/** The first group's buckets, in the order they show, and the pairs each holds. A row
 * that does not rise and is in none of them is `other`. */
export const BUCKETS: readonly { label: string; pairs: readonly string[] }[] = [
  { label: "running", pairs: ["running ok", "running-off warn", "no-login warn", "health warn"] },
  { label: "ready", pairs: ["listening ok"] },
  { label: "on schedule", pairs: ["armed ok", "not-wrapped warn"] },
  { label: "stopped by hand", pairs: ["stopped warn"] },
  { label: "off", pairs: ["off off", "switched-off off", "login-off warn", "armed-off warn", "missing warn"] },
  { label: "being removed", pairs: ["removing warn"] },
  { label: "not run here", pairs: ["elsewhere off", "not-here off", "no-supervisor off"] },
];
export const OTHER = "other";

/** The bucket of a row that does not rise; null for one that rises. */
export function bucketOf(row: Row, when: When): string | null {
  if (rowFact(row, when).rise !== null) return null;
  const pair = `${row.verdict.cause} ${row.verdict.state}`;
  return BUCKETS.find((bucket) => bucket.pairs.includes(pair))?.label ?? OTHER;
}

export interface Count {
  label: string;
  n: number;
}

/** The first group's counts: each bucket that is not zero, in order. Every row that does
 * not rise is in exactly one. */
export function counts(rows: readonly Row[], when: When): Count[] {
  const by = new Map<string, number>();
  for (const row of rows) {
    const bucket = bucketOf(row, when);
    if (bucket !== null) by.set(bucket, (by.get(bucket) ?? 0) + 1);
  }
  return [...BUCKETS.map((bucket) => bucket.label), OTHER]
    .filter((label) => by.has(label)).map((label) => ({ label, n: by.get(label)! }));
}

/** The counts as the first group's dim line: `3 running · 1 ready · 2 off`. */
export function countsLine(found: readonly Count[]): string {
  return found.map((count) => `${count.n} ${count.label}`).join(JOIN);
}

/** The first group's label: `1 service`, `4 services`. */
export function servicesLabel(n: number): string {
  return n === 1 ? "1 service" : `${n} services`;
}

// -- the groups ---------------------------------------------------------------------------

export interface Group {
  label: string;
  /** The project key, null for any other group. */
  project: string | null;
  /** True for the group of Moxi's rows. */
  moxi: boolean;
  rows: Row[];
}

/** The list: the risen rows, in order, and the groups of the rest, each with rows. With
 * projects, one group per project key the user's rows carry (by key), then `No project`;
 * without, `Yours`. Then `Moxi`. A risen row is lifted out of its group. Within a group by
 * name; in `Moxi` by module then name, rows switched off last. With `quiet`, no row rises.
 * `open` is the row as it was when it opened. Until it closes, that value says whether and
 * where it rises, and whether it sorts as switched off; the returned row is the newest. */
export function grouped(rows: readonly Row[], projects: boolean, when: When,
                        quiet = false, open: Row | null = null): { risen: Row[]; groups: Group[] } {
  const placed = (row: Row): Row => (row.id === open?.id ? open : row);
  const newest = new Map(rows.map((row) => [row.id, row]));
  const up = quiet ? [] : risen(rows.map(placed), when).map((row) => newest.get(row.id)!);
  const lifted = new Set(up.map((row) => row.id));
  const by = new Map<string, Row[]>();
  const loose: Row[] = [];
  const moxi: Row[] = [];
  for (const row of rows) {
    if (lifted.has(row.id)) continue;
    if (row.form === "module") {
      moxi.push(row);
    } else if (projects && row.project !== null) {
      const list = by.get(row.project) ?? [];
      list.push(row);
      by.set(row.project, list);
    } else {
      loose.push(row);
    }
  }
  const groups: Group[] = [...by.keys()].sort((a, b) => a.localeCompare(b))
    .map((key) => ({ label: key, project: key, moxi: false, rows: by.get(key)!.sort(byName) }));
  if (loose.length) {
    groups.push({ label: projects ? NO_PROJECT : YOURS, project: null, moxi: false, rows: loose.sort(byName) });
  }
  const off = (row: Row): number => (placed(row).verdict.cause === "switched-off" ? 1 : 0);
  moxi.sort((a, b) => off(a) - off(b) || a.module.localeCompare(b.module) || byName(a, b));
  if (moxi.length) groups.push({ label: MOXI, project: null, moxi: true, rows: moxi });
  return { risen: up, groups };
}

// -- line one -----------------------------------------------------------------------------

const DAY_NAMES: Record<string, [string, string]> = {
  mon: ["Mon", "Mondays"], tue: ["Tue", "Tuesdays"], wed: ["Wed", "Wednesdays"], thu: ["Thu", "Thursdays"],
  fri: ["Fri", "Fridays"], sat: ["Sat", "Saturdays"], sun: ["Sun", "Sundays"],
};
const DAY_ORDER = Object.keys(DAY_NAMES);

/** `a`, `a and b`, `a, b and c`. */
function listed(items: readonly string[]): string {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

const UNITS: Record<string, [string, string]> = { m: ["minute", "minutes"], h: ["hour", "hours"] };

/** A timer's timing in words: `every hour`, `every 6 hours`, `every 15 minutes`, `daily at
 * 2:00 AM`, `Mondays at 4:30 AM`, `Mon and Fri at 9:00 AM`, each time in the shown clock;
 * null for none. A schedule runs in the machine's zone, so its times say `machine time`
 * when `when` says times are shown in another. A value it can't word reads as declared
 * (`every 90s`). */
export function timingWords(timing: Timing | null, when: Pick<When, "times" | "inMachineZone">): string | null {
  if (timing === null) return null;
  if (timing.every !== null) {
    const match = /^(\d+)([mh])$/.exec(timing.every);
    if (match === null) return `every ${timing.every}`;
    const n = Number(match[1]);
    const [one, many] = UNITS[match[2]];
    return n === 1 ? `every ${one}` : `every ${n} ${many}`;
  }
  if (timing.at === null || timing.at.length === 0) return null;
  const zone = when.inMachineZone === false ? " machine time" : "";
  const at = `at ${listed(timing.at.map((text) => when.times.timeOfDay(text)))}${zone}`;
  const days = DAY_ORDER.filter((day) => timing.days?.includes(day));
  if (days.length === 0 || days.length === DAY_ORDER.length) return `daily ${at}`;
  if (days.length === 1) return `${DAY_NAMES[days[0]][1]} ${at}`;
  return `${listed(days.map((day) => DAY_NAMES[day][0]))} ${at}`;
}

/** The user's command without its directory: the first word's last part and the rest, a word
 * with a space or a quote quoted; null when it didn't reach this page. */
export function commandWords(argv: Row["argv"]): string | null {
  const name = commandName(argv);
  if (argv === null || name === null || argv.some((word) => word === null)) return null;
  const rest = (argv.slice(1) as string[]).map((word) =>
    /[\s"'\\]/.test(word) || word === "" ? JSON.stringify(word) : word);
  return [name, ...rest].join(" ");
}

/** Line one's dim words after the name: the user's `doc`, else the user's command without
 * its directory; Moxi's row, its module. On a risen row with projects, the project key of
 * the user's row instead (a risen Moxi row keeps its module). Then a timer's timing, then
 * `spends usage` when its runs launch sessions. Null when there is none. */
export function whereOf(row: Row, options: { projects: boolean; risen: boolean }, when: When): string | null {
  const parts: string[] = [];
  let first: string | null;
  if (row.form === "module") {
    first = row.module;
  } else if (options.risen && options.projects && row.project !== null) {
    first = row.project;
  } else {
    first = row.doc || commandWords(row.argv);
  }
  if (first) parts.push(first);
  if (row.kind === "timer") {
    const timing = timingWords(row.timing, when);
    if (timing !== null) parts.push(timing);
  }
  if (row.kind === "triggered") parts.push("triggered");
  if (row.launches_session) parts.push(SPENDS);
  return parts.length ? parts.join(JOIN) : null;
}

// -- the list as the page draws it --------------------------------------------------------

/** What the first group says when no row rises. */
export const NOTHING_DOWN = "Nothing is down.";
/** The first group's act, at the desk. */
export const ADD_A_SERVICE = "Add a service";

/** One row as the table draws it: name, mark, whether it waits on or needs the operator,
 * What it does, Kind, State (`fact` with its weight), line one's joined dim words
 * (`where`), and the problem line (`line`) on a risen row. */
export interface RowView {
  row: Row;
  name: string;
  mark: MarkState;
  need: boolean;
  what: string | null;
  kind: string;
  where: string | null;
  fact: string;
  weight: Weight;
  line: string | null;
}

/** The plain mark and need flag for `row`: failed for a failing row or failed last run;
 * amber diamond and weight 600 when waiting for approval; running, scheduled, idle, held
 * or off for the rest. */
export function rowMark(row: Row, when: When): { mark: MarkState; need: boolean } {
  const found = rowFact(row, when);
  if (found.rise === "fail" || row.verdict.state === "fail") return { mark: "failed", need: true };
  if (row.approval?.state === "waiting") return { mark: "yours", need: true };
  if (found.rise === "last-run") return { mark: "failed", need: false };
  const cause = row.verdict.cause;
  const state = row.verdict.state;
  if (cause === "paused") return { mark: "held", need: false };
  if (cause === "unknown") return { mark: "idle", need: false };
  const pair = `${cause} ${state}`;
  if (pair === "running ok" || pair === "health warn" || pair === "running-off warn" || pair === "no-login warn") {
    return { mark: "running", need: false };
  }
  if (pair === "listening ok" || pair === "idle ok") return { mark: "idle", need: false };
  if (pair === "armed ok" || pair === "not-wrapped warn") return { mark: "scheduled", need: false };
  if (pair === "stopped warn" || pair === "off off" || pair === "switched-off off" || pair === "login-off warn"
      || pair === "armed-off warn" || pair === "missing warn" || pair === "removing warn"
      || pair === "elsewhere off" || pair === "not-here off" || pair === "no-supervisor off") {
    return { mark: "off", need: false };
  }
  if (state === "ok") return { mark: row.kind === "timer" ? "scheduled" : "running", need: false };
  if (state === "off") return { mark: "off", need: false };
  return { mark: "idle", need: false };
}

/** The `What it does` column for `row`: Moxi's module, a risen row's project key (with
 * projects installed), or the user's description or command without its directory; plus
 * `spends usage` when its runs launch sessions. Null when there is none. */
export function whatOf(row: Row, options: { projects: boolean; risen: boolean }): string | null {
  const parts: string[] = [];
  let first: string | null;
  if (row.form === "module") {
    first = row.module;
  } else if (options.risen && options.projects && row.project !== null) {
    first = row.project;
  } else {
    first = row.doc || commandWords(row.argv);
  }
  if (first) parts.push(first);
  if (row.launches_session) parts.push(SPENDS);
  return parts.length ? parts.join(JOIN) : null;
}

/** The `Kind` column for `row`: `daemon`, `timer` (with its timing when declared), or
 * `triggered`. */
export function kindOf(row: Row, when: When): string {
  if (row.kind === "timer") {
    const timing = timingWords(row.timing, when);
    return timing === null ? "timer" : `timer${JOIN}${timing}`;
  }
  return row.kind;
}

/** The list: the first group (its label, the risen rows or the sentence and counts, the
 * time of the read), then the groups. */
export interface ListShape {
  label: string;
  risen: RowView[];
  /** `Nothing is down.` when no row rises, else null. */
  sentence: string | null;
  /** The sentence's dim words after it: `You have added no services yet.` when no row is
   * the user's; else null. */
  more: string | null;
  /** The dim counts when no row rises, else null; null too when there is no row, and
   * when no row is the user's. */
  counts: string | null;
  /** `read <time>` from the rows' `at`, on the `Nothing is down.` line only: null when a
   * row rises, and without an `at`. */
  read: string | null;
  /** Some row is the user's: `Add a service` goes under the label. With none, the page draws
   * `Yours` with what a service is and `Add a service` there. */
  his: boolean;
  groups: { group: Group; rows: RowView[] }[];
}

/** One row's view: its mark, columns, fact and (on a risen row) its problem line. */
export function rowView(row: Row, options: { projects: boolean; risen: boolean }, when: When): RowView {
  const found = rowFact(row, when);
  const { mark, need } = rowMark(row, when);
  const unknownEnablement = found.rise === "unknown" && row.kind === "timer" && row.flag === true
    && row.state === "active" && row.enabled === null && row.last_run?.failed !== true;
  return {
    row, name: serviceName(row), mark, need, what: whatOf(row, options), kind: kindOf(row, when),
    where: whereOf(row, options, when),
    fact: unknownEnablement ? withNextRun(found.fact, row, when) : found.fact, weight: found.weight,
    line: options.risen ? found.line : null,
  };
}

/** The list the page draws for `rows`, read at `at`. With `quiet`, no row rises: the page
 * says in the first group's place why (every row `unknown` for one reason). */
export function listShape(rows: readonly Row[], at: string | null, projects: boolean, when: When,
                          { quiet = false, open = null }: { quiet?: boolean; open?: Row | null } = {}): ListShape {
  const { risen: up, groups } = grouped(rows, projects, when, quiet, open);
  const read = timeWords(at, when);
  const found = counts(rows, when);
  const his = rows.some((row) => row.form !== "module");
  return {
    label: servicesLabel(rows.length),
    risen: up.map((row) => rowView(row, { projects, risen: true }, when)),
    sentence: up.length ? null : NOTHING_DOWN,
    more: up.length || his ? null : NOTHING_ADDED,
    counts: up.length || !found.length || !his ? null : countsLine(found),
    read: up.length || read === null ? null : `read ${read}`,
    his,
    groups: groups.map((group) => ({ group, rows: group.rows.map((row) => rowView(row, { projects, risen: false }, when)) })),
  };
}

// -- the filter ---------------------------------------------------------------------------

/** The filter line's words and the rows it keeps: the user's rows of project `key`, and
 * `3 of 14 services`, against every row. */
export function filtered(rows: readonly Row[], key: string): { rows: Row[]; shown: string } {
  const kept = rows.filter((row) => row.form !== "module" && row.project === key);
  return { rows: kept, shown: `${kept.length} of ${servicesLabel(rows.length)}` };
}

/** The filter line's label, before the key. */
export const PROJECT = "Project";
/** The filter line's act: every row again. */
export const SHOW_ALL = "Show all";

/** The list under the filter when no row of the user's carries `key`. The page never says a
 * project doesn't exist: services can't know that from its own rows. */
export function noServiceBelongs(key: string): string {
  return `No service belongs to ${key}.`;
}

/** The project keys the user's rows carry, by key: the projects the filter can name. */
export function projectKeys(rows: readonly Row[]): string[] {
  const keys = new Set<string>();
  for (const row of rows) if (row.form !== "module" && row.project !== null) keys.add(row.project);
  return [...keys].sort((a, b) => a.localeCompare(b));
}

// -- the page's states --------------------------------------------------------------------

/** How long the first read shows nothing before `Reading…`, in milliseconds. */
export const READING_AFTER_MS = 400;
export const READING = "Reading…";
/** The first row while services' page server doesn't answer. */
export const NOT_ANSWERING = "Services' page server isn't answering";
/** The first row when services' store can't be read, on the phone (the desk shows the
 * page server's own sentence, which the phone doesn't get). */
export const STORE_UNREAD = "Services' store can't be read.";
/** The first row when every row is `unknown` for one reason. */
export const NO_SUPERVISOR = "Can't read the supervisor";
/** The sentence's dim words when no row is the user's. */
export const NOTHING_ADDED = "You have added no services yet.";
/** What `Yours` says when no row is the user's. */
export const WHAT_A_SERVICE_IS = "A service is a command this computer keeps running, such as a dev server, "
  + "or runs on a schedule, such as a nightly backup.";
/** What the page says when services went away while it was open. */
export const GONE = "services is no longer installed.";

/** One dim line per module whose run-time declarations failed, for the foot. */
export function problemLines(rows: Rows): string[] {
  return rows.problems.map((p) => `${p.module}: ${p.reason ?? "hidden here"}; its static daemons and timers are listed`);
}

/** `Last read <time>. It may have changed since.`, under `NOT_ANSWERING` once a read
 * answered; null before. */
export function lastReadLine(at: string | null, when: When): string | null {
  const time = timeWords(at, when);
  return time === null ? null : `Last read ${time}. It may have changed since.`;
}

/** The page as it draws its list:
 * - `loading`: the first read is out; `line` is `Reading…` once `READING_AFTER_MS` have gone.
 * - `down`: services' page server isn't answering; the rows last read are drawn dim, with
 *   no act, and `more` says when they were read.
 * - `error`: the store can't be read; `line` is its sentence, and no row is drawn.
 * - `unread`: every row is `unknown` for one reason: `Can't read the supervisor` and the
 *   reason in the first group's place; the rows dim in their groups, none risen.
 * - `up`: read (`empty` too: no row is the user's, which `ListShape.his` says).
 * - `gone`: services went away while the page was open. */
export interface PageState {
  state: "loading" | "down" | "error" | "unread" | "up" | "gone";
  /** The first row's words, or `Reading…`; null for none. */
  line: string | null;
  /** Dim words under it; null for none. */
  more: string | null;
  /** The rows are drawn. */
  rows: boolean;
  /** Acts are offered: `Add a service`, `Open` and each row's acts. */
  acts: boolean;
  /** The rows are drawn dim. */
  dim: boolean;
}

/** The one reason every row is `unknown` for; null when some row isn't, or they differ. */
function oneUnknown(rows: readonly Row[]): { reason: string | null } | null {
  if (rows.length === 0 || rows.some((row) => row.verdict.cause !== "unknown")) return null;
  const reasons = new Set(rows.map((row) => row.verdict.reason));
  return reasons.size === 1 ? { reason: rows[0].verdict.reason } : null;
}

/** The page's state from its read of `/api/rows`: the last value, the last failure,
 * whether services went away, how long the first read has been out, and whether it is the
 * phone. */
export function pageState(read: { value: Rows | null; failure: Failure | null; gone: boolean },
                          waitedMs: number, phone: boolean, when: When): PageState {
  const none = { more: null, rows: false, acts: false, dim: false };
  if (read.gone) return { ...none, state: "gone", line: GONE };
  const value = read.value;
  if (read.failure !== null) {
    const rows = value !== null && value.state === "up";
    return { state: "down", line: NOT_ANSWERING, more: value === null ? null : lastReadLine(value.at, when),
             rows, acts: false, dim: true };
  }
  if (value === null) return { ...none, state: "loading", line: waitedMs >= READING_AFTER_MS ? READING : null };
  if (value.state === "error") {
    return { ...none, state: "error", line: phone || !value.detail ? STORE_UNREAD : value.detail };
  }
  const unknown = oneUnknown(value.rows);
  if (unknown !== null) {
    return { state: "unread", line: NO_SUPERVISOR, more: unknown.reason, rows: true, acts: true, dim: true };
  }
  return { state: "up", line: null, more: null, rows: true, acts: true, dim: false };
}

// -- tiles, header, toolbar filters and notices -------------------------------------------

export type TileKey = "running" | "scheduled" | "off" | "down";

export interface TileView {
  key: TileKey;
  mark: MarkState;
  label: string;
  n: number;
  sub: string;
}

export interface TilesSummary {
  tiles: TileView[];
  /** Rows that fit none of the four tiles (such as `unknown` / can't tell). */
  untold: number;
}

const TILE_SPECS: readonly { key: TileKey; mark: MarkState; label: string; sub: string }[] = [
  { key: "running", mark: "running", label: "Running", sub: "daemons up" },
  { key: "scheduled", mark: "scheduled", label: "On schedule", sub: "timers armed, last run ok" },
  { key: "off", mark: "off", label: "Off", sub: "by a switch or by hand" },
  { key: "down", mark: "failed", label: "Down", sub: "failed or not answering" },
];

/** Which of the four tiles `row` counts in, or null when it fits none (can't be told).
 * Every row counts in either one tile or `untold` in `tilesOf`. */
export function tileOf(row: Row, when: When): TileKey | null {
  const found = rowFact(row, when);
  if (found.rise === "fail" || found.rise === "last-run") return "down";
  if (found.rise === "unknown") return null;
  const bucket = bucketOf(row, when);
  if (bucket === "running" || bucket === "ready") return "running";
  if (bucket === "on schedule") return "scheduled";
  if (bucket === "stopped by hand" || bucket === "off" || bucket === "being removed" || bucket === "not run here") {
    return "off";
  }
  if (row.verdict.cause === "idle" && row.verdict.state === "ok") return "running";
  if (row.verdict.cause === "paused" && row.verdict.state === "warn") return "off";
  if (row.verdict.state === "ok") return row.kind === "timer" ? "scheduled" : "running";
  if (row.verdict.state === "off") return "off";
  return null;
}

/** The four tiles and the count of rows that fit none of them. */
export function tilesOf(rows: readonly Row[], when: When): TilesSummary {
  const tally: Record<TileKey, number> = { running: 0, scheduled: 0, off: 0, down: 0 };
  let untold = 0;
  for (const row of rows) {
    const key = tileOf(row, when);
    if (key === null) untold += 1;
    else tally[key] += 1;
  }
  return {
    tiles: TILE_SPECS.map((spec) => ({ ...spec, n: tally[spec.key] })),
    untold,
  };
}

/** The header's summary line from the rows, read time and supervisor state. */
export interface HeaderSummary {
  mark: "done" | "failed" | null;
  /** Lead phrase: `Nothing is down.`, `1 is down.`, `3 are down.`, or null when unread or
   * only untold rows stand. */
  lead: string | null;
  /** Number of rows counted as down (0 when `quiet`). */
  down: number;
  /** Total rows counted. */
  total: number;
  /** Rows that fit no tile (`can't tell`). */
  untold: number;
  /** `You have added no services yet.` when nothing is down and no row is the operator's. */
  more: string | null;
  /** `read <time>` from `at`, or null when `at` is absent. */
  read: string | null;
}

/** Computes the header summary from `rows`, `at` and `when`. With `quiet` (every row
 * `unknown` for one reason), no down/done verdict is drawn in the header. */
export function headerOf(rows: readonly Row[], at: string | null, when: When,
                         { quiet = false }: { quiet?: boolean } = {}): HeaderSummary {
  const { tiles, untold } = tilesOf(rows, when);
  const down = quiet ? 0 : tiles.find((tile) => tile.key === "down")!.n;
  const read = timeWords(at, when);
  const his = rows.some((row) => row.form !== "module");
  const readWord = read === null ? null : `read ${read}`;
  if (quiet) {
    return { mark: null, lead: null, down: 0, total: rows.length, untold, more: null, read: readWord };
  }
  if (down > 0) {
    return {
      mark: "failed", lead: down === 1 ? "1 is down." : `${down} are down.`, down,
      total: rows.length, untold, more: null, read: readWord,
    };
  }
  if (untold > 0) {
    return {
      mark: null, lead: null, down: 0, total: rows.length, untold,
      more: his ? null : NOTHING_ADDED, read: readWord,
    };
  }
  return {
    mark: "done", lead: NOTHING_DOWN, down: 0, total: rows.length, untold: 0,
    more: his ? null : NOTHING_ADDED, read: readWord,
  };
}

export type KindFilter = "all" | "daemon" | "timer";

export interface KindCounts {
  all: number;
  daemon: number;
  timer: number;
}

/** Counts of rows for the toolbar's All / Daemons / Timers control. */
export function kindCounts(rows: readonly Row[]): KindCounts {
  let daemon = 0;
  let timer = 0;
  for (const row of rows) {
    if (row.kind === "daemon") daemon += 1;
    else if (row.kind === "timer") timer += 1;
  }
  return { all: rows.length, daemon, timer };
}

/** Whether `row` matches the toolbar's kind filter. */
export function matchesKind(row: Row, kind: KindFilter): boolean {
  return kind === "all" || row.kind === kind;
}

/** Whether `row` matches the toolbar's find query: title, name, id, project, module, description
 * or command, case-insensitive. */
export function matchesFind(row: Row, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (q === "") return true;
  const fields: (string | null | undefined)[] = [
    row.name,
    row.title,
    row.id,
    row.project,
    row.form === "module" ? row.module : null,
    row.doc,
    commandWords(row.argv),
    row.argv === null ? null : row.argv.filter((w): w is string => w !== null).join(" "),
  ];
  return fields.some((value) => value !== null && value !== undefined && value.toLowerCase().includes(q));
}

/** Narrows `rows` by the toolbar's kind control and find query. */
export function narrowRows(rows: readonly Row[], kind: KindFilter, query: string): Row[] {
  return rows.filter((row) => matchesKind(row, kind) && matchesFind(row, query));
}

/** A failure notice drawn for a page state that can't read its server, store or
 * supervisor. */
export interface NoticeView {
  kind: "failure";
  state: "down" | "error" | "unread" | "gone";
  summary: string;
  cause: string | null;
}

/** The failure notice for `state`, or null when the page is loading or up. */
export function noticeOf(state: PageState): NoticeView | null {
  if (state.state === "down" || state.state === "error" || state.state === "unread" || state.state === "gone") {
    return { kind: "failure", state: state.state, summary: state.line ?? "", cause: state.more };
  }
  return null;
}
