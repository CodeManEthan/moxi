// The Modules page's words, worked out with no DOM so the tests can read them: the
// header's summary (how many are installed, failing and warning); Health from the kept
// doctor run, its mark and the kind of notice each problem is; Installed's rows, their
// verdicts and marks and each opened row's lines from the kept run, `ui.modules` and
// `ui.servers`; the hold on the blocks a `Show` places; Could add from the catalogue; and
// what an address opens.
// Every line here is put into the page as text, never as HTML.
//
// The rule for a row about a part that is not installed: a kept row that carries the
// `needs` mark is left out of every line, count and list here. Nothing else about a row
// decides it, and nothing here names a row or a module to hide.

import type { Times } from "./client.ts";
import { healthEntries, healthRest, healthWords, isMarked, runFailed } from "./health-model.ts";
import type { CheckRow, Checks, HealthEntry } from "./health-model.ts";
import type { MarkState } from "./rail-model.ts";
import type { Later } from "./reading-model.ts";
import { FAILS_IN_ROW, homeBlocks } from "./views.ts";
import type { DoctorRow, ModuleView, ServerRow } from "./views.ts";

/** The core's name in the listing and the kept run. */
export const CORE = "moxi";
/** Past this many failing and warning checks together, the warnings fold into one line. */
export const PAST = 5;

/** A module's name as the page writes it: `the core` for the core. */
export function moduleWords(name: string): string {
  return name === CORE ? "the core" : name;
}

/** `a`, `a and b`, `a, b and c`. */
export function joinAnd(items: readonly string[]): string {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

export function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** The address of a module's opened row. */
export function moduleRoute(name: string): string {
  return `modules/${name}`;
}

/** One failing or warning check as Health lists it. */
export interface Problem extends HealthEntry {
  /** The module as the page writes it. */
  who: string;
  /** The route its module's name links to, or null when it is plain. */
  link: string | null;
}

/** What the Health group draws. */
export interface HealthView {
  /** The line's words. */
  parts: Array<{ text: string; heavy?: boolean }>;
  /** At the line's right: `checked <time>`, `Checking again…` while a run goes after a kept
   * one, or "". */
  right: string;
  /** Whether `Check again` is offered: not while a run goes. */
  checkAgain: boolean;
  /** The problems drawn in full. */
  problems: Problem[];
  /** Past five, the warnings folded into one line, with the problems it holds. */
  folded: { text: string; problems: Problem[] } | null;
  /** The line under the problems, or "". */
  foot: string;
}

/**
 * The Health group for the kept run. `listed` is the modules the current `ui.modules`
 * lists, or null before the first value, when no module's name links; the core's links
 * once there is a value.
 */
export function healthView(value: Checks | null, listed: ReadonlySet<string> | null, times: Times): HealthView {
  const kept = value !== null && value.at !== null;
  const running = value?.running === true;
  const right = !kept ? "" : running ? "Checking again…" : `checked ${times.near(value.at as string)}`;
  const entries = healthEntries(value);
  const problems = entries.map((entry): Problem => ({
    ...entry,
    who: moduleWords(entry.module),
    link: listed !== null && (entry.module === CORE || listed.has(entry.module)) ? moduleRoute(entry.module) : null,
  }));
  let folded: HealthView["folded"] = null;
  let full = problems;
  if (problems.length > PAST) {
    const warns = problems.filter((problem) => !problem.failing);
    if (warns.length > 0) {
      full = problems.filter((problem) => problem.failing);
      const names = [...new Set(warns.map((problem) => problem.module))].sort().map(moduleWords);
      folded = { text: `${count(warns.length, "warning", "warnings")}, in ${joinAnd(names)}`, problems: warns };
    }
  }
  let foot = "";
  if (problems.length > 0 && healthRest(value, { leaveOutMarked: true }) !== "") {
    foot = running ? `Every other check passed at ${times.near(value?.at as string)}` : "Every other check passes";
  }
  return { parts: healthWords(value), right, checkAgain: !running, problems: full, folded, foot };
}

/** One part of the header's summary: its figure, drawn in the text colour, and the dim
 * words after it. */
export interface SummaryPart {
  figure: number;
  text: string;
}

/**
 * The header's summary: how many modules are installed, the core counted, then, where
 * there are any, how many checks fail and how many warn in the kept run, the rows a
 * module marks with `needs` left out (`21 installed · 1 failing · 2 warnings`). Empty
 * before the first `ui.modules`.
 */
export function modulesSummary(value: ModulesValue | null, checks: Checks | null): SummaryPart[] {
  if (value === null) return [];
  const parts: SummaryPart[] = [{ figure: value.modules.length + (value.core ? 1 : 0), text: " installed" }];
  const entries = healthEntries(checks);
  const fails = entries.filter((entry) => entry.failing).length;
  const warns = entries.length - fails;
  if (fails > 0) parts.push({ figure: fails, text: " failing" });
  if (warns > 0) parts.push({ figure: warns, text: warns === 1 ? " warning" : " warnings" });
  return parts;
}

/** The plain mark before Health's line: `failed` while a check fails or the run could
 * not run, `yours` (the amber diamond) while checks only warn, `done` when nothing is
 * wrong, and none while no run is kept. */
export function healthMark(value: Checks | null): MarkState | null {
  if (value === null || value.at === null) return null;
  if (runFailed(value)) return "failed";
  const entries = healthEntries(value);
  if (entries.some((entry) => entry.failing)) return "failed";
  return entries.length > 0 ? "yours" : "done";
}

/** The kind of notice a failing or warning check is drawn as: a failure, or a waiting
 * notice with the amber diamond. */
export function problemKind(problem: HealthEntry): "failure" | "waiting" {
  return problem.failing ? "failure" : "waiting";
}

/** What the page says, dim beside the press, when a press got no 200: `status` 0 is no
 * answer at all. */
export function pressFailure(status: number): string {
  if (status === 0) return "No answer from the shell.";
  if (status === 403) return "This browser is signed out.";
  return `The shell answered ${status}.`;
}

// --- Installed -----------------------------------------------------------------------------

/** The topic `ui.modules`, as the page reads it. */
export interface ModulesValue {
  at?: string | null;
  error: string | null;
  core?: { version: string; short_summary?: string } | null;
  modules: ModuleView[];
}

/** A row's verdict: its words and how they are set. */
export interface Verdict {
  text: string;
  /** `heavy` at weight 600, `text` in the text colour, `dim` dim. */
  weight: "heavy" | "text" | "dim";
}

function isWarn(state: string): boolean {
  return state !== "ok" && state !== "off" && state !== "fail";
}

/**
 * The verdict of module `name` from the kept run. It counts only the rows the page shows
 * for the module, names only states those rows have, and says `not checked yet` only when
 * the run holds no row of the module at all, marked or not; null where no row of the
 * module shows, or no run with rows is kept.
 */
export function verdictOf(name: string, value: Checks | null): Verdict | null {
  if (value === null || value.at === null || value.rows.length === 0) return null;
  const all = value.rows.filter((row) => row.module === name);
  if (all.length === 0) return { text: "not checked yet", weight: "dim" };
  const shown = all.filter((row) => !isMarked(row));
  if (shown.length === 0) return null;
  const fails = shown.filter((row) => row.state === "fail").length;
  const warns = shown.filter((row) => isWarn(row.state)).length;
  const oks = shown.filter((row) => row.state === "ok").length;
  const warnings = count(warns, "warning", "warnings");
  if (fails > 0) {
    return { text: `${count(fails, "check failing", "checks failing")}${warns ? `, ${warnings}` : ""}`, weight: "heavy" };
  }
  if (warns > 0) return { text: warnings, weight: "text" };
  if (oks > 0) return { text: count(oks, "check passes", "checks pass"), weight: "dim" };
  return { text: `${shown.length} not in use`, weight: "dim" };
}

/**
 * The plain mark before module `name`'s verdict, from the rows `verdictOf` counts:
 * `failed` while one fails, `yours` (the amber diamond) while one warns, `done` while
 * one passes, `idle` when the module is not checked yet or its rows are not in use;
 * null where `verdictOf` gives no verdict.
 */
export function verdictMark(name: string, value: Checks | null): MarkState | null {
  if (verdictOf(name, value) === null) return null;
  const shown = (value as Checks).rows.filter((row) => row.module === name && !isMarked(row));
  if (shown.some((row) => row.state === "fail")) return "failed";
  if (shown.some((row) => isWarn(row.state))) return "yours";
  if (shown.some((row) => row.state === "ok")) return "done";
  return "idle";
}

/** One row of Installed. */
export interface InstalledRow {
  name: string;
  /** The row's What it is: the module's short line, or its summary when it has none. */
  line: string;
  /** The whole summary, which the opened row keeps. */
  summary: string;
  version: string;
  verdict: Verdict | null;
}

function byName(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0;
}

/** Installed's rows: the core, from `core`, and every listed module; those with a failing
 * check first, then those with a warning, then the rest, each by name. */
export function installedRows(value: ModulesValue | null, checks: Checks | null): InstalledRow[] {
  if (value === null) return [];
  const rows: InstalledRow[] = [];
  if (value.core) {
    rows.push({ name: CORE, line: value.core.short_summary || "", summary: "", version: value.core.version,
                verdict: verdictOf(CORE, checks) });
  }
  for (const mod of value.modules) {
    rows.push({ name: mod.name, line: mod.short_summary || mod.summary, summary: mod.summary, version: mod.version,
                verdict: verdictOf(mod.name, checks) });
  }
  const rank = (row: InstalledRow): number => {
    const mine = (checks?.rows ?? []).filter((item) => item.module === row.name && !isMarked(item));
    if (mine.some((item) => item.state === "fail")) return 0;
    if (mine.some((item) => isWarn(item.state))) return 1;
    return 2;
  };
  return rows.sort((a, b) => rank(a) - rank(b) || byName(a.name, b.name));
}

/** Installed's label line: how many modules, the core counted. */
export function installedCount(value: ModulesValue | null): string {
  if (value === null) return "";
  return count(value.modules.length + (value.core ? 1 : 0), "module", "modules");
}

/** One module's doctor run, from `Check <name>`: `at` is the kept run's when it was pressed. */
export interface OwnCheck {
  busy: boolean;
  at: string | null;
  rows: DoctorRow[];
  error: string | null;
}

/** Whether a one-module run still stands in its opened row: it does until the kept run
 * changes. */
export function ownHolds(own: OwnCheck | null, checks: Checks | null): boolean {
  return own !== null && !own.busy && own.at === (checks?.at ?? null);
}

/** What the page says when `GET /api/doctor` got no 200. */
export function doctorFailure(status: number, data: unknown): string {
  if (status === 0) return "No answer from the shell, so the doctor could not be read.";
  if (status === 403) return "This browser is signed out.";
  const body = (typeof data === "object" && data !== null ? data : {}) as Record<string, unknown>;
  const text = body.refused ?? body.conflict ?? body.error;
  return typeof text === "string" && text ? text : `The shell answered ${status} for the doctor.`;
}

/** A check's name and detail, as Checks and Not in use list a row that passed or is off. */
export interface CheckLine {
  name: string;
  detail: string | null;
}

/** Up to this many passing checks are listed one per line; past it they fold. */
export const LISTED_PASSING = 8;

/** Checks and Not in use in an opened row. */
export interface ChecksView {
  /** `Checked on its own` over a one-module run's rows, else null. */
  heading: string | null;
  /** A one-module run's error, shown in place of its rows. */
  error: string | null;
  problems: Problem[];
  passing: CheckLine[];
  notInUse: CheckLine[];
  /** Past eight passing checks, the line that folds them and Not in use, else null. */
  folded: string | null;
  /** The act at the Checks line's right: `Check <name>`, `Checking…` while it runs, or null
   * (the core's row, and the phone). */
  act: string | null;
}

/** The rows of module `name` the opened row draws: a one-module run's while it holds,
 * else the kept run's; marked rows left out. */
function rowsFor(name: string, checks: Checks | null, own: OwnCheck | null): CheckRow[] {
  const rows = ownHolds(own, checks) ? (own as OwnCheck).rows : (checks?.rows ?? []);
  return rows.filter((row) => row.module === name && !isMarked(row));
}

/** Checks and Not in use for module `name`. */
export function checksView(name: string, checks: Checks | null, own: OwnCheck | null, desk: boolean): ChecksView {
  const holds = ownHolds(own, checks);
  const act = !desk || name === CORE ? null : own?.busy ? "Checking…" : `Check ${name}`;
  if (holds && (own as OwnCheck).error) {
    return { heading: "Checked on its own", error: (own as OwnCheck).error, problems: [], passing: [], notInUse: [],
             folded: null, act };
  }
  const rows = rowsFor(name, checks, own);
  const problems = healthEntries({ at: null, running: false, rows, error: null })
    .map((entry): Problem => ({ ...entry, who: moduleWords(entry.module), link: null }));
  const line = (row: CheckRow): CheckLine => ({ name: row.name, detail: row.detail || null });
  const passing = rows.filter((row) => row.state === "ok").map(line);
  const notInUse = rows.filter((row) => row.state === "off").map(line);
  let folded: string | null = null;
  if (passing.length > LISTED_PASSING) {
    const more = problems.length > 0 ? " more" : "";
    const off = notInUse.length === 0 ? "" : `, ${notInUse.length} ${notInUse.length === 1 ? "is" : "are"} not in use`;
    folded = `${passing.length}${more} checks pass${off}`;
  }
  return { heading: holds ? "Checked on its own" : null, error: null, problems, passing, notInUse, folded, act };
}

/** The phone's one line for an opened row's Checks and Not in use: the counts, each only
 * when above zero. */
export function phoneCounts(name: string, checks: Checks | null): Array<{ text: string; weight: "heavy" | "text" | "dim" }> {
  const rows = rowsFor(name, checks, null);
  const fails = rows.filter((row) => row.state === "fail").length;
  const warns = rows.filter((row) => isWarn(row.state)).length;
  const oks = rows.filter((row) => row.state === "ok").length;
  const offs = rows.filter((row) => row.state === "off").length;
  const parts: Array<{ text: string; weight: "heavy" | "text" | "dim" }> = [];
  if (fails) parts.push({ text: count(fails, "check failing", "checks failing"), weight: "heavy" });
  if (warns) parts.push({ text: count(warns, "warning", "warnings"), weight: "text" });
  if (oks) parts.push({ text: count(oks, "check passes", "checks pass"), weight: "dim" });
  if (offs) parts.push({ text: `${offs} not in use`, weight: "dim" });
  return parts;
}

/** One line of Servers, shown: its bucket's word and what follows it. */
export interface ServerLine {
  label: "won't start" | "running" | "idle";
  text: string;
  heavy: boolean;
}

/** ui's Servers line and the lines its `Show` opens; null while `ui.servers` has no rows. */
export interface ServersView {
  line: string;
  lines: ServerLine[];
}

/** Servers, from the topic `ui.servers`. Each server is in one bucket, the first that
 * takes it: `won't start` at three failed starts in a row or more, whatever its state;
 * `running` while running, starting or draining; `idle` for the rest. */
export function serversView(value: unknown, times: Times): ServersView | null {
  const list = (value as { servers?: unknown } | null)?.servers;
  if (!Array.isArray(list)) return null;
  const rows = list.filter((row): row is ServerRow => typeof row?.module === "string" && typeof row?.state === "string")
    .sort((a, b) => byName(a.module, b.module));
  if (rows.length === 0) return null;
  const stuck = rows.filter((row) => (row.failed_in_row ?? 0) >= FAILS_IN_ROW);
  const rest = rows.filter((row) => (row.failed_in_row ?? 0) < FAILS_IN_ROW);
  const running = rest.filter((row) => row.state === "running" || row.state === "starting" || row.state === "draining");
  const idle = rest.filter((row) => !running.includes(row));
  const when = (at: string | null | undefined): string | null => (typeof at === "string" && at ? times.near(at) : null);
  const parts: string[] = [];
  for (const [n, word] of [[running.length, "running"], [idle.length, "idle"], [stuck.length, "won't start"]] as const) {
    if (n === 0) continue;
    parts.push(parts.length === 0 ? `${count(n, "page server", "page servers")} ${word}` : `${n} ${word}`);
  }
  const lines: ServerLine[] = stuck.map((row) => {
    const last = when(row.last_exit_at);
    return { label: "won't start", heavy: true,
             text: `${row.module} · ${count(row.failed_in_row ?? 0, "failed start", "failed starts")}${last ? `, last at ${last}` : ""}` };
  });
  if (running.length) lines.push({ label: "running", heavy: false, text: joinAnd(running.map((row) => row.module)) });
  if (idle.length) {
    lines.push({ label: "idle", heavy: false, text: idle.map((row) => {
      const since = when(row.last_exit_at);
      return since ? `${row.module} since ${since}` : row.module;
    }).join(", ") });
  }
  return { line: parts.join(", "), lines };
}

/** Requires for module `name`: what it requires, or `the core only`. Null on the core's row,
 * for a module not listed, and unless the kept run holds rows of the module and none of
 * them fails. */
export function requiresLine(name: string, value: ModulesValue | null, checks: Checks | null): string | null {
  const mod = value?.modules.find((item) => item.name === name);
  if (name === CORE || mod === undefined) return null;
  const mine = (checks?.rows ?? []).filter((row) => row.module === name);
  if (checks?.at == null || mine.length === 0 || mine.some((row) => row.state === "fail")) return null;
  const names = [...(mod.requires ?? [])].sort(byName);
  return names.length ? joinAnd(names) : "the core only";
}

/** Whether a listed module places its page. */
function placesPage(mod: ModuleView): boolean {
  return mod.state === "present" && mod.components.some((comp) => comp.name === "page");
}

/** Used by for module `name`: who needs it and who uses it when it's there, joined ` · `.
 * On ui's row, modules that place a page show it in ui, and with neither part ui says no
 * installed module shows a page in it yet. Null on the core's row and where nothing is
 * said. */
export function usedByLine(name: string, value: ModulesValue | null): string | null {
  if (name === CORE || value === null || !value.modules.some((item) => item.name === name)) return null;
  const others = value.modules.filter((item) => item.name !== name);
  const need = others.filter((item) => (item.requires ?? []).includes(name)).map((item) => item.name).sort(byName);
  const pages = name === "ui" ? others.filter(placesPage).map((item) => item.name).sort(byName) : [];
  const use = others.filter((item) => !pages.includes(item.name)
    && (item.optional ?? []).some((extra) => extra.extra === name && extra.installed === true))
    .map((item) => item.name).sort(byName);
  const parts: string[] = [];
  if (need.length) parts.push(`${joinAnd(need)} ${need.length === 1 ? "needs" : "need"} it`);
  if (pages.length) parts.push(`${joinAnd(pages)} ${pages.length === 1 ? "shows its page" : "show their pages"} in it`);
  if (use.length) parts.push(`${joinAnd(use)} ${use.length === 1 ? "uses" : "use"} it when it's there`);
  if (parts.length) return parts.join(" · ");
  return name === "ui" ? "no installed module shows a page in it yet" : null;
}

/** One item of an opened row's foot: a link when `route` is set (to `module`'s panel at
 * `route`), else dim words. */
export interface FootItem {
  text: string;
  module?: string;
  route?: string;
}

/** Where a page-less module's work shows: each installed module it names in `shown_on`
 * that places its page, as `<words> on <that page's title>`, by module; "" when none. */
function shownOn(mod: ModuleView, value: ModulesValue): string {
  const places = Object.entries(mod.shown_on ?? {}).sort(([a], [b]) => byName(a, b)).flatMap(([name, words]) => {
    const other = value.modules.find((item) => item.name === name);
    if (other === undefined || !placesPage(other) || !words) return [];
    return [`${words} on ${other.components.find((comp) => comp.name === "page")?.title || name}`];
  });
  return joinAnd(places);
}

/** The opened row's foot at the desk: the module's page, or why it can't be reached, or
 * that it has none, with where its work shows when an installed module's page shows it;
 * and its Settings section. */
export function footItems(name: string, value: ModulesValue | null): FootItem[] {
  const items: FootItem[] = [];
  const mod = value?.modules.find((item) => item.name === name);
  if (mod !== undefined && name !== "ui") {
    if (mod.page && mod.export_error) {
      items.push({ text: `Its page can't be served: ${mod.export_error}` });
    } else if (mod.page && !mod.mounted && mod.state === "present") {
      items.push({ text: "Its page is not mounted yet." });
    } else if (placesPage(mod)) {
      const title = mod.components.find((comp) => comp.name === "page")?.title || name;
      items.push({ text: `${title} page`, module: name, route: "" });
    } else if (!mod.page) {
      const shown = shownOn(mod, value as ModulesValue);
      items.push({ text: shown ? `No page of its own: ${shown}` : "No page of its own." });
    }
  }
  if (name === CORE || mod?.has_settings === true) {
    items.push({ text: `Settings › ${name}`, module: "ui", route: `settings/${name}` });
  }
  return items;
}

/** A home block a module's `Components · Show` places. */
export interface BlockRef {
  module: string;
  name: string;
  title: string;
}

/** Components, last in the opened row: the placed components' titles, each refused one in
 * words, and the home blocks its `Show` places; null when the module has none of them. */
export function componentsView(name: string, value: ModulesValue | null): {
  titles: string; refused: string[]; blocks: BlockRef[];
} | null {
  const mod = value?.modules.find((item) => item.name === name);
  if (mod === undefined || (mod.components.length === 0 && mod.refused.length === 0)) return null;
  const blocks = homeBlocks([mod]);
  return {
    titles: mod.components.map((comp) => comp.title || comp.name).join(", "),
    refused: mod.refused.map((item) => `${item.name} is not shown: ${item.reason}`),
    blocks,
  };
}

// --- the hold on a Show's blocks -----------------------------------------------------------

/** How long a `Show`'s blocks are held at most. */
export const HOLD_CAP_MS = 3_000;

/** Why a hold ended: its blocks all ended their placing with no read out, the cap, or the
 * row's `Hide`, `Close` or another row opened. */
export type HoldEnd = "ready" | "cap" | "stopped";

/**
 * The hold on one `Show`'s blocks, DOM-free, its timer given as `ReadingCount`'s is. It
 * ends once: when every block has ended its placing (placed, or could not be shown) and
 * the page root's reads mark is zero; at `HOLD_CAP_MS` after it began; or at `stop()`.
 * `onEnd` gets why.
 */
export class BlockHold {
  /** Whether it still holds. */
  held = true;

  #left: number;
  #reading = 1;
  #onEnd: (why: HoldEnd) => void;

  /** Begins a hold on `blocks` blocks; `reading` is the root's mark now. */
  constructor(blocks: number, reading: number, onEnd: (why: HoldEnd) => void, later: Later) {
    this.#left = blocks;
    this.#reading = reading;
    this.#onEnd = onEnd;
    later(() => this.#end("cap"), HOLD_CAP_MS);
  }

  /** One block ended its placing. */
  ended(): void {
    this.#left = Math.max(0, this.#left - 1);
    this.#settle();
  }

  /** The root's reads mark changed to `count`. */
  reading(count: number): void {
    this.#reading = count;
    this.#settle();
  }

  /** `Hide`, `Close` or another row opened: it ends now. */
  stop(): void {
    this.#end("stopped");
  }

  #settle(): void {
    if (this.#left === 0 && this.#reading === 0) this.#end("ready");
  }

  #end(why: HoldEnd): void {
    if (!this.held) return;
    this.held = false;
    this.#onEnd(why);
  }
}

// --- Could add -----------------------------------------------------------------------------

/** `/m/ui/api/catalogue`'s answer. */
export interface CatalogueValue {
  at: string | null;
  error: string | null;
  /** Each row's `brings` is the modules its install would add here, null or absent when
   * that is unknown. */
  modules: Array<{ name: string; summary: string; install: string; state: string; brings?: string[] | null }>;
}

/** A module Could add offers: its line, each installed module's sentence about it, the
 * line that installs it, and what else that install brings ("" when nothing is known). */
export interface AddModule {
  name: string;
  summary: string;
  with: string[];
  install: string;
  also: string;
}

/** An extra of an installed module that is not installed. */
export interface AddExtra {
  module: string;
  extra: string;
  title: string;
  sentence: string;
  install: string;
}

/** The extra for module authors, which Could add never offers. */
const AUTHORS_EXTRA = "testing";

/**
 * Could add, from the catalogue joined with `ui.modules`: the catalogue's absent modules,
 * by name, each saying what else its install brings when the catalogue knows, and each installed module's extras that are not installed, but `testing` and
 * an extra named for a catalogue module, which that module's own entry carries. Null
 * when neither list has an item, or before both values are in.
 */
export function couldAdd(catalogue: CatalogueValue | null, value: ModulesValue | null): {
  line: string; modules: AddModule[]; extras: AddExtra[];
} | null {
  if (catalogue === null || value === null || catalogue.error) return null;
  const known = new Set(catalogue.modules.map((row) => row.name));
  const modules = catalogue.modules.filter((row) => row.state === "absent").sort((a, b) => byName(a.name, b.name))
    .map((row): AddModule => ({
      name: row.name, summary: row.summary, install: row.install,
      also: row.brings && row.brings.length ? `also installs ${joinAnd([...row.brings].sort(byName))}` : "",
      with: [...value.modules].sort((a, b) => byName(a.name, b.name)).flatMap((mod) => (mod.optional ?? [])
        .filter((extra) => extra.extra === row.name).map((extra) => `With ${mod.name}: ${extra.sentence}`)),
    }));
  const extras: AddExtra[] = [];
  for (const mod of [...value.modules].sort((a, b) => byName(a.name, b.name))) {
    for (const extra of mod.optional ?? []) {
      if (extra.installed || extra.extra === AUTHORS_EXTRA || known.has(extra.extra)) continue;
      extras.push({ module: mod.name, extra: extra.extra, title: `${extra.extra}, an extra for ${mod.name}`,
                    sentence: extra.sentence, install: `moxi install ${mod.name} --with ${extra.extra}` });
    }
  }
  if (modules.length === 0 && extras.length === 0) return null;
  const owners = joinAnd([...new Set(extras.map((extra) => extra.module))]);
  const extraWords = extras.length ? `${count(extras.length, "extra", "extras")} for ${owners}` : "";
  const moduleCount = modules.length ? count(modules.length, "more module", "more modules") : "";
  const line = moduleCount && extraWords ? `${moduleCount}, and ${extraWords}` : moduleCount || extraWords;
  return { line, modules, extras };
}

/** The dim line at the page's foot when the catalogue can't be read, else "". */
export function catalogueFailure(catalogue: CatalogueValue | null): string {
  return catalogue?.error ? `Could add can't be shown: ${catalogue.error}` : "";
}

// --- addresses -----------------------------------------------------------------------------

/** What the part of an address after `modules/<name>/` shows in the opened row. */
export type Shown = "checks" | "components" | "servers" | null;

/** What an address opens. `wait` while the address names a module and no `ui.modules` has
 * come; `missing` names a module the listing does not hold, opening nothing. */
export interface Opened {
  wait: boolean;
  open: string | null;
  shown: Shown;
  add: boolean;
  missing: string | null;
}

/**
 * What the page's `route` (after `/m/ui/`) opens, given the modules the current
 * `ui.modules` lists, or null before the first value. `modules/add` shows Could add unless
 * a module named `add` is listed; `moxi` is the core; `servers` is ui's alone.
 */
export function openedBy(route: string, listed: ReadonlySet<string> | null): Opened {
  const none: Opened = { wait: false, open: null, shown: null, add: false, missing: null };
  const parts = route.replace(/^\/+|\/+$/g, "").split("/");
  if (parts[0] !== "modules" || parts.length < 2 || parts[1] === "") return none;
  const name = parts[1];
  if (listed === null) return { ...none, wait: true };
  if (name === "add" && parts.length === 2 && !listed.has(name)) return { ...none, add: true };
  if (name !== CORE && !listed.has(name)) return { ...none, missing: name };
  const part = parts[2] ?? "";
  const shown: Shown = part === "checks" || part === "components" ? part
    : part === "servers" && name === "ui" ? "servers" : null;
  return { ...none, open: name, shown };
}

/** The route the page writes for what it has open, as `setAddress("ui", …)` takes it. */
export function routeOf(open: string | null, shown: Shown, add: boolean): string {
  if (open === null) return add ? "modules/add" : "modules";
  return shown === null ? moduleRoute(open) : `${moduleRoute(open)}/${shown}`;
}

/** The dim line at the page's foot for an address naming a module not listed. */
export function missingLine(name: string): string {
  return `${name} isn't installed here.`;
}
