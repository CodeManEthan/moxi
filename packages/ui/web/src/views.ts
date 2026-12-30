// The words for a module of `ui.modules`, the servers block and the shell's error panel, worked
// out with no DOM so the tests can read them. Every line here is put into the page as
// text, never as HTML.

import { iconName } from "./icon.ts";

/** How a line or a row reads at a glance, as the doctor's states do. */
export type Tone = "ok" | "off" | "warn" | "fail";

/** One page server's row of the topic `ui.servers`. */
export interface ServerRow {
  module: string;
  state: string;
  server_id?: string | null;
  version?: string | null;
  transport?: string | null;
  pid?: number | null;
  child?: boolean;
  log?: string;
  starts?: number;
  failed_starts?: number;
  failed_in_row?: number;
  crashes?: number;
  last_exit?: number | null;
  last_exit_at?: string | null;
  last_crash_at?: string | null;
  reason?: string | null;
}

/** A row as the servers block draws it. */
export interface ServerView {
  module: string;
  tone: Tone;
  /** The state in words. */
  state: string;
  lines: Array<{ tone: Tone | null; text: string }>;
}

const HOUR_MS = 3_600_000;
/** As the doctor reads it: this many failed starts in a row is a fail. */
export const FAILS_IN_ROW = 3;

/** When `at` (`YYYY-MM-DDTHH:MM:SSZ`) was, from `now` (ms), in words; "" for no time. */
export function ago(at: string | null | undefined, now: number): string {
  if (typeof at !== "string") return "";
  const then = Date.parse(at);
  if (Number.isNaN(then)) return at;
  const secs = Math.max(0, Math.round((now - then) / 1000));
  if (secs < 60) return "just now";
  const mins = Math.round(secs / 60);
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 48) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
}

function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** One page server's row in words: its state, the counts, its last exit, a crash in the
 * last hour, and three failed starts in a row, with the tone of the doctor's
 * `page:<module>` row. */
export function serverView(row: ServerRow, now: number): ServerView {
  const lines: ServerView["lines"] = [];
  let tone: Tone;
  let state: string;
  switch (row.state) {
    case "running": {
      tone = "ok";
      state = "running";
      const bits = [row.pid != null ? `pid ${row.pid}` : "", row.version ? `version ${row.version}` : "",
                    row.transport ? `over ${row.transport === "tcp" ? "TCP" : "a private socket"}` : ""];
      const said = bits.filter(Boolean).join(", ");
      if (said) lines.push({ tone: null, text: said });
      if (row.child === false) lines.push({ tone: null, text: "started outside this shell, which uses it" });
      break;
    }
    case "starting":
      tone = "off";
      state = "starting";
      break;
    case "draining":
      tone = "warn";
      state = "restarting";
      lines.push({ tone: null, text: "Another version is installed: open requests finish, then the next request starts it." });
      break;
    case "failed":
      // One or two failed starts are no warning, as in the doctor: the next start tries
      // again, and the third in a row makes the fail below.
      tone = "off";
      state = "not running";
      lines.push({ tone: null, text: `The last start failed${row.reason ? `: ${row.reason}` : "."}` });
      lines.push({ tone: null, text: "The next request after 10 s tries again." });
      break;
    case "idle":
      tone = "off";
      state = "not running";
      lines.push({ tone: null, text: "It starts on the next request to its panel." });
      break;
    default:
      tone = "off";
      state = row.state;
  }
  const starts = row.starts ?? 0;
  const crashes = row.crashes ?? 0;
  const failed = row.failed_starts ?? 0;
  if (starts || crashes || failed) {
    const bits = [count(starts, "start", "starts")];
    if (failed) bits.push(count(failed, "failed start", "failed starts"));
    if (crashes) bits.push(count(crashes, "crash", "crashes"));
    lines.push({ tone: null, text: `${bits.join(", ")} since the shell started` });
  }
  if (row.last_exit != null && row.state !== "running") {
    const when = ago(row.last_exit_at, now);
    lines.push({ tone: null, text: `last exited with code ${row.last_exit}${when ? `, ${when}` : ""}` });
  }
  const crashed = typeof row.last_crash_at === "string" ? Date.parse(row.last_crash_at) : NaN;
  if (!Number.isNaN(crashed) && now - crashed < HOUR_MS) {
    lines.push({ tone: "warn", text: `crashed ${ago(row.last_crash_at, now)}` });
    if (tone === "ok" || tone === "off") tone = "warn";
  }
  const inRow = row.failed_in_row ?? 0;
  if (inRow >= FAILS_IN_ROW) {
    lines.push({ tone: "fail", text: `the last ${inRow} starts failed` });
    tone = "fail";
  }
  if ((tone === "fail" || tone === "warn") && row.log) {
    lines.push({ tone: null, text: `log: ${row.log}` });
  }
  return { module: row.module, tone, state, lines };
}

/** The servers block's rows, by module name. */
export function serverViews(value: unknown, now: number): ServerView[] {
  const rows = (value as { servers?: unknown } | null)?.servers;
  if (!Array.isArray(rows)) return [];
  return rows.filter((row): row is ServerRow => typeof row?.module === "string" && typeof row?.state === "string")
    .sort((a, b) => (a.module < b.module ? -1 : a.module > b.module ? 1 : 0))
    .map((row) => serverView(row, now));
}

/** One module of the topic `ui.modules`, as the shell reads it. */
export interface ModuleView {
  name: string;
  state: string;
  reason: string;
  version: string;
  summary: string;
  /** Its few words for Installed; "" or absent when it declares none. */
  short_summary?: string;
  /** Where its work shows on another module's page: module to words. */
  shown_on?: Record<string, string>;
  page: boolean;
  mounted: boolean;
  export_error: string | null;
  components: Array<{ name: string; title: string; doc: string; place: string; home: boolean; contract: number;
                      home_as?: HomeAs | null; about?: unknown; order?: number | null;
                      panel?: string | null; icon?: string | null; pin_kind?: string | null }>;
  refused: Array<{ name: string; reason: string; title?: string | null; home_as?: string | null }>;
  /** The installed modules its distribution requires outright. */
  requires: string[];
  /** Its extras, each with the sentence that says what it brings and whether it is
   * installed. */
  optional: Array<{ extra: string; sentence: string; installed: boolean }>;
  /** Whether the Settings page has a section for it. */
  has_settings: boolean;
}

/** The blocks a module's Components `Show` places on the Modules page: each present
 * module's `block` components that ask for home and name no seat on Home (`home_as`), no
 * side panel (`panel`) and no kind of pin (`pin_kind`), in
 * the modules' order given, each module's by name. */
export function homeBlocks(modules: readonly ModuleView[]): Array<{ module: string; name: string; title: string }> {
  const out: Array<{ module: string; name: string; title: string }> = [];
  for (const mod of modules) {
    if (mod.state !== "present") continue;
    for (const comp of [...mod.components].sort((a, b) => (a.name < b.name ? -1 : 1))) {
      if (comp.home && comp.place === "block" && !comp.home_as && !comp.panel && !comp.pin_kind) out.push({ module: mod.name, name: comp.name, title: comp.title });
    }
  }
  return out;
}

/** A block that takes a place in a side panel on Home. */
export interface PanelBlock {
  module: string;
  name: string;
  side: "left" | "right";
  title: string;
  /** A glyph's name; "" for none. */
  icon: string;
  order: number;
}

/** The panel blocks of present modules: by `order`, then module, then name. */
export function panelBlocks(modules: ReadonlyArray<{ name: string; state: string; components: ReadonlyArray<{
  name: string; title: string; place: string; order?: number | null; panel?: string | null; icon?: string | null }> }>,
): PanelBlock[] {
  const out: PanelBlock[] = [];
  for (const mod of modules) {
    if (mod.state !== "present") continue;
    for (const comp of mod.components) {
      if (comp.place !== "block" || (comp.panel !== "left" && comp.panel !== "right")) continue;
      out.push({ module: mod.name, name: comp.name, side: comp.panel, title: comp.title,
                 icon: iconName(comp.icon),
                 order: typeof comp.order === "number" ? comp.order : SEAT_ORDER });
    }
  }
  const text = (a: string, b: string): number => (a < b ? -1 : a > b ? 1 : 0);
  return out.sort((a, b) => a.order - b.order || text(a.module, b.module) || text(a.name, b.name));
}

/** A kind of thing a module's block announces that a person can pin, and the block that
 * draws a pin of it. */
export interface PinKind {
  kind: string;
  module: string;
  /** The block's name: `moxi-<module>-<name>` draws a pin's row of the kind. */
  name: string;
  title: string;
  /** A glyph's name; "" for none. */
  icon: string;
}

/** The kinds of pin present modules announce, by module, then name; of two blocks that
 * announce one kind, the first stands. */
export function pinKinds(modules: ReadonlyArray<{ name: string; state: string; components: ReadonlyArray<{
  name: string; title: string; place: string; pin_kind?: string | null; icon?: string | null }> }>,
): PinKind[] {
  const found: PinKind[] = [];
  for (const mod of modules) {
    if (mod.state !== "present") continue;
    for (const comp of mod.components) {
      if (comp.place !== "block" || typeof comp.pin_kind !== "string" || comp.pin_kind === "") continue;
      found.push({ kind: comp.pin_kind, module: mod.name, name: comp.name, title: comp.title, icon: iconName(comp.icon) });
    }
  }
  const text = (a: string, b: string): number => (a < b ? -1 : a > b ? 1 : 0);
  found.sort((a, b) => text(a.module, b.module) || text(a.name, b.name));
  const out: PinKind[] = [];
  const seen = new Set<string>();
  for (const item of found) {
    if (seen.has(item.kind)) continue;
    seen.add(item.kind);
    out.push(item);
  }
  return out;
}

/** Where a home block sits on Home. */
export type HomeAs = "main" | "row" | "facts" | Section;

/** The desk's sections, in the order Home draws them under the main spot. */
export const SECTIONS = ["agents", "projects", "tools", "log"] as const;
export type Section = (typeof SECTIONS)[number];

/** A kind of key Home joins facts by. */
export type About = "session" | "harness";

/** A component with a seat on Home. */
export interface HomeSeat {
  module: string;
  name: string;
  title: string;
  order: number;
  /** Where it sits. */
  as: HomeAs;
  /** What a facts component reports about, or the kinds of thing a row or a section takes
   * facts about; empty for none. */
  about: About[];
}

/** The order a seat reads as when it names none. */
const SEAT_ORDER = 500;

/** The kinds of `about`, a word or a list of words, that are kinds of key. */
function abouts(value: unknown): About[] {
  const words = Array.isArray(value) ? value : [value];
  return words.filter((word, at): word is About =>
    (word === "session" || word === "harness") && words.indexOf(word) === at);
}

function seats(modules: readonly ModuleView[], wanted: readonly HomeAs[]): HomeSeat[] {
  const out: HomeSeat[] = [];
  for (const mod of modules) {
    if (mod.state !== "present") continue;
    for (const comp of mod.components) {
      const as = comp.home_as;
      if (!comp.home || comp.place !== "block" || as == null || !wanted.includes(as)) continue;
      const about = as === "main" ? [] : abouts(comp.about);
      if (as === "facts" && about.length === 0) continue;
      out.push({ module: mod.name, name: comp.name, title: comp.title,
                 order: typeof comp.order === "number" ? comp.order : SEAT_ORDER, as, about });
    }
  }
  const text = (a: string, b: string): number => (a < b ? -1 : a > b ? 1 : 0);
  return out.sort((a, b) => a.order - b.order || text(a.module, b.module) || text(a.name, b.name));
}

/** Home's row components, of present modules, in their fixed places: by `order`, then
 * module, then name. */
export function homeRows(modules: readonly ModuleView[]): HomeSeat[] {
  return seats(modules, ["row"]);
}

/** The components of the desk's sections, of present modules, in the same order as
 * `homeRows`; each says its section in `as`. */
export function homeSections(modules: readonly ModuleView[]): HomeSeat[] {
  return seats(modules, SECTIONS);
}

/** The row and section components of present modules that the shell refused, each with
 * the title it declared, else its module's name. */
export function refusedSeats(modules: readonly ModuleView[]): Array<{ key: string; module: string; title: string }> {
  return modules.filter((mod) => mod.state === "present").flatMap((mod) => mod.refused
    .filter((item) => item.home_as === "row" || (SECTIONS as readonly unknown[]).includes(item.home_as))
    .map((item) => ({ key: `${mod.name}.${item.name}`, module: mod.name, title: item.title || mod.name })));
}

/** Home's facts components, of present modules, each with what it reports about: by
 * `order`, then module, then name, so the first of two that report one field of one key
 * is the one whose fact counts. */
export function homeFacts(modules: readonly ModuleView[]): HomeSeat[] {
  return seats(modules, ["facts"]);
}

/** The piece for Home's one main spot: the main piece with the lowest `order` among
 * present modules, ties by module name; null when none announces one. */
export function mainPiece(modules: readonly ModuleView[]): HomeSeat | null {
  return seats(modules, ["main"])[0] ?? null;
}

/** One doctor row, as `/m/ui/api/doctor` gives it. */
export interface DoctorRow {
  module: string;
  name: string;
  state: string;
  detail: string;
  fix: string | null;
  /** The module the row is about when it was not installed, on an `off` row; else null. */
  needs?: string | null;
}

/**
 * The shell's error panel for a page whose script did not load, from the answer a fetch
 * of that script got: a start that failed (the proxy's 502 `{"error": "start", "module",
 * "exit", "log"}`) and the proxy's other errors. Null when the answer names none of
 * them, so the shell says only that the panel did not load.
 */
export function failurePanel(module: string, status: number, data: unknown): { title: string; lines: string[] } | null {
  const body = (typeof data === "object" && data !== null ? data : {}) as Record<string, unknown>;
  const log = typeof body.log === "string" && body.log ? body.log : null;
  const tail = log ? [`Its log: ${log}`] : [];
  switch (status === 0 ? "network" : body.error) {
    case "start": {
      const exit = typeof body.exit === "number" ? body.exit : null;
      return {
        title: `${module}'s page server did not start`,
        lines: [exit === null ? "It gave no ready line within 10 s and was stopped." : `It exited with code ${exit}.`,
                ...tail, "The next try is at the first request after 10 s."],
      };
    }
    case "unreachable":
      return { title: `${module}'s page server can't be reached`,
               lines: ["The shell started it but could not connect to it.", ...tail] };
    case "upstream":
      return { title: `${module}'s page server gave no answer`, lines: [...tail] };
    case "timeout":
      return { title: `${module}'s page server is not answering`, lines: ["No answer came within 30 s."] };
    case "stopping":
      return { title: "The shell is stopping", lines: ["Run moxi ui open to start it again."] };
    case "network":
      return { title: "No answer from the shell", lines: ["The shell may have stopped. Run moxi ui open to start it again."] };
    default:
      return null;
  }
}
